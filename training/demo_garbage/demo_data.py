"""Data checks and object diagnostics shared by the local build and Colab."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import cv2
import yaml

WEIGHTS_SHA = "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef"
DATA = {"train": "images/train", "val": "images/val", "names": ["garbage"]}
DEMOS = ("sidewalk", "kerb")


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stats(records):
    counts = {}
    for split in ("train", "val"):
        rows = [r for r in records if r["split"] == split]
        counts[split] = dict(images=len(rows), negatives=sum(not r["boxes"] for r in rows),
                             boxes=sum(len(r["boxes"]) for r in rows),
                             groups=len({r["group"] for r in rows}))
    return counts


def validate(root):
    root = Path(root)
    records = json.loads((root / "manifest.json").read_bytes())["records"]
    if yaml.safe_load((root / "data.yaml").read_bytes()) != DATA or sha(root/"yolo26n.pt") != WEIGHTS_SHA:
        raise ValueError("Dataset definition or base weights changed")
    groups, seen, expected = {}, set(), set()
    for r in records:
        split, key = r["split"], r["id"]
        if (split not in ("train", "val") or groups.setdefault(r["group"], split) != split
                or r["image_sha"] in seen or (r["scene"] in DEMOS and split != "train")):
            raise ValueError(f"Duplicate or split conflict at {key}")
        seen.add(r["image_sha"])
        image = root/"images"/split/(key+".jpg")
        label = root/"labels"/split/(key+".txt")
        expected.update([image, label])
        if sha(image) != r["image_sha"] or sha(label) != r["label_sha"]:
            raise ValueError(f"Damaged pair {key}")
        w, h = r["size"]
        if cv2.imread(str(image)).shape[:2] != (h,w):
            raise ValueError(f"Invalid image {key}")
        lines = label.read_text().splitlines()
        if len(set(lines)) != len(lines) or len(lines) != len(r["boxes"]):
            raise ValueError(f"Box count or duplicates at {key}")
        for line, (_, left, top, right, bottom) in zip(lines, r["boxes"]):
            cl, x, y, dx, dy = map(float, line.split())
            actual = [(x-dx/2)*w, (y-dy/2)*h, (x+dx/2)*w, (y+dy/2)*h]
            if (cl != 0 or not (0 <= left < right <= w and 0 <= top < bottom <= h)
                    or not all(abs(p-q) < 0.001 for p,q in zip(actual,(left,top,right,bottom)))):
                raise ValueError(f"Bad box or normalization at {key}")
    actual = {p for name in ("images","labels") for p in (root/name).rglob("*")
              if p.is_file() and p.suffix != ".cache"}
    if actual != expected or not all(s["boxes"] and s["negatives"] for s in stats(records).values()):
        raise ValueError("Unexpected files or incomplete partitions")
    return records


def iou(a, b):
    area = lambda t: (t[2]-t[0])*(t[3]-t[1])
    overlap = max(0, min(a[2],b[2])-max(a[0],b[0])) * max(0, min(a[3],b[3])-max(a[1],b[1]))
    return overlap/(area(a)+area(b)-overlap)


def match(boxes, predictions, threshold):
    """Greedy descending confidence, one prediction per target, class agnostic."""
    matched = set()
    extra = 0
    for p in sorted(predictions, key=lambda p: -p[4]):
        if p[4] < threshold:
            continue
        score, idx = max(((iou(b[1:],p), i) for i,b in enumerate(boxes) if i not in matched),
                         default=(0,None))
        if score >= 0.50:
            matched.add(idx)
        else:
            extra += 1
    return matched, extra


def diagnose(model, root, rows, size, device=0):
    """Compare full-frame demo JPEGs before augmentation. These are fitting images."""
    rows = [r for r in rows if r["scene"] in DEMOS and r["view"] == "full"]
    raw = {}
    for start in range(0, len(rows), 2):
        group = rows[start:start+2]
        images = [cv2.imread(str(root/"images"/"train"/(r["id"]+".jpg"))) for r in group]
        results = model.predict(images, conf=.10, imgsz=size, device=device, verbose=False, quantize=32)
        for r, result in zip(group, results, strict=True):
            raw[r["id"]] = result.boxes.data.cpu().tolist()
    summary = {}
    for conf in (.10,.25):
        by_scene = {}
        for scene in DEMOS:
            hits, counts, phases, frames, extra = Counter(), Counter(), {}, 0, 0
            for r in rows:
                if r["scene"] != scene:
                    continue
                frames += 1
                matched, fp = match(r["boxes"],raw[r["id"]],conf)
                extra += fp
                phase = phases.setdefault(r["phase"],dict(hits=0,targets=0))
                phase["hits"] += len(matched)
                phase["targets"] += len(r["boxes"])
                counts.update(b[0] for b in r["boxes"])
                hits.update(r["boxes"][i][0] for i in matched)
            by_scene[scene] = dict(frames=frames, targets=sum(counts.values()), hits=sum(hits.values()),
                                   unmatched_predictions=extra, phases=phases,
                                   objects={k:dict(hits=hits[k],targets=v) for k,v in counts.items()})
        summary[f"{conf:.2f}"] = by_scene
    return dict(imgsz=size, iou=.5, confidence=summary, vocabulary=model.names, raw_xyxy_conf_cls=raw)

