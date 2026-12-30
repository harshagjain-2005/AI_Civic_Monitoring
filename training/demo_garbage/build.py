"""Recreate private demo data from pinned local sources. No fitting or downloads."""
import json
import os
import random
import shutil
from pathlib import Path

import cv2
import yaml

from .annotations import (SIDE, KERB, SUPPLEMENT, VAL_IDS, CROPS, ROBOFLOW_IDS,
                          ROBOFLOW_REFINED)
from .demo_data import DATA, DEMOS, diagnose, sha, stats, validate

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/"outputs/garbage_demo"
DATASET = ROOT/"datasets/garbage/civicguard_demo_v1"
MIVIA = ROOT/"datasets/MIVIA-IWDD-500"
ADV = ROOT/"outputs/advanced"
RF = ADV/"boxes"
CLIPS = [
    (317, "40c0628507b3d21e160669a3e51be33510ffbf1cbcb2f5a1a4ef6620f47dd13b", SIDE),
    (381, "951a6ed72819ed36d3ad492c71f4f413f9bfbe03c704c867201cd0cab719cb74", KERB)
]
BASELINE = ROOT/"models/detectors/best.pt"
BASELINE_SHA = "ebed7435bd070229bd93fb6b9f569c226c71a902beb5922b3800940c20437737"


def selected(path, indices, digest):
    if sha(path) != digest:
        raise ValueError(f"Wrong video {path}")
    cap = cv2.VideoCapture(str(path))
    try:
        for i in range(max(indices)+1):
            if not cap.grab():
                raise ValueError(f"Decoder stopped at {path} frame {i}")
            if i in indices:
                ok, im = cap.retrieve()
                if not ok:
                    raise ValueError(f"Undecodable frame {i}")
                yield i,im
    finally:
        cap.release()


def store(rows, img, boxes, *, key, scene, phase, group, source, frame=None,
          crop=None, split="train", view="full"):
    left,top,right,bottom = crop or (0,0,img.shape[1],img.shape[0])
    patch = img[top:bottom,left:right]
    h,w = patch.shape[:2]
    lines, targets = [], []
    for tag,x,y,r,b in boxes:
        if not (left <= x < r <= right and top <= y < b <= bottom):
            raise ValueError(f"Clipped box {key}")
        coords = ((x+r-2*left)/(2*w),(y+b-2*top)/(2*h),(r-x)/w,(b-y)/h)
        lines.append("0 " + " ".join(f"{v:.8f}" for v in coords) + "\n")
        targets.append([tag,x-left,y-top,r-left,b-top])
    jpg = DATASET/"images"/split/(key+".jpg")
    lbl = DATASET/"labels"/split/(key+".txt")
    if not cv2.imwrite(str(jpg),patch,[cv2.IMWRITE_JPEG_QUALITY,96]):
        raise OSError(jpg)
    lbl.write_bytes("".join(lines).encode("ascii"))
    rows.append(dict(id=key, split=split, group=group, scene=scene, frame=frame,
                     phase=phase, view=view, source=source, crop=crop, size=[w,h],
                     boxes=targets, image_sha=sha(jpg), label_sha=sha(lbl)))


