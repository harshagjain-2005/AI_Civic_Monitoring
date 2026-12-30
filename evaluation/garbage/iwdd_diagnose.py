"""Decompose development misses without changing any detector decisions."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from .iwdd import summarize
from .iwdd_dev import LOCK, load_dev
from .iwdd_download import ROOT
from .iwdd_split import eligible


def iou(a,b):
    def area(box):
        l,t,r,s = box
        return max(0,r-l)*max(0,s-t)
    overlap = area([max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3])])
    return overlap/max(1,area(a)+area(b)-overlap)


def localize(samples,trace,meta,cfg):
    measures = []
    for j,label,*box in samples:
        if not (0<=box[0]<box[2]<=320 and 0<=box[1]<box[3]<=180):
            raise ValueError("Invalid probe")
        target = [z*k for z,k in zip(box,[meta["width"]/320,meta["height"]/180]*2)]
        raw = trace[j]["items"]
        hits = [x for x in raw if iou(target,x["bbox"])>=.3]
        measures.append(dict(index=j,t=trace[j]["t"],description=label,
                             best_iou=round(max((iou(target,x["bbox"]) for x in raw),default=0),4),
                             raw=bool(hits),high=any(x["confidence"]>=cfg["high_threshold"] for x in hits),
                             tracked=any(x["id"] is not None for x in hits),
                             matches=[[x["label"],round(x["confidence"],4),x["id"]] for x in hits]))
    return measures


def gates(frames):
    counts = Counter()
    for frame in frames:
        counts.update(frame["gates"])
    return dict(counts)


def analyze(meta,trace,cfg):
    positive = meta["onset"]>=0
    frames = [x for x in trace if not positive or abs(x["t"]-meta["onset"])<=2]
    candidates = defaultdict(list)
    raw = high = person = actor = tracked = False
    for frame in frames:
        for a in frame["actors"]:
            if a.get("tracked",True) and a.get("id") is not None:
                actor = True
                person |= a["label"]=="person"
        for x in frame["items"]:
            raw = True
            if x["confidence"]>=cfg["high_threshold"]:
                high = True
                if x["id"] is not None:
                    tracked = True
                    candidates[x["id"],x["label"]].append(frame["t"])
    # Loose necessary support only. Identity can refer to an unrelated item.
    support = any(len(ts)>=3 and ts[-1]-ts[0]>=.4-1e-6 for ts in candidates.values())
    stages = {v for f in frames for v in f["stages"].values()}
    room = eligible(meta,cfg["background_warmup_seconds"],cfg["post_event_seconds"],trace[-1]["t"])
    return dict(timing_possible=room if positive else None,actor=actor,person=person,raw=raw,
                high=high,tracked=tracked,support=support,carrying="carrying" in stages,
                released="released" in stages,unstable=any(not x["stable"] for x in frames),
                any_carry=any("carrying" in x["stages"].values() for x in trace),
                any_release=any("released" in x["stages"].values() for x in trace),
                any_proposal=any(x["gates"] for x in trace),
                gate_accept=any(x["gates"].get("accepted") for x in trace),
                pending=any(x["pending"] for x in trace))


def aggregate(rows):
    fields = Counter()
    stops = Counter()
    notes = Counter()
    probes = Counter()
    for row in rows:
        fields.update({k:int(v) for k,v in row["diagnostics"].items() if v is not None})
        stops.update(row["gates"])
        notes.update(row["notes"])
        samples = row["samples"]
        if samples:
            probes["clips"] += 1
            probes["frames"] += len(samples)
            for key in ("raw","high","tracked"):
                probes[key+"_frames"] += sum(x[key] for x in samples)
                probes[key+"_clips"] += int(any(x[key] for x in samples))
            probes["iou_0.1_frames"] += sum(x["best_iou"]>=.1 for x in samples)
    return dict(clips=len(rows),flags=dict(fields),proposal_counts=dict(stops),notes=dict(notes),
                probes=dict(probes),tp=sum(x["tp"] for x in rows),fp=sum(x["fp"] for x in rows))


def diagnose(out):
    dev = load_dev()
    cfg = json.loads((out/"config.json").read_text())
    samples = defaultdict(list)
    probes = Path(__file__).with_name("iwdd_probes.json")
    for i,*sample in json.loads(probes.read_text(encoding="utf-8-sig"))["samples"]:
        if not any(x["id"]==i and x["onset"]>=0 for x in dev):
            raise ValueError("Probe outside development positives")
        samples[i].append(sample)
    rows,results = [],[]
    for x in dev:
        stem = Path(x["path"]).stem
        meta = json.loads((ROOT/"audit"/(stem+".json")).read_text())
        truth = json.loads((ROOT/x["label"]).read_text())
        trace = json.loads((out/(stem+".trace")).read_text())
        run = json.loads((out/(stem+".json")).read_text())
        if run["sha256"]!=x["sha256"] or len(trace)!=run["frames"]:
            raise ValueError("Mismatched result")
        results.append((truth,run))
        counts = summarize(results[-1:])
        rows.append(dict(id=x["id"],event=x["event"],day=x["day"],tp=counts["tp"],fp=counts["fp"],
                         diagnostics=analyze(meta,trace,cfg),gates=gates(trace),
                         notes=dict(Counter(k for f in trace for k in f["notes"])),
                         samples=localize(samples[x["id"]],trace,meta,cfg)))
    summary = summarize(results)
    if summary!=json.loads((out/"summary.json").read_text()):
        raise ValueError("Scoring mismatch")
    pos = [x for x in rows if x["event"]!="normal"]
    parts = dict(positive=pos,negative=[x for x in rows if x["event"]=="normal"],
                 eligible=[x for x in pos if x["diagnostics"]["timing_possible"]],
                 static=[x for x in pos if x["event"]=="static dumping"],
                 dynamic=[x for x in pos if x["event"]=="dynamic dumping"],
                 night=[x for x in pos if x["day"]=="night"])
    report = dict(validation_sha256=LOCK,profile=cfg["profile"],metrics=summary,
                  condition={k:aggregate(v) for k,v in parts.items()})
    (out/"cases.json").write_text(json.dumps(rows,indent=2))
    (out/"diagnostic.json").write_text(json.dumps(report,indent=2))
    print(cfg["profile"],summary,report["condition"]["positive"])


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    diagnose(p.parse_args().out)
