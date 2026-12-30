"""Validate end-to-end pairing and summarize review outcomes without original media."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from training.iwdd_features import ROOT, corpus
from .iwdd import summarize


def read(path):
    return json.loads(path.read_bytes())


def outcome(row, run):
    hits = [e for e in run["events"] if row["onset"] >= 0 and
            e["camera_id"] == row["stem"] and abs(e["release"]-row["onset"]) <= 2]
    return [int(bool(hits)), len(run["events"])-int(bool(hits)), int(row["onset"] >= 0)]


def paired_interval(by_group):
    # Resample whole development groups together. Does not correct model selection bias.
    groups = np.array(list(by_group.values()))
    idx = np.random.default_rng(317).integers(len(groups), size=(10000, len(groups)))
    counts = groups[idx].sum(1)
    hits, fp, positives = counts.transpose(2, 0, 1)
    f1 = 2*hits/(hits+fp+positives)
    return np.percentile(f1[:, 1]-f1[:, 0], [2.5, 97.5]).tolist()


def paired(root, rows):
    runs = [[], []]
    groups, cases = {}, {}
    expected = read(root/"recovered/selection.json")["candidates"][0]["sha256"]
    model = read(root/"analysis.json")["recovered"]["standard"]["cases"]
    for row in rows:
        stem = row["stem"]
        truth = read(ROOT/row["label"])
        pair = []
        for i, folder in enumerate([Path("outputs/iwdd_training/action"), root/"integrated"]):
            clip = read(folder/(stem+".json"))
            health = clip["health"]
            times = [x["t"] for x in read(folder/(stem+".trace"))]
            if (clip["sha256"] != row["sha256"] or len(times) != clip["frames"]
                    or not health["action_active"] or health.get("failures") or health.get("action_error")
                    or clip["playable"] != len(clip["events"])):
                raise ValueError(f"Incomplete replay for {stem}")
            if i == 0:
                reference = times
            elif (times != reference or health["action_sha256"] != expected
                  or health["action_windows"] != model[stem]["windows"]):
                raise ValueError(f"Unmatched replay for {stem}")
            runs[i].append((truth, clip))
            pair.append(outcome(row, clip))
        group = groups.setdefault(row["group"], np.zeros((2, 3), dtype=int))
        group += pair
        reason = model[stem]["reason"]
        if bool(pair[1][0]) != (reason == "hit") or len(clip["events"]) != len(model[stem]["events"]):
            raise ValueError(f"Window and full application outcomes differ for {stem}")
        cases[stem] = dict(group=row["group"], subtype=row["event"], day=row["day"], light=row["light"],
                           onset=row["onset"], reason=reason, prior_tp=pair[0][0], tp=pair[1][0],
                           fp=pair[1][1], near_peak=model[stem]["near_peak"],
                           releases=[round(e["release"], 3) for e in clip["events"]],
                           decisions=[round(e["time"], 3) for e in clip["events"]])
    stats = []
    for run in runs:
        metrics = summarize(run)
        alerts = [e for _, clip in run for e in clip["events"]]
        metrics.update(mean_alert_score=float(np.mean([e["confidence"] for e in alerts])),
                       fp_per_video_hour=3600*metrics["fp"]/sum(c["source_seconds"] for _, c in run),
                       short_post=sum(e["post_roll_truncated"] for e in alerts))
        stats.append(metrics)
    return dict(prior=stats[0], stage1=stats[1], groups=len(groups),
                paired_f1_difference_interval=paired_interval(groups),
                reasons=dict(Counter(r["reason"] for r in cases.values())), cases=cases)


def parking(results):
    summary = {}
    for size in (640, 960, 1280):
        runs = [r for r in results if r["size"] == size]
        ms = [t for r in runs for t in r["ms"]]
        summary[size] = dict(calls=len(ms), fps=len(ms)/sum(r["seconds"] for r in runs),
                             p50_p95_ms=np.percentile(ms, [50, 95]).tolist(),
                             gpu_allocated_mib=max(r["gpu_allocated_mib"] for r in runs),
                             peak_rss_mib=max(r["peak_rss_mib"] for r in runs),
                             people=sum(r["persons"] for r in runs), vehicles=sum(r["vehicles"] for r in runs),
                             events={r["camera"]: r["events"] for r in runs})
    return summary


def slots(run):
    first_pass = {}
    for cid, samples in run["trace"].items():
        end = next(i for i in range(1, len(samples)) if samples[i]["pts"] < samples[i-1]["pts"])
        first = samples[:end]
        first_pass[cid] = dict(calls=end, drops=first[-1]["drops"], stale=first[-1]["stale"],
                               windows=first[-1]["windows"], blocked=first[-1]["blocked"],
                               failures=first[-1]["failures"], second_pts=first[1]["pts"],
                               largest_gap=max(b["pts"]-a["pts"] for a, b in zip(first, first[1:])))
    keys = ("release", "time", "status", "confidence", "pre_roll_truncated", "post_roll_truncated")
    return dict(first_pass=first_pass, third_slot_http=run["denied"][2], projected=run["projected"],
                reviews=[{k: row[k] for k in keys} for row in run["reviews"]],
                playback=[{k: row[k] for k in ("width", "frames", "overlay")} for row in run["playback"]])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.root
    rows = corpus()
    for row in rows:
        label = read(ROOT/row["label"])
        if (label["timestamp"] != row["onset"] or (label["label"] == "true") != (row["onset"] >= 0)
                or label["metadata"]["event_type"] != row["event"] or row["onset"] >= row["seconds"]):
            raise ValueError(f"Bad label for {row['stem']}")
    result = paired(root, [r for r in rows if r["split"] == "validation"])
    result["parking"] = parking(read(root/"parking.json"))
    result["slots"] = slots(read(root/"slots_fixed.json"))
    if (root/"slots.json").is_file():
        result["before_file_fix"] = slots(read(root/"slots.json"))
    result["checkpoint"] = read(root/"recovered/selection.json")["candidates"][0]
    result["historical_budgets"] = read(root/"recovered/budgets.json")
    result["windows"] = {name: {k: v["metrics"] for k, v in scores.items()}
                         for name, scores in read(root/"analysis.json").items()}
    result["linear_probe"] = read(root/"contrast/results.json")
    result["grouped_training"] = read(root/"grouped/training.json")
    result["grouped_development"] = {k: v["metrics"] for k, v in read(root/"grouped/development.json").items()}
    probes = read(root/"probes.json")
    result["target_probes"] = {}
    for mode in ("640", "1280", "tiles"):
        result["target_probes"][mode] = dict(
            targets=len(probes), proposals=sum(r[mode]["proposals"] for r in probes),
            p50_p95_ms=np.percentile([r[mode]["ms"] for r in probes], [50, 95]).tolist(),
            matches=[[r["clip"], r["index"], *r[mode]["best"]] for r in probes if r[mode]["best"][0] >= .3])
    with args.output.open("x") as f:
        json.dump(result, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
