"""SQLite storage layer for ShaadiLens."""
import sqlite3
import json
import re
import os
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("SHAADILENS_DATA", os.path.join(BASE_DIR, "data"))
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
THUMB_DIR = os.path.join(DATA_DIR, "thumbs")
PREVIEW_DIR = os.path.join(DATA_DIR, "previews")
DB_PATH = os.path.join(DATA_DIR, "shaadilens.db")


def ensure_dirs():
    for d in (DATA_DIR, UPLOAD_DIR, THUMB_DIR, PREVIEW_DIR):
        os.makedirs(d, exist_ok=True)


def resolve_path(p: str) -> str:
    """DB stores paths relative to DATA_DIR so the project folder can move freely."""
    if not p:
        return p
    if os.path.isabs(p):
        return p
    return os.path.join(DATA_DIR, p.replace("/", os.sep))


def connect():
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def migrate_absolute_paths(conn):
    """One-time migration: strip the old absolute DATA_DIR prefix from photo paths."""
    data_prefix = os.path.normcase(os.path.normpath(DATA_DIR) + os.sep)
    for r in conn.execute("SELECT id, path, thumb_path FROM photos").fetchall():
        for col in ("path", "thumb_path"):
            v = r[col]
            if not v:
                continue
            nv = os.path.normpath(v)
            if os.path.normcase(nv).startswith(data_prefix):
                rel = os.path.relpath(nv, DATA_DIR).replace(os.sep, "/")
                conn.execute(f"UPDATE photos SET {col}=? WHERE id=?", (rel, r["id"]))


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    couple_names TEXT NOT NULL DEFAULT '',
    wedding_date TEXT,
    venue TEXT,
    wedding_type TEXT NOT NULL DEFAULT 'hindu-north',
    photographer TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ceremonies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    start_time TEXT
);

CREATE TABLE IF NOT EXISTS photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    ceremony_id INTEGER REFERENCES ceremonies(id) ON DELETE SET NULL,
    filename TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    thumb_path TEXT,
    width INTEGER,
    height INTEGER,
    taken_at TEXT,
    uploaded_at TEXT NOT NULL,
    scene TEXT DEFAULT 'unsure',
    scene_confidence REAL DEFAULT 0,
    sharpness REAL DEFAULT 0,
    exposure TEXT DEFAULT 'ok',
    contrast REAL DEFAULT 0,
    brightness REAL DEFAULT 128,
    faces INTEGER DEFAULT 0,
    smiling_faces INTEGER DEFAULT 0,
    quality REAL DEFAULT 0,
    phash TEXT,
    burst_group INTEGER,
    burst_best INTEGER DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    caption TEXT DEFAULT '',
    palette TEXT DEFAULT '[]',
    camera_info TEXT DEFAULT '',
    file_hash TEXT DEFAULT '',
    preview_path TEXT DEFAULT '',
    rating INTEGER DEFAULT 0,
    favorite INTEGER DEFAULT 0,
    rejected INTEGER DEFAULT 0,
    cloud_analyzed INTEGER DEFAULT 0,
    camera_body TEXT DEFAULT '',
    closed_eyes INTEGER,
    in_place INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS camera_offsets (
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    camera_body TEXT NOT NULL,
    offset_seconds INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (project_id, camera_body)
);

CREATE TABLE IF NOT EXISTS shotlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    category TEXT NOT NULL DEFAULT 'General',
    text TEXT NOT NULL,
    keywords TEXT NOT NULL DEFAULT '[]',
    done INTEGER DEFAULT 0,
    auto_done INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS albums (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS album_photos (
    album_id INTEGER NOT NULL REFERENCES albums(id) ON DELETE CASCADE,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (album_id, photo_id)
);

CREATE TABLE IF NOT EXISTS face_people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT '',
    rep_instance_id INTEGER,
    photo_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS face_instances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    person_id INTEGER REFERENCES face_people(id) ON DELETE SET NULL,
    x INTEGER NOT NULL, y INTEGER NOT NULL, w INTEGER NOT NULL, h INTEGER NOT NULL,
    score REAL DEFAULT 0,
    embedding TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS face_links (
    a_id INTEGER NOT NULL REFERENCES face_instances(id) ON DELETE CASCADE,
    b_id INTEGER NOT NULL REFERENCES face_instances(id) ON DELETE CASCADE,
    PRIMARY KEY (a_id, b_id)
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_photos_project ON photos(project_id);
CREATE INDEX IF NOT EXISTS idx_photos_ceremony ON photos(ceremony_id);
CREATE INDEX IF NOT EXISTS idx_ceremonies_project ON ceremonies(project_id);
"""


def init_db():
    ensure_dirs()
    with connect() as conn:
        conn.executescript(SCHEMA)
        # migrations for older DBs
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(photos)").fetchall()]
        if "camera_info" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN camera_info TEXT DEFAULT ''")
        if "faces_scanned" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN faces_scanned INTEGER DEFAULT 0")
        if "file_hash" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN file_hash TEXT DEFAULT ''")
        if "preview_path" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN preview_path TEXT DEFAULT ''")
        if "camera_body" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN camera_body TEXT DEFAULT ''")
            # older rows: the body is the first part of camera_info unless that part is a lens/exposure value
            for r in conn.execute("SELECT id, camera_info FROM photos WHERE camera_info != ''").fetchall():
                first = r["camera_info"].split(" · ")[0]
                if not re.match(r"^(\d+mm|f/|ISO|1/|\d+(\.\d+)?s$)", first):
                    conn.execute("UPDATE photos SET camera_body=? WHERE id=?", (first, r["id"]))
        if "closed_eyes" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN closed_eyes INTEGER")
        if "in_place" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN in_place INTEGER DEFAULT 0")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_instances_project ON face_instances(project_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_instances_person ON face_instances(person_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_instances_photo ON face_instances(photo_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_file_hash ON photos(file_hash)")
        migrate_absolute_paths(conn)


def row_to_dict(row):
    d = dict(row)
    for key in ("tags", "palette", "keywords"):
        if key in d and isinstance(d[key], str):
            try:
                d[key] = json.loads(d[key])
            except Exception:
                d[key] = []
    for key in ("favorite", "rejected", "burst_best", "done", "auto_done", "cloud_analyzed"):
        if key in d:
            d[key] = bool(d[key])
    return d


def get_settings():
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


def set_setting(key, value):
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S")
