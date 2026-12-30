"""Reconcile every Stage 1 failure and reproduce the sidewalk trace in isolation."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

import cv2
import numpy as np

from evaluation.evidence_stage2 import setup
from evaluation.garbage.iwdd_dev import instrument
from garbage_monitoring.video_features import digest


def near(trace, start, end):
    frames = [f for f in trace if start <= f["t"] <= end]
    people = [[p["id"] for p in f["actors"] if p.get("label", "person") == "person"]
              for f in frames]
    tracks = [[obj["id"] for obj in f["items"] if obj.get("id") is not None] for f in frames]
    return dict(frames=len(frames), person_frames=sum(map(bool, people)),
                person_ids=sorted({i for ids in people for i in ids if i is not None}),
                raw_frames=sum(bool(f["items"]) for f in frames),
                tracked_frames=sum(map(bool, tracks)), track_ids=sorted({i for ids in tracks for i in ids}))


def cases():
    prior = json.loads(Path("evaluation/garbage/stage1_results.json").read_bytes())
    windows = json.loads(Path("outputs/stage1/analysis.json").read_bytes())["recovered"]["standard"]["cases"]
    rows = {}
    for name, case in prior["cases"].items():
        run = Path("outputs/stage1/integrated")/name
        trace = json.loads(run.with_suffix(".trace").read_bytes())
        record = json.loads(run.with_suffix(".json").read_bytes())
        w = windows[name]
        assert len(trace) == record["frames"] and case["reason"] == w["reason"]
        assert record["health"]["action_active"] and not record["health"].get("failures")
        onset = case["onset"]
        rows[name] = dict(case, windows=w["windows"], global_peak=w["peak"],
                          seconds=record["source_seconds"], sha256=record["sha256"],
                          onset_context=near(trace, onset-2, onset+2) if onset >= 0 else None,
                          extra_context=[near(trace, t-2, t+2) for t in case["releases"]
                                         if onset < 0 or abs(t-onset)>2])
    return rows


def sidewalk(out):
    dp, _ = setup(out/"fixture")
    row = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"][0]
    path = Path(row["local_path"])
    assert digest(path) == row["sha256"]
    trace, scores = [], []
    instrument(trace, Counter())
    g, c, error = dp._create_isolated_model_pair()
    assert not error
    cid = row["camera_id"]
    ctx = dict(camera_id=cid, garbage_tracks={}, trespass_tracks={}, nopark_tracks={},
               garbage_model=g, coco_model=c, disposal_source="file", disposal_file=str(path))
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    i = 0
    tiles = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % 3 == 0:
            ctx["disposal_frame_index"] = i
            dp.process_frame(frame, ctx=ctx, video_ts_sec=i/fps)
            h = dp.disposal.health[cid]
            if h["action_windows"] > len(scores):
                scores.append([i, round(i/fps, 3), h["action_score"]])
            for obj in trace[-1]["actors"] + trace[-1]["items"]:
                x, y, r, b = map(int, obj["bbox"])
                cv2.rectangle(frame, (x,y), (r,b), (30,220,90), 3)
                cv2.putText(frame, str(obj.get("id")), (x,b), 0, 1, (0,255,255), 2)
        # Evaluation crop only. Every frame is retained in chronological order.
        tile = cv2.resize(frame[25:505, :960], (208, 104), interpolation=cv2.INTER_AREA)
        cv2.putText(tile, str(i), (3, 100), 0, .42, (0,255,255), 1)
        tiles.append(tile)
        i += 1
    cap.release()
    dp.incidents.finish(ctx)
    dp.incidents.drain(60)
    dp.camera_manager.stop_all()
    assert len(tiles) == 342 and len(trace) == 114
    for j in range(0, len(tiles), 60):
        batch = tiles[j:j+60]
        batch += [np.zeros_like(tiles[0])]*(60-len(batch))
        sheet = np.vstack([np.hstack(batch[n:n+6]) for n in range(0, 60, 6)])
        assert cv2.imwrite(str(out/f"frames{j}.jpg"), sheet)
    (out/"observations.json").write_text(json.dumps(trace))
    return dict(frames=i, sha256=row["sha256"], fps=fps, windows=scores,
                health=h, action=near(trace, *row["expected_event_seconds"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out
    folder.mkdir(parents=True, exist_ok=False)
    result = cases()
    (folder/"cases.json").write_text(json.dumps(result, indent=2))
    detail = sidewalk(folder)
    (folder/"sidewalk.json").write_text(json.dumps(detail, indent=2))
    print(detail)

