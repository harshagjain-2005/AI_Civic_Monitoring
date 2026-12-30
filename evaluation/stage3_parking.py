"""Development ablation only. All passes retain class gates and real dwell logic."""
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np
import psutil
import torch

from .evidence_stage2 import setup


def test(dp, row, method):
    cid = row["camera_id"]
    dp.incidents.new_session(cid)
    g, c, error = dp._create_isolated_model_pair()
    assert not error, error
    ctx = dict(camera_id=cid, camera_name=row["name"], garbage_model=g, coco_model=c,
               garbage_tracks={}, trespass_tracks={}, nopark_tracks={}, disposal_source="file",
               disposal_file=row["local_path"])
    cap = cv2.VideoCapture(row["local_path"])
    fps = cap.get(cv2.CAP_PROP_FPS)
    stride = max(1, round(fps/10))
    roi = np.array(row["roi"]["no_parking_zone"], dtype=np.int32)
    x, y, w, h = cv2.boundingRect(roi)
    x0, y0 = max(0,x-w//4), max(0,y-h//2)
    detector = dp.run_person_vehicle_detection
    initial = dp._COCO_CALL_CONFIDENCE
    ids, sizes, hit, ms, events = set(), [], [], [], []
    proc = psutil.Process()
    peak = 0
    torch.cuda.reset_peak_memory_stats()

    def detect(frame, model=None, *, imgsz=None):
        region = method == "roi"
        # Probe at high resolution periodically or when the zone has no recent track.
        large = method in ("1280", "associate") or (method == "adaptive" and (
            len(sizes) % 5 == 0 or not any(hit[-2:])))
        sizes.append(1280 if large else 640)
        view = frame[y0:y+h+h//3,x0:x+w+w//4] if region else frame
        persons, vehicles = detector(view, model, imgsz=sizes[-1])
        if region:
            for obj in persons + vehicles:
                for key in ("center","ground_point","bbox"):
                    if key in obj:
                        obj[key] = tuple(v+(y0 if j%2 else x0) for j,v in enumerate(obj[key]))
        inside = [v for v in vehicles if cv2.pointPolygonTest(
            roi, tuple(map(float,v["ground_point"])), False) >= 0]
        ids.update(v["id"] for v in inside if v["tracked"])
        hit.append(len(inside))
        return persons, vehicles

    dp.run_person_vehicle_detection = detect
    if method == "associate":
        dp._COCO_CALL_CONFIDENCE = .10
    start = time.perf_counter()
    i = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if i % stride == 0:
                ctx["disposal_frame_index"] = i
                n = len(dp.violation_history)
                t = time.perf_counter()
                dp.process_frame(frame, ctx, video_ts_sec=i/fps)
                ms.append(1000*(time.perf_counter()-t))
                peak = max(peak, proc.memory_info().rss)
                for ev in dp.violation_history[n:]:
                    events.append(dict(category=ev["category"], time=i/fps))
            i += 1
    finally:
        cap.release()
        dp.run_person_vehicle_detection = detector
        dp._COCO_CALL_CONFIDENCE = initial
        dp.incidents.finish(ctx)
    seconds = time.perf_counter()-start
    assert i == int(row["final"]["nb_frames"]) and len(sizes)==len(ms)
    return dict(source=cid, method=method, frames=i, stride=stride, calls=len(ms),
                seconds=seconds, calls_per_s=len(ms)/seconds, events=events, large=sizes.count(1280),
                zone_hits=sum(bool(n) for n in hit), distinct_zone_ids=len(ids),
                ms_p50_p95=np.percentile(ms,[50,95]).tolist(), peak_rss_mib=peak/2**20,
                allocated_mib=torch.cuda.max_memory_allocated()/2**20)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    args = p.parse_args()
    dp, root = setup(args.out)
    clips = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
    with (args.out/"scores.jsonl").open("x") as log:
        for method in ("640","1280","adaptive","roi","associate"):
            for row in clips:
                if "no_parking_zone" in row["roi"]:
                    result = test(dp, row, method)
                    print(json.dumps(result), file=log, flush=True)
                    print(result, flush=True)
    dp.incidents.drain(120)
    dp.camera_manager.stop_all()

