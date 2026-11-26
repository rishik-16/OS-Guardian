"""OS Guardian live dashboard.

Reads metrics.json + events.jsonl written by a running governor daemon
(real or simulated mode) and renders live pressure gauges, a
quota/pressure timeline, and a plain-English event feed. Run the
daemon in one terminal, this dashboard in another:

    python -m governor.daemon --mode simulated --demo-scenario \
        --config config/groups.example.yaml \
        --events-log events.jsonl --metrics-file metrics.json

    streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
import time
from collections import defaultdict, deque

import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh

from governor.events import EventLog

st.set_page_config(page_title="OS Guardian", page_icon="\U0001F6E1\uFE0F", layout="wide")

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600;700&family=Inter:wght@400;500;600&display=swap');
html, body, [class*="css"]  { font-family: 'Inter', sans-serif; }
[data-testid="stMetricValue"] { font-family: 'JetBrains Mono', monospace; }
.stApp { background-color: #0B0F14; }
section[data-testid="stSidebar"] { background-color: #0E141B; }
.og-card {
    background-color: #131A22;
    border: 1px solid #232D38;
    border-radius: 10px;
    padding: 0.9rem 1.1rem;
    margin-bottom: 0.8rem;
}
.og-mono { font-family: 'JetBrains Mono', monospace; }
.og-event {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.82rem;
    color: #8B98A5;
    border-left: 2px solid #232D38;
    padding-left: 0.6rem;
    margin-bottom: 0.35rem;
}
.og-event.throttle { border-left-color: #E8544B; color: #E6EDF3; }
.og-event.relax { border-left-color: #4FD1C5; color: #E6EDF3; }
.og-event.predictive_throttle { border-left-color: #F2B84B; color: #E6EDF3; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

st.sidebar.title("\U0001F6E1\uFE0F OS Guardian")
events_path = st.sidebar.text_input("Events log", "events.jsonl")
metrics_path = st.sidebar.text_input("Metrics file", "metrics.json")
refresh_ms = st.sidebar.slider("Refresh interval (ms)", 500, 5000, 1000, step=500)
st_autorefresh(interval=refresh_ms, key="og_refresh")

st.title("Real-time resource governor")
st.caption("Live cgroups v2 PSI, throttle actions, and fairness rebalancing.")


def load_metrics(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"timestamp": None, "groups": {}}


def gauge(name: str, value: float) -> go.Figure:
    color = "#4FD1C5" if value < 5 else ("#F2B84B" if value < 15 else "#E8544B")
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": "%", "font": {"color": "#E6EDF3", "family": "JetBrains Mono"}},
        gauge={
            "axis": {"range": [0, 100], "tickcolor": "#8B98A5"},
            "bar": {"color": color},
            "bgcolor": "#131A22",
            "borderwidth": 0,
            "steps": [
                {"range": [0, 5], "color": "#16321F"},
                {"range": [5, 15], "color": "#33290F"},
                {"range": [15, 100], "color": "#33161A"},
            ],
        },
        title={"text": f"{name} \u00b7 cpu.pressure avg10", "font": {"color": "#8B98A5", "size": 13}},
    ))
    fig.update_layout(
        height=220, margin=dict(l=20, r=20, t=40, b=10),
        paper_bgcolor="rgba(0,0,0,0)", font={"color": "#E6EDF3"},
    )
    return fig


metrics = load_metrics(metrics_path)
groups = metrics.get("groups", {})

if not groups:
    st.info(
        "Waiting for the governor daemon to start writing metrics -- run "
        "`python -m governor.daemon --mode simulated --demo-scenario` in another terminal."
    )
else:
    cols = st.columns(len(groups))
    for col, (name, g) in zip(cols, groups.items()):
        with col:
            st.plotly_chart(gauge(name, g["cpu_pressure_avg10"]), use_container_width=True)
            quota = g["quota_fraction"]
            quota_str = "unlimited" if quota is None else f"{quota:.2f} cores"
            st.markdown(
                f'<div class="og-card"><b>{name}</b><br>'
                f'<span style="color:#8B98A5">role</span> {g["role"]}<br>'
                f'<span style="color:#8B98A5">quota</span> '
                f'<span class="og-mono">{quota_str}</span></div>',
                unsafe_allow_html=True,
            )

# Rolling history for the timeline chart, kept across autorefreshes.
if "history" not in st.session_state:
    st.session_state.history = defaultdict(lambda: deque(maxlen=200))
if metrics.get("timestamp"):
    for name, g in groups.items():
        st.session_state.history[name].append((metrics["timestamp"], g["cpu_pressure_avg10"]))

if st.session_state.history:
    fig = go.Figure()
    palette = ["#4FD1C5", "#F2B84B", "#E8544B", "#8B98A5"]
    for i, (name, points) in enumerate(st.session_state.history.items()):
        if not points:
            continue
        xs = [time.strftime("%H:%M:%S", time.localtime(p[0])) for p in points]
        ys = [p[1] for p in points]
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines", name=name,
            line=dict(color=palette[i % len(palette)], width=2),
        ))
    fig.update_layout(
        height=280, margin=dict(l=20, r=20, t=30, b=20),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#131A22",
        font={"color": "#E6EDF3", "family": "JetBrains Mono"},
        legend={"orientation": "h"}, title="Pressure over time",
        xaxis={"gridcolor": "#232D38"}, yaxis={"gridcolor": "#232D38", "title": "avg10 %"},
    )
    st.plotly_chart(fig, use_container_width=True)

st.subheader("Event feed")
events = EventLog.read_jsonl(events_path)[-40:][::-1]
if not events:
    st.caption("No events yet.")
else:
    for e in events:
        ts = time.strftime("%H:%M:%S", time.localtime(e["timestamp"]))
        st.markdown(
            f'<div class="og-event {e["event_type"]}">{ts} \u00b7 {e["event_type"]} \u00b7 '
            f'{e["group"]} \u00b7 {e.get("details", {})}</div>',
            unsafe_allow_html=True,
        )
