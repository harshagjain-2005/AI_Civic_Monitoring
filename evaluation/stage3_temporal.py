"""Replay the same chronological windows, no future frames or inference on tests."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from evaluation.garbage.stage1_analysis import checkpoint, matched
from training.iwdd_features import corpus
from training.iwdd_train import decode, event_metrics, predict


def aligned():
    data = matched([r for r in corpus() if r["split"] == "validation"], Path("outputs/stage1/windows"))
    return (data[0], *(v[:, ::2] for v in data[1:]))


def compare(out):
    torch.set_num_threads(2)
    head, th = checkpoint(Path("outputs/stage1/recovered"), "mc3_18", "context")
    data = aligned()
    rows, times = data[:2]
    scores, offsets = predict(head, data)
    traces = {}
    for row, t, s, d in zip(rows, times, scores, offsets, strict=True):
        valid = t[:, 1] > 0
        traces[row["stem"]] = np.column_stack((t[valid], s[valid], d[valid])).tolist()
    grid = []
    for threshold in [.65, .7, .75, .8, .825, th, .875, .9, .925, .95, .975]:
        events = decode(times, scores, offsets, threshold)
        grid.append(dict(event_metrics(rows, events), threshold=threshold))
    out.mkdir(parents=True, exist_ok=False)
    (out/"scores.json").write_text(json.dumps(traces))
    (out/"grid.json").write_text(json.dumps(grid, indent=2))
    for k in ("vid0316", "vid0334", "vid0076", "vid0181", "vid0500", "vid0448"):
        print(k, [(round(t,1), round(s,2)) for c,t,s,d in traces[k] if s>.45])
    for m in grid:
        print(m["threshold"], m["tp"], m["fp"], m["negative_alerts"], round(m["f1"], 3))


def mixed(root):
    """Measure the cost of waiting one or two extra hops before a review."""
    from training.stage3_train import local
    from garbage_monitoring.action_model import ActionHead, Trigger
    from garbage_monitoring.video_features import digest
    torch.set_num_threads(2)
    data = aligned()
    crops = local(data, root/"crops")
    path = root/"fit/mixed/mc3_18_context.pt"
    report = json.loads((path.parent/"selection.json").read_bytes())["candidates"][0]
    if digest(path) != report["sha256"]:
        raise ValueError("Bad model digest")
    payload = torch.load(path, map_location="cpu", weights_only=True)
    head = ActionHead("context")
    head.load_state_dict(payload["state"])
    x = torch.lerp(data[2], crops[2], .5)
    p,d = predict(head, (*data[:2], x, data[3]))
    threshold = payload["threshold"]
    scores = {}
    grid = []
    for hops in (0, 1, 2, 3, 4):
        predictions = []
        for row, times, probs, offsets in zip(data[0], data[1], p, d, strict=True):
            valid = times[:,1] > 0
            trace = np.column_stack((times[valid], probs[valid], offsets[valid])).tolist()
            scores[row["stem"]] = trace
            trigger = Trigger(threshold)
            events = []
            pending = []
            for center, now, score, offset in trace:
                if trigger.armed and (pending or score >= threshold):
                    pending.append((score,center,offset))
                    if len(pending) <= hops:
                        continue
                    score, center, offset = max(pending)
                    pending.clear()
                release = trigger.step(center, now, score, offset)
                if release is not None:
                    events.append(dict(release=release, time=now))
            predictions.append(events)
        grid.append(dict(event_metrics(data[0], predictions), hops=hops))
    with (root/"temporal/mixed.json").open("x") as f:
        json.dump(dict(grid=grid,scores=scores), f, indent=1)
    for m in grid:
        print(m["hops"], m["tp"], m["fp"], m["negative_alerts"], round(m["f1"], 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--mixed",action="store_true")
    params = parser.parse_args()
    (mixed if params.mixed else compare)(params.out)

