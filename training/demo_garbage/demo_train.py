"""Colab entry point. GPU training is opt-in via the generated notebook."""
import argparse
import csv
import json
import os
from pathlib import Path
import shutil

import yaml

if __package__:
    from .demo_data import diagnose, sha, stats, validate
else:
    from demo_data import diagnose, sha, stats, validate

FILES = {"last.pt": "weights/last.pt", "best.pt": "weights/best.pt", "results.csv": "results.csv"}


def dump(path, data):
    tmp = path.with_name(path.name+".new")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def copy_checked(source, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp = dest.with_name(dest.name+".new")
    shutil.copyfile(source,tmp)
    expected = sha(source)
    if sha(tmp) != expected:
        raise IOError(f"Copy verification failed for {dest}")
    tmp.replace(dest)
    return expected


class Snapshots:
    """Keep two optimizer-bearing epochs. Commit metadata only after all three files."""
    def __init__(self, drive, fingerprint):
        self.drive = drive
        self.fingerprint = fingerprint
        self.slot = None

    def restore(self, run):
        choices = []
        for slot in (0,1):
            folder = self.drive/f"snapshot-{slot}"
            marker = folder/"state.json"
            if not marker.exists():
                continue
            try:
                state = json.loads(marker.read_bytes())
                if state["dataset"] != self.fingerprint:
                    raise RuntimeError("Use a new run name for a different training package")
                if all(sha(folder/name) == state["sha"][name] for name in FILES):
                    choices.append((state["epoch"],slot,state))
            except (OSError,ValueError,KeyError):
                continue
        if not choices:
            if any((self.drive/f"snapshot-{i}/state.json").exists() for i in (0,1)):
                raise RuntimeError("No intact checkpoint. Inspect Drive or choose a new RUN_NAME.")
            return None
        _,self.slot,state = max(choices)
        for name,rel in FILES.items():
            copy_checked(self.drive/f"snapshot-{self.slot}"/name,run/rel)
        print("Restored verified epoch",state["epoch"])
        return state

    def save(self, trainer):
        slot = 0 if self.slot != 0 else 1
        folder = self.drive/f"snapshot-{slot}"
        inputs = {"last.pt":Path(trainer.last),"best.pt":Path(trainer.best),"results.csv":Path(trainer.csv)}
        hashes = {name:copy_checked(src,folder/name) for name,src in inputs.items()}
        epoch = trainer.epoch+1
        dump(folder/"state.json", dict(dataset=self.fingerprint,sha=hashes,epoch=epoch,
                                      done=bool(trainer.stop or epoch >= trainer.epochs)))
        self.slot = slot
        print(f"Drive checkpoint saved at epoch {epoch}",flush=True)


def config(work, free_gib):
    batch = 8 if free_gib >= 18 else 4 if free_gib >= 8 else 2
    return dict(project=str(work),name="fit",exist_ok=True,epochs=70,patience=14,
                batch=batch,imgsz=960,device=0,workers=2,cache=False,amp=True,
                seed=317,deterministic=True,optimizer="AdamW",lr0=0.001,
                cos_lr=True,warmup_epochs=2.0,weight_decay=0.0005,
                mosaic=0.10,close_mosaic=8,mixup=0.0,scale=0.22,translate=0.10,
                degrees=3.0,fliplr=0.5,flipud=0.0,hsv_h=0.01,hsv_s=0.36,hsv_v=0.28,
                save=True,plots=False,val=True,verbose=False)


def train(root, drive, rows):
    if not (Path("/content/drive/MyDrive").is_dir()
            and drive.is_relative_to(Path("/content/drive/MyDrive"))):
        raise RuntimeError("Use the notebook to mount Google Drive before training.")
    os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false",WANDB_DISABLED="true",
                      CUBLAS_WORKSPACE_CONFIG=":4096:8")
    import numpy as np
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Select a Colab GPU runtime and run all again.")
    import ultralytics
    from ultralytics import YOLO,settings
    import ultralytics.utils as utils
    from ultralytics.utils.torch_utils import strip_optimizer
    utils.WEIGHTS_DIR = root
    settings.update({k:False for k in ("sync","wandb","comet","clearml","dvc","mlflow","raytune","hub")
                     if k in settings})
    drive.mkdir(exist_ok=True,parents=True)
    fingerprint = sha(root/"manifest.json")
    work = root.parent/"work"/drive.name
    work.mkdir(parents=True,exist_ok=True)
    data = work/"dataset.yaml"
    spec = yaml.safe_load((root/"data.yaml").read_bytes())
    data.write_text(yaml.safe_dump(dict(path=root.as_posix(),**spec)))
    run = work/"fit"
    snapshots = Snapshots(drive,fingerprint)
    state = snapshots.restore(run)
    cfg = config(work,torch.cuda.mem_get_info()[0]/2**30)
    if state is None:
        # A disconnect during epoch one leaves no committed training state.
        if run.exists():
            import time
            run.rename(work/f"incomplete-{time.time_ns()}")
        dump(drive/"settings.json",cfg)
    if not state or not state["done"]:
        start = run/"weights/last.pt" if state else root/"yolo26n.pt"
        model = YOLO(str(start))
        model.add_callback("on_model_save", snapshots.save)
        if state:
            model.train(resume=True,data=str(data),device=0,batch=cfg["batch"],workers=cfg["workers"])
        else:
            model.train(data=str(data),**cfg)
        del model
        torch.cuda.empty_cache()
        state = snapshots.restore(run)
        if not state or not state["done"]:
            raise RuntimeError("Training did not finish. Rerun to resume the last saved epoch.")
    # The snapshots retain optimizer state. Strip only a local export copy.
    candidate = work/"best.pt"
    copy_checked(run/"weights/best.pt",candidate)
    strip_optimizer(candidate)
    best = YOLO(str(candidate))
    if best.task != "detect" or best.names != {0:"garbage"}:
        raise ValueError("Unexpected model or class mapping")
    export = drive/"export"
    export.mkdir(exist_ok=True)
    digest = copy_checked(candidate,export/"best.pt")
    (export/"best.sha256").write_text(digest+"  best.pt\n")
    copy_checked(run/"results.csv",export/"results.csv")
    print("Selected checkpoint in Drive",export/"best.pt",digest,flush=True)
    metrics = best.val(data=str(data),split="val",imgsz=960,batch=cfg["batch"],device=0,
                       workers=2,plots=False,verbose=False,project=str(work),
                       name="best_validation",exist_ok=True)
    with (run/"results.csv").open(encoding="utf-8-sig") as f:
        hist = [{k.strip():float(v) for k,v in r.items()} for r in csv.DictReader(f)]
    curves = []
    for title,curve in zip(metrics.curves,metrics.curves_results):
        x,y,xlabel,ylabel = curve
        curves.append(dict(title=title,xlabel=xlabel,ylabel=ylabel,
                           x=np.asarray(x).tolist(),y=np.atleast_2d(y).tolist()))
    dump(export/"curves.json",curves)
    report = dict(profile="academic-garbage-demo-v1",model="YOLO26n",dataset=stats(rows),
                  checkpoint_sha256=digest,input=fingerprint,epochs=len(hist),
                  best_map_epoch=max(hist,key=lambda r:r["metrics/mAP50-95(B)"])["epoch"],
                  validation={k:float(v) for k,v in metrics.results_dict.items()},
                  gpu=torch.cuda.get_device_name(),torch=str(torch.__version__),
                  ultralytics=ultralytics.__version__,settings=json.loads((drive/"settings.json").read_bytes()))
    dump(export/"results.json",report)
    # Compare the same unaugmented full frames as the local baseline.
    # This output is purely a rehearsal check. It never affects checkpoint selection.
    diagnostic = diagnose(best,root,rows,960,0)
    dump(export/"demo_rehearsal.json",diagnostic)
    print("Demo training frames only",diagnostic["confidence"]["0.25"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset",type=Path)
    parser.add_argument("drive",type=Path,nargs="?")
    parser.add_argument("--check-only",action="store_true")
    args = parser.parse_args()
    root = args.dataset.resolve()
    records = validate(root)
    print("Verified",stats(records),flush=True)
    if not args.check_only:
        if args.drive is None:
            parser.error("Pass the mounted Google Drive output folder")
        train(root,args.drive.resolve(),records)

