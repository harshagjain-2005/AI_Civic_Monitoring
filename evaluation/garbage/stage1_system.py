"""Isolated local-file checks for AI slots, review playback and parking cost."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import time

import cv2
import psutil
import torch

from .iwdd import verify
from .replay import isolate


def parking(dp, rows):
    results = []
    proc = psutil.Process()
    for size in (640, 960, 1280):
        os.environ["CIVICGUARD_PARKING_IMGSZ"] = "" if size == 640 else str(size)
        for row in rows:
            cid = row["camera_id"]
            g, c, error = dp._create_isolated_model_pair()
            if error:
                raise RuntimeError(error)
            ctx = dict(camera_id=cid, camera_name=row["name"], garbage_model=g, coco_model=c,
                       garbage_tracks={}, trespass_tracks={}, nopark_tracks={}, disposal_source="file",
                       disposal_file=row["local_path"])
            cap = cv2.VideoCapture(row["local_path"])
            fps = cap.get(cv2.CAP_PROP_FPS)
            stride = max(1, round(fps/10))
            i, peak = 0, 0
            events, ms, people, vehicles = [], [], [], []
            torch.cuda.reset_peak_memory_stats()
            start = time.perf_counter()
            try:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    if i % stride == 0:
                        ctx["disposal_frame_index"] = i
                        before = len(dp.violation_history)
                        t = time.perf_counter()
                        dp.process_frame(frame, ctx, video_ts_sec=i/fps)
                        ms.append(1000*(time.perf_counter()-t))
                        people.append(len(ctx["latest_overlays"]["persons"]))
                        vehicles.append(len(ctx["latest_overlays"]["vehicles"]))
                        peak = max(peak, proc.memory_info().rss)
                        for ev in dp.violation_history[before:]:
                            events.append(dict(category=ev["category"], time=i/fps))
                    i += 1
            finally:
                cap.release()
            elapsed = time.perf_counter()-start
            if i != int(row["final"]["nb_frames"]) or dp.disposal.health[cid].get("failures"):
                raise RuntimeError(cid)
            results.append(dict(camera=cid, size=size, frames=i, stride=stride, calls=len(ms),
                                seconds=elapsed, fps=len(ms)/elapsed, events=events,
                                persons=sum(people), vehicles=sum(vehicles), ms=ms,
                                peak_rss_mib=peak/2**20, gpu_allocated_mib=torch.cuda.max_memory_allocated()/2**20))
            print(size, cid, events, round(elapsed, 2), flush=True)
            del ctx, g, c
    return results


def playback(dp, root):
    from werkzeug.serving import make_server
    password = secrets.token_urlsafe(24)+"Ac4"
    user, error = dp.auth.create_user("trial_operator", password, "admin")
    if not user:
        raise RuntimeError(error)
    server = make_server("127.0.0.1", 0, dp.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        reply = subprocess.run(["node", "evaluation/garbage/iwdd_playback.cjs", str(server.server_port),
                                str(root/"chrome")], input=password, text=True, stdout=subprocess.PIPE,
                               timeout=150, check=True)
        data = [json.loads(line) for line in reply.stdout.splitlines()]
        actual = {r["id"]: len(r["timestamps"]) for r in dp.disposal.storage().list()}
        if {r["uid"]: r["frames"] for r in data if r["width"] and r["overlay"]} != actual:
            raise ValueError("Incomplete playback")
        return data
    finally:
        server.shutdown()


def slots(dp, rows, root):
    manager = dp.camera_manager
    ids = [row["camera_id"] for row in rows]
    for row in rows:
        cfg = manager.get_pipeline(row["camera_id"]).config
        if cfg["source_type"] != "file" or cfg["source_uri"] != row["local_path"]:
            raise ValueError("Local demos only")
    if manager.get_max_analyzed_cameras() != 2:
        raise ValueError("Expected the original two-slot test configuration")
    stats = {cid: [] for cid in ids[:2]}
    previous = manager.process_frame

    def instrument(frame, ctx):
        cid = ctx["camera_id"]
        result = previous(frame, ctx=ctx)
        with dp.disposal.lock:
            h = dp.disposal.health.get(cid, {})
            stats[cid].append(dict(pts=ctx["disposal_pts"], drops=h.get("drops"),
                                   windows=h.get("action_windows"), generation=h.get("generation"),
                                   active=h.get("action_active"), blocked=h.get("action_policy_blocked"),
                                   failures=h.get("failures", 0), stale=h.get("stale", 0),
                                   error=h.get("action_error"), score=h.get("action_score")))
        return result

    manager.process_frame = instrument
    try:
        for cid in ids[:2]:
            ok, err, _ = manager.set_camera_ai(cid, True)
            if not ok:
                raise RuntimeError(err)
        denied = manager.set_camera_ai(ids[2], True)
        if denied[2] != 409 or set(manager.active_ai_camera_ids()) != set(ids[:2]):
            raise RuntimeError("Slot limit failed")
        end = time.monotonic()+100
        while time.monotonic() < end:
            if all(any(b["pts"] < a["pts"] for a, b in zip(v, v[1:])) for v in stats.values()):
                break
            time.sleep(.2)
        else:
            raise TimeoutError("No complete demo loops")
    finally:
        manager.stop_all()
        manager.process_frame = previous
    reviews = dp.disposal.storage().list()
    if not all(verify(dp.disposal.storage(), r) for r in reviews):
        raise ValueError("Missing review media")
    projected = [r for r in dp.violation_history if r["category"] == "garbage"]
    if projected:
        raise RuntimeError("Unconfirmed review leaked to gallery")
    return dict(trace=stats, denied=denied, reviews=reviews, projected=len(projected),
                playback=playback(dp, root) if reviews else [])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("test", choices=["parking", "slots"])
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    rows = json.loads(Path("videos/demo_videos/manifest.json").read_text())["clips"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        isolate(root, "review" if args.test == "slots" else "shadow")
        os.environ["CIVICGUARD_GARBAGE_DEVICE"] = "0"
        if args.test == "parking":
            from tests.demo_zones import install
            install(root)
        else:
            os.environ["CIVICGUARD_GARBAGE_PROFILE"] = "stage1"
        from backend import dashboard as dp
        if not Path(dp.disposal.path).is_relative_to(root):
            raise RuntimeError("Isolation failed")
        try:
            result = parking(dp, rows[-2:]) if args.test == "parking" else slots(dp, rows[:3], root)
            with args.out.open("x") as f:
                json.dump(result, f, indent=2)
        finally:
            dp.camera_manager.stop_all()


if __name__ == "__main__":
    main()
