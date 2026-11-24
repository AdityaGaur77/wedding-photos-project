"""End-to-end API tests against an isolated temp data dir (see conftest)."""
import os

import app.cloud_ai
from app import db as _db

from .conftest import make_image_bytes


def test_meta(client):
    r = client.get("/api/meta")
    assert r.status_code == 200
    assert any(t["id"] == "hindu-north" for t in r.json()["wedding_types"])


def test_project_seeded(client, project):
    r = client.get(f"/api/projects/{project}")
    assert r.status_code == 200
    body = r.json()
    assert len(body["ceremonies"]) == 10  # hindu-north template
    assert len(body["ceremonies"]) == len({c["name"] for c in body["ceremonies"]})


def test_upload_and_analysis(client, project):
    files = []
    for i, kind in enumerate(["outdoor", "indoor", "outdoor"]):
        files.append(("files", (f"unit_{kind}_{i}.jpg",
                                make_image_bytes(kind, seed=100 + i, exif_ts="2026:02:14 12:30:%02d" % i),
                                "image/jpeg")))
    r = client.post(f"/api/projects/{project}/upload", files=files)
    assert r.status_code == 200
    assert r.json()["uploaded"] == 3

    r = client.get(f"/api/projects/{project}/photos?sort=quality")
    photos = r.json()
    assert len(photos) >= 3
    for p in photos:
        assert 0 <= p["quality"] <= 100
        assert p["scene"] in ("indoor", "outdoor", "unsure")


def test_patch_and_bulk(client, project):
    r = client.get(f"/api/projects/{project}/photos?limit=2")
    photos = r.json()
    pid = photos[0]["id"]
    r = client.patch(f"/api/photos/{pid}", json={"rating": 4, "favorite": True})
    assert r.status_code == 200
    assert r.json()["rating"] == 4 and r.json()["favorite"] is True

    ids = [p["id"] for p in photos]
    r = client.post("/api/photos/bulk", json={"ids": ids, "action": "reject"})
    assert r.json()["updated"] == 2
    r = client.post("/api/photos/bulk", json={"ids": ids, "action": "unreject"})
    assert r.json()["updated"] == 2


def test_raw_upload_uses_embedded_preview(client):
    from .test_raw import _tiff_of
    r = client.post("/api/projects", json={
        "name": "RAW Test Wedding", "couple_names": "A & B",
        "wedding_type": "hindu-north", "wedding_date": "2026-08-01",
    })
    pid = r.json()["id"]
    files = [("files", ("IMG_0001.CR2", _tiff_of(make_image_bytes("outdoor", seed=881)),
                        "application/octet-stream"))]
    r = client.post(f"/api/projects/{pid}/upload", files=files)
    body = r.json()
    assert body["uploaded"] == 1
    photos = client.get(f"/api/projects/{pid}/photos?limit=1").json()
    assert photos[0]["preview_path"], "RAW preview missing"
    r = client.get(f"/api/photos/{photos[0]['id']}/file")
    assert r.status_code == 200
    assert r.content[:2] == b"\xff\xd8", "Expected JPEG bytes from the RAW preview"


def test_corrupt_upload_leaves_no_files_on_disk(client):
    r = client.post("/api/projects", json={
        "name": "Broken Upload Test", "couple_names": "A & B",
        "wedding_type": "hindu-north", "wedding_date": "2026-07-01",
    })
    pid = r.json()["id"]
    files = [("files", ("actually_broken.jpg", b"\xff\xd8\xff\xe0 truncated junk", "image/jpeg"))]
    r = client.post(f"/api/projects/{pid}/upload", files=files)
    body = r.json()
    assert body["uploaded"] == 0
    assert body["results"][0]["ok"] is False
    with _db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=?", (pid,)).fetchone()["c"]
    assert n == 0
    assert os.listdir(os.path.join(_db.UPLOAD_DIR, str(pid))) == []
    assert os.listdir(os.path.join(_db.THUMB_DIR, str(pid))) == []


