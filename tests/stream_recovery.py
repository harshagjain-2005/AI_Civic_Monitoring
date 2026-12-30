"""Offline FFmpeg HLS recovery test. Serve only generated, synthetic video on loopback."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import psutil

from backend.video_source import VideoSource, SOURCE_STREAM


def main():
    outage = threading.Event()
    refused = threading.Event()

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if outage.is_set():
                refused.set()
                self.send_error(503)
                return
            super().do_GET()

    with tempfile.TemporaryDirectory() as folder:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=folder))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        writer = subprocess.Popen([
            "ffmpeg", "-nostdin", "-loglevel", "error", "-re", "-f", "lavfi", "-i",
            "testsrc2=size=320x180:rate=10", "-c:v", "libx264", "-preset", "ultrafast",
            "-g", "10", "-an", "-f", "hls", "-hls_time", "1", "-hls_list_size", "5",
            "-hls_flags", "delete_segments+temp_file", "feed.m3u8"], cwd=folder)
        source = VideoSource(SOURCE_STREAM, f"http://127.0.0.1:{server.server_port}/feed.m3u8",
                             fps_cap=10, reconnect_interval=.25, max_reconnects=8)
        start = time.monotonic()
        try:
            while not Path(folder, "feed.m3u8").exists():
                assert time.monotonic()-start < 15 and writer.poll() is None
                time.sleep(.1)
            assert source.open()
            stamps = []
            for _ in range(12):
                ok, frame = source.read()
                assert ok and frame.shape == (180, 320, 3)
                stamps.append(source.capture_time)
            assert stamps == sorted(stamps)
            n = source.connection_generation
            outage.set()
            cut = time.monotonic()
            while source.retries == 0:
                source.read()
                assert time.monotonic()-cut < 35
            assert refused.is_set() and source.status == "RECONNECTING"
            outage.clear()
            restored = time.monotonic()
            while True:
                ok, frame = source.read()
                if ok:
                    break
                assert source.status == "RECONNECTING" and time.monotonic()-restored < 30
            assert source.connection_generation > n and source.status == "LIVE"
            assert source.capture_time > stamps[-1]
            print("PASS HLS outage to retry %.3fs, restore to frame %.3fs, retries %d, drops %d" %
                  (restored-cut, time.monotonic()-restored, source.retries, source.dropped))
            assert all(source.read()[0] for _ in range(10))
        finally:
            source.release()
            writer.terminate()
            writer.wait(timeout=5)
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
        assert not psutil.Process().children() and not source.is_open()
        print("PASS cleanup, no child processes")


if __name__ == "__main__":
    main()
