"""Clock offsets, closed eyes, folder import, background jobs, backup/restore, print PDF."""
import io
import os
import zipfile

import numpy as np

from app import analysis, export, jobs, search
from app import db as _db

from .conftest import make_image_bytes


def _new_project(client, name):
    r = client.post("/api/projects", json={"name": name, "couple_names": "C & D",
                                           "wedding_date": "2026-05-01", "wedding_type": "hindu-north"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _upload(client, pid, items):
    files = [("files", (n, make_image_bytes(k, seed=s, exif_ts=ts), "image/jpeg")) for n, k, s, ts in items]
    r = client.post(f"/api/projects/{pid}/upload", files=files)
    assert r.status_code == 200, r.text
    return r.json()


def test_camera_offset_moves_existing_and_new_photos(client):
    pid = _new_project(client, "Clock Wedding")
    _upload(client, pid, [("a.jpg", "outdoor", 701, "2026:05:01 10:00:00")])
    cams = client.get(f"/api/projects/{pid}/cameras").json()
    assert len(cams) == 1 and cams[0]["offset_seconds"] == 0
    body = cams[0]["body"]
    r = client.put(f"/api/projects/{pid}/cameras", json={"camera_body": body, "offset_seconds": 3600})
    assert r.status_code == 200 and r.json()["moved_by"] == 3600
    _upload(client, pid, [("b.jpg", "indoor", 702, "2026:05:01 10:00:00")])
    times = sorted(p["taken_at"] for p in client.get(f"/api/projects/{pid}/photos").json())
    assert times == ["2026-05-01T11:00:00", "2026-05-01T11:00:00"]
    # changing the offset again moves by the difference only
    client.put(f"/api/projects/{pid}/cameras", json={"camera_body": body, "offset_seconds": -60})
    times = {p["taken_at"] for p in client.get(f"/api/projects/{pid}/photos").json()}
    assert times == {"2026-05-01T09:59:00"}
    bad = client.put(f"/api/projects/{pid}/cameras", json={"camera_body": body, "offset_seconds": "soon"})
    assert bad.status_code == 400


class _FakeEyes:
    def __init__(self, found):
        self.found = found

    def detectMultiScale(self, *a, **k):
        return self.found


def test_count_closed_eyes():
    gray = np.full((800, 800), 128, dtype=np.uint8)
    faces = [(10, 10, 100, 100), (200, 200, 10, 10)]  # second face is too small to judge
    assert analysis.count_closed_eyes(gray, faces, _FakeEyes([]), 2.0) == 1
    assert analysis.count_closed_eyes(gray, faces, _FakeEyes([(1, 1, 20, 20)]), 2.0) == 0


def test_search_understands_eyes_closed():
    assert "eyes closed" in search.matched_concepts("blinking group photos")


def test_eye_job_fills_unchecked_photos(client):
    pid = _new_project(client, "Eyes Wedding")
    _upload(client, pid, [("e.jpg", "outdoor", 711, None)])
    with _db.connect() as conn:
        conn.execute("UPDATE photos SET closed_eyes=NULL WHERE project_id=?", (pid,))
    job = client.post(f"/api/projects/{pid}/jobs/eyes").json()
    done = jobs.wait(job["id"])
    assert done["status"] == "done" and done["done"] == 1
    with _db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND closed_eyes IS NULL",
                            (pid,)).fetchone()["c"] == 0


def test_folder_import_reads_in_place_and_never_deletes_originals(client, tmp_path):
    pid = _new_project(client, "Folder Wedding")
    (tmp_path / "day1").mkdir()
    (tmp_path / "day1" / "IMG_1.jpg").write_bytes(make_image_bytes("outdoor", seed=721))
    (tmp_path / "IMG_2.jpg").write_bytes(make_image_bytes("indoor", seed=722))
    (tmp_path / "notes.txt").write_text("not a photo")

    assert client.post(f"/api/projects/{pid}/import-folder", json={"path": str(tmp_path / "nope")}).status_code == 400
    job = client.post(f"/api/projects/{pid}/import-folder", json={"path": f'"{tmp_path}"'}).json()
    done = jobs.wait(job["id"])
    assert done["status"] == "done", done
    assert done["result"]["added"] == 2 and done["total"] == 2
    assert client.get(f"/api/projects/{pid}/jobs").json()[0]["id"] == job["id"]

    photos = client.get(f"/api/projects/{pid}/photos").json()
    assert len(photos) == 2
    assert os.listdir(os.path.join(_db.UPLOAD_DIR)) is not None
    assert not os.path.isdir(os.path.join(_db.UPLOAD_DIR, str(pid)))  # nothing copied
    pic = photos[0]
    assert client.get(f"/api/photos/{pic['id']}/file").status_code == 200
    assert client.delete(f"/api/photos/{pic['id']}").status_code == 200
    assert (tmp_path / "day1" / "IMG_1.jpg").exists() and (tmp_path / "IMG_2.jpg").exists()

    # a second import of the same folder skips what is already there
    again = jobs.wait(client.post(f"/api/projects/{pid}/import-folder", json={"path": str(tmp_path)}).json()["id"])
    assert again["result"]["added"] == 1 and again["result"]["skipped"] == 1


def test_backup_restore_roundtrip(client):
    pid = _new_project(client, "Backup Wedding")
    _upload(client, pid, [("k1.jpg", "outdoor", 731, "2026:05:01 10:00:00"),
                          ("k2.jpg", "indoor", 732, "2026:05:01 10:05:00")])
    photos = sorted(client.get(f"/api/projects/{pid}/photos").json(), key=lambda p: p["id"])
    client.patch(f"/api/photos/{photos[0]['id']}", json={"rating": 5, "favorite": True})
    album = client.post(f"/api/projects/{pid}/albums", json={"name": "Final"}).json()
    client.post(f"/api/albums/{album['id']}/photos", json={"photo_ids": [p["id"] for p in photos]})
    cams = client.get(f"/api/projects/{pid}/cameras").json()
    client.put(f"/api/projects/{pid}/cameras", json={"camera_body": cams[0]["body"], "offset_seconds": 120})

    r = client.get(f"/api/projects/{pid}/backup.zip")
    assert r.status_code == 200 and r.headers["x-missing-files"] == "0"
    assert "shaadilens.json" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()

    res = client.post("/api/restore", files={"file": ("b.zip", r.content, "application/zip")})
    assert res.status_code == 200, res.text
    new = res.json()["project_id"]
    assert new != pid
    body = client.get(f"/api/projects/{new}").json()
    assert body["project"]["name"] == "Backup Wedding (restored)"
    assert len(body["ceremonies"]) == len(client.get(f"/api/projects/{pid}").json()["ceremonies"])
    restored = sorted(client.get(f"/api/projects/{new}/photos").json(), key=lambda p: p["id"])
    assert [p["rating"] for p in restored] == [5, 0]
    assert restored[0]["taken_at"] == "2026-05-01T10:02:00"
    for p in restored:
        assert client.get(f"/api/photos/{p['id']}/file").status_code == 200
        assert client.get(f"/api/photos/{p['id']}/thumb").status_code == 200
    albums = client.get(f"/api/projects/{new}/albums").json()
    assert {a["name"]: a["photo_count"] for a in albums}["Final"] == 2
    assert client.get(f"/api/projects/{new}/cameras").json()[0]["offset_seconds"] == 120

    bad = client.post("/api/restore", files={"file": ("x.zip", b"not a zip", "application/zip")})
    assert bad.status_code == 400


def test_print_pdf_is_300dpi_and_layouts_change_page_count(tmp_path):
    p = tmp_path / "one.jpg"
    p.write_bytes(make_image_bytes("outdoor", seed=741))
    sections = [{"name": "Haldi", "photos": [str(p)] * 3}]
    cover = {"couple_names": "Print & Test", "cover_photo": None}
    pages = export.build_pages(cover, sections, dpi=300)
    assert pages[0].size == (2480, 3508)
    assert len(pages) == 3  # cover, one grid page, back
    assert len(export.build_pages(cover, sections, layout="single")) == 5
    assert len(export.build_pages(cover, sections, layout="pair")) == 4
    pdf = export.build_pdf(cover, sections, dpi=300, layout="pair")
    assert pdf[:5] == b"%PDF-"


def test_demo_wedding_loads_once(client):
    r1 = client.post("/api/demo")
    assert r1.status_code == 200 and r1.json()["created"]
    pid = r1.json()["id"]
    photos = client.get(f"/api/projects/{pid}/photos").json()
    assert len(photos) >= 20
    assert any(p.get("ceremony_id") for p in photos)
    r2 = client.post("/api/demo")
    assert r2.json() == {"id": pid, "created": False}


def test_version_compare():
    from app.main import _version_tuple
    assert _version_tuple("1.10.0") > _version_tuple("1.9.2")
    assert _version_tuple("v1.2.0") == (1, 2, 0)
