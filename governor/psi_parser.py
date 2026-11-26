"""Parser for Linux PSI (Pressure Stall Information) files.

PSI files (cpu.pressure, memory.pressure, io.pressure under cgroups v2)
expose lines that look like:

    some avg10=2.04 avg60=0.75 avg300=0.40 total=157656722
    full avg10=0.00 avg60=0.00 avg300=0.00 total=0

cpu.pressure normally only exposes the `some` line (a stalled task
blocks the whole cgroup's CPU progress, so a separate `full` line isn't
meaningful there on most kernels). memory.pressure and io.pressure
expose both `some` and `full`. This parser doesn't assume either line
is present -- it just reads whatever key=value pairs exist, which
keeps it correct across kernel versions and controllers without
hardcoding assumptions that could silently break on a different box.
"""
from __future__ import annotations

PSILine = dict[str, float]


def parse_psi(content: str) -> dict[str, PSILine]:
    """Parse raw PSI file content into {'some': {...}, 'full': {...}}.

    avg10/avg60/avg300 are floats (percent of walltime stalled).
    `total` is accumulated stall time in microseconds.
    """
    result: dict[str, PSILine] = {}
    for line in content.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        label, fields = parts[0], parts[1:]
        values: PSILine = {}
        for field in fields:
            if "=" not in field:
                continue
            key, _, raw_value = field.partition("=")
            try:
                values[key] = float(raw_value)
            except ValueError:
                continue
        result[label] = values
    return result


def read_psi_file(path: str) -> dict[str, PSILine]:
    """Read and parse a PSI file from disk. Returns {} if unreadable
    (missing file, no permission, controller not enabled, etc.) so
    callers never have to special-case a missing cgroup file.
    """
    try:
        with open(path, "r") as f:
            return parse_psi(f.read())
    except (FileNotFoundError, PermissionError, OSError):
        return {}


def avg10(psi: dict[str, PSILine], line: str = "some") -> float:
    """Convenience accessor: the ~10s running average stall percentage."""
    return psi.get(line, {}).get("avg10", 0.0)
