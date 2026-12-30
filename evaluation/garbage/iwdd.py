"""Local IWDD subset replay and weak-onset scoring. No downloads or dashboard writes."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import tempfile

import cv2
import numpy as np

from .replay import isolate, replay
from .score import ratio
from .fixtures import catalog, verify_pair


def summarize(rows):
    # Each weak label describes one incident, possibly containing several releases.
    counts = Counter()
    negative = elapsed = 0.
    latency = []
    processing = []
    for truth, run in rows:
        assert truth["metadata"]["video_id"] == Path(run["path"]).name
        if truth["label"] not in ("true", "false"):
            raise ValueError("Unknown label")
        positive = truth["label"] == "true"
        onset = truth["timestamp"]
        if positive and not 0 <= onset <= run["source_seconds"]:
            raise ValueError("Invalid onset")
        events = run["events"]
        matches = [p for p in events if positive and p["camera_id"] == Path(run["path"]).stem
                   and abs(p["release"] - onset) <= 2.]
        tp = int(bool(matches))
        if tp:
            latency.append(min(e["time"] for e in matches) - onset)
        if not positive:
            negative += run["source_seconds"]
            counts["negative_alerts"] += len(events)
        counts.update(tp=tp, fp=len(events)-tp, fn=int(positive)-tp,
                      duplicates=max(0, len(matches)-1), clips=1, frames=run["frames"],
                      positives=int(positive), playable=run.get("playable", 0))
        elapsed += run["frames"]/run["fps"]
        processing.extend(run.get("frame_ms", []))
    tp, fp, fn = (counts[k] for k in ("tp","fp","fn"))
    def percentiles(a):
        return np.percentile(a, [50,95]).round(3).tolist() if a else None
    return dict(counts, precision=ratio(tp,tp+fp), recall=ratio(tp,tp+fn),
                f1=ratio(2*tp,2*tp+fp+fn), negative_seconds=round(negative,3),
                false_alarms_per_negative_hour=ratio(3600*counts["negative_alerts"],negative),
                duplicate_rate=ratio(counts["duplicates"],tp+fp),
                evidence_rate=ratio(counts["playable"],tp+fp),
                onset_to_review_p50_p95_s=percentiles(latency),
                frame_p50_p95_ms=percentiles(processing),
                fps=round(counts["frames"]/elapsed,2),
                peak_rss_mb=max(r["peak_rss_mb"] for _,r in rows),
                gpu_sample_peak_mib=max((r["gpu_mean_percent_peak_mib"] or [None,0])[1] for _,r in rows))


def verify(repo, event):
    row = repo.list(event["id"])[0]
    for i in range(len(row["timestamps"])):
        raw = repo.frame(row["id"], i)
        if not raw or cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR) is None:
            return False
    return len(row["timestamps"]) >= 3 and row["status"] == "pending"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("ids", nargs="+", help="Numeric IDs, or demo for the separate local example")
    p.add_argument("--profile", choices=["original","tracking","hybrid","taco"], default="original")
    p.add_argument("--device", default="0")
    p.add_argument("--stride",type=int,default=2)
    p.add_argument("--keep-evidence",action="store_true")
    p.add_argument("--trace",action="store_true",help="Save validation detections for tracker diagnostics")
    args = p.parse_args()
    fixtures = catalog()
    selected = [fixtures[f"vid{int(n):04d}.mp4"] for n in args.ids if n != "demo"]
    if len({c["split"] for c in selected})>1:
        p.error("Run validation and holdout separately")
    if args.trace and any(c["split"]!="validation" for c in selected):
        p.error("Calibration traces are for validation only")
    for c in selected:
        verify_pair(args.root,c)
    args.out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        isolate(Path(tmp), "review")
        os.environ["CIVICGUARD_GARBAGE_DEVICE"] = args.device
        os.environ["CIVICGUARD_GARBAGE_PROFILE"] = "tracking" if args.profile == "taco" else args.profile
        if args.keep_evidence:
            os.environ["CIVICGUARD_LOGS_DIR"] = str(args.out.resolve())
        if args.profile == "taco":
            from garbage_monitoring.weights import checkpoint
            checkpoint("taco")
        from backend import dashboard as dp
        if args.trace:
            from garbage_monitoring.pipeline import Stream
            original = Stream.observe
            def capture(stream, now, frame, actors, items, model):
                trace.append([now,actors,items])
                yield from original(stream, now, frame, actors, items, model)
            Stream.observe = capture
        if args.profile == "taco":
            from ultralytics import YOLO
            factory = dp._create_isolated_model_pair
            dp.disposal.cfg["waste_model"] = "TACO YOLO11s 6ee8e6fd"
            dp.disposal.config_hash = hashlib.sha256(json.dumps(dp.disposal.cfg,sort_keys=True).encode()).hexdigest()
            def alternative():
                _, coco, error = factory()
                return YOLO(str(checkpoint("taco"))), coco, error
            dp._create_isolated_model_pair = alternative
        results = []
        hashes = set()
        (args.out/"config.json").write_text(json.dumps(dp.disposal.cfg,indent=2))
        for name in args.ids:
            demo = name == "demo"
            path = Path("videos/garbage_throwing.mp4") if demo else args.root/f"vid{int(name):04d}.mp4"
            if path.stem in hashes:
                raise ValueError("Duplicate ID")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in hashes:
                raise ValueError("Duplicate footage")
            hashes.update([digest,path.stem])
            trace = []
            run = replay(dp,path,stride=args.stride,cid=path.stem,record_times=True)
            if args.trace:
                (args.out/(path.stem+".trace")).write_text(json.dumps(trace))
            if run["sha256"] != digest:
                raise ValueError("Source changed")
            run["playable"] = sum(verify(dp.disposal.storage(),e) for e in run["events"])
            (args.out/(path.stem+".json")).write_text(json.dumps(run,indent=2))
            print(path.stem, run["fps"], [(e["action"],e["release"]) for e in run["events"]],flush=True)
            if not demo:
                results.append((json.loads(path.with_suffix(".json").read_text()),run))
        if results:
            summary = json.dumps(summarize(results),indent=2)
            (args.out/"summary.json").write_text(summary)
            print(summary)
        dp.camera_manager.stop_all()


if __name__ == "__main__":
    main()
