#!/usr/bin/env bash
# No-root quick demo: runs the governor daemon in simulated mode with a
# scripted contention pattern, then launches the dashboard. Good for a
# classroom demo or quick sanity check; use scripts/run_benchmark.sh
# --mode real (on real cgroups v2 + sudo) for the graded numbers.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -f events.jsonl metrics.json

echo "Starting OS Guardian daemon (simulated mode, scripted contention)..."
python3 -m governor.daemon --mode simulated --demo-scenario \
    --config config/groups.example.yaml \
    --events-log events.jsonl --metrics-file metrics.json &
DAEMON_PID=$!
trap 'kill "$DAEMON_PID" 2>/dev/null || true' EXIT

sleep 1
echo "Daemon running (pid $DAEMON_PID). Launching dashboard -- Ctrl+C to stop both."
streamlit run dashboard/app.py
