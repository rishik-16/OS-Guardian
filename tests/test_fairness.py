from governor.fairness import weighted_water_fill


def test_equal_weights_equal_demands_split_evenly():
    result = weighted_water_fill({"a": 1.0, "b": 1.0}, {"a": 100, "b": 100}, capacity=1.0)
    assert abs(result["a"] - 0.5) < 1e-6
    assert abs(result["b"] - 0.5) < 1e-6


def test_unused_slack_redistributes_to_hungrier_group():
    result = weighted_water_fill({"a": 0.3, "b": 1.0}, {"a": 100, "b": 100}, capacity=1.0)
    assert abs(result["a"] - 0.3) < 1e-6  # fully satisfied
    assert abs(result["b"] - 0.7) < 1e-6  # gets the rest


def test_higher_weight_gets_larger_share_under_contention():
    result = weighted_water_fill({"a": 1.0, "b": 1.0}, {"a": 300, "b": 100}, capacity=1.0)
    assert result["a"] > result["b"]


def test_never_exceeds_capacity():
    result = weighted_water_fill({"a": 5.0, "b": 5.0}, {"a": 100, "b": 100}, capacity=1.0)
    assert abs(sum(result.values()) - 1.0) < 1e-6


def test_demand_below_capacity_is_fully_met():
    result = weighted_water_fill({"a": 0.2, "b": 0.1}, {"a": 100, "b": 100}, capacity=1.0)
    assert abs(result["a"] - 0.2) < 1e-6
    assert abs(result["b"] - 0.1) < 1e-6
