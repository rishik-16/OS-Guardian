"""Main control loop: watches latency-sensitive groups' PSI, throttles
paired batch groups via PID control, pre-empts using the load
predictor, and periodically rebalances batch groups against each other
by weight.
"""
from __future__ import annotations

import json
import signal
import threading
import time

from governor.cgroup_manager import CgroupManager
from governor.config import GovernorConfig, load_config
from governor.events import EventLog, EventType
from governor.pid_controller import PIDController
from governor.predictor import LoadPredictor


class GovernorDaemon:
    def __init__(
        self,
        config: GovernorConfig,
        backend,
        event_log: EventLog,
        metrics_path: str | None = None,
    ):
        self.config = config
        self.event_log = event_log
        self.metrics_path = metrics_path
        self._roles = {g.name: g.role for g in config.groups}

        all_names = [g.name for g in config.groups]
        self.manager = CgroupManager(backend, all_names)

        for g in config.groups:
            self.manager.set_weight(g.name, g.weight)
            self.manager.set_quota_fraction(
                g.name,
                None if g.initial_cpu_quota_us is None else g.initial_cpu_quota_us / 100_000,
            )
            self.event_log.emit(EventType.GROUP_CREATED, g.name, role=g.role, weight=g.weight)

        # One PID loop and one predictor per latency-sensitive group.
        self._pids = {
            g.name: PIDController(
                kp=config.pid.kp, ki=config.pid.ki, kd=config.pid.kd,
                output_min=-0.10, output_max=0.30, setpoint=g.psi_target_avg10,
            )
            for g in config.latency_sensitive_groups()
        }
        self._predictors = {
            g.name: LoadPredictor(config.predictor.window_size, config.predictor.forecast_steps)
            for g in config.latency_sensitive_groups()
        }
        self._batch_names = [g.name for g in config.batch_groups()]
        self._batch_weights = {g.name: g.weight for g in config.batch_groups()}
        self._batch_floor = {g.name: g.min_cpu_quota_us / 100_000 for g in config.batch_groups()}

        # The control loop *applies* a new quota every tick (that's what
        # keeps the control math correct), but logging every single tick's
        # micro-adjustment would flood the incident report with near-
        # duplicate lines. Only emit an event when a group's quota has
        # actually moved by a meaningful amount since the last one logged.
        self._last_logged_quota: dict[str, float] = {}
        self._log_threshold_cores = 0.15

        self._running = False
        self._rebalance_every_n_ticks = 10
        self._tick_count = 0

    def _apply_pid_step(self, sensitive_name: str, pressure_avg10: float, dt: float) -> None:
        pid = self._pids[sensitive_name]
        adjustment = pid.update(pressure_avg10, dt)  # >0: throttle batch, <0: relax batch
        if abs(adjustment) < 1e-4 or not self._batch_names:
            return
        # Spread the correction across batch groups proportional to their
        # current quota -- bigger consumers absorb more of it.
        current = {b: (self.manager.get_quota_fraction(b) or 1.0) for b in self._batch_names}
        total_current = sum(current.values()) or 1.0
        for b in self._batch_names:
            share = current[b] / total_current
            delta = adjustment * share
            new_fraction = max(self._batch_floor.get(b, 0.05), current[b] - delta)
            self.manager.set_quota_fraction(b, new_fraction, min_floor=self._batch_floor.get(b, 0.05))

            last_logged = self._last_logged_quota.get(b, current[b])
            if abs(new_fraction - last_logged) >= self._log_threshold_cores:
                event_type = EventType.THROTTLE if delta > 0 else EventType.RELAX
                self.event_log.emit(
                    event_type, b,
                    trigger_group=sensitive_name,
                    pressure_avg10=round(pressure_avg10, 2),
                    new_quota_fraction=round(new_fraction, 3),
                )
                self._last_logged_quota[b] = new_fraction

    def _apply_predictive_step(self, sensitive_name: str) -> None:
        predictor = self._predictors[sensitive_name]
        forecast = predictor.predict_next()
        threshold = self.config.predictor.trigger_threshold
        target = self._pids[sensitive_name].setpoint
        if forecast > threshold and forecast > target:
            for b in self._batch_names:
                current = self.manager.get_quota_fraction(b) or 1.0
                new_fraction = max(self._batch_floor.get(b, 0.05), current * 0.85)
                self.manager.set_quota_fraction(b, new_fraction, min_floor=self._batch_floor.get(b, 0.05))

                last_logged = self._last_logged_quota.get(b, current)
                if abs(new_fraction - last_logged) >= self._log_threshold_cores:
                    self.event_log.emit(
                        EventType.PREDICTIVE_THROTTLE, b,
                        trigger_group=sensitive_name,
                        forecast_pressure=round(forecast, 2),
                        new_quota_fraction=round(new_fraction, 3),
                    )
                    self._last_logged_quota[b] = new_fraction

    def _rebalance_batch_groups(self) -> None:
        """Every N ticks, snap the current *total* batch budget back to a
        clean weight-proportional split. Individual PID corrections
        distribute an adjustment across batch groups by their *current*
        quota, which can let relative shares drift between groups of
        different priority over many small steps; this periodically
        corrects that drift without touching the total amount of CPU
        batch work is allowed as a whole.
        """
        if len(self._batch_names) < 2:
            return
        current_total = sum((self.manager.get_quota_fraction(b) or 1.0) for b in self._batch_names)
        weight_sum = sum(self._batch_weights.values()) or 1
        allocation = {}
        for b in self._batch_names:
            share = current_total * (self._batch_weights[b] / weight_sum)
            allocation[b] = max(self._batch_floor.get(b, 0.05), share)
        for b, share in allocation.items():
            self.manager.set_quota_fraction(b, share, min_floor=self._batch_floor.get(b, 0.05))
        self.event_log.emit(
            EventType.FAIRNESS_REBALANCE, "batch-groups",
            allocation={k: round(v, 3) for k, v in allocation.items()},
        )

    def _write_metrics(self) -> None:
        if not self.metrics_path:
            return
        snapshot = {"timestamp": time.time(), "groups": {}}
        for name in self._roles:
            snap = self.manager.snapshot(name)
            snapshot["groups"][name] = {
                "role": self._roles[name],
                "cpu_pressure_avg10": round(snap.cpu_pressure_avg10, 2),
                "quota_fraction": (
                    round(snap.current_quota_fraction, 3)
                    if snap.current_quota_fraction is not None else None
                ),
            }
        with open(self.metrics_path, "w") as f:
            json.dump(snapshot, f)

    def run(self, duration_seconds: float | None = None) -> None:
        self._running = True
        interval = self.config.control_interval_seconds
        self.event_log.emit(EventType.DAEMON_START, "governor", interval=interval)

        def _stop_handler(signum, frame):
            self._running = False

        try:
            signal.signal(signal.SIGINT, _stop_handler)
            signal.signal(signal.SIGTERM, _stop_handler)
        except ValueError:
            pass  # not the main thread -- caller manages lifecycle instead

        start = time.monotonic()
        while self._running:
            self.manager.tick(interval)

            for g in self.config.latency_sensitive_groups():
                snap = self.manager.snapshot(g.name)
                self._predictors[g.name].add_sample(snap.cpu_pressure_avg10)
                self._apply_pid_step(g.name, snap.cpu_pressure_avg10, interval)
                self._apply_predictive_step(g.name)

            self._tick_count += 1
            if self._tick_count % self._rebalance_every_n_ticks == 0:
                self._rebalance_batch_groups()

            self._write_metrics()

            if duration_seconds is not None and time.monotonic() - start >= duration_seconds:
                break
            time.sleep(interval)

        self.event_log.emit(EventType.DAEMON_STOP, "governor")

    def stop(self) -> None:
        self._running = False


