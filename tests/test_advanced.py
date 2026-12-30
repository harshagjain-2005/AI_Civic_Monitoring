"""No media downloads or real model loading."""
import hashlib
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

from backend import actor_profiles as models
from garbage_monitoring.action_runtime import ActionStream,supported
from garbage_monitoring.config import settings
from training.advanced_data import boxes


class Models(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path=Path(root.name)
        for item in [patch.object(models,"DETECTORS",self.path),
                     patch.dict(os.environ,CIVICGUARD_ACTOR_PROFILE="yolo26s",
                                CIVICGUARD_WASTE_PROFILE="litter26n")]:
            item.start()
            self.addCleanup(item.stop)

    def test_default(self):
        with patch.dict(os.environ,CIVICGUARD_ACTOR_PROFILE="yolov8n",CIVICGUARD_WASTE_PROFILE="original"):
            loader=Mock(side_effect=lambda *a:SimpleNamespace())
            self.assertEqual(models.info(models.load(loader))["active"],"yolov8n")
            self.assertIsNone(models.waste_info(models.load_waste(loader))["fallback"])
            self.assertEqual([Path(c.args[0]).name for c in loader.call_args_list],["yolov8n.pt","best.pt"])

    def test_missing_and_bad_hash(self):
        (self.path/"litter26n.pt").write_bytes(b"invalid")
        loader=Mock(side_effect=lambda *a:SimpleNamespace())
        self.assertEqual(models.info(models.load(loader))["fallback"],"FileNotFoundError")
        self.assertEqual(models.waste_info(models.load_waste(loader))["fallback"],"ValueError")
        self.assertEqual(len(loader.call_args_list),2)

    def test_association_not_decision(self):
        (self.path/"yolo26s.pt").write_bytes(b"test")
        with patch.object(models,"SHA",hashlib.sha256(b"test").hexdigest()):
            model=models.load(lambda *a:SimpleNamespace(task="detect",names=models.LABELS))
        self.assertEqual(models.association_floor(model,1280,.55),.10)
        self.assertEqual(models.association_floor(model,None,.55),.55)
        self.assertEqual(models.association_floor(None,1280,.55),.55)
        self.assertEqual(models.association_floor(model,1280,.07),.07)

    def test_wrong_class_fallback(self):
        (self.path/"litter26n.pt").write_bytes(b"test")
        with patch.object(models,"WASTE_SHA",hashlib.sha256(b"test").hexdigest()):
            model=models.load_waste(lambda *a:SimpleNamespace(task="detect",names={0:"person"}))
        self.assertEqual(models.waste_info(model)["fallback"],"ValueError")

    def test_group_falls_back_to_stage3(self):
        with patch.dict(os.environ,CIVICGUARD_GARBAGE_PROFILE="advanced_group",CIVICGUARD_GARBAGE_DEVICE="cpu"):
            cfg=settings()
        with patch("garbage_monitoring.action_runtime._load",
                   side_effect=[ValueError(),(None,None,.925,"mock")]):
            stream=ActionStream(cfg)
        self.assertEqual(stream.sha,cfg["stage3_sha256"])
        self.assertEqual(stream.fallback_error,"ValueError")
        self.assertIsNotNone(stream.local)

    def test_unsupported_zones(self):
        full=[[[0,0],[1,0],[1,1],[0,1]]]
        for name in ("exclusion_zones","authorized_bin_zones","permitted_collection_zones"):
            self.assertFalse(supported({"monitored_zones":full,name:full}))
        self.assertFalse(supported({"monitored_zones":[[[0,0],[1,0],[1,.999],[0,1]]]}))


class Labels(unittest.TestCase):
    def test_geometry(self):
        self.assertEqual(boxes("3 0 0 1 0 1 1 0 1"),[(3,.5,.5,1.,1.)])
        self.assertEqual(boxes("1 .5 .5 1.00001 1"),[(1,.5,.5,1.,1.)])
        self.assertFalse(boxes(" "))

    def test_invalid(self):
        for v in ("8 .5 .5 1 1","0 0 0 1 1","1 nan 0 0 0","1 0 0 0 0 0 0",
                  "2 .5 .5 1 1\n2 .5 .5 1 1","1 0 0 0"):
            with self.subTest(v=v),self.assertRaises(ValueError):
                boxes(v)
