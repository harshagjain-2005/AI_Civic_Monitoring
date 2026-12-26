"""One-to-one disposal evaluation. Actor identities use manually linked reference IDs."""
import argparse
import json
from math import dist
from pathlib import Path
import lap
import numpy as np


def ratio(a,b):
    return a/b if b else None


def interval_lower(success, n):
    if not n:
        return None
    z = 1.644854
    p = success/n
    return (p+z*z/(2*n)-z*((p*(1-p)+z*z/(4*n))/n)**.5)/(1+z*z/n)


def match(costs):
    if not costs.size:
        return []
    _, assignment, _ = lap.lapjv(costs, extend_cost=True, cost_limit=1.0)
    return [(i,int(j)) for i,j in enumerate(assignment) if j>=0]


def score(truth, predictions):
    if not truth.get("fully_annotated") or not truth.get("sha256") or truth["sha256"] != predictions["sha256"]:
        raise ValueError("Requires complete ground truth for the exact input")
    events = predictions["events"]
    duration = truth["analyzed_seconds"]
    if duration <= 0 or duration > predictions["source_seconds"]+.05:
        raise ValueError("Invalid analyzed duration")
    refs = [r for r in truth["events"] if r.get("observable", True)]
    ignore = truth.get("ignore_intervals",[])
    if any(not a < b for a,b in ignore):
        raise ValueError("Invalid ignore interval")
    considered = [p for p in events if not any(a <= p["time"] <= b for a,b in ignore)]
    costs = np.full((len(considered),len(refs)),2.)
    for i,p in enumerate(considered):
        for j,r in enumerate(refs):
            if p["camera_id"] != r["camera_id"] or p["action"] not in (r["action"],"disposal"):
                continue
            if not r["eligible"] <= p["time"] <= r["end"]+5:
                continue
            if "release" in p and abs(p["release"]-r["release"]) > 1.0:
                continue
            if "landing" in r:
                if "bbox" not in p:
                    continue
                x,y,u,v = p["bbox"]
                if dist(((x+u)/2, v),r["landing"]) > r["tolerance_px"]:
                    continue
            # Time tie-break cost is bounded to keep cardinality dominant.
            costs[i,j] = min(abs(p["time"]-r["eligible"])/60,.5)/(1+len(refs))
    pairs = match(costs)
    tp, fp, fn = len(pairs), len(considered)-len(pairs), len(refs)-len(pairs)
    paired = dict(pairs)
    duplicates = sum(i not in paired and np.any(costs[i]<1) for i in range(len(considered)))
    attributed = [(considered[i].get("linked_actor"), refs[j]["actor"]) for i,j in pairs if refs[j].get("actor") is not None]
    latency = [considered[i]["time"]-refs[j]["eligible"] for i,j in pairs]
    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),
                f1=ratio(2*tp,2*tp+fp+fn), precision_lower95=interval_lower(tp,tp+fp),
                recall_lower95=interval_lower(tp,tp+fn),false_alarms_hour=fp*3600/duration,
                ignored_predictions=len(events)-len(considered), unobservable=len(truth["events"])-len(refs),
                duplicate_alerts=int(duplicates),duplicate_rate=ratio(int(duplicates),len(considered)),
                association_accuracy=ratio(sum(a==b for a,b in attributed),len(attributed)),
                attribution_labels=len(attributed),missed_indices=sorted(set(range(len(refs)))-set(paired.values())),
                latency_p50_p95=np.percentile(latency,[50,95]).tolist() if latency else None)


def tracking(samples):
    """Pairs are frame-level manual matches (truth ID, prediction ID), null for misses."""
    gt = sorted({str(g) for g,p in samples if g is not None})
    pred = sorted({str(p) for g,p in samples if p is not None})
    counts = np.zeros((len(gt),len(pred)),float)
    last, switches, total = {}, 0, 0
    for g,p in samples:
        total += int(g is not None)+int(p is not None)
        if g is None or p is None:
            continue
        counts[gt.index(str(g)),pred.index(str(p))]+=1
        switches += int(g in last and last[g]!=p)
        last[g]=p
    pairs = match(np.where(counts>0,-counts,2.))
    return dict(idf1=ratio(2*sum(counts[i,j] for i,j in pairs),total),switches=switches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("labels",type=Path)
    parser.add_argument("predictions",type=Path)
    args = parser.parse_args()
    gt = json.loads(args.labels.read_text(encoding="utf-8-sig"))
    result = score(gt,json.loads(args.predictions.read_text(encoding="utf-8-sig")))
    if "track_pairs" in gt:
        result.update(tracking(gt["track_pairs"]))
    print(json.dumps(result,indent=2))
