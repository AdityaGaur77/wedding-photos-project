from app.main import pick_best_photos


def _p(id_, quality, phash="0" * 16, burst_group=None, burst_best=False):
    return {"id": id_, "quality": quality, "phash": phash,
            "burst_group": burst_group, "burst_best": burst_best}


def test_burst_non_winners_excluded():
    items = [_p(1, 95, phash="aaaaaaaaaaaaaaaa", burst_group=1, burst_best=True),
             _p(2, 88, phash="bbbbbbbbbbbbbbbb", burst_group=1, burst_best=False),
             _p(3, 70, phash="cccccccccccccccc")]
    picked = pick_best_photos(items, 10)
    assert [p["id"] for p in picked] == [1, 3]


def test_near_duplicates_deduped():
    items = [_p(1, 90, "0000000000000000"),
             _p(2, 80, "000000000000000f"),   # hamming 4 from #1 — duplicate
             _p(3, 60, "ffffffffffffffff")]  # far apart — distinct
    picked = pick_best_photos(items, 10)
    assert [p["id"] for p in picked] == [1, 3]


def test_per_limit_and_quality_order():
    ph = ["0000000000000001", "0000000000ffffff", "ff00000000000000", "0f0f0f0f0f0f0f0f", "1111111111111111"]
    items = [_p(i, q, phash=ph[i]) for i, q in enumerate([50, 90, 70, 30, 80])]
    picked = pick_best_photos(items, 2)
    assert [p["id"] for p in picked] == [1, 4]  # sorted by quality desc: 90(id=1), 80(id=4)
