"""Issue #48: _hms_seconds muss M:SS (ohne Stundenfeld) korrekt lesen."""
from ui.app import _hms_seconds


def test_hms_seconds_reads_mmss_as_minutes_and_seconds():
    """Ein Titel mit Dauer '3:45' ist 3 Minuten 45 Sekunden = 225 s, nicht 0."""
    assert _hms_seconds("3:45") == 225


def test_hms_seconds_still_reads_hms():
    """Das klassische H:MM:SS-Format muss weiter funktionieren."""
    assert _hms_seconds("1:02:03") == 3723
