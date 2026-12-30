"""Follow accepted motion proposals to expiry, evidence or EOF on development clips."""
import argparse
import json
from pathlib import Path

import cv2
from garbage_monitoring.deposits import Deposits
from garbage_monitoring.vision import Scene
from .iwdd_dev import load_dev
from .iwdd_download import ROOT


def follow(path,run,trace,cfg):
    cap = cv2.VideoCapture(str(path))
    size = tuple(int(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT))
    scene = Scene()
    motion = Deposits(cfg,{"monitored_zones":[[[0,0],[1,0],[1,1],[0,1]]]},size)
    timeline = []
    active = {}
    initial = 0
    try:
        for j,f in enumerate(trace):
            if j:
                for _ in range(run["stride"]-1):
                    if not cap.grab():
                        raise ValueError("Short source")
            ok,frame = cap.read()
            if not ok:
                raise ValueError("Missing frame")
            now = f["t"]
            warm = now-initial>=cfg["background_warmup_seconds"]
            regions = scene.update(frame,f["actors"],now,warm,cfg["minimum_persistence_seconds"])
            old = list(motion.pending)
            if scene.stable:
                events = list(motion.step(now,scene.last,f["actors"],regions))
            else:
                motion.reset()
                initial = now
                events = []
            new = [p for p in motion.pending if id(p) not in active]
            if len(new)!=f["gates"].get("accepted",0) or bool(scene.stable)!=f["stable"]:
                raise ValueError(f"Motion replay diverged at {path.stem} sample {j}")
            for p in new:
                row = dict(clip=path.stem,proposal=now,onset=p.onset,settled=p.settled,
                           earliest=max(p.settled+cfg["retrieval_grace_seconds"],
                                        p.onset+cfg["post_event_seconds"]),
                           last_sample=trace[-1]["t"],box=p.box,status="pending_at_eof")
                active[id(p)] = row
                timeline.append(row)
            for p in old:
                if any(obj is p for obj in motion.pending):
                    continue
                row = active.pop(id(p))
                row["closed"] = now
                if not scene.stable:
                    row["status"] = "scene_reset"
                elif any(e["release"]==p.onset and tuple(e["bbox"])==p.box for e in events):
                    if p.onset<initial+cfg["background_warmup_seconds"]:
                        row["status"] = "warmup_veto"
                    elif any(e["release"]==p.onset and tuple(e["bbox"])==p.box for e in run["events"]):
                        row["status"] = "review"
                    else:
                        row["status"] = "filtered_after_motion"
                elif now-p.onset>cfg["candidate_expiry_seconds"]:
                    row["status"] = "expired"
                elif p.missing_since is not None:
                    row.update(status="occupied_or_change_lost",missing_since=p.missing_since)
                else:
                    raise ValueError("Unexplained candidate removal")
    finally:
        cap.release()
    return timeline


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    out = p.parse_args().out
    cfg = json.loads((out/"config.json").read_text())
    if cfg["profile"]!="hybrid":
        p.error("Expected hybrid run")
    candidates = []
    for row in load_dev():
        path = ROOT/row["path"]
        trace = json.loads((out/(path.stem+".trace")).read_text())
        if any(f["gates"].get("accepted") for f in trace):
            run = json.loads((out/(path.stem+".json")).read_text())
            candidates.extend(follow(path,run,trace,cfg))
    print(json.dumps(candidates,indent=2))
    (out/"candidates.json").write_text(json.dumps(candidates,indent=2))


if __name__=="__main__":
    main()
