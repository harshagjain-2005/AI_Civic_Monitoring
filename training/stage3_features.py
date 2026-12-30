"""Training/development-only MC3 features on a motion-centered view per window."""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

import cv2
import numpy as np
import torch

from garbage_monitoring.video_features import (Encoder, HASHES, Window, digest, detail_frame,
                                               local_view, LOCAL_VERSION as VERSION)
from training.iwdd_features import ROOT, corpus

NAME = "mc3_18"


def sample(path, stride, expected):
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    sampler = Window()
    recent = deque(maxlen=16)
    times, crops, locations = [], [], []
    i = 0
    try:
        while cap.grab():
            t = i/fps
            i += 1
            if (i-1) % stride or (sampler.due is not None and t+1e-6 < sampler.due):
                continue
            ok, frame = cap.retrieve()
            if not ok:
                raise IOError(path)
            pair = sampler.push(t, frame)
            recent.append(detail_frame(frame))
            if pair is not None:
                crop, location = local_view(recent)
                crops.append(crop)
                locations.append(location)
                times.append((pair[0], t))
    finally:
        cap.release()
    if i != expected:
        raise IOError(f"Unexpected frame count {path}")
    return np.asarray(times).reshape(-1, 2), crops, locations


def decode(row):
    path = ROOT/row["path"]
    if digest(path) != row["sha256"]:
        raise ValueError("Source mismatch")
    stride = 1
    if row["split"] == "validation":
        import json
        audit = json.loads((ROOT/"audit"/(row["stem"]+".json")).read_bytes())
        stride = max(1, round(audit["fps"]/5))
    return sample(path, stride, row["frames"])


def load(path, row):
    with np.load(path, allow_pickle=False) as z:
        if (str(z["version"]) != VERSION or str(z["model"]) != HASHES[NAME] or
                str(z["src"]) != row["sha256"] or not np.isfinite(z["features"]).all()):
            raise ValueError("Stale motion crop")
        return z["times"], z["features"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--device", default="cuda:0")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    enc = Encoder(NAME, args.device)
    start = time.monotonic()
    total = 0
    rows = []
    for row in corpus():
        dest = args.out/(row["stem"]+".npz")
        if dest.exists():
            load(dest, row)
        else:
            rows.append(row)
    with ThreadPoolExecutor(2) as pool:
        pending = {}
        for i, row in enumerate(rows):
            for j in range(i, min(i+3, len(rows))):
                if j not in pending:
                    pending[j] = pool.submit(decode, rows[j])
            times, crops, locations = pending.pop(i).result()
            batches = [enc.encode(crops[j:j+8]) for j in range(0, len(crops), 8)]
            data = np.concatenate(batches) if batches else np.empty((0, 3072), np.float32)
            target = args.out/(row["stem"]+".npz")
            tmp = target.with_suffix(".tmp")
            with tmp.open("wb") as f:
                np.savez(f, version=VERSION, model=HASHES[NAME], src=row["sha256"],
                         times=times, features=data, locations=locations)
            tmp.replace(target)
            total += len(times)
            if i % 10 == 0 or i+1 == len(rows):
                print(i+1, row["stem"], total, round(time.monotonic()-start, 2),
                      round(torch.cuda.max_memory_allocated()/2**20, 1), flush=True)


if __name__ == "__main__":
    main()

