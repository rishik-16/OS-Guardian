"""Real-mode baseline-vs-governor benchmark: orchestrates the actual
latency service and batch job as OS processes under real cgroups v2,
with and without the governor daemon running, and reports genuinely
measured p50/p99 latency. Needs root and a real Linux box with
cgroups v2 (run scripts/setup_cgroups.sh once first).

This is the rigorous counterpart to benchmarking/harness.py's
simulated comparison -- use that one for fast iteration and this one
for the numbers that go in your report.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

from governor.cgroup_backend import RealCgroupBackend
from governor.cgroup_manager import CgroupManager
from governor.config import load_config
from workloads.latency_service import load_generate


def _start(cmd: list[str]) -> subprocess.Popen:
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_arm(
    label: str,
    config_path: str,
    port: int,
    duration: float,
    run_governor: bool,
    root_dir: str,
) -> dict:
    config = load_config(config_path)
    sensitive = config.latency_sensitive_groups()[0]
    batch = config.batch_groups()[0]

    backend = RealCgroupBackend(parent=config.parent_cgroup)
    manager = CgroupManager(backend, [sensitive.name, batch.name])
    manager.set_weight(sensitive.name, sensitive.weight)
    manager.set_weight(batch.name, batch.weight)
    manager.set_quota_fraction(sensitive.name, None)
    manager.set_quota_fraction(batch.name, None)

    sensitive_path = f"/sys/fs/cgroup/{config.parent_cgroup}/{sensitive.name}"
    batch_path = f"/sys/fs/cgroup/{config.parent_cgroup}/{batch.name}"

    procs = []
    daemon_proc = None
    try:
        procs.append(_start([
            sys.executable, os.path.join(root_dir, "workloads", "latency_service.py"),
            "--port", str(port), "--cgroup-path", sensitive_path,
        ]))
        time.sleep(1.0)  # let the HTTP server come up before hammering it

        procs.append(_start([
            sys.executable, os.path.join(root_dir, "workloads", "batch_job.py"),
            "--duration", str(duration + 5), "--cgroup-path", batch_path,
        ]))

        if run_governor:
            daemon_proc = _start([
                sys.executable, "-m", "governor.daemon",
                "--mode", "real", "--config", config_path,
                "--events-log", os.path.join(root_dir, "results", f"events_{label}.jsonl"),
                "--metrics-file", os.path.join(root_dir, "results", f"metrics_{label}.json"),
            ])

        result = load_generate(port, duration=duration, rate_per_sec=20.0)
        print(f"{label:24s}  p50={result['p50_ms']:7.2f}ms  p99={result['p99_ms']:7.2f}ms  "
              f"(n={result['count']})")
        return {"label": label, **result}
    finally:
        for p in procs:
            _stop(p)
        if daemon_proc is not None:
            _stop(daemon_proc)
        manager.set_quota_fraction(sensitive.name, None)
        manager.set_quota_fraction(batch.name, None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Real-mode baseline vs governor benchmark")
    parser.add_argument("--config", default="config/groups.example.yaml")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--out", default="results/benchmark_real.json")
    args = parser.parse_args()

    if os.geteuid() != 0:
        print("This needs root (writes real cgroup control files). "
              "Run: sudo python3 -m benchmarking.real_mode_harness", file=sys.stderr)
        sys.exit(1)

    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    results = [
        run_arm("baseline", args.config, args.port, args.duration, run_governor=False, root_dir=root_dir),
        run_arm("with_governor", args.config, args.port, args.duration, run_governor=True, root_dir=root_dir),
    ]
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()
