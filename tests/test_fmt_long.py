from ui.widgets import _fmt_long


def test_65_is_hhmmss():
    assert _fmt_long(65) == "0:01:05"


def test_zero():
    assert _fmt_long(0) == "0:00:00"


def test_3661():
    assert _fmt_long(3661) == "1:01:01"


def test_3599():
    assert _fmt_long(3599) == "0:59:59"


def test_fraction_is_truncated():
    assert _fmt_long(59.9) == "0:00:59"


def test_negative_is_clamped():
    assert _fmt_long(-5) == "0:00:00"


def test_large_value():
    assert _fmt_long(90000) == "25:00:00"
