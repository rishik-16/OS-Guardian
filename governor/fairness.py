"""Weighted max-min fair-share allocation (progressive filling / "water-filling").

Standard algorithm for splitting a shared, divisible resource among
competing consumers, each with a demand (how much they want) and a
weight (their relative priority). It's the same fairness notion CFS's
own cpu.weight approximates, and the one used to describe "fair"
bandwidth splits in network congestion control.

Used in two places in this project:
1. SimulatedCgroupBackend.tick(), to model realistic cross-group CPU
   contention instead of pretending each group's pressure only depends
   on its own quota.
2. Available standalone for periodic weighted rebalancing logic.
"""
from __future__ import annotations


def weighted_water_fill(
    demands: dict[str, float],
    weights: dict[str, float],
    capacity: float,
) -> dict[str, float]:
    """Return each key's actual allocation under weighted max-min fairness.

    Groups whose demand fits within their weighted share get exactly
    their demand. Capacity they don't use is redistributed, proportional
    to weight, among groups that still want more -- repeated until
    either everyone is satisfied or capacity is exhausted.
    """
    remaining_keys = set(demands)
    allocation = {k: 0.0 for k in demands}
    remaining_capacity = capacity

    if capacity <= 0 or not demands:
        return allocation

    while remaining_keys and remaining_capacity > 1e-9:
        weight_sum = sum(weights.get(k, 1) for k in remaining_keys)
        if weight_sum <= 0:
            break
        satisfied_this_round = set()
        capacity_used_this_round = 0.0
        for k in remaining_keys:
            share = remaining_capacity * (weights.get(k, 1) / weight_sum)
            want = demands[k] - allocation[k]
            take = min(share, want)
            allocation[k] += take
            capacity_used_this_round += take
            if demands[k] - allocation[k] <= 1e-9:
                satisfied_this_round.add(k)
        remaining_capacity -= capacity_used_this_round
        if not satisfied_this_round:
            # Nobody was fully satisfied this round (everyone still wants
            # more but capacity is exhausted) -- stop rather than loop
            # forever chasing a shrinking remainder.
            break
        remaining_keys -= satisfied_this_round

    return allocation
