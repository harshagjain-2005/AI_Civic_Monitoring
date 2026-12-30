"""One locked, paired evaluation. The reserve never enters replay or scoring."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from .iwdd import summarize, verify
from .iwdd_download import ROOT
from .iwdd_split import EXPOSED
from .replay import isolate, replay
from garbage_monitoring.video_features import digest, MODELS

OUT = Path("outputs/iwdd_independent")
PROFILES = ("original","hybrid","action")
LOCK = Path(__file__).with_name("iwdd_lock.json")


def source_hashes():
    sources = [*sorted(Path("garbage_monitoring").glob("*.py")),*sorted(Path("backend").glob("*.py")),
               Path("config/garbage_monitoring.yaml"),Path("models/detectors/best.pt"),
               Path("models/detectors/yolov8n.pt"),MODELS/"iwdd_action.pt",MODELS/"mc3_18-a90a0ba3.pth",
               MODELS/"yolo26n-pose.pt",LOCK,Path(__file__),
               Path(__file__).with_name("replay.py"), Path(__file__).with_name("iwdd.py")]
    return {str(p.resolve().relative_to(Path.cwd()).as_posix()):digest(p) for p in sources}


def split():
    manifests = json.loads(LOCK.read_text())["manifests"]
    data = {}
    for split in ("train","validation","test"):
        path = ROOT/"splits"/(split+".jsonl")
        if digest(path)!=manifests[split]["sha256"]:
            raise ValueError("Changed split")
        data[split] = list(map(json.loads,path.read_text().splitlines()))
    previous = data["train"]+data["validation"]
    test = data["test"]
    if len({x["group"] for x in test})!=16 or len(test)!=16:
        raise ValueError("Unexpected holdout")
    for x in test:
        if (x["id"] in EXPOSED or x["official"]!="test" or x["reasons"]
                or x["path"]!=f"test/videos/vid{x['id']:04}.mp4"
                or any(p[k]==x[k] for p in previous for k in ("id","group","sha256"))):
            raise ValueError("Possible leakage")
    # Use only existing catalog fields to reserve one static and two normal
    # daytime scenes. Keep the sole night and dynamic examples in the audit.
    reserve = []
    for event,n in [("static dumping",1),("normal",2)]:
        pool = []
        for x in test:
            meta = json.loads((ROOT/"audit"/f"vid{x['id']:04}.json").read_text())
            if meta["event"]==event and meta["time_of_day"]=="day":
                pool.append(x)
        reserve.extend(sorted(pool,key=lambda x:x["sha256"])[:n])
    if len(reserve)!=3:
        raise ValueError("Unexpected strata")
    return [x for x in test if x not in reserve],reserve


def freeze():
    selected,reserve = split()
    OUT.mkdir(parents=True,exist_ok=False)
    lock = dict(created=datetime.now(timezone.utc).isoformat(),profiles=PROFILES,
                onset_tolerance=2,matched="one prediction per video, extras count as FP",
                sampling="max(1,round(FPS/5)), all frames decoded",policy="full frame review",
                source=source_hashes(),selected=selected,reserve=reserve)
    (OUT/"lock.json").write_text(json.dumps(lock,indent=2))
    print("Locked",len(selected),"evaluation and",len(reserve),"future clips")


def locked():
    lock = json.loads((OUT/"lock.json").read_text())
    if source_hashes()!=lock["source"]:
        raise ValueError("Implementation or weights changed after freeze")
    return lock["selected"]


def truth(row):
    f = ROOT/"test"/"labels"/f"vid{row['id']:04}.json"
    if digest(f)!=row["label_sha256"]:
        raise ValueError("Label changed")
    return json.loads(f.read_text(encoding="utf-8-sig"))


def run(profile):
    rows = locked()
    out = OUT/profile
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        isolate(Path(tmp),"review")
        os.environ.update(CIVICGUARD_GARBAGE_PROFILE=profile,CIVICGUARD_GARBAGE_DEVICE="0",
                          CIVICGUARD_LOGS_DIR=str(out.resolve()))
        from backend import dashboard as dp
        from garbage_monitoring.pipeline import Stream
        from garbage_monitoring.vision import WasteDetector
        if Path(dp.disposal.path).resolve()!=out.resolve()/"disposal.sqlite3":
            raise ValueError("Wrong review database")
        cfg = dp.disposal.cfg
        if cfg["profile"]!=profile or cfg["mode"]!="review":
            raise ValueError("Configuration mismatch")
        (out/"config.json").write_text(json.dumps(cfg,indent=2))
        observe,associate,save = Stream.observe,WasteDetector.associate,dp.disposal._save
        stats = Counter()
        stamps = []
        evidence = []
        def counted(self,*args,**kwargs):
            result = associate(self,*args,**kwargs)
            stats["bytetrack_calls"] += 1
            stats["waste_proposals"] += len(result)
            stats["tracked_boxes"] += sum(x["id"] is not None for x in result)
            return result
        def traced(self,now,frame,actors,items,model):
            stamps.append(now)
            stats["multi_person_frames"] += int(sum(a["label"]=="person" for a in actors)>=2)
            yield from observe(self,now,frame,actors,items,model)
            for stage in ["carrying","released"]:
                stats[stage] += int(any(t.stage==stage for t in self.reasoner.tracks.values()))
            stats["unstable"] += int(not self.scene.stable)
        def recorded(cid,event,frames):
            item = dict(id=event["id"],frames=len(frames),stored=False)
            evidence.append(item)
            result = save(cid,event,frames)
            item["stored"] = bool(result)
            return result
        Stream.observe = traced
        WasteDetector.associate = counted
        dp.disposal._save = recorded
        try:
            for i,row in enumerate(rows):
                path = ROOT/row["path"]
                meta = json.loads((ROOT/"audit"/(path.stem+".json")).read_text())
                if digest(path)!=row["sha256"]:
                    raise ValueError("Source changed")
                stats.clear()
                stamps.clear()
                evidence.clear()
                stride = max(1,round(meta["fps"]/5))
                result = replay(dp,path,stride=stride,cid=path.stem,record_times=True)
                n = result["frames"]
                if (n!=(meta["frames"]+stride-1)//stride or len(stamps)!=n or
                        stats["bytetrack_calls"]!=n or result["sha256"]!=row["sha256"]
                        or bool(result["health"]["action_active"])!=(profile=="action")):
                    raise ValueError(f"Unexpected execution path {path.name} {stats}")
                result.update(stats=dict(stats),times=stamps,writes=evidence,
                              playable=sum(verify(dp.disposal.storage(),e) for e in result["events"]))
                (out/(path.stem+".json")).write_text(json.dumps(result,indent=1))
                print(profile,i+1,len(rows),n,"frames",flush=True)
        finally:
            dp.camera_manager.stop_all()


def archived_rows(archive):
    """Verify a pre-move freeze for scoring recorded predictions only."""
    import hashlib
    import zipfile

    lock = json.loads((OUT/"lock.json").read_text())
    current = source_hashes()
    with zipfile.ZipFile(archive) as backup:
        for name, expected in lock["source"].items():
            # The three optional weights are intentionally outside the archive.
            actual = current.get(name)
            if actual != expected:
                actual = hashlib.sha256(backup.read(name)).hexdigest()
            if actual != expected:
                raise ValueError(f"Archived source mismatch for {name}")
    return lock["selected"]


def score(archive=None):
    rows = locked() if archive is None else archived_rows(archive)
    result = {}
    stamps = {}
    for profile in PROFILES:
        folder = OUT/profile
        pairs = []
        stats = Counter()
        for x in rows:
            stem = Path(x["path"]).stem
            r = json.loads((folder/(stem+".json")).read_text())
            if stamps.setdefault(stem,r["times"])!=r["times"] or r["sha256"]!=x["sha256"]:
                raise ValueError("Unpaired inputs")
            pairs.append((truth(x),r))
            stats.update(r["stats"])
        metrics = summarize(pairs)
        total = sum(r["source_seconds"] for _,r in pairs)
        metrics.update(total_seconds=total,fp_per_hour=3600*metrics["fp"]/total,
                       attempts=sum(len(r["writes"]) for _,r in pairs),
                       stored=sum(w["stored"] for _,r in pairs for w in r["writes"]),
                       stats=dict(stats))
        by_clip = {}
        for label,r in pairs:
            counts = summarize([(label,r)])
            by_clip[Path(r["path"]).stem] = dict(
                tp=counts["tp"],fp=counts["fp"],fn=counts["fn"],
                times=[[e["release"],e["time"]] for e in r["events"]])
        result[profile] = dict(metrics=metrics,by_clip=by_clip)
        print(profile,metrics)
    (OUT/"scores.json").write_text(json.dumps(result,indent=2))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage",choices=["lock",*PROFILES,"score"])
    parser.add_argument("--source-archive",type=Path,help="Pre-move ZIP for historical scoring only")
    args = parser.parse_args()
    arg = args.stage
    if args.source_archive and arg!="score":
        parser.error("An archive cannot be used to run inference or freeze new data")
    if arg=="lock":
        freeze()
    elif arg=="score":
        score(args.source_archive)
    else:
        run(arg)
