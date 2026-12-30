import os
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.camera_manager import (CameraManager, CameraPipeline, MODE_AI, MODE_OFF,
                                    MODE_PREVIEW, SOURCE_FILE, SOURCE_STREAM)


class FirstFrameTests(unittest.TestCase):
    def check_start(self, kind):
        entered, release, second = threading.Event(), threading.Event(), threading.Event()
        observed = []

        def infer(frame, ctx):
            observed.append((ctx["disposal_capture"], ctx["disposal_pts"]))
            entered.set()
            release.wait(4)

        manager = SimpleNamespace(process_frame=infer, get_camera_zones=lambda *a: {},
                                  render_cached_overlays=lambda image, ctx: image)
        pipe = CameraPipeline(dict(id="test", source_type=kind), manager)
        pipe.mode = MODE_AI
        source = SimpleNamespace(media_seconds=0., capture_time=42., get_info=lambda: {"fps": 25})
        frame = np.zeros((32, 64, 3), np.uint8)

        def read():
            if pipe.frame_seq:
                second.set()
                release.wait(4)
                pipe._stop_event.set()
            return True, frame

        source.read = read
        worker = threading.Thread(target=pipe._worker_loop, kwargs={"vs": source})
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            if kind == SOURCE_FILE:
                self.assertFalse(second.wait(.15))
                self.assertEqual(observed, [(None, 0.)])
            else:
                self.assertTrue(second.wait(2))
                self.assertEqual(observed, [(42., 42.)])
            release.set()
            self.assertTrue(second.wait(2))
        finally:
            release.set()
            worker.join(3)
            self.assertFalse(worker.is_alive())

    def test_file_waits_for_first_inference(self):
        self.check_start(SOURCE_FILE)

    def test_live_source_keeps_capture_clock_and_continues(self):
        self.check_start(SOURCE_STREAM)


class SlotTests(unittest.TestCase):
    def setUp(self):
        with patch.object(CameraManager, "reload_registry"):
            self.manager = CameraManager(None, None, None, None)
        self.manager._ordered_ids = ["old", "new"]
        self.old = Mock(camera_id="old", config={}, mode=MODE_AI)
        self.new = Mock(camera_id="new", config={}, mode=MODE_OFF, status="VIDEO_MISSING")
        self.manager._pipelines = {"old": self.old, "new": self.new}
        self.old.set_mode.return_value = True, ""
        self.old.start.return_value = True, ""
        self.new.start.return_value = False, "missing"
        env = patch.dict(os.environ, CIVICGUARD_MAX_ANALYZED_CAMERAS="1")
        env.start()
        self.addCleanup(env.stop)

    def test_refuse_without_swap(self):
        self.assertEqual(self.manager.set_camera_ai("new", True)[2], 409)
        self.old.set_mode.assert_not_called()
        self.new.start.assert_not_called()

    def test_restore_on_open_failure(self):
        self.assertEqual(self.manager.set_camera_ai("new", True, "old"), (False, "missing", 404))
        self.old.set_mode.assert_called_once_with(MODE_PREVIEW)
        self.old.start.assert_called_once_with(mode=MODE_AI)

    def test_restore_error_is_visible(self):
        self.old.start.return_value = False, "offline"
        self.assertIn("offline", self.manager.set_camera_ai("new", True, "old")[1])

    def test_successful_switch_does_not_restart_old(self):
        self.new.start.return_value = True, ""
        self.assertTrue(self.manager.set_camera_ai("new", True, "old")[0])
        self.old.start.assert_not_called()

    def test_failed_demotion_blocks_replacement(self):
        self.old.set_mode.return_value = False, "busy"
        self.assertEqual(self.manager.set_camera_ai("new", True, "old"), (False, "busy", 409))
        self.new.start.assert_not_called()
