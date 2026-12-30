"""Single-host incident ledger, media-clock deduplication and durable evidence queue."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from uuid import uuid4

import cv2
import psutil

from . import evidence_media as media

NAMES = {"garbage": "LITTERING", "trespassing": "TRESPASSING", "noparking": "NO PARKING"}
STATES = ("pending", "processing", "available", "partial", "failed", "missing")


def category(value):
    token = "".join(c for c in str(value).lower() if c.isalnum())
    if token in ("garbage", "littering", "garbagethrowing", "garbagedumping", "illegaldumping"):
        return "garbage"
    if token in ("parking", "noparking"):
        return "noparking"
    return "trespassing" if token in ("trespass", "trespassing") else "unknown"


def dump(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), default=lambda v: v.tolist())


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()[:32]


def setting(key, default, minimum, maximum):
    return max(minimum, min(maximum, float(os.getenv("CIVICGUARD_EVIDENCE_"+key, default))))


SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents(
 id TEXT PRIMARY KEY, source TEXT NOT NULL, category TEXT NOT NULL
 CHECK(category IN ('garbage','noparking','trespassing','unknown')),
 scope TEXT NOT NULL CHECK(scope IN ('live','file','demo','test','unknown')),
 session TEXT NOT NULL, stamp TEXT NOT NULL, start REAL, confirmed REAL, ended REAL,
 lifecycle TEXT NOT NULL CHECK(lifecycle IN ('active','completed','historical')),
 review TEXT NOT NULL CHECK(review IN ('pending','accepted','rejected','investigate','unknown','expired')),
 state TEXT NOT NULL CHECK(state IN ('pending','processing','available','partial','failed','missing')),
 meta TEXT NOT NULL, created REAL NOT NULL, ready REAL, error TEXT,
 attempts INTEGER NOT NULL DEFAULT 0, due REAL, owner INTEGER, version INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS source_time ON incidents(source,category,session,start);
CREATE INDEX IF NOT EXISTS clock ON incidents(stamp DESC);
CREATE INDEX IF NOT EXISTS jobs ON incidents(state,due);
CREATE TABLE IF NOT EXISTS assets(
 incident TEXT REFERENCES incidents(id) ON DELETE RESTRICT, role TEXT NOT NULL,
 path TEXT NOT NULL, info TEXT NOT NULL, PRIMARY KEY(incident,role));
CREATE TABLE IF NOT EXISTS observations(
 incident TEXT REFERENCES incidents(id) ON DELETE RESTRICT, t REAL, jpeg BLOB NOT NULL,
 objects TEXT NOT NULL, PRIMARY KEY(incident,t));
CREATE TABLE IF NOT EXISTS decisions(
 incident TEXT REFERENCES incidents(id), version INTEGER, reviewer TEXT, decision TEXT,
 decided REAL, PRIMARY KEY(incident,version));
CREATE TABLE IF NOT EXISTS sessions(source TEXT PRIMARY KEY, token TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history_retry(incident TEXT PRIMARY KEY REFERENCES incidents(id), payload TEXT);
CREATE TABLE IF NOT EXISTS receipts(
 id TEXT PRIMARY KEY, source TEXT, category TEXT, session TEXT, t REAL, box TEXT, full INTEGER);
CREATE INDEX IF NOT EXISTS near_event ON receipts(source,category,session,t);
CREATE TABLE IF NOT EXISTS demo_deletion_audit(
 batch TEXT PRIMARY KEY, deleted_at REAL NOT NULL, administrator TEXT NOT NULL,
 action TEXT NOT NULL, targets TEXT NOT NULL, file_count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS demo_file_cleanup(
 path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, batch TEXT REFERENCES demo_deletion_audit(batch));
"""


