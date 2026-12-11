from dlna.store import Store


def test_unknown_id_has_no_rating(tmp_path):
    s = Store(tmp_path / "store.json")
    assert s.rating_of("unknown-track") == 0


def test_ids_are_treated_as_text(tmp_path):
    """Track ids may arrive as ints; they must behave like their string form."""
    s = Store(tmp_path / "store.json")
    s.set_rating(5, -1, "x")
    assert s.ratings["5"] == {"rating": -1, "title": "x"}
    assert s.rating_of("5") == -1


def test_negative_rating_survives_reload(tmp_path):
    path = tmp_path / "store.json"
    s = Store(path)
    s.set_rating("bad", -1, "Nasty Track")

    s2 = Store(path)
    assert s2.rating_of("bad") == -1
    assert s2.ratings["bad"]["title"] == "Nasty Track"
