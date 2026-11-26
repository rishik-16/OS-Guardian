from governor.cgroup_backend import SimulatedCgroupBackend


def test_no_demand_means_no_pressure():
    backend = SimulatedCgroupBackend()
    backend.create_group("a")
    backend.tick(1.0)
    assert backend.read_cpu_pressure("a")["some"]["avg10"] == 0.0


def test_contention_between_two_unlimited_groups_creates_pressure():
    backend = SimulatedCgroupBackend()
    backend.create_group("sensitive")
    backend.create_group("batch")
    backend.set_simulated_demand("sensitive", 0.6)
    backend.set_simulated_demand("batch", 1.2)
    for _ in range(30):
        backend.tick(1.0)
    psi = backend.read_cpu_pressure("sensitive")
    assert psi["some"]["avg10"] > 0.0  # sensitive group is losing out to batch


def test_throttling_batch_relieves_sensitive_pressure():
    backend = SimulatedCgroupBackend()
    backend.create_group("sensitive")
    backend.create_group("batch")
    backend.set_simulated_demand("sensitive", 0.6)
    backend.set_simulated_demand("batch", 1.2)
    for _ in range(30):
        backend.tick(1.0)
    pressure_before = backend.read_cpu_pressure("sensitive")["some"]["avg10"]

    backend.set_cpu_max("batch", quota_us=20_000, period_us=100_000)  # throttle batch to 20%
    for _ in range(30):
        backend.tick(1.0)
    pressure_after = backend.read_cpu_pressure("sensitive")["some"]["avg10"]

    assert pressure_after < pressure_before


def test_unknown_group_read_returns_safe_default_not_exception():
    backend = SimulatedCgroupBackend()
    psi = backend.read_cpu_pressure("does-not-exist")
    assert psi["some"]["avg10"] == 0.0
