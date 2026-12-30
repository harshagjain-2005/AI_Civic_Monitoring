"""Construct and lock scene fixtures independently from detector output."""
from datetime import datetime, timezone
from pathlib import Path
import json
import xml.etree.ElementTree as ET

import cv2
import numpy as np

from backend import zones
from evaluation import stage3_independent as pilot
from evaluation.garbage.iwdd_audit import matrix
from evaluation.garbage.iwdd_holdout import ROOT
from evaluation.garbage.iwdd_split import EXPOSED, PREVIOUS
from garbage_monitoring.video_features import digest

BASE=Path("outputs/advanced")
OUT=BASE/"paired"
TIMING={19,140,315,431,433}
# Observations at the curb, duration clipped to the file. Never applied to user cameras.
PARKING={
    "street_margo":([170,170,380,370],[(204,175,"car"),(217,195,"car"),
                                       (269,258,"car"),(358,360,"car")]),
    "street_terban":([200,280,1120,650],[]),
    "street_wirosaban":([420,290,1000,636],[]),
    "vid0140":([980,570,1650,860],[(1397,710,"car")]),
    "vid0431":([100,295,595,442],[(365,378,"van")])
}


def read(p):
    return json.loads(p.read_bytes())


def challenge():
    def rows(split):
        return list(map(json.loads,(ROOT/f"splits/{split}.jsonl").read_text().splitlines()))
    dev=[r for s in ("train","validation","test") for r in rows(s)]
    held=[r for r in rows("quarantine") if r["id"] in TIMING]
    assert len(held)==len(TIMING)==len({r["group"] for r in held})
    assert not TIMING & (EXPOSED|PREVIOUS)
    def thumbs(group):
        data=[]
        for r in group:
            with np.load(ROOT/"audit"/f"vid{r['id']:04}.npz",allow_pickle=False) as f:
                data.append(f["thumb"].transpose(2,0,1)[:,2:-2,3:-3])
        return np.stack(data)
    ref=thumbs(dev)
    x=matrix(thumbs(held))
    maxima=np.maximum(x@matrix(ref).T,x@matrix(ref[:,:,:,::-1]).T).reshape(len(held),-1).max(1)
    for row,peak in zip(held,maxima,strict=True):
        assert row["reasons"]==["frame_rate"] and peak<.85,(row["id"],peak)
        assert all(all(row[k]!=old[k] for k in ("sha256","group","id")) for old in dev)
        path=ROOT/row["path"]
        label=ROOT/row["official"]/"labels"/(path.stem+".json")
        assert digest(path)==row["sha256"] and digest(label)==row["label_sha256"]
        truth=json.loads(label.read_text(encoding="utf-8-sig"))
        assert truth["metadata"]["video_id"]==path.name and truth["label"] in ("true","false")
        events=[dict(start=truth["timestamp"],type=truth["metadata"]["event_type"])] if truth["label"]=="true" else []
        yield dict(cid=path.stem,path=path.as_posix(),group=row["group"],family="iwdd",
                   label_hash=digest(label),official=row["official"],correlation=float(peak),
                   targets=dict(garbage=events))


def lisbon():
    for folder in (Path("outputs/stage3/future/lisbon"),BASE/"lisbon"):
        files=read(folder/"reserve.json")["files"]
        assert len(files)==6 and all(digest(folder/item["name"])==item["sha256"] for item in files)
        for item in files:
            xml=folder/item["name"]
            if xml.suffix!=".xml":
                continue
            name=ET.parse(xml).getroot().get("name")
            path=folder/(name+".mpg")
            assert path.name in [f["name"] for f in files]
            view="cor" if name.endswith("cor") else "front"
            roi=[76,122,270,264] if view=="cor" else [172,145,328,205]
            old=pilot.ENTRY
            try:
                pilot.ENTRY=roi
                events,n=pilot.entries(xml)
            finally:
                pilot.ENTRY=old
            yield dict(cid="lis_"+xml.stem,path=path.as_posix(),entry=roi,family="caviar",
                group="lisbon_"+view,annotated=n,label_hash=digest(xml),
                targets=dict(trespassing=events,garbage=[]))


