"""Opt-in local detector fine-tuning from reviewed YOLO boxes. Never reads test pixels."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import cv2
import numpy as np
import yaml

WEIGHT = Path("models/detectors/best.pt")
EXPECTED = "ebed7435bd070229bd93fb6b9f569c226c71a902beb5922b3800940c20437737"
NAMES = ["can","lifesaver","mask","plasticbottle","plasticbottlecap","plasticcover",
         "thermocoal","wood","garbage_bag","bulky_waste"]


def prepare(manifest, out):
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    groups, seen, fingerprints, records = {}, set(), [], []
    positives = set()
    for row in data["frames"]:
        split = row["split"]
        if split not in ("train","val","test") or not row.get("scene") or not row.get("source"):
            raise ValueError("Expected split, scene and source")
        for key in ("scene","source"):
            if groups.setdefault((key,row[key]),split) != split:
                raise ValueError("Camera or source leakage")
        if row["sha256"] in seen:
            raise ValueError("Duplicate frame")
        seen.add(row["sha256"])
        if split == "test":
            continue
        if not row.get("permission") or row.get("training_allowed") is not True or row.get("reviewed") is not True:
            raise ValueError("Require explicit permission and complete reviewed boxes")
        image, label = (manifest.parent/row[k] for k in ("image","label"))
        if image.suffix.lower() not in (".jpg",".jpeg",".png") or hashlib.sha256(image.read_bytes()).hexdigest()!=row["sha256"]:
            raise ValueError("Unexpected image")
        img = cv2.imread(str(image),cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise ValueError("Unreadable image")
        small = cv2.resize(img,(9,8),interpolation=cv2.INTER_AREA)
        bits = np.packbits(small[:,1:] > small[:,:-1])
        dhash = int.from_bytes(bits.tobytes(),"big")
        if any(other!=split and (dhash^prior).bit_count()<=4 for other,prior in fingerprints):
            raise ValueError("Potential train/val near duplicate. Review camera grouping")
        fingerprints.append((split,dhash))
        if label.suffix.lower() != ".txt":
            raise ValueError("Expected reviewed YOLO label file")
        for line in label.read_text().splitlines():
            c,x,y,w,h = map(float,line.split())
            if not (c.is_integer() and 0<=c<len(NAMES) and w>0 and h>0
                    and w/2<=x<=1-w/2 and h/2<=y<=1-h/2):
                raise ValueError(f"Invalid YOLO box in {label}")
            positives.add(split)
        records.append((split,image,label,row["sha256"]))
    if positives != {"train","val"}:
        raise ValueError("Need labeled objects in both train and validation")
    out.mkdir(parents=True,exist_ok=False)
    for split,image,label,stem in records:
        for sub,path in (("images",image),("labels",label)):
            folder=out/sub/split
            folder.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,folder/(stem+(image.suffix.lower() if sub=="images" else ".txt")))
    target=out/"data.yaml"
    target.write_text(yaml.safe_dump(dict(path=out.resolve().as_posix(),train="images/train",
                                         val="images/val",names=NAMES)))
    (out/"manifest.sha256").write_text(hashlib.sha256(manifest.read_bytes()).hexdigest())
    return target


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("manifest",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--train",action="store_true")
    p.add_argument("--device",default="0")
    args=p.parse_args()
    target=prepare(args.manifest,args.output)
    print(target)
    if args.train:
        if hashlib.sha256(WEIGHT.read_bytes()).hexdigest()!=EXPECTED:
            raise ValueError("Original checkpoint hash mismatch")
        os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false",YOLO_CONFIG_DIR=str(args.output.resolve()))
        from ultralytics import YOLO, settings
        settings.update({"sync":False,"wandb":False,"comet":False,"mlflow":False,"clearml":False,
                         "dvc":False,"raytune":False})
        YOLO(str(WEIGHT)).train(data=str(target.resolve()),epochs=15,batch=2,imgsz=640,workers=0,
                                seed=37,deterministic=True,amp=False,device=args.device,patience=5,
                                project=str(args.output.resolve()),name="pilot",exist_ok=False)
