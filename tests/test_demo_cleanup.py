"""Disposable evidence archives, including the separate disposal review index."""
from collections import deque
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from flask import Flask, g

from backend import demo_cleanup, dossier
from backend.incidents import Store
from garbage_monitoring.repository import Repository


class DemoCleanup(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, CIVICGUARD_AUTH_LOG=str(self.root/"auth.log")))
        self.history = []
        self.cameras = [dict(id="demo",is_demo_footage=True,source_type="file"),dict(id="live")]
        self.store = self.open()
        self.repo = Repository(self.root/"disposal.sqlite3")
        self.service = SimpleNamespace(storage=lambda:self.repo, recent=deque())
        self.admin = True
        self.saving = False
        self.active = False
        app = Flask(__name__)
        @app.before_request
        def login():
            g.current_user = dict(username="tester", role="admin" if self.admin else "operator")

        def check(sources):
            if self.active:
                raise demo_cleanup.Conflict("Running")

        def save(rows):
            if self.saving:
                raise OSError("disk full")
            (self.root/"history.json").write_text(json.dumps(rows))

        def delete(ids, username, **options):
            return demo_cleanup.delete(self.store,self.service,self.history,save,username,ids,check,**options)[2]

        dossier.register(app,self.store,self,delete)
        self.client = app.test_client()

    def open(self):
        return Store(self.root,self.root/"media",self.cameras,self.history,worker=False)

    def post(self, **body):
        return self.client.post("/api/incidents/demo/delete",json=body)

    def remove(self,*ids):
        return self.post(ids=ids,confirm="DELETE DEMO")

    def reset(self):
        return self.post(confirm="RESET DEMO")

    def seed(self,uid,cid="demo"):
        path = self.store.root/"incidents"/uid/"original.jpg"
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(uid.encode())
        scope = cid
        meta = json.dumps(dict(scope=scope,review_id=uid,source_type="file" if cid=="demo" else "stream"))
        with self.store.db(True) as db:
            db.execute("""INSERT INTO incidents(id,source,category,scope,session,stamp,lifecycle,review,state,meta,created)
                          VALUES(?,?,'garbage',?,'s','t','completed','pending','partial',?,0)""",(uid,cid,scope,meta))
            self.store.asset(db,uid,"original",path,{})
            db.execute("INSERT INTO receipts VALUES(?,?,'garbage','s',0,'[]',0)",(uid,cid))
            db.execute("INSERT INTO observations VALUES(?,0,x'00','[]')",(uid,))
            db.execute("INSERT INTO decisions VALUES(?,1,'reviewer','pending',0)",(uid,))
            db.execute("INSERT INTO history_retry VALUES(?,'{}')",(uid,))
        with self.repo.db() as db:
            db.execute("INSERT INTO reviews(id,created,meta) VALUES(?,0,?)",(uid,meta))
            db.execute("INSERT INTO frames VALUES(?,0,0,x'00')",(uid,))
        self.service.recent.append(dict(id=uid))
        self.history.append(dict(incident_id=uid,scope=scope,category="garbage",evidence="garbage/shared.jpg"))
        return path

    def test_authority_confirmation_and_atomic_selection(self):
        original = self.seed("a")
        self.seed("b","live")
        self.admin = False
        self.assertEqual(self.reset().status_code,403)
        self.admin = True
        for body in ({},{"ids":[],"confirm":"DELETE DEMO"},{"confirm":"RESET DEMO","ids":["a"]}):
            self.assertEqual(self.post(**body).status_code,400)
        for selection in [("a","b"),("a","missing")]:
            self.assertEqual(self.remove(*selection).status_code,409)
        self.active = True
        self.assertEqual(self.reset().status_code,409)
        self.active = False
        self.saving = True
        self.assertEqual(self.remove("a").status_code,503)
        with self.store.db(True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM demo_deletion_audit").fetchone()[0],0)
            db.execute("UPDATE incidents SET state='processing' WHERE id='a'")
        self.assertEqual(self.reset().status_code,409)
        self.assertTrue(original.exists())
        self.assertEqual(len(self.history),2)

    def test_selective_bulk_reset_with_shared_projection_and_audit(self):
        shared = self.store.root/"garbage"/"shared.jpg"
        shared.parent.mkdir(parents=True)
        shared.write_bytes(b"shared")
        paths = [self.seed(uid) for uid in "abcd"]
        live = self.seed("op","live")
        token = self.store.new_session("demo")
        previous = self.store.notification_version
        self.assertEqual(self.remove("a").json["deleted"],1)
        self.assertNotEqual(previous,self.store.notification_version)
        self.assertEqual(self.remove("b","c").json["deleted"],2)
        self.assertEqual([p.exists() for p in paths],[False,False,False,True])
        with self.store.db() as db:
            self.assertEqual(db.execute("SELECT token FROM sessions").fetchone()[0],token)
        self.assertEqual(self.reset().json["deleted"],1)
        self.assertTrue(live.exists() and shared.exists())
        self.assertFalse(paths[-1].exists())
        self.assertEqual([r["id"] for r in self.service.recent],["op"])
        with self.open().db() as db:
            for table in ("incidents","receipts","decisions","observations","history_retry","assets"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],1)
            self.assertFalse(db.execute("SELECT * FROM sessions").fetchall())
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            audit = db.execute("SELECT administrator,action FROM demo_deletion_audit ORDER BY rowid")
            self.assertEqual(list(map(tuple,audit)),[("tester","delete"),("tester","delete"),("tester","reset")])
        with self.repo.db() as db:
            for table in ("reviews","frames"):
                self.assertEqual(db.execute("SELECT id FROM "+table).fetchall()[0][0],"op")

    def test_locked_clip_retry_and_unindexed_media(self):
        path = self.seed("a")
        clip = path.with_name("clip.mp4")
        clip.write_bytes(b"partial")
        with patch.object(Path,"unlink",side_effect=PermissionError):
            self.assertEqual(self.reset().json["pending"],2)
        self.assertTrue(clip.exists())
        self.assertEqual(demo_cleanup.cleanup(self.open(),self.history),0)
        self.assertFalse(path.parent.exists())

    def test_archive_escape_rejected(self):
        self.seed("a")
        outside = self.root/"outside.jpg"
        outside.write_bytes(b"untouched")
        with self.store.db(True) as db:
            db.execute("UPDATE assets SET path='../outside.jpg'")
        self.assertEqual(self.reset().status_code,503)
        self.assertEqual(outside.read_bytes(),b"untouched")

    def test_category_is_server_scoped_across_pages(self):
        self.seed("live","live")
        self.seed("g")
        self.seed("p")
        self.seed("t")
        with self.store.db(True) as db:
            db.execute("UPDATE incidents SET category='noparking' WHERE id='p'")
            db.execute("UPDATE incidents SET category='trespassing' WHERE id='t'")
        for cat in ("noparking","trespassing","garbage"):
            self.assertEqual(self.post(category=cat,confirm="DELETE CATEGORY").json["deleted"],1)
        with self.store.db() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT id FROM incidents")],["live"])
            self.assertEqual(db.execute("SELECT count(*) FROM demo_deletion_audit").fetchone()[0],3)
        self.assertEqual(self.post(category="unknown",confirm="DELETE CATEGORY").status_code,400)

    def test_operational_requires_explicit_final_decision_retention_and_reason(self):
        live = self.seed("live","live")
        demo = self.seed("demo")
        url = "/api/incidents/operational/delete"
        def remove(*ids,reason="approved archive removal"):
            return self.client.post(url,json=dict(ids=ids,reason=reason,confirm="DELETE OPERATIONAL"))
        self.assertEqual(remove("live",reason=" ").status_code,400)
        self.assertEqual(remove("live").status_code,409)
        self.admin = False
        self.assertEqual(remove("live").status_code,403)
        self.admin = True
        with self.store.db(True) as db:
            db.execute("UPDATE incidents SET review='rejected',version=1,ready=1 WHERE id='live'")
            db.execute("DELETE FROM history_retry WHERE incident='live'")
            db.execute("UPDATE decisions SET decision='rejected',decided=unixepoch() WHERE incident='live'")
            db.execute("ATTACH DATABASE ? AS disposal",(str(self.repo.path),))
            db.execute("UPDATE disposal.reviews SET status='rejected' WHERE id='live'")
        self.assertEqual(remove("live").status_code,409)
        with self.store.db(True) as db:
            db.execute("UPDATE decisions SET decided=1 WHERE incident='live'")
            db.execute("UPDATE incidents SET meta=json_set(meta,'$.legal_hold',1) WHERE id='live'")
        self.assertEqual(remove("live").status_code,409)
        with self.store.db(True) as db:
            db.execute("UPDATE incidents SET meta=json_remove(meta,'$.legal_hold') WHERE id='live'")
        self.assertEqual(remove("live","demo").status_code,409)
        self.assertTrue(live.exists() and demo.exists())
        self.assertEqual(remove("live").json["deleted"],1)
        self.assertTrue(demo.exists() and not live.exists())
        with self.store.db() as db:
            audit = db.execute("SELECT * FROM demo_deletion_audit").fetchone()
            self.assertEqual(audit["action"],"operational_delete")
            target = json.loads(audit["targets"])[0]
            self.assertEqual(target["reason"],"approved archive removal")
            self.assertEqual(target["decisions"][0]["decision"],"rejected")

    def test_reset_only_unlinked_reviews_with_verified_demo_scope(self):
        with self.repo.db() as db:
            for source in ("demo","live","unknown"):
                db.execute("INSERT INTO reviews(id,created,meta) VALUES(?,0,?)",
                           (source,json.dumps(dict(scope=source,camera_id=source))))
                db.execute("INSERT INTO frames VALUES(?,0,0,x'00')",(source,))
        self.assertEqual(self.reset().status_code,200)
        with self.repo.db() as db:
            for table in ("reviews","frames"):
                self.assertEqual({r[0] for r in db.execute("SELECT id FROM "+table)},{"live","unknown"})

    def test_legacy_positions_do_not_duplicate_on_restart(self):
        self.history.extend(dict(camera_id=cam, id=i, timestamp="t",category="garbage")
                            for i,cam in enumerate(["demo","live"]))
        self.store.migrate(self.history)
        self.assertEqual(self.reset().json["deleted"],1)
        with self.open().db() as db:
            self.assertEqual([r[0] for r in db.execute("SELECT source FROM incidents")],["live"])

