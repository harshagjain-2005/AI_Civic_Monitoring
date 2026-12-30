"""Re-score the pinned action baseline and new heads on development windows only."""
import argparse
import json
from pathlib import Path
import torch
from garbage_monitoring.action_model import ActionHead
from garbage_monitoring.video_features import digest
from training.iwdd_features import corpus
from training.iwdd_train import features, predict, event_metrics, decode


def scores(folder, dev, variant):
    runs = json.loads((folder / "selection.json").read_text())["candidates"]
    meta = next(m for m in runs if m["name"] == "mc3_18" and m["variant"] == variant)
    file = folder / meta["file"]
    if digest(file) != meta["sha256"]:
        raise ValueError("Checkpoint does not match the selected run")
    model = ActionHead(variant)
    model.load_state_dict(torch.load(file, map_location="cpu", weights_only=True)["state"])
    return predict(model, dev)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path, default=Path("outputs/iwdd_training/fit02"))
    args = parser.parse_args()
    torch.set_num_threads(2)
    dev = features(corpus(), "mc3_18", "validation", "cpu")
    p, offset = scores(args.baseline, dev, "context")
    q, other = scores(args.candidate, dev, "motion")
    results = []
    for weight in [0., .25, .5, .75, 1.]:
        for threshold in [.80, .85, .90, .925, .95, .975, .99]:
            events = decode(dev[1], p*(1-weight)+q*weight, offset*(1-weight)+other*weight, threshold)
            results.append(dict(motion_weight=weight, threshold=threshold,
                                **event_metrics(dev[0], events)))
    print("Validation", len(dev[0]), "baseline", results[2])
    for cap in [0, 2]:
        eligible = [m for m in results if m["negative_alerts"] <= cap]
        if eligible:
            print("Cap", cap, max(eligible, key=lambda m: (m["f1"], -m["fp"])))
    (args.candidate / "consensus.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
