"""One SQLite transaction publishes metadata and all compressed evidence together."""
import json
import math
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
import cv2
import numpy as np


class Repository:
    def __init__(self, path, retention_days=7):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.retention = retention_days * 86400
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS reviews (
                id TEXT PRIMARY KEY, created REAL, meta TEXT, status TEXT DEFAULT 'pending',
                reviewer TEXT, decided REAL, projected INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS frames (
                id TEXT, idx INTEGER, t REAL, jpeg BLOB NOT NULL, PRIMARY KEY(id,idx)
            );
            CREATE TABLE IF NOT EXISTS policies (camera TEXT PRIMARY KEY, data TEXT);
            CREATE INDEX IF NOT EXISTS review_order ON reviews(created);
            """)
        self.purge()

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def purge(self):
        with self.db() as db:
            db.execute("""DELETE FROM frames WHERE id IN
                (SELECT id FROM reviews WHERE created < ? AND status != 'confirmed')""",
                       (time.time()-self.retention,))
            db.execute("""UPDATE reviews SET status='expired' WHERE status='pending'
                          AND created < ?""", (time.time()-self.retention,))

    def policies(self):
        with self.db() as db:
            return {r["camera"]: json.loads(r["data"]) for r in db.execute("SELECT * FROM policies")}

    def configure(self, cid, policy):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO policies VALUES (?,?)", (cid, json.dumps(policy)))

    def save(self, event, frames):
        if not frames or frames[0][0] >= event["release"] or frames[-1][0] < event["time"]:
            raise ValueError("Missing before or after evidence")
        if not any(abs(t-event["release"]) <= .5 for t,_ in frames):
            raise ValueError("Missing interaction evidence")
        last = -math.inf
        for t, data in frames:
            if not math.isfinite(t) or t <= last:
                raise ValueError("Evidence timestamps out of order")
            last = t
            if not data or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                raise ValueError("Invalid JPEG")
            if cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) is None:
                raise ValueError("Unreadable evidence")
        nearest = min(range(len(frames)), key=lambda i: abs(frames[i][0]-event["release"]))
        event = dict(event, timestamps=[round(t,4) for t,_ in frames], interaction_frame=nearest,
                     evidence_codec="JPEG sequence", evidence_start=frames[0][0], evidence_end=frames[-1][0],
                     maximum_frame_gap=max(b[0]-a[0] for a,b in zip(frames,frames[1:])))
        with self.db() as db:
            status = "ai_detected" if event.get("publication") == "ai_demo" else "pending"
            added = db.execute("INSERT OR IGNORE INTO reviews(id,created,meta,status) VALUES(?,?,?,?)",
                               (event["id"], time.time(), json.dumps(event, allow_nan=False),status)).rowcount
            if added:
                db.executemany("INSERT INTO frames VALUES(?,?,?,?)",
                               ((event["id"],i,t,b) for i,(t,b) in enumerate(frames)))
            return bool(added)

    def frame(self, uid, idx):
        with self.db() as db:
            row = db.execute("SELECT jpeg FROM frames WHERE id=? AND idx=?", (uid,idx)).fetchone()
            return row[0] if row else None

    def list(self, uid=None, unprojected=False, before=None):
        where, values = [], []
        if uid is not None:
            where.append("id=?")
            values.append(uid)
        if unprojected:
            where.append("status='confirmed' AND projected=0")
        if before is not None:
            where.append("created<?")
            values.append(before)
        sql = "SELECT * FROM reviews" + (" WHERE "+" AND ".join(where) if where else "")
        with self.db() as db:
            rows = db.execute(sql+" ORDER BY created DESC LIMIT 50", values)
            return [dict(json.loads(r["meta"]), **{k:r[k] for k in r.keys() if k!="meta"}) for r in rows]

    def decide(self, uid, status, reviewer):
        if status not in ("confirmed", "rejected", "inconclusive"):
            raise ValueError("Unknown decision")
        with self.db() as db:
            n = db.execute("""UPDATE reviews SET status=?,reviewer=?,decided=?
                              WHERE id=? AND status='pending' AND EXISTS
                              (SELECT 1 FROM frames WHERE id=?)""",
                           (status, reviewer, time.time(), uid, uid)).rowcount
        return n == 1

    def projected(self, uid):
        with self.db() as db:
            db.execute("UPDATE reviews SET projected=1 WHERE id=?", (uid,))
