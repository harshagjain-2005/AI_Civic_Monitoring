"""Proposal coverage on the existing approximate development boxes only."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import tempfile
import time

import cv2
import numpy as np

from garbage_monitoring.video_features import digest
from .iwdd_dev import load_dev, ROOT
from .iwdd_diagnose import iou


def samples():
    groups = defaultdict(dict)
    for idx, j, _, *box in json.loads(Path(__file__).with_name("iwdd_probes.json").read_text())["samples"]:
        groups[idx][j] = box
    for row in load_dev():
        if row["id"] not in groups:
            continue
        path = ROOT / row["path"]
        run = json.loads((Path("outputs/iwdd_phase/hybrid") / (path.stem+".json")).read_text())
        cap = cv2.VideoCapture(str(path))
        try:
            cursor = 0
            for j, box in sorted(groups[row["id"]].items()):
                target = j*run["stride"]
                while cursor <= target:
                    if not cap.grab():
                        raise ValueError(path)
                    cursor += 1
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError(path)
                h, w = frame.shape[:2]
                yield frame, np.array(box)*([w/320,h/180]*2), dict(
                    clip=path.stem, index=j, subtype=row["event"], width112=(box[2]-box[0])*112/320,
                    height112=(box[3]-box[1])*112/180)
        finally:
            cap.release()


def probe(model, frame, target, mode):
    h, w = frame.shape[:2]
    origins = [(0, 0)]
    if mode == "tiles":
        w, h = int(.6*w), int(.6*h)
        origins = [(x, y) for x in (0, frame.shape[1]-w) for y in (0, frame.shape[0]-h)]
    boxes = []
    start = time.perf_counter()
    for x, y in origins:
        out = model.predict(frame[y:y+h, x:x+w], imgsz=1280 if mode == "1280" else 640,
                            conf=.10, device="0", quantize=32, verbose=False)[0]
        for l, t, r, b, conf, cls in out.boxes.data.cpu().tolist():
            boxes.append((iou(target, (l+x, t+y, r+x, b+y)), conf, out.names[int(cls)]))
    return dict(best=max(boxes, default=(0, None, None)), proposals=len(boxes),
                ms=1000*(time.perf_counter()-start))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ.update(YOLO_CONFIG_DIR=tmp, YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false")
        from ultralytics import YOLO
        path = Path("models/detectors/best.pt")
        if digest(path) != "ebed7435bd070229bd93fb6b9f569c226c71a902beb5922b3800940c20437737":
            raise ValueError("Unexpected local model")
        model = YOLO(path)
        modes = ["640", "1280", "tiles"]
        rows = []
        for i, (frame, target, row) in enumerate(samples()):
            if i == 0:
                for mode in modes:
                    probe(model, frame, target, mode)
            for mode in modes[i%3:] + modes[:i%3]:
                row[mode] = probe(model, frame, target, mode)
            rows.append(row)
        if len(rows) != 29:
            raise ValueError("Incomplete probe set")
        for mode in modes:
            hits = [r for r in rows if r[mode]["best"][0] >= .3]
            print(mode, len(hits), sum(r[mode]["proposals"] for r in rows),
                  np.percentile([r[mode]["ms"] for r in rows], [50, 95]),
                  [(r["clip"], r["index"], r[mode]["best"]) for r in hits])
        with args.out.open("x") as f:
            json.dump(rows, f, indent=2)


if __name__ == "__main__":
    main()
