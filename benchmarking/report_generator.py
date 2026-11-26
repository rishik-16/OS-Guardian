"""Turns the raw events.jsonl log into a human-readable incident report
(Markdown). Deliberately template-based rather than an LLM call: the
report has to be reproducible and defensible in a viva, and every
number in it should trace back to one specific logged event.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os

from governor.events import EventLog


def _fmt_time(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _narrate(event: dict) -> str:
    t = _fmt_time(event["timestamp"])
    etype = event["event_type"]
    group = event["group"]
    d = event.get("details", {})

    if etype == "throttle":
        return (f"- `{t}` Throttled **{group}**: {d.get('trigger_group')} pressure was "
                f"{d.get('pressure_avg10')}%, new quota {d.get('new_quota_fraction')} cores.")
    if etype == "relax":
        return (f"- `{t}` Relaxed **{group}**: {d.get('trigger_group')} pressure eased to "
                f"{d.get('pressure_avg10')}%, new quota {d.get('new_quota_fraction')} cores.")
    if etype == "predictive_throttle":
        return (f"- `{t}` Pre-emptively throttled **{group}**: forecast pressure on "
                f"{d.get('trigger_group')} was {d.get('forecast_pressure')}% (above threshold), "
                f"new quota {d.get('new_quota_fraction')} cores.")
    if etype == "fairness_rebalance":
        return f"- `{t}` Rebalanced batch groups by weight: {d.get('allocation')}."
    if etype == "group_created":
        return f"- `{t}` Registered group **{group}** (role={d.get('role')}, weight={d.get('weight')})."
    if etype == "daemon_start":
        return f"- `{t}` Governor daemon started (interval={d.get('interval')}s)."
    if etype == "daemon_stop":
        return f"- `{t}` Governor daemon stopped."
    return f"- `{t}` {etype} on {group}: {d}"


def generate_report(events_path: str) -> str:
    events = EventLog.read_jsonl(events_path)
    if not events:
        return "# OS Guardian Incident Report\n\nNo events recorded.\n"

    lines = ["# OS Guardian Incident Report", ""]
    start, end = _fmt_time(events[0]["timestamp"]), _fmt_time(events[-1]["timestamp"])
    lines.append(f"Window: `{start}` -> `{end}`  |  {len(events)} events logged.\n")

    counts: dict[str, int] = {}
    for e in events:
        counts[e["event_type"]] = counts.get(e["event_type"], 0) + 1
    lines.append("## Summary")
    for etype, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        lines.append(f"- {etype}: {count}")
    lines.append("")

    lines.append("## Timeline")
    for e in events:
        lines.append(_narrate(e))

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a Markdown incident report from events.jsonl")
    parser.add_argument("--events-log", default="events.jsonl")
    parser.add_argument("--out", default="results/incident_report.md")
    args = parser.parse_args()

    report = generate_report(args.events_log)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w") as f:
        f.write(report)
    print(f"Report written to {args.out}")


if __name__ == "__main__":
    main()
