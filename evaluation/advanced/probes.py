"""Paired proposal coverage and post-warmup cost. No incident thresholds fitted here."""
import json
from pathlib import Path
import os
import numpy as np
from evaluation.garbage.stage1_probes import samples, probe, digest

ROOT=Path("outputs/advanced")
MODELS={"original":(Path("models/detectors/best.pt"),
                    "ebed7435bd070229bd93fb6b9f569c226c71a902beb5922b3800940c20437737"),
        "trial":(ROOT/"detector/export/best.pt",
                 "fc720b56ffec6dacc33f02bf716e13f2d2e66324530a816be824b734a1375886")}


def compare():
    os.environ.update(YOLO_CONFIG_DIR=str(ROOT.resolve()), YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false")
    from ultralytics import YOLO
    models={}
    for name,(path,sha) in MODELS.items():
        if digest(path)!=sha:
            raise ValueError("Unexpected checkpoint")
        models[name]=YOLO(path)
        print(name,models[name].names)
    rows=[]
    modes=["640","1280","tiles"]
    for i,(frame,target,meta) in enumerate(samples()):
        for n in list(models)[::1 if i%2 else -1]:
            row=dict(meta,model=n)
            for mode in modes[i%3:]+modes[:i%3]:
                if not i:
                    probe(models[n],frame,target,mode)
                row[mode]=probe(models[n],frame,target,mode)
            rows.append(row)
    if len(rows)!=58:
        raise ValueError("Incomplete targets")
    summary={}
    for n in models:
        selected=[r for r in rows if r["model"]==n]
        for mode in modes:
            summary[n+"_"+mode]=dict(hits=sum(int(r[mode]["best"][0]>=.3) for r in selected),
                proposals=sum(r[mode]["proposals"] for r in selected),
                p50_p95_ms=np.percentile([r[mode]["ms"] for r in selected],[50,95]).tolist())
    print(summary)
    payload=json.dumps(dict(summary=summary,samples=rows),indent=1)
    with (ROOT/"probes.json").open("x") as f:
        f.write(payload)


if __name__=="__main__":
    compare()
