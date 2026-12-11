from ui.widgets import _fmt


def test_fmt_minute():
    assert _fmt(60) == "1:00"