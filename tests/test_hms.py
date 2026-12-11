"""Tests für _hms_seconds aus ui/app.py: leere und ungültige Eingaben.

Die Erwartungen stammen aus dem Ist-Verhalten der Funktion: ungültige
Eingaben fallen auf 0 Sekunden zurück, statt zu werfen.
"""
from ui.app import _hms_seconds


def test_empty_string_is_zero_seconds():
    assert _hms_seconds("") == 0


def test_minutes_and_seconds_are_not_supported():
    """Ungültiges Format (nur m:ss ohne Stundenangabe) -> 0, kein Fehler."""
    assert _hms_seconds("1:02") == 0


def test_hours_minutes_and_seconds():
    assert _hms_seconds("0:01:05") == 65