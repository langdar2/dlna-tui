from ui.widgets import _fmt


def test_fmt_keeps_mss_below_one_hour():
    assert _fmt(0) == "0:00"
    assert _fmt(59) == "0:59"
    assert _fmt(61) == "1:01"
    assert _fmt(3599) == "59:59"


def test_fmt_switches_to_hms_from_one_hour_on():
    assert _fmt(3600) == "1:00:00"
    assert _fmt(4503) == "1:15:03"


def test_fmt_truncates_fractional_seconds():
    """Kommazahl: Sekunden werden abgeschnitten, 3600.7 ist weiterhin 1:00:00."""
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(61.9) == "1:01"
    assert _fmt(0.5) == "0:00"


def test_fmt_clamps_negative_values_to_zero():
    assert _fmt(-1) == "0:00"
    assert _fmt(-61) == "0:00"
    assert _fmt(-3600.7) == "0:00"
