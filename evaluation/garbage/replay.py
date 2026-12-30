"""Isolated clean CCTV replay. Unannotated clips produce counts, never accuracy."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import cv2
import numpy as np
import psutil


def isolate(root, mode):
    for k in list(os.environ):
        if k.startswith("CIVICGUARD_"):
            del os.environ[k]
    os.environ.update(CIVICGUARD_SECRET_KEY=os.urandom(32).hex(), YOLO_OFFLINE="true",
                      YOLO_AUTOINSTALL="false", YOLO_CONFIG_DIR=str(root), CIVICGUARD_GARBAGE_MODE=mode)
    for env, file in dict(ZONES_CONFIG="config/zones_config.json",CAMERAS_CONFIG="config/cameras.json",
                         AUTH_DB="users.db",AUTH_LOG="auth.log",EVIDENCE_DIR="evidence",
                         LOGS_DIR="logs",HISTORY_FILE="logs/history.json",ALERTS_FILE="logs/alerts.txt").items():
        path = root/file
        path.parent.mkdir(parents=True, exist_ok=True)
        if env.endswith("CONFIG"):
            shutil.copyfile(file, path)
        os.environ["CIVICGUARD_"+env] = str(path)


def replay(dp, path, limit=0, stride=1, cid="replay", policy=None, record_times=False):
    if stride < 1:
        raise ValueError("Expected positive stride")
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened() or fps <= 0:
        raise ValueError(f"Missing media or invalid rate {path}")
    g,c,error = dp._create_isolated_model_pair()
    if error:
        raise RuntimeError(error)
    ctx = dict(camera_id=cid, garbage_tracks={},trespass_tracks={},nopark_tracks={},garbage_model=g,coco_model=c,
               disposal_source="file", disposal_file=path.name)
    dp.disposal.configure(cid, policy if policy is not None else {"monitored_zones":[[[0,0],[1,0],[1,1],[0,1]]]})
    dp.disposal.recent.clear()
    dp.disposal.health.clear()
    legacy_boxes = {}
    previous = dp.create_verified_event
    def record(*a, **kw):
        row = previous(*a, **kw)
        if row["category"] == "garbage":
            legacy_boxes[row["id"]] = list(kw["bbox"])
        return row
    dp.create_verified_event = record
    start_at = len(dp.violation_history)
    proc = psutil.Process()
    proc.cpu_percent()
    gpu = None
    metrics = []
    if dp.disposal.cfg["device"] != "cpu":
        import pynvml as nv
        nv.nvmlInit()
        gpu = nv.nvmlDeviceGetHandleByIndex(0)
    start = time.perf_counter()
    i, ms, peak, events, seen = 0, [], 0, [], set()
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if (i-1)%stride:
            continue
        h,w = frame.shape[:2]
        ctx["zones"] = dp.get_zones_for_camera(None,w,h)
        t = time.perf_counter()
        ctx["disposal_frame_index"] = i-1
        dp.process_frame(frame,ctx,video_ts_sec=(i-1)/fps)
        if dp.disposal.health.get(cid,{}).get("failures"):
            raise RuntimeError(dp.disposal.health[cid])
        ms.append(1000*(time.perf_counter()-t))
        while dp.disposal.recent:
            events.append(dp.disposal.recent.popleft())
        for row in dp.violation_history[start_at:]:
            if row["category"]=="garbage" and row["id"] not in seen:
                seen.add(row["id"])
                events.append(dict(camera_id=cid, action="disposal", time=(i-1)/fps, track_id=row["track_id"], bbox=legacy_boxes[row["id"]]))
        if gpu is not None and len(ms)%10 == 0:
            metrics.append((nv.nvmlDeviceGetUtilizationRates(gpu).gpu,
                            nv.nvmlDeviceGetMemoryInfo(gpu).used/2**20))
        peak = max(peak, proc.memory_info().rss)
        if limit and len(ms)>=limit:
            break
    dp.create_verified_event = previous
    expected = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    if hasattr(dp, "incidents"):
        dp.incidents.finish(ctx)
    if not limit and expected > 0 and abs(expected-i) > 1:
        raise ValueError(f"Decoded {i} of {expected} frames")
    seconds = time.perf_counter()-start
    if gpu is not None:
        nv.nvmlShutdown()
    if not ms:
        raise ValueError("No frames")
    row = dp.disposal.health.get(cid,{})
    if row.get("failures"):
        raise RuntimeError(row)
    return dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),mode=dp.disposal.mode,
                frames=len(ms),stride=stride,source_seconds=i/fps,fps=round(len(ms)/seconds,2),
                **({"frame_ms":[round(t,3) for t in ms]} if record_times else {}),
                ms_p50_p95=np.percentile(ms,[50,95]).round(2).tolist(), max_frame_ms=round(max(ms),2),
                peak_rss_mb=round(peak/2**20,1),cpu_percent=round(proc.cpu_percent()/psutil.cpu_count(),1),
                gpu_mean_percent_peak_mib=[round(float(np.mean([a for a,b in metrics])),1),round(max(b for a,b in metrics))] if metrics else None,
                events=events, health=row, history=dict(Counter(r["category"] for r in dp.violation_history[start_at:])))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["legacy","shadow","review"], default="shadow")
    p.add_argument("--stride",type=int,default=1)
    p.add_argument("--limit",type=int,default=0)
    p.add_argument("--device",default="cpu")
    p.add_argument("--policy",type=Path)
    p.add_argument("--output",type=Path,help="New result folder, one JSON per video")
    p.add_argument("paths",nargs="*",type=Path)
    args = p.parse_args()
    if args.output:
        args.output.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        isolate(Path(folder), args.mode)
        os.environ["CIVICGUARD_GARBAGE_DEVICE"] = args.device
        from backend import dashboard as dp
        if args.device != "cpu":
            import torch
            torch.cuda.reset_peak_memory_stats()
        paths = args.paths or sorted(Path("evaluation/baseline/clips").glob("*_baseline.mp4"))
        for path in paths:
            result = replay(dp,path,args.limit,args.stride,path.stem,
                            json.loads(args.policy.read_text()) if args.policy else None)
            if args.device != "cpu":
                result["peak_reserved_mb"] = torch.cuda.max_memory_reserved()/2**20
            if args.output:
                with (args.output/(path.stem+".json")).open("x",encoding="utf8") as file:
                    json.dump(result,file,indent=2)
            print(json.dumps(result),flush=True)
        dp.camera_manager.stop_all()
