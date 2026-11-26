"""YAML config loading for group roles, weights, and controller gains."""
from __future__ import annotations

from dataclasses import dataclass, field

import yaml


@dataclass
class GroupConfig:
    name: str
    role: str  # "latency_sensitive" or "batch"
    weight: int = 100
    initial_cpu_quota_us: int | None = None
    min_cpu_quota_us: int = 50_000  # starvation floor: never throttle below this
    psi_target_avg10: float = 5.0   # only meaningful for latency_sensitive groups


@dataclass
class PIDConfig:
    kp: float = 0.05
    ki: float = 0.01
    kd: float = 0.02


@dataclass
class PredictorConfig:
    window_size: int = 10
    forecast_steps: int = 3
    trigger_threshold: float = 8.0


@dataclass
class GovernorConfig:
    parent_cgroup: str
    control_interval_seconds: float
    groups: list[GroupConfig] = field(default_factory=list)
    pid: PIDConfig = field(default_factory=PIDConfig)
    predictor: PredictorConfig = field(default_factory=PredictorConfig)

    def latency_sensitive_groups(self) -> list[GroupConfig]:
        return [g for g in self.groups if g.role == "latency_sensitive"]

    def batch_groups(self) -> list[GroupConfig]:
        return [g for g in self.groups if g.role == "batch"]


def load_config(path: str) -> GovernorConfig:
    with open(path) as f:
        raw = yaml.safe_load(f)

    groups = [GroupConfig(**g) for g in raw.get("groups", [])]
    pid = PIDConfig(**raw.get("pid", {}))
    predictor = PredictorConfig(**raw.get("predictor", {}))

    return GovernorConfig(
        parent_cgroup=raw.get("parent_cgroup", "os-guardian"),
        control_interval_seconds=raw.get("control_interval_seconds", 0.5),
        groups=groups,
        pid=pid,
        predictor=predictor,
    )
