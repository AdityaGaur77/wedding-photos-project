"""Pytest fixtures — isolate every run into a fresh TEMP data dir."""
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

TMP = tempfile.mkdtemp(prefix="shaadilens_test_")
os.environ["SHAADILENS_DATA"] = TMP

from app import db  # noqa: E402

db.init_db()

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(TMP, ignore_errors=True)


def make_image_bytes(kind: str, seed: int = 1, size=(640, 480), exif_ts=None):
    """Synthetic wedding-ish frames with distinct visual content per kind."""
    import io
    from datetime import datetime
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter

    rng = np.random.default_rng(seed)
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    w, h = size
    if kind == "outdoor":
        for y in range(h):
            t = y / h
            d.line([(0, y), (w, y)], fill=(int(70 + 100 * t), int(135 + 80 * t), int(225 + 20 * t)))
        d.ellipse([0, int(h * 0.62), w, int(h * 1.35)], fill=(46, 122, 60))
        img = img.filter(ImageFilter.GaussianBlur(0.4))
    elif kind == "indoor":
        for y in range(h):
            t = y / h
            d.line([(0, y), (w, y)], fill=(int(52 + 24 * t), int(30 + 18 * t), int(24 + 12 * t)))
        for x in range(60, w, 110):
            d.ellipse([x, 30, x + 12, 42], fill=(255, 221, 140))
        d.rectangle([int(w * 0.3), int(h * 0.55), int(w * 0.7), h], fill=(105, 62, 40))
    else:  # flat test card
        d.rectangle([0, 0, w, h], fill=(128, 128, 128))
    arr = np.asarray(img).astype(np.int16)
    arr += rng.integers(-25, 25, arr.shape, dtype=np.int16)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    buf = io.BytesIO()
    kwargs = {}
    if exif_ts:
        exif = Image.Exif()
        exif[306] = exif_ts
        ifd = exif.get_ifd(0x8769)
        ifd[36867] = exif_ts
        exif[0x8769] = ifd
        kwargs["exif"] = exif
    img.save(buf, "JPEG", quality=90, **kwargs)
    return buf.getvalue()


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def project(client):
    r = client.post("/api/projects", json={
        "name": "Pytest Wedding", "couple_names": "A & B",
        "wedding_date": "2026-02-14", "wedding_type": "hindu-north",
        "venue": "Test Palace", "photographer": "Test Studio",
    })
    assert r.status_code == 200, r.text
    return r.json()["id"]
