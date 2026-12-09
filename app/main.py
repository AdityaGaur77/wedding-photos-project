"""ShaadiLens — AI-assisted wedding album studio (local web app)."""
import io
import json
import hashlib
import os
import re
import shutil
import uuid
import zipfile
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Body
from starlette.background import BackgroundTask
from fastapi.responses import FileResponse, Response, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import db, analysis, search as search_mod, cloud_ai, export as export_mod
from . import faces as faces_mod
from . import raw as raw_mod
from . import jobs
from . import backup as backup_mod
from .shotlist import WEDDING_TYPES, DEFAULT_TYPE

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")

db.init_db()
APP_VERSION = "1.3.0"
RELEASES_API = "https://api.github.com/repos/AdityaGaur77/wedding-photos-project/releases/latest"
app = FastAPI(title="ShaadiLens", version=APP_VERSION)

# the app is a local-only tool; refuse to serve requests that arrive with an
# unexpected Host header (blocks DNS-rebinding attacks from websites in the browser)
from starlette.middleware.trustedhost import TrustedHostMiddleware
app.add_middleware(TrustedHostMiddleware,
                   allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"])


# ---------- helpers ----------

def project_or_404(conn, pid: int):
    row = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return row


def photo_display_path(row) -> str:
    """What a browser/export should read: the JPEG preview for RAWs, else the original."""
    return db.resolve_path(row["preview_path"] if row["preview_path"] else row["path"])


def photo_or_404(conn, pid: int):
    row = conn.execute("SELECT * FROM photos WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "Photo not found")
    return row


def safe_under(path: str, root: str) -> bool:
    try:
        rp = os.path.realpath(path)
        rr = os.path.realpath(root)
        return rp == rr or rp.startswith(rr + os.sep)
    except Exception:
        return False


def valid_image_ext(name: str) -> bool:
    ext = os.path.splitext(name or "")[1].lower()
    return ext in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp", ".tif", ".tiff"} or raw_mod.is_raw(name)


def ceremony_names(conn, project_id: int):
    return {r["id"]: r["name"] for r in conn.execute(
        "SELECT id, name FROM ceremonies WHERE project_id=?", (project_id,)).fetchall()}


photo_dict = db.row_to_dict


def regroup_bursts(conn, project_id: int):
    """Cluster photos into bursts; mark the sharpest frame burst_best.

    A burst breaks when: gap > 2.5s, the camera/body changes, or the picture
    content diverges (dHash distance > 16 from the previous frame).
    """
    rows = conn.execute(
        "SELECT id, taken_at, quality, rejected, phash, camera_info, camera_body FROM photos "
        "WHERE project_id=? AND taken_at IS NOT NULL ORDER BY taken_at, id",
        (project_id,),
    ).fetchall()
    conn.execute("UPDATE photos SET burst_group=NULL, burst_best=0 WHERE project_id=?", (project_id,))
    group_id = 0
    current = []
    prev_ts = None

    def flush(group):
        nonlocal group_id
        if len(group) < 2:
            return
        group_id += 1
        best_id = max(group, key=lambda r: (r["quality"] or 0) - (1000 if r["rejected"] else 0))["id"]
        for r in group:
            conn.execute("UPDATE photos SET burst_group=?, burst_best=? WHERE id=?",
                         (group_id, 1 if r["id"] == best_id else 0, r["id"]))

    for r in rows:
        try:
            ts = datetime.fromisoformat(r["taken_at"])
        except Exception:
            flush(current); current = []; prev_ts = None; prev = None
            continue
        if prev_ts is not None:
            gap = (ts - prev_ts).total_seconds()
            camera_changed = (r["camera_body"] or r["camera_info"] or "") != (prev["camera_body"] or prev["camera_info"] or "")
            content_jump = analysis.hamming(r["phash"] or "0" * 16, prev["phash"] or "0" * 16) > 16
            if gap > 2.5 or camera_changed or content_jump:
                flush(current)
                current = []
        current.append(r)
        prev_ts = ts
        prev = r
    flush(current)
    return group_id


# ---------- meta ----------

@app.get("/api/meta")
def meta():
    return {
        "wedding_types": [{"id": k, "label": v["label"]} for k, v in WEDDING_TYPES.items()],
    }


# ---------- projects ----------

@app.get("/api/projects")
def list_projects():
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT p.*,
                      (SELECT COUNT(*) FROM photos ph WHERE ph.project_id=p.id) AS photo_count,
                      (SELECT COUNT(*) FROM photos ph WHERE ph.project_id=p.id AND (ph.rating>0 OR ph.favorite=1 OR ph.rejected=1)) AS reviewed_count,
                      (SELECT COUNT(*) FROM photos ph WHERE ph.project_id=p.id AND ph.rejected=1) AS rejected_count
               FROM projects p ORDER BY p.created_at DESC"""
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/projects")
def create_project(payload: dict = Body(...)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Project name is required")
    wtype = payload.get("wedding_type") or DEFAULT_TYPE
    if wtype not in WEDDING_TYPES:
        wtype = DEFAULT_TYPE
    with db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO projects(name, couple_names, wedding_date, venue, wedding_type, photographer, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (name, (payload.get("couple_names") or "").strip(), payload.get("wedding_date"),
             (payload.get("venue") or "").strip(), wtype, (payload.get("photographer") or "").strip(), db.now_iso()),
        )
        pid = cur.lastrowid
        for i, cname in enumerate(WEDDING_TYPES[wtype]["ceremonies"]):
            conn.execute("INSERT INTO ceremonies(project_id, name, sort_order) VALUES(?,?,?)",
                         (pid, cname, i))
        for cat, text, kws in WEDDING_TYPES[wtype]["shots"]:
            conn.execute("INSERT INTO shotlist_items(project_id, category, text, keywords) VALUES(?,?,?,?)",
                         (pid, cat, text, json.dumps(kws)))
        # default album
        conn.execute("INSERT INTO albums(project_id, name, created_at) VALUES(?,?,?)",
                     (pid, "Final Album", db.now_iso()))
    return {"id": pid}


@app.get("/api/projects/{pid}")
def get_project(pid: int):
    with db.connect() as conn:
        p = project_or_404(conn, pid)
        ceremonies = conn.execute(
            "SELECT * FROM ceremonies WHERE project_id=? ORDER BY sort_order, id", (pid,)).fetchall()
        counts = conn.execute(
            "SELECT ceremony_id, COUNT(*) c FROM photos WHERE project_id=? GROUP BY ceremony_id", (pid,)).fetchall()
    return {"project": dict(p),
            "ceremonies": [dict(c) for c in ceremonies],
            "ceremony_counts": {str(r["ceremony_id"]): r["c"] for r in counts}}


@app.patch("/api/projects/{pid}")
def update_project(pid: int, payload: dict = Body(...)):
    allowed = {"name", "couple_names", "wedding_date", "venue", "photographer"}
    fields = {k: payload[k] for k in allowed if k in payload}
    if not fields:
        return {"ok": True}
    with db.connect() as conn:
        project_or_404(conn, pid)
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE projects SET {sets} WHERE id=?", (*fields.values(), pid))
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete_project(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        folder = os.path.join(db.UPLOAD_DIR, str(pid))
        thumb_folder = os.path.join(db.THUMB_DIR, str(pid))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    for folder in (folder, thumb_folder):
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
    return {"ok": True}


# ---------- ceremonies ----------

@app.post("/api/projects/{pid}/ceremonies")
def add_ceremony(pid: int, payload: dict = Body(...)):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Ceremony name required")
    with db.connect() as conn:
        project_or_404(conn, pid)
        max_order = conn.execute("SELECT COALESCE(MAX(sort_order),-1) m FROM ceremonies WHERE project_id=?",
                                 (pid,)).fetchone()["m"]
        cur = conn.execute("INSERT INTO ceremonies(project_id, name, sort_order) VALUES(?,?,?)",
                           (pid, name, max_order + 1))
    return {"id": cur.lastrowid}


@app.patch("/api/ceremonies/{cid}")
def update_ceremony(cid: int, payload: dict = Body(...)):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM ceremonies WHERE id=?", (cid,)).fetchone()
        if not row:
            raise HTTPException(404, "Ceremony not found")
        fields = {k: payload[k] for k in ("name", "start_time", "sort_order") if k in payload}
        if fields:
            sets = ", ".join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE ceremonies SET {sets} WHERE id=?", (*fields.values(), cid))
    return {"ok": True}


@app.delete("/api/ceremonies/{cid}")
def delete_ceremony(cid: int):
    with db.connect() as conn:
        conn.execute("UPDATE photos SET ceremony_id=NULL WHERE ceremony_id=?", (cid,))
        conn.execute("DELETE FROM ceremonies WHERE id=?", (cid,))
    return {"ok": True}


# ---------- upload & analysis ----------

def _sha1(path: str) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _shift_iso(ts: str, seconds: int) -> str:
    return (datetime.fromisoformat(ts) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _ingest_file(pid: int, src: str, filename: str, owned: bool) -> dict:
    """Analyse one photo file and add it to the project.

    owned=True: src is our own copy under data/uploads, removed on failure or duplicate.
    owned=False: src is the photographer's original (folder import). It is never moved,
    changed or deleted; only the thumbnail and RAW preview are written under data/.
    """
    if not valid_image_ext(filename):
        return {"filename": filename, "ok": False, "error": "Unsupported file type"}
    thumb_dir = os.path.join(db.THUMB_DIR, str(pid))
    os.makedirs(thumb_dir, exist_ok=True)
    thumb_path = preview_path = None

    def cleanup():
        for orphan in ((src if owned else None), thumb_path, preview_path):
            if orphan and os.path.exists(orphan):
                try:
                    os.remove(orphan)
                except OSError:
                    pass

    try:
        # byte-identical re-imports (e.g. the same card twice) are skipped;
        # visually identical but different files stay for Find duplicates
        file_hash = _sha1(src)
        with db.connect() as conn:
            dup = conn.execute("SELECT id FROM photos WHERE project_id=? AND file_hash=? LIMIT 1",
                               (pid, file_hash)).fetchone()
        if dup:
            cleanup()
            return {"filename": filename, "ok": False, "skipped": True, "error": "Identical file already imported"}
        uid = uuid.uuid4().hex[:12]
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.splitext(filename)[0])[:80]
        analysis_source = src
        if raw_mod.is_raw(filename):
            preview_bytes = raw_mod.extract_embedded_jpeg(src)
            if not preview_bytes:
                cleanup()
                return {"filename": filename, "ok": False,
                        "error": "RAW has no usable embedded JPEG preview. Export a JPEG next to it"}
            preview_dir = os.path.join(db.PREVIEW_DIR, str(pid))
            os.makedirs(preview_dir, exist_ok=True)
            preview_path = os.path.join(preview_dir, f"{safe}_{uid}.jpg")
            try:
                with Image.open(io.BytesIO(preview_bytes)) as pim:
                    ImageOps.exif_transpose(pim).convert("RGB").save(preview_path, "JPEG", quality=92)
            except Exception:
                with open(preview_path, "wb") as pf:
                    pf.write(preview_bytes)
            analysis_source = preview_path
        thumb_path = os.path.join(thumb_dir, f"{safe}_{uid}.jpg")
        info = analysis.analyze_image(analysis_source, thumb_out=thumb_path)
        if not os.path.exists(thumb_path):
            thumb_path = None
        body = info.get("camera_body") or ""
        taken_at = info["taken_at"]
        with db.connect() as conn:
            off = conn.execute("SELECT offset_seconds FROM camera_offsets WHERE project_id=? AND camera_body=?",
                               (pid, body)).fetchone()
            if off and off["offset_seconds"] and taken_at:
                taken_at = _shift_iso(taken_at, off["offset_seconds"])
            stored = (os.path.relpath(src, db.DATA_DIR).replace(os.sep, "/") if owned
                      else os.path.abspath(src))
            rel_thumb = os.path.relpath(thumb_path, db.DATA_DIR).replace(os.sep, "/") if thumb_path else None
            rel_preview = os.path.relpath(preview_path, db.DATA_DIR).replace(os.sep, "/") if preview_path else ""
            cur = conn.execute(
                """INSERT INTO photos(project_id, filename, path, thumb_path, width, height, taken_at, uploaded_at,
                                      scene, scene_confidence, sharpness, exposure, contrast, brightness,
                                      faces, smiling_faces, quality, phash, tags, palette, camera_info, file_hash,
                                      preview_path, camera_body, closed_eyes, in_place)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (pid, filename, stored, rel_thumb, info["width"], info["height"], taken_at, db.now_iso(),
                 info["scene"], info["scene_confidence"], info["sharpness"], info["exposure"],
                 info["contrast"], info["brightness"], info["faces"], info["smiling_faces"],
                 info["quality"], info["phash"], json.dumps(info["tags"]), json.dumps(info["palette"]),
                 info.get("camera_info") or "", file_hash, rel_preview, body,
                 info.get("closed_eyes", 0), 0 if owned else 1),
            )
        return {"filename": filename, "ok": True, "id": cur.lastrowid,
                "quality": info["quality"], "scene": info["scene"]}
    except Exception as e:
        cleanup()
        msg = str(e)[:200]
        if "UNIQUE constraint failed: photos.path" in msg:
            msg = "This file is already in another wedding"
        return {"filename": filename, "ok": False, "error": msg}


DEMO_NAME = "Sharma & Kapoor (demo wedding)"
DEMO_DIR = os.path.join(BASE_DIR, "sample_photos")
DEMO_CEREMONIES = {"mehendi": "Mehendi", "sangeet": "Sangeet", "baraat": "Baraat",
                   "ritual": "Wedding Ceremony (Pheras)", "portrait": "Pre-Wedding Shoot"}


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


@app.get("/api/update-check")
def update_check():
    """Ask GitHub for the newest release. Runs only when the user presses the button."""
    import urllib.request
    try:
        req = urllib.request.Request(RELEASES_API, headers={"Accept": "application/vnd.github+json",
                                                            "User-Agent": "ShaadiLens"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        raise HTTPException(502, "Could not reach GitHub. Check your internet connection.")
    latest = str(data.get("tag_name") or "").lstrip("v")
    return {"current": APP_VERSION, "latest": latest, "url": data.get("html_url") or "",
            "newer": bool(latest) and _version_tuple(latest) > _version_tuple(APP_VERSION)}


@app.post("/api/demo")
def load_demo():
    """Create the demo wedding from sample_photos/, or return it if it exists already."""
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM projects WHERE name=?", (DEMO_NAME,)).fetchone()
    if row:
        return {"id": row["id"], "created": False}
    if not os.path.isdir(DEMO_DIR):
        raise HTTPException(404, "The demo photos are not in this copy of ShaadiLens")
    pid = create_project({"name": DEMO_NAME, "couple_names": "Rohit & Ishani Sharma",
                          "wedding_date": "2026-02-14", "venue": "The Leela Palace, New Delhi",
                          "wedding_type": "hindu-north", "photographer": "Sharma Signature Films"})["id"]
    dest_dir = os.path.join(db.UPLOAD_DIR, str(pid))
    os.makedirs(dest_dir, exist_ok=True)
    with db.connect() as conn:
        cer = {r["name"]: r["id"] for r in conn.execute(
            "SELECT id, name FROM ceremonies WHERE project_id=?", (pid,))}
    for name in sorted(os.listdir(DEMO_DIR)):
        if not valid_image_ext(name):
            continue
        dest = os.path.join(dest_dir, f"{uuid.uuid4().hex[:12]}_{name}")
        shutil.copy2(os.path.join(DEMO_DIR, name), dest)
        r = _ingest_file(pid, dest, name, owned=True)
        cname = next((c for k, c in DEMO_CEREMONIES.items() if k in name.lower()), None)
        if r["ok"] and cname in cer:
            with db.connect() as conn:
                conn.execute("UPDATE photos SET ceremony_id=? WHERE id=?", (cer[cname], r["id"]))
    with db.connect() as conn:
        regroup_bursts(conn, pid)
        album = conn.execute("SELECT id FROM albums WHERE project_id=? ORDER BY id LIMIT 1", (pid,)).fetchone()
        if album:
            top = conn.execute("SELECT id FROM photos WHERE project_id=? ORDER BY quality DESC LIMIT 10", (pid,))
            for i, r in enumerate(top.fetchall()):
                conn.execute("INSERT OR IGNORE INTO album_photos(album_id, photo_id, sort_order) VALUES(?,?,?)",
                             (album["id"], r["id"], i))
    automatch_shotlist(pid)
    return {"id": pid, "created": True}


@app.post("/api/projects/{pid}/upload")
def upload_photos(pid: int, files: List[UploadFile] = File(...)):
    with db.connect() as conn:
        project_or_404(conn, pid)
    dest_dir = os.path.join(db.UPLOAD_DIR, str(pid))
    os.makedirs(dest_dir, exist_ok=True)
    results = []
    for f in files:
        if not valid_image_ext(f.filename):
            results.append({"filename": f.filename, "ok": False, "error": "Unsupported file type"})
            continue
        ext = os.path.splitext(f.filename)[1].lower()
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.splitext(f.filename)[0])[:80]
        dest = os.path.join(dest_dir, f"{safe}_{uuid.uuid4().hex[:12]}{ext}")
        try:
            with open(dest, "wb") as out:
                shutil.copyfileobj(f.file, out)
        except Exception as e:
            if os.path.exists(dest):
                os.remove(dest)
            results.append({"filename": f.filename, "ok": False, "error": str(e)[:200]})
            continue
        results.append(_ingest_file(pid, dest, f.filename, owned=True))
    with db.connect() as conn:
        bursts = regroup_bursts(conn, pid)
    return {"uploaded": sum(1 for r in results if r["ok"]), "results": results, "burst_groups": bursts}


def _folder_images(folder: str) -> list:
    out = []
    for root, dirs, names in os.walk(folder):
        dirs.sort()
        out += [os.path.join(root, n) for n in sorted(names) if valid_image_ext(n)]
    return out


@app.post("/api/projects/{pid}/import-folder")
def import_folder(pid: int, payload: dict = Body(...)):
    """Read a folder (and its subfolders) in place: no copy of the photos."""
    folder = os.path.expanduser(str(payload.get("path") or "").strip().strip('"'))
    with db.connect() as conn:
        project_or_404(conn, pid)
    if not folder or not os.path.isdir(folder):
        raise HTTPException(400, "Folder not found. Paste the full path, for example D:\\Weddings\\Sharma")
    files = _folder_images(folder)
    if not files:
        raise HTTPException(400, "No photos in that folder")

    def work(job):
        job["total"] = len(files)
        ok = skipped = failed = 0
        errors = []
        for path in files:
            r = _ingest_file(pid, path, os.path.basename(path), owned=False)
            if r["ok"]:
                ok += 1
            elif r.get("skipped"):
                skipped += 1
            else:
                failed += 1
                errors.append(f"{r['filename']}: {r['error']}")
            job["done"] += 1
        with db.connect() as conn:
            regroup_bursts(conn, pid)
        job["message"] = f"{ok} added, {skipped} already here, {failed} failed"
        return {"added": ok, "skipped": skipped, "failed": failed, "errors": errors[:50]}

    return jobs.start("import", pid, work)


# ---------- camera clocks ----------

@app.get("/api/projects/{pid}/cameras")
def list_cameras(pid: int):
    """Each camera body in the wedding with its photo count, time range and clock offset."""
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT p.camera_body AS body, COUNT(*) AS photos, MIN(p.taken_at) AS first, MAX(p.taken_at) AS last, "
            "COALESCE(o.offset_seconds, 0) AS offset_seconds FROM photos p "
            "LEFT JOIN camera_offsets o ON o.project_id=p.project_id AND o.camera_body=p.camera_body "
            "WHERE p.project_id=? GROUP BY p.camera_body ORDER BY photos DESC", (pid,)).fetchall()
    return [dict(r) for r in rows]


@app.put("/api/projects/{pid}/cameras")
def set_camera_offset(pid: int, payload: dict = Body(...)):
    """Set one camera's clock offset. Photos already in the wedding move by the change,
    and later imports from that camera get the same offset."""
    body = str(payload.get("camera_body") or "")
    try:
        new = int(payload.get("offset_seconds") or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "offset_seconds must be a whole number")
    if abs(new) > 7 * 86400:
        raise HTTPException(400, "Offset is more than 7 days. Check the camera's date setting")
    with db.connect() as conn:
        project_or_404(conn, pid)
        old = conn.execute("SELECT offset_seconds FROM camera_offsets WHERE project_id=? AND camera_body=?",
                           (pid, body)).fetchone()
        delta = new - (old["offset_seconds"] if old else 0)
        if delta:
            for r in conn.execute("SELECT id, taken_at FROM photos WHERE project_id=? AND camera_body=? "
                                  "AND taken_at IS NOT NULL", (pid, body)).fetchall():
                conn.execute("UPDATE photos SET taken_at=? WHERE id=?", (_shift_iso(r["taken_at"], delta), r["id"]))
        conn.execute("INSERT INTO camera_offsets(project_id, camera_body, offset_seconds) VALUES(?,?,?) "
                     "ON CONFLICT(project_id, camera_body) DO UPDATE SET offset_seconds=excluded.offset_seconds",
                     (pid, body, new))
        bursts = regroup_bursts(conn, pid)
    return {"camera_body": body, "offset_seconds": new, "moved_by": delta, "burst_groups": bursts}


# ---------- background jobs ----------

@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: int):
    return jobs.for_project(pid)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    j = jobs.get(job_id)
    if not j:
        raise HTTPException(404, "Job not found. The app may have restarted; start it again")
    return j


