"""Re-associate validation proposals. Diagnostics only, without pose or event scoring."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import numpy as np

from .fixtures import catalog
from garbage_monitoring.config import settings
from garbage_monitoring.vision import WasteDetector


def sweep(folder):
    os.environ.update(YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false",CIVICGUARD_GARBAGE_DEVICE="cpu")
    from ultralytics.engine.results import Boxes
    cfg=settings()
    result={}
    for high,new,match,seconds in ((.25,.45,.80,None),(.20,.35,.83,.75),(.15,.25,.85,1.)):
        totals = Counter()
        for name,clip in catalog().items():
            if clip["split"]!="validation":
                continue
            path=folder/Path(name).stem
            report=json.loads(path.with_suffix(".json").read_text())
            if report["sha256"]!=clip["sha256"]:
                raise ValueError("Mismatched trace source")
            trace=json.loads(path.with_suffix(".trace").read_text())
            if len(trace)!=report["frames"]:
                raise ValueError("Incomplete trace")
            width,height=map(int,clip["resolution"].split("x"))
            labels=sorted({b["label"] for _,_,items in trace for b in items})
            params=dict(cfg,high_threshold=high,new_track_threshold=new,match_threshold=match)
            params.pop("lost_seconds",None)
            if seconds:
                params["lost_seconds"]=seconds
            detector=WasteDetector(params)
            tracks={}
            for t,_,items in trace:
                rows=[[ *b["bbox"], b["confidence"], labels.index(b["label"])] for b in items]
                boxes=Boxes(np.asarray(rows,np.float32).reshape(-1,6),(height,width))
                detector._advance_clock(t)
                for b in detector.associate(boxes,None,labels):
                    if b["id"] is not None:
                        totals["assigned"]+=1
                        totals["low_links"]+=int(b["confidence"]<high)
                        tracks.setdefault(b["id"],[]).append(t)
            totals["tracks"]+=len(tracks)
            totals["singleton"]+=sum(len(times)==1 for times in tracks.values())
            totals["span_ge_1s"]+=sum(times[-1]-times[0]>=1 for times in tracks.values())
        result[f"{high}/{new}/{match}/{seconds}"]=dict(totals)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    print(json.dumps(sweep(parser.parse_args().folder),indent=2))
