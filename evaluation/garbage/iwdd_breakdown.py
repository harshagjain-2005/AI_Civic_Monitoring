"""Summarize saved results only. Never run inference on consumed holdouts."""
from collections import Counter
import json
from pathlib import Path
import sqlite3
from statistics import median

from .iwdd import summarize
from .iwdd_download import ROOT
from .iwdd_holdout import OUT, PROFILES, truth
from .iwdd_split import eligible
from garbage_monitoring.video_features import digest


def describe(folder,rows):
    pairs = []
    stats = Counter()
    cases = []
    for x in rows:
        stem = Path(x["path"]).stem
        r = json.loads((folder/(stem+".json")).read_text())
        label = truth(x)
        one = summarize([(label,r)])
        onset = label["timestamp"]
        kind = label["metadata"]["event_type"]
        if onset>=0:
            warm,post = (10,10) if folder.name=="original" else (2,7)
            stats["timing_possible"] += int(eligible(dict(onset=onset),warm,post,r["times"][-1]))
            stats["static_hits" if kind=="static dumping" else "dynamic_hits"] += one["tp"]
        stats.update(r["stats"])
        stats.update(attempts=len(r["writes"]),stored=sum(w["stored"] for w in r["writes"]),
                     failures=r["health"].get("failures",0),retries=r["health"].get("write_retries",0))
        cases.append(dict(id=x["id"],type=kind,gt=onset,tp=one["tp"],fp=one["fp"],fn=one["fn"],
                          seconds=r["source_seconds"],stats=r["stats"],frames=r["frames"],
                          events=[{k:e[k] for k in ("release","time","action","post_roll_truncated")} for e in r["events"]]))
        pairs.append((label,r))
    if folder.name=="action":
        stats.pop("timing_possible",None)
    metrics = summarize(pairs)
    duration = sum(r["source_seconds"] for _,r in pairs)
    with sqlite3.connect((folder/"disposal.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        stats["integrity"] = db.execute("PRAGMA integrity_check").fetchone()[0]
        ids = {e["id"] for _,r in pairs for e in r["events"]}
        dbids = {uid for uid, in db.execute("SELECT id FROM reviews WHERE status='pending'")}
        stats["database_rows"] = len(ids & dbids)
        if stats["database_rows"]!=stats["stored"]:
            raise ValueError("Stored review missing after restart")
    metrics.update(total_seconds=duration,fp_per_hour=3600*metrics["fp"]/duration,
                   storage=stats["stored"]/stats["attempts"] if stats["attempts"] else None)
    # Post-hoc timing sensitivity only. Keep every case in the primary metrics.
    timing = dict(median_clip_fps=median(r["fps"] for _,r in pairs),
                  max_frame_ms=max(r["max_frame_ms"] for _,r in pairs),
                  fps_without_vid0398=summarize([(t,r) for t,r in pairs
                                                if Path(r["path"]).stem!="vid0398"])["fps"])
    return dict(metrics=metrics,counts=stats,cases=cases,timing=timing)


def record_partition(lock):
    """Derive local manifests from the freeze without reading reserve videos or labels."""
    paths = ROOT/"splits"
    original = list(map(json.loads,(paths/"test.jsonl").read_text().splitlines()))
    rows = lock["selected"]+lock["reserve"]
    if (len(lock["reserve"])!=3 or len(set(x["group"] for x in rows))!=16
            or sorted(rows,key=lambda x:x["id"])!=sorted(original,key=lambda x:x["id"])):
        raise ValueError("Holdout inventory mismatch")
    partitions = {}
    for name,key in (("consumed_test","selected"),("future_test","reserve")):
        path = paths/(name+".jsonl")
        data = "".join(json.dumps(x,sort_keys=True)+"\n" for x in lock[key]).encode()
        if not path.exists():
            with path.open("xb") as f:
                f.write(data)
        if path.read_bytes()!=data:
            raise ValueError("Existing partition disagrees with freeze")
        partitions[name] = dict(count=len(lock[key]),sha256=digest(path))
    return partitions


def controls(profile):
    folder = OUT/("demo_"+profile)
    media = json.loads((folder/"media.json").read_text())
    browser = json.loads((folder/"playback.json").read_text())
    if not media or media.keys()!=browser.keys():
        raise ValueError("Control media and browser queues disagree")
    results = []
    for uid,item in media.items():
        run = json.loads((folder/(Path(item["video"]).stem+".json")).read_text())
        event = next(e for e in run["events"] if e["id"]==uid)
        check = browser[uid]["browser"]
        if (run["playable"]!=len(run["events"]) or check["uid"]!=uid or
                check["frames"]!=item["frames"] or not check["overlay"] or not check["width"]):
            raise ValueError("Incomplete playback")
        results.append(dict(**item,dashboard_frames=check["frames"],overlay=check["overlay"],
                            pre_truncated=event["pre_roll_truncated"],post_truncated=event["post_roll_truncated"]))
    return results


def main():
    lock = json.loads((OUT/"lock.json").read_text())
    entries = lock["selected"]
    scope = json.loads((OUT/"scope.json").read_text())
    subset = [x for x in entries if x["id"] not in scope["exclude"]]
    raw = json.loads((OUT/"scores.json").read_text())
    development = json.loads((OUT/"development.json").read_text())
    result = dict(scope=scope,primary={},sensitivity={},supplemental_low_light={},
                  freeze={k:v for k,v in lock.items() if k not in ("selected","reserve")},
                  partitions=record_partition(lock),
                  development={k:v for k,v in development.items() if k!="grid"},
                  development_controls={p:controls(p) for p in ("hybrid","action")})
    for name in PROFILES:
        primary = describe(OUT/name,subset)
        result["primary"][name] = primary
        result["sensitivity"][name] = raw[name]["metrics"]
        print(name,primary["metrics"],primary["counts"])
        folder = Path("outputs/iwdd_training/action") if name=="action" else Path("outputs/iwdd_phase")/name
        result["supplemental_low_light"][name] = {
            str(i):[e["release"] for e in json.loads((folder/f"vid{i:04}.json").read_text())["events"]]
            for i in (129,386,429)}
    Path(__file__).with_name("independent_results.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
