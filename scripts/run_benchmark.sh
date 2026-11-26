#!/usr/bin/env bash
# Runs the baseline-vs-governor benchmark.
#
#   ./scripts/run_benchmark.sh            -- simulated, no root, ~seconds
#   sudo ./scripts/run_benchmark.sh --real -- real cgroups v2, needs root
#                                             and scripts/setup_cgroups.sh
#                                             to have been run once already
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results

if [ "${1:-}" = "--real" ]; then
    echo "Running REAL-mode benchmark (actual processes, real cgroups v2)..."
    python3 -m benchmarking.real_mode_harness --config config/groups.example.yaml \
        --duration 60 --out results/benchmark_real.json
else
    echo "Running SIMULATED benchmark (no root needed)..."
    python3 -m benchmarking.harness --config config/groups.example.yaml \
        --out results/benchmark_simulated.json
fi

echo
echo "Results saved under results/"
