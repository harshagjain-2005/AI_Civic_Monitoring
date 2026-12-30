"""Deterministic queue and freeze checks without a network."""
import time
from unittest import TestCase
from unittest.mock import patch
import numpy as np
from backend.video_source import VideoSource, SOURCE_STREAM


class StreamHealth(TestCase):
    def test_open_failure_can_retry(self):
        src = VideoSource(SOURCE_STREAM, "https://example.invalid", reconnect_interval=.01)
        with patch.object(src, "_connect", return_value=False):
            self.assertFalse(src.open())
            self.assertEqual(src.status, "RECONNECTING")
            self.assertFalse(src.read()[0])
            self.assertEqual(src.retries, 1)

    def test_drops_stale_and_retries_frozen(self):
        source = VideoSource(SOURCE_STREAM, "https://example.invalid/live?secret=hidden", fps_cap=0)
        source._cap = object()
        source._opened = True
        image = np.zeros((24,32,3),np.uint8)

        def push(age):
            source._frame_queue.append(image)
            source._frame_times.append(time.monotonic()-age)
            source._stream_frame.set()

        with patch.object(source,"_handle_stream_failure",return_value=(False,None)) as failure:
            push(5)
            self.assertFalse(source.read()[0])
            self.assertEqual(source.dropped,1)
            push(0)
            self.assertTrue(source.read()[0])
            source._last_change -= 16
            push(0)
            self.assertFalse(source.read()[0])
            self.assertEqual(source.freezes,1)
            self.assertEqual(failure.call_count,2)
        self.assertNotIn("secret",str(source.get_info()))
        source.release()

    def test_reconnect_does_not_recurse_or_consume_frames(self):
        source = VideoSource(SOURCE_STREAM, "https://example.invalid", reconnect_interval=.1)
        with patch.object(source,"_connect",return_value=True), patch.object(source,"read") as read, \
                patch("backend.video_source.time.sleep") as sleep:
            for _ in range(5):
                self.assertFalse(source._handle_stream_failure()[0])
            read.assert_not_called()
            self.assertEqual([c.args[0] for c in sleep.call_args_list],[.1,.2,.4,.8,.8])
            self.assertEqual(source.status,"RECONNECTING")
