"""Offline full decode, media/annotation checks and automatic scene fingerprints."""
import argparse
import concurrent.futures as cf
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import time

import cv2
import numpy as np

from .iwdd_download import ROOT


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def annotation(data, name, width, height, fps, duration):
    m = data["metadata"]
    pos = data["label"]
    onset = data["timestamp"]
    issues = []
    if m["video_id"] != name:
        issues.append("video_id")
    if pos not in ("true","false") or type(onset) not in (float,int) or not math.isfinite(onset):
        issues.append("invalid label or onset")
    elif pos=="true":
        if not 0<=onset<duration or m["event_type"] not in ("static dumping","dynamic dumping"):
            issues.append("positive timing or type")
    elif onset!=-1 or m["event_type"]!="normal":
        issues.append("negative timing or type")
    if m["resolution"]!=f"{width}x{height}":
        issues.append("resolution")
    for key,value,tolerance in [("frame_rate",fps,.015),("duration",duration,max(.015,1/fps))]:
        if type(m[key]) not in (int,float) or not abs(m[key]-value)<=tolerance:
            issues.append(key)
    if m.get("time_of_day") not in ("day","night") or m.get("lighting") not in ("high","low","medium"):
        issues.append("illumination")
    return issues


def inspect(path, label, cache):
    name=path.name
    probe=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries",
        "stream=width,height,codec_name,avg_frame_rate,duration,nb_frames:packet=pts_time","-of","json",str(path)],
        timeout=90,capture_output=True,check=True)
    if probe.stderr:
        raise ValueError(probe.stderr.decode(errors="replace")[:200])
    meta=json.loads(probe.stdout)
    stream=meta["streams"][0]
    w,h=stream["width"],stream["height"]
    n=int(stream["nb_frames"])
    fps=float(Fraction(stream["avg_frame_rate"]))
    duration=float(stream["duration"])
    if not (0<fps<=240 and n>0 and duration>0 and 0<w<=8192 and 0<h<=8192):
        raise ValueError("Invalid video metadata")
    issues=[]
    pts=np.sort([float(pkt["pts_time"]) for pkt in meta["packets"]])
    if len(pts)!=n or not np.isfinite(pts).all() or np.any(np.diff(pts)<=0):
        issues.append("PTS")
    drift=float(np.max(np.abs(pts-pts[0]-np.arange(len(pts))/fps)))
    if drift>max(.04,1/fps):
        issues.append("nonuniform timing")
    # Decode every frame, keeping only five small grayscale scene samples for grouping.
    indices=sorted(set(round((n-1)*p) for p in (.08,.28,.5,.72,.92)))
    select="+".join(f"eq(n\\,{i})" for i in indices)
    cmd=["ffmpeg","-nostdin","-v","error","-xerror","-nostats","-progress","pipe:2",
         "-threads","2","-noautorotate","-i",str(path),"-map","0:v:0","-fps_mode","passthrough",
         "-threads","1","-f","null","-","-map","0:v:0","-vf",f"select={select},scale=384:216",
         "-fps_mode","passthrough","-pix_fmt","gray","-threads","1","-f","rawvideo","pipe:1"]
    run=subprocess.run(cmd,timeout=360,capture_output=True)
    logs=run.stderr.decode(errors="replace")
    counts=re.findall(r"^frame=(\d+)",logs,re.M)
    if run.returncode or not counts or int(counts[-1])!=n:
        raise ValueError(f"Decode {counts[-1:]} vs {n}, code {run.returncode}, {logs[-160:]}")
    frames=np.frombuffer(run.stdout,np.uint8).reshape(len(indices),216,384)
    median=np.median(frames,axis=0).astype(np.uint8)
    thumb=cv2.resize(frames.transpose(1,2,0),(48,27),interpolation=cv2.INTER_AREA)
    np.savez(cache/(path.stem+".npz"),median=median,thumb=thumb)
    data=json.loads(label.read_text(encoding="utf-8-sig"))
    issues.extend(annotation(data,name,w,h,fps,duration))
    return dict(name=name,sha256=digest(path),label_sha256=digest(label),size=path.stat().st_size,
                width=w,height=h,fps=fps,frames=n,seconds=duration,codec=stream["codec_name"],
                max_pts_drift=drift,issues=issues,onset=data["timestamp"],event=data["metadata"]["event_type"],
                light=data["metadata"].get("lighting"),time_of_day=data["metadata"].get("time_of_day"))


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,default=ROOT)
    p.add_argument("--jobs",type=int,default=3)
    p.add_argument("--wait-minutes",type=float,default=0)
    p.add_argument("--refresh",action="store_true")
    args=p.parse_args()
    cv2.setNumThreads(1)
    catalog=json.loads((args.root/"official.json").read_text())
    cache=args.root/"audit"
    cache.mkdir(exist_ok=True)
    pending={name:info["split"] for name,info in catalog.items() if name.endswith(".mp4")}
    stop=time.monotonic()+60*args.wait_minutes
    def work(name):
        split=pending[name]
        v=args.root/split/"videos"/name
        l=args.root/split/"labels"/(v.stem+".json")
        result=cache/l.name
        if not args.refresh and result.is_file() and (cache/(v.stem+".npz")).exists():
            row=json.loads(result.read_text())
            if row.get("sha256")==digest(v) and row.get("label_sha256")==digest(l):
                return row
        try:
            row=inspect(v,l,cache)
        except Exception as exc:
            row=dict(name=name,issues=[f"{type(exc).__name__} {str(exc)[:320]}"])
        row["official"]=split
        tmp=result.with_suffix(".tmp")
        tmp.write_text(json.dumps(row,indent=2))
        tmp.replace(result)
        return row
    total=len(pending)
    bad=0
    with cf.ThreadPoolExecutor(args.jobs) as pool:
        while pending:
            ready=[name for name,s in pending.items() if (args.root/s/"videos"/name).is_file()
                   and (args.root/s/"labels"/(Path(name).stem+".json")).is_file()]
            if not ready:
                if time.monotonic()>=stop:
                    break
                time.sleep(5)
                continue
            for future in cf.as_completed([pool.submit(work,n) for n in ready]):
                row=future.result()
                pending.pop(row["name"])
                if row["issues"]:
                    bad+=1
                    print(row["name"],row["issues"],flush=True)
                if len(pending)%20==0:
                    print("checked",total-len(pending),"flagged",bad,flush=True)
    print("missing",len(pending),"flagged",bad)
    if pending or bad:
        raise SystemExit(1)


if __name__=="__main__":
    main()
