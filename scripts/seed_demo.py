"""Seed the demo wedding from sample_photos/ so reviewers see a populated app.

Usage:  py -3.11 scripts/seed_demo.py
Idempotent — does nothing if the demo wedding already exists. Data goes to data/.
"""
import json
import os
import re
import shutil
import sys
import uuid

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
os.environ.setdefault("SHAADILENS_DATA", os.path.join(BASE_DIR, "data"))

from app import db, analysis  # noqa: E402
from app.main import create_project, automatch_shotlist  # noqa: E402
from app.shotlist import WEDDING_TYPES  # noqa: E402

SAMPLES = os.path.join(BASE_DIR, "sample_photos")
DEMO_NAME = "Sharma & Kapoor — Demo Wedding"

SUFFIX_TO_CEREMONY = {
    "mehendi": "Mehendi",
    "sangeet": "Sangeet",
    "baraat": "Baraat",
    "ritual": "Wedding Ceremony (Pheras)",
    "portrait": "Pre-Wedding Shoot",
}


def main():
    db.init_db()
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM projects WHERE name=?", (DEMO_NAME,)).fetchone()
    if row:
        print(f"Demo wedding already exists (id {row['id']}). Delete it in the app to re-seed.")
        return

    print("Creating demo project…")
    created = create_project({
        "name": DEMO_NAME,
        "couple_names": "Rohit & Ishani Sharma",
        "wedding_date": "2026-02-14",
        "venue": "The Leela Palace, New Delhi",
        "wedding_type": "hindu-north",
        "photographer": "Sharma Signature Films",
    })
    pid = created["id"]

    dest_dir = os.path.join(db.UPLOAD_DIR, str(pid))
    thumb_dir = os.path.join(db.THUMB_DIR, str(pid))
    os.makedirs(dest_dir, exist_ok=True)
    os.makedirs(thumb_dir, exist_ok=True)

    from PIL import Image, ImageOps

    counts = {"uploaded": 0}
    with db.connect() as conn:
        ceremony_rows = {r["name"]: r["id"] for r in conn.execute(
            "SELECT id, name FROM ceremonies WHERE project_id=?", (pid,)).fetchall()}

    for filename in sorted(os.listdir(SAMPLES)):
        src = os.path.join(SAMPLES, filename)
        try:
            ext = os.path.splitext(filename)[1].lower()
            uid = uuid.uuid4().hex[:12]
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.splitext(filename)[0])[:80]
            dest = os.path.join(dest_dir, f"{safe}_{uid}{ext}")
            shutil.copy2(src, dest)
            info = analysis.analyze_image(dest)
            thumb_path = os.path.join(thumb_dir, f"{safe}_{uid}.jpg")
            try:
                timg = Image.open(dest)
                timg = ImageOps.exif_transpose(timg).convert("RGB")
                timg.thumbnail((640, 640))
                timg.save(thumb_path, "JPEG", quality=80, optimize=True)
            except Exception:
                thumb_path = None
            cer_id = None
            for suffix, cname in SUFFIX_TO_CEREMONY.items():
                if suffix in filename.lower():
                    cer_id = ceremony_rows.get(cname)
                    break
            file_hash = ""
            try:
                import hashlib
                with open(dest, "rb") as fh:
                    file_hash = hashlib.sha1(fh.read()).hexdigest()
            except Exception:
                pass
            rel_dest = os.path.relpath(dest, db.DATA_DIR).replace(os.sep, "/")
            rel_thumb = os.path.relpath(thumb_path, db.DATA_DIR).replace(os.sep, "/") if thumb_path else None
            with db.connect() as conn:
                conn.execute(
                    """INSERT INTO photos(project_id, ceremony_id, filename, path, thumb_path, width, height,
                                          taken_at, uploaded_at, scene, scene_confidence, sharpness, exposure,
                                          contrast, brightness, faces, smiling_faces, quality, phash, tags, palette,
                                          camera_info, file_hash)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pid, cer_id, filename, rel_dest, rel_thumb, info["width"], info["height"], info["taken_at"],
                     db.now_iso(), info["scene"], info["scene_confidence"], info["sharpness"], info["exposure"],
                     info["contrast"], info["brightness"], info["faces"], info["smiling_faces"], info["quality"],
                     info["phash"], json.dumps(info["tags"]), json.dumps(info["palette"]),
                     info.get("camera_info") or "", file_hash))
            counts["uploaded"] += 1
        except Exception as e:
            print(f"  skipped {filename}: {e}")

    # best-looking photos into the default album
    with db.connect() as conn:
        top = conn.execute(
            "SELECT id FROM photos WHERE project_id=? ORDER BY quality DESC LIMIT 10", (pid,)).fetchall()
        album = conn.execute("SELECT id FROM albums WHERE project_id=? ORDER BY id LIMIT 1", (pid,)).fetchone()
        if album:
            for i, r in enumerate(top):
                conn.execute("INSERT OR IGNORE INTO album_photos(album_id, photo_id, sort_order) VALUES(?,?,?)",
                             (album["id"], r["id"], i))

    am = automatch_shotlist(pid)
    print(f"Done. Uploaded {counts['uploaded']} photos, auto-matched {am['matched']} shot-list items.")
    print(f"Open http://127.0.0.1:8471 and select “{DEMO_NAME}”.")


if __name__ == "__main__":
    main()