@app.post("/api/projects/{pid}/jobs/faces")
def start_face_job(pid: int, payload: dict = Body(default={})):
    """Face scan in the background, in batches, until every photo is scanned."""
    if not faces_mod.models_available():
        raise HTTPException(400, "Face models not found. Run scripts/download_models.py first.")
    force = bool(payload.get("force"))
    with db.connect() as conn:
        project_or_404(conn, pid)

    def work(job):
        first = True
        while True:
            r = persons_scan(pid, {"limit": 25, "force": force and first})
            if first:
                job["total"] = r["processed"] + r["remaining"]
                first = False
            job["done"] += r["processed"]
            if r["remaining"] == 0 or r["processed"] == 0:
                job["message"] = f"{r['people'] or 0} people found"
                return r

    return jobs.start("faces", pid, work)


@app.post("/api/projects/{pid}/jobs/eyes")
def start_eye_job(pid: int):
    """Closed-eye check for photos imported before the check existed."""
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute("SELECT id, faces, path, preview_path, tags, quality FROM photos "
                            "WHERE project_id=? AND closed_eyes IS NULL", (pid,)).fetchall()

    def work(job):
        job["total"] = len(rows)
        flagged = 0
        for r in rows:
            n = 0
            if r["faces"]:
                try:
                    n = analysis.check_closed_eyes(photo_display_path(r))
                except Exception:
                    n = 0
            with db.connect() as conn:
                if n:
                    flagged += 1
                    tags = sorted(set(json.loads(r["tags"] or "[]")) | {"eyes closed"})
                    conn.execute("UPDATE photos SET closed_eyes=?, tags=?, quality=MAX(0, quality-10) WHERE id=?",
                                 (n, json.dumps(tags), r["id"]))
                else:
                    conn.execute("UPDATE photos SET closed_eyes=0 WHERE id=?", (r["id"],))
            job["done"] += 1
        job["message"] = f"{flagged} photos with closed eyes"
        return {"checked": len(rows), "flagged": flagged}

    return jobs.start("eyes", pid, work)