def test_burst_grouping_breaks_on_content_jump(client):
    r = client.post("/api/projects", json={
        "name": "Burst Test Wedding", "couple_names": "A & B",
        "wedding_type": "hindu-north", "wedding_date": "2026-06-01",
    })
    pid = r.json()["id"]
    files = [
        ("files", ("b1.jpg", make_image_bytes("outdoor", seed=501, exif_ts="2026:02:14 12:00:00"), "image/jpeg")),
        ("files", ("b2.jpg", make_image_bytes("outdoor", seed=502, exif_ts="2026:02:14 12:00:01"), "image/jpeg")),
        ("files", ("b3.jpg", make_image_bytes("indoor", seed=503, exif_ts="2026:02:14 12:00:02"), "image/jpeg")),
    ]
    assert client.post(f"/api/projects/{pid}/upload", files=files).json()["uploaded"] == 3
    photos = client.get(f"/api/projects/{pid}/photos?limit=10").json()
    by_name = {p["filename"]: p for p in photos}
    assert by_name["b1.jpg"]["burst_group"] is not None
    assert by_name["b1.jpg"]["burst_group"] == by_name["b2.jpg"]["burst_group"]
    assert by_name["b3.jpg"]["burst_group"] is None or by_name["b3.jpg"]["burst_group"] != by_name["b1.jpg"]["burst_group"]


def test_unknown_host_header_rejected(client):
    r = client.get("/api/meta", headers={"Host": "evil.example.com"})
    assert r.status_code == 400


def test_testserver_host_allowed(client):
    r = client.get("/api/meta")
    assert r.status_code == 200


def test_person_scan_empty(client, project):
    r = client.post(f"/api/projects/{project}/persons/scan", json={"limit": 25})
    assert r.status_code == 200
    body = r.json()
    assert body["remaining"] == 0
    r = client.get(f"/api/projects/{project}/persons")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_import_selections_roundtrip(client, project):
    r = client.get(f"/api/projects/{project}/photos?limit=2")
    photos = r.json()
    names = "\n".join(p["filename"] for p in photos)
    r = client.post(f"/api/projects/{project}/import-selections", json={"text": "Bride picks:\n" + names})
    assert r.status_code == 200
    assert r.json()["matched"] == len(names.splitlines())
    r = client.get(f"/api/projects/{project}/photos?show=favorites")
    faved = {p["id"] for p in r.json()}
    assert {p["id"] for p in photos} <= faved


def test_import_selections_spaces_and_duplicate_names(client):
    r = client.post("/api/projects", json={
        "name": "Proofing Test Wedding", "couple_names": "X & Y",
        "wedding_date": "2026-03-01", "wedding_type": "christian",
    })
    pid = r.json()["id"]
    files = [
        ("files", ("my photo 1.jpg", make_image_bytes("outdoor", seed=501), "image/jpeg")),
        ("files", ("dup.jpg", make_image_bytes("indoor", seed=502), "image/jpeg")),
        ("files", ("dup.jpg", make_image_bytes("flat", seed=503), "image/jpeg")),
    ]
    r = client.post(f"/api/projects/{pid}/upload", files=files)
    assert r.json()["uploaded"] == 3
    r = client.get(f"/api/projects/{pid}/photos?limit=10")
    photos = {p["filename"]: p for p in r.json()}
    by_name = {}
    for p in r.json():
        by_name.setdefault(p["filename"], []).append(p)
    space_photo = photos["my photo 1.jpg"]
    dup1, dup2 = by_name["dup.jpg"]
    # 1) name with spaces, no #id
    r = client.post(f"/api/projects/{pid}/import-selections",
                    json={"text": "1. my photo 1.jpg\n"})
    assert r.json()["matched"] == 1
    # 2) duplicate names resolved by #id — favourite ONLY the first dup
    r = client.post(f"/api/projects/{pid}/import-selections",
                    json={"text": f"favourites\n1. dup.jpg #{dup1['id']}\n"})
    assert r.json()["matched"] == 1
    r = client.get(f"/api/projects/{pid}/photos?show=favorites")
    faved = {p["id"] for p in r.json()}
    assert space_photo["id"] in faved
    assert dup1["id"] in faved
    assert dup2["id"] not in faved


def test_shotlist_add_and_remove(client, project):
    r = client.post(f"/api/projects/{project}/shotlist", json={"text": "Drone shot of the venue"})
    assert r.status_code == 200
    item_id = r.json()["id"]
    r = client.get(f"/api/projects/{project}/shotlist")
    assert any(i["id"] == item_id for i in r.json())
    r = client.delete(f"/api/shotlist/{item_id}")
    assert r.status_code == 200
    r = client.get(f"/api/projects/{project}/shotlist")
    assert not any(i["id"] == item_id for i in r.json())


def test_album_exports(client, project):
    r = client.get(f"/api/projects/{project}/photos?limit=4")
    ids = [p["id"] for p in r.json()]
    r = client.get(f"/api/projects/{project}/albums")
    album_id = r.json()[0]["id"]
    r = client.post(f"/api/albums/{album_id}/photos", json={"photo_ids": ids})
    assert r.json()["added"] == len(ids)

    r = client.get(f"/api/albums/{album_id}/export.pdf")
    assert r.status_code == 200
    assert r.content[:5] == b"%PDF-"

    r = client.get(f"/api/albums/{album_id}/export.zip")
    assert r.status_code == 200

    r = client.get(f"/api/albums/{album_id}/share.html")
    assert r.status_code == 200
    assert b"proofBar" in r.content


