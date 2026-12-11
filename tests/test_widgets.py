from ui.widgets import _fmt


def test_fmt_under_an_hour():
    assert _fmt(0) == "0:00"
    assert _fmt(59) == "0:59"
    assert _fmt(61) == "1:01"
    assert _fmt(3599) == "59:59"


def test_fmt_from_one_hour_as_h_mm_ss():
    assert _fmt(3600) == "1:00:00"
    assert _fmt(4503) == "1:15:03"