@app.get("/api/projects/{pid}/photos")
def list_photos(pid: int,
                ceremony_id: Optional[int] = None,
                scene: Optional[str] = None,
                show: str = "all",
                sort: str = "taken",
                person_id: Optional[int] = None,
                limit: int = 20000):
    with db.connect() as conn:
        project_or_404(conn, pid)
        sql = "SELECT * FROM photos WHERE project_id=?"
        params = [pid]
        if person_id is not None:
            sql += " AND EXISTS(SELECT 1 FROM face_instances fi WHERE fi.photo_id = photos.id AND fi.person_id = ?)"
            params.append(person_id)
        if ceremony_id is not None:
            if ceremony_id == -1:
                sql += " AND ceremony_id IS NULL"
            else:
                sql += " AND ceremony_id=?"
                params.append(ceremony_id)
        if scene in ("indoor", "outdoor", "unsure"):
            sql += " AND scene=?"
            params.append(scene)
        if show == "favorites":
            sql += " AND favorite=1"
        elif show == "rejected":
            sql += " AND rejected=1"
        elif show == "unreviewed":
            sql += " AND rating=0 AND favorite=0 AND rejected=0"
        elif show == "best":
            sql += " AND rejected=0"
        order = {"taken": "taken_at IS NULL, taken_at ASC, id ASC",
                 "quality": "quality DESC, id DESC",
                 "uploaded": "uploaded_at DESC",
                 "name": "filename ASC",
                 "sharpness": "sharpness DESC, id DESC",
                 "sharpness_asc": "sharpness ASC, id ASC"}.get(sort, "taken_at IS NULL, taken_at ASC, id ASC")
        sql += f" ORDER BY {order} LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        if show == "best":
            rows = sorted(rows, key=lambda r: -(r["quality"] or 0))[:max(24, len(rows) // 10)]
    return [photo_dict(r) for r in rows]


def _photo_response(row, full: bool = False):
    if not full:
        path = db.resolve_path(row["thumb_path"] or row["path"])
    else:
        path = photo_display_path(row)
    # in-place originals live outside data/; their path comes from our own DB row, never from the request
    allowed = safe_under(path, db.DATA_DIR) or (row["in_place"] and os.path.isabs(path or ""))
    if not path or not allowed or not os.path.exists(path):
        raise HTTPException(404, "File missing on disk")
    mt = "image/jpeg" if path.lower().endswith((".jpg", ".jpeg")) else None
    cache = "public, max-age=86400" if not full else "public, max-age=3600"
    return FileResponse(path, media_type=mt, headers={"Cache-Control": cache})


@app.get("/api/photos/{photo_id}/thumb")
def photo_thumb(photo_id: int):
    with db.connect() as conn:
        row = photo_or_404(conn, photo_id)
    return _photo_response(row, full=False)


@app.get("/api/photos/{photo_id}/file")
def photo_file(photo_id: int):
    with db.connect() as conn:
        row = photo_or_404(conn, photo_id)
    return _photo_response(row, full=True)


@app.patch("/api/photos/{photo_id}")
def update_photo(photo_id: int, payload: dict = Body(...)):
    with db.connect() as conn:
        row = photo_or_404(conn, photo_id)
        fields = {}
        for key in ("rating", "favorite", "rejected", "ceremony_id", "caption"):
            if key in payload:
                fields[key] = payload[key]
        if "tags" in payload and isinstance(payload["tags"], list):
            fields["tags"] = json.dumps([str(t).lower().strip() for t in payload["tags"] if str(t).strip()])
        if "rating" in fields:
            fields["rating"] = int(max(0, min(5, int(fields["rating"] or 0))))
        if "favorite" in fields:
            fields["favorite"] = 1 if fields["favorite"] else 0
        if "rejected" in fields:
            fields["rejected"] = 1 if fields["rejected"] else 0
        if fields:
            sets = ", ".join(f"{k}=?" for k in fields)
            conn.execute(f"UPDATE photos SET {sets} WHERE id=?", (*fields.values(), photo_id))
        out = conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
    return photo_dict(out)


@app.post("/api/photos/bulk")
def bulk_update(payload: dict = Body(...)):
    ids = [int(i) for i in (payload.get("ids") or [])]
    action = payload.get("action")
    value = payload.get("value")
    if not ids or not action:
        raise HTTPException(400, "ids and action required")
    with db.connect() as conn:
        if action == "favorite":
            conn.execute(f"UPDATE photos SET favorite=1 WHERE id IN ({_ph(ids)})", ids)
        elif action == "unfavorite":
            conn.execute(f"UPDATE photos SET favorite=0 WHERE id IN ({_ph(ids)})", ids)
        elif action == "reject":
            conn.execute(f"UPDATE photos SET rejected=1 WHERE id IN ({_ph(ids)})", ids)
        elif action == "unreject":
            conn.execute(f"UPDATE photos SET rejected=0 WHERE id IN ({_ph(ids)})", ids)
        elif action == "rate":
            r = int(max(0, min(5, int(value or 0))))
            conn.execute(f"UPDATE photos SET rating=? WHERE id IN ({_ph(ids)})", [r, *ids])
        elif action == "ceremony":
            cid = int(value) if value not in (None, "", "null") else None
            if cid is not None:
                ok = conn.execute("SELECT 1 FROM ceremonies WHERE id=?", (cid,)).fetchone()
                if not ok:
                    raise HTTPException(400, "Unknown ceremony")
            conn.execute(f"UPDATE photos SET ceremony_id=? WHERE id IN ({_ph(ids)})", [cid, *ids])
        else:
            raise HTTPException(400, f"Unknown action {action}")
    return {"ok": True, "updated": len(ids)}


def _ph(ids):
    return ",".join("?" for _ in ids)


# ---------- AI: auto-sort, bursts, duplicates, search, best picks ----------

@app.post("/api/projects/{pid}/auto-sort")
def auto_sort(pid: int, gap_minutes: int = 90):
    """Cluster photos by EXIF time; returns clusters for the UI to assign to ceremonies."""
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT id, taken_at, quality FROM photos WHERE project_id=? AND taken_at IS NOT NULL ORDER BY taken_at, id",
            (pid,)).fetchall()
    clusters = []
    current = []
    prev = None
    for r in rows:
        try:
            ts = datetime.fromisoformat(r["taken_at"])
        except Exception:
            continue
        if prev is not None and (ts - prev).total_seconds() > gap_minutes * 60:
            if current:
                clusters.append(current)
            current = []
        current.append(dict(r))
        prev = ts
    if current:
        clusters.append(current)
    out = []
    for i, cl in enumerate(clusters):
        out.append({
            "index": i,
            "start": cl[0]["taken_at"],
            "end": cl[-1]["taken_at"],
            "count": len(cl),
            "photo_ids": [c["id"] for c in cl],
            "avg_quality": round(sum((c["quality"] or 0) for c in cl) / len(cl), 1),
            "sample_id": cl[len(cl) // 2]["id"],
        })
    return {"clusters": out}


@app.post("/api/projects/{pid}/regroup-bursts")
def regroup_bursts_endpoint(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        n = regroup_bursts(conn, pid)
    return {"burst_groups": n}


_POPCOUNT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def _hamming_pairs_within(hashes: np.ndarray, max_distance: int):
    """All (i, j) pairs with bit-distance <= max_distance. Vectorised, no bucketing."""
    n = len(hashes)
    out = []
    for i in range(n - 1):
        x = np.bitwise_xor(hashes[i + 1:], hashes[i])
        b = x.view(np.uint8).reshape(len(x), 8)
        d = _POPCOUNT[b].sum(axis=1)
        close = np.nonzero(d <= max_distance)[0]
        for j_off in close:
            out.append((i, i + 1 + int(j_off), int(d[j_off])))
    return out


@app.get("/api/projects/{pid}/duplicates")
def duplicates(pid: int, max_distance: int = 5):
    """Near-duplicate pairs via exhaustive vectorised 64-bit dHash comparison."""
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT id, phash, quality, filename FROM photos WHERE project_id=? AND phash IS NOT NULL",
            (pid,)).fetchall()
    if len(rows) < 2:
        return {"pairs": [], "count": 0}
    hashes = np.array([int((r["phash"] or "0"), 16) for r in rows], dtype=np.uint64)
    pairs = []
    for i, j, _d in _hamming_pairs_within(hashes, max_distance):
        a, b = rows[i], rows[j]
        keep, drop = (a, b) if (a["quality"] or 0) >= (b["quality"] or 0) else (b, a)
        pairs.append({"keep_id": keep["id"], "drop_id": drop["id"],
                      "keep_name": keep["filename"], "drop_name": drop["filename"]})
    return {"pairs": pairs, "count": len(pairs)}


@app.post("/api/projects/{pid}/reject-duplicates")
def reject_duplicates(pid: int, payload: dict = Body(...)):
    ids = [int(i) for i in payload.get("ids") or []]
    if ids:
        with db.connect() as conn:
            conn.execute(f"UPDATE photos SET rejected=1 WHERE id IN ({_ph(ids)})", ids)
    return {"ok": True, "rejected": len(ids)}


@app.post("/api/projects/{pid}/search")
def search_photos(pid: int, payload: dict = Body(...)):
    query = (payload.get("query") or "").strip()
    with db.connect() as conn:
        project_or_404(conn, pid)
        wants_rejected = "rejected" in search_mod.matched_concepts(query)
        sql = "SELECT * FROM photos WHERE project_id=?" + ("" if wants_rejected else " AND rejected=0")
        rows = conn.execute(sql, (pid,)).fetchall()
        cnames = ceremony_names(conn, pid)
        label_rows = conn.execute(
            "SELECT fi.photo_id, GROUP_CONCAT(DISTINCT fp.label) labels "
            "FROM face_instances fi JOIN face_people fp ON fp.id = fi.person_id "
            "WHERE fi.project_id=? AND fp.label != '' GROUP BY fi.photo_id", (pid,)).fetchall()
    people_labels = {r["photo_id"]: r["labels"] for r in label_rows}
    photos = [photo_dict(r) for r in rows]
    for p in photos:
        p["person_labels"] = people_labels.get(p["id"], "")
    ranked = search_mod.search(photos, query, cnames)
    return {"results": [{"id": p["id"], "score": round(s, 2)} for p, s in ranked[:400]],
            "query": query}


def pick_best_photos(items: list, per: int, dedup_distance: int = 10) -> list:
    """Pick top-N per ceremony excluding burst non-winners and near-duplicates.

    Rules, in order: rejected excluded upstream; burst frames keep only the
    sharpest of the burst; then greedy by quality, skipping anything within
    `dedup_distance` bits (dHash) of an already-picked frame.
    """
    candidates = [p for p in items if p.get("burst_group") is None or p.get("burst_best")]
    candidates.sort(key=lambda p: -(p.get("quality") or 0))
    picked = []
    for p in candidates:
        if len(picked) >= per:
            break
        ph = p.get("phash")
        if ph and any(q.get("phash") and analysis.hamming(ph, q["phash"]) <= dedup_distance
                      for q in picked):
            continue
        picked.append(p)
    return picked


@app.post("/api/projects/{pid}/best-picks")
def best_picks(pid: int, payload: dict = Body(...)):
    """Top-N per ceremony: burst winners only, near-duplicates removed, best quality first."""
    per = int(payload.get("per_ceremony") or 10)
    per = max(1, min(100, per))
    with db.connect() as conn:
        project_or_404(conn, pid)
        cnames = ceremony_names(conn, pid)
        rows = conn.execute("SELECT * FROM photos WHERE project_id=? AND rejected=0", (pid,)).fetchall()
    groups = {}
    for r in rows:
        key = r["ceremony_id"]
        groups.setdefault(key, []).append(photo_dict(r))
    out = []
    for cid, items in groups.items():
        picked = pick_best_photos(items, per)
        out.append({"ceremony_id": cid,
                    "ceremony": cnames.get(cid, "Unassigned") if cid else "Unassigned",
                    "picked": [p["id"] for p in picked],
                    "avg_quality": round(sum(p["quality"] for p in picked) / len(picked), 1) if picked else 0,
                    "available": len(items)})
    out.sort(key=lambda g: (g["ceremony_id"] is None, g["ceremony_id"] or 0))
    return {"groups": out}


# ---------- shot list ----------

@app.get("/api/projects/{pid}/shotlist")
def get_shotlist(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT * FROM shotlist_items WHERE project_id=? ORDER BY category, id", (pid,)).fetchall()
    return [db.row_to_dict(r) for r in rows]


@app.post("/api/projects/{pid}/shotlist/automatch")
def automatch_shotlist(pid: int):
    matched = 0
    with db.connect() as conn:
        project_or_404(conn, pid)
        cnames = ceremony_names(conn, pid)
        photos = conn.execute(
            "SELECT caption, tags, ceremony_id FROM photos WHERE project_id=? AND rejected=0", (pid,)).fetchall()
        haystacks = []
        for p in photos:
            tags = " ".join(json.loads(p["tags"] or "[]"))
            cer = cnames.get(p["ceremony_id"], "") if p["ceremony_id"] else ""
            haystacks.append(f"{p['caption'] or ''} {tags} {cer}".lower())
        items = conn.execute("SELECT * FROM shotlist_items WHERE project_id=?", (pid,)).fetchall()
        for item in items:
            kws = json.loads(item["keywords"] or "[]")
            hit = any(any(k.lower() in h for k in kws) for h in haystacks)
            if hit and not item["done"]:
                conn.execute("UPDATE shotlist_items SET done=1, auto_done=1 WHERE id=?", (item["id"],))
                matched += 1
            elif hit:
                conn.execute("UPDATE shotlist_items SET auto_done=1 WHERE id=?", (item["id"],))
    return {"matched": matched}


@app.post("/api/projects/{pid}/shotlist")
def add_shotlist_item(pid: int, payload: dict = Body(...)):
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Shot description required")
    category = (payload.get("category") or "Custom").strip()[:40]
    with db.connect() as conn:
        project_or_404(conn, pid)
        cur = conn.execute(
            "INSERT INTO shotlist_items(project_id, category, text, keywords) VALUES(?,?,?,?)",
            (pid, category, text[:200], json.dumps([])))
    return {"id": cur.lastrowid}


@app.delete("/api/shotlist/{item_id}")
def delete_shotlist_item(item_id: int):
    with db.connect() as conn:
        conn.execute("DELETE FROM shotlist_items WHERE id=?", (item_id,))
    return {"ok": True}


@app.patch("/api/shotlist/{item_id}")
def update_shotlist(item_id: int, payload: dict = Body(...)):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM shotlist_items WHERE id=?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Shot list item not found")
        if "done" in payload:
            conn.execute("UPDATE shotlist_items SET done=?, auto_done=0 WHERE id=?",
                         (1 if payload["done"] else 0, item_id))
    return {"ok": True}


# ---------- albums ----------

@app.get("/api/projects/{pid}/albums")
def list_albums(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            """SELECT a.*, (SELECT COUNT(*) FROM album_photos ap WHERE ap.album_id=a.id) AS photo_count
               FROM albums a WHERE a.project_id=? ORDER BY a.created_at""", (pid,)).fetchall()
    return [dict(r) for r in rows]


@app.post("/api/projects/{pid}/albums")
def create_album(pid: int, payload: dict = Body(...)):
    name = (payload.get("name") or "").strip() or "New Album"
    with db.connect() as conn:
        project_or_404(conn, pid)
        cur = conn.execute("INSERT INTO albums(project_id, name, created_at) VALUES(?,?,?)",
                           (pid, name, db.now_iso()))
    return {"id": cur.lastrowid}


@app.get("/api/albums/{album_id}")
def get_album(album_id: int):
    with db.connect() as conn:
        album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not album:
            raise HTTPException(404, "Album not found")
        rows = conn.execute(
            """SELECT p.* FROM album_photos ap JOIN photos p ON p.id = ap.photo_id
               WHERE ap.album_id=? ORDER BY ap.sort_order, ap.photo_id""", (album_id,)).fetchall()
    return {"album": dict(album), "photos": [photo_dict(r) for r in rows]}


@app.patch("/api/albums/{album_id}")
def update_album(album_id: int, payload: dict = Body(...)):
    with db.connect() as conn:
        if "name" in payload:
            conn.execute("UPDATE albums SET name=? WHERE id=?",
                         ((payload["name"] or "Album").strip(), album_id))
    return {"ok": True}


@app.delete("/api/albums/{album_id}")
def delete_album(album_id: int):
    with db.connect() as conn:
        conn.execute("DELETE FROM albums WHERE id=?", (album_id,))
    return {"ok": True}


@app.post("/api/albums/{album_id}/photos")
def add_to_album(album_id: int, payload: dict = Body(...)):
    ids = [int(i) for i in payload.get("photo_ids") or []]
    with db.connect() as conn:
        album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not album:
            raise HTTPException(404, "Album not found")
        max_order = conn.execute("SELECT COALESCE(MAX(sort_order),-1) m FROM album_photos WHERE album_id=?",
                                 (album_id,)).fetchone()["m"]
        added = 0
        for i, pid_ in enumerate(ids):
            try:
                conn.execute("INSERT INTO album_photos(album_id, photo_id, sort_order) VALUES(?,?,?)",
                             (album_id, pid_, max_order + 1 + i))
                added += 1
            except Exception:
                pass  # already in album
    return {"added": added}


@app.delete("/api/albums/{album_id}/photos/{photo_id}")
def remove_from_album(album_id: int, photo_id: int):
    with db.connect() as conn:
        conn.execute("DELETE FROM album_photos WHERE album_id=? AND photo_id=?", (album_id, photo_id))
    return {"ok": True}


@app.post("/api/albums/{album_id}/reorder")
def reorder_album(album_id: int, payload: dict = Body(...)):
    ids = [int(i) for i in payload.get("photo_ids") or []]
    with db.connect() as conn:
        for i, pid_ in enumerate(ids):
            conn.execute("UPDATE album_photos SET sort_order=? WHERE album_id=? AND photo_id=?",
                         (i, album_id, pid_))
    return {"ok": True}


def _album_sections(conn, album_id: int):
    rows = conn.execute(
        """SELECT p.*, c.name AS ceremony_name, c.sort_order AS cer_order
           FROM album_photos ap
           JOIN photos p ON p.id = ap.photo_id
           LEFT JOIN ceremonies c ON c.id = p.ceremony_id
           WHERE ap.album_id=?
           ORDER BY COALESCE(c.sort_order, 999), ap.sort_order, ap.photo_id""", (album_id,)).fetchall()
    sections = {}
    for r in rows:
        name = r["ceremony_name"] or "Wedding Highlights"
        d = dict(r)
        d["path"] = photo_display_path(d)  # exports must be web-viewable JPEGs, not RAW masters
        sections.setdefault(name, []).append(d)
    return [{"name": k, "photos": v} for k, v in sections.items()]


def _album_cover(conn, album_id: int):
    album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
    project = conn.execute("SELECT * FROM projects WHERE id=?", (album["project_id"],)).fetchone()
    first = conn.execute(
        "SELECT p.path, p.preview_path FROM album_photos ap JOIN photos p ON p.id=ap.photo_id WHERE ap.album_id=? ORDER BY ap.sort_order LIMIT 1",
        (album_id,)).fetchone()
    return dict(project), (photo_display_path(first) if first else None)


@app.get("/api/albums/{album_id}/export.pdf")
def export_pdf(album_id: int, dpi: int = Query(default=150), layout: str = Query(default="grid")):
    if dpi not in (150, 300):
        raise HTTPException(400, "dpi must be 150 (proof) or 300 (print)")
    if layout not in export_mod.LAYOUTS:
        raise HTTPException(400, f"layout must be one of {', '.join(export_mod.LAYOUTS)}")
    settings = db.get_settings()
    with db.connect() as conn:
        album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not album:
            raise HTTPException(404, "Album not found")
        project, cover_photo = _album_cover(conn, album_id)
        raw_sections = _album_sections(conn, album_id)
    sections = [{"name": s["name"], "photos": [p["path"] for p in s["photos"]]} for s in raw_sections]
    cover = {"couple_names": project["couple_names"] or project["name"],
             "wedding_date": project["wedding_date"] or "",
             "venue": project["venue"] or "",
             "photographer": project["photographer"] or settings.get("photographer", ""),
             "cover_photo": cover_photo}
    pdf = export_mod.build_pdf(cover, sections, settings.get("watermark", ""), dpi=dpi, layout=layout)
    filename = re.sub(r"[^A-Za-z0-9]+", "_", project["name"]).strip("_") or "album"
    suffix = "_print" if dpi == 300 else ""
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}_album{suffix}.pdf"'})


@app.get("/api/albums/{album_id}/share.html")
def export_share(album_id: int):
    settings = db.get_settings()
    with db.connect() as conn:
        album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not album:
            raise HTTPException(404, "Album not found")
        project, _ = _album_cover(conn, album_id)
        raw_sections = _album_sections(conn, album_id)
    sections = [{"name": s["name"],
                 "photos": [{"path": p["path"], "name": p["filename"], "id": p["id"]} for p in s["photos"]]}
                for s in raw_sections]
    cover = {"couple_names": project["couple_names"] or project["name"],
             "wedding_date": project["wedding_date"] or "",
             "venue": project["venue"] or "",
             "photographer": project["photographer"] or settings.get("photographer", "")}
    html = export_mod.build_share_html(cover, sections, settings.get("watermark", ""))
    filename = re.sub(r"[^A-Za-z0-9]+", "_", project["name"]).strip("_") or "album"
    return Response(html, media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="{filename}_share.html"'})


@app.get("/api/albums/{album_id}/export.zip")
def export_zip(album_id: int, prefix: str = Query(default=None)):
    settings = db.get_settings()
    if prefix is None:
        prefix = settings.get("filename_prefix", "")
    with db.connect() as conn:
        album = conn.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
        if not album:
            raise HTTPException(404, "Album not found")
        project = conn.execute("SELECT * FROM projects WHERE id=?", (album["project_id"],)).fetchone()
        raw_sections = _album_sections(conn, album_id)
    sections = [{"name": s["name"],
                 "photos": [((os.path.splitext(p["filename"])[0] + ".jpg") if p.get("preview_path") else p["filename"],
                             p["path"]) for p in s["photos"]]}
                for s in raw_sections]
    import tempfile
    tmp = tempfile.NamedTemporaryFile(prefix="shaadilens_", suffix=".zip", delete=False)
    tmp.close()
    export_mod.build_zip(sections, tmp.name, prefix=(prefix or "").strip())
    filename = re.sub(r"[^A-Za-z0-9]+", "_", project["name"]).strip("_") or "album"

    def cleanup():
        try:
            os.remove(tmp.name)
        except OSError:
            pass

    return FileResponse(tmp.name, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{filename}_photos.zip"'},
                        background=BackgroundTask(cleanup))


@app.get("/api/projects/{pid}/export.xmp.zip")
def export_xmp(pid: int):
    """Lightroom XMP sidecars (rating, reject, favourite, ceremony) for every photo."""
    with db.connect() as conn:
        project = conn.execute("SELECT name FROM projects WHERE id=?", (pid,)).fetchone()
        if not project:
            raise HTTPException(404, "Project not found")
        rows = conn.execute(
            "SELECT p.id, p.filename, p.rating, p.rejected, p.favorite, c.name AS ceremony "
            "FROM photos p LEFT JOIN ceremonies c ON c.id=p.ceremony_id "
            "WHERE p.project_id=? ORDER BY p.id", (pid,)).fetchall()
    # sidecars are ~500 bytes each, so 5,000 photos is a few MB: fine in memory
    buf = io.BytesIO()
    export_mod.build_xmp_zip([dict(r) for r in rows], buf)
    filename = re.sub(r"[^A-Za-z0-9]+", "_", project["name"]).strip("_") or "project"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{filename}_lightroom_xmp.zip"'})


@app.get("/api/projects/{pid}/backup.zip")
def backup_project(pid: int):
    import tempfile
    with db.connect() as conn:
        project = project_or_404(conn, pid)
    tmp = tempfile.NamedTemporaryFile(prefix="shaadilens_backup_", suffix=".zip", delete=False)
    tmp.close()
    summary = backup_mod.export_project(pid, tmp.name)
    filename = re.sub(r"[^A-Za-z0-9]+", "_", project["name"]).strip("_") or "wedding"

    def cleanup():
        try:
            os.remove(tmp.name)
        except OSError:
            pass

    return FileResponse(tmp.name, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{filename}_backup.zip"',
                                 "X-Missing-Files": str(summary["missing"])},
                        background=BackgroundTask(cleanup))


@app.post("/api/restore")
def restore_project(file: UploadFile = File(...)):
    import tempfile
    tmp = tempfile.NamedTemporaryFile(prefix="shaadilens_restore_", suffix=".zip", delete=False)
    try:
        shutil.copyfileobj(file.file, tmp)
        tmp.close()
        return backup_mod.restore_project(tmp.name)
    except FileExistsError as e:
        raise HTTPException(409, str(e))
    except (ValueError, zipfile.BadZipFile) as e:
        raise HTTPException(400, str(e) if isinstance(e, ValueError) else "This file is not a ZIP backup")
    finally:
        tmp.close()
        try:
            os.remove(tmp.name)
        except OSError:
            pass


@app.post("/api/projects/{pid}/import-selections")
def import_selections(pid: int, payload: dict = Body(...)):
    """Import a client proofing list. Lines may carry `#<id>` (preferred, unique)
    or a bare filename (possibly with spaces). Leading enumeration is stripped."""
    raw = payload.get("text") or ""
    if not raw.strip():
        raise HTTPException(400, "Empty selections")
    ids, matched, missing = [], [], []
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute("SELECT id, filename FROM photos WHERE project_id=?", (pid,)).fetchall()
        valid_ids = {r["id"] for r in rows}
        by_lower = {r["filename"].lower(): r["id"] for r in rows}
        by_stem = {}
        for r in rows:
            by_stem.setdefault(os.path.splitext(r["filename"].lower())[0], r["id"])
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            m_id = re.search(r"#(\d+)\s*$", line)
            if m_id:
                id_ = int(m_id.group(1))
                if id_ in valid_ids:
                    ids.append(id_)
                    matched.append(line)
                    continue
                # not in this project — fall through and try the name part
                line = line[:m_id.start()].strip()
            # strip leading enumeration like "12. " or "12) "
            line = re.sub(r"^\d+\s*[.)\-:]\s*", "", line).strip().strip('"').strip("'")
            if not line:
                continue
            cand = os.path.basename(line)
            pid_ = by_lower.get(cand.lower()) or by_stem.get(os.path.splitext(cand.lower())[0])
            if pid_:
                ids.append(pid_)
                matched.append(cand)
            else:
                missing.append(cand)
        ids = list(dict.fromkeys(ids))
        if ids:
            conn.execute(f"UPDATE photos SET favorite=1 WHERE id IN ({_ph(ids)})", ids)
    return {"matched": len(ids), "missing": missing[:50], "missing_count": len(missing)}


# ---------- library delete ----------

@app.delete("/api/photos/{photo_id}")
def delete_photo(photo_id: int):
    """Permanently remove a photo (DB row + files). Albums purge via FK cascade."""
    with db.connect() as conn:
        row = conn.execute("SELECT path, thumb_path, preview_path, project_id FROM photos WHERE id=?", (photo_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Photo not found")
        conn.execute("DELETE FROM photos WHERE id=?", (photo_id,))
        _refresh_people_stats(conn, row["project_id"])
    for p in (row["path"], row["thumb_path"], row["preview_path"]):
        try:
            p = db.resolve_path(p)
            if p and safe_under(p, db.DATA_DIR) and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
    return {"ok": True}


@app.post("/api/photos/delete-bulk")
def delete_photos_bulk(payload: dict = Body(...)):
    ids = [int(i) for i in payload.get("ids") or []]
    deleted, files, project_ids = [], [], set()
    with db.connect() as conn:
        for pid_ in ids:
            row = conn.execute("SELECT path, thumb_path, preview_path, project_id FROM photos WHERE id=?", (pid_,)).fetchone()
            if row:
                conn.execute("DELETE FROM photos WHERE id=?", (pid_,))
                deleted.append(pid_)
                files.append(row["path"]); files.append(row["thumb_path"]); files.append(row["preview_path"])
                project_ids.add(row["project_id"])
        for proj in project_ids:
            _refresh_people_stats(conn, proj)
    for p in files:
        try:
            p = db.resolve_path(p)
            if p and safe_under(p, db.DATA_DIR) and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
    return {"deleted": len(deleted)}


# ---------- people / faces ----------

def _refresh_people_stats(conn, pid: int):
    """After photos are deleted, recount clusters and purge empty ones."""
    for p in conn.execute("SELECT id FROM face_people WHERE project_id=?", (pid,)).fetchall():
        stats = conn.execute(
            "SELECT COUNT(DISTINCT photo_id) c, COUNT(*) n FROM face_instances WHERE person_id=?",
            (p["id"],)).fetchone()
        if not stats or stats["n"] == 0:
            conn.execute("DELETE FROM face_people WHERE id=?", (p["id"],))
            continue
        rep = conn.execute(
            "SELECT id FROM face_instances WHERE person_id=? ORDER BY score DESC LIMIT 1",
            (p["id"],)).fetchone()
        conn.execute(
            "UPDATE face_people SET photo_count=?, rep_instance_id=? WHERE id=?",
            (stats["c"], rep["id"] if rep else None, p["id"]))


def _load_bgr(path: str):
    """Decode as BGR for OpenCV DNN, EXIF orientation applied (matches browsers),
    downscaled so the long side is at most 1600px. Returns (bgr, inv_scale) where
    inv_scale multiplies detection coordinates back to full-resolution pixels."""
    pil = Image.open(path)
    pil = ImageOps.exif_transpose(pil).convert("RGB")
    w, h = pil.size
    scale = 1.0
    if max(w, h) > 1600:
        scale = 1600 / max(w, h)
        pil = pil.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    bgr = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)
    return bgr, (1.0 / scale)


def _rebuild_people(pid: int, conn):
    # snapshot labels before wiping face_people so names survive incremental rescans
    old_label = {}
    for r in conn.execute(
            "SELECT fi.id AS inst_id, fp.label AS label FROM face_instances fi "
            "JOIN face_people fp ON fp.id = fi.person_id "
            "WHERE fi.project_id=? AND fp.label != ''", (pid,)).fetchall():
        old_label[r["inst_id"]] = r["label"]

    rows = conn.execute(
        "SELECT id, photo_id, score, embedding FROM face_instances WHERE project_id=? ORDER BY id",
        (pid,)).fetchall()
    embs = [np.array(json.loads(r["embedding"]), dtype=np.float32) for r in rows]
    assign = faces_mod.cluster_embeddings(embs)
    # honour the user's explicit merges: union any linked-instance pair
    if rows:
        id_to_idx = {r["id"]: k for k, r in enumerate(rows)}
        uniq = {c: k for k, c in enumerate(sorted(set(assign)))}
        parent = list(range(len(uniq)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        links = conn.execute(
            "SELECT a_id, b_id FROM face_links WHERE a_id IN (SELECT id FROM face_instances WHERE project_id=?) "
            "AND b_id IN (SELECT id FROM face_instances WHERE project_id=?)", (pid, pid)).fetchall()
        for l in links:
            ia, ib = id_to_idx.get(l["a_id"]), id_to_idx.get(l["b_id"])
            if ia is None or ib is None:
                continue
            ra, rb = find(uniq[assign[ia]]), find(uniq[assign[ib]])
            if ra != rb:
                parent[ra] = rb
        remap = {}
        merged = []
        for c in assign:
            root = find(uniq[c])
            if root not in remap:
                remap[root] = len(remap)
            merged.append(remap[root])
        assign = merged
    conn.execute("DELETE FROM face_people WHERE project_id=?", (pid,))
    groups = {}
    for idx, r in enumerate(rows):
        groups.setdefault(assign[idx] if assign else 0, []).append(r)
    for members in groups.values():
        rep = max(members, key=lambda r: r["score"] or 0)
        photo_count = len({m["photo_id"] for m in members})
        votes = {}
        for m in members:
            lbl = old_label.get(m["id"])
            if lbl:
                votes[lbl] = votes.get(lbl, 0) + 1
        label = max(votes.items(), key=lambda kv: kv[1])[0] if votes else ""
        cur = conn.execute(
            "INSERT INTO face_people(project_id, label, rep_instance_id, photo_count) VALUES(?,?,?,?)",
            (pid, label, rep["id"], photo_count))
        person_id = cur.lastrowid
        ids = [m["id"] for m in members]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            conn.execute(
                f"UPDATE face_instances SET person_id=? WHERE id IN ({','.join('?' * len(chunk))})",
                [person_id, *chunk])


@app.post("/api/projects/{pid}/persons/scan")
def persons_scan(pid: int, payload: dict = Body(...)):
    if not faces_mod.models_available():
        raise HTTPException(400, "Face models not found. Run scripts/download_models.py first.")
    limit = max(1, min(100, int(payload.get("limit") or 25)))
    force = bool(payload.get("force"))
    with db.connect() as conn:
        project_or_404(conn, pid)
        if force:
            conn.execute("DELETE FROM face_instances WHERE project_id=?", (pid,))
            conn.execute("DELETE FROM face_people WHERE project_id=?", (pid,))
            conn.execute("UPDATE photos SET faces_scanned=0 WHERE project_id=?", (pid,))
        rows = conn.execute(
            "SELECT id, path, preview_path FROM photos WHERE project_id=? AND faces_scanned=0 LIMIT ?",
            (pid, limit)).fetchall()
        before = conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE project_id=? AND faces_scanned=0", (pid,)).fetchone()["c"]
    processed, faces_found = 0, 0
    for r in rows:
        try:
            bgr, inv_scale = _load_bgr(photo_display_path(r))
            found = faces_mod.detect_and_embed(bgr)
            if inv_scale != 1.0 and found:
                for f in found:
                    f["x"] = round(f["x"] * inv_scale)
                    f["y"] = round(f["y"] * inv_scale)
                    f["w"] = round(f["w"] * inv_scale)
                    f["h"] = round(f["h"] * inv_scale)
        except Exception:
            found = None
        with db.connect() as conn:
            conn.execute("DELETE FROM face_instances WHERE photo_id=?", (r["id"],))
            if found:
                for f in found:
                    conn.execute(
                        "INSERT INTO face_instances(project_id, photo_id, x, y, w, h, score, embedding) "
                        "VALUES(?,?,?,?,?,?,?,?)",
                        (pid, r["id"], f["x"], f["y"], f["w"], f["h"], f["score"], json.dumps(f["embedding"])))
            conn.execute("UPDATE photos SET faces_scanned=1 WHERE id=?", (r["id"],))
        processed += 1
        faces_found += len(found or [])
    with db.connect() as conn:
        remaining = conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE project_id=? AND faces_scanned=0", (pid,)).fetchone()["c"]
        people = 0
        if remaining == 0:
            _rebuild_people(pid, conn)
            people = conn.execute(
                "SELECT COUNT(*) c FROM face_people WHERE project_id=?", (pid,)).fetchone()["c"]
    return {"processed": processed, "faces_found": faces_found,
            "remaining": remaining, "total_scanned": before - remaining,
            "people": people if remaining == 0 else None}


@app.get("/api/projects/{pid}/persons")
def persons_list(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT * FROM face_people WHERE project_id=? ORDER BY photo_count DESC, id",
            (pid,)).fetchall()
    return [dict(r) for r in rows]


@app.patch("/api/persons/{person_id}")
def update_person(person_id: int, payload: dict = Body(...)):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM face_people WHERE id=?", (person_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Person not found")
        if "label" in payload:
            conn.execute("UPDATE face_people SET label=? WHERE id=?",
                         ((payload["label"] or "").strip()[:80], person_id))
    return {"ok": True}


@app.post("/api/persons/{person_id}/merge")
def merge_person(person_id: int, payload: dict = Body(...)):
    """Merge source_id INTO person_id. The merged group stays one person even after future face scans."""
    source_id = int(payload.get("source_id") or 0)
    if source_id == person_id:
        raise HTTPException(400, "A person cannot be merged into themselves")
    with db.connect() as conn:
        tgt = conn.execute("SELECT * FROM face_people WHERE id=?", (person_id,)).fetchone()
        src = conn.execute("SELECT * FROM face_people WHERE id=?", (source_id,)).fetchone()
        if not tgt or not src:
            raise HTTPException(404, "Person not found")
        tgt_rep = tgt["rep_instance_id"]
        src_rep = src["rep_instance_id"]
        conn.execute("UPDATE face_instances SET person_id=? WHERE person_id=?", (person_id, source_id))
        if tgt_rep and src_rep:
            a, b = min(tgt_rep, src_rep), max(tgt_rep, src_rep)
            conn.execute("INSERT OR IGNORE INTO face_links(a_id, b_id) VALUES(?,?)", (a, b))
        label = (tgt["label"] or src["label"] or "").strip()
        rep = conn.execute(
            "SELECT id FROM face_instances WHERE person_id=? ORDER BY score DESC LIMIT 1",
            (person_id,)).fetchone()
        cnt = conn.execute(
            "SELECT COUNT(DISTINCT photo_id) c FROM face_instances WHERE person_id=?",
            (person_id,)).fetchone()["c"]
        conn.execute(
            "UPDATE face_people SET label=?, rep_instance_id=?, photo_count=? WHERE id=?",
            (label, rep["id"] if rep else None, cnt, person_id))
        conn.execute("DELETE FROM face_people WHERE id=?", (source_id,))
    return {"ok": True, "label": label}


@app.delete("/api/persons/{person_id}")
def delete_person(person_id: int):
    """Remove the cluster (e.g. a statue/idol); photos are untouched, instances unassigned."""
    with db.connect() as conn:
        conn.execute("UPDATE face_instances SET person_id=NULL WHERE person_id=?", (person_id,))
        conn.execute("DELETE FROM face_people WHERE id=?", (person_id,))
    return {"ok": True}


@app.get("/api/faces/{instance_id}/thumb")
def face_thumb(instance_id: int):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM face_instances WHERE id=?", (instance_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Face not found")
        photo = conn.execute("SELECT path, thumb_path, width, height FROM photos WHERE id=?",
                             (row["photo_id"],)).fetchone()
    try:
        # crop from the 640px thumbnail when available — decoding RAW previews repeatedly was wasteful
        src = db.resolve_path(photo["thumb_path"]) if photo["thumb_path"] else None
        if src and os.path.exists(src) and photo["width"]:
            thumb = Image.open(src)
            thumb = ImageOps.exif_transpose(thumb).convert("RGB")
            scale = thumb.width / photo["width"] if photo["width"] else 1.0
            img = thumb
            sx, sy, sw, sh = (row["x"] * scale, row["y"] * scale, row["w"] * scale, row["h"] * scale)
        else:
            img = Image.open(photo_display_path(photo))
            img = ImageOps.exif_transpose(img).convert("RGB")
            sx, sy, sw, sh = (row["x"], row["y"], row["w"], row["h"])
        w, h = img.size
        cx, cy = sx + sw / 2, sy + sh / 2
        half = max(sw, sh) * 0.75
        box = (max(0, int(cx - half)), max(0, int(cy - half)),
               min(w, int(cx + half)), min(h, int(cy + half)))
        face = img.crop(box)
        face.thumbnail((160, 160))
        buf = io.BytesIO()
        face.save(buf, "JPEG", quality=85)
        return Response(buf.getvalue(), media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})
    except Exception as e:
        raise HTTPException(500, f"Could not crop face: {e}")


# ---------- stats ----------

@app.get("/api/projects/{pid}/stats")
def stats(pid: int):
    with db.connect() as conn:
        project_or_404(conn, pid)
        cnames = ceremony_names(conn, pid)
        total = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=?", (pid,)).fetchone()["c"]
        rejected = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND rejected=1", (pid,)).fetchone()["c"]
        favorites = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND favorite=1", (pid,)).fetchone()["c"]
        avg_q = conn.execute("SELECT AVG(quality) a FROM photos WHERE project_id=?", (pid,)).fetchone()["a"] or 0
        blurry = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND sharpness<32", (pid,)).fetchone()["c"]
        dark = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND exposure='dark'", (pid,)).fetchone()["c"]
        bright = conn.execute("SELECT COUNT(*) c FROM photos WHERE project_id=? AND exposure='bright'", (pid,)).fetchone()["c"]
        scene_rows = conn.execute("SELECT scene, COUNT(*) c FROM photos WHERE project_id=? GROUP BY scene", (pid,)).fetchall()
        rate_rows = conn.execute("SELECT rating, COUNT(*) c FROM photos WHERE project_id=? GROUP BY rating", (pid,)).fetchall()
        cer_rows = conn.execute(
            "SELECT ceremony_id, COUNT(*) c, AVG(quality) a FROM photos WHERE project_id=? GROUP BY ceremony_id",
            (pid,)).fetchall()
        top_rows = conn.execute(
            "SELECT id, quality FROM photos WHERE project_id=? AND rejected=0 ORDER BY quality DESC LIMIT 6",
            (pid,)).fetchall()
    per_ceremony = [{"ceremony": (cnames.get(r["ceremony_id"], "Unassigned") if r["ceremony_id"] else "Unassigned"),
                     "count": r["c"], "avg_quality": round(r["a"] or 0, 1)} for r in cer_rows]
    per_ceremony.sort(key=lambda x: -x["count"])
    return {
        "total": total, "rejected": rejected, "favorites": favorites,
        "avg_quality": round(avg_q, 1), "blurry": blurry, "dark": dark, "bright": bright,
        "scene_split": {r["scene"]: r["c"] for r in scene_rows},
        "rating_dist": {str(r["rating"]): r["c"] for r in rate_rows},
        "per_ceremony": per_ceremony,
        "top_photos": [{"id": r["id"], "quality": round(r["quality"], 1)} for r in top_rows],
    }


# ---------- settings & cloud AI ----------

@app.get("/api/settings")
def get_settings_endpoint():
    s = db.get_settings()
    return {"api_base": s.get("api_base", "https://api.openai.com/v1"),
            "api_key": "••••••••" + s["api_key"][-4:] if s.get("api_key") else "",
            "has_key": bool(s.get("api_key")),
            "vision_model": s.get("vision_model", "gpt-4o-mini"),
            "watermark": s.get("watermark", ""),
            "photographer": s.get("photographer", ""),
            "filename_prefix": s.get("filename_prefix", "")}


@app.post("/api/settings")
def save_settings(payload: dict = Body(...)):
    if "api_base" in payload:
        db.set_setting("api_base", (payload["api_base"] or "").strip())
    if payload.get("api_key") and not payload["api_key"].startswith("••"):
        db.set_setting("api_key", payload["api_key"].strip())
    if payload.get("clear_key"):
        db.set_setting("api_key", "")
    if "vision_model" in payload:
        db.set_setting("vision_model", (payload["vision_model"] or "gpt-4o-mini").strip())
    if "watermark" in payload:
        db.set_setting("watermark", (payload["watermark"] or "").strip())
    if "photographer" in payload:
        db.set_setting("photographer", (payload["photographer"] or "").strip())
    if "filename_prefix" in payload:
        db.set_setting("filename_prefix", (payload["filename_prefix"] or "").strip())
    return {"ok": True}


@app.post("/api/settings/test")
def test_settings():
    return cloud_ai.test_connection()


@app.post("/api/projects/{pid}/analyze-cloud")
def analyze_cloud(pid: int, payload: dict = Body(...)):
    """Analyze up to `limit` (default 15) not-yet-analyzed photos. Client re-calls until remaining=0."""
    limit = max(1, min(50, int(payload.get("limit") or 15)))
    settings = db.get_settings()
    if not settings.get("api_key"):
        raise HTTPException(400, "No API key configured. Add one in Settings.")
    with db.connect() as conn:
        project_or_404(conn, pid)
        rows = conn.execute(
            "SELECT * FROM photos WHERE project_id=? AND cloud_analyzed=0 LIMIT ?", (pid, limit)).fetchall()
        remaining = conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE project_id=? AND cloud_analyzed=0", (pid,)).fetchone()["c"]
    done = 0
    for r in rows:
        thumb = db.resolve_path(r["thumb_path"] or r["path"])
        try:
            with open(thumb, "rb") as f:
                img_bytes = f.read()
        except Exception:
            img_bytes = None
        try:
            result = cloud_ai.analyze_photo_cloud(db.resolve_path(r["path"]), settings, img_bytes)
        except cloud_ai.CloudAIError as e:
            # stop the whole batch — nothing gets marked analyzed on failure
            return JSONResponse(status_code=502, content={
                "detail": f"AI analysis failed: {e}",
                "analyzed": done,
                "remaining": remaining,
            })
        tags = list(set((json.loads(r["tags"] or "[]")) + (result.get("tags") or [])))
        if result.get("ceremony_hint"):
            tags.append(result["ceremony_hint"])
        if result.get("portfolio_worthy"):
            tags.append("portfolio-worthy")
        upd = {"caption": result["caption"], "cloud_analyzed": 1,
               "tags": json.dumps(tags[:24])}
        if result.get("scene"):
            upd["scene"] = result["scene"]
        sets = ", ".join(f"{k}=?" for k in upd)
        with db.connect() as conn:
            conn.execute(f"UPDATE photos SET {sets} WHERE id=?", (*upd.values(), r["id"]))
        done += 1
    return {"analyzed": done, "remaining": max(0, remaining - len(rows))}


# ---------- static frontend ----------

@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(STATIC_DIR, "index.html"), "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
