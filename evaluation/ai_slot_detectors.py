"""Compare CUDA calls with identical detector inputs, excluding I/O and tracking."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import time
import cv2
import numpy as np
from evaluation.ai_slots import setup,stats


def main(tag):
    dp,root,clips=setup(tag)
    import torch
    images=[]
    for clip in clips:
        if clip["category"]!="garbage_throwing":
            continue
        cap=cv2.VideoCapture(clip["local_path"])
        cap.set(cv2.CAP_PROP_POS_FRAMES,cap.get(cv2.CAP_PROP_FRAME_COUNT)//2)
        ok,img=cap.read()
        assert ok
        images.append(img)
        cap.release()
    pairs=[dp._create_isolated_model_pair()[:2] for _ in images]
    def infer(idx,frames):
        waste,actor=pairs[idx]
        a=actor.predict(frames,conf=dp._COCO_CALL_CONFIDENCE,device="0",verbose=False)
        b=waste.predict(frames,conf=dp.disposal.cfg["detection_floor"],imgsz=dp.disposal.cfg["imgsz"],quantize=32,device="0",verbose=False)
        return [(len(x.boxes.cpu()),len(y.boxes.cpu())) for x,y in zip(a,b)]
    pools=[ThreadPoolExecutor(1) for _ in images]
    def independent():
        jobs=[p.submit(infer,i,[images[i]]) for i,p in enumerate(pools)]
        return [j.result()[0] for j in jobs]
    def serial():
        return [infer(0,[im])[0] for im in images]
    def batch():
        return infer(0,images)
    for fn in (serial,batch,independent):
        print(fn.__name__,fn(),flush=True)
    raw={}
    for n in range(12):
        order=[serial,batch,independent]
        for fn in order[n%3:]+order[:n%3]:
            start=time.perf_counter()
            fn()
            raw.setdefault(fn.__name__,[]).append((time.perf_counter()-start)*1000)
    for p in pools:
        p.shutdown()
    report={k:stats(v) for k,v in raw.items()}
    print(report,flush=True)
    (root/"detectors.json").write_text(json.dumps(dict(raw_ms=raw,pair_ms=report),indent=2))


if __name__=="__main__":
    import sys
    main(sys.argv[1])
