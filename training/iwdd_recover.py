"""Recover the discarded localization head at the historical two-alert budget."""
import argparse
import json
import os
from pathlib import Path

import torch

from garbage_monitoring.video_features import HASHES, VERSION, digest
from .iwdd_features import LOCK, corpus
from .iwdd_train import features, fit, key


def best_record(history, budget):
    rows = (dict(m, epoch=r["epoch"], train_loss=r["train_loss"])
            for r in history for m in r["grid"] if m["negative_alerts"] <= budget)
    return max(rows, key=lambda m: key(m, {"max_negative_alerts": budget}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--source", type=Path, default=Path("outputs/reliability/fit"))
    args = parser.parse_args()
    cfg = json.loads((args.source / "settings.json").read_text())
    if (cfg["manifest_lock"] != digest(LOCK) or cfg["backbones"] != HASHES
            or cfg["version"] != VERSION or not cfg["localize"]):
        raise ValueError("Archive and feature versions differ")
    records = {}
    for path in sorted(args.source.glob("*.history.json")):
        history = json.loads(path.read_text())
        records[path.name.split(".")[0]] = {b: best_record(history, b) for b in (0, 2)}
    winner = max(records, key=lambda k: records[k][2]["f1"])
    expected = records[winner][2]
    if winner != "mc3_18_context":
        raise ValueError("Unexpected historical selection")
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "budgets.json").write_text(json.dumps(records, indent=2))
    cfg.update(epochs=expected["epoch"], max_negative_alerts=2)
    (args.out / "settings.json").write_text(json.dumps(cfg, indent=2))
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    torch.backends.cuda.matmul.allow_tf32 = False
    rows = corpus()
    train, dev = [features(rows, "mc3_18", s, "cuda:0") for s in ("train", "validation")]
    result = fit("mc3_18", "context", train, dev, args.out, cfg)
    for k in ("epoch", "threshold", "tp", "fp", "fn", "negative_alerts", "duplicates"):
        if result[k] != expected[k]:
            raise RuntimeError(f"Reconstruction failed for {k}")
    result["peak_allocated_mib"] = torch.cuda.max_memory_allocated()/2**20
    (args.out / "selection.json").write_text(json.dumps({"candidates": [result]}, indent=2))
    print(result)


if __name__ == "__main__":
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    main()
