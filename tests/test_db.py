"""Path storage rules: relative in DB, absolute at read time, migration is idempotent."""
import os

from app import db as _db


def test_resolve_path_roundtrip():
    rel = "uploads/1/pic.jpg"
    full = _db.resolve_path(rel)
    assert os.path.isabs(full)
    assert full.endswith(os.path.join("uploads", "1", "pic.jpg"))
    assert _db.resolve_path(full) == full  # absolute untouched
    assert _db.resolve_path("") == ""


def test_existing_photos_are_relative(client):
    # the API-uploaded photos in this test session were stored after the change —
    # every row must be relative (no drive letters)
    t = client.get("/api/projects")
    projects = t.json()
    assert projects
    with _db.connect() as conn:
        rows = conn.execute("SELECT DISTINCT path, thumb_path FROM photos").fetchall()
    assert rows
    for r in rows:
        assert not os.path.isabs(r["path"])
        if r["thumb_path"]:
            assert not os.path.isabs(r["thumb_path"])


def test_init_db_migration_strips_old_absolute_prefixes(client):
    # poison one row with the legacy absolute form, then re-run init (idempotent)
    t = client.get("/api/projects")
    pid = t.json()[0]["id"]
    with _db.connect() as conn:
        row = conn.execute("SELECT id FROM photos WHERE project_id=? LIMIT 1", (pid,)).fetchone()
        rel = conn.execute("SELECT path FROM photos WHERE id=?", (row["id"],)).fetchone()["path"]
        poisoned = os.path.join(_db.DATA_DIR, rel.replace("/", os.sep))
        conn.execute("UPDATE photos SET path=? WHERE id=?", (poisoned, row["id"]))
    _db.init_db()
    with _db.connect() as conn:
        after = conn.execute("SELECT path FROM photos WHERE id=?", (row["id"],)).fetchone()["path"]
    assert after == rel
