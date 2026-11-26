# OS Guardian

A real-time, PID-controlled fair-share resource governor for Linux
cgroups v2 -- with a live dashboard and auto-generated incident reports
on top. Built for a 5th-semester Operating Systems lab project
(theory + practical), 2-person team, ~2 months.

**The idea:** cgroups v2 lets you *set* a static CPU limit
(`cpu.max`) or priority (`cpu.weight`). It doesn't decide what those
numbers should be as load changes. This project is a userspace daemon
that watches real Pressure Stall Information (PSI), and dynamically
throttles a lower-priority "batch" workload to protect a
latency-sensitive one -- reactively via a PID controller, and
pre-emptively via a short-horizon load forecaster -- then explains
every decision it makes in a plain-English incident report.

See `docs/ARCHITECTURE.md` for the full design writeup, the bugs
found and fixed while building this, and suggested viva talking
points. This file is just setup and quickstart.

## Two ways to run it

| | Needs root? | What it proves |
|---|---|---|
| **Simulated mode** | No | The control algorithms (PID, predictor, fairness) are correct -- runs entirely in Python, no kernel involved |
| **Real mode** | Yes (Linux + cgroups v2) | The whole system actually manages real OS processes on a real machine |

Start with simulated mode to see it work in under a minute; use real
mode for the numbers that go in your report.

## Setup

Requires Python 3.10+ on Linux (cgroups v2 is Linux-only; simulated
mode will run anywhere Python does, including WSL2 or macOS, for
development).

```bash
pip install -r requirements.txt
```

## Quickstart -- simulated mode (no root)

Run the unit tests (should show 23 passed):

```bash
python3 -m pytest tests/ -v
```

Run the live demo (daemon + dashboard together):

```bash
./scripts/run_demo.sh
```

This starts the governor daemon with a scripted contention pattern
(no real workload processes needed) and opens the Streamlit dashboard
in your browser -- watch the pressure gauges react as batch load spikes
every ~36 seconds, and the event feed show `predictive_throttle` and
`throttle` events firing.

Run the baseline-vs-governor benchmark and generate an incident report:

```bash
./scripts/run_benchmark.sh
python3 -m benchmarking.report_generator --events-log events.jsonl --out results/incident_report.md
```

## Quickstart -- real mode (Linux, root, cgroups v2)

Check you actually have cgroups v2 mounted:

```bash
stat -fc %T /sys/fs/cgroup   # should print: cgroup2fs
```

One-time setup:

```bash
sudo ./scripts/setup_cgroups.sh
```

Terminal 1 -- start the governor:

```bash
sudo python3 -m governor.daemon --mode real --config config/groups.example.yaml
```

Terminal 2 -- start the latency-sensitive demo service, already inside
its cgroup:

```bash
sudo python3 -m workloads.latency_service --port 8765 \
    --cgroup-path /sys/fs/cgroup/os-guardian/web-api
```

Terminal 3 -- start the batch workload:

```bash
sudo python3 -m workloads.batch_job --duration 120 \
    --cgroup-path /sys/fs/cgroup/os-guardian/batch-etl
```

Terminal 4 -- hit the service and watch p50/p99 recover as the
governor reacts:

```bash
python3 -c "from workloads.latency_service import load_generate; \
    print(load_generate(8765, duration=60, rate_per_sec=20))"
```

Terminal 5 -- the dashboard, same as simulated mode:

```bash
streamlit run dashboard/app.py
```

Or run the whole baseline-vs-governor comparison automatically:

```bash
sudo ./scripts/run_benchmark.sh --real
```

## Project structure

```
governor/           Core control loop -- the part that's actually "yours"
  psi_parser.py      Parses cpu.pressure / memory.pressure files
  cgroup_backend.py  RealCgroupBackend (real kernel) + SimulatedCgroupBackend (no root)
  cgroup_manager.py  Domain layer: quota as fraction-of-a-core, group snapshots
  pid_controller.py  PID with anti-windup
  predictor.py       Linear-regression load forecaster
  fairness.py        Weighted max-min fair-share (water-filling)
  events.py          JSONL event log
  config.py          YAML config loading
  daemon.py          Orchestrates all of the above; the main entrypoint

workloads/           Real-mode demo workloads (batch job, latency-sensitive service)
benchmarking/        Baseline-vs-governor comparisons (simulated + real) and incident reports
dashboard/           Streamlit live dashboard
tests/               23 unit tests -- run with `python3 -m pytest tests/ -v`
scripts/             setup_cgroups.sh, run_demo.sh, run_benchmark.sh
config/              groups.example.yaml -- copy per-experiment, don't edit in place
docs/ARCHITECTURE.md Full design writeup, found-and-fixed bugs, viva talking points
```

## Suggested 2-person split

**Person A -- systems/core:** `cgroup_backend.py`, `cgroup_manager.py`,
`pid_controller.py`, `fairness.py`, real-mode workloads, real-mode
benchmarking, cgroups setup/debugging on the actual lab machine.

**Person B -- intelligence/interface:** `predictor.py`, `events.py` +
`report_generator.py`, the dashboard, simulated-mode benchmarking,
tuning/gain-scanning, the report/slides.

Both: `daemon.py` (it's the integration point), `config.py`, the
architecture doc, and the final write-up.

## A note on the benchmark numbers

The simulated benchmark's latency figures come from a documented
synthetic proxy (see `docs/ARCHITECTURE.md`), not a real measurement --
it's there for fast iteration and for verifying the control logic
works, in minutes, without root. The **real-mode** benchmark measures
actual HTTP response times against actual OS processes under actual
cgroups v2 limits. Use real-mode numbers as your report's headline
result; cite simulated-mode results as supporting evidence that the
algorithm itself converges correctly, with the tick-by-tick reasoning
in `docs/ARCHITECTURE.md` to back it up.
