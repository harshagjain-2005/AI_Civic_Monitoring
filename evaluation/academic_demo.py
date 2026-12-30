"""Isolated application replay. Run from the project root with -m evaluation.academic_demo."""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import time
import zipfile

import cv2
import numpy as np

from backend.actor_profiles import DEMO_SHA
from evaluation.garbage.replay import isolate
from training.demo_garbage.demo_data import match, sha

OUT = Path("outputs/garbage_demo/integration")
DOWNLOAD = OUT.parent / "kaggle_trained"


def verify_download():
    result = {}
    for kind in ("Results", "Resume"):
        with zipfile.ZipFile(DOWNLOAD/f"CivicGuard_Demo_{kind}.zip") as z:
            assert z.testzip() is None
            digests = (json.loads(z.read("SHA256SUMS.json")) if kind == "Results"
                       else json.loads(z.read("resume.json"))["sha256"])
            assert all(hashlib.sha256(z.read(n)).hexdigest() == h for n,h in digests.items())
            if kind == "Resume":
                result["last_epoch"] = json.loads(z.read("state.json"))["epoch"]
                continue
            report = json.loads(z.read("results.json"))
            history = list(csv.DictReader(io.StringIO(z.read("results.csv").decode("utf-8-sig"))))
            assert len(history) == report["epochs"]
            best = max(history,key=lambda r: float(r["metrics/mAP50-95(B)"]))
            assert int(best["epoch"]) == report["best_map_epoch"]
            assert sha(DOWNLOAD/"best.pt") == digests["best.pt"] == report["checkpoint_sha256"] == DEMO_SHA
            assert digests["manifest.json"] == report["input"]
            rows = json.loads(z.read("manifest.json"))["records"]
            result.update(training=report, best_row=best, observations={})
            for name,doc in (("original",json.loads(z.read("baseline.json"))["960"]),
                             ("demo",json.loads(z.read("demo_rehearsal.json")))):
                counts = {}
                for conf,scenes in doc["confidence"].items():
                    counts[conf] = {}
                    for scene,s in scenes.items():
                        hits = extra = total = 0
                        for r in rows:
                            if r["scene"] == scene and r["view"] == "full":
                                got, fp = match(r["boxes"],doc["raw_xyxy_conf_cls"][r["id"]],float(conf))
                                hits += len(got)
                                extra += fp
                                total += len(r["boxes"])
                        assert (hits,extra,total) == (s["hits"],s["unmatched_predictions"],s["targets"])
                        counts[conf][scene] = dict(hits=hits,total=total,unmatched=extra)
                result["observations"][name] = counts
    assert result["last_epoch"] == result["training"]["epochs"]
    return result, rows


def setup(root):
    root = root.resolve()
    if not root.is_relative_to(OUT.resolve()):
        raise ValueError("Use an isolated output folder")
    root.mkdir(parents=True,exist_ok=False)
    isolate(root,"review")
    registry = root/"config/cameras.json"
    config = json.loads(registry.read_bytes())
    selected = {r["camera_id"] for r in clips()}
    config["cameras"] = [r for r in config["cameras"] if r["id"] in selected]
    config["demo_streams"] = []
    registry.write_text(json.dumps(config), encoding="utf-8")
    os.environ.update(CIVICGUARD_GARBAGE_PROFILE="academic_demo", CIVICGUARD_GARBAGE_DEVICE="0")
    from backend import dashboard as dp
    assert Path(dp.disposal.path).is_relative_to(root)
    assert dp.actor_profiles.waste_info(dp.garbage_model)["active"] == "academic_demo"
    return dp


def clips():
    return [r for r in json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
            if r["category"] == "garbage_throwing"]