def close_view(img, boxes, seed):
    rng = random.Random(seed)
    w = rng.choice([640,768,896,1024])
    h = w*3//4
    x = rng.randint(max(0,max(b[3] for b in boxes)+28-w),
                    min(img.shape[1]-w,min(b[1] for b in boxes)-28))
    y = rng.randint(max(0,max(b[4] for b in boxes)+28-h),
                    min(img.shape[0]-h,min(b[2] for b in boxes)-28))
    return (x,y,x+w,y+h)


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    for folder in ("images","labels"):
        for split in ("train","val"):
            (DATASET/folder/split).mkdir(parents=True,exist_ok=True)
    rows = []
    clips = json.loads((ROOT/"videos/demo_videos/manifest.json").read_bytes())["clips"]
    refs = {r["id"]: r for r in map(json.loads,(MIVIA/"splits/train.jsonl").read_bytes().splitlines())}
    refs[381] = next(r for r in map(json.loads,(MIVIA/"splits/validation.jsonl").read_bytes().splitlines())
                     if r["id"] == 381)
    for k,(vid,digest,labels) in enumerate(CLIPS):
        clip = next(c for c in clips if c.get("sha256")==digest)
        scene = DEMOS[k]
        if clip["source_sha256"] != refs[vid]["sha256"]:
            raise ValueError("Demo provenance changed")
        for j,(i,img) in enumerate(selected(ROOT/clip["local_path"],labels,digest)):
            boxes = labels[i] if not k else [("sack",*b) for b in labels[i]]
            start,end = (163,280) if not k else (43,76)
            phase = "before" if i < start else "during" if i < end else "after"
            key = f"{scene}_{i:04}"
            meta = dict(scene=scene, group=f"iwdd-{refs[vid]['group']}", phase=phase, frame=i,
                        source=dict(file=clip["file"],sha256=digest,original=clip["original_filename"],
                                    prior_development_split=clip["development_split"]))
            store(rows,img,boxes,key=key,**meta)
            if boxes and j%3 != 1 and (not k or i>=41):
                store(rows,img,boxes,key=key+"_detail",view="detail",
                      crop=close_view(img,boxes,vid*1000+i),**meta)
            # Show the landing area empty. Exclude both sacks at their initial position.
            if k and i in (12,37):
                region = (0,370,500,1080) if i==12 else (118,660,926,1080)
                store(rows,img,[],key=key+"_empty",view="empty",crop=region,**meta)
            if not k and i==0:
                store(rows,img,[],key=key+"_empty",view="empty",crop=(330,60,1180,540),**meta)
    for vid in sorted({v for v,i in SUPPLEMENT}):
        r = refs[vid]
        ids = {i for v,i in SUPPLEMENT if v == vid}
        if r["official"] != "train":
            raise ValueError("Non-training video")
        for i,img in selected(MIVIA/r["path"],ids,r["sha256"]):
            boxes = [("sack",*b) for b in SUPPLEMENT[vid,i]]
            store(rows,img,boxes,key=f"iwdd_{vid:04}_{i:04}",scene="additional",
                  group=f"iwdd-{r['group']}",phase="positive" if boxes else "negative",
                  source=dict(file=Path(r["path"]).name,sha256=r["sha256"]), frame=i,
                  split="val" if vid in VAL_IDS else "train", crop=CROPS.get(vid),
                  view="context" if vid in CROPS else "full")
    rf = json.loads((RF/"manifest.json").read_bytes())["records"]
    for idx in ROBOFLOW_IDS:
        r = rf[idx]
        stem = r["sha256"]
        image = RF/"images/train"/(stem+".jpg")
        label = RF/"labels/train"/(stem+".txt")
        if (r["split"] != "train" or r["original_split"]=="test" or sha(image)!=stem
                or sha(label)!=r["annotation_sha256"]):
            raise ValueError("Wrong Roboflow record")
        img = cv2.imread(str(image))
        h,w = img.shape[:2]
        targets = []
        for line in label.read_text().splitlines():
            cl,x,y,dx,dy = map(float,line.split())
            if cl not in (5,6):
                raise ValueError("Unexpected litter class")
            targets.append((round(w*(x-dx/2)),round(h*(y-dy/2)),round(w*(x+dx/2)),round(h*(y+dy/2))))
        boxes = [("packaging",*b) for b in ROBOFLOW_REFINED.get(idx,targets)]
        store(rows,img,boxes,key=f"litter_{idx:04}",scene="packaging",
              group="rf-"+r["group"],phase="positive",
              source=dict(file=r["stem"]+".jpg",sha256=stem,refined=idx in ROBOFLOW_REFINED))
    (DATASET/"data.yaml").write_bytes(yaml.safe_dump(DATA,sort_keys=False).encode())
    shutil.copyfile(ADV/"yolo26n.pt",DATASET/"yolo26n.pt")
    attribution = (
        "CivicGuard controlled demo. Keep this training material private.\n"
        +clips[0]["attribution"]+"\n"+clips[0]["source_project"]+"\n"+clips[0]["license"]+"\n"
        "Selected frames and context crops with new manual boxes. Frame numbers start at zero.\n"
        "Both demonstration clips are used for fitting. Never use this profile for benchmark claims.\n\n"
        +(RF/"ATTRIBUTION.txt").read_text(encoding="utf-8")
        +"\nhttps://creativecommons.org/licenses/by/4.0/\nSelected, re-encoded and relabeled as garbage."
        " Some boxes tightened manually. Original names and hashes are in manifest.json.\n\n"
        "Ultralytics YOLO26n COCO checkpoint. https://docs.ultralytics.com/models/yolo26/\n"
        "See https://www.ultralytics.com/license for Ultralytics licensing terms.\n"
    )
    (DATASET/"ATTRIBUTION.txt").write_bytes(attribution.encode())
    manifest = dict(profile="academic-garbage-demo-v1",zero_based_frames=True,
                    training_only_scenes=list(DEMOS),summary=stats(rows),records=rows)
    (DATASET/"manifest.json").write_bytes(json.dumps(manifest,indent=2).encode())
    print(stats(validate(DATASET)),flush=True)
    return rows


def baseline(rows):
    if sha(BASELINE) != BASELINE_SHA:
        raise ValueError("Expected the original eight-class detector")
    os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false")
    import torch
    from ultralytics import YOLO
    detector = YOLO(str(BASELINE))
    results = dict(weight_sha256=BASELINE_SHA, input_sha256=sha(DATASET/"manifest.json"))
    for size in (640,960):
        out = diagnose(detector,DATASET,rows,size,0 if torch.cuda.is_available() else "cpu")
        results[str(size)] = out
        print(size,out["confidence"]["0.10"],flush=True)
    (DATASET/"baseline.json").write_bytes(json.dumps(results,indent=2).encode())


if __name__ == "__main__":
    baseline(build())

