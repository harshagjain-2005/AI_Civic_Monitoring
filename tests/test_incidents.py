"""Durability, association, timing and access checks. All files are disposable fixtures."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask, g
import numpy as np

from backend import dossier, evidence_media as media
from backend.incidents import Store, category


class Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audit_file = self.root/"auth_audit.log"
        audit = patch.dict(os.environ, CIVICGUARD_AUTH_LOG=str(self.audit_file))
        audit.start()
        self.addCleanup(audit.stop)
        self.store = self.reopen()
        self.frame = np.zeros((100, 151, 3), np.uint8)
        self.box = [10, 10, 35, 72]
        self.ctx = dict(disposal_file="demo.mp4",disposal_source="file")
        self.state = self.begin(0.)
        self.app = Flask(__name__)
        self.admin = True

        @self.app.before_request
        def user():
            g.current_user = dict(role="admin" if self.admin else "operator",username="tester")

        dossier.register(self.app, self.store, self)
        self.client = self.app.test_client()

    def list_cameras(self, include_uri=False):
        return []

    def reopen(self, history=()):
        return Store(self.root/"logs", self.root/"media", history=history, worker=False)

    def begin(self, t, cid="cam", ctx=None):
        return self.store.begin(self.ctx if ctx is None else ctx,cid,cid,t,self.frame,2)

    def key(self,state=None,t=1.,box=None):
        return self.store.key(state or self.state,"trespassing",t,box or self.box)

    def event(self, **extra):
        return dict(dict(timestamp="2026-01-01 00:00:01",category="trespassing", subtype="entry",
                         start=.5, confirm=1., track_id=9, kind="person", bbox=self.box),**extra)

    def capture(self,uid="test",**extra):
        for t in [0,.25,.5,.725,1.]:
            self.frame[30:50]=int(t*255)
            self.store.observe(self.begin(t),self.frame,[dict(label="person",id=9,confidence=.9,bbox=self.box)])
        self.assertTrue(self.store.enqueue(self.state,uid,self.event(**extra)))
        self.store.finish(self.ctx)
        return uid

    def detail(self, uid="test"):
        return self.client.get("/api/incidents/"+uid).get_json()

    def retry_now(self):
        with self.store.db(True) as db:
            db.execute("UPDATE incidents SET due=0")
        self.assertTrue(self.store.work())

    def test_categories(self):
        self.assertEqual(category("Garbage Throwing"),"garbage")
        self.assertEqual(category("Illegal dumping"),"garbage")
        self.assertEqual(category("No-Parking"),"noparking")
        self.assertEqual(category("parking"),"noparking")
        self.assertEqual(category("misc"),"unknown")

    def test_historical_missing_and_idempotent_import(self):
        row = dict(evidence="gone.jpg", id=23, violation="NO PARKING", camera_name="Garbage Throwing 2")
        self.reopen([row])
        self.reopen([row])
        d = self.client.get("/api/incidents?state=missing&category=no-parking").json
        self.assertEqual((d["total"],d["asset_count"]),(1,0))
        self.assertEqual(d["items"][0]["scope"],"unknown")

    def test_file_scopes_and_aliases(self):
        uid = self.key()
        self.assertEqual(uid,self.key())
        self.assertNotEqual(uid,self.key(box=[100,10,120,72]))
        self.assertNotEqual(uid,self.key(t=5.))
        self.begin(8)
        second = self.begin(0)  # Rewind
        self.assertIsNot(self.state,second)
        self.assertEqual(uid,self.key(second,1.16))
        self.ctx["disposal_epoch"]=2
        self.assertEqual(uid,self.key(self.begin(0)))
        self.store.finish(self.ctx)
        self.store=self.reopen()
        self.assertEqual(uid,self.key(self.begin(0)))
        self.store.new_session("cam")
        self.store.finish(self.ctx)
        self.assertNotEqual(uid,self.key(self.begin(0)))
        self.assertNotEqual(uid,self.key(self.begin(0,"other")))
        self.assertNotEqual(uid,self.store.key(self.state,"noparking",1.,self.box))

    def test_notification_scope_commit_and_replay(self):
        url="/api/incidents/notifications"
        self.capture("private")
        initial=self.client.get(url).json
        self.assertEqual(initial["total"],0)
        state=self.begin(0.)
        state["scope"]="demo"
        event=self.event(publication="ai_demo")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(self.app.test_client().get,url+"?version="+initial["version"])
            self.assertTrue(self.store.enqueue(state,"entry",event))
            result=pending.result(timeout=2).json
        self.assertEqual(result["total"],1)
        self.assertEqual(result["items"][0]["incident_id"],"entry")
        self.assertFalse(self.store.enqueue(state,"entry",event))
        self.assertEqual(self.client.get(url).json,result)
        self.admin=False
        self.assertEqual(self.client.get(url).status_code,403)

    def test_ai_demo_archive_is_not_a_manual_decision(self):
        state = self.state
        state["scope"] = "demo"
        prior = self.store.key(state,"garbage",1.,self.box)
        uid = self.store.key(state,"garbage",1.,self.box,automatic=True)
        self.assertNotEqual(uid,prior)
        self.store.observe(state,self.frame,[])
        state["last"] = 3.
        self.store.observe(state,self.frame,[])
        self.store.disposal(dict(id=uid,time=3.,release=1.,landed=1.1,action="placement",
            actor_id=4,actor_bbox=self.box,bbox=self.box,confidence=.92,size=[151,100],
            profile="academic_demo",publication="ai_demo",timestamp="2026-01-02 00:00:00"),state)
        self.store.finish(self.ctx)
        replay = self.begin(0)
        self.assertEqual(uid,self.store.key(replay,"garbage",1.1,self.box,automatic=True))
        self.assertEqual(self.detail(uid)["review"],"ai_detected")
        self.assertEqual(self.detail(uid)["decisions"],[])
        alert,=self.client.get("/api/incidents/notifications").json["items"]
        self.assertEqual((alert["incident_id"],alert["category"]),(uid,"garbage"))
        for value,expected in (("ai_detected",1),("pending",0),("accepted",0),("unknown",0)):
            self.assertEqual(self.client.get("/api/incidents?review="+value).json["total"],expected)
        self.assertEqual(self.client.post("/api/incidents/"+uid+"/review",
                         json={"version":0,"review":"accepted"}).status_code,409)
        self.admin=False
        self.assertEqual(self.client.get("/api/incidents?review=ai_detected").json["total"],0)
        self.assertEqual(self.client.get("/api/incidents/"+uid).status_code,404)

    def test_demo_sample_recovery_uses_only_recorded_frames(self):
        import cv2
        video = self.root/"sample.avi"
        writer = cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*"MJPG"),10,(160,100))
        try:
            for i in range(22):
                writer.write(np.full((100,160,3),i*10,np.uint8))
        finally:
            writer.release()
        frames = [(.4,None,[]),(1.5,None,[])]
        meta = dict(requested=[0.,2.],sample_period=.2,size=[160,100])
        extra = media.demo_samples(video,frames,meta)
        self.assertTrue(extra)
        for t,jpeg,actors in extra:
            self.assertFalse(actors)
            self.assertAlmostEqual(media.decode(jpeg).mean(),t*100,delta=3.)
        self.assertFalse(media.demo_samples(video,frames,dict(meta,size=[42,42])))

    def test_single_event_across_concurrent_workers(self):
        def emit(i):
            state = self.begin(1.,ctx=dict(disposal_source="file",disposal_file="demo.mp4"))
            return self.store.enqueue(state,self.key(state),self.event())
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(emit,range(6))),1)
        self.assertEqual(self.client.get("/api/incidents").json["total"],1)

    def test_live_disconnect(self):
        ctx = dict(disposal_source="stream")
        state = self.begin(0,ctx=ctx)
        self.store.observe(state,self.frame,[])
        uid = self.key(state)
        self.store.enqueue(state,uid,self.event())
        ctx["disposal_epoch"]=2
        after = self.begin(2,ctx=ctx)
        self.assertNotEqual(state["session"],after["session"])
        self.assertFalse(after["frames"])
        self.assertEqual(self.detail(uid)["lifecycle"],"completed")

    def test_film_timing_role_integrity_range_and_eof(self):
        self.capture()
        self.assertTrue(self.store.work())
        d = self.detail()
        self.assertEqual(d["state"],"partial",d)
        self.assertIn("short post-roll",d["error"])
        assets = {a["role"]:a for a in d["assets"]}
        self.assertNotEqual(assets["original"]["sha256"],assets["annotated"]["sha256"])
        self.assertIn("before",assets)
        self.assertIn("decision",assets)
        self.assertEqual(assets["clip"]["timestamps"],[0,.25,.5,.725,1.])
        with self.client.get(assets["clip"]["url"],headers={"Range":"bytes=1-9"}) as response:
            self.assertEqual(response.status_code,206)
            self.assertEqual(len(response.data),9)
            self.assertEqual(response.mimetype,"video/mp4")
        path = self.store.root/"incidents/test/original.jpg"
        path.write_bytes(b"x"*path.stat().st_size)
        self.assertEqual(self.client.get(assets["original"]["url"]).status_code,410)
        self.assertIn("integrity",self.detail()["error"])
        path.unlink()
        self.assertEqual(self.client.get(assets["original"]["url"]).status_code,410)
        self.assertEqual(self.client.get("/api/incidents?state=partial").json["total"],1)
        with self.assertRaises(ValueError):
            media.safe(self.store.root,"../secret")

    def test_recovery_after_interrupted_claim(self):
        self.capture()
        with self.store.db(True) as db:
            db.execute("UPDATE incidents SET owner=2000000000,state='processing'")
        with patch("psutil.pid_exists",return_value=False):
            self.store=self.reopen()
        self.assertTrue(self.store.work())
        self.assertFalse(self.store.work())
        self.assertIn("clip",[a["role"] for a in self.detail()["assets"]])

    def test_slow_media_clock_does_not_end_postroll(self):
        for t in (0.,.5,1.):
            self.store.observe(self.begin(t),self.frame,[])
        self.store.enqueue(self.state,"slow",self.event())
        for t in (1.5,2.,2.5,3.,3.5,4.,4.5):
            with self.store.db(True) as db:
                db.execute("UPDATE incidents SET due=0 WHERE id='slow'")
            self.state["renew"]["slow"]=0
            self.store.observe(self.begin(t),self.frame,[])
            self.assertFalse(self.store.work())
        self.store.observe(self.begin(5.),self.frame,[])
        self.assertTrue(self.store.work())
        self.assertIn("after",[a["role"] for a in self.detail("slow")["assets"]])

    def test_archive_full_retry_and_no_overwrite(self):
        self.capture()
        self.store.limit=1
        self.store.work()
        self.assertEqual(self.detail()["state"],"pending")
        self.store.limit=10000000
        with patch.object(media,"video",side_effect=ValueError("encoder failed")):
            self.retry_now()
            first = self.detail()["assets"]
            self.retry_now()
        self.assertEqual(self.detail()["state"],"partial")
        self.assertTrue(self.detail()["retry"])
        self.assertEqual(self.client.post("/api/incidents/test/retry").status_code,202)
        self.retry_now()
        self.assertFalse(self.detail()["retry"])
        self.assertTrue(all(asset in self.detail()["assets"] for asset in first))

    def test_storage_failure(self):
        self.capture()
        with patch.object(media,"publish",side_effect=PermissionError()):
            for _ in range(3):
                self.retry_now()
        self.assertEqual(self.detail()["state"],"failed")
        self.assertFalse(self.detail()["assets"])

    def test_failed_sample_and_staging_capacity(self):
        with patch.object(media,"jpeg",side_effect=ValueError()):
            self.store.observe(self.state,self.frame,[])
        self.assertTrue(self.state["jpeg_failed"])
        self.store.staging=1
        self.capture()
        self.assertEqual(self.detail()["state"],"failed")
        self.assertIn("capacity",self.detail()["error"])

    def test_transaction_rolls_back(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db(True) as db:
                db.execute("INSERT INTO sessions VALUES('sim','1')")
                db.execute("INSERT INTO sessions VALUES('sim','2')")
        with self.store.db() as db:
            self.assertIsNone(db.execute("SELECT * FROM sessions").fetchone())

    def test_projection_repair(self):
        self.capture()
        self.store.defer_history("test",{"incident_id":"test"})
        history = []
        self.reopen().recover_history(history.append,history)
        self.reopen().recover_history(history.append,history)
        self.assertEqual(history,[{"incident_id":"test"}])

    def test_review_blob_reconciliation(self):
        from garbage_monitoring.repository import Repository
        repo = Repository(self.root/"reviews.db")
        frames=[(t,media.jpeg(self.frame)) for t in (0,.5,1)]
        event=dict(id="recover",camera_id="cam",time=1,release=.5,action="drop",
                   timestamp="2026-01-01 00:00:01",source_type="file")
        self.assertTrue(repo.save(event,frames))
        self.store.recover_reviews(repo)
        self.assertTrue(self.store.work())
        self.assertTrue(repo.decide("recover","rejected","tester"))
        self.store.recover_reviews(repo)
        self.assertEqual(self.detail("recover")["review"],"rejected")
        self.assertEqual(len(self.detail("recover")["decisions"]),1)
        self.assertFalse(self.store.work())

    def test_review_version_access_and_private_assets(self):
        self.capture(review_id="test")
        self.store.work()
        url=self.detail()["assets"][0]["url"]
        self.admin=False
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get("/api/incidents").json["total"],0)
        self.admin=True
        self.assertEqual(self.client.post("/api/incidents/test/review",json={"review":"accepted","version":0}).status_code,409)

    def test_decisions_and_pagination(self):
        for i in range(14):
            self.store.enqueue(self.state,str(i),self.event())
        result=self.client.get("/api/incidents?source=cam&sort=oldest&page=2&limit=10&from=2026-01-01").json
        self.assertEqual((result["total"],len(result["items"])),(14,4))
        self.assertFalse(self.client.get("/api/incidents?scope=live").json["total"])
        path="/api/incidents/1/review"
        decision=dict(review="accepted",version=0)
        for _ in range(2):
            self.assertEqual(self.client.post(path,json=decision).status_code,200)
        self.assertEqual(len(self.detail("1")["decisions"]),1)
        self.assertEqual(self.client.post(path,json=dict(review="rejected",version=0)).status_code,409)
        self.admin=False
        self.assertEqual(self.client.post(path,json=decision).status_code,403)
        self.assertIn("ACCESS_DENIED",self.audit_file.read_text(encoding="utf8"))
