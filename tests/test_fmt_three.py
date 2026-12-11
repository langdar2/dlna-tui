from ui.widgets import _fmt


def test_fmt_three_minutes():
    assert _fmt(180) == "3:00"


def test_fmt_four_minutes():
    assert _fmt(240) == "4:00"
