"""Synthetic CPU-bound batch workload for real-mode demos.

Run standalone: forks N worker processes that burn CPU on real
floating-point work for --duration seconds. If --cgroup-path is given,
the *parent* process writes its own PID into that cgroup's
cgroup.procs before forking -- children inherit their parent's cgroup
automatically on Linux, so that one write is enough to bring the whole
worker pool under the governor's control.
"""
from __future__ import annotations

import argparse
import math
import os
import time


def _burn_cpu(duration_seconds: float) -> None:
    end = time.monotonic() + duration_seconds
    x = 0.0001
    while time.monotonic() < end:
        for _ in range(20_000):
            x = math.sqrt(x * x + 1.0) % 97.0


def _join_cgroup(cgroup_path: str) -> None:
    with open(os.path.join(cgroup_path, "cgroup.procs"), "w") as f:
        f.write(str(os.getpid()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic batch workload")
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    parser.add_argument(
        "--cgroup-path", default=None,
        help="e.g. /sys/fs/cgroup/os-guardian/batch-etl -- must already exist",
    )
    args = parser.parse_args()

    if args.cgroup_path:
        _join_cgroup(args.cgroup_path)
        print(f"Joined cgroup: {args.cgroup_path}")

    print(f"Batch job: {args.workers} workers, {args.duration:.0f}s, pid={os.getpid()}")
    children = []
    for _ in range(args.workers):
        pid = os.fork()
        if pid == 0:
            _burn_cpu(args.duration)
            os._exit(0)
        children.append(pid)
    for pid in children:
        os.waitpid(pid, 0)
    print("Batch job finished.")


if __name__ == "__main__":
    main()
