"""Domain-level operations layered on top of a cgroup backend.

Keeps the backend (RealCgroupBackend / SimulatedCgroupBackend) focused
on raw file I/O, and keeps this layer focused on the vocabulary the
control loop actually thinks in: quota as a *fraction of a core*
instead of raw microseconds, and one GroupSnapshot instead of separate
pressure/memory reads scattered through the daemon loop.
"""
from __future__ import annotations

from dataclasses import dataclass

from governor.psi_parser import avg10

DEFAULT_PERIOD_US = 100_000


@dataclass
class GroupSnapshot:
    name: str
    cpu_pressure_avg10: float
    cpu_pressure_avg60: float
    memory_current_bytes: int
    current_quota_fraction: float | None  # None means unlimited


class CgroupManager:
    def __init__(self, backend, groups: list[str]):
        self.backend = backend
        self._quota_fraction: dict[str, float | None] = {name: None for name in groups}
        for name in groups:
            self.backend.create_group(name)

    def set_quota_fraction(self, name: str, fraction: float | None, min_floor: float = 0.05) -> None:
        """fraction=None means unlimited; otherwise clamp to [min_floor, 4.0] cores."""
        if fraction is not None:
            fraction = max(min_floor, min(4.0, fraction))
            quota_us = int(fraction * DEFAULT_PERIOD_US)
        else:
            quota_us = None
        self.backend.set_cpu_max(name, quota_us, DEFAULT_PERIOD_US)
        self._quota_fraction[name] = fraction

    def get_quota_fraction(self, name: str) -> float | None:
        return self._quota_fraction.get(name)

    def set_weight(self, name: str, weight: int) -> None:
        self.backend.set_cpu_weight(name, weight)

    def snapshot(self, name: str) -> GroupSnapshot:
        psi = self.backend.read_cpu_pressure(name)
        return GroupSnapshot(
            name=name,
            cpu_pressure_avg10=avg10(psi, "some"),
            cpu_pressure_avg60=psi.get("some", {}).get("avg60", 0.0),
            memory_current_bytes=self.backend.read_memory_current(name),
            current_quota_fraction=self._quota_fraction.get(name),
        )

    def tick(self, dt_seconds: float) -> None:
        tick_fn = getattr(self.backend, "tick", None)
        if callable(tick_fn):
            tick_fn(dt_seconds)
