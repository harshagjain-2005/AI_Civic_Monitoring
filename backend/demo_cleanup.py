"""Administrator deletion with separate demo and retained operational policies."""
import json
from pathlib import Path
import time
from uuid import uuid4

from . import evidence_media as media
from .incidents import category, dump, NAMES


class Conflict(Exception):
    pass


def _path(root, relative):
    # Never follow redirected package directories, including Windows junctions.
    path = root / relative
    if (Path(relative).is_absolute() or ".." in Path(relative).parts or
            path != media.safe(root, relative) or path.is_symlink()):
        raise ValueError("Invalid archive path")
    return path


def _projection(row):
    name = Path(str(row.get("evidence") or "").replace("\\", "/")).name
    cat = category(row.get("category") or row.get("violation") or row.get("type"))
    if name and cat in NAMES:
        return Path(cat) / name


def cleanup(store, history):
    """Committed cleanup jobs survive locked clips, interruptions and application restarts."""
    with store.db(True) as db:
        jobs = db.execute("SELECT path,sha256 FROM demo_file_cleanup").fetchall()
        if not jobs:
            return 0
        keep = {Path(r[0]) for r in db.execute("SELECT path FROM assets")}
        keep.update(_projection(r) for r in history)
        keep.update(_projection(json.loads(r[0])) for r in db.execute("SELECT payload FROM history_retry"))
        pending = 0
        for relative, expected in jobs:
            try:
                path = _path(store.root, relative)
                if Path(relative) not in keep and path.exists():
                    if media.checksum(path) != expected:
                        pending += 1
                        continue
                    path.unlink()
                if path.parent.parent == store.root / "incidents":
                    try:
                        path.parent.rmdir()  # Empty package only.
                    except OSError:
                        pass
            except (OSError, ValueError):
                pending += 1
                continue
            db.execute("DELETE FROM demo_file_cleanup WHERE path=?", (relative,))
        return pending


def operational_block(store, db, row):
    """Apply the same policy in the UI and again inside the write transaction."""
    if row["scope"] not in ("live", "file") or row["lifecycle"] != "completed":
        return "Only completed operational incidents can be removed."
    meta = json.loads(row["meta"])
    if meta.get("legal_hold") or meta.get("retention_hold") or meta.get("publication") == "ai_demo":
        return "Protected evidence."
    if row["review"] not in ("accepted", "rejected") or row["state"] not in ("available","partial","missing"):
        return "Finish evidence capture and human review first."
    decision = db.execute("""SELECT decided FROM decisions WHERE incident=? AND version=?
                            AND decision=?""",(row["id"],row["version"],row["review"])).fetchone()
    if not decision or not decision[0]:
        return "A recorded final review is required."
    if db.execute("SELECT 1 FROM history_retry WHERE incident=?", (row["id"],)).fetchone():
        return "History publication must finish first."
    retention = store.retention or 30*86400
    if max(row["created"],row["ready"] or 0,decision[0]) + retention > time.time():
        return f"Protected by {retention/86400:g}-day retention after capture and review."
    return None


