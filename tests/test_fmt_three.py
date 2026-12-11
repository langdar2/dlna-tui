from ui.widgets import _fmt


def test_fmt_three_minutes():
    assert _fmt(180) == "3:00"