def streets():
    for site in ("margo","terban","wirosaban"):
        path=BASE/"streets"/(site+".mp4")
        case=dict(cid="street_"+site,path=path.as_posix(),family="street",group=site,
                  targets=dict(garbage=[]))
        if site=="terban":
            case.update(entry=[320,355,1030,625])
            case["targets"]["trespassing"]=[]
        yield case


def catalog():
    cases=[*challenge(),*lisbon(),*streets()]
    assert len(cases)==14
    seen={r["sha256"] for r in read(Path("outputs/stage3/independent/lock.json"))["cases"]}
    seen.update(digest(Path(v["local_path"])) for v in read(Path("videos/demo_videos/manifest.json"))["clips"])
    for case in cases:
        cid=case["cid"]
        sha=digest(Path(case["path"]))
        assert sha not in seen
        seen.add(sha)
        cap=cv2.VideoCapture(case["path"])
        w,h=map(int,(cap.get(3),cap.get(4)))
        fps=cap.get(cv2.CAP_PROP_FPS)
        times=[]
        while cap.grab():
            times.append(cap.get(cv2.CAP_PROP_POS_MSEC)/1000)
        cap.release()
        n=len(times)
        assert n>0 and fps>0
        if case["family"]=="caviar":
            assert (w,h,fps)==(384,288,25) and abs(case["annotated"]-n)<=1
            seconds=n/fps
            case["clock"]="index"
        else:
            assert np.all(np.diff(times)>0),(cid,min(np.diff(times)))
            seconds=times[-1]-times[0]+1/fps
            case.update(clock="pts",max_drift=float(np.abs(np.asarray(times)-times[0]-np.arange(n)/fps).max()))
        if cid in PARKING:
            rect,refs=PARKING[cid]
            case["parking"]=rect
            case["targets"]["noparking"]=[dict(start=0,stop=seconds,foot=[x,y],kind=k) for x,y,k in refs]
            assert all(pilot.inside([x,y],rect) for x,y,_ in refs)
        doc=zones.migrate(cid,dict(reference_width=w,reference_height=h),{"monitored_zones":pilot.FULL},"fixture")
        for kind,key in (("no_parking","parking"),("trespassing","entry")):
            if key in case:
                points=[[x/w,y/h] for x,y in pilot.rectangle(case[key])]
                doc["zones"].append(zones.new_zone(cid,kind,points,1,"fixture",True))
        case.update(width=w,height=h,fps=fps,frames=n,sha256=sha,zones=zones.persisted(doc))
        print(cid,n,round(seconds,2),round(case.get("max_drift",0),3),{k:len(v) for k,v in case["targets"].items()})
    return cases


def hashes():
    files=[Path(__file__),Path(__file__).with_name("paired.py"),Path("models/detectors/yolo26s.pt"),
           Path("evaluation/stage3_media.py"),Path("outputs/advanced/plan.md")]
    return {**pilot.code(),**{p.name:digest(p) for p in files}}


def freeze():
    cases=catalog()
    lock=dict(created=datetime.now(timezone.utc).isoformat(),hashes=hashes(),cases=cases,
        profiles=["yolov8n","yolo26s"],disposal="stage3 review",parking=1280,jitter=True,
        stride="round(fps/5), min one",clock="elapsed PTS except CAVIAR XML frame / 25",
        protocol=read(Path("outputs/stage3/independent/lock.json"))["match"],
        annotations="CAVIAR CC BY-SA, EC Funded CAVIAR project IST 2001 37540, XML visits. "
            "MIVIA first onset on five timing exclusions. Street cameras at three Yogyakarta junctions, "
            "local research only, no redistribution. Parked at first frame counts. Signal stops negative. "
            "Cross-task non-disposal clips visually screened at intervals, weak negatives only.")
    OUT.mkdir(exist_ok=False)
    (OUT/"lock.json").write_text(json.dumps(lock,indent=1))
    print(digest(OUT/"lock.json"))


if __name__=="__main__":
    import sys
    (freeze if sys.argv[1:]==["freeze"] else catalog)()