def test_stats_and_duplicates_endpoints(client, project):
    r = client.get(f"/api/projects/{project}/stats")
    assert r.status_code == 200
    body = r.json()
    for key in ("total", "rejected", "favorites", "avg_quality", "scene_split", "per_ceremony"):
        assert key in body
    r = client.get(f"/api/projects/{project}/duplicates")
    assert r.status_code == 200


def test_cloud_failure_marks_nothing_analyzed(client, monkeypatch):
    r = client.post("/api/projects", json={
        "name": "Cloud Failure Test", "couple_names": "A & B",
        "wedding_type": "hindu-north", "wedding_date": "2026-05-01",
    })
    pid = r.json()["id"]
    files = [("files", ("cloud_test.jpg", make_image_bytes("outdoor", seed=999), "image/jpeg"))]
    assert client.post(f"/api/projects/{pid}/upload", files=files).json()["uploaded"] == 1
    client.post("/api/settings", json={"api_key": "sk-definitely-not-real"})

    def boom(settings, thumb_bytes):
        raise RuntimeError("401 Unauthorized — check the API key")

    monkeypatch.setattr(app.cloud_ai, "_call_vision_api", boom)
    r = client.post(f"/api/projects/{pid}/analyze-cloud", json={"limit": 5})
    assert r.status_code == 502
    assert "401" in r.json()["detail"] or "AI analysis failed" in r.json()["detail"]

    with _db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND cloud_analyzed=1", (pid,)).fetchone()["c"]
    assert n == 0
    client.post("/api/settings", json={"clear_key": True})


def test_photo_delete_roundtrip(client, project):
    # upload then delete one file permanently
    files = [("files", ("delete_me.jpg",
                        make_image_bytes("flat", seed=777, exif_ts="2026:02:14 09:00:00"),
                        "image/jpeg"))]
    r = client.post(f"/api/projects/{project}/upload", files=files)
    assert r.json()["uploaded"] == 1
    r = client.get(f"/api/projects/{project}/photos?limit=100")
    target = [p for p in r.json() if p["filename"] == "delete_me.jpg"][0]
    r = client.delete(f"/api/photos/{target['id']}")
    assert r.status_code == 200
    r = client.get(f"/api/projects/{project}/photos?limit=100")
    assert not any(p["filename"] == "delete_me.jpg" for p in r.json())


def test_xmp_sidecar_export(client):
    import io
    import zipfile
    r = client.post("/api/projects", json={
        "name": "XMP Wedding", "couple_names": "L & R",
        "wedding_date": "2026-04-01", "wedding_type": "hindu-north",
    })
    pid = r.json()["id"]
    cer = client.get(f"/api/projects/{pid}").json()["ceremonies"][0]
    files = [
        ("files", ("DSC_0001.JPG", make_image_bytes("outdoor", seed=601), "image/jpeg")),
        ("files", ("DSC_0002.JPG", make_image_bytes("indoor", seed=602), "image/jpeg")),
        ("files", ("DSC_0001.JPG", make_image_bytes("flat", seed=603), "image/jpeg")),  # second camera
    ]
    assert client.post(f"/api/projects/{pid}/upload", files=files).json()["uploaded"] == 3
    photos = sorted(client.get(f"/api/projects/{pid}/photos?limit=10").json(), key=lambda p: p["id"])
    client.patch(f"/api/photos/{photos[0]['id']}",
                 json={"rating": 4, "favorite": True, "ceremony_id": cer["id"]})
    client.patch(f"/api/photos/{photos[1]['id']}", json={"rejected": True})

    r = client.get(f"/api/projects/{pid}/export.xmp.zip")
    assert r.status_code == 200, r.text
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(zf.namelist())
    assert "DSC_0001.xmp" in names and "DSC_0002.xmp" in names
    assert f"duplicates/{photos[2]['id']}/DSC_0001.xmp" in names  # same name never overwrites
    first = zf.read("DSC_0001.xmp").decode()
    assert 'xmp:Rating="4"' in first and 'xmp:Label="Red"' in first
    assert f"<rdf:li>{cer['name']}</rdf:li>" in first
    second = zf.read("DSC_0002.xmp").decode()
    assert 'xmp:Rating="-1"' in second and "<rdf:li>Rejected</rdf:li>" in second
