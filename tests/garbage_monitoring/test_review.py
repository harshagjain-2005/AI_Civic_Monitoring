"""Use the actual Flask security gate, a temporary store and test-only identities."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from evaluation.garbage.replay import isolate
from tests.garbage_monitoring.test_disposal import CFG, POLICY, clip


class ReviewAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.env = patch.dict(os.environ)
        cls.env.start()
        isolate(Path(cls.tmp.name), "review")
        from backend import dashboard as dp
        cls.dp = dp
        assert Path(dp.HISTORY_FILE).is_relative_to(cls.tmp.name)
        cls.dp.disposal.cfg.update(CFG)
        cls.dp.disposal.configure("a",POLICY)
        cls.dp.app.testing = True

    @classmethod
    def tearDownClass(cls):
        cls.dp.camera_manager.stop_all()
        cls.tmp.cleanup()
        cls.env.stop()

    def setUp(self):
        self.client = self.dp.app.test_client()
        self.user = {"role":"admin", "username":"test_admin", "id":1}
        mock = patch.object(self.dp.auth, "_load_session_user", side_effect=lambda: self.user)
        mock.start()
        self.addCleanup(mock.stop)
        with self.client.session_transaction() as session:
            session["_csrf_token"] = "disposal-test"
        self.h = {"X-CSRFToken":"disposal-test"}

    def candidate(self):
        ctx = {}
        for t,p,g in clip():
            self.dp.disposal.process(ctx, "a", t, np.zeros((320,640,3),np.uint8),p,None,g)
        uid = self.dp.disposal.recent[-1]["id"]
        return "/api/garbage/reviews/"+uid

    def test_admin_and_csrf(self):
        self.assertEqual(self.client.get("/admin/disposal").status_code,200)
        self.assertEqual(self.client.put("/api/garbage/policies/b",json={}).status_code,403)
        self.assertEqual(self.client.put("/api/garbage/policies/b",headers=self.h,json=POLICY).status_code,200)
        self.assertEqual(self.client.get("/api/garbage/policies/b").json,POLICY)
        self.assertEqual(self.client.put("/api/garbage/policies/b",headers=self.h,json={"unknown":[]}).status_code,400)
        self.assertEqual(self.client.get("/api/garbage/health").status_code,200)
        health = self.client.get("/api/garbage/health").json
        self.assertIn("profile", health)
        self.assertIn("limit", health["registered_ai"])
        self.assertIn("active", health["registered_ai"])
        self.user["role"] = "operator"
        self.assertEqual(self.client.get("/api/garbage/reviews").status_code,403)
        self.user = None
        self.assertEqual(self.client.get("/api/garbage/health").status_code,401)

    def test_empty_gallery_mode_and_admin_link(self):
        from flask import render_template
        with self.dp.app.test_request_context("/"):
            for mode, expected in (("shadow", "without saving"), ("review", "administrator confirms"),
                                   ("disabled", "monitoring is disabled")):
                html = render_template("_evidence_gallery.html", disposal_mode=mode,
                                       current_user=self.user, evidence={})
                self.assertIn(expected, html)
                self.assertIn("/admin/disposal", html)
            html = render_template("_evidence_gallery.html", disposal_mode="review",
                                   current_user={"role": "operator"}, evidence={})
            self.assertNotIn("/admin/disposal", html)

    def test_publish_once(self):
        before = len(self.dp.violation_history)
        path = self.candidate()
        self.assertEqual(len(self.dp.violation_history),before)
        row = self.client.get(path).json
        self.assertEqual(row["status"],"pending")
        for idx in (0,row["interaction_frame"],len(row["timestamps"])-1):
            reply = self.client.get(path+f"/frames/{idx}?annotate=1")
            self.assertEqual(reply.mimetype,"image/jpeg")
        for _ in range(2):
            resp = self.client.post(path+"/decision",headers=self.h,json={"decision":"confirmed"})
            self.assertEqual(resp.status_code,200)
        self.assertEqual(len(self.dp.violation_history),before+1)
        record = self.dp.violation_history[-1]
        self.assertEqual(record["review_id"],row["id"])
        self.assertEqual(record["review_status"],"confirmed")
        self.assertEqual(record["zone_id"],"monitored_zones[0]")
        self.assertTrue(Path(record["evidence"]).is_file())
        self.assertEqual(self.client.post(path+"/decision",headers=self.h,json={"decision":"rejected"}).status_code,409)
        self.assertEqual(self.client.get("/api/latest-event").json["category"],"garbage")

    def test_reject(self):
        before = len(self.dp.violation_history)
        path = self.candidate()
        self.assertEqual(self.client.post(path+"/decision",headers=self.h,json={"decision":"rejected"}).status_code,200)
        self.assertEqual(len(self.dp.violation_history),before)

    def test_disk_failure_retry(self):
        before = len(self.dp.violation_history)
        path = self.candidate()
        with patch.object(self.dp,"atomic_json_dump",side_effect=OSError("injected")):
            self.assertEqual(self.client.post(path+"/decision",headers=self.h,json={"decision":"confirmed"}).status_code,503)
        self.assertEqual(len(self.dp.violation_history),before)
        self.assertFalse(self.client.get(path).json["projected"])
        self.assertEqual(self.client.post(path+"/decision",headers=self.h,json={"decision":"confirmed"}).status_code,200)
        self.assertEqual(len(json.loads(Path(self.dp.HISTORY_FILE).read_text())),before+1)
