from ui.widgets import _fmt


def test_fmt_two_minutes():
    assert _fmt(120) == "2:00"


def test_fmt_fractional_seconds():
    # Kommazahl wird abgeschnitten
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(59.9) == "0:59"


def test_fmt_negative_clamped():
    # Negative Werte werden auf 0 geklemmt
    assert _fmt(-5) == "0:00"
