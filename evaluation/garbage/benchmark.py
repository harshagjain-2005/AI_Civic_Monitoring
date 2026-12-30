"""Offline hardware comparison and common-label diagnostic. Run with -m."""
import argparse
import json
import os
import time
from pathlib import Path
import cv2
import numpy as np
import psutil
import torch

os.environ["YOLO_AUTOINSTALL"] = "false"
os.environ["YOLO_OFFLINE"] = "true"
from ultralytics import YOLO
from garbage_monitoring.weights import checkpoint
from garbage_monitoring.vision import WasteDetector
from garbage_monitoring.config import settings


def common(model, indices, kwargs):
    root = Path("datasets/test_detection")
    counts = [0,0,0]
    # Only exact can and bottle common categories. Do not map ambiguous "other".
    for path in sorted((root/"images").glob("*.jpg")):
        im = cv2.imread(str(path))
        gt = []
        for line in (root/"labels"/(path.stem+".txt")).read_text().splitlines():
            c,x,y,w,h = map(float,line.split())
            if c in (0,3):
                gt.append((indices[int(c==3)], np.array([x-w/2,y-h/2,x+w/2,y+h/2])))
        boxes = model.predict(im, conf=.60, **kwargs)[0].boxes
        for box, c in zip(boxes.xyxyn.cpu().numpy(), boxes.cls.tolist()):
            if c not in indices:
                continue
            def overlap(z):
                a = np.prod(np.maximum(0,np.minimum(box[2:],z[2:])-np.maximum(box[:2],z[:2])))
                return a / (np.prod(box[2:]-box[:2])+np.prod(z[2:]-z[:2])-a+1e-9)
            iou, idx = max(((overlap(z), i) for i,(k,z) in enumerate(gt) if k==c),default=(0,None))
            if iou>=.5:
                counts[0]+=1
                gt.pop(idx)
            else:
                counts[1]+=1
        counts[2]+=len(gt)
    return counts


def run(device, half, objects):
    cfg = dict(settings(), device=device, half=half)
    kw = dict(device=device, quantize=16 if half else 32, verbose=False)
    gpu = device != "cpu"
    if gpu:
        assert torch.cuda.is_available()
        torch.cuda.reset_peak_memory_stats()
    cam = cv2.VideoCapture("evaluation/baseline/clips/jogja_margo_baseline.mp4")
    frames = [cam.read()[1] for _ in range(35)]
    cam.release()
    assert all(f is not None for f in frames)
    models = {"waste":YOLO("models/detectors/best.pt"), "actors":YOLO("models/detectors/yolov8n.pt"),
              "pose":YOLO(str(checkpoint("pose"))), "taco":YOLO(str(checkpoint("taco")))}
    summary = dict(device=torch.cuda.get_device_name() if gpu else device, torch=torch.__version__, half=half)
    detector = WasteDetector(cfg)
    for name, model in models.items():
        ms, hits = [], []
        for frame in frames:
            start = time.perf_counter()
            if name == "waste":
                n = len(detector.detect(model, frame))
            elif name == "actors":
                n = len(model.track(frame, conf=.55, tracker="bytetrack.yaml",persist=True,**kw)[0].boxes)
            else:
                n = len(model.predict(frame, imgsz=320 if name=="pose" else 640, **kw)[0].boxes)
            if gpu:
                torch.cuda.synchronize()
            ms.append(1000*(time.perf_counter()-start))
            hits.append(n)
        summary[name] = dict(p50_p95_ms=np.percentile(ms[5:],[50,95]).round(2).tolist(), detections=sum(hits),
                             classes=model.names if name!="actors" else "COCO")
        if objects and name in ("waste","taco"):
            summary[name]["can_bottle_tp_fp_fn"] = common(model, (0,3) if name=="waste" else (4,2), kw)
    summary["rss_mib_end"] = round(psutil.Process().memory_info().rss/2**20,1)
    summary["peak_reserved_mib"] = torch.cuda.max_memory_reserved()/2**20 if gpu else None
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--device", default="cpu")
    p.add_argument("--half", action="store_true")
    p.add_argument("--objects", action="store_true")
    args = p.parse_args()
    print(json.dumps(run(args.device, args.half, args.objects)))
