"""Lightweight predictive layer: forecasts near-future pressure from a
short rolling window, so the governor can start throttling before PSI
itself crosses the danger threshold instead of reacting after the fact.

Deliberately simple (windowed linear regression, not a trained model) --
interpretable, needs no training step or dataset, and a two-month
project doesn't need anything heavier to show real benefit over a
purely reactive PID loop. A learned sequence model is a natural
"future work" extension worth naming in the report.
"""
from __future__ import annotations

from collections import deque

import numpy as np


class LoadPredictor:
    def __init__(self, window_size: int = 10, forecast_steps: int = 3):
        self.window_size = window_size
        self.forecast_steps = forecast_steps
        self._samples: deque[float] = deque(maxlen=window_size)

    def add_sample(self, value: float) -> None:
        self._samples.append(value)

    def predict_next(self) -> float:
        """Forecast the value `forecast_steps` ticks ahead.

        Falls back to the last observed sample until there are enough
        points to fit a trend line, to avoid wild extrapolation from
        one or two noisy samples.
        """
        n = len(self._samples)
        if n == 0:
            return 0.0
        if n < 3:
            return self._samples[-1]

        x = np.arange(n)
        y = np.array(self._samples)
        slope, intercept = np.polyfit(x, y, 1)
        forecast = intercept + slope * (n - 1 + self.forecast_steps)
        return max(0.0, float(forecast))

    def trend(self) -> float:
        """Positive: rising. Negative: falling. Zero: flat or too little data."""
        if len(self._samples) < 3:
            return 0.0
        x = np.arange(len(self._samples))
        y = np.array(self._samples)
        slope, _ = np.polyfit(x, y, 1)
        return float(slope)
