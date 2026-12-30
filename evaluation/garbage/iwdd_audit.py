"""Verify frozen partitions and check cross-split duplicate frames offline."""
from collections import Counter
import hashlib
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from .iwdd_download import ROOT
from .iwdd_split import check, eligible, EXPOSED


def matrix(images):
    x = np.float32(images.reshape(len(images)*5,-1))
    x -= x.mean(axis=1,keepdims=True)
    x /= np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-5)
    return x


def screen(splits, root):
    partitions = {}
    for key in ("train","validation","test"):
        frames = []
        for row in splits[key]:
            with np.load(root/"audit"/f"vid{row['id']:04}.npz",allow_pickle=False) as a:
                frames.append(a["thumb"].transpose(2,0,1)[:,2:-2,3:-3])
        partitions[key] = np.stack(frames)
    peaks = {}
    for a,b in combinations(partitions,2):
        src,tgt = partitions[a],partitions[b]
        for variant,arr in [("normal",tgt),("mirror",tgt[:,:,:,::-1])]:
            score = float((matrix(src) @ matrix(arr).T).max())
            peaks[f"{a}_{b}_{variant}"] = round(score,5)
            if score>=.85:
                raise ValueError(f"Review potential duplicate views {a} {b} {variant}")
    return peaks


def audit(root):
    folder = root/"splits"
    audit_rows = []
    splits = {}
    summary = json.loads((folder/"summary.json").read_text())
    for key in ("train","validation","test","quarantine"):
        raw = (folder/(key+".jsonl")).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=summary[key]["sha256"]:
            raise ValueError("Changed manifest")
        splits[key] = list(map(json.loads,raw.splitlines()))
    check(splits)
    for part,rows in splits.items():
        for row in rows:
            stem = f"vid{row['id']:04}"
            info = json.loads((root/"audit"/(stem+".json")).read_text())
            if (row["sha256"]!=info["sha256"] or row["label_sha256"]!=info["label_sha256"]
                    or row["official"]!=info["official"] or (part!="quarantine" and info["issues"])):
                raise ValueError("Inconsistent audit record")
            if part=="test" and (row["id"] in EXPOSED or "onset" in row or "event" in row):
                raise ValueError("Previously exposed or unsealed test entry")
            audit_rows.append(info)
    positive = [x for x in audit_rows if x["official"]=="train" and not x["issues"] and x["onset"]>=0]
    return dict(manifests=summary,frames=sum(x["frames"] for x in audit_rows),
                video_bytes=sum(x["size"] for x in audit_rows),
                seconds=round(sum(x["seconds"] for x in audit_rows),3),
                flagged_by_split=dict(Counter(x["official"] for x in audit_rows if x["issues"])),
                issues=dict(Counter(k for x in audit_rows for k in x["issues"])),
                official_train_clean_positive=len(positive),
                original_time_possible=sum(eligible(x,10,10) for x in positive),
                hybrid_time_possible=sum(eligible(x,2,7) for x in positive),
                max_frame_similarity=screen(splits,root))


if __name__=="__main__":
    report = audit(ROOT)
    lock = json.loads(Path(__file__).with_name("iwdd_lock.json").read_text(encoding="utf-8-sig"))
    if lock["manifests"]!=report["manifests"]:
        raise ValueError("Unexpected corpus or split")
    (ROOT/"audit_summary.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
