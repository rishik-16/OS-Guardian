"""A small PID controller that turns pressure error into a throttle
adjustment.

Given how far a monitored group's PSI is above its target (the
"error"), it outputs how much to tighten or relax another group's
cpu.max quota. Proportional-only control reacts but overshoots and
oscillates under load spikes; integral action removes steady-state
error but "winds up" during a sustained overload and then overshoots
badly once the overload clears -- so this implementation only
accumulates the integral term while the output isn't already
saturated (classic clamping anti-windup), instead of letting it grow
unbounded and having to slowly unwind later.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PIDController:
    kp: float
    ki: float
    kd: float
    output_min: float
    output_max: float
    setpoint: float = 0.0
    integral_limit: float | None = None  # defaults to the output range if unset

    def __post_init__(self) -> None:
        self._integral: float = 0.0
        self._prev_error: float | None = None
        if self.integral_limit is None:
            self.integral_limit = self.output_max - self.output_min

    def reset(self) -> None:
        self._integral = 0.0
        self._prev_error = None

    def update(self, measurement: float, dt: float) -> float:
        """Feed one measurement, get the controller's new output.

        Positive error (measurement above setpoint) with positive gains
        produces positive output -- callers use that sign to mean
        "throttle more"; negative output means "relax".
        """
        if dt <= 0:
            dt = 1e-6
        error = measurement - self.setpoint

        provisional_integral = self._integral + error * dt
        limit = self.integral_limit
        provisional_integral = max(-limit, min(limit, provisional_integral))

        derivative = 0.0
        if self._prev_error is not None:
            derivative = (error - self._prev_error) / dt

        raw_output = self.kp * error + self.ki * provisional_integral + self.kd * derivative
        output = max(self.output_min, min(self.output_max, raw_output))

        # Clamping anti-windup: only commit the integral update if we're
        # not saturated, or if the error would pull us back off the rail.
        saturated_high = raw_output > self.output_max
        saturated_low = raw_output < self.output_min
        if not (saturated_high and error > 0) and not (saturated_low and error < 0):
            self._integral = provisional_integral

        self._prev_error = error
        return output
