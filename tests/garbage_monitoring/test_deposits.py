"""Hybrid fallback, review integrity and weak-label benchmark regressions."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import cv2
import numpy as np

from evaluation.garbage.iwdd import summarize
from training.train_waste import prepare
from garbage_monitoring.config import settings
from garbage_monitoring.deposits import Deposits
from garbage_monitoring.pipeline import Service
from garbage_monitoring.vision import WasteDetector
from tests.garbage_monitoring.test_disposal import CFG, FULL, POLICY


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/"review.db"
        self.cfg = dict(CFG, enable_scene_change=True, enable_deposit_motion=True,
                        minimum_persistence_seconds=1., retrieval_grace_seconds=2.,
                        post_event_seconds=2., background_warmup_seconds=.5)
        self.svc = Service(self.db,self.cfg)
        self.svc.configure("a",POLICY)

    def simulate(self,kind="normal",cid="a",stop=62):
        ctx={"disposal_source":"file","disposal_file":"demo.mp4"}
        base = np.random.default_rng(12).integers(30,110,(180,320,3),dtype=np.uint8)
        for i in range(stop):
            im = base.copy()
            actors=[]
            if 18 <= i < 42 and kind!="no_actor":
                x = 126 if kind=="stationary" else 126-4*max(0,i-30)
                actors=[dict(id=1,label="person",bbox=(x-10,58,x+10,132))]
                if kind=="ambiguous":
                    actors.append(dict(id=2,label="person",bbox=(161,58,176,120)))
                im[58:132,x-10:x+10] = 10
            if i >= 24 and not (kind=="pickup" and i>=45):
                y = min(135, 105+(i-24)*5)
                im[y:y+14,140:157] = 240
            if kind=="cut" and i>=40:
                im=np.roll(im,40,axis=1)
            if kind=="gap" and i==41:
                ctx["disposal_epoch"]=1
            self.svc.process(ctx,cid,i/10,im,actors,None,[])
        self.assertFalse(self.svc.health[cid].get("failures"))
        return ctx

    def test_positive_and_file_loop(self):
        self.simulate()
        self.simulate()
        self.assertEqual(len(self.svc.repo.list()),1)
        self.assertEqual(len(self.svc.recent),1)
        event=self.svc.repo.list()[0]
        self.assertIsNone(event["actor_id"])
        self.assertEqual(event["action"],"suspected_deposit")
        self.assertEqual(event["status"],"pending")
        self.assertEqual(event["offset_seconds"],event["release"])
        self.assertGreaterEqual(event["evidence_end"]-event["landed"],2.)

    def test_abstentions(self):
        for case in ("no_actor","ambiguous","pickup","cut","gap","stationary"):
            with self.subTest(case):
                self.simulate(case)
                self.assertFalse(self.svc.repo.list())

    def test_single_transient_storage_retry(self):
        original = self.svc.repo.save
        attempts = []
        def write(event, frames):
            attempts.append(event["id"])
            if len(attempts)==1:
                raise OSError("temporary error")
            return original(event, frames)
        with patch.object(self.svc.repo,"save",side_effect=write):
            self.simulate()
        self.assertEqual(attempts,[self.svc.repo.list()[0]["id"]]*2)
        self.assertEqual(self.svc.health["a"]["write_retries"],1)

    def test_zones_and_streams(self):
        for zone in ("authorized_bin_zones","exclusion_zones","permitted_collection_zones"):
            self.svc.configure("b",dict(POLICY,**{zone:FULL}))
            self.simulate(cid="b")
            self.assertFalse(self.svc.repo.list())
        self.simulate(stop=44)
        self.assertFalse(self.svc.repo.list())
        self.svc.configure("b",POLICY)
        self.simulate(cid="b")
        self.assertEqual([e["camera_id"] for e in self.svc.repo.list()],["b"])

    def test_cross_path_duplicates(self):
        d=Deposits(self.cfg,POLICY,(320,180))
        event=dict(bbox=[50,50,70,70],release=5,action="throw")
        self.assertFalse(d.duplicate(event))
        self.assertTrue(d.duplicate(dict(event,release=5.3,action="suspected_deposit")))
        self.assertFalse(d.duplicate(dict(event,bbox=[110,50,130,70],action="suspected_deposit")))

    def test_broken_middle_frame_and_timestamp(self):
        self.simulate()
        event=self.svc.repo.list()[0]
        frames=[(t,self.svc.repo.frame(event["id"],i)) for i,t in enumerate(event["timestamps"])]
        for malformed in ((frames[1][0],b"\xff\xd8bad\xff\xd9"),frames[0]):
            with self.assertRaises(ValueError):
                self.svc.repo.save(dict(event,id="corrupt"),frames[:1]+[malformed]+frames[2:])
        self.assertFalse(self.svc.repo.list("corrupt"))


class Association(unittest.TestCase):
    def test_low_confidence_continuation(self):
        from ultralytics.engine.results import Boxes
        cfg=dict(CFG,lost_seconds=.75)
        detector=WasteDetector(cfg)
        def update(score,model):
            boxes=Boxes(np.array([[1,1,31,30,score,0]],dtype=np.float32),(100,100))
            return model.associate(boxes,None,["can"])[0]["id"]
        first=update(.9,detector)
        self.assertIsNotNone(first)
        self.assertIsNone(update(.16,WasteDetector(cfg)))
        self.assertEqual(update(.16,detector),first)

    def test_profiles(self):
        with patch.dict(os.environ,CIVICGUARD_GARBAGE_PROFILE="hybrid",CIVICGUARD_GARBAGE_DEVICE="cpu"):
            self.assertTrue(settings()["enable_deposit_motion"])
        with patch.dict(os.environ,CIVICGUARD_GARBAGE_PROFILE="missing"):
            with self.assertRaises(ValueError):
                settings()

    def test_weak_onset(self):
        def pair(name,onset,preds):
            truth={"metadata":{"video_id":name+".mp4"},"timestamp":onset,"label":str(onset>=0).lower()}
            events=[dict(release=t,camera_id=name,time=t+8) for t in preds]
            return truth,dict(path=name+".mp4",source_seconds=60,events=events,frames=100,
                              fps=10,peak_rss_mb=40,gpu_mean_percent_peak_mib=None)
        r=summarize([pair("a",12,[11,12,20]),pair("b",-1,[14]),pair("c",20,[])])
        self.assertEqual((r["tp"],r["fp"],r["fn"],r["duplicates"]),(1,3,1,1))
        self.assertEqual(r["false_alarms_per_negative_hour"],60)

    def test_training_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            manifest=root/"frames.json"
            rows=[]
            rng=np.random.default_rng(1)
            for split in ("train","val"):
                image=root/(split+".png")
                cv2.imwrite(str(image),rng.integers(0,255,(100,100,3),dtype=np.uint8))
                label=image.with_suffix(".txt")
                label.write_text("8 0.5 0.5 0.2 0.2")
                rows.append(dict(image=image.name,label=label.name,split=split,scene=split,source=split,
                                 permission="fixture",training_allowed=True,reviewed=True,
                                 sha256=hashlib.sha256(image.read_bytes()).hexdigest()))
            manifest.write_text(json.dumps(dict(frames=rows)))
            self.assertTrue(prepare(manifest,root/"ok").exists())
            for bad in (dict(scene="train"),dict(training_allowed=False),dict(sha256=rows[0]["sha256"])):
                manifest.write_text(json.dumps(dict(frames=[rows[0],dict(rows[1],**bad)])))
                with self.assertRaises(ValueError):
                    prepare(manifest,root/"bad")
