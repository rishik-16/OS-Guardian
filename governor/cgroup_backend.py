"""Backends for cgroups v2 interaction.

Two implementations sharing the same method surface:

- RealCgroupBackend: reads/writes actual files under /sys/fs/cgroup.
  Requires Linux with cgroups v2 mounted and root privileges. This is
  what the graded benchmark run and the viva demo should use.

- SimulatedCgroupBackend: mirrors the same operations against an
  in-memory model instead of the kernel, with a pressure model driven
  by weighted_water_fill (governor.fairness) so simulated PSI reflects
  real cross-group contention -- a group under an unlimited quota can
  still show pressure if another group is starving it of the shared
  core, not just when its own cpu.max is tight. Used for development,
  unit tests, and no-root demos; swap in RealCgroupBackend for the
  rigorous run.

Both raise CgroupError on failure so calling code doesn't need to know
which backend it's talking to.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from governor.fairness import weighted_water_fill
from governor.psi_parser import read_psi_file


class CgroupError(RuntimeError):
    """Raised when a cgroup operation fails on either backend."""


class RealCgroupBackend:
    """Talks to the real Linux cgroups v2 filesystem. Needs root."""

    def __init__(self, base_path: str = "/sys/fs/cgroup", parent: str = "os-guardian"):
        self.base_path = base_path
        self.parent = parent
        self._check_environment()

    def _check_environment(self) -> None:
        controllers_file = os.path.join(self.base_path, "cgroup.controllers")
        if not os.path.exists(controllers_file):
            raise CgroupError(
                f"{self.base_path} does not look like a cgroups v2 mount "
                f"(missing cgroup.controllers). Run `stat -fc %T {self.base_path}` -- "
                "it should print 'cgroup2fs'. See README.md for setup."
            )
        if os.geteuid() != 0:
            raise CgroupError(
                "RealCgroupBackend needs root to write cgroup control files. "
                "Run with sudo, or use --mode simulated for development."
            )

    def _group_path(self, name: str) -> str:
        return os.path.join(self.base_path, self.parent, name)

    def _write(self, path: str, value: str) -> None:
        try:
            with open(path, "w") as f:
                f.write(value)
        except OSError as exc:
            raise CgroupError(f"failed writing {path}: {exc}") from exc

    def create_group(self, name: str) -> None:
        parent_path = os.path.join(self.base_path, self.parent)
        os.makedirs(parent_path, exist_ok=True)
        # Enable controllers for children at both the root and the parent
        # slice; re-enabling an already-enabled controller is harmless.
        for subtree in (
            os.path.join(self.base_path, "cgroup.subtree_control"),
            os.path.join(parent_path, "cgroup.subtree_control"),
        ):
            try:
                self._write(subtree, "+cpu +memory +io")
            except CgroupError:
                pass
        os.makedirs(self._group_path(name), exist_ok=True)

    def delete_group(self, name: str) -> None:
        try:
            os.rmdir(self._group_path(name))
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise CgroupError(
                f"could not remove {self._group_path(name)} (are all processes gone?): {exc}"
            ) from exc

    def set_cpu_max(self, name: str, quota_us: int | None, period_us: int = 100_000) -> None:
        value = f"max {period_us}" if quota_us is None else f"{quota_us} {period_us}"
        self._write(os.path.join(self._group_path(name), "cpu.max"), value)

    def set_cpu_weight(self, name: str, weight: int) -> None:
        weight = max(1, min(10_000, weight))
        self._write(os.path.join(self._group_path(name), "cpu.weight"), str(weight))

    def set_memory_high(self, name: str, num_bytes: int | None) -> None:
        value = "max" if num_bytes is None else str(num_bytes)
        self._write(os.path.join(self._group_path(name), "memory.high"), value)

    def add_process(self, name: str, pid: int) -> None:
        self._write(os.path.join(self._group_path(name), "cgroup.procs"), str(pid))

    def read_cpu_pressure(self, name: str) -> dict:
        return read_psi_file(os.path.join(self._group_path(name), "cpu.pressure"))

    def read_memory_pressure(self, name: str) -> dict:
        return read_psi_file(os.path.join(self._group_path(name), "memory.pressure"))

    def read_memory_current(self, name: str) -> int:
        path = os.path.join(self._group_path(name), "memory.current")
        try:
            with open(path) as f:
                return int(f.read().strip())
        except (FileNotFoundError, ValueError):
            return 0

    def tick(self, dt_seconds: float) -> None:
        pass  # no-op: the real kernel keeps PSI up to date on its own


@dataclass
class _SimGroup:
    name: str
    quota_us: int | None = None
    period_us: int = 100_000
    weight: int = 100
    memory_high: int | None = None
    demand: float = 0.0  # cores the workload currently wants, 0..N
    last_actual_share: float = 0.0
    ewma10: float = 0.0
    ewma60: float = 0.0
    ewma300: float = 0.0
    total_stall_us: int = 0
    procs: list = field(default_factory=list)


class SimulatedCgroupBackend:
    """No-root stand-in for RealCgroupBackend with a real contention model.

    A group's "demand" (set_simulated_demand) is how much CPU its
    workload wants, in units of one core. Each tick(), every group's
    entitlement is its demand capped by its own cpu.max, and the shared
    `total_capacity` (default one core) is then split across all
    entitlements with weighted_water_fill -- so a group can experience
    pressure either because its own quota is tight, or because another
    group is winning the shared core, exactly like real contention.
    """

    def __init__(self, total_capacity: float = 1.0):
        self.total_capacity = total_capacity
        self._groups: dict[str, _SimGroup] = {}

    def create_group(self, name: str) -> None:
        self._groups.setdefault(name, _SimGroup(name=name))

    def delete_group(self, name: str) -> None:
        self._groups.pop(name, None)

    def _require(self, name: str) -> _SimGroup:
        if name not in self._groups:
            raise CgroupError(f"unknown simulated group: {name}")
        return self._groups[name]

    def set_cpu_max(self, name: str, quota_us: int | None, period_us: int = 100_000) -> None:
        g = self._require(name)
        g.quota_us, g.period_us = quota_us, period_us

    def set_cpu_weight(self, name: str, weight: int) -> None:
        self._require(name).weight = max(1, min(10_000, weight))

    def set_memory_high(self, name: str, num_bytes: int | None) -> None:
        self._require(name).memory_high = num_bytes

    def add_process(self, name: str, pid: int) -> None:
        self._require(name).procs.append(pid)

    def set_simulated_demand(self, name: str, demand_fraction: float) -> None:
        """Declare how much CPU (in cores) this group's workload wants."""
        self._require(name).demand = max(0.0, demand_fraction)

    def tick(self, dt_seconds: float) -> None:
        entitlements = {}
        for name, g in self._groups.items():
            own_cap = g.demand if g.quota_us is None else (g.quota_us / g.period_us)
            entitlements[name] = min(g.demand, own_cap) if g.demand > 0 else 0.0

        active = {k: v for k, v in entitlements.items() if v > 0}
        weights = {k: self._groups[k].weight for k in active}
        actual = weighted_water_fill(active, weights, self.total_capacity)

        for name, g in self._groups.items():
            got = actual.get(name, 0.0)
            g.last_actual_share = got
            if g.demand <= 0:
                instantaneous = 0.0
            else:
                shortfall = max(0.0, g.demand - got)
                instantaneous = min(100.0, (shortfall / g.demand) * 100.0)
            g.ewma10 += (instantaneous - g.ewma10) * min(1.0, dt_seconds / 10.0)
            g.ewma60 += (instantaneous - g.ewma60) * min(1.0, dt_seconds / 60.0)
            g.ewma300 += (instantaneous - g.ewma300) * min(1.0, dt_seconds / 300.0)
            g.total_stall_us += int(instantaneous / 100.0 * dt_seconds * 1_000_000)

    def read_cpu_pressure(self, name: str) -> dict:
        g = self._groups.get(name)
        if g is None:
            return {"some": {"avg10": 0.0, "avg60": 0.0, "avg300": 0.0, "total": 0}}
        return {
            "some": {
                "avg10": round(g.ewma10, 2),
                "avg60": round(g.ewma60, 2),
                "avg300": round(g.ewma300, 2),
                "total": g.total_stall_us,
            }
        }

    def read_memory_pressure(self, name: str) -> dict:
        # Not modelled separately in simulated mode; real mode reads this
        # straight from the kernel's own memory.pressure file.
        return {"some": {"avg10": 0.0, "avg60": 0.0, "avg300": 0.0, "total": 0}}

    def read_memory_current(self, name: str) -> int:
        return 0