def _build_backend(mode: str, parent: str):
    if mode == "real":
        from governor.cgroup_backend import RealCgroupBackend
        return RealCgroupBackend(parent=parent)
    from governor.cgroup_backend import SimulatedCgroupBackend
    return SimulatedCgroupBackend()


def _run_demo_scenario(backend, sensitive_name: str, batch_name: str) -> None:
    """Background thread for --demo-scenario: scripts a batch-load spike
    pattern in simulated mode so there's something to watch without
    needing to run separate workload processes.
    """
    backend.set_simulated_demand(sensitive_name, 0.65)
    pattern = [0.1, 0.1, 1.3, 1.3, 1.3, 0.2, 0.1, 1.4, 1.4, 0.1]
    i = 0
    while True:
        backend.set_simulated_demand(batch_name, pattern[i % len(pattern)])
        i += 1
        time.sleep(6)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="OS Guardian control-loop daemon")
    parser.add_argument("--config", default="config/groups.example.yaml")
    parser.add_argument("--mode", choices=["real", "simulated"], default="simulated")
    parser.add_argument("--duration", type=float, default=None, help="seconds; omit to run until Ctrl+C")
    parser.add_argument("--events-log", default="events.jsonl")
    parser.add_argument("--metrics-file", default="metrics.json")
    parser.add_argument(
        "--demo-scenario", action="store_true",
        help="simulated mode only: script a batch-load spike pattern for a no-root demo",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    backend = _build_backend(args.mode, config.parent_cgroup)
    event_log = EventLog(args.events_log)
    daemon = GovernorDaemon(config, backend, event_log, metrics_path=args.metrics_file)

    if args.mode == "simulated" and args.demo_scenario:
        sensitive = config.latency_sensitive_groups()[0].name
        batch = config.batch_groups()[0].name
        t = threading.Thread(target=_run_demo_scenario, args=(backend, sensitive, batch), daemon=True)
        t.start()

    print(f"OS Guardian daemon running in {args.mode} mode. Events -> {args.events_log}. Ctrl+C to stop.")
    daemon.run(duration_seconds=args.duration)


if __name__ == "__main__":
    main()
