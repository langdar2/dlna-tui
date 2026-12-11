"""Randfälle der Queue: Ende, Anfang, ungültiger Index (Issue #3)."""

from dlna.models import Queue, Track


def _t(i):
    return Track(id=i, title=i)


def test_advance_on_last_track_returns_none_and_keeps_index():
    q = Queue([_t("a"), _t("b"), _t("c")])
    q.advance()
    q.advance()
    assert q.index == 2
    assert q.advance() is None  # Ende der Queue
    assert q.index == 2  # Index bleibt unverändert
    assert q.current().id == "c"


def test_prev_on_first_track_returns_none_and_keeps_index():
    q = Queue([_t("a"), _t("b"), _t("c")])
    assert q.index == 0
    assert q.prev() is None  # Anfang der Queue
    assert q.index == 0  # Index bleibt unverändert
    assert q.current().id == "a"


def test_current_returns_none_when_index_past_end():
    q = Queue([_t("a"), _t("b")], index=5)
    assert q.current() is None


def test_current_returns_none_for_negative_index():
    q = Queue([_t("a"), _t("b")], index=-1)
    assert q.current() is None