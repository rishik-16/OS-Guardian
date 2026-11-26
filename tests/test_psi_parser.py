from governor.psi_parser import avg10, parse_psi


def test_parse_psi_basic():
    content = "some avg10=2.04 avg60=0.75 avg300=0.40 total=157656722\n"
    result = parse_psi(content)
    assert result["some"]["avg10"] == 2.04
    assert result["some"]["total"] == 157656722.0


def test_parse_psi_with_full_line():
    content = (
        "some avg10=5.10 avg60=3.20 avg300=1.10 total=900\n"
        "full avg10=1.00 avg60=0.50 avg300=0.10 total=200\n"
    )
    result = parse_psi(content)
    assert "some" in result and "full" in result
    assert result["full"]["avg10"] == 1.00


def test_parse_psi_empty():
    assert parse_psi("") == {}


def test_avg10_missing_line_defaults_to_zero():
    assert avg10({}, "some") == 0.0
