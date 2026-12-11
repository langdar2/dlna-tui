from ui.widgets import _fmt


def test_fmt_minute():
    assert _fmt(60) == "1:00"


def test_fmt_hour_fractional_seconds():
    # Kommazahl wird abgeschnitten: 3600.7 -> 1:00:00
    assert _fmt(3600.7) == "1:00:00"


def test_fmt_negative_clamped_to_zero():
    assert _fmt(-5) == "0:00"
    assert _fmt(-1.9) == "0:00"
