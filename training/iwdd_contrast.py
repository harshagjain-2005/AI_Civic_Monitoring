"""Small training-only linear probe for camera bias in frozen MC3 features."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from evaluation.garbage.stage1_analysis import evaluate, matched
from garbage_monitoring.video_features import VERSION, digest
from .iwdd_features import LOCK, corpus, load
from .iwdd_train import SETTINGS


def descriptor(x, mean, scale):
    # No absolute appearance. Keep within-window movement and change from
    # the mean of the previous four observations. Use no future context.
    z = ((x-mean)/scale).clamp(-5, 5)
    prefix = F.pad(z.cumsum(0), (0, 0, 1, 0))
    i = torch.arange(len(z))
    first = (i-4).clamp_min(0)
    avg = (prefix[i]-prefix[first])/(i-first).clamp_min(1)[:, None]
    change = (z-avg)*(i > 0)[:, None]
    return F.normalize(torch.cat((z[:, 512:2048], z[:, 2304:], change), 1), dim=1)


def fit(rows):
    clips = [load(r, "mc3_18") for r in rows]
    scale, mean = torch.std_mean(torch.from_numpy(np.concatenate([v for _, v in clips])), dim=0)
    scale.clamp_min_(.01)
    sizes = Counter(r["group"] for r in rows)
    xs, ys, weights = [], [], []
    for row, (times, values) in zip(rows, clips, strict=True):
        positive = row["onset"] >= 0
        dt = np.abs(row["onset"]-times[:, 0])
        keep = dt <= SETTINGS["radius"] if positive else np.ones(len(dt), bool)
        if not keep.any():
            continue
        xs.append(descriptor(torch.from_numpy(values), mean, scale)[keep])
        ys.append(torch.full((int(keep.sum()),), 1. if positive else -1.))
        w = np.exp(-.5*(dt[keep]/.8)**2) if positive else np.ones(len(dt))
        weights.append(torch.tensor(w/w.sum()/np.sqrt(sizes[row["group"]]), dtype=torch.float32))
    x, y, w = map(torch.cat, (xs, ys, weights))
    for label in (-1, 1):
        w[y == label] /= 2*w[y == label].sum()
    # Fixed L2 penalty. One convex objective, no validation early stopping.
    coef = torch.zeros(x.shape[1], requires_grad=True)
    bias = torch.zeros((), requires_grad=True)
    opt = torch.optim.LBFGS([coef, bias], max_iter=50, line_search_fn="strong_wolfe")

    def closure():
        opt.zero_grad()
        loss = w @ F.softplus(-y*(x @ coef + bias)) + .0005*coef.square().sum()
        loss.backward()
        return loss

    opt.step(closure)
    return dict(mean=mean, scale=scale, coef=coef.detach(), bias=bias.detach())


def classify(data, model):
    rows, times, x, mask = data
    scores = np.zeros(mask.shape)
    for i, selected in enumerate(mask):
        z = descriptor(x[i, selected], model["mean"], model["scale"])
        scores[i, :len(z)] = torch.sigmoid(z @ model["coef"] + model["bias"]).numpy()
    # Localization uses the window center, with no learned offset.
    return [evaluate((rows, times), scores, np.zeros_like(scores), th)["metrics"]
            for th in SETTINGS["thresholds"]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("windows", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    rows = corpus()
    model = fit([r for r in rows if r["split"] == "train"])
    ck = args.out / "contrast.pt"
    torch.save(dict(version=VERSION, lock=digest(LOCK), state=model), ck)
    dev = matched([r for r in rows if r["split"] == "validation"], args.windows)
    grid = classify((dev[0], *(a[:, ::2] for a in dev[1:])), torch.load(ck, weights_only=True)["state"])
    report = dict(sha256=digest(ck), grid=grid, parameters=model["coef"].numel()+1)
    (args.out/"results.json").write_text(json.dumps(report, indent=2))
    for row in grid:
        print(row["threshold"], row["tp"], row["fp"], row["negative_alerts"], round(row["f1"], 4))


if __name__ == "__main__":
    main()
