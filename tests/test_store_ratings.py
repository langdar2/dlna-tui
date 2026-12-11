from dlna.store import Store


def test_unknown_id_has_rating_zero(tmp_path):
    s = Store(tmp_path / "store.json")
    assert s.rating_of("unknown-id") == 0


def test_int_id_is_treated_as_text(tmp_path):
    s = Store(tmp_path / "store.json")
    s.set_rating(5, -1, "x")
    assert s.rating_of("5") == -1
    assert s.rating_of(5) == -1


def test_negative_rating_with_title_survives_reload(tmp_path):
    path = tmp_path / "store.json"
    s = Store(path)
    s.set_rating("i9", -1, "Song Z")

    s2 = Store(path)
    assert s2.rating_of("i9") == -1
    assert s2.ratings["i9"]["title"] == "Song Z"
