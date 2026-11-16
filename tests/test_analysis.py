import os

from app import analysis
from .conftest import make_image_bytes, TMP


def _save(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def test_analyze_returns_expected_fields(tmp_path):
    p = _save(tmp_path, "out.jpg", make_image_bytes("outdoor", seed=3, exif_ts="2026:02:14 18:22:10"))
    info = analysis.analyze_image(p)
    for key in ("width", "height", "taken_at", "scene", "scene_confidence", "sharpness",
                "exposure", "contrast", "brightness", "faces", "smiling_faces",
                "quality", "phash", "palette", "tags", "camera_info"):
        assert key in info, key
    assert 0 <= info["quality"] <= 100
    assert info["taken_at"] == "2026-02-14T18:22:10"
    assert info["scene"] in ("indoor", "outdoor", "unsure")
    assert isinstance(info["tags"], list) and info["tags"]
    assert len(info["phash"]) == 16


def test_dhash_identical_and_distant(tmp_path):
    a = _save(tmp_path, "a.jpg", make_image_bytes("outdoor", seed=9))
    b = _save(tmp_path, "b.jpg", make_image_bytes("outdoor", seed=9))
    c = _save(tmp_path, "c.jpg", make_image_bytes("indoor", seed=10))
    from PIL import Image
    ha, hb, hc = (analysis.dhash(Image.open(p)) for p in (a, b, c))
    assert analysis.hamming(ha, hb) == 0
    assert analysis.hamming(ha, hc) > 5


def test_taken_at_roundtrip(tmp_path):
    p = _save(tmp_path, "ts.jpg", make_image_bytes("flat", seed=1, exif_ts="2026:07:04 09:15:30"))
    from PIL import Image
    assert analysis.exif_taken_at(Image.open(p)) == "2026-07-04T09:15:30"


def test_camera_info_empty_without_exif(tmp_path):
    p = _save(tmp_path, "plain.jpg", make_image_bytes("flat", seed=2))
    from PIL import Image
    assert analysis.camera_info(Image.open(p)) == ""
