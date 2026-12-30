"""Isolated six-clip paired storage benchmark. Never write production stores."""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

import cv2
import numpy as np
import psutil
import pynvml as nv

from evaluation.garbage.replay import isolate
from tests.demo_zones import install


def setup(path, fresh=True):
    path = path.resolve()
    if not path.is_relative_to(Path("outputs").resolve()) or path == Path("outputs").resolve():
        raise ValueError("Use a new child of outputs/")
    if fresh:
        path.mkdir(parents=True, exist_ok=False)
    elif not (path/"benchmark.json").is_file():
        raise ValueError("Expected an existing benchmark")
    root = path/"sandbox"
    isolate(root, "review")
    install(root)
    reg = root/"config/cameras.json"
    cfg = json.loads(reg.read_bytes())
    cfg["cameras"] = [c for c in cfg["cameras"] if c["source_type"] == "file" and
                      c["source_uri"].startswith("videos/demo_videos/")]
    cfg["demo_streams"] = []
    assert len(cfg["cameras"]) == 6
    reg.write_text(json.dumps(cfg))
    profile = os.environ.get("EVALUATION_PROFILE", "stage1")
    if profile not in ("stage1", "stage3"):
        raise ValueError("Unsupported replay profile")
    os.environ.update(CIVICGUARD_GARBAGE_PROFILE=profile, CIVICGUARD_GARBAGE_DEVICE="0",
                      CIVICGUARD_EVIDENCE_CRF=os.environ.get("EVALUATION_CRF", "21"),
                      CIVICGUARD_PARKING_JITTER=os.environ.get("EVALUATION_JITTER", "0"),
                      CIVICGUARD_PARKING_IMGSZ="1280", CIVICGUARD_EVALUATION="1")
    from backend import dashboard as dp
    assert Path(dp.disposal.path).is_relative_to(root)
    return dp, root


def benchmark(path, passes, profiler=None):
    dp, root = setup(path)
    if profiler:
        profiler.install(dp)
    rows = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
    nv.nvmlInit()
    gpu = nv.nvmlDeviceGetHandleByIndex(0)
    proc = psutil.Process()
    reports, calls, usage, rss, memory = [], [], [], [], []
    original = dp.create_verified_event

    def count(*args, **kwargs):
        calls.append((kwargs.get("camera_id"), kwargs["category"]))
        return original(*args, **kwargs)

    dp.create_verified_event = count
    proc.cpu_percent()
    start = time.perf_counter()
    for row in rows:
        cid = row["camera_id"]
        pipe = dp.camera_manager.get_pipeline(cid)
        assert pipe.config["source_uri"] == row["local_path"]
        g, c, error = dp._create_isolated_model_pair()
        assert not error, error
        ctx = dict(camera_id=cid, camera_name=row["name"], garbage_tracks={}, trespass_tracks={},
                   nopark_tracks={}, garbage_model=g, coco_model=c, disposal_source="file",
                   disposal_file=row["local_path"])
        for turn in range(passes):
            if turn:
                for k in ("garbage_tracks", "trespass_tracks", "nopark_tracks", "recent_verified"):
                    ctx[k] = {}
                ctx["disposal_epoch"] = turn
                for tr in c.predictor.trackers:
                    tr.reset()
            cap = cv2.VideoCapture(row["local_path"])
            fps = cap.get(cv2.CAP_PROP_FPS)
            stride = max(1, round(fps/10))
            i, ms, reviews, decode = 0, [], [], []
            prior = len(dp.violation_history)
            emitted = len(calls)
            t0 = time.perf_counter()
            while True:
                read_start = time.perf_counter()
                ok, frame = cap.read()
                if not ok:
                    break
                decode.append((time.perf_counter()-read_start)*1000)
                if i % stride == 0:
                    ctx["disposal_frame_index"] = i
                    t = time.perf_counter()
                    dp.process_frame(frame, ctx=ctx, video_ts_sec=i/fps)
                    ms.append((time.perf_counter()-t)*1000)
                    while dp.disposal.recent:
                        e = dp.disposal.recent.popleft()
                        reviews.append(dict(cid=e["camera_id"], time=e["time"], id=e["id"]))
                    rss.append(proc.memory_info().rss/2**20)
                    if len(ms) % 10 == 0:
                        usage.append(nv.nvmlDeviceGetUtilizationRates(gpu).gpu)
                        memory.append(nv.nvmlDeviceGetMemoryInfo(gpu).used/2**20)
                i += 1
            cap.release()
            assert i == int(row["final"]["nb_frames"])
            health = dp.disposal.health[cid]
            assert not health.get("failures") and not health.get("action_error") and c.predictor.trackers
            if hasattr(dp, "incidents"):
                dp.incidents.finish(ctx)
            alerts = dp.violation_history[prior:]
            reports.append(dict(source=cid, turn=turn, frames=i, calls=len(ms), stride=stride,
                                elapsed=time.perf_counter()-t0, ms=np.percentile(ms, [50,95]).tolist(),
                                windows=health.get("action_windows"), emitted=calls[emitted:],
                                decode_ms=np.percentile(decode, [50,95]).tolist(), decode_total_ms=sum(decode),
                                alerts=[[e["camera_id"], e["category"]] for e in alerts], reviews=reviews))
            print(reports[-1], flush=True)
        del ctx, c, g
    if hasattr(dp, "incidents"):
        dp.incidents.drain(120)
    elapsed = time.perf_counter()-start
    cpu = proc.cpu_percent()/psutil.cpu_count()
    replay = sum(r["elapsed"] for r in reports)
    count = sum(r["calls"] for r in reports)
    history = dp.load_history()
    review = dp.disposal.storage().list()
    from evaluation.garbage.iwdd import verify
    result = dict(runs=reports, elapsed=elapsed, fps=count/replay, wall_fps=count/elapsed,
                  profile=dp.disposal.cfg["profile"], crf=os.environ["CIVICGUARD_EVIDENCE_CRF"],
                  cpu=cpu, gpu=statistics.mean(usage), gpu_mib=max(memory), rss_mib=max(rss),
                  history=len(history), snapshots=sum(cv2.imread(e["evidence"]) is not None for e in history if e.get("evidence")),
                  reviews=len(review), sequences=sum(verify(dp.disposal.storage(), e) for e in review),
                  sequence_frames=[len(e["timestamps"]) for e in review],
                  bytes=sum(p.stat().st_size for name in ("logs","evidence") for p in (root/name).rglob("*") if p.is_file()))
    (path/"benchmark.json").write_text(json.dumps(result, indent=2))
    print({k:v for k,v in result.items() if k!="runs"})
    dp.camera_manager.stop_all()
    if profiler:
        profiler.report(path,dp)
    nv.nvmlShutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--passes", type=int, default=2)
    opts = parser.parse_args()
    benchmark(opts.path, opts.passes)
