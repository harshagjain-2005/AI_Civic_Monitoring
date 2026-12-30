"""Display clock, cache and snapshot isolation for registered demo recordings."""
from pathlib import Path
import json
import threading
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from backend.camera_manager import CameraPipeline
from backend.demo_playback import DemoPlayback


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.video=self.root/"demo_videos"/"sample.mp4"
        self.video.parent.mkdir()
        self.video.write_bytes(b"sample")
        self.config=dict(id="test",source_type="file",is_demo_footage=True)
        self.info=dict(uri=str(self.video),frame_count=3,fps=30)
        self.play=DemoPlayback.open(self.config,self.root,self.info)
        self.row=dict(zone_revision=2,persons=[dict(bbox=[1,2,3,4])])

    def test_excludes_external_private_and_over_budget_media(self):
        other=self.root/"other.mp4"
        other.write_bytes(b"other")
        for options in [dict(uri=other),dict(frame_count=1801),dict(fps=0),dict(fps=.001)]:
            self.assertIsNone(DemoPlayback.open(self.config,self.root,self.info|options))
        for cfg in [dict(source_type="stream"),dict(is_demo_footage=False)]:
            self.assertIsNone(DemoPlayback.open(self.config|cfg,self.root,self.info))

    def test_exact_frame_required_and_no_patch_cached(self):
        self.play.record(0,0,self.row)
        self.play.record(1,.15,self.row)
        self.play.record(2,2/30,self.row)
        self.assertFalse(self.play.status(2)["ready"])
        self.assertEqual(len(self.play.frames),1)
        for i in range(3):
            self.play.record(i,i/30,self.row|dict(demo_alert=dict(bbox=[i,0,1,2],patch=object())))
        self.assertTrue(self.play.status(2)["ready"])
        self.assertEqual(json.loads(self.play.frames[2])["alert"]["bbox"][0],2)
        self.assertNotIn(b"patch",self.play.frames[2])
        # Follow-up passes must not overwrite the selected first complete pass.
        self.play.record(0,0,self.row)
        self.assertTrue(self.play.status(2)["ready"])

    def test_revision_restart_and_file_change_invalidate_display(self):
        for i in range(3):
            self.play.record(i,i/30,self.row)
        token=self.play.token
        self.assertFalse(self.play.status(3)["ready"])
        self.play.record(2,2/30,self.row|dict(zone_revision=3))
        self.assertNotEqual(token,self.play.token)
        self.assertFalse(self.play.status(3)["ready"])
        self.video.write_bytes(b"another recording")
        self.assertIsNone(self.play.status(3))

    def test_follow_partial_pass_resume_and_invalidation(self):
        pipe=SimpleNamespace(_lock=threading.RLock(),playback=self.play)
        token=self.play.token
        self.play.record(0,0,self.row)
        stream=self.play.updates(pipe,token,2,0)
        self.assertFalse(self.play.status(2)["ready"])
        first=json.loads(next(stream))
        self.assertEqual(first["from"],0)
        self.assertEqual(first["frames"][0]["persons"],self.row["persons"])
        self.play.record(1,1/30,self.row)
        self.assertEqual(json.loads(next(stream))["from"],1)
        self.assertFalse(list(self.play.updates(pipe,token,3,0)))
        self.assertFalse(list(self.play.updates(pipe,token,2,3)))
        self.play.record(2,2/30,self.row)
        self.assertEqual([json.loads(v)["from"] for v in self.play.updates(pipe,token,2,2)],[2])
        self.play.reset()
        self.assertEqual(list(stream),[])
        self.assertEqual(list(self.play.updates(pipe,token,2,0)),[])

    def test_bytes_are_bounded(self):
        self.play.MAX_BYTES=40
        self.play.record(0,0,self.row)
        self.assertFalse(self.play.frames)
        self.assertIsNone(self.play.status(2))

    def test_snapshot_lazy_and_cached_per_sequence(self):
        render=Mock(side_effect=lambda image,ctx:image)
        pipe=CameraPipeline(self.config,SimpleNamespace(render_cached_overlays=render))
        pipe.playback=self.play
        pipe._latest_raw_frame=np.zeros((40,70,3),np.uint8)
        pipe._snapshot_overlay=self.row
        with patch("backend.camera_manager.cv2.imencode",return_value=(True,np.array([1],np.uint8))) as encode:
            self.assertEqual(pipe.get_snapshot_jpeg(),(0,b"\x01"))
            self.assertEqual(pipe.get_snapshot_jpeg(),(0,b"\x01"))
            encode.assert_called_once()
            self.assertIs(render.call_args.args[1]["latest_overlays"],self.row)
            self.assertEqual(pipe.get_snapshot_jpeg(False),(0,b"\x01"))
            self.assertEqual(encode.call_count,2)

