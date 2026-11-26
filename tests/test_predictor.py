from governor.predictor import LoadPredictor


def test_predict_next_on_rising_linear_trend():
    predictor = LoadPredictor(window_size=10, forecast_steps=2)
    for v in [1, 2, 3, 4, 5, 6]:
        predictor.add_sample(v)
    forecast = predictor.predict_next()
    # Trend is +1/step; 2 steps past the last point (6) should land near 8.
    assert 7.0 <= forecast <= 9.0


def test_predict_next_falls_back_with_few_samples():
    predictor = LoadPredictor()
    predictor.add_sample(42.0)
    assert predictor.predict_next() == 42.0


def test_predict_next_never_negative():
    predictor = LoadPredictor()
    for v in [5, 4, 3, 2, 1]:
        predictor.add_sample(v)
    assert predictor.predict_next() >= 0.0


def test_trend_sign_matches_direction():
    rising = LoadPredictor()
    for v in [1, 2, 3, 4, 5]:
        rising.add_sample(v)
    falling = LoadPredictor()
    for v in [5, 4, 3, 2, 1]:
        falling.add_sample(v)
    assert rising.trend() > 0
    assert falling.trend() < 0
