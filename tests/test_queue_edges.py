"""Queue-Randfälle: Ende, Anfang, ungültiger Index (Issue #3)."""

from dlna.models import Queue, Track


def _t(i):
    return Track(id=i, title=i)


def test_advance_on_last_track_returns_none_and_keeps_index():
    q = Queue([_t("a"), _t("b"), _t("c")], index=2)
    assert q.advance() is None
    assert q.index == 2
    assert q.current().id == "c"


def test_prev_on_first_track_returns_none_and_keeps_index():
    q = Queue([_t("a"), _t("b"), _t("c")], index=0)
    assert q.prev() is None
    assert q.index == 0
    assert q.current().id == "a"


def test_current_beyond_end_returns_none():
    q = Queue([_t("a"), _t("b")], index=5)
    assert q.current() is None


def test_current_negative_index_returns_none():
    q = Queue([_t("a"), _t("b")], index=-1)
    assert q.current() is None