class Store:
    def __init__(self, logs, evidence, cameras=(), history=(), *, worker=True):
        self.root = Path(evidence).resolve()
        self.path = Path(logs)/"incidents.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cameras = {c["id"]: c for c in cameras}
        self.demo_files = {os.path.normcase(os.path.abspath(c["source_uri"])) for c in cameras
                           if c.get("is_demo_footage") and c.get("source_uri")}
        self.pre = setting("PRE", 4, 0, 15)
        self.post = setting("POST", 4, 0, 15)
        self.span = setting("SPAN", 16, 2, 60)
        self.period = 1/setting("FPS", 6, 1, 15)
        self.cap = setting("BUFFER_MB", 48, 2, 256)*2**20
        self.limit = setting("LIMIT_MB", 4096, 1, 1048576)*2**20
        self.staging = setting("STAGING_MB", 512, 1, 8192)*2**20
        self.retention = setting("RETENTION_DAYS", 0, 0, 36500)*86400
        self.wake = threading.Event()
        self.notification_change = threading.Condition()
        self.notification_version = uuid4().hex
        self.lock = threading.Lock()
        self.enabled = worker
        self.thread = None
        # At most one outstanding frame per camera, across two compressor threads.
        self.compress = ThreadPoolExecutor(max_workers=2, thread_name_prefix="incident-jpeg") if worker else None
        with self.db() as db:
            # Fresh ledgers can release transient JPEG pages on commit. Do not
            # VACUUM a live database or change an existing ledger's layout.
            if not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                db.execute("PRAGMA auto_vacuum=FULL")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            # Only requeue claims whose previous owner has exited.
            for pid, in db.execute("""SELECT DISTINCT json_extract(meta,'$.pid') FROM incidents
                                    WHERE lifecycle='active'""").fetchall():
                if pid and not psutil.pid_exists(pid):
                    db.execute("""UPDATE incidents SET lifecycle='completed' WHERE lifecycle='active'
                               AND json_extract(meta,'$.pid')=?""", (pid,))
            for pid, in db.execute("SELECT DISTINCT owner FROM incidents WHERE owner IS NOT NULL"):
                if not psutil.pid_exists(pid):
                    db.execute("""UPDATE incidents SET state='pending',due=?,owner=NULL,
                                  lifecycle='completed' WHERE owner=? AND state IN ('pending','processing')""",
                               (time.time(), pid))
        self.migrate(history)
        with self.db() as db:
            if db.execute("SELECT 1 FROM incidents WHERE state='pending'").fetchone():
                self.kick()

    @contextmanager
    def db(self, write=False):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            with con:
                if write:
                    con.execute("BEGIN IMMEDIATE")
                yield con
        finally:
            con.close()

    def notify_publication(self):
        # The committed incident is the notification. The version just wakes
        # waiting viewers, including two cameras publishing close together.
        with self.notification_change:
            self.notification_version = uuid4().hex
            self.notification_change.notify_all()

    def storage_health(self):
        """Administrative signal only. Limits never cause historical deletion."""
        with self.db() as db:
            used = db.execute("""SELECT coalesce(sum(json_extract(info,'$.bytes')),0)
                              FROM assets WHERE role!='historical'""").fetchone()[0]
            staged = db.execute("SELECT COALESCE(sum(length(jpeg)),0) FROM observations").fetchone()[0]
        warnings = []
        if used >= .8*self.limit:
            warnings.append("Evidence archive has reached 80% of its limit.")
        if staged >= .8*self.staging:
            warnings.append("Evidence staging has reached 80% of capacity.")
        free = None
        try:
            free = min(shutil.disk_usage(p).free for p in
                       (self.path.parent, self.root if self.root.exists() else self.root.parent))
            if free < max(1024*2**20, 2*self.staging):
                warnings.append("Low free space on the evidence or database volume.")
        except OSError:
            warnings.append("Free disk space could not be measured.")
        return dict(used_bytes=used, limit_bytes=self.limit, staged_bytes=staged,
                    staging_limit_bytes=self.staging, free_bytes=free, warnings=warnings)

    def migrate(self, history):
        """Import a read-only index. Historical images keep their original paths."""
        with self.db(True) as db:
            known = {x[0] for x in db.execute("SELECT id FROM incidents")}
            # Deleting a demo shifts array offsets. Existing historical records
            # must retain their identities even if the old positional hash changes.
            imported = set(map(tuple, db.execute("""SELECT json_extract(meta,'$.legacy_id'),source,stamp
                FROM incidents WHERE lifecycle='historical'""")))
            for i, old in enumerate(history):
                if old.get("incident_id") in known or old.get("review_id") in known:
                    continue
                if not old.get("incident_id") and old.get("id") is not None and (
                        old["id"], old.get("camera_id") or "_unrecorded", old.get("timestamp") or "") in imported:
                    continue
                uid = old.get("incident_id") or "old-"+digest([old.get("id", i), old.get("timestamp"), old.get("evidence"), i])
                if uid in known:
                    continue
                cid = old.get("camera_id") or "_unrecorded"
                cfg = self.cameras.get(cid, {})
                scope = ("demo" if cfg.get("is_demo_footage") else
                         "file" if cfg.get("source_type") == "file" else "live" if cfg else "unknown")
                cat = category(old.get("category") or old.get("violation") or old.get("type"))
                meta = {k: old.get(k) for k in ("camera_name","zone_id","track_id","confidence","risk","review_id")}
                meta.update(legacy_id=old.get("id"), subtype=old.get("violation") or cat,
                            verification="Historical record. Timing and session unknown.")
                filename = Path(str(old.get("evidence") or "").replace("\\","/")).name
                state, error = "missing", "No readable historical snapshot"
                if filename and cat in NAMES:
                    try:
                        path = media.safe(self.root, Path(cat)/filename)
                        raw = path.read_bytes()
                        h, w = media.decode(raw).shape[:2]
                        state, error = "partial", "Historical snapshot only"
                    except (ValueError, OSError, cv2.error):
                        pass
                db.execute("""INSERT INTO incidents(id,source,category,scope,session,stamp,lifecycle,
                              review,state,meta,created,error) VALUES(?,?,?,?,?,?,'historical',?,?,?,?,?)""",
                           (uid,cid,cat,scope,"unknown",old.get("timestamp") or "",
                            "accepted" if old.get("review_id") else "unknown",state,dump(meta),time.time(),error))
                if state == "partial":
                    self.asset(db, uid, "historical", path, dict(width=w, height=h, mime="image/jpeg"))

    def asset(self, db, uid, role, path, info):
        info.update(bytes=path.stat().st_size, sha256=media.checksum(path), created=path.stat().st_mtime)
        db.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?,?)",
                   (uid, role, path.relative_to(self.root).as_posix(), dump(info)))

    def new_session(self, cid):
        token = uuid4().hex
        with self.db(True) as db:
            db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?)", (cid,token))
        return token

    def defer_history(self, uid, payload):
        with self.db(True) as db:
            db.execute("INSERT OR IGNORE INTO history_retry VALUES(?,?)",(uid,dump(payload)))

    def recover_history(self, save, history):
        known = {r.get("incident_id") for r in history}
        with self.db() as db:
            rows = db.execute("SELECT * FROM history_retry").fetchall()
        for uid, payload in rows:
            try:
                if uid not in known:
                    save(json.loads(payload))
            except OSError:
                continue
            with self.db(True) as db:
                db.execute("DELETE FROM history_retry WHERE incident=?", (uid,))

    def begin(self, ctx, cid, name, now, frame, revision):
        cfg = self.cameras.get(cid, {})
        src = ctx.get("disposal_source") or cfg.get("source_type") or "unknown"
        file = ctx.get("disposal_file")
        epoch = (cid, src, file, ctx.get("disposal_epoch", 0), frame.shape[:2], revision)
        state = ctx.get("capture")
        if state and (state["epoch"] != epoch or now < state["last"]):
            self.finish(ctx)
            state = None
        if state is None:
            scope = "live" if src in ("webcam", "stream") else "file" if src == "file" else "unknown"
            if src == "file" and (cfg.get("is_demo_footage") or
                    (file and os.path.normcase(os.path.abspath(file)) in self.demo_files)):
                scope = "demo"
            if os.getenv("CIVICGUARD_EVALUATION") == "1":
                scope = "test"
            if src == "file":
                with self.db() as db:
                    token = db.execute("SELECT token FROM sessions WHERE source=?", (cid,)).fetchone()
                identity = os.path.normcase(os.path.abspath(file or cfg.get("source_uri") or cid))
                try:
                    stat = os.stat(identity)
                    fingerprint = (stat.st_size, stat.st_mtime_ns)
                except OSError:
                    fingerprint = None
                session = digest([cid,identity,fingerprint,revision,token[0] if token else "initial",scope])
            else:
                session = uuid4().hex
            state = ctx["capture"] = dict(source=cid, camera_name=name or cfg.get("name") or cid,
                scope=scope, source_type=src, session=session, revision=revision, epoch=epoch,
                generation=uuid4().hex, frames=deque(), size=0, pending={}, seen=set(), last=now)
            if (src == "file" and scope == "demo" and cfg.get("is_demo_footage")
                    and cfg.get("source_type") == "file" and cfg.get("source_uri")
                    and identity == os.path.normcase(os.path.abspath(cfg["source_uri"])) and fingerprint):
                state["demo_file_key"] = digest([identity, fingerprint])
        state["last"] = now
        return state

    def observe(self, state, frame, actors, force=False):
        now = state["last"]
        self.flush(state)
        ring = state["frames"]
        if ring and now-ring[-1][0] < (.001 if force else self.period-.00001):
            return
        boxes = [dict(id=int(o["id"]), kind="person" if o.get("label")=="person" else "vehicle",
                      score=float(o["confidence"]), box=list(map(int,o["bbox"])))
                 for o in actors if o.get("id") is not None]
        if self.compress and not force:
            # Only retained samples need a private copy after process_frame returns.
            state["future"] = now, self.compress.submit(media.jpeg,frame.copy()), boxes
        else:
            try:
                self.append(state, now, media.jpeg(frame), boxes)
            except (ValueError, cv2.error):
                state["jpeg_failed"] = True

    def flush(self, state):
        future = state.pop("future", None)
        if future:
            t, task, boxes = future
            try:
                raw = task.result()
            except (ValueError, cv2.error):
                state["jpeg_failed"] = True
                return
            self.append(state, t, raw, boxes)

    def append(self,state,now,raw,boxes):
        ring = state["frames"]
        ring.append((now,raw,boxes))
        state["size"] += len(raw)
        while ring and (state["size"] > self.cap or now-ring[0][0] > self.span+self.pre+self.post):
            state["size"] -= len(ring.popleft()[1])
        for uid, deadline in list(state["pending"].items()):
            if now >= deadline:
                self.finalize(state,uid)
            elif time.monotonic() >= state["renew"][uid]:
                # A slow file worker can take over 30 wall seconds to observe four
                # seconds of media. Only time out stalled captures, never moving ones.
                with self.db(True) as db:
                    db.execute("""UPDATE incidents SET due=? WHERE id=? AND owner=?
                               AND state='pending'""",(time.time()+30,uid,os.getpid()))
                state["renew"][uid] = time.monotonic()+10

    @staticmethod
    def demo_session(state):
        # Keep historical manual decisions immutable on the first automated run.
        return digest([state["session"], "ai_demo"])

    def key(self, state, cat, t, box, full=False, event=None, *, automatic=False):
        """Persist file occurrence aliases even across seeks and process restarts."""
        # Re-entering the exact same callback must be a no-op, even within one pass.
        cache = state.setdefault("callbacks",{})
        signature = digest([cat,t,box,event,automatic])
        if signature in cache:
            return cache[signature]
        if len(cache)>=256:
            cache.pop(next(iter(cache)))
        if state["source_type"] != "file":
            cache[signature] = event or uuid4().hex
            return cache[signature]
        args = (state["source"], cat, self.demo_session(state) if automatic else state["session"])
        with self.db(True) as db:
            matches = db.execute("""SELECT * FROM receipts WHERE source=? AND category=? AND session=?
                                    AND t BETWEEN ? AND ? ORDER BY abs(t-?)""", (*args,t-1.25,t+1.25,t))
            for m in matches:
                if m["id"] in state["seen"]:
                    continue
                if (full and m["full"]) or (not full and not m["full"] and
                                            media.overlap(box,json.loads(m["box"])) >= .32):
                    state["seen"].add(m["id"])
                    cache[signature] = m["id"]
                    return m["id"]
            uid = uuid4().hex
            db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?,?)", (uid,*args,t,dump(box),int(full)))
            state["seen"].add(uid)
            cache[signature] = uid
            return uid

    def enqueue(self, state, uid, meta, frames=None):
        self.flush(state)
        cat = meta["category"]
        now, start = meta["confirm"], meta["start"]
        meta.update({k:state[k] for k in ("session","generation","scope","source","source_type","revision","camera_name")})
        post = self.post
        if cat == "garbage" and meta.get("profile") == "academic_demo" and state["source_type"] == "file":
            # Verification already follows the landing through departure. Count that
            # footage toward post-release coverage, retaining a second after decision.
            post = min(post, max(1., post - (now-start)))
        meta.update(event_id=uid, pid=os.getpid(), requested=[max(start, now-self.span)-self.pre, now+post],
                    clip_crf=int(setting("CRF", 21, 16, 26)),
                    pre=self.pre, post=post, sample_period=self.period,
                    capture_error=state.get("jpeg_failed", False))
        if meta.get("publication") == "ai_demo" and state.get("recording_end") is not None:
            # Describe the achievable source interval, preserving requested roll
            # lengths and the file boundary for inspection. Never pad or loop.
            meta["recording_end"] = state["recording_end"]
            meta["requested"] = [max(0.,meta["requested"][0]),min(state["recording_end"],now+post)]
        chosen = [f for f in (state["frames"] if frames is None else frames) if f[0] >= meta["requested"][0]]
        # The legacy column represents a human disposition. Store AI provenance
        # separately without inventing a decision or changing the schema.
        review = "unknown" if meta.get("publication") == "ai_demo" else "pending"
        if meta.get("publication") == "ai_demo" and frames is None:
            meta["session"] = self.demo_session(state)
        def insert():
            with self.db(True) as db:
                return db.execute("""INSERT INTO incidents
                (id,source,category,scope,session,stamp,start,confirmed,lifecycle,review,state,meta,created,due,owner)
                VALUES(?,?,?,?,?,?,?,?,'active',?,'pending',?,?,?,?) ON CONFLICT(id) DO NOTHING""",
                (uid,state["source"],cat,state["scope"],meta["session"],meta["timestamp"],start,now,review,
                 dump(meta),time.time(),time.time()+max(30,self.post*6),os.getpid())).rowcount
        try:
            inserted = insert()
        except sqlite3.OperationalError:
            inserted = insert()
        if not inserted:
            return False
        if meta.get("publication") == "ai_demo" and state["scope"] == "demo":
            self.notify_publication()
        try:
            self.stage(uid,chosen)
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.fail(uid, exc, terminal=True)
            return True
        state["pending"][uid] = now+post
        state.setdefault("renew",{})[uid] = time.monotonic()+10
        self.kick()
        if not self.post or frames is not None or meta.get("overlay_only"):
            self.finalize(state,uid)
        return True

    def stage(self, uid, frames):
        with self.db(True) as db:
            size = db.execute("SELECT COALESCE(sum(length(jpeg)),0) FROM observations").fetchone()[0]
            if size+sum(len(f[1]) for f in frames)>self.staging:
                raise OSError("Evidence staging capacity reached")
            db.executemany("INSERT OR IGNORE INTO observations VALUES(?,?,?,?)",
                           ((uid,t,b,dump(o)) for t,b,o in frames))

    def finalize(self, state, uid):
        deadline = state["pending"].pop(uid)
        state["renew"].pop(uid,None)
        try:
            with self.db() as db:
                row = db.execute("SELECT state,owner,confirmed FROM incidents WHERE id=?", (uid,)).fetchone()
            if not row or row["state"]!="pending" or row["owner"] != os.getpid():
                return
            self.stage(uid, [f for f in state.get("frames",()) if row["confirmed"] < f[0] <= deadline+.25])
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.fail(uid,exc,terminal=True)
            return
        with self.db(True) as db:
            db.execute("""UPDATE incidents SET due=?, owner=NULL WHERE id=? AND state='pending'""",
                       (time.time(),uid))
        self.kick()

    def finish(self, ctx):
        state = ctx.pop("capture", None)
        if state:
            self.flush(state)
            for uid in list(state["pending"]):
                self.finalize(state,uid)
            with self.db(True) as db:
                db.execute("""UPDATE incidents SET lifecycle='completed'
                    WHERE session IN (?,?) AND source=? AND lifecycle='active' AND json_extract(meta,'$.generation')=?""",
                    (state["session"],self.demo_session(state),state["source"],state["generation"]))

    def complete(self, uid, t):
        if uid:
            with self.db(True) as db:
                db.execute("UPDATE incidents SET lifecycle='completed',ended=? WHERE id=? AND lifecycle='active'",
                           (t,uid))

    def disposal(self, event, state, frames=None):
        uid = event["id"]
        start = state["last"] + event["release"] - event["time"]
        meta = {k:event.get(k) for k in (
            "timestamp","track_id","zone_id","score_type","confidence","profile","bbox","action_sha256",
            "action_threshold","source_drops","observations","decision_frame","configuration_hash","pipeline_version")}
        meta.update(review_id=uid, category="garbage", subtype=event["action"], start=start,
                    confirm=state["last"], full_view=event.get("spatial_scope")=="full_view",
                    review_blocked=event.get("review_blocked"),
                    kind="waste", verification=event.get("reason") or "Temporal disposal candidate",
                    model=", ".join(event.get("models", [])), mode="review")
        if (event.get("publication") == "ai_demo" and event.get("profile") == "academic_demo"
                and state["scope"] == "demo" and state["source_type"] == "file"):
            meta.update(publication="ai_demo", mode="ai_detected", actor_id=event["actor_id"],
                        actor_bbox=event.get("actor_bbox"), landed=event["landed"], size=event["size"],
                        demo_file_key=state.get("demo_file_key"))
        if self.enqueue(state, uid, meta, frames):
            self.complete(uid, state["last"])

    def decide(self, uid, status, reviewer, version=None, when=None):
        with self.db(True) as db:
            row = db.execute("SELECT review,version FROM incidents WHERE id=?", (uid,)).fetchone()
            if not row:
                return False
            if row["review"] == status:
                return True
            if version is not None and row["version"] != version:
                return False
            db.execute("UPDATE incidents SET review=?,version=version+1 WHERE id=?", (status,uid))
            db.execute("INSERT INTO decisions VALUES(?,?,?,?,?)",
                       (uid,row["version"]+1,reviewer,status,when or time.time()))
            return True

    def sync_review(self, event):
        if event["status"] == "confirmed" and not event.get("projected"):
            return
        status = {"confirmed":"accepted","inconclusive":"investigate","rejected":"rejected",
                  "expired":"expired"}.get(event["status"])
        if status:
            self.decide(event["id"],status,event.get("reviewer") or "retention",when=event.get("decided"))

    def recover_reviews(self, repo):
        before = None
        while True:
            rows = repo.list(before=before)
            for e in rows:
                with self.db() as db:
                    exists = db.execute("SELECT 1 FROM incidents WHERE id=?", (e["id"],)).fetchone()
                if not exists and e["status"] != "expired":
                    state = dict(source=e["camera_id"], camera_name=e.get("camera_name",e["camera_id"]),
                                 source_type=e.get("source_type","unknown"), scope=e.get("scope","unknown"),
                                 generation=e.get("generation"), session=e.get("session","unknown"),
                                 revision=e.get("revision"), last=e["time"], pending={})
                    with repo.db() as con:
                        frames = [(t,b,[]) for t,b in con.execute(
                            "SELECT t,jpeg FROM frames WHERE id=? ORDER BY t",(e["id"],))]
                    self.disposal(e,state,frames)
                self.sync_review(e)
            if len(rows)<50:
                return
            before = rows[-1]["created"]

    def kick(self):
        if not self.enabled:
            return
        with self.lock:
            self.wake.set()
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.run,name="evidence-encoder",daemon=True)
                self.thread.start()

    def run(self):
        while self.path.exists():
            self.wake.clear()
            try:
                if self.work():
                    continue
                with self.lock, self.db() as db:
                    if not self.wake.is_set() and not db.execute(
                            "SELECT 1 FROM incidents WHERE state='pending'").fetchone():
                        self.thread = None
                        return
            except Exception as exc:
                print("[evidence] queue error",type(exc).__name__)
            self.wake.wait(2)

    def drain(self, timeout=60):
        until = time.monotonic()+timeout
        while time.monotonic()<until:
            with self.db() as db:
                if not db.execute("SELECT 1 FROM incidents WHERE state IN ('processing','pending')").fetchone():
                    return
            time.sleep(.15)
        raise TimeoutError("Evidence queue did not drain")

    def fail(self, uid, exc, terminal=False):
        with self.db(True) as db:
            attempts = db.execute("SELECT attempts FROM incidents WHERE id=?",(uid,)).fetchone()[0]
            partial = db.execute("SELECT 1 FROM assets WHERE incident=?",(uid,)).fetchone()
            status = ("partial" if partial else "failed") if terminal or attempts>=3 else "pending"
            reason = str(exc) if isinstance(exc, ValueError) or type(exc) is OSError and not exc.filename else type(exc).__name__
            db.execute("UPDATE incidents SET state=?,error=?,due=?,owner=NULL WHERE id=?",
                       (status,reason[:160],time.time()+2**attempts,uid))

    def work(self):
        with self.db(True) as db:
            row = db.execute("SELECT * FROM incidents WHERE state='pending' AND due<=? ORDER BY due LIMIT 1",
                             (time.time(),)).fetchone()
            if not row:
                return False
            uid = row["id"]
            db.execute("UPDATE incidents SET state='processing', attempts=attempts+1,owner=? WHERE id=?",
                       (os.getpid(),uid))
        try:
            self.encode(uid,json.loads(row["meta"]))
        except Exception as exc:
            self.fail(uid,exc)
        return True

    def encode(self, uid, meta):
        with self.db() as db:
            frames = [(f["t"],f["jpeg"],json.loads(f["objects"])) for f in db.execute(
                "SELECT * FROM observations WHERE incident=? ORDER BY t",(uid,))]
        if not frames:
            raise ValueError("No usable frames in capture buffer")
        supplemented = 0
        if meta.get("publication") == "ai_demo" and meta.get("demo_file_key"):
            # The encoder may recover missing evidence samples from this same
            # registered recording. This never supplies detections to the verifier.
            cfg = self.cameras.get(meta["source"], {})
            if cfg.get("is_demo_footage") and cfg.get("source_type") == "file" and cfg.get("source_uri"):
                path = Path(cfg["source_uri"]).absolute()
                try:
                    stat = path.stat()
                    key = digest([os.path.normcase(str(path)), (stat.st_size, stat.st_mtime_ns)])
                    if key == meta["demo_file_key"]:
                        extra = media.demo_samples(path, frames, meta)
                        after = path.stat()
                        if extra and (stat.st_size,stat.st_mtime_ns) == (after.st_size,after.st_mtime_ns):
                            frames = sorted(frames + extra, key=lambda f:f[0])
                            supplemented = len(extra)
                except (OSError,cv2.error,ValueError):
                    pass  # Keep the original buffer and report any shortfall below.
        folder = media.safe(self.root, Path("incidents")/uid)
        folder.mkdir(parents=True, exist_ok=True)

        def add(role, data, **info):
            clip = role=="clip"
            path = media.safe(self.root, Path("incidents")/uid/(role+(".mp4" if clip else ".jpg")))
            if not clip:
                h,w = media.decode(data).shape[:2]
                info.update(width=w,height=h)
            with self.db(True) as db:
                if db.execute("SELECT 1 FROM assets WHERE incident=? AND role=?",(uid,role)).fetchone():
                    return
                usage = db.execute("""SELECT coalesce(sum(json_extract(info,'$.bytes')),0)
                                      FROM assets WHERE role!='historical'""").fetchone()[0]
                if usage+len(data)>self.limit:
                    raise OSError("Archive storage limit reached")
                media.publish(path,data)
                self.asset(db,uid,role,path,dict(info,mime="video/mp4" if clip else "image/jpeg"))

        t, raw, obj = media.select(meta,frames)
        add("overlay" if meta.get("overlay_only") else "original", raw, time=t)
        add("annotated", media.annotate(meta,t,raw,obj), time=t)
        if meta.get("overlay_only"):
            with self.db(True) as db:
                db.execute("UPDATE incidents SET state='partial',error='Single annotated frame',ready=?,owner=NULL WHERE id=?",
                           (time.time(),uid))
                db.execute("DELETE FROM observations WHERE incident=?", (uid,))
            return
        used = {t}
        for role, target in (("before",meta["start"]-1),("onset",meta["start"]),
                             ("decision",meta["confirm"]),("after",meta["confirm"]+meta["post"])):
            at, data, _ = min(frames,key=lambda f:abs(f[0]-target))
            if at not in used:
                add(role,data,time=at)
                used.add(at)
        video, info = media.video(frames,folder,crf=meta.get("clip_crf",21))
        if supplemented:
            info["samples_from_recording"] = supplemented
        add("clip",video,**info)
        issues = []
        begin, end = (meta["requested"] if "recording_end" in meta else
                      (meta["start"]-meta["pre"], meta["confirm"]+meta["post"]))
        if frames[0][0] > begin+.25:
            issues.append("short pre-roll")
        if frames[-1][0] < end-.25:
            issues.append("short post-roll")
        if info["max_gap"] > max(.5,meta["sample_period"]*2.5):
            issues.append("observation gap")
        if meta.get("capture_error"):
            issues.append("frame encoding error")
        with self.db(True) as db:
            db.execute("UPDATE incidents SET state=?,error=?,ready=?,owner=NULL WHERE id=?",
                       ("partial" if issues else "available",", ".join(issues) or None,time.time(),uid))
            db.execute("DELETE FROM observations WHERE incident=?",(uid,))