def verify_evidence(root):
    """Check stored hashes and decode every asset without changing review decisions."""
    import sqlite3
    assets = []
    with sqlite3.connect((root/"logs/incidents.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        for uid,role,relative,details in db.execute("SELECT incident,role,path,info FROM assets"):
            path = root/"evidence"/relative
            info = json.loads(details)
            assert sha(path) == info["sha256"], relative
            if role == "clip":
                cap = cv2.VideoCapture(str(path))
                try:
                    count = 0
                    while True:
                        ok,frame = cap.read()
                        if not ok:
                            break
                        assert frame.shape[:2] == (info["height"],info["width"])
                        count += 1
                    assert count == info["samples"] and count > 0, relative
                finally:
                    cap.release()
            else:
                image = cv2.imread(str(path))
                assert image is not None and image.shape[:2] == (info["height"],info["width"]), relative
            assets.append(dict(id=uid, role=role, path=relative, sha256=info["sha256"],
                               seconds=info.get("duration",info.get("time")), samples=info.get("samples")))
    return assets


def replay(dp, row, stride=1, offset=0):
    cid = row["camera_id"]
    path = row["local_path"]
    assert sha(path) == row["sha256"]
    g,c,error = dp._create_isolated_model_pair()
    assert not error, error
    assert dp.actor_profiles.waste_info(g)["active"] == "academic_demo"
    ctx = dict(camera_id=cid,camera_name=row["name"],garbage_tracks={},trespass_tracks={},
               nopark_tracks={},garbage_model=g,coco_model=c,disposal_source="file",disposal_file=path)
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    assert cap.isOpened() and fps > 0
    ms, notes, processed = [], [], 0
    dp.disposal.recent.clear()
    try:
        for i in range(count):
            ok,im = cap.read()
            assert ok, (cid,i)
            if i%stride != offset:
                continue
            ctx.update(disposal_frame_index=i,disposal_pts=i/fps)
            start = time.perf_counter()
            dp.process_frame(im,ctx=ctx,video_ts_sec=i/fps)
            ms.append((time.perf_counter()-start)*1000)
            processed += 1
            stream = ctx["disposal_stream"]
            for note in stream.reasoner.diagnostics:
                if note not in notes:
                    notes.append(note)
        assert not cap.read()[0]
        assert c.predictor.trackers and stream.detector.tracker
    finally:
        cap.release()
        dp.incidents.finish(ctx)
    health = dp.disposal.health[cid]
    assert health.get("configured") and not health.get("failures"),health
    fields = ("id","action","release","landed","time","actor_id","track_id","observations",
              "confidence","reason","zone_id","decision_frame","models","bbox")
    events = [{k:e[k] for k in fields} for e in dp.disposal.recent]
    print(cid, processed, "frames", [(e["action"],e["release"],e["landed"],e["time"]) for e in events],
          notes[-4:],flush=True)
    return dict(camera=cid,decoded=count,processed=processed,fps=fps,stride=stride,offset=offset,
                ms_p50_p95=np.percentile(ms,[50,95]).tolist(),notes=notes,incidents=events)


def development(dp, ids, training_rows, stride):
    """Extra smoke checks on local development footage outside this detector's groups."""
    base = Path("datasets/MIVIA-IWDD-500")
    groups = {r["group"] for r in training_rows}
    records = {r["id"]:r for r in map(json.loads,(base/"splits/train.jsonl").read_bytes().splitlines())}
    results = []
    for number in ids:
        src = records[number]
        assert src["official"] == "train" and f"iwdd-{src['group']}" not in groups
        cid = f"development-{number}"
        dp.disposal.configure(cid, {"monitored_zones":[[[0,0],[1,0],[1,1],[0,1]]]})
        row = dict(camera_id=cid, name=cid, local_path=str(base/src["path"]), sha256=src["sha256"])
        run = replay(dp,row,stride)
        run.update(group=src["group"], reference=src["event"], onset=src["onset"])
        results.append(run)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default=time.strftime("full-%Y%m%d-%H%M%S"))
    parser.add_argument("--stride",type=int,default=1)
    parser.add_argument("--development",type=int,nargs="+",help="Local IWDD development IDs only")
    args = parser.parse_args()
    if args.stride < 1:
        parser.error("Stride must be positive")
    report, rows = verify_download()
    root = OUT/args.run
    dp = setup(root)
    if args.development:
        os.environ["CIVICGUARD_EVALUATION"] = "1"
        report["replays"] = development(dp,args.development,rows,args.stride)
    else:
        report["replays"] = [replay(dp,row,args.stride) for row in clips()]
    dp.incidents.drain()
    with dp.incidents.db() as db:
        report["records"] = [dict(row) for row in db.execute(
            """SELECT id,source,category,scope,
                CASE WHEN json_extract(meta,'$.publication')='ai_demo' THEN 'ai_detected'
                     ELSE review END AS review,state FROM incidents""")]
    report["assets"] = verify_evidence(root)
    print(report["records"])
    (root/"report.json").write_text(json.dumps(report,indent=2))
    dp.camera_manager.stop_all()


if __name__ == "__main__":
    main()