def delete(store, service, history, save, administrator, ids, check_sources, *, category_filter=None, reason=None):
    """None selects all demo rows. Validate the entire selection before any mutation."""
    batch = uuid4().hex
    changed = False
    operational = reason is not None
    if operational and (not ids or not reason.strip() or category_filter):
        raise Conflict("Operational deletion requires a selection and reason.")
    scopes = ("live","file") if operational else ("demo",)
    try:
        with store.db() as db:
            db.execute("ATTACH DATABASE ? AS disposal", (str(service.storage().path),))
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TEMP TABLE selected(id TEXT PRIMARY KEY)")
            if category_filter:
                if category_filter not in NAMES or ids is not None:
                    raise Conflict("Invalid demo category.")
                db.execute("INSERT INTO selected SELECT id FROM incidents WHERE scope='demo' AND category=?",
                           (category_filter,))
            elif ids is None:
                db.execute("INSERT INTO selected SELECT id FROM incidents WHERE scope='demo'")
            else:
                db.executemany("INSERT INTO selected VALUES(?)", ((uid,) for uid in ids))
            rows = db.execute("SELECT * FROM incidents JOIN selected USING(id)").fetchall()
            if ids is not None and len(rows) != len(ids):
                raise Conflict("Selection changed. Refresh the dossier.")
            sources = {r["source"] for r in rows}
            selected = {r["id"] for r in rows}
            legacy, reviews = set(), set()
            for r in rows:
                meta = json.loads(r["meta"])
                if operational:
                    if block := operational_block(store, db, r):
                        raise Conflict(block)
                elif r["scope"] != "demo" or meta.get("source_type") in ("stream", "webcam"):
                    raise Conflict("Only demonstration evidence can be deleted.")
                if r["state"] in ("pending", "processing") or r["lifecycle"] == "active":
                    raise Conflict("Stop the affected AI and wait for evidence to finish saving.")
                if meta.get("review_id"):
                    reviews.add(meta["review_id"])
                if r["lifecycle"] == "historical" and meta.get("legacy_id") is not None:
                    legacy.add((meta["legacy_id"], r["source"], r["stamp"]))
            if ids is None and category_filter in (None,"garbage"):
                # Expired or interrupted review writes may have no dossier row.
                for uid, cid in db.execute("""SELECT id,json_extract(meta,'$.camera_id')
                        FROM disposal.reviews WHERE json_extract(meta,'$.scope')='demo'
                        AND id NOT IN (SELECT id FROM incidents)"""):
                    reviews.add(uid)
                    if cid:
                        sources.add(cid)
            check_sources(sources)
            db.execute("CREATE TEMP TABLE linked(id TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO linked VALUES(?)", ((uid,) for uid in reviews | selected))
            for row in db.execute("SELECT * FROM disposal.reviews JOIN linked USING(id)"):
                review = json.loads(row["meta"])
                if review.get("scope") not in scopes or (not operational and review.get("source_type") in ("stream","webcam")):
                    raise Conflict("Review scope does not match the deletion request.")
                if operational and (row["status"] not in ("confirmed","rejected") or
                                    row["status"]=="confirmed" and not row["projected"]):
                    raise Conflict("Disposal review and publication must finish first.")
            if db.execute("""SELECT 1 FROM incidents WHERE id NOT IN selected AND
                    (id IN linked OR json_extract(meta,'$.review_id') IN linked)""").fetchone():
                raise Conflict("Another incident still references this review.")
            files, kept, retained = set(), set(), []
            for uid, relative in db.execute("SELECT incident,path FROM assets"):
                (files if uid in selected else kept).add(Path(relative))
            for row in history:
                remove = (row.get("incident_id") in selected or row.get("review_id") in reviews or
                          (not row.get("incident_id") and (row.get("id"), row.get("camera_id"),
                           row.get("timestamp") or "") in legacy))
                if remove and row.get("scope") not in (None, *scopes):
                    raise Conflict("History has conflicting evidence scope.")
                if not remove:
                    retained.append(row)
                if relative := _projection(row):
                    (files if remove else kept).add(relative)
            for uid, payload in db.execute("SELECT incident,payload FROM history_retry"):
                if relative := _projection(json.loads(payload)):
                    (files if uid in selected else kept).add(relative)
            for uid in selected:
                if not uid or uid in (".", "..") or Path(uid).name != uid:
                    raise ValueError("Invalid incident identifier")
                folder = _path(store.root, Path("incidents") / uid)
                if folder.is_dir():
                    files.update(p.relative_to(store.root) for p in folder.iterdir()
                                 if p.suffix.lower() in (".jpg", ".jpeg", ".mp4"))
            jobs = []
            for relative in files - kept:
                path = _path(store.root, relative)
                parts = relative.parts
                if not ((len(parts) == 3 and parts[0] == "incidents" and parts[1] in selected)
                        or (len(parts) == 2 and parts[0] in NAMES)) or path.suffix.lower() not in (".jpg",".jpeg",".mp4"):
                    raise ValueError("Invalid media location")
                if path.is_file():
                    jobs.append((relative.as_posix(), media.checksum(path), batch))
            targets = [{k:r[k] for k in ("id","source","category","session","review","scope")} for r in rows]
            if operational:
                for target in targets:
                    target["reason"] = reason
                    target["decisions"] = [dict(d) for d in db.execute(
                        "SELECT * FROM decisions WHERE incident=? ORDER BY version",(target["id"],))]
            targets.extend(dict(id=uid, review_only=True) for uid in sorted(reviews - selected))
            action = ("operational_delete" if operational else "category_"+category_filter if category_filter
                      else "reset" if ids is None else "delete")
            db.execute("INSERT INTO demo_deletion_audit VALUES(?,?,?,?,?,?)",
                       (batch,time.time(),administrator,action,dump(targets),len(jobs)))
            db.executemany("INSERT INTO demo_file_cleanup VALUES(?,?,?)", jobs)
            for table in ("assets","observations","decisions","history_retry"):
                db.execute(f"DELETE FROM {table} WHERE incident IN selected")
            db.execute("DELETE FROM disposal.frames WHERE id IN linked")
            db.execute("DELETE FROM disposal.reviews WHERE id IN linked")
            db.execute("DELETE FROM receipts WHERE id IN linked")
            db.execute("DELETE FROM incidents WHERE id IN selected")
            # Partial deletion must not change the session of any retained occurrence.
            if ids is None:
                for cid in sources:
                    if store.cameras.get(cid, {}).get("is_demo_footage"):
                        db.execute("""DELETE FROM sessions WHERE source=? AND NOT EXISTS
                                      (SELECT 1 FROM incidents WHERE source=?)""", (cid,cid))
            if len(retained) != len(history):
                save(retained)
                changed = True
    except Exception:
        if changed:
            save(history)
        raise
    history[:] = retained
    removed = selected | reviews
    recent = [e for e in service.recent if e.get("id") not in removed]
    service.recent.clear()
    service.recent.extend(recent)
    return removed, sources, dict(deleted=len(rows), batch=batch, pending=cleanup(store, history))

