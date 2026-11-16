from app import search as s


def _photo(id_, scene="outdoor", quality=80, faces=0, rating=0, favorite=False,
           rejected=False, tags=None, caption="", ceremony_name="Mehendi", ceremony_id=1,
           sharpness=80):
    return {
        "id": id_, "scene": scene, "quality": quality, "faces": faces,
        "rating": rating, "favorite": favorite, "rejected": rejected,
        "tags": tags or [], "caption": caption, "ceremony_id": ceremony_id,
        "exposure": "ok", "sharpness": sharpness,
    }


def _names():
    return {1: "Mehendi"}


def test_outdoor_keyword_ranks_outdoor_first():
    photos = [_photo(1, scene="indoor"), _photo(2, scene="outdoor")]
    ranked = s.search(photos, "outdoor garden shots", _names())
    assert ranked[0][0]["id"] == 2


def test_blurry_finds_low_sharpness():
    photos = [_photo(1, sharpness=85), _photo(2, sharpness=10, tags=["blurry"])]
    ranked = s.search(photos, "blurry photos", _names())
    assert ranked[0][0]["id"] == 2


def test_star_rating_constraint():
    photos = [_photo(1, rating=5), _photo(2, rating=2), _photo(3, rating=5)]
    ranked = s.search(photos, "5 star photos", _names())
    top_ids = [p["id"] for p, _ in ranked[:2]]
    assert 1 in top_ids and 3 in top_ids
    assert ranked[0][0]["rating"] == 5


def test_rated_3_plus_prefers_high_rated():
    photos = [_photo(1, rating=5), _photo(2, rating=1), _photo(3, rating=3)]
    ranked = s.search(photos, "rated 3+", _names())
    top_ids = [p["id"] for p, _ in ranked[:2]]
    assert 1 in top_ids and 3 in top_ids
    assert 2 not in top_ids


def test_3_plus_stars_prefers_high_rated():
    photos = [_photo(1, rating=4), _photo(2, rating=0), _photo(3, rating=3)]
    ranked = s.search(photos, "3+ stars", _names())
    top_ids = [p["id"] for p, _ in ranked[:2]]
    assert 1 in top_ids and 3 in top_ids


def test_rejected_query_can_find_rejected():
    photos = [_photo(1, rejected=True), _photo(2, rejected=False)]
    ranked = s.search(photos, "rejected photos", _names())
    assert ranked[0][0]["id"] == 1


def test_best_boosts_quality():
    photos = [_photo(1, quality=30), _photo(2, quality=95)]
    ranked = s.search(photos, "best portfolio shots", _names())
    assert ranked[0][0]["id"] == 2


def test_couple_matches_two_faces():
    photos = [_photo(1, faces=2), _photo(2, faces=0), _photo(3, faces=4)]
    ranked = s.search(photos, "couple shots", _names())
    assert ranked[0][0]["id"] == 1
