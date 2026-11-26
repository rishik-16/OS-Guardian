"""Baseline-vs-governor benchmark harness.

Simulated mode drives SimulatedCgroupBackend directly on a scripted
contention timeline and derives a synthetic latency proxy from PSI, so
the whole comparison runs in-process with no root and no real servers
-- useful for fast iteration and for a repeatable grading demo.

Real mode (see scripts/run_benchmark.sh --mode real) launches the
actual latency service, load generator, and batch job as OS processes
under real cgroups, with and without the governor daemon running, and
reports genuinely measured p50/p99 latency. That's the rigorous
version your report's headline numbers should come from.
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass

from governor.cgroup_backend import SimulatedCgroupBackend
from governor.cgroup_manager import CgroupManager
from governor.config import load_config
from governor.pid_controller import PIDController
from governor.predictor import LoadPredictor


@dataclass
class BenchmarkResult:
    label: str
    p50_ms: float
    p99_ms: float
    max_pressure_avg10: float


def _synthetic_latency_ms(pressure_avg10: float, base_ms: float = 15.0) -> float:
    """Simple, documented proxy: latency grows with unmet CPU demand.
    Only used in simulated mode -- real mode measures actual latency.
    """
    return base_ms * (1.0 + (pressure_avg10 / 100.0) * 6.0)


def run_simulated_comparison(config_path: str, duration: float = 240.0) -> list[BenchmarkResult]:
    config = load_config(config_path)
    sensitive = config.latency_sensitive_groups()[0]
    batch = config.batch_groups()[0]
    results = []

    for label, use_governor in (("baseline (no governor)", False), ("with governor", True)):
        backend = SimulatedCgroupBackend()
        manager = CgroupManager(backend, [sensitive.name, batch.name])
        manager.set_weight(sensitive.name, sensitive.weight)
        manager.set_weight(batch.name, batch.weight)
        manager.set_quota_fraction(sensitive.name, None)
        manager.set_quota_fraction(batch.name, None)
        pid = PIDController(
            kp=config.pid.kp, ki=config.pid.ki, kd=config.pid.kd,
            output_min=-0.10, output_max=0.30, setpoint=sensitive.psi_target_avg10,
        )
        predictor = LoadPredictor(config.predictor.window_size, config.predictor.forecast_steps)
        backend.set_simulated_demand(sensitive.name, 0.65)  # steady baseline load
        samples_ms = []
        max_pressure = 0.0
        interval = 0.5
        steps = int(duration / interval)
        ramp_start_step = int(10.0 / interval)  # contention begins 10s in, regardless of run length
        for step in range(steps):
            # Ramp the batch job's demand up partway through, like a real
            # burst of background work landing on a shared host.
            backend.set_simulated_demand(batch.name, 1.2 if step > ramp_start_step else 0.1)
            backend.tick(interval)
            snap = manager.snapshot(sensitive.name)
            max_pressure = max(max_pressure, snap.cpu_pressure_avg10)
            samples_ms.append(_synthetic_latency_ms(snap.cpu_pressure_avg10))
            if use_governor:
                predictor.add_sample(snap.cpu_pressure_avg10)
                adjustment = pid.update(snap.cpu_pressure_avg10, interval)
                current = manager.get_quota_fraction(batch.name) or 1.0
                new_fraction = max(0.05, current - adjustment)
                # Predictive pre-emptive throttle, mirroring governor.daemon:
                # act on the forecast trend instead of waiting for avg10
                # itself to climb, which is inherently smoothed over ~10s.
                forecast = predictor.predict_next()
                if forecast > config.predictor.trigger_threshold and forecast > pid.setpoint:
                    new_fraction = min(new_fraction, current * 0.85)
                manager.set_quota_fraction(batch.name, max(0.05, new_fraction))
        samples_ms.sort()
        p50 = samples_ms[len(samples_ms) // 2]
        p99 = samples_ms[max(0, int(len(samples_ms) * 0.99) - 1)]
        results.append(BenchmarkResult(label, round(p50, 2), round(p99, 2), round(max_pressure, 2)))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Baseline vs governor benchmark")
    parser.add_argument("--config", default="config/groups.example.yaml")
    parser.add_argument(
        "--mode", choices=["simulated"], default="simulated",
        help="real-mode benchmarking is orchestrated via scripts/run_benchmark.sh --mode real, "
             "since it needs root and real processes rather than a single Python entrypoint",
    )
    parser.add_argument("--duration", type=float, default=90.0)
    parser.add_argument("--out", default="results/benchmark_simulated.json")
    args = parser.parse_args()

    results = run_simulated_comparison(args.config, args.duration)
    for r in results:
        print(f"{r.label:24s}  p50={r.p50_ms:7.2f}ms  p99={r.p99_ms:7.2f}ms  "
              f"max pressure={r.max_pressure_avg10:5.1f}%")

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump([asdict(r) for r in results], f, indent=2)
    print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()
