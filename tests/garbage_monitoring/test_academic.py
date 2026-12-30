"""Controlled trajectories and model guards for the file-only Academic Demo."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from backend import actor_profiles
from backend.incidents import Store
from backend.evidence_media import overlap
from garbage_monitoring.academic import AcademicReasoner
from garbage_monitoring.config import settings
from garbage_monitoring.pipeline import Service, Stream
from garbage_monitoring.temporal import Reasoner
from tests.garbage_monitoring.test_disposal import FULL, POLICY, SIZE, person, litter


def settings_for(profile):
    with patch.dict(os.environ, CIVICGUARD_GARBAGE_PROFILE=profile, CIVICGUARD_GARBAGE_DEVICE="cpu"):
        return settings()


def sequence(case):
    # A moving owner, an untracked in-flight detection, then a fresh landing track.
    for i in range(46):
        x = 90 + 5*i
        people = [person(x)]
        items = [litter(x-5)]
        if i == 10:
            items = [] if case == "gap" else [litter(100,134,None)]
            if case == "weak":
                items[0]["confidence"] = .15
        if i > 10:
            items = [litter(75,170,5)] if case == "other_piece" else [litter(70,158,4)]
            if case == "fragments":
                items.append(litter(75,170,5))
            if case == "retrieval" and i > 20:
                items = [litter(x,110,4)]
            if case == "no_exit":
                people = []
            if case == "returned" and i > 18:
                people = [person(70)]
        if case == "carry":
            items = [litter(x-5)]
        if case == "stationary":
            items = [litter(100,158)]
        if case == "pickup":
            items = [litter(max(125,x-5),110)] if i < 30 else []
        if case == "existing" and i < 10:
            items.append(litter(70,158,8))
        if case == "background" and i < 10:
            items.append(litter(100,134,8))
        if case == "ambiguous":
            people.append(person(x+2,2))
        if case == "untracked":
            people[0].update(tracked=False)
        if case == "swap" and i > 9:
            people = [person(x,2)]
        if case == "empty":
            people = []
        yield i/10, people, items, not (i == 10 and case == "cut")


class Academic(unittest.TestCase):
    def setUp(self):
        self.cfg = settings_for("academic_demo")

    def play(self, case, policy=POLICY):
        reasoner = AcademicReasoner(self.cfg,policy)
        return [e for t,actors,items,stable in sequence(case)
                for e in reasoner.step(t,SIZE,actors,items,stable)]

    def test_id_change_needs_intermediate_motion_and_one_review_per_bundle(self):
        for case in ("throw","fragments"):
            events = self.play(case)
            self.assertEqual([e["action"] for e in events],["throw"])
            e = events[0]
            self.assertLess(e["release"],e["landed"])
            self.assertGreaterEqual(e["time"]-e["landed"],self.cfg["minimum_persistence_seconds"])

    def test_reject_unsupported_disposals(self):
        for case in ("gap","weak","stationary","existing","background","empty","carry","pickup",
                     "ambiguous","untracked","swap","retrieval","no_exit","returned","cut"):
            with self.subTest(case=case):
                self.assertFalse(self.play(case))

    def test_different_piece_on_replay_keeps_its_own_snapshot_box(self):
        first, second = self.play("throw")[0], self.play("other_piece")[0]
        self.assertLess(overlap(first["bbox"],second["bbox"]),.32)
        self.assertGreater(overlap(first["receipt_bbox"],second["receipt_bbox"]),.32)

    def test_preexisting_bag_must_be_moved_and_left(self):
        reasoner = AcademicReasoner(self.cfg,POLICY)
        events = []
        for i in range(85):
            x = 90+5*max(0,i-25)
            actors = [person(x)] if i >= 25 and i != 29 else []
            bag = litter(min(130,x-5),145)
            events.extend(reasoner.step(i/10,SIZE,actors,[bag]))
        self.assertEqual([e["action"] for e in events],["placement"])

    def test_policy(self):
        for key in ("exclusion_zones","permitted_collection_zones","authorized_bin_zones"):
            self.assertFalse(self.play("throw",dict(POLICY,**{key:FULL})))
        self.assertFalse(self.play("throw",{}))

    def test_original_isolated(self):
        base = settings_for("original")
        self.assertIs(type(Stream(base,POLICY,0,SIZE).reasoner),Reasoner)
        self.assertIsInstance(Stream(self.cfg,POLICY,0,SIZE).reasoner,AcademicReasoner)
        self.assertNotIn("imgsz",base)
        self.assertEqual(self.cfg["imgsz"],960)

    def test_corruption_and_live_feed_do_not_enter_demo(self):
        with TemporaryDirectory() as tmp, patch.object(actor_profiles,"DETECTORS",Path(tmp)), \
                patch.dict(os.environ,CIVICGUARD_GARBAGE_PROFILE="academic_demo"):
            (Path(tmp)/"garbage_demo_yolo26n.pt").write_bytes(b"corrupt")
            calls = []

            def loader(path,*args):
                calls.append(Path(path).name)
                return SimpleNamespace()

            backup = actor_profiles.load_waste(loader)
            self.assertEqual(calls,["best.pt"])
            self.assertEqual(actor_profiles.waste_info(backup)["active"],"original")
            demo = SimpleNamespace(_civic_waste={"active":"academic_demo"})
            service = Service(Path(tmp)/"sandbox.sqlite3",self.cfg)
            for kind,model in (("file",backup),("webcam",demo),("stream",demo)):
                ctx = {"disposal_source":kind,"disposal_stream":object()}
                self.assertFalse(service.process(ctx,"unit",0,None,[],model))
                self.assertNotIn("disposal_stream",ctx)

    def test_automatic_history_only_after_verification_on_demo_files(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            svc = Service(base/"review.db",dict(self.cfg,enable_scene_change=False))
            store = svc.incidents = Store(base,base/"media",[dict(id="demo",is_demo_footage=True)],worker=False)
            model = SimpleNamespace(_civic_waste={"active":"academic_demo"})
            image = np.zeros((320,640,3),np.uint8)
            for cid in ("demo","ordinary"):
                svc.configure(cid,POLICY)

            def replay(cid,case):
                ctx = dict(disposal_source="file",disposal_file=cid+".mp4")
                intro = [(i/10,[],[]) for i in range(20)]
                for t,people,objects in intro + [(2+t,p,o) for t,p,o,_ in sequence(case)]:
                    state = store.begin(ctx,cid,cid,t,image,1)
                    store.observe(state,image,people)
                    svc.process(ctx,cid,t,image,people,model,objects)
                store.finish(ctx)
                return ctx["disposal_stream"].demo_event

            with patch("garbage_monitoring.vision.Inspector.crop",return_value=None):
                self.assertIsNone(replay("demo","stationary"))
                self.assertFalse(svc.repo.list())
                alert = replay("demo","throw")
                self.assertTrue(alert["actor_bbox"])
                self.assertEqual(alert["id"],replay("demo","other_piece")["id"])
                self.assertIsNone(replay("ordinary","throw"))
            rows = {r["camera_id"]:r for r in svc.repo.list()}
            self.assertEqual(rows["ordinary"]["status"],"pending")
            self.assertEqual(rows["demo"]["status"],"ai_detected")
            self.assertIsNone(rows["demo"]["reviewer"])
            self.assertFalse(svc.repo.decide(alert["id"],"confirmed","admin"))
            with store.db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM incidents").fetchone()[0],2)
                self.assertFalse(db.execute("SELECT 1 FROM decisions").fetchone())
                self.assertEqual(db.execute("SELECT session FROM incidents WHERE id=?",(alert["id"],)).fetchone()[0],
                                 rows["demo"]["session"])
