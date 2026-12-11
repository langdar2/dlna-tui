from ui.widgets import _fmt


def test_fmt_exactly_one_minute():
    assert _fmt(60) == "1:00"


def test_fmt_exactly_one_hour():
    assert _fmt(3600) == "1:00:00"


def test_fmt_truncates_fractional_seconds():
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(60.9) == "1:00"


def test_fmt_clamps_negative_values_to_zero():
    assert _fmt(-5) == "0:00"