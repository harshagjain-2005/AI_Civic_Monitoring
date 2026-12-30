"""Locked, single-use Stage 3 pilot. Raw footage and evidence stay in private outputs."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import psutil

from backend import zones
from evaluation.garbage.iwdd_holdout import ROOT, split, truth, source_hashes
from evaluation.garbage.replay import isolate
from garbage_monitoring.video_features import MODELS, digest

BASE = Path("outputs/stage3")
OUT = BASE/"independent"
RESERVE = BASE/"reserve"
CAVIAR = dict(Walk2="wk2gt", Browse2="br2gt", LeftBox="lbgt",
              LeftBag_PickedUp="lbpugt", Meet_WalkTogether1="mwt1gt")
ENTRY = [115,84,235,213]
# Hypothetical stationary-occupancy tests, no assertions about traffic laws.
STREET = {
    "teteg": ([[420,395,596,570]], [(0,65,500,454,"three-wheeler"),(26,65,527,495,"scooter")]),
    "kemantren": ([[335,305,480,405],[545,190,815,285]], [(0,65,409,361,"scooter")]),
    "gajahwong": ([[300,280,900,600]], [])
}
FULL = [[[0,0],[1,0],[1,1],[0,1]]]


def rectangle(b):
    x,y,r,s = b
    return [[x,y],[r,y],[r,s],[x,s]]


def inside(point, b):
    return b[0] <= point[0] <= b[2] and b[1] <= point[1] <= b[3]


def entries(xml):
    people = defaultdict(list)
    frames = ET.parse(xml).getroot().findall("frame")
    for i, f in enumerate(frames):
        assert int(f.get("number")) == i
        for obj in f.findall("objectlist/object"):
            if obj.findtext(".//role") == "leaving object":
                continue
            box = obj.find("box")
            foot = [int(box.get("xc")), int(box.get("yc"))+int(box.get("h"))/2]
            if inside(foot, ENTRY):
                people[obj.get("id")].append([i,*foot])
    rows = []
    for key, samples in people.items():
        runs = []
        for point in samples:
            if not runs or point[0] != runs[-1][-1][0]+1:
                runs.append([])
            runs[-1].append(point)
        last = None
        for run in runs:
            start, stop = run[0][0]/25, run[-1][0]/25
            if last and start-last["stop"] < 2:
                last["stop"] = stop
                last["foot"].extend(run)
            elif stop-start >= 1.2:
                last = dict(start=start, stop=stop, foot=list(run), local_id=key)
                rows.append(last)
    return rows, len(frames)


def catalog():
    cases = []
    _, reserve = split()
    assert {x["id"] for x in reserve} == {json.loads(line)["id"] for line in
        (ROOT/"splits/future_test.jsonl").read_text().splitlines()}
    for x in reserve:
        path = ROOT/x["path"]
        assert digest(path)==x["sha256"]
        label = truth(x)
        assert label["label"] in ("true","false") and label["metadata"]["video_id"]==path.name
        events = [dict(start=label["timestamp"])] if label["label"]=="true" else []
        cases.append(dict(cid=path.stem, path=path.as_posix(), group=x["group"], family="iwdd",
                          label_hash=x["label_sha256"], targets=dict(garbage=events)))
    for stem, tag in CAVIAR.items():
        path = RESERVE/"caviar"/(stem+".mpg")
        xml = path.with_name(tag+".xml")
        events, annotated = entries(xml)
        targets = dict(trespassing=events)
        if stem != "LeftBox":
            targets["garbage"] = []
        cases.append(dict(cid="lab_"+stem.lower(), path=path.as_posix(), family="caviar",
                          label_hash=digest(xml), annotated=annotated, entry=ENTRY, targets=targets))
    for site,(rects,vehicles) in STREET.items():
        path = RESERVE/"street"/("cam_id_jogja_"+site+".mp4")
        events = [dict(start=a,stop=b,foot=[x,y],kind=k) for a,b,x,y,k in vehicles]
        case = dict(cid="field_"+site, path=path.as_posix(), family="street", parking=rects,
                    targets=dict(noparking=events,garbage=[]))
        if site == "gajahwong":
            case.update(entry=rects[0])
            case["targets"]["trespassing"] = []
        cases.append(case)
    previous = {json.loads(line)["sha256"] for name in ["train","validation"] for line in
                (ROOT/f"splits/{name}.jsonl").read_text().splitlines()}
    previous.update(digest(Path(row["local_path"])) for row in
                    json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"])
    for case in cases:
        path = Path(case["path"])
        sha = digest(path)
        assert sha not in previous
        previous.add(sha)
        cap = cv2.VideoCapture(str(path))
        assert cap.isOpened()
        w,h = (int(cap.get(k)) for k in [cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT])
        fps = cap.get(cv2.CAP_PROP_FPS)
        n = 0
        while cap.grab():
            n += 1
        cap.release()
        if "annotated" in case:
            assert (w,h,fps)==(384,288,25) and abs(n-case["annotated"])<=1
        assert n>0 and fps>0
        cid = case["cid"]
        doc = zones.migrate(cid,dict(reference_width=w,reference_height=h),
                            {"monitored_zones":FULL}, "fixture")
        for kind, boxes in (("no_parking",case.get("parking",[])),
                            ("trespassing",[case["entry"]] if "entry" in case else [])):
            for i,box in enumerate(boxes,1):
                points = [[x/w,y/h] for x,y in rectangle(box)]
                doc["zones"].append(zones.new_zone(cid,kind,points,i,"fixture",True))
        case.update(width=w,height=h,fps=fps,frames=n,sha256=sha,zones=zones.persisted(doc))
    return cases


def code():
    paths = [Path(__file__), MODELS/"iwdd_stage3.pt", MODELS/"iwdd_stage1.pt",
             Path("evaluation/garbage/iwdd_holdout.py"),Path("evaluation/stage3_score.py")]
    return {**source_hashes(), **{p.name:digest(p) for p in paths}}


def freeze():
    cases = catalog()
    lock = dict(created=datetime.now(timezone.utc).isoformat(), cases=cases, hashes=code(),
        profile="stage3", mode="review", parking=1280, parking_jitter=True, stride="round(source FPS/5), min 1",
        timing="MPEG XML index/25, IWDD index/rate, street source PTS from first decoded frame",
        match="Maximum cardinality per source and category. IWDD release +/-2s. "
              "Entry confirmation within episode +/-0.2s and within 40px of closest annotated foot. "
              "Parking confirmation at least 4.5s from observed stop and within 45px of footprint. "
              "Same first zone ID. Extra matches are duplicate FPs. All other alerts FP except "
              "unscored categories. Dwell 1.2s/5s, exit grace 2s/3s. Open-set included.",
        negative="Fully negative videos by module. Separate weak cross-domain negatives from IWDD.")
    OUT.mkdir(exist_ok=True)
    if (OUT/"started").exists():
        raise FileExistsError("The Stage 3 pilot has already been consumed")
    with (OUT/"lock.json").open("x") as f:
        json.dump(lock,f,indent=1)
    print(digest(OUT/"lock.json"))


def sandbox(cases):
    root = (OUT/"sandbox").resolve()
    isolate(root,"review")
    os.environ.update(CIVICGUARD_GARBAGE_DEVICE="0", CIVICGUARD_PARKING_IMGSZ="1280",
                      CIVICGUARD_PARKING_JITTER="1",
                      CIVICGUARD_GARBAGE_PROFILE="stage3", CIVICGUARD_EVALUATION="1")
    reg = root/"config/cameras.json"
    cfg = json.loads(reg.read_bytes())
    cfg.update(cameras=[dict(id=r["cid"],name=r["cid"],source_type="file",source_uri=r["path"],
                              fps_cap=5,enabled=True) for r in cases],demo_streams=[])
    reg.write_text(json.dumps(cfg))
    (root/"config/zones_config.json").write_text(json.dumps(dict(
        version=3,cameras={r["cid"]:r["zones"] for r in cases})))
    from backend import dashboard as dp
    assert dp.incidents.path.is_relative_to(root)
    assert dp.TRESPASS_DWELL_SECONDS==1.2 and dp.NOPARK_DWELL_SECONDS==5
    for r in cases:
        cid = r["cid"]
        assert dp.disposal.policies[cid]["monitored_zones"] == FULL, cid
        assert len(dp.get_zones_for_camera(cid,r["width"],r["height"])["regions"])==len(r["zones"]["zones"])
    return dp,root


def process(dp, r):
    cid = r["cid"]
    g,c,error = dp._create_isolated_model_pair()
    assert not error, error
    ctx = dict(camera_id=cid,camera_name=cid,garbage_model=g,coco_model=c,
               garbage_tracks={},trespass_tracks={},nopark_tracks={},disposal_source="file",
               disposal_file=r["path"])
    cap = cv2.VideoCapture(r["path"])
    stride = max(1,round(r["fps"]/5))
    dp.disposal.recent.clear()
    i, prev, ms = 0,-1,[]
    proc = psutil.Process()
    detector = dp.run_person_vehicle_detection
    actors = {}

    def record(*args, **kwargs):
        persons, vehicles = detector(*args, **kwargs)
        actors.update(persons=persons, vehicles=vehicles)
        return persons, vehicles

    dp.run_person_vehicle_detection = record
    proc.cpu_percent()
    start = time.perf_counter()
    with (OUT/(cid+".tracks")).open("x") as log:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if r["family"] == "street":
                stamp = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
                if not i:
                    origin = stamp
                now = stamp-origin
            else:
                now = i/r["fps"]
            assert now>prev
            prev = now
            if i%stride==0:
                ctx["disposal_frame_index"] = i
                before = time.perf_counter()
                dp.process_frame(frame,ctx,video_ts_sec=now)
                ms.append(1000*(time.perf_counter()-before))
                tracks = {k:[[int(o["id"]),*map(int,o["bbox"])] for o in actors[k] if o["tracked"]]
                          for k in ("persons","vehicles")}
                print(json.dumps([now,tracks]),file=log)
            i += 1
    cap.release()
    dp.run_person_vehicle_detection = detector
    dp.incidents.finish(ctx)
    elapsed = time.perf_counter()-start
    assert i==r["frames"]
    health = dp.disposal.health[cid]
    assert health["action_sha256"]==dp.disposal.cfg["stage3_sha256"] and not (
        health.get("action_error") or health.get("failures")), health
    result = dict(cid=cid, frames=i, stride=stride, calls=len(ms), elapsed=elapsed,
                  source_seconds=prev+1/r["fps"], fps=len(ms)/elapsed,
                  ms=np.percentile(ms,[50,95]).tolist(),cpu=proc.cpu_percent()/psutil.cpu_count(),
                  rss_mib=proc.memory_info().rss/2**20,windows=health["action_windows"],
                  sha256=health["action_sha256"])
    (OUT/(cid+".json")).write_text(json.dumps(result,indent=2))
    print(result,flush=True)


def run(check):
    lock = json.loads((OUT/"lock.json").read_bytes())
    assert code()==lock["hashes"]
    cases = lock["cases"]
    assert all(digest(Path(r["path"]))==r["sha256"] for r in cases)
    dp,root = sandbox(cases)
    if not check:
        with (OUT/"started").open("x") as f:
            print(digest(OUT/"lock.json"),datetime.now(timezone.utc).isoformat(),file=f)
        for r in cases:
            process(dp,r)
        dp.incidents.drain(120)
    dp.camera_manager.stop_all()


if __name__=="__main__":
    command, = sys.argv[1:]
    if command=="freeze":
        freeze()
    elif command=="catalog":
        for case in catalog():
            print(case["cid"],case["frames"],{k:len(v) for k,v in case["targets"].items()})
    elif command in ("check","run"):
        run(command=="check")
    else:
        raise ValueError("Use catalog, freeze, check or run")

