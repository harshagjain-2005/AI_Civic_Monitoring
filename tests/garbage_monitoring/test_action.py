"""Optional temporal detector guardrails. No downloads or production writes."""
import importlib.util
import unittest
from unittest.mock import patch
import os
import tempfile
from pathlib import Path

import numpy as np

from garbage_monitoring.action_runtime import supported
from garbage_monitoring.video_features import Window
from garbage_monitoring.pipeline import Service, Stream
from tests.garbage_monitoring.test_disposal import CFG, POLICY, SIZE, FULL


class TemporalTests(unittest.TestCase):
    def test_stage1_fallback_retains_actual_digest(self):
        from garbage_monitoring.config import settings
        from garbage_monitoring.action_runtime import ActionStream
        with patch.dict(os.environ, CIVICGUARD_GARBAGE_PROFILE="stage1", CIVICGUARD_GARBAGE_DEVICE="cpu"):
            cfg = settings()
        with patch("garbage_monitoring.action_runtime._load",
                   side_effect=[ValueError("digest"), (None, None, .9, "previous")]) as load:
            stream = ActionStream(cfg)
        self.assertEqual(stream.sha, cfg["action_sha256"])
        self.assertEqual(stream.fallback_error, "ValueError")
        self.assertEqual(stream.trigger.threshold, .9)
        self.assertEqual(load.call_count, 2)
        self.assertNotEqual(cfg["stage1_sha256"], cfg["action_sha256"])

    def test_policy_block_reported_without_loading_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = Service(Path(tmp)/"local.sqlite3", dict(CFG, enable_action=True))
            service.configure("excluded", {"exclusion_zones": FULL})
            with patch("garbage_monitoring.action_runtime.ActionStream") as model:
                service.process({}, "excluded", 0, np.zeros((32, 64, 3), np.uint8), [], None, [])
            model.assert_not_called()
            row = service.health["excluded"]
            self.assertTrue(row["action_policy_blocked"])
            self.assertFalse(row["configured"])
            self.assertEqual(row["action_windows"], 0)

    def test_cooldown_diagnostics_do_not_emit_or_merge_streams(self):
        from unittest.mock import Mock
        import torch
        from garbage_monitoring.action_runtime import ActionStream
        encoder = Mock()
        encoder.encode.return_value = np.zeros((1,3072), np.float32)
        head = Mock(variant="motion", return_value=(torch.tensor([4.]), torch.tensor([0.])))
        with patch("garbage_monitoring.action_runtime._load", return_value=(encoder, head, .9, "test")):
            a, b = [ActionStream(dict(device="cpu", action_sha256="test")) for _ in range(2)]
        frame = np.zeros((32,64,3), np.uint8)
        events = [a.step(i/5, frame) for i in range(20)]
        self.assertEqual(sum(e is not None for e in events), 1)
        self.assertEqual((a.windows, a.suppressed), (2, 1))
        self.assertEqual((b.windows, b.suppressed), (0, 0))
        self.assertGreater(a.last_score, .9)

    def test_full_frame_only(self):
        self.assertTrue(supported(POLICY))
        self.assertFalse(supported({}))
        self.assertFalse(supported({"monitored_zones":[[[0,0],[.8,0],[.8,1],[0,1]]]}))
        self.assertFalse(supported({"monitored_zones":[[[0,0],[1,1],[1,0],[0,1]]]}))
        for key in ("authorized_bin_zones","permitted_collection_zones","exclusion_zones"):
            self.assertFalse(supported(dict(POLICY,**{key:FULL})))

    def test_window_causality_and_seek(self):
        a,b = Window(),Window()
        frame = np.zeros((64,64,3),np.uint8)
        results = [(i,a.push(i/25,frame)) for i in range(101)]
        got = [(i,x[0]) for i,x in results if x is not None]
        self.assertEqual(got,[(75,1.5),(95,2.3)])
        self.assertEqual(len(b.frames),0)
        self.assertIsNone(a.push(.1,frame))
        self.assertEqual(len(a.frames),1)
        a.push(3.,frame)
        self.assertEqual(len(a.frames),1)

    def test_failure_falls_back_once(self):
        cfg = dict(CFG,enable_action=True)
        session = Stream(cfg,POLICY,0,SIZE)
        frame = np.zeros((SIZE[1],SIZE[0],3),np.uint8)
        with patch("garbage_monitoring.action_runtime.ActionStream",side_effect=ValueError) as model:
            for t in (0,.2,.4):
                self.assertEqual(list(session.observe(t,frame,[],[],None)),[])
            self.assertEqual(model.call_count,1)
        self.assertFalse(session.use_action)
        self.assertEqual(session.action_error,"ValueError")
        self.assertEqual(session.last,.4)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"Requires Torch")
    def test_event_cooldown_and_rearm(self):
        from garbage_monitoring.action_model import Trigger
        trigger = Trigger(.8)
        self.assertIsNone(trigger.step(1,3,.7,0))
        self.assertAlmostEqual(trigger.step(2,4,.85,.2),2.2)
        self.assertIsNone(trigger.step(20,22,.99,0))
        for t in (23,24,25):
            self.assertIsNone(trigger.step(t-1.5,t,.1,0))
        self.assertEqual(trigger.step(25,26,.95,0),25)
        with self.assertRaises(ValueError):
            trigger.step(26,28,float("nan"),0)

    @unittest.skipUnless(importlib.util.find_spec("torch"),"Requires Torch")
    def test_context_matches_stream_and_never_sees_future(self):
        import torch
        from garbage_monitoring.action_model import ActionHead
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(3)
            head = ActionHead("context").eval()
            x = torch.randn(1,11,3072)
            with torch.inference_mode():
                all_scores,all_offsets = head(x)
                for i in (0,1,4,5,10):
                    scores,offsets = head(x[:,max(0,i-4):i+1])
                    torch.testing.assert_close(scores[0,-1],all_scores[0,i],atol=1e-5,rtol=1e-5)
                    torch.testing.assert_close(offsets[0,-1],all_offsets[0,i],atol=1e-5,rtol=1e-5)

    def test_profile_scope(self):
        from garbage_monitoring.config import settings
        with patch.dict(os.environ,{"CIVICGUARD_GARBAGE_PROFILE":"action",
                                    "CIVICGUARD_GARBAGE_DEVICE":"cpu"}):
            cfg = settings()
        self.assertTrue(Stream(cfg,POLICY,0,SIZE).use_action)
        partial = dict(POLICY,authorized_bin_zones=FULL)
        blocked = Stream(cfg,partial,0,SIZE)
        self.assertFalse(blocked.use_action)
        self.assertIsNotNone(blocked.deposits)
        self.assertFalse(Stream(CFG,POLICY,0,SIZE).use_action)
