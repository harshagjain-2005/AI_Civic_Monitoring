"""Cache matched replay windows, including the intermediate two-frame phase."""
import argparse
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch

from garbage_monitoring.video_features import Encoder, HASHES, Window, VERSION
from .iwdd_dev import ROOT, load_dev


def sample(row):
    path = ROOT / row["path"]
    previous = Path("outputs/iwdd_training/action") / (path.stem + ".json")
    run = json.loads(previous.read_text())
    if run["sha256"] != row["sha256"]:
        raise ValueError("Unmatched media")
    sampler = Window()
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames, times = [], []
    i = seen = 0
    try:
        while cap.grab():
            now = i/fps
            i += 1
            if (i-1) % run["stride"]:
                continue
            seen += 1
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(path)
            count = sampler.count
            pair = sampler.push(now, frame)
            if sampler.count != count and sampler.count >= 16 and sampler.count % 2 == 0:
                center = (sampler.frames[0][0]+now)/2
                times.append((center, now))
                frames.append(pair[1] if pair else np.stack([x for _, x in sampler.frames]))
    finally:
        cap.release()
    if seen != run["frames"] or abs(i/fps-run["source_seconds"]) > .001:
        raise ValueError("Incomplete matched replay")
    return frames, np.asarray(times).reshape(-1, 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model = "mc3_18"
    encoder = Encoder(model, "cuda:0")
    start = time.monotonic()
    for n, row in enumerate(load_dev(), 1):
        frames, times = sample(row)
        batches = [encoder.encode(frames[j:j+8]) for j in range(0, len(frames), 8)]
        features = np.concatenate(batches) if batches else np.empty((0, 3072), np.float32)
        np.savez(out / (Path(row["path"]).stem+".npz"), features=features, times=times,
                 version=VERSION, model=HASHES[model], src=row["sha256"])
        print(n, len(times), round(time.monotonic()-start, 2), flush=True)


if __name__ == "__main__":
    main()
