from governor.pid_controller import PIDController


def test_zero_error_gives_zero_output_initially():
    pid = PIDController(kp=1.0, ki=0.0, kd=0.0, output_min=-10, output_max=10, setpoint=5.0)
    out = pid.update(measurement=5.0, dt=1.0)
    assert out == 0.0


def test_positive_error_gives_positive_output_with_positive_kp():
    pid = PIDController(kp=1.0, ki=0.0, kd=0.0, output_min=-10, output_max=10, setpoint=5.0)
    out = pid.update(measurement=8.0, dt=1.0)  # measurement above setpoint
    assert out > 0


def test_negative_error_gives_negative_output():
    pid = PIDController(kp=1.0, ki=0.0, kd=0.0, output_min=-10, output_max=10, setpoint=5.0)
    out = pid.update(measurement=2.0, dt=1.0)  # measurement below setpoint
    assert out < 0


def test_output_respects_bounds():
    pid = PIDController(kp=100.0, ki=0.0, kd=0.0, output_min=-1, output_max=1, setpoint=0.0)
    out = pid.update(measurement=1000.0, dt=1.0)
    assert out == 1.0


def test_integral_accumulates_under_sustained_error():
    pid = PIDController(kp=0.0, ki=1.0, kd=0.0, output_min=-100, output_max=100, setpoint=0.0)
    out1 = pid.update(measurement=1.0, dt=1.0)
    out2 = pid.update(measurement=1.0, dt=1.0)
    assert out2 > out1  # integral term keeps growing under sustained error


def test_recovers_quickly_after_sustained_saturation():
    """The anti-windup check: without it, 50 ticks of huge sustained error
    would leave the integral term enormous, and output would stay pinned
    at the rail for a long time even after the error vanishes. With
    clamping anti-windup, output should drop back to ~0 immediately.
    """
    pid = PIDController(
        kp=0.0, ki=1.0, kd=0.0, output_min=-1, output_max=1, setpoint=0.0, integral_limit=2.0,
    )
    for _ in range(50):
        pid.update(measurement=100.0, dt=1.0)
    out = pid.update(measurement=0.0, dt=1.0)  # error suddenly returns to setpoint
    assert abs(out) < 0.1
