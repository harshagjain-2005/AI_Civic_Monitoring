"""Score the exposed Stage 3 pilot. No access to a new paired test."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
from math import dist
from pathlib import Path
from types import SimpleNamespace
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
from evaluation.garbage.replay import isolate
from evaluation.stage3_independent import CAVIAR, RESERVE
from evaluation.stage3_score import assign
from .actors import OLD, OUT


def read(p):
    return json.loads(p.read_bytes())


@lru_cache
def truth(cid):
    key, = [tag for k,tag in CAVIAR.items() if cid=="lab_"+k.lower()]
    frames = defaultdict(list)
    for frame in ET.parse(RESERVE/"caviar"/(key+".xml")).getroot().findall("frame"):
        for obj in frame.findall("objectlist/object"):
            if obj.findtext(".//role")=="leaving object":
                continue
            x,y,w,h = [int(obj.find("box").get(i)) for i in ("xc","yc","w","h")]
            frames[int(frame.get("number"))].append([x-w/2,y-h/2,x+w/2,y+h/2])
    return frames


def iou(a,b):
    x,y,u,v = a
    p,q,r,s = b
    i = max(0,min(u,r)-max(x,p))*max(0,min(v,s)-max(y,q))
    return i/max(1,(u-x)*(v-y)+(r-p)*(s-q)-i)


def match_boxes(gt, detections):
    unused = set(range(len(gt)))
    found = 0
    for box in sorted(detections,key=lambda x:-x[4]):
        overlap, i = max(((iou(box[:4],gt[i]),i) for i in unused),default=(0,None))
        if overlap>=.5:
            found += 1
            unused.remove(i)
    return Counter(box_hits=found, box_extras=len(detections)-found, box_missed=len(gt)-found)


def original(b,rotated):
    x,y,u,v,*rest = b
    return [y,288-u,v,288-x,*rest] if rotated else list(b)


def replay(dp, case, rows, name, gate, floor, street):
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.byte_tracker import BYTETracker
    track = BYTETracker(SimpleNamespace(track_buffer=30,match_thresh=.8,fuse_score=True,
                                         track_high_thresh=.25,track_low_thresh=.10,new_track_thresh=.25))
    cid = case["cid"]
    cat = "noparking" if street else "trespassing"
    targets = case["targets"][cat]
    rects = case["parking"] if street else [case["entry"]]
    shape = (case["height"],case["width"])
    rotated = name=="v8rotated"
    if rotated:
        shape = shape[::-1]
    predictions = []
    state,dedup = {},{}
    total = Counter()
    grace = 3. if street else 2.
    for idx,t,boxes in rows:
        support = [b for b in boxes if b[4]>=floor]
        values = Boxes(np.array(support,dtype=np.float32).reshape(-1,6), shape)
        if not street:
            total.update(match_boxes(truth(cid)[idx],
                [original(b,rotated) for b in support if b[4]>=gate and int(b[5])==0]))
        tracks = track.update(values)
        visible = {int(r[4]) for r in tracks if r[5]>=gate}
        seen, inside_list = set(), []
        for n,(x,y,a,b) in enumerate(rects):
            poly = np.int32([[x,y],[a,y],[a,b],[x,b]])
            for row in tracks:
                x1,y1,x2,y2,tid,conf,cls,_ = original(row,rotated)
                if conf<gate or int(cls) not in ((2,3,5,7) if street else (0,)):
                    continue
                box = tuple(map(int,(x1,y1,x2,y2)))
                foot = ((box[0]+box[2])//2, box[3])
                key = (n,int(tid))
                seen.add(key)
                inside = dp.point_in_zone_with_hysteresis(foot,poly,state.get(key,{}).get("frames_inside",0)>0)
                if inside:
                    inside_list.append(dict(ground_point=foot,bbox=box,id=key[1]))
                event, entry = dp.update_zone_track(state,key,inside,float(conf),None,
                    reference_point=foot if street else None,require_stationary=street,now_ts=t,
                    dwell_seconds=5 if street else 1.2,grace_seconds=grace,bbox=box)
                if event and not dp.is_spatially_deduped(dedup,cat,box,foot,t,key[1],visible):
                    dp.record_spatial_verified(dedup,cat,box,foot,key[1],t)
                    predictions.append(dict(confirmed=t,meta=dict(bbox=box,zone_id=n)))
        dp.decay_missing_tracks(state,seen,t,grace)
        dp.refresh_spatial_dedup(dedup,cat,inside_list,t,grace)
    pairs, dup = assign(cat,targets,predictions,0)
    total.update(tp=len(pairs),fp=len(predictions)-len(pairs),fn=len(targets)-len(pairs),duplicates=dup)
    return total, predictions


def calculate(dp,path):
    data = read(path)
    name = data["stats"]["name"]
    street = path.name.startswith("roads_")
    cases = {r["cid"]:r for r in read(OLD/"lock.json")["cases"]}
    results=[]
    for gate,floor in [(.55,.55),(.55,.10),(.35,.10)]:
        counts = Counter()
        events = {}
        for cid,rows in data["rows"].items():
            summary,events[cid] = replay(dp,cases[cid],rows,name,gate,floor,street)
            counts.update(summary)
        hits = counts["box_hits"]
        results.append(dict(data["stats"],gate=gate,association_floor=floor,**counts,
            box_precision=hits/max(1,hits+counts["box_extras"]) if not street else None,
            box_recall=hits/max(1,hits+counts["box_missed"]) if not street else None,
            event_f1=2*counts["tp"]/max(1,2*counts["tp"]+counts["fp"]+counts["fn"]),
            predictions=events))
    return results


def failures():
    old = read(Path("evaluation/stage3_final_results.json"))
    data = {}
    for cid,r in old["development"]["cases"].items():
        row=r["stage3"]
        if row["fn"] or row["fp"]:
            reason = ("normal false alert" if r["subtype"]=="normal" else
                      "off-time trigger" if row["events"] else "no eligible window"
                      if not r["windows"] else "no crossing")
            data[cid]=dict(reason=reason,subtype=r["subtype"],onset=r["onset"],peak=row["peak"],
                           fp=row["fp"],fn=row["fn"],context=r["onset_context"],events=row["events"])
    for r in old["pilot"]["rows"]:
        if r["category"]=="garbage":
            continue
        matched = {p["matched"] for p in r["predictions"]}
        for n,stats in enumerate(r["tracks"]):
            if n in matched:
                continue
            if r["category"]=="noparking":
                reason = "outside class vocabulary" if n==0 else "no nearby track"
            else:
                reason = ("no nearby track" if not stats["observed"] else
                          "insufficient observations" if stats["observed"]<3 else
                          "fragmented support" if stats["distinct"]>1 else "interrupted support")
            data[r["cid"]+"_"+str(n)]=dict(reason=reason,fp=0,fn=1,**stats)
        for p in r["predictions"]:
            if p["matched"] is None:
                data[r["cid"]+"_extra"]=dict(reason="traffic wait",fp=1,fn=0,decision=p["confirmed"])
    return dict(cases=data,counts=Counter(v["reason"] for v in data.values()))


if __name__=="__main__":
    import sys
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        isolate(Path(tmp),"shadow")
        from backend import dashboard
        dashboard.PARKING_JITTER=True
        output = dict(failures=failures())
        for path in sorted((OUT/"actors").glob("*.json")):
            result = calculate(dashboard,path)
            output[path.stem]=result
            print(path.stem, [(v["tp"],v["fp"],v["fn"],round(v["box_recall"] or 0,3)) for v in result])
        dashboard.camera_manager.stop_all()
        with (OUT/sys.argv[1]).open("x") as f:
            json.dump(output,f,indent=2)

