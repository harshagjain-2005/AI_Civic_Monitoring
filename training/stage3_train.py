"""Local-view ablation and temporal-consistent global/local interpolation."""
import argparse
import json
import os
from pathlib import Path
import time

import numpy as np
import psutil
import torch

from evaluation.stage3_temporal import aligned
from garbage_monitoring.video_features import digest
from training.iwdd_features import corpus, LOCK
from training.iwdd_train import features, fit, SETTINGS
from training.stage3_features import load, VERSION, NAME


def local(data, folder):
    rows, times, base, mask = data
    x = torch.zeros_like(base)
    for i, row in enumerate(rows):
        t, v = load(folder/(row["stem"]+".npz"), row)
        if not np.array_equal(t, times[i, mask[i].cpu().numpy()]) or len(t) != len(v):
            raise ValueError("Sampling mismatch "+row["stem"])
        x[i, :len(t)] = torch.from_numpy(v)
    return rows, times, x, mask


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", default="cuda:0")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32 = False
    cfg = dict(SETTINGS, localize=True, log_validation_loss=True,
               thresholds=[.5, .65, .75, .8, .85, .875, .9, .925, .95, .975, .99, .995, .999],
               manifest=digest(LOCK), device=args.device)
    train = features(corpus(), NAME, "train", "cpu")
    dev = aligned()
    lt, ld = [local(data, args.cache) for data in (train, dev)]

    def move(data):
        return (*data[:2], *(v.to(args.device) for v in data[2:]))

    results = []
    for view in ["crop", "mixed"]:
        folder = args.out/view
        folder.mkdir()
        config = dict(cfg, feature_view=VERSION+"-"+view)
        (folder/"settings.json").write_text(json.dumps(config, indent=2))
        t0 = time.monotonic()
        if view == "crop":
            a, b, alt = lt, ld, None
        else:
            a = train
            b = (*dev[:2], torch.lerp(dev[2], ld[2], .5), dev[3])
            alt = lt[2].to(args.device)
        result = fit(NAME, "context", move(a), move(b), folder, config, alternate=alt)
        result.update(view=view, wall_seconds=time.monotonic()-t0,
                      rss_mib=psutil.Process().memory_info().rss/2**20,
                      peak_cuda_mib=torch.cuda.max_memory_allocated()/2**20)
        print(result)
        results.append(result)
        (folder/"selection.json").write_text(json.dumps(dict(candidates=[result]), indent=2))
    (args.out/"results.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    main()

