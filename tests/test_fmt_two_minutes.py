"""Regression: Zeitanzeige im NowPlaying-Widget (_fmt in ui/widgets.py).

Sichert ab, dass _fmt(125) == '2:05' gilt (125 Sekunden = 2 Minuten 5 Sekunden,
Sekunden unter 10 zweistellig formatiert).
"""

from ui.widgets import _fmt


def test_fmt_125_seconds_is_two_minutes_five():
    assert _fmt(125) == '2:05'


def test_fmt_fractional_seconds_truncated():
    # Zusatztest: Sekunden als Kommazahl werden abgeschnitten
    assert _fmt(125.9) == '2:05'


def test_fmt_below_one_minute():
    # Zusatztest (bekannter ok-Fall)
    assert _fmt(0.5) == '0:00'


def test_fmt_negative_clamped_to_zero():
    # Zusatztest: negative Werte werden auf 0 geklemmt
    assert _fmt(-10) == '0:00'


def test_fmt_one_hour():
    # Zusatztest: ab 1 Stunde h:mm:ss
    assert _fmt(3600) == '1:00:00'
    assert _fmt(3600.7) == '1:00:00'
