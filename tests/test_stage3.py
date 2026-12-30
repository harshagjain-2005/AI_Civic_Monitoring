"""Stage 3 guardrails. No public feeds, persistent stores or model downloads."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.camera_manager import CameraPipeline, MODE_AI, MODE_PREVIEW
from backend.evidence_media import video
from backend.incidents import Store
from garbage_monitoring.config import settings
from garbage_monitoring.pipeline import Stream
from garbage_monitoring.release import Release
from tests.garbage_monitoring.test_disposal import FULL


def sequence(*, retrieve=False, carry=False, multiple=False, departure=True, interval=.1):
    detector = Release()
    events = []
    for i in range(51):
        t = round(i*interval, 4)
        image = np.full((270, 480, 3), 155, np.uint8)
        x = 180 if not departure or t < 2.8 else 130
        actors = [dict(label="person", tracked=True, id=1, bbox=(x-40, 40, x, 160))]
        if multiple:
            actors.append(dict(actors[0], id=2, bbox=(222, 40, 260, 160)))
        if not carry and 2 <= t < 2.5:
            left = 186 + round(28*(t-2))
            y = 100 + round(100*(t-2))
            image[y:y+10, left:left+12] = 40
        if not carry and t >= 2.5 and not (retrieve and t >= 3.2):
            image[150:160, 200:212] = 40
        event = detector.step(t, image, actors)
        if event:
            events.append(event)
    return detector, events


class ReleaseTests(unittest.TestCase):
    def test_causal_separation_and_departure(self):
        detector, events = sequence()
        self.assertTrue(events)
        event = events[0]
        self.assertLess(event["release"], event["landed"])
        self.assertLess(event["landed"], event["time"])
        self.assertIsNone(event["actor_id"])
        self.assertLessEqual(len(detector.history), 50)

    def test_quiet_carry_retrieval_ambiguous_no_departure(self):
        for options in [dict(carry=True), dict(retrieve=True), dict(multiple=True), dict(departure=False)]:
            with self.subTest(**options):
                self.assertFalse(sequence(**options)[1])

    def test_discontinuity_resets(self):
        detector, _ = sequence()
        for t in (10, 0):
            detector.step(t, np.zeros((64, 64, 3), np.uint8), [])
            self.assertEqual(len(detector.history), 1)

    def test_profile_only_full_view(self):
        with patch.dict(os.environ, CIVICGUARD_GARBAGE_PROFILE="stage3", CIVICGUARD_GARBAGE_DEVICE="cpu"):
            cfg = settings()
        allowed = dict(monitored_zones=FULL)
        def stream(policy):
            return Stream(cfg, policy, 0, (480, 270))
        self.assertIsNotNone(stream(allowed).release)
        for key in ("exclusion_zones", "authorized_bin_zones", "permitted_collection_zones"):
            self.assertIsNone(stream(dict(allowed, **{key:FULL})).release)
        self.assertIsNone(stream({}).release)
        self.assertIsNone(stream(dict(monitored_zones=[[[0,0],[1,0],[0,1]]])).release)


class PilotTests(unittest.TestCase):
    def test_one_to_one_and_off_time(self):
        from evaluation.stage3_score import assign
        preds = [dict(start=t,meta=dict(zone_id="a")) for t in (5,5,7.1)]
        assigned,duplicates = assign("garbage",[dict(start=5)],preds,"a")
        self.assertEqual((len(assigned),duplicates),(1,1))
        self.assertEqual(assign("garbage",[dict(start=5)],preds,"b"),({},0))

    def test_competing_footpoints(self):
        from evaluation.stage3_score import assign
        events = [dict(start=0,stop=2,foot=[[30,x,30]]) for x in (20,80)]
        preds = [dict(confirmed=1.2,meta=dict(zone_id="a",bbox=[x-5,0,x+5,30])) for x in (50,20)]
        self.assertEqual(assign("trespassing",events,preds,"a"),({0:1,1:0},0))


class HealthTests(unittest.TestCase):
    def test_ai_admission_is_not_inference(self):
        pipe = CameraPipeline(dict(id="example", source_type="stream"), Mock())
        pipe.mode = MODE_PREVIEW
        self.assertEqual(pipe.ai_health("LIVE", None), "preview")
        pipe.mode = MODE_AI
        self.assertEqual(pipe.ai_health("LIVE", 1), "unavailable")
        pipe._ai_thread = Mock()
        self.assertEqual(pipe.ai_health("LIVE", None), "queued")
        self.assertEqual(pipe.ai_health("LIVE", 1), "active")
        self.assertEqual(pipe.ai_health("LIVE", 4), "unavailable")
        self.assertEqual(pipe.ai_health("RECONNECTING", .1), "unavailable")
        pipe._ai_failure = "inference"
        self.assertEqual(pipe.ai_health("LIVE", .1), "unavailable")

    def test_rate_uses_completions(self):
        pipe = CameraPipeline(dict(id="example", source_type="stream"), Mock())
        pipe.actual_fps = 30
        pipe._ai_ticks.extend([1., 2., 2.5, 3.])
        with patch("backend.camera_manager.time.monotonic", return_value=3.):
            self.assertEqual(pipe.ai_fps(), 1.5)
        with patch("backend.camera_manager.time.monotonic", return_value=6.):
            self.assertEqual(pipe.ai_fps(), 0.)

    def test_new_archive_releases_staging_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Store(tmp, tmp, worker=False)
            with s.db(True) as db:
                self.assertEqual(db.execute("PRAGMA auto_vacuum").fetchone()[0], 1)
                db.execute("CREATE TABLE sample(data BLOB)")
                db.execute("INSERT INTO sample VALUES (zeroblob(1048576))")
            peak = s.path.stat().st_size
            with s.db(True) as db:
                db.execute("DELETE FROM sample")
            self.assertLess(s.path.stat().st_size, peak/2)
            with patch("backend.incidents.shutil.disk_usage", return_value=Mock(free=1)):
                self.assertTrue(s.storage_health()["warnings"])

    def test_legacy_database_layout_untouched(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(Path(tmp)/"incidents.sqlite3")
            db.executescript("PRAGMA auto_vacuum=NONE; CREATE TABLE existing(x); INSERT INTO existing VALUES(7);")
            db.close()
            store = Store(tmp, tmp, worker=False)
            with store.db() as con:
                self.assertEqual(con.execute("PRAGMA auto_vacuum").fetchone()[0], 0)
                self.assertEqual(con.execute("SELECT x FROM existing").fetchone()[0], 7)

    def test_unsafe_crf(self):
        with self.assertRaisesRegex(ValueError, "CRF"):
            video([], None, crf=40)

