"""Tests für die Zeitanzeige _fmt in ui/widgets.py (Issue #37).

Anforderungen:
- Werte unter 3600 s: Format MM:SS (z. B. _fmt(125) == '2:05')
- Werte ab 3600 s: Format H:MM:SS mit Stunden ohne führende Null,
  Minuten/Sekunden zweistellig (z. B. _fmt(3900) == '1:05:00')

Zusätzlich Tests aus der Learning Loop eines früheren Laufs:
- Sekunden als Kommazahl (3600.7 -> '1:00:00')
- negative Werte werden auf 0 geklemmt
"""

from ui.widgets import _fmt


def test_under_hour():
    assert _fmt(125) == "2:05"
    assert _fmt(0) == "0:00"


def test_hour_boundary():
    assert _fmt(3599) == "59:59"
    assert _fmt(3600) == "1:00:00"
    assert _fmt(3900) == "1:05:00"


def test_multiple_hours():
    assert _fmt(7325) == "2:02:05"


def test_fractional_seconds():
    # Kommazahl wird abgeschnitten, keine Rundung
    assert _fmt(3600.7) == "1:00:00"
    assert _fmt(125.9) == "2:05"
    assert _fmt(0.4) == "0:00"


def test_negative_clamped_to_zero():
    assert _fmt(-5) == "0:00"
    assert _fmt(-0.3) == "0:00"
