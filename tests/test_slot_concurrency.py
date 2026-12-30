import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from backend.camera_manager import CameraPipeline, MODE_AI, MODE_PREVIEW, SOURCE_FILE
from backend.slot_inference import SlotInference


class FakeModel:
    names = {0: "test"}

    def __init__(self):
        self.calls = []

    def predict(self, frames, **options):
        self.calls.append((len(frames), options))
        return [SimpleNamespace(cpu=lambda frame=f: int(frame.flat[0])) for f in frames]


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.actor, self.waste = FakeModel(), FakeModel()
        self.scheduler = SlotInference(self.waste, self.actor, wait=.15)
        self.models = [self.scheduler.pair(), self.scheduler.pair()]
        self.pool = ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)

    def submit(self, second_kind=0, size=8, threshold=.3):
        a = self.pool.submit(self.models[0][0].predict, np.zeros((8,8,3)), conf=.3)
        b = self.pool.submit(self.models[1][second_kind].predict, np.ones((size,8,3)), conf=threshold)
        return a,b

    def test_equal_inputs_batch_and_results_keep_camera_ownership(self):
        self.assertEqual([f.result(2) for f in self.submit()], [[0],[1]])
        self.assertEqual([n for n,_ in self.waste.calls], [2])

    def test_different_geometry_options_and_models_never_mix(self):
        for options in [dict(size=9),dict(second_kind=1),dict(threshold=.4)]:
            self.assertEqual([f.result(2) for f in self.submit(**options)], [[0],[1]])
        self.assertEqual([n for n,_ in self.waste.calls+self.actor.calls], [1]*6)

    def test_failure_releases_both_workers_and_lone_camera_can_continue(self):
        with patch.object(self.waste, "predict", side_effect=ValueError("bad batch")):
            for future in self.submit():
                with self.assertRaises(ValueError):
                    future.result(2)
        self.assertEqual(self.pool.submit(self.models[0][0].predict,np.ones((8,8,3))).result(2), [1])

    def test_request_overrides_do_not_change_checkpoint_defaults(self):
        self.waste.overrides = {"imgsz":960}
        model = SlotInference(self.waste, self.actor).pair()[0]
        for opts in ({"imgsz":640}, {}):
            model.predict(np.zeros((8,8,3)), **opts)
        self.assertEqual([opts["imgsz"] for _,opts in self.waste.calls],[640,960])


class AdmissionTests(unittest.TestCase):
    def test_slow_worker_cannot_mutate_a_reactivated_camera(self):
        pipe = CameraPipeline(dict(id="demo",source_type=SOURCE_FILE),Mock())
        old = pipe.cv_ctx
        pipe._ai_thread = Mock()
        pipe._ai_thread.is_alive.return_value = True
        pipe._stop_ai_worker()
        old["latest_overlays"] = {"stale":True}
        self.assertIsNone(pipe.cv_ctx["latest_overlays"])
        self.assertIsNot(old["garbage_tracks"],pipe.cv_ctx["garbage_tracks"])
        self.assertGreater(old["disposal_epoch"],0)

    def test_blocked_second_frame_neither_skips_nor_stalls_peer(self):
        blocked, release, advanced = (threading.Event() for _ in range(3))
        results = {"slow":[], "fast":[]}
        pipes = []

        def infer(frame, ctx):
            cid = ctx["camera_id"]
            results[cid].append(ctx["disposal_frame_index"])
            if cid == "slow" and len(results[cid]) == 2:
                blocked.set()
                release.wait(4)
            if cid == "fast" and len(results[cid]) == 7:
                advanced.set()

        manager = SimpleNamespace(get_camera_zones=lambda *a:{}, process_frame=infer,
                                  render_cached_overlays=lambda f,ctx:f)
        for name in results:
            pipe = CameraPipeline(dict(id=name,source_type=SOURCE_FILE,fps_cap=24), manager)
            pipe.mode = MODE_AI
            source = SimpleNamespace(get_info=lambda:{"fps":24},media_seconds=0)
            source.read = lambda: (True,np.zeros((16,16,3),np.uint8))
            pipe._thread = threading.Thread(target=pipe._worker_loop,kwargs={"vs":source})
            pipes.append(pipe)
            pipe._thread.start()
        try:
            self.assertTrue(blocked.wait(2) and advanced.wait(2))
            self.assertEqual(pipes[0].frame_seq,2)
            self.assertEqual(results["slow"],[0,1])
            self.assertEqual(results["fast"][:7],list(range(7)))
        finally:
            release.set()
            for pipe in pipes:
                pipe.stop()

    def test_file_activation_reopens_preview_once(self):
        pipe = CameraPipeline(dict(id="preview",source_type=SOURCE_FILE), Mock())
        pipe._thread = Mock()
        pipe.mode = MODE_PREVIEW
        with patch.object(pipe,"stop") as stop, patch.object(pipe,"start",return_value=(True,"")) as start:
            self.assertTrue(pipe.set_mode(MODE_AI)[0])
            stop.assert_called_once()
            start.assert_called_once_with(mode=MODE_AI,async_open=False)
            pipe.mode = MODE_AI
            pipe.set_mode(MODE_AI)
            self.assertEqual(stop.call_count,1)

    def test_loop_retains_inference_health_and_resets_temporal_state(self):
        pipe = CameraPipeline(dict(id="demo",source_type=SOURCE_FILE), Mock())
        pipe._ai_completed = 12
        pipe.cv_ctx.update(disposal_stream=object(),latest_overlays={"old":True})
        pipe.reset_cv_state(file_loop=True)
        self.assertEqual(pipe._ai_completed,12)
        self.assertNotIn("disposal_stream",pipe.cv_ctx)
        self.assertIsNone(pipe.cv_ctx["latest_overlays"])
        pipe.reset_cv_state()
        self.assertIsNone(pipe._ai_completed)

