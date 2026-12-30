"""Development-only attribution and controlled causal temporal comparisons."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import torch

from garbage_monitoring.action_model import ActionHead
from garbage_monitoring.video_features import HASHES, VERSION, digest
from training.iwdd_features import corpus
from training.iwdd_train import decode, event_metrics, features, predict


def checkpoint(folder, name, variant):
    rows = json.loads((folder / "selection.json").read_text())["candidates"]
    meta = next(m for m in rows if m["name"] == name and m["variant"] == variant)
    path = folder / meta["file"]
    if digest(path) != meta["sha256"]:
        raise ValueError(path)
    ck = torch.load(path, map_location="cpu", weights_only=True)
    if ck["version"] != VERSION or ck["sha256"] != HASHES[name] or ck["threshold"] != meta["threshold"]:
        raise ValueError("Incompatible checkpoint")
    head = ActionHead(variant)
    head.load_state_dict(ck["state"])
    return head.eval(), ck["threshold"]


def explain(onset, times, scores, offsets, events, threshold):
    valid = times[:, 1] > 0
    releases = np.minimum(times[:, 0]+offsets, times[:, 1]-.3)
    near = valid & (np.abs(releases-onset) <= 2)
    if onset < 0:
        reason = "negative_alert" if events else "quiet"
    elif any(abs(e["release"]-onset) <= 2 for e in events):
        reason = "hit"
    elif not valid.any():
        reason = "no_window"
    elif not near.any():
        reason = "no_estimate_in_time"
    elif (scores[near] >= threshold).any():
        reason = "disarmed"
    elif events:
        reason = "off_time_only"
    else:
        reason = "below_threshold"
    return dict(reason=reason, windows=int(valid.sum()), onset=onset, events=events,
                peak=float(scores[valid].max()) if valid.any() else None,
                near_peak=float(scores[near].max()) if onset >= 0 and near.any() else None)


def evaluate(data, scores, offsets, threshold):
    rows, times = data[:2]
    events = decode(times, scores, offsets, threshold)
    metrics = event_metrics(rows, events)
    cases = {row["stem"]: explain(row["onset"], t, s, d, e, threshold)
             for row, t, s, d, e in zip(rows, times, scores, offsets, events, strict=True)}
    metrics["reasons"] = dict(Counter(c["reason"] for c in cases.values()))
    metrics["threshold"] = threshold
    metrics["alert_score_mean"] = float(np.mean([e["score"] for es in events for e in es])) if any(events) else None
    metrics["windows"] = sum(c["windows"] for c in cases.values())
    return dict(metrics=metrics, cases=cases)


def matched(rows, folder):
    clips = []
    for row in rows:
        with np.load(folder / (row["stem"]+".npz"), allow_pickle=False) as d:
            if (str(d["model"]) != HASHES["mc3_18"] or str(d["src"]) != row["sha256"]
                    or str(d["version"]) != VERSION or not np.isfinite(d["features"]).all()):
                raise ValueError("Invalid window cache")
            clips.append((d["times"], d["features"]))
    n = max(len(t) for t, _ in clips)
    times = np.zeros((len(rows), n, 2))
    x = torch.zeros((len(rows), n, 3072))
    for i, (t, v) in enumerate(clips):
        times[i, :len(t)] = t
        x[i, :len(t)] = torch.from_numpy(v)
    return rows, times, x, torch.from_numpy(times[:, :, 1] > 0)


def temporal(head, threshold, data):
    # Interleave two phases with independent histories, preserving the training
    # context span. A single trigger receives both phases in timestamp order.
    rows, times, x, mask = data
    scores, offsets = np.zeros(times.shape[:2]), np.zeros(times.shape[:2])
    for i in (0, 1):
        phase = (rows, times[:, i::2], x[:, i::2], mask[:, i::2])
        scores[:, i::2], offsets[:, i::2] = predict(head, phase)
    base = evaluate((rows, times[:, ::2]), scores[:, ::2], offsets[:, ::2], threshold)
    dense = evaluate(data, scores, offsets, threshold)
    smooth = scores.copy()
    smooth[:, 1:] = (scores[:, :-1]+scores[:, 1:])/2
    return dict(standard=base, dense=dense, adjacent=evaluate(data, smooth, offsets, threshold))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(2)
    rows = corpus()
    results = {}
    for name in HASHES:
        train, dev = [features(rows, name, s, "cpu") for s in ("train", "validation")]
        variants = [(name+"_"+v, Path("outputs/reliability/fit"), v) for v in ("motion", "context")]
        if name == "mc3_18":
            replay = matched(dev[0], args.root/"windows")
            variants.extend([("prior", Path("outputs/iwdd_training/fit02"), "context"),
                             ("recovered", args.root/"recovered", "context")])
        for label, folder, variant in variants:
            head, threshold = checkpoint(folder, name, variant)
            results[label] = {}
            for split, data in (("train", train), ("dev", dev)):
                results[label][split] = evaluate(data, *predict(head, data), threshold)
            if name == "mc3_18":
                results[label].update(temporal(head, threshold, replay))
            for key, val in results[label].items():
                m = val["metrics"]
                print(label, key, m["tp"], m["fp"], m["negative_alerts"], round(m["f1"], 4), m["reasons"])
    with args.output.open("x") as f:
        json.dump(results, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
