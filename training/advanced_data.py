"""Build cloud inputs exclusively from public image exports or locked IWDD features."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path
import re
import shutil

import cv2
import numpy as np
import yaml

from garbage_monitoring.video_features import digest, HASHES, LOCAL_VERSION

BASE = Path("outputs/advanced")
IMAGES = Path("datasets/garbage/litter.v1i.yolov8")
# Whole filename collections held out, without touching the vendor test split.
HELD = {"b","prepared","Screenshot","Monitoring"}
NAMES = ["can","lifesaver","mask","plasticbottle","plasticbottlecap","plasticcover","thermocoal","wood"]


def dump(path,data):
    with path.open("x",encoding="utf-8") as f:
        json.dump(data,f,indent=1,allow_nan=False)


def boxes(text,flags=None):
    rows=[]
    if flags is None:
        flags=Counter()
    for line in text.splitlines():
        if not line.strip():
            continue
        c,*coords=map(float,line.split())
        if len(coords)==4:
            x,y,w,h=coords
            rect=[x-w/2,y-h/2,x+w/2,y+h/2]
        elif len(coords)>=6 and len(coords)%2==0:
            poly=np.asarray(coords).reshape(-1,2)
            if not cv2.contourArea(poly.astype(np.float32))>0:
                raise ValueError("Degenerate polygon")
            rect=[*poly.min(0),*poly.max(0)]
            flags["polygons_to_boxes"]+=1
        else:
            raise ValueError("Invalid YOLO shape")
        if not (c.is_integer() and 0<=c<len(NAMES) and np.isfinite(rect).all()
                and min(rect)>=-.0001 and max(rect)<=1.0001):
            raise ValueError("Invalid YOLO box")
        if min(rect)<-1e-9 or max(rect)>1+1e-9:
            flags["clipped_rounding"]+=1
        a,b,u,v=map(float,np.clip(rect,0,1))
        if a>=u or b>=v:
            raise ValueError("Degenerate box")
        rows.append((int(c),(a+u)/2,(b+v)/2,u-a,v-b))
    if len(rows)!=len(set(rows)):
        raise ValueError("Duplicate annotation")
    return rows


def objects(out):
    assert yaml.safe_load((IMAGES/"data.yaml").read_text())["names"]==NAMES
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    flags=Counter()
    small=Counter()
    labels=defaultdict(Counter)
    skipped=[]
    # Reject identical or visually very close frames. Prioritize the vendor test, then validation.
    records=[]
    for path in sorted(IMAGES.glob("*/images/*.jpg")):
        old=path.parent.parent.name
        family=re.split(r"\d|[_-]",path.name)[0] or "numeric"
        split="test" if old=="test" else "val" if family in HELD else "train"
        records.append((("test","val","train").index(split),path,old,family,split))
    seen={}
    for _,path,old,group,split in sorted(records):
        target=path.parent.parent/"labels"/(path.stem+".txt")
        sha=digest(path)
        gray=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
        try:
            if gray is None or not target.exists():
                raise ValueError("Unreadable image or missing label")
            ann=boxes(target.read_text(encoding="utf-8-sig"),flags)
        except ValueError as error:
            flags[str(error)]+=1
            skipped.append(dict(sha256=sha,reason=str(error)))
            continue
        if not ann:
            flags["empty"]+=1
        thumb=cv2.resize(gray,(9,8),interpolation=cv2.INTER_AREA)
        fingerprint=int.from_bytes(np.packbits(thumb[:,1:]>thumb[:,:-1]).tobytes(),"big")
        match=next((v for k,v in seen.items() if (fingerprint^k).bit_count()<=4),None)
        if match:
            kind="exact" if match[0]==sha else "possible_near"
            flags[kind]+=1
            if match[1]!=old:
                flags["cross_vendor_split"]+=1
            skipped.append(dict(sha256=sha,reason=kind,similar=match[0]))
            continue
        seen[fingerprint]=(sha,old)
        if split=="test":
            continue
        h,w=gray.shape
        for c,_,_,bw,bh in ann:
            labels[split][NAMES[c]]+=1
            if bw*w*bh*h*(640/max(w,h))**2<32**2:
                small[split]+=1
        row=dict(sha256=sha,source_label_sha256=digest(target),group=group,split=split,
                 original_split=old,stem=path.stem,width=w,height=h,boxes=len(ann))
        for folder,src in (("images",path),("labels",target)):
            dest=out/folder/split/(sha+src.suffix)
            dest.parent.mkdir(parents=True,exist_ok=True)
            if folder=="images":
                shutil.copyfile(src,dest)
            else:
                dest.write_text("".join(" ".join(map(str,r))+"\n" for r in ann))
                row["annotation_sha256"]=digest(dest)
        rows.append(row)
    summary=dict(source="https://universe.roboflow.com/akash-my5s0/litter-vw3ru-h7yrt",
        version="litter v1, local export dated May 6 2026",license="CC BY 4.0 per README.dataset.txt",
        classes=NAMES,annotation="YOLO normalized center width height",original=len(records),
        group_holdout=sorted(HELD),counts=Counter(x["split"] for x in rows),labels=dict(labels),
        small_at_640=small,screen=flags,limitations="Filename families proxy for source. Test images audited only for de-duplication. Static labels cannot establish a disposal.")
    print(summary,flush=True)
    dump(out/"manifest.json",dict(summary=summary,records=rows))
    dump(out.parent/(out.name+"_screen.json"),dict(summary=summary,excluded=skipped))
    shutil.copyfile(IMAGES/"README.dataset.txt",out/"ATTRIBUTION.txt")
    shutil.copyfile(BASE/"yolo26n.pt",out/"yolo26n.pt")


def temporal(out):
    import torch
    from training.iwdd_features import corpus, load, LOCK
    from training.stage3_features import load as local
    from garbage_monitoring.video_features import MODELS, VERSION
    out.mkdir(parents=True,exist_ok=False)
    records=[]
    for row in corpus():
        stem=row["stem"]
        if row["split"]=="train":
            times,x=load(row,"mc3_18")
        else:
            with np.load(Path("outputs/stage1/windows")/(stem+".npz"),allow_pickle=False) as archive:
                assert str(archive["version"])==VERSION and str(archive["model"])==HASHES["mc3_18"]
                assert str(archive["src"])==row["sha256"]
                times,x=archive["times"][::2],archive["features"][::2]
        t,z=local(BASE.parent/"stage3/crops"/(stem+".npz"),row)
        assert np.array_equal(times,t) and x.shape==z.shape==(len(t),3072)
        features=np.stack([x,z],axis=1).astype(np.float16)
        assert np.isfinite(features).all()
        filename=stem+".npz"
        with (out/filename).open("xb") as f:
            np.savez_compressed(f,features=features,times=t)
        fields=("stem","group","split","sha256","label_sha256","onset","event","day","light","seconds")
        records.append(dict({k:row[k] for k in fields},windows=len(t),file=filename,digest=digest(out/filename)))
    # Only the verified Kinetics output projection. No source pixels or private recordings.
    path=MODELS/"mc3_18-a90a0ba3.pth"
    assert digest(path)==HASHES["mc3_18"]
    enc=torch.load(path,weights_only=True,map_location="cpu")
    torch.save({k:enc["fc."+k] for k in ("weight","bias")},out/"projection.pt")
    summary=dict(source="https://github.com/MiviaLab/IllegalWasteDumping",license="research use only, verify permission before transferring derived data",
                 annotation="binary video label and first onset in seconds",classes=["normal","dynamic dumping","static dumping"],
                 manifest=digest(LOCK),projection=digest(out/"projection.pt"),encoder=HASHES["mc3_18"],
                 version=LOCAL_VERSION,windows=sum(r["windows"] for r in records),
                 counts=Counter(r["split"] for r in records),limitations="One timestamp, incomplete camera IDs. No test or quarantine examples.")
    print(summary)
    dump(out/"manifest.json",dict(summary=summary,records=records))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("kind",choices=("objects","temporal"))
    parser.add_argument("dest",type=Path)
    args=parser.parse_args()
    (objects if args.kind=="objects" else temporal)(args.dest)

