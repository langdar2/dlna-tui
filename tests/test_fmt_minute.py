from ui.widgets import _fmt


def test_fmt_formats_exactly_one_minute_as_mss():
    """Genau eine Minute liegt auf der m:ss-Seite, nicht schon auf h:mm:ss."""
    assert _fmt(60) == "1:00"
