"""Wall-clock CameraPipeline soak. Private temporary stores, no frame exports."""
import argparse
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit

import psutil
import pynvml as nv

from backend.camera_manager import MODE_AI, MODE_PREVIEW
from evaluation.garbage.replay import isolate


@contextmanager
def feeds(folder, external, video=None):
    fault = threading.Event()
    if external:
        # Use only the installation's previously authorized public preview.
        yield ["cam_id_jogja_wirosaban"], fault
        return

    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path.startswith("/b") and fault.is_set():
                self.send_error(503)
            else:
                super().do_GET()

    folder.mkdir()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=folder))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    writers = []
    try:
        for tag, pattern in zip("ab", ["testsrc2", "testsrc"]):
            source = ["-f", "lavfi", "-i", pattern+"=size=480x270:rate=10"]
            if tag == "b" and video:
                source = ["-stream_loop", "-1", "-i", str(video.resolve()), "-vf", "fps=10,scale=960:-2"]
            writers.append(subprocess.Popen([
                "ffmpeg", "-nostdin", "-loglevel", "error", "-re", *source, "-pix_fmt", "yuv420p",
                "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-g", "10",
                "-an", "-f", "hls", "-hls_time", "1", "-hls_list_size", "6",
                "-hls_flags", "delete_segments+temp_file", tag+".m3u8"], cwd=folder))
        start = time.monotonic()
        while not all((folder/(tag+".m3u8")).is_file() for tag in "ab"):
            if time.monotonic()-start > 30 or any(w.poll() is not None for w in writers):
                raise RuntimeError("Local HLS failed to start")
            time.sleep(.1)
        port = server.server_port
        config = folder.parent/"config/cameras.json"
        cams = [dict(id="soak_"+s, name="Local "+s, source_type="stream", enabled=True,
                     source_uri=f"http://127.0.0.1:{port}/{s}.m3u8", fps_cap=10) for s in "ab"]
        config.write_text(json.dumps(dict(cameras=cams, demo_streams=[], default_reconnect_interval=1)))
        yield [c["id"] for c in cams], fault
    finally:
        for writer in writers:
            writer.terminate()
            writer.wait(timeout=10)
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def run(out, duration, external, ai_seconds):
    out.mkdir(parents=True, exist_ok=False)
    proc = psutil.Process()
    nv.nvmlInit()
    gpu = nv.nvmlDeviceGetHandleByIndex(0)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        isolate(root, "shadow")
        os.environ.update(CIVICGUARD_EVALUATION="1", CIVICGUARD_GARBAGE_DEVICE="0")
        with feeds(root/"hls", external) as (ids, fault):
            from backend import dashboard as dp
            assert Path(dp.disposal.path).is_relative_to(root)
            manager = dp.camera_manager
            cams = [manager.get_pipeline(k) for k in ids]
            if external:
                url = urlsplit(cams[0].config["source_uri"])
                assert url.scheme == "https" and not url.username and not url.password
                assert cams[0].config["enabled"]
            counts = dict.fromkeys(ids, 0)
            original = manager.process_frame

            def observe(frame, ctx):
                result = original(frame, ctx=ctx)
                counts[ctx["camera_id"]] += 1
                return result

            manager.process_frame = observe
            proc.cpu_percent()
            start = time.monotonic()
            switched = False
            try:
                for c in cams:
                    assert c.start(MODE_PREVIEW, async_open=True)[0]
                with (out/"samples.jsonl").open("x") as f:
                    while True:
                        time.sleep(2)
                        t = round(time.monotonic()-start, 3)
                        if not external:
                            if any(a <= t < a+25 for a in (120, 600, 2400)):
                                fault.set()
                            else:
                                fault.clear()
                            if ai_seconds and t >= duration-ai_seconds and not switched:
                                for c in cams:
                                    assert c.set_mode(MODE_AI)[0]
                                switched = True
                        rows = []
                        for c in cams:
                            r = c.to_status_dict(include_uri=False)
                            rows.append(dict(id=c.camera_id, state=r["status"], seq=c.frame_seq,
                                             health=r["stream_health"], ai=counts[c.camera_id],
                                             replaced=c.cv_ctx.get("disposal_drops", 0),
                                             ms=c.inference_ms, mode=c.mode,
                                             generation=getattr(c._video_source, "connection_generation", None)))
                        row = dict(seconds=t, outage=fault.is_set(), cameras=rows,
                                   rss=proc.memory_info().rss/2**20, cpu=proc.cpu_percent()/psutil.cpu_count(),
                                   gpu=nv.nvmlDeviceGetUtilizationRates(gpu).gpu,
                                   vram=nv.nvmlDeviceGetMemoryInfo(gpu).used/2**20)
                        print(json.dumps(row), file=f, flush=True)
                        if t >= duration:
                            break
            finally:
                end = time.monotonic()
                manager.stop_all()
                shutdown = time.monotonic()-end
    nv.nvmlShutdown()
    result = dict(external=external, seconds=end-start, shutdown=shutdown,
                  children=len(proc.children()), ai=counts)
    (out/"end.json").write_text(json.dumps(result, indent=2))
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--seconds", type=int, default=3605)
    p.add_argument("--external", action="store_true")
    p.add_argument("--ai-seconds", type=int, default=0)
    args = p.parse_args()
    run(args.out, args.seconds, args.external, args.ai_seconds)

