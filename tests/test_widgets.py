from ui.widgets import _fmt


def test_fmt_seconds_under_minute():
    assert _fmt(0) == "0:00"


def test_fmt_59_seconds_still_m_ss():
    assert _fmt(59) == "0:59"


def test_fmt_61_seconds_is_m_ss():
    assert _fmt(61) == "1:01"


def test_fmt_3599_seconds_still_m_ss():
    assert _fmt(3599) == "59:59"


def test_fmt_3600_seconds_is_h_mm_ss():
    assert _fmt(3600) == "1:00:00"


def test_fmt_4503_seconds_is_h_mm_ss():
    assert _fmt(4503) == "1:15:03"


def test_fmt_fractional_seconds_truncated():
    # Learning Loop Issue #1: Kommazahl, z. B. 3600.7 -> 1:00:00
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(61.9) == "1:01"


def test_fmt_negative_values():
    # Learning Loop Issue #1: negative Werte
    assert _fmt(-61) == "-1:01"
    assert _fmt(-4503) == "-1:15:03"
    assert _fmt(-3600) == "-1:00:00"
