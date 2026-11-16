"""Face-scan label carry-over across incremental scans (YuNet mocked out)."""
import numpy as np
import pytest

import app.faces
from .conftest import make_image_bytes


def _fake_embed(seed_bit: int):
    e = np.zeros(128, dtype=np.float32)
    e[seed_bit] = 1.0
    return e


@pytest.fixture()
def face_project(client):
    r = client.post("/api/projects", json={
        "name": "People Label Test", "couple_names": "A & B",
        "wedding_type": "hindu-north", "wedding_date": "2026-04-01",
    })
    return r.json()["id"]


def _upload(client, pid, names):
    files = [("files", (n, make_image_bytes("flat", seed=abs(hash(n)) & 0xFF), "image/jpeg")) for n in names]
    r = client.post(f"/api/projects/{pid}/upload", files=files)
    assert r.json()["uploaded"] == len(names)


def test_labels_survive_incremental_scan(client, face_project, monkeypatch):
    _upload(client, face_project, ["one.jpg", "two.jpg"])

    # one "person" in all three photos: deterministic embedding
    monkeypatch.setattr(app.faces, "detect_and_embed",
                        lambda bgr: [{"x": 10, "y": 10, "w": 60, "h": 60, "score": 0.99,
                                      "embedding": _fake_embed(3).tolist()}])
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.status_code == 200

    people = client.get(f"/api/projects/{face_project}/persons").json()
    assert len(people) == 1
    person_id = people[0]["id"]
    r = client.patch(f"/api/persons/{person_id}", json={"label": "Maa"})
    assert r.status_code == 200

    # now add one more photo with the same face and re-scan (incremental)
    _upload(client, face_project, ["three.jpg"])
    monkeypatch.setattr(app.faces, "detect_and_embed",
                        lambda bgr: [{"x": 10, "y": 10, "w": 60, "h": 60, "score": 0.99,
                                      "embedding": _fake_embed(3).tolist()}])
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.status_code == 200 and r.json()["remaining"] == 0

    people = client.get(f"/api/projects/{face_project}/persons").json()
    labels = [p["label"] for p in people]
    assert "Maa" in labels
    maa = next(p for p in people if p["label"] == "Maa")
    assert maa["photo_count"] == 3


def test_labels_split_by_embeddings(client, face_project, monkeypatch):
    _upload(client, face_project, ["a.jpg", "b.jpg"])
    call_count = {"n": 0}

    def two_people(bgr):
        call_count["n"] += 1
        # first photo -> person A only; second photo -> person A + person B
        faces = [{"x": 5, "y": 5, "w": 50, "h": 50, "score": 0.95,
                  "embedding": _fake_embed(7).tolist()}]
        if call_count["n"] == 2:
            faces.append({"x": 200, "y": 200, "w": 50, "h": 50, "score": 0.9,
                          "embedding": _fake_embed(9).tolist()})
        return faces

    monkeypatch.setattr(app.faces, "detect_and_embed", two_people)
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.json()["people"] == 2


def _is_blue_image(bgr):
    """Distinguish the synthetic 'outdoor' (blue) frame from flat gray ones — BGR order."""
    return float(bgr[:, :, 0].mean()) - float(bgr[:, :, 2].mean()) > 30


