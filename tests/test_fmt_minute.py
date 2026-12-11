from ui.widgets import _fmt


def test_fmt_exactly_one_minute():
    assert _fmt(60) == "1:00"


def test_fmt_under_one_minute():
    assert _fmt(59) == "0:59"
    assert _fmt(0) == "0:00"


def test_fmt_over_one_hour_hms():
    assert _fmt(3600) == "1:00:00"
    assert _fmt(3661) == "1:01:01"


def test_fmt_fractional_seconds_truncated():
    # Kommazahl wird abgeschnitten, nicht gerundet
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(60.9) == "1:00"
    assert _fmt(59.99) == "0:59"


def test_fmt_negative_values_clamped_to_zero():
    assert _fmt(-1) == "0:00"
    assert _fmt(-3600.5) == "0:00"
    assert _fmt(-0.5) == "0:00"
