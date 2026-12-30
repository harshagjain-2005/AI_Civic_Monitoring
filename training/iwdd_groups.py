"""Estimate generalization by scene with fixed epochs and out-of-fold decisions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random

import numpy as np
import torch

from evaluation.garbage.stage1_analysis import matched, evaluate
from garbage_monitoring.action_model import ActionHead
from garbage_monitoring.video_features import digest, HASHES, MODELS, VERSION
from .iwdd_features import corpus, LOCK
from .iwdd_train import features, objective, predict, save_checkpoint, SETTINGS


def groups(rows, seed, count=4):
    sizes = Counter(r["group"] for r in rows)
    order = list(sizes)
    random.Random(seed).shuffle(order)
    counts = [0]*count
    folds = {}
    for g in sorted(order, key=sizes.get, reverse=True):
        i = counts.index(min(counts))
        folds[g] = i
        counts[i] += sizes[g]
    return np.array([folds[r["group"]] for r in rows])


def subset(data, idx):
    rows, t, x, mask = data
    return [rows[i] for i in idx], t[idx], x[idx], mask[idx]


def train(data, cfg):
    rows, times, x, mask = data
    torch.manual_seed(cfg["seed"])
    head = ActionHead("context")
    sha = HASHES["mc3_18"]
    path = MODELS / f"mc3_18-{sha[:8]}.pth"
    if digest(path) != sha:
        raise ValueError(path)
    weights = torch.load(path, map_location="cpu", weights_only=True)
    head.kinetics.load_state_dict({k: weights["fc."+k] for k in ("weight", "bias")})
    sd, mean = torch.std_mean(x[mask], dim=0)
    head.mean.copy_(mean)
    head.scale.copy_(sd.clamp_min(.01))
    opt = torch.optim.AdamW([
        dict(params=head.kinetics.parameters(), lr=cfg["projection_lr"]),
        dict(params=[*head.mix.parameters(), *head.output.parameters()], lr=cfg["learning_rate"])
    ], weight_decay=cfg["weight_decay"])
    y = torch.tensor([r["onset"] for r in rows])
    delta = y[:, None]-torch.tensor(times[:, :, 0], dtype=torch.float32)
    losses = []
    for _ in range(cfg["epochs"]):
        batch = []
        for i in torch.randperm(len(y)).split(cfg["batch"]):
            n = int(mask[i].sum(1).max())
            opt.zero_grad(set_to_none=True)
            loss = objective(*head(x[i, :n]), delta[i, :n], mask[i, :n], y[i] >= 0, cfg)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 2., error_if_nonfinite=True)
            opt.step()
            batch.append(float(loss.detach()))
        losses.append(float(np.mean(batch)))
    return head.eval(), losses


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("windows", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    rows = corpus()
    cfg = dict(SETTINGS, epochs=6, localize=True, manifest=digest(LOCK), folds=4,
               thresholds=[.5, .65, .75, .80, .85, .875, .90, .925, .95, .975, .99, .995, .999])
    data = features(rows, "mc3_18", "train", "cpu")
    fold = groups(data[0], cfg["seed"], cfg["folds"])
    p, d = np.zeros(data[3].shape), np.zeros(data[3].shape)
    models, splits = [], []
    for i in range(cfg["folds"]):
        held = np.flatnonzero(fold == i)
        fit = subset(data, np.flatnonzero(fold != i))
        check = subset(data, held)
        head, losses = train(fit, cfg)
        p[held], d[held] = predict(head, check)
        path = args.out / f"fold{i}.pt"
        save_checkpoint(path, dict(state=head.state_dict(), sha256=HASHES["mc3_18"], version=VERSION))
        splits.append(dict(held_groups=sorted({r["group"] for r in check[0]}),
                           size=len(held), sha256=digest(path), loss=losses))
        models.append(head)
        print(i, len(held), losses, flush=True)
        del fit, check
    # Enforce the prior development rate on the larger training-only exposure.
    grid = [evaluate(data, p, d, th)["metrics"] for th in cfg["thresholds"]]
    limit = 2*3600/786.303443
    eligible = [m for m in grid if m["negative_per_hour"] <= limit]
    if not eligible:
        raise RuntimeError("No admissible operating point")
    chosen = max(eligible, key=lambda m: (m["f1"], -m["fp"]))
    print("out of fold", chosen)
    summary = dict(settings=cfg, splits=splits, grid=grid, chosen=chosen)
    (args.out/"training.json").write_text(json.dumps(summary, indent=2))
    dev = matched([r for r in rows if r["split"] == "validation"], args.windows)
    dev = (dev[0], *(a[:, ::2] for a in dev[1:]))
    scores, offsets = np.mean([predict(head, dev) for head in models], axis=0)
    result = {str(th): evaluate(dev, scores, offsets, th) for th in sorted({.85, chosen["threshold"]})}
    (args.out/"development.json").write_text(json.dumps(result, indent=2))
    for v in result.values():
        print("development", v["metrics"])


if __name__ == "__main__":
    main()