def test_search_by_person_name(client, face_project, monkeypatch):
    files = [("files", ("bride_a.jpg", make_image_bytes("outdoor", seed=701), "image/jpeg")),
             ("files", ("other_b.jpg", make_image_bytes("flat", seed=702), "image/jpeg"))]
    assert client.post(f"/api/projects/{face_project}/upload", files=files).json()["uploaded"] == 2

    def brightness_people(bgr):
        e = _fake_embed(7 if _is_blue_image(bgr) else 9)
        return [{"x": 5, "y": 5, "w": 50, "h": 50, "score": 0.95, "embedding": e.tolist()}]

    monkeypatch.setattr(app.faces, "detect_and_embed", brightness_people)
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.json()["people"] == 2

    people = client.get(f"/api/projects/{face_project}/persons").json()
    maa = next(p for p in people if p["photo_count"] == 1)
    client.patch(f"/api/persons/{maa['id']}", json={"label": "Maa"})

    r = client.post(f"/api/projects/{face_project}/search", json={"query": "maa"})
    names = [n for n in r.json()["results"]]
    assert names, "expected search to match the named person's photos"
    top = client.get(f"/api/projects/{face_project}/photos?limit=100").json()
    name_of = {p["id"]: p["filename"] for p in top}
    assert name_of[names[0]["id"]] == "bride_a.jpg"


def test_delete_photo_updates_person_counts(client, face_project, monkeypatch):
    _upload(client, face_project, ["keep.jpg", "gone.jpg"])
    monkeypatch.setattr(app.faces, "detect_and_embed",
                        lambda bgr: [{"x": 5, "y": 5, "w": 50, "h": 50, "score": 0.9,
                                      "embedding": _fake_embed(11).tolist()}])
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.json()["remaining"] == 0
    people = client.get(f"/api/projects/{face_project}/persons").json()
    assert len(people) == 1 and people[0]["photo_count"] == 2

    photos = client.get(f"/api/projects/{face_project}/photos?limit=10").json()
    client.delete(f"/api/photos/{photos[0]['id']}")
    people = client.get(f"/api/projects/{face_project}/persons").json()
    assert len(people) == 1 and people[0]["photo_count"] == 1

    photos = client.get(f"/api/projects/{face_project}/photos?limit=10").json()
    client.delete(f"/api/photos/{photos[0]['id']}")
    people = client.get(f"/api/projects/{face_project}/persons").json()
    assert people == []


def test_merge_persists_across_rescan(client, face_project, monkeypatch):
    files = [("files", ("maa_one.jpg", make_image_bytes("outdoor", seed=601), "image/jpeg")),
             ("files", ("maa_two.jpg", make_image_bytes("outdoor", seed=602), "image/jpeg")),
             ("files", ("papa.jpg", make_image_bytes("flat", seed=603), "image/jpeg"))]
    assert client.post(f"/api/projects/{face_project}/upload", files=files).json()["uploaded"] == 3

    def brightness_people(bgr):
        e = _fake_embed(7 if _is_blue_image(bgr) else 9)
        return [{"x": 5, "y": 5, "w": 50, "h": 50, "score": 0.95, "embedding": e.tolist()}]

    monkeypatch.setattr(app.faces, "detect_and_embed", brightness_people)
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.json()["people"] == 2

    people = client.get(f"/api/projects/{face_project}/persons").json()
    maa = next(p for p in people if p["photo_count"] == 2)
    papa = next(p for p in people if p["photo_count"] == 1)
    r = client.patch(f"/api/persons/{papa['id']}", json={"label": "Papa"})
    assert r.status_code == 200
    r = client.post(f"/api/persons/{maa['id']}/merge", json={"source_id": papa["id"]})
    assert r.status_code == 200

    # verify merge validation
    r = client.post(f"/api/persons/{maa['id']}/merge", json={"source_id": maa["id"]})
    assert r.status_code == 400

    # add another photo of the same person and rescan — the merge must hold
    _upload(client, face_project, ["maa_three.jpg"])
    r = client.post(f"/api/projects/{face_project}/persons/scan", json={"limit": 25})
    assert r.json()["remaining"] == 0

    people = client.get(f"/api/projects/{face_project}/persons").json()
    assert len(people) == 1
    assert people[0]["label"] == "Papa"
    assert people[0]["photo_count"] == 4  # maa_one + maa_two + papa (merged in) + maa_three
    photos = client.get(f"/api/projects/{face_project}/photos?person_id={people[0]['id']}").json()
    assert len(photos) == 4
