"""One-file backup of a wedding: every DB row plus the files ShaadiLens made or copied.

Photos imported in place (folder import) stay where they are and are not in the backup;
the restored wedding points at the same paths, so restore on a PC that has that folder.
"""
import json
import os
import re
import zipfile

from . import db

FORMAT = 1


def _rows(conn, sql, args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def export_project(pid: int, dest_path: str) -> dict:
    with db.connect() as conn:
        project = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        if not project:
            raise KeyError(pid)
        data = {"format": FORMAT, "project": dict(project), "tables": {}}
        t = data["tables"]
        for name in ("ceremonies", "photos", "albums", "shotlist_items", "face_people",
                     "face_instances", "camera_offsets"):
            t[name] = _rows(conn, f"SELECT * FROM {name} WHERE project_id=?", (pid,))
        t["album_photos"] = _rows(conn, "SELECT ap.* FROM album_photos ap JOIN albums a ON a.id=ap.album_id "
                                        "WHERE a.project_id=?", (pid,))
        t["face_links"] = _rows(conn, "SELECT l.* FROM face_links l JOIN face_instances f ON f.id=l.a_id "
                                      "WHERE f.project_id=?", (pid,))
    files, missing = 0, 0
    with zipfile.ZipFile(dest_path, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        zf.writestr("shaadilens.json", json.dumps(data))
        for p in data["tables"]["photos"]:
            cols = ("thumb_path", "preview_path") if p["in_place"] else ("path", "thumb_path", "preview_path")
            for col in cols:
                rel = p.get(col)
                if not rel:
                    continue
                full = db.resolve_path(rel)
                if os.path.exists(full):
                    zf.write(full, "files/" + rel)
                    files += 1
                else:
                    missing += 1
    return {"photos": len(data["tables"]["photos"]), "files": files, "missing": missing}


def _new_rel(rel: str, old_pid: int, new_pid: int) -> str:
    """uploads/3/a.jpg -> uploads/7/a.jpg, so a restore never overwrites the live wedding."""
    return re.sub(rf"^(uploads|thumbs|previews)/{old_pid}/", rf"\g<1>/{new_pid}/", rel)


def _insert(conn, table: str, row: dict, cols_cache: dict):
    if table not in cols_cache:
        cols_cache[table] = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    row = {k: v for k, v in row.items() if k in cols_cache[table]}
    keys = list(row)
    cur = conn.execute(f"INSERT INTO {table}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                       [row[k] for k in keys])
    return cur.lastrowid


def restore_project(zip_path: str) -> dict:
    with zipfile.ZipFile(zip_path) as zf:
        try:
            data = json.loads(zf.read("shaadilens.json"))
        except KeyError:
            raise ValueError("This is not a ShaadiLens backup file")
        if data.get("format") != FORMAT:
            raise ValueError("This backup was made by a newer ShaadiLens. Update the app first")
        names = set(zf.namelist())
        t = data["tables"]
        old_pid = data["project"]["id"]
        cols = {}
        with db.connect() as conn:
            for p in t["photos"]:
                if p["in_place"] and conn.execute("SELECT 1 FROM photos WHERE path=?", (p["path"],)).fetchone():
                    raise FileExistsError("The photos in this backup are still in a wedding on this PC. "
                                          "Delete that wedding first, or restore on another PC")
            proj = {k: v for k, v in data["project"].items() if k != "id"}
            proj["name"] = proj["name"] + " (restored)"
            new_pid = _insert(conn, "projects", proj, cols)
            m = {name: {} for name in ("ceremonies", "photos", "albums", "face_people", "face_instances")}

            def add(table, row, **changes):
                old = row.get("id")
                r = {k: v for k, v in row.items() if k != "id"}
                r.update(changes)
                new = _insert(conn, table, r, cols)
                if table in m:
                    m[table][old] = new

            for r in t["ceremonies"]:
                add("ceremonies", r, project_id=new_pid)
            for r in t["photos"]:
                ch = {"project_id": new_pid, "ceremony_id": m["ceremonies"].get(r["ceremony_id"])}
                for col in ("path", "thumb_path", "preview_path"):
                    if r.get(col) and not (col == "path" and r["in_place"]):
                        ch[col] = _new_rel(r[col], old_pid, new_pid)
                add("photos", r, **ch)
            for r in t["albums"]:
                add("albums", r, project_id=new_pid)
            for r in t["album_photos"]:
                if r["album_id"] in m["albums"] and r["photo_id"] in m["photos"]:
                    _insert(conn, "album_photos", dict(r, album_id=m["albums"][r["album_id"]],
                                                       photo_id=m["photos"][r["photo_id"]]), cols)
            for r in t["shotlist_items"]:
                add("shotlist_items", r, project_id=new_pid)
            for r in t["face_people"]:
                add("face_people", r, project_id=new_pid, rep_instance_id=None)
            for r in t["face_instances"]:
                if r["photo_id"] in m["photos"]:
                    add("face_instances", r, project_id=new_pid, photo_id=m["photos"][r["photo_id"]],
                        person_id=m["face_people"].get(r["person_id"]))
            for r in t["face_people"]:
                rep = m["face_instances"].get(r["rep_instance_id"])
                conn.execute("UPDATE face_people SET rep_instance_id=? WHERE id=?", (rep, m["face_people"][r["id"]]))
            for r in t["face_links"]:
                a, b = m["face_instances"].get(r["a_id"]), m["face_instances"].get(r["b_id"])
                if a and b:
                    _insert(conn, "face_links", {"a_id": a, "b_id": b}, cols)
            for r in t["camera_offsets"]:
                _insert(conn, "camera_offsets", dict(r, project_id=new_pid), cols)

            # files last: their names come from our own rows, never from the zip listing (no zip-slip)
            restored = 0
            for r in t["photos"]:
                for col in ("path", "thumb_path", "preview_path"):
                    rel = r.get(col)
                    if not rel or (col == "path" and r["in_place"]) or "files/" + rel not in names:
                        continue
                    dest = db.resolve_path(_new_rel(rel, old_pid, new_pid))
                    if not os.path.abspath(dest).startswith(os.path.abspath(db.DATA_DIR) + os.sep):
                        continue
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open("files/" + rel) as src, open(dest, "wb") as out:
                        while chunk := src.read(1 << 20):
                            out.write(chunk)
                    restored += 1
    return {"project_id": new_pid, "photos": len(t["photos"]), "files": restored}
