"""Offline, manifest-locked feature extraction. Never loads public test entries."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

import cv2
import numpy as np

from garbage_monitoring.video_features import Encoder, HASHES, MODELS, Window, VERSION, digest

ROOT = Path("datasets/MIVIA-IWDD-500")
CACHE = Path("outputs/iwdd_training")/VERSION
LOCK = Path(__file__).resolve().parents[1] / "evaluation" / "garbage" / "iwdd_lock.json"


def corpus():
    manifests = json.loads(LOCK.read_text())["manifests"]
    rows = []
    groups = {}
    seen = set()
    for split in ("train","validation"):
        source = ROOT/"splits"/(split+".jsonl")
        if digest(source)!=manifests[split]["sha256"]:
            raise ValueError("Locked manifest mismatch")
        for x in map(json.loads,source.read_text().splitlines()):
            stem = f"vid{x['id']:04}"
            if (x["official"]!="train" or x["path"]!=f"train/videos/{stem}.mp4"
                    or x["label"]!=f"train/labels/{stem}.json" or x["reasons"]
                    or groups.setdefault(x["group"],split)!=split or x["sha256"] in seen):
                raise ValueError("Unsafe source or group leakage")
            seen.add(x["sha256"])
            meta = json.loads((ROOT/"audit"/(stem+".json")).read_text())
            if meta["sha256"]!=x["sha256"] or digest(ROOT/x["label"])!=x["label_sha256"]:
                raise ValueError("Audit or label changed")
            rows.append(dict(x,split=split,stem=stem,seconds=meta["seconds"],frames=meta["frames"]))
    return rows


def decode(row):
    path = ROOT/row["path"]
    if digest(path)!=row["sha256"]:
        raise ValueError(f"Source changed {path}")
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    sampler = Window()
    t,frames = [],[]
    try:
        for i in range(row["frames"]):
            if not cap.grab():
                raise ValueError(f"Short decode {path}")
            now = i/fps
            if sampler.due is not None and now+1e-6<sampler.due:
                continue
            ok,frame = cap.retrieve()
            if not ok:
                raise ValueError(f"Failed decode {path}")
            pair = sampler.push(now,frame)
            if pair is not None:
                center,window = pair
                t.append([center,now])
                frames.append(window)
    finally:
        cap.release()
    return row,np.array(t,dtype=np.float64).reshape(-1,2),frames


def cache_file(row,name):
    return CACHE/name/(row["stem"]+".npz")


def load(row,name):
    with np.load(cache_file(row,name),allow_pickle=False) as d:
        if str(d["src"])!=row["sha256"] or str(d["model"])!=HASHES[name] or str(d["version"])!=VERSION:
            raise ValueError("Stale feature cache")
        return d["times"], d["features"].astype(np.float32)


def main():
    import torch
    parser = argparse.ArgumentParser()
    parser.add_argument("--device",default="cuda:0")
    parser.add_argument("--batch",type=int,default=8)
    parser.add_argument("--models",nargs="+",choices=HASHES,default=list(HASHES))
    parser.add_argument("--download",action="store_true",help="Fetch missing pinned TorchVision weights only")
    args = parser.parse_args()
    if args.download:
        MODELS.mkdir(parents=True,exist_ok=True)
        for name in args.models:
            sha = HASHES[name]
            path = MODELS/f"{name}-{sha[:8]}.pth"
            if not path.exists():
                torch.hub.download_url_to_file("https://download.pytorch.org/models/"+path.name,
                                               str(path),hash_prefix=sha,progress=False)
            if digest(path)!=sha:
                raise ValueError("Unexpected checkpoint hash")
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    enc = {name:Encoder(name,args.device) for name in args.models}
    rows = corpus()
    pending = []
    for row in rows:
        row["todo"] = []
        for name in enc:
            if cache_file(row,name).exists():
                load(row,name)
            else:
                row["todo"].append(name)
        if row["todo"]:
            pending.append(row)
    print(len(pending),"clips remaining",flush=True)
    start = time.monotonic()
    total = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {}
        for i in range(len(pending)):
            for k in range(i,min(i+3,len(pending))):
                if k not in futures:
                    futures[k] = pool.submit(decode,pending[k])
            row,t,frames = futures.pop(i).result()
            total += len(t)
            for name in row["todo"]:
                batches = [enc[name].encode(frames[j:j+args.batch]) for j in range(0,len(t),args.batch)]
                feats = np.concatenate(batches) if batches else np.empty((0,3072),np.float32)
                if not np.isfinite(feats).all():
                    raise ValueError("Non-finite features")
                file = cache_file(row,name)
                file.parent.mkdir(parents=True,exist_ok=True)
                tmp = file.with_suffix(".tmp")
                with tmp.open("wb") as out:
                    np.savez(out,src=row["sha256"],model=HASHES[name],version=VERSION,times=t,features=feats)
                tmp.replace(file)
            if i%10==0 or i==len(pending)-1:
                print(i+1,row["stem"],total,"windows",round(time.monotonic()-start,1),"s",
                      round(torch.cuda.max_memory_allocated()/2**20),"MiB",flush=True)


if __name__=="__main__":
    main()
