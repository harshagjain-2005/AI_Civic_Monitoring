"""Single-GPU Ultralytics transfer trial. Input must be the reviewed public package."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil

import numpy as np
import torch
import yaml

BASE_SHA = "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef"


def sha(file):
    with file.open("rb") as handle:
        return hashlib.file_digest(handle,"sha256").hexdigest()


def validate(folder):
    manifest=json.loads((folder/"manifest.json").read_bytes())
    groups={}
    seen=set()
    expected=set()
    classes=manifest["summary"]["classes"]
    for row in manifest["records"]:
        split=row["split"]
        key=row["sha256"]
        if (split not in {"train","val"} or row["original_split"]=="test" or
            groups.setdefault(row["group"],split)!=split or key in seen):
            raise ValueError("Split contamination")
        seen.add(key)
        img=folder/"images"/split/(key+".jpg")
        label=folder/"labels"/split/(key+".txt")
        if sha(img)!=key or sha(label)!=row["annotation_sha256"]:
            raise ValueError("Checksum mismatch")
        expected.add(img)
        lines=label.read_text().splitlines()
        if len(lines)!=row["boxes"]:
            raise ValueError("Annotation count changed")
        for line in lines:
            c,x,y,w,h=map(float,line.split())
            if not (c.is_integer() and 0<=c<len(classes) and 0<w<=1 and 0<h<=1 and
                    w/2-1e-6<=x<=1-w/2+1e-6 and h/2-1e-6<=y<=1-h/2+1e-6):
                raise ValueError("Invalid box")
    actual={f for f in (folder/"images").rglob("*") if f.is_file()}
    if expected!=actual or set(groups.values())!={"train","val"} or sha(folder/"yolo26n.pt")!=BASE_SHA:
        raise ValueError("Unexpected images, empty split or wrong weights")
    return manifest["summary"]


def fit(folder,output,epochs=35,size=640,batch=0,resume=False):
    if not torch.cuda.is_available():
        raise RuntimeError("Select a GPU runtime")
    summary=validate(folder)
    output.mkdir(parents=True,exist_ok=resume)
    os.environ.update(YOLO_CONFIG_DIR=str(output/"settings"),YOLO_OFFLINE="true",
                      YOLO_AUTOINSTALL="false",WANDB_DISABLED="true")
    from ultralytics import YOLO, settings
    import ultralytics.utils as utils
    utils.WEIGHTS_DIR=folder
    settings.update({k:False for k in ("sync","wandb","comet","clearml","dvc","mlflow","raytune","hub")
                     if k in settings})
    data=output/"dataset.yaml"
    data.write_text(yaml.safe_dump(dict(path=folder.as_posix(),train="images/train",
                                          val="images/val",names=summary["classes"])))
    run=output/"fit"
    last=run/"weights/last.pt"
    best=run/"weights/best.pt"
    config=dict(epochs=epochs,imgsz=size,batch=batch or max(2,min(16,int(torch.cuda.mem_get_info()[0]/2**30))),
                seed=317,device=0,workers=0,amp=True,cache=False,deterministic=True,patience=7,
                optimizer="AdamW",lr0=.001,weight_decay=.001,cos_lr=True,warmup_epochs=1.,
                mosaic=.45,close_mosaic=min(5,epochs//3),mixup=0.,save=True,plots=False,
                project=str(output),name="fit",verbose=False,exist_ok=True)
    marker=output/"input.sha256"
    if resume:
        if marker.read_text()!=sha(folder/"manifest.json") or not last.exists():
            raise ValueError("No matching interrupted run")
        if not (output/"completed").exists():
            YOLO(last).train(resume=True,device=0,data=str(data))
    else:
        marker.write_text(sha(folder/"manifest.json"))
        (output/"settings.json").write_text(json.dumps(config,indent=2))
        YOLO(folder/"yolo26n.pt").train(data=str(data),**config)
    (output/"completed").write_text(sha(best))
    model=YOLO(best)
    if model.task!="detect" or list(model.names.values())!=summary["classes"]:
        raise ValueError("Wrong detector architecture or vocabulary")
    settings_used=json.loads((output/"settings.json").read_bytes())
    metrics=model.val(data=str(data),split="val",imgsz=settings_used["imgsz"],device=0,
                      batch=settings_used["batch"],workers=0,plots=False,verbose=False,
                      project=str(output),name="best_validation",exist_ok=True)
    export=output/"export"
    export.mkdir(exist_ok=True)
    shutil.copyfile(best,export/"best.pt")
    shutil.copyfile(run/"results.csv",export/"results.csv")
    with (run/"results.csv").open(encoding="utf-8-sig") as f:
        hist=[{k.strip():float(v) for k,v in r.items()} for r in csv.DictReader(f)]
    curves=[]
    for title,c in zip(metrics.curves,metrics.curves_results):
        x,y,xlabel,ylabel=c
        curves.append(dict(title=title,xlabel=xlabel,ylabel=ylabel,x=np.asarray(x).tolist(),y=np.asarray(y).tolist()))
    (export/"curves.json").write_text(json.dumps(curves,allow_nan=False))
    result=dict(model="YOLO26n",checkpoint_sha256=sha(best),input=marker.read_text(),dataset=summary,
                epochs=len(hist),best_map_epoch=max(hist,key=lambda r:r["metrics/mAP50-95(B)"])["epoch"],
                settings=settings_used,peak_mib=torch.cuda.max_memory_allocated()/2**20,
                validation={k:float(v) for k,v in metrics.results_dict.items()},
                gpu=torch.cuda.get_device_name(),torch=str(torch.__version__))
    (export/"results.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(result["validation"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("dataset",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--epochs",type=int,default=35)
    p.add_argument("--size",type=int,default=640)
    p.add_argument("--batch",type=int,default=0)
    p.add_argument("--resume",action="store_true")
    args=p.parse_args()
    fit(args.dataset.resolve(),args.output.resolve(),args.epochs,args.size,args.batch,args.resume)

