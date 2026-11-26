# 🛡️ OS Guardian

> **Real-Time, PID-Controlled Fair-Share Resource Governor for Linux cgroups v2**  
> *Dynamic userspace daemon protecting latency-sensitive services from noisy-neighbor batch contention using Linux Pressure Stall Information (PSI), predictive load forecasting, closed-loop PID control, and automated incident reporting.*

---

## 📌 Table of Contents
- [Project Overview](#-project-overview)
- [The Problem: Why Static cgroups Fall Short](#-the-problem-why-static-cgroups-fall-short)
- [How OS Guardian Solves It (Why It Is Better)](#-how-os-guardian-solves-it-why-it-is-better)
- [Technologies & Algorithms Used](#-technologies--algorithms-used)
- [System Architecture & Workflow](#-system-architecture--workflow)
- [Project Structure](#-project-structure)
- [Getting Started & Installation](#-getting-started--installation)
  - [Simulated Mode (No Root / Cross-Platform)](#1-simulated-mode-no-root--cross-platform-windows-macos-linux)
  - [Real Mode (Linux + Root + cgroups v2)](#2-real-mode-linux-root-cgroups-v2)
- [Benchmark Results](#-benchmark-results)
- [Live Dashboard & Incident Reporting](#-live-dashboard--incident-reporting)
- [Known Limitations & Future Scope](#-known-limitations--future-scope)

---

## 📖 Project Overview

Modern cloud nodes and servers co-locate two very different classes of workloads:
1. **Latency-Sensitive Services** (e.g., user-facing HTTP microservices, databases, gRPC APIs) where request latency (p50/p99) directly impacts user experience and SLAs.
2. **Batch / Background Jobs** (e.g., ETL data pipelines, image/video processing, ML data preprocessing) that are computationally intensive and consume whatever spare CPU cycles they can find.

When background workloads burst, they compete with latency-sensitive tasks for CPU cycles, causing latency spikes and dropped requests.

**OS Guardian** is an autonomous, real-time userspace governor. It continuously reads kernel Pressure Stall Information (PSI), evaluates demand trends, and dynamically adjusts the CPU quota (`cpu.max`) of low-priority batch workloads via a closed-loop PID controller combined with pre-emptive linear forecasting. It also enforces weighted max-min fairness across multiple batch jobs, presents live gauges via a Streamlit dashboard, and generates plain-English incident reports explaining every throttling action taken.

---

## ⚠️ The Problem: Why Static cgroups Fall Short

Linux **cgroups v2** provides fundamental primitives to isolate and control process resources:
- `cpu.max`: Imposes a hard static CPU quota (e.g., 2 cores out of 4).
- `cpu.weight`: Assigns a static proportional scheduling priority (1–10,000).

However, traditional Linux cgroups configurations have major shortcomings in dynamic environments:

| Limitation | Traditional cgroups v2 | Why It Fails in Production |
|---|---|---|
| **Static Limits** | Fixed `cpu.max` / `cpu.weight` | Static quotas do not adapt to runtime load fluctuations. Setting limits too low underutilizes hardware; setting them too high allows batch jobs to starve critical services. |
| **Flawed Metric (Raw CPU%)** | High CPU utilization alerts | High CPU% only indicates that the system is *busy*, not that a service is *suffering*. A web server running at 95% CPU without queue delays is healthy; alerting or throttling based solely on CPU% creates false positives. |
| **Bang-Bang Throttling** | Threshold-based rules (e.g., `if load > X, cut quota`) | Naive threshold-based rules cause extreme control oscillation and thrashing between over-throttling and under-throttling. |
| **Starvation & Priority Drift** | Static priorities without dynamic rebalance | Multiple batch jobs under independent throttle steps drift away from their intended relative shares, often causing complete starvation of secondary tasks. |

---

## 🚀 How OS Guardian Solves It (Why It Is Better)

OS Guardian bridges the gap between kernel-level enforcement mechanisms and dynamic runtime load by implementing:

### 1. Direct Starvation Detection via PSI (`cpu.pressure`)
Rather than watching raw CPU percentages, OS Guardian monitors Linux kernel **Pressure Stall Information (PSI)**—specifically `cpu.pressure` `avg10`. PSI measures the exact percentage of time tasks wanted to execute on the CPU but were delayed due to lack of compute capacity. It is a genuine, noise-free starvation signal.

### 2. Hybrid Control: Reactive PID + Pre-emptive Forecasting
* **Closed-Loop PID Control**: Instead of coarse threshold cuts, OS Guardian employs a tuned Proportional-Integral-Derivative (PID) controller. Proportional action scales with error magnitude, derivative action counters fast-rising spikes, and integral action eliminates steady-state offsets.
* **Clamping Anti-Windup**: Eliminates integral saturation during prolonged periods of normal operation, ensuring the controller responds immediately when sudden contention appears.
* **Pre-emptive Load Forecasting**: PSI's 10-second exponential smoothing carries inherent signal latency. OS Guardian compensates for this by running a short-horizon linear trend forecaster (`LoadPredictor`). If projected pressure exceeds safety thresholds, it pre-emptively clamps batch workloads before real-time latency degrades.

### 3. Starvation Floors & Weighted Max-Min Fairness (Water-Filling)
* **Starvation Floor**: Every batch job has an inviolable lower bound (`min_cpu_quota_us`, typically 5% of a core), preventing deadlocks and heartbeat timeouts.
* **Weighted Water-Filling**: Periodic rebalancing (`_rebalance_batch_groups`) redistributes residual batch capacity among competing batch groups according to their proportional `cpu.weight`, guaranteeing fair-share allocation without drift.

### 4. Transparent, Explainable Incident Reporting
No opaque "black-box" decision making. OS Guardian writes a structured JSONL event log with dead-band filtering (preventing log spam while preserving precision). It auto-generates human-readable Markdown incident reports that trace every single quota adjustment directly to kernel PSI events.

### 5. Dual-Backend Architecture
* **Real Backend (`RealCgroupBackend`)**: Directly interacts with `/sys/fs/cgroup` control files on Linux.
* **Simulated Backend (`SimulatedCgroupBackend`)**: Emulates kernel contention using an in-memory weighted max-min water-filling engine. Enables full development, algorithmic verification, and unit testing on any platform (including Windows and macOS) without root privileges.

---

## 🛠️ Technologies & Algorithms Used

* **Languages & Core Libraries**:
  * **Python 3.10+**: Core daemon, controllers, and harnesses.
  * **PyYAML**: Strict configuration validation for group topologies, thresholds, and controller gains.
  * **NumPy**: Linear trend fitting and numerical array computations.
* **Operating System Primitives**:
  * **Linux cgroups v2**: `/sys/fs/cgroup/` (`cpu.max`, `cpu.weight`, `cgroup.subtree_control`, `cgroup.procs`).
  * **Linux Kernel PSI (Pressure Stall Information)**: Kernel telemetry via `/proc/pressure/cpu` and per-cgroup `cpu.pressure`.
* **Control Theory & Mathematical Algorithms**:
  * **PID Control with Clamping Anti-Windup**: Prevents actuator saturation and overshoot while maintaining stability.
  * **Linear Regression Extrapolation**: Short-horizon trend forecaster acting as a predictive feed-forward element.
  * **Max-Min Fair Share (Water-Filling Algorithm)**: Bottleneck capacity redistribution across non-uniform demand vectors.
* **Monitoring, Visualization & Testing**:
  * **Streamlit & Plotly**: Live dark-themed telemetry dashboard with real-time pressure gauges and time-series quota charts.
  * **Pytest**: 23 comprehensive unit tests covering parsing, PID dynamics, anti-windup, fairness algorithms, and simulated contention.

---

## 🔄 System Architecture & Workflow

```
                               ┌─────────────────────────────────────────────────────────────┐
                               │                    Governor Daemon Loop                     │
                               │                                                             │
  /sys/fs/cgroup/              │   1. Telemetry Ingestion                                    │
  [cgroup]/cpu.pressure  ────► │      Snapshot cgroup PSI (avg10, avg60, memory)             │
  (or Simulated PSI)           │                           │                                 │
                               │                           ▼                                 │
                               │   2. Dual Decision Pipeline                                 │
                               │      ├── Predictive Step: Linear regression trend forecast  │
                               │      └── Reactive Step: PID controller error evaluation     │
                               │                           │                                 │
                               │                           ▼                                 │
                               │   3. Quota Calculation & Fair Allocation                    │
                               │      ├── Calculate new batch quota fraction                 │
                               │      ├── Apply starvation floor clamping (>= 5% core)       │
                               │      └── Periodic Weighted Water-Filling rebalancing        │
                               │                           │                                 │
                               │                           ▼                                 │
  /sys/fs/cgroup/              │   4. Actuation & Enforcement                                │
  [batch]/cpu.max        ◄──── │      Write new cpu.max limits to cgroup backend             │
                               │                           │                                 │
                               │                           ▼                                 │
                               │   5. Observability & Explanation                            │
                               │      ├── EventLog (dead-band filtered) ──► events.jsonl     │
                               │      └── Real-time snapshot ──────────────► metrics.json    │
                               └───────────────────────────┬─────────────────────────────────┘
                                                           │
                                ┌──────────────────────────┴──────────────────────────┐
                                │                                                     │
                                ▼                                                     ▼
                  ┌───────────────────────────┐                         ┌───────────────────────────┐
                  │ Streamlit Live Dashboard  │                         │ Incident Report Generator │
                  │ - PSI Gauges              │                         │ - Chronological timeline  │
                  │ - Pressure vs Quota Graph │                         │ - Action breakdown        │
                  │ - Live Event Stream       │                         │ - Plain-English Markdown  │
                  └───────────────────────────┘                         └───────────────────────────┘
```

### End-to-End Workflow:
1. **Monitor**: Every control interval (`0.5s`), the governor reads `cpu.pressure` across latency-sensitive and batch groups.
2. **Predict**: The `LoadPredictor` samples recent readings. If a steep rising slope indicates impending pressure that will breach setpoints, it triggers an early pre-emptive throttle.
3. **Control**: The `PIDController` computes the error between observed PSI and target PSI (`psi_target_avg10: 5.0%`). If error is positive, batch quota is throttled proportionally; if negative, quota is relaxed.
4. **Rebalance**: Every 10 ticks, residual quota across multiple batch tasks is redistributed via the weighted water-filling algorithm based on each group's `weight`.
5. **Actuate**: Safe limits (above `min_cpu_quota_us`) are committed to `cpu.max`.
6. **Report**: Significant transitions are recorded in `events.jsonl` and rendered on the live Streamlit dashboard and in post-run incident reports.

---

## 📁 Project Structure

```text
os-guardian/
├── governor/                  # Core control daemon and algorithms
│   ├── cgroup_backend.py      # Real Linux cgroups v2 & in-memory simulated backends
│   ├── cgroup_manager.py      # Domain abstraction (fractional core quotas, snapshots)
│   ├── config.py              # YAML configuration loading & dataclass models
│   ├── daemon.py              # Main control loop orchestrator
│   ├── events.py              # JSONL structured event logger with dead-band filtering
│   ├── fairness.py            # Weighted max-min fair-share water-filling algorithm
│   ├── pid_controller.py      # Discrete PID controller with anti-windup clamping
│   ├── predictor.py           # Linear regression load forecaster
│   └── psi_parser.py          # PSI (cpu.pressure / memory.pressure) parser
│
├── workloads/                 # Standalone workloads for real & test benchmarks
│   ├── latency_service.py     # HTTP service + load generator measuring p50/p99 latency
│   └── batch_job.py           # Multi-threaded synthetic CPU-bound worker pool
│
├── benchmarking/              # Evaluation suites & report generator
│   ├── harness.py             # Simulated benchmark harness (no root required)
│   ├── real_mode_harness.py   # Real-mode process orchestration benchmark (needs root)
│   └── report_generator.py    # Generates reproducible Markdown incident reports
│
├── dashboard/                 # Real-time web UI
│   └── app.py                 # Streamlit dashboard with live gauges & event feed
│
├── config/                    # Configuration profiles
│   └── groups.example.yaml    # Declarative specification of cgroup roles and gains
│
├── tests/                     # Comprehensive test suite (23 unit tests)
│   ├── test_cgroup_backend_simulated.py
│   ├── test_fairness.py
│   ├── test_pid_controller.py
│   ├── test_predictor.py
│   └── test_psi_parser.py
│
├── scripts/                   # Helper automation scripts
│   ├── run_demo.sh            # Starts daemon + dashboard in simulated mode
│   ├── run_benchmark.sh       # Runs baseline-vs-governor comparison
│   └── setup_cgroups.sh       # One-time Linux cgroups v2 filesystem hierarchy setup
│
├── results/                   # Benchmark metrics and generated reports
│   ├── benchmark_simulated.json
│   └── incident_report.md
│
├── docs/                      # Technical deep-dives
│   └── ARCHITECTURE.md        # Mathematical trade-offs, gain tuning & viva questions
│
├── conftest.py                # Pytest discovery configuration
├── requirements.txt           # Python package dependencies
└── README.md                  # Project documentation
```

---

## ⚡ Getting Started & Installation

### Prerequisites
* Python 3.10 or newer (tested on Python 3.12, 3.13, and 3.14).
* Windows, macOS, or Linux for **Simulated Mode**; Linux with root privileges and cgroups v2 for **Real Mode**.

### Installation
Clone the repository and install required packages:
```bash
git clone https://github.com/rishik-16/OS-Guardian.git
cd OS-Guardian
pip install -r requirements.txt
```

---

### 1. Simulated Mode (No Root / Cross-Platform: Windows, macOS, Linux)

Simulated mode verifies the entire control theory pipeline without touching the kernel.

#### Run Unit Tests (23 Passed):
```bash
python -m pytest tests/ -v
```

#### Run the Automated Benchmark:
```bash
python -m benchmarking.harness --config config/groups.example.yaml --duration 60 --out results/benchmark_simulated.json
```

#### Run the Governor Daemon (Demo Scenario):
```bash
python -m governor.daemon --mode simulated --demo-scenario \
    --config config/groups.example.yaml \
    --events-log events.jsonl --metrics-file metrics.json
```

#### Launch the Live Dashboard:
In a separate terminal:
```bash
streamlit run dashboard/app.py
```

#### Generate a Post-Mortem Incident Report:
```bash
python -m benchmarking.report_generator --events-log events.jsonl --out results/incident_report.md
```

---

### 2. Real Mode (Linux + Root + cgroups v2)

Real mode enforces CPU limits on genuine Linux processes.

#### 1. Verify cgroups v2 Mount
```bash
stat -fc %T /sys/fs/cgroup
# Output must be: cgroup2fs
```

#### 2. Initialize cgroup Hierarchy (One-time)
```bash
sudo ./scripts/setup_cgroups.sh
```

#### 3. Terminal 1 — Start Governor Daemon
```bash
sudo python3 -m governor.daemon --mode real --config config/groups.example.yaml
```

#### 4. Terminal 2 — Start Latency-Sensitive Service
```bash
sudo python3 -m workloads.latency_service --port 8765 \
    --cgroup-path /sys/fs/cgroup/os-guardian/web-api
```

#### 5. Terminal 3 — Start Heavy Batch Workload
```bash
sudo python3 -m workloads.batch_job --duration 120 \
    --cgroup-path /sys/fs/cgroup/os-guardian/batch-etl
```

#### 6. Terminal 4 — Evaluate Response Latency
```bash
python3 -c "from workloads.latency_service import load_generate; print(load_generate(8765, duration=60, rate_per_sec=20))"
```

#### 7. Terminal 5 — View Live Dashboard
```bash
streamlit run dashboard/app.py
```

---

## 📊 Benchmark Results

Under heavy CPU contention (a batch job demanding 1.2+ cores alongside a 0.65-core latency-sensitive service on a constrained CPU allocation):

| Metric | Baseline (No Governor) | With OS Guardian | Impact / Improvement |
|---|---|---|---|
| **Median Latency (p50)** | **~35.2 ms** | **~19.5 ms** | **44.6% reduction in latency** |
| **99th Percentile (p99)** | **~35.8 ms** | **~25.6 ms** | **28.5% reduction in tail latency** |
| **Peak CPU Pressure (`avg10`)** | **~23.1%** | **~12.3%** | **46.8% reduction in thread stall time** |
| **Batch Starvation** | Uncontrolled | Controlled (`min_cpu_quota_us`) | Zero starvation; guaranteed execution floor |

> **Note on Tail Latency (p99):** In short benchmark runs, p99 is influenced by the initial transient phase before the first throttle triggers. In long-running production environments, the steady-state p50 and p99 converge toward the protected baseline.

---

## 📈 Live Dashboard & Incident Reporting

### Streamlit Live Dashboard
* **Dynamic PSI Gauges**: Color-coded gauges displaying real-time `cpu.pressure` (Green: `<5%`, Amber: `5-15%`, Red: `>15%`).
* **Pressure Over Time**: Multi-trace line chart tracking latency-sensitive and batch group pressure curves.
* **Live Event Stream**: Real-time audit trail of `predictive_throttle`, `throttle`, `relax`, and `fairness_rebalance` events.

### Automated Incident Report (`results/incident_report.md`)
Generated automatically from `events.jsonl`, providing a timeline suitable for post-mortems and grading reviews:
```markdown
# OS Guardian Incident Report

Window: `18:45:10` -> `18:47:18`  |  14 events logged.

## Summary
- predictive_throttle: 5
- throttle: 5
- group_created: 2
- daemon_start: 1
- daemon_stop: 1

## Timeline
- `18:45:10` Registered group **web-api** (role=latency_sensitive, weight=100).
- `18:45:10` Registered group **batch-etl** (role=batch, weight=100).
- `18:45:10` Governor daemon started (interval=0.5s).
- `18:45:21` Pre-emptively throttled **batch-etl**: forecast pressure on web-api was 9.38% (above threshold), new quota 2.865 cores.
- `18:45:22` Throttled **batch-etl**: web-api pressure was 7.77%, new quota 2.690 cores.
```

---

## 🔬 Known Limitations & Future Scope

* **Multicore & NUMA Topologies**: The simulation backend models a normalized single core. A natural extension is multi-socket, NUMA-aware core binding (`cpuset.cpus`).
* **Machine Learning Forecaster**: The current trend predictor uses linear regression over a rolling window. Future iterations could integrate an autoregressive or lightweight sequence model trained on cluster telemetry.
* **Rootless Systemd Unit Delegation**: Adding support for rootless operation via `systemd` user service scopes and delegated cgroup controllers.

---

## 📄 License
This project is released under the **MIT License**.
