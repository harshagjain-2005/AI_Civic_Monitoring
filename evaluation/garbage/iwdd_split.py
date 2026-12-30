"""Build a conservative local partition while retaining both official folders."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import random
from pathlib import Path

from .iwdd_download import ROOT
from .iwdd_scenes import groups

# Include prior label-only scouting, demo and the old five-clip holdout.
EXPOSED = {5,18,21,38,40,43,49,50,52,63,67,84,94,121,124,134,141,143,153,154,167,171,
           173,180,189,204,208,213,251,253,256,258,12,23,44,69,85,86,88,101,112,114,115,
           117,127,155,163,166,192,197,199,211,215}
PREVIOUS = {8,10,17,31,56,62,252,254,261,271,272}
# Training contact-sheet review and previously known demo/scene matches.
MERGES = [(5,10),(50,229),(252,350),(30,99),(116,138),(138,352),(114,271),
          (25,56),(25,31),(55,364),(125,246),(104,217),(120,160),(8,78)]
SEED = 20261226


def eligible(x, warm, post, last=None):
    if last is None:
        last = (x["frames"]-1)/x["fps"]
    return max(warm,x["onset"]-2) <= min(last-post,x["onset"]+2)


def validation(data, available, g):
    # Sample whole groups without using predictions. Match the clip mix,
    # including short clips, and retain at least one night negative if possible.
    by_group = defaultdict(list)
    for i in available:
        by_group[g[i]].append(i)
    blocked = {g[i] for i in PREVIOUS | EXPOSED}
    choices = sorted(set(by_group)-blocked)
    rng = random.Random(SEED)
    def score(ids):
        rows = [data[i] for i in ids]
        mix = Counter(x["event"] for x in rows)
        night = Counter(x["event"] for x in rows if x["time_of_day"]=="night")
        short = sum(not eligible(x,2,7) for x in rows if x["onset"]>=0)
        return (10*abs(mix["normal"]-30)+10*abs(mix["static dumping"]-15)
                +10*abs(mix["dynamic dumping"]-15)+2*abs(night["normal"]-1)
                +abs(night["static dumping"]-3)+abs(night["dynamic dumping"]-2)
                +abs(short-target_short)+abs(sum(x["seconds"] for x in rows)-target_duration)/150)
    target_short = round(30*sum(not eligible(data[i],2,7) for i in available if data[i]["onset"]>=0)
                         /sum(data[i]["onset"]>=0 for i in available))
    target_duration = 60*sum(data[i]["seconds"] for i in available)/len(available)
    best = float("inf")
    for _ in range(12000):
        rng.shuffle(choices)
        ids = []
        for key in choices:
            if len(ids)+len(by_group[key])<=60:
                ids.extend(by_group[key])
            if len(ids)==60:
                break
        loss = score(ids)
        if loss<best:
            best, selected = loss, set(ids)
    return selected


def partition(data,g):
    train_groups = {g[i] for i,x in data.items() if x["official"]=="train"}
    exposed_groups = {g[i] for i in EXPOSED}
    usable = [i for i,x in data.items() if x["official"]=="train" and not x["issues"]]
    val = validation(data,usable,g)
    splits = defaultdict(list)
    for i,x in data.items():
        official = x["official"]
        reasons = x["issues"].copy()
        if official=="test":
            if g[i] in train_groups:
                reasons.append("shared_train_scene")
            if g[i] in exposed_groups:
                reasons.append("prior_test_exposure_or_scene")
            key = "test"
        else:
            key = "validation" if i in val else "train"
        if reasons:
            key = "quarantine"
        row = dict(id=i, official=official, group=g[i], path=f"{official}/videos/{x['name']}",
                   sha256=x["sha256"],label_sha256=x["label_sha256"],reasons=reasons)
        if official=="train":
            row.update(label=f"train/labels/vid{i:04}.json",event=x["event"],onset=x["onset"],
                       day=x["time_of_day"],light=x["light"])
        splits[key].append(row)
    return splits


def check(splits):
    ids, seen, group_split = set(),set(),{}
    for key,rows in splits.items():
        for x in rows:
            if x["id"] in ids or x["sha256"] in seen:
                raise ValueError("Duplicate clip")
            ids.add(x["id"])
            seen.add(x["sha256"])
            if key=="quarantine":
                continue
            if group_split.setdefault(x["group"],key)!=key:
                raise ValueError("Scene crosses partitions")
            if x["reasons"] or (x["official"]=="test") != (key=="test"):
                raise ValueError("Invalid official assignment")
    if ids!=set(range(1,501)):
        raise ValueError("Incomplete catalog")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--locked",action="store_true",help="Reuse previously screened scene groups")
    args = p.parse_args()
    data = {i:json.loads((ROOT/"audit"/f"vid{i:04}.json").read_text()) for i in range(1,501)}
    catalog = json.loads((ROOT/"official.json").read_text())
    for i,x in data.items():
        if x["name"]!=f"vid{i:04}.mp4" or x["official"]!=catalog[x["name"]]["split"]:
            raise ValueError("Incorrect source mapping")
    lock = json.loads(Path(__file__).with_name("iwdd_lock.json").read_text())
    if args.locked:
        mapping = dict(enumerate(lock["group_by_numeric_id_1_to_500"],1))
    else:
        mapping = groups(json.loads((ROOT/"edges.json").read_text()),MERGES)
    splits = partition(data,mapping)
    check(splits)
    out = ROOT/"splits"
    out.mkdir(exist_ok=True)
    summary = {}
    for key,rows in splits.items():
        raw = "".join(json.dumps(row,sort_keys=True)+"\n" for row in rows).encode()
        if hashlib.sha256(raw).hexdigest()!=lock["manifests"][key]["sha256"]:
            raise ValueError("Corpus or grouping changed. Review before regenerating the lock.")
        file = out/(key+".jsonl")
        if file.exists() and file.read_bytes()!=raw:
            raise ValueError(f"Refusing to overwrite different manifest {file}")
        file.write_bytes(raw)
        xs = [data[x["id"]] for x in rows]
        summary[key] = dict(count=len(xs),groups=len({x["group"] for x in rows}),
                            events=dict(Counter(x["event"] for x in xs)),
                            night=sum(x["time_of_day"]=="night" for x in xs),
                            seconds=round(sum(x["seconds"] for x in xs),3),
                            sha256=hashlib.sha256(raw).hexdigest())
    print(json.dumps(summary,indent=2))
    (out/"summary.json").write_text(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
