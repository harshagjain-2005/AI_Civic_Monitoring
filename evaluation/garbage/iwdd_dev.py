"""Offline replay on the locked 60-clip development split only."""
import argparse
from collections import Counter
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile

from .iwdd import summarize, verify
from .iwdd_download import ROOT
from .replay import isolate, replay

LOCK = "f54e8ad714faeade296f1107c00ab8bcc524fb6753abcda3ee20b7bc9499e0ca"


def load_dev(root=ROOT):
    raw = (root/"splits"/"validation.jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=LOCK:
        raise ValueError("Development split differs from the locked manifest")
    catalog = json.loads((root/"official.json").read_text())
    rows = list(map(json.loads,raw.splitlines()))
    for x in rows:
        name = f"vid{x['id']:04}"
        if (x["official"]!="train" or x["reasons"] or x["path"]!=f"train/videos/{name}.mp4"
                or x["label"]!=f"train/labels/{name}.json" or catalog[name+".mp4"]["split"]!="train"):
            raise ValueError("Unexpected development source")
        for key,sha in [("path","sha256"),("label","label_sha256")]:
            if hashlib.sha256((root/x[key]).read_bytes()).hexdigest()!=x[sha]:
                raise ValueError(f"Changed file {x[key]}")
    return rows


def instrument(trace, gates):
    from garbage_monitoring.pipeline import Stream
    from garbage_monitoring.deposits import Deposits
    observe, propose = Stream.observe, Deposits.propose
    lines,start = inspect.getsourcelines(propose)
    returns = [start+i for i,line in enumerate(lines) if line.strip()=="return"]
    labels = ["zone","size","baseline","contrast","edges","motion","direction",
              "person_count","person_views","clearance"]
    names = dict(zip(returns,labels,strict=True))

    def watched(*args,**kwargs):
        def profile(frame,event,result):
            if frame.f_code is propose.__code__ and event=="return":
                key = "accepted" if result is not None else names.get(frame.f_lineno,"unknown")
                gates[key] += 1
        previous = sys.getprofile()
        sys.setprofile(profile)
        try:
            return propose(*args,**kwargs)
        finally:
            sys.setprofile(previous)

    def capture(stream,now,frame,actors,items,model):
        yield from observe(stream,now,frame,actors,items,model)
        trace.append(dict(t=now,actors=actors,items=items,stable=bool(stream.scene.stable),
                          stages={k:v.stage for k,v in stream.reasoner.tracks.items()},
                          pending=len(stream.pending),gates=dict(gates),
                          notes=[kind for ts,kind,_ in stream.reasoner.diagnostics if ts==now]))
        gates.clear()
    Stream.observe = capture
    Deposits.propose = watched


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out",type=Path)
    p.add_argument("--profile",choices=["original","hybrid","action","stage1","stage3","advanced_group"],required=True)
    p.add_argument("--device",default="0")
    args = p.parse_args()
    dev = load_dev()
    args.out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        isolate(Path(folder),"review")
        os.environ.update(CIVICGUARD_GARBAGE_DEVICE=args.device,CIVICGUARD_GARBAGE_PROFILE=args.profile,
                          CIVICGUARD_EVALUATION="1")
        from backend import dashboard as dp
        trace, gates, results = [], Counter(), []
        instrument(trace,gates)
        (args.out/"config.json").write_text(json.dumps(dp.disposal.cfg,indent=2))
        for x in dev:
            trace.clear()
            gates.clear()
            path = ROOT/x["path"]
            audit = json.loads((ROOT/"audit"/(path.stem+".json")).read_text())
            stride = max(1, round(audit["fps"]/5))
            run = replay(dp,path,stride=stride,cid=path.stem,record_times=True)
            if args.profile=="advanced_group" and run["health"].get("action_sha256")!=dp.disposal.cfg["group_sha256"]:
                raise RuntimeError("Advanced temporal head unavailable")
            if args.profile in ("action", "stage1", "stage3", "advanced_group") and (
                    not run["health"].get("action_active") or run["health"].get("action_error")):
                raise RuntimeError(f"Action model fell back on {path.stem}: {run['health'].get('action_error')}")
            if (len(trace)!=run["frames"] or run["sha256"]!=x["sha256"] or
                    run["frames"]!=(audit["frames"]+stride-1)//stride):
                raise ValueError(f"Incomplete replay {path} {len(trace)} / {run['frames']}")
            run["playable"] = sum(verify(dp.disposal.storage(),e) for e in run["events"])
            (args.out/(path.stem+".trace")).write_text(json.dumps(trace))
            (args.out/(path.stem+".json")).write_text(json.dumps(run,indent=2))
            results.append((json.loads((ROOT/x["label"]).read_text()),run))
            print(len(results),path.stem,run["frames"],run["fps"],len(run["events"]),flush=True)
        dp.incidents.drain(120)
        summary = json.dumps(summarize(results),indent=2)
        (args.out/"summary.json").write_text(summary)
        print(summary)
        dp.camera_manager.stop_all()


if __name__=="__main__":
    main()
