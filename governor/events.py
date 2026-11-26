"""Event log for governor actions -- the source of truth the incident
report generator and the live dashboard both read from.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from enum import Enum


class EventType(str, Enum):
    GROUP_CREATED = "group_created"
    PRESSURE_ALERT = "pressure_alert"
    THROTTLE = "throttle"
    RELAX = "relax"
    PREDICTIVE_THROTTLE = "predictive_throttle"
    FAIRNESS_REBALANCE = "fairness_rebalance"
    DAEMON_START = "daemon_start"
    DAEMON_STOP = "daemon_stop"


@dataclass
class Event:
    event_type: EventType
    group: str
    details: dict = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["event_type"] = self.event_type.value
        return d


class EventLog:
    """Appends events to memory and, optionally, a JSONL file on disk so
    a dashboard running in a separate process can tail live state.
    """

    def __init__(self, path: str | None = None):
        self.path = path
        self._events: list[Event] = []
        if self.path:
            dirname = os.path.dirname(self.path)
            if dirname:
                os.makedirs(dirname, exist_ok=True)
            open(self.path, "a").close()  # create if missing, never truncate

    def emit(self, event_type: EventType, group: str, **details) -> Event:
        event = Event(event_type=event_type, group=group, details=details)
        self._events.append(event)
        if self.path:
            with open(self.path, "a") as f:
                f.write(json.dumps(event.to_dict()) + "\n")
        return event

    def all(self) -> list[Event]:
        return list(self._events)

    @staticmethod
    def read_jsonl(path: str) -> list[dict]:
        events = []
        try:
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if line:
                        events.append(json.loads(line))
        except FileNotFoundError:
            pass
        return events
