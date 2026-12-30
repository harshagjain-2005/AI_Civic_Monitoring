"""Measure the real registered camera workers in disposable, file-only installations."""
import argparse
import json
import os
from pathlib import Path
import threading
import time

import cv2
import numpy as np
import psutil
import pynvml as nv
from evaluation.garbage.replay import isolate

BASE = Path("outputs/ai_concurrency")
clock = time.perf_counter


def setup(tag, profile="academic_demo", reference=False):
    root = (BASE/tag).resolve()
    if not root.is_relative_to(BASE.resolve()):
        raise ValueError("Use a fresh directory under outputs/ai_concurrency")
    root.mkdir(parents=True,exist_ok=False)
    isolate(root,"review" if profile=="academic_demo" else "shadow")
    cfg = root/"config/cameras.json"
    registry = json.loads(cfg.read_bytes())
    clips = json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
    ids = [c["camera_id"] for c in clips]
    cameras = {c["id"]:c for c in registry["cameras"]}
    registry.update(cameras=[cameras[k] for k in ids],demo_streams=[])
    cfg.write_text(json.dumps(registry),encoding="utf8")
    os.environ.update(CIVICGUARD_GARBAGE_PROFILE=profile,CIVICGUARD_GARBAGE_DEVICE="0")
    if reference:
        # Same-power ablation in a disposable process. Release the producer
        # immediately after submission except at the start of a file epoch.
        # Keep today's decoder CPU budget and lifecycle fixes in both arms.
        from backend import camera_manager as cm

        class LatestOnly(cm.CameraPipeline):
            _first_epoch = None
            _completion = None

            @property
            def _file_start_ack(self):
                return self._completion

            @_file_start_ack.setter
            def _file_start_ack(self, ack):
                if ack is not None:
                    if self._first_epoch == self._ai_pending_epoch:
                        ack.set()
                        return
                    self._first_epoch = self._ai_pending_epoch
                self._completion = ack

        cm.CameraPipeline = LatestOnly
    from backend import dashboard as dp
    if reference:
        dp.camera_manager.create_model_pair = dp._create_isolated_model_pair
    assert Path(dp.disposal.path).is_relative_to(root)
    assert dp.disposal.cfg["profile"] == profile
    if profile == "academic_demo":
        assert dp.actor_profiles.waste_info(dp.garbage_model)["active"] == profile
    return dp, root, clips


def stats(values):
    return [round(float(v),2) for v in np.percentile(values,[50,95,100])] if len(values) else []


class Probe:
    def __init__(self,dp,root):
        self.dp,self.root = dp,root
        self.samples,self.rows,self.done = [],{},set()
        self.local = threading.local()
        self.stop = threading.Event()
        self.original = dp.camera_manager.process_frame
        dp.camera_manager.process_frame = self.frame
        from garbage_monitoring.vision import WasteDetector
        for owner,name,field in [(dp,"run_person_vehicle_detection","actor"),(WasteDetector,"detect","waste")]:
            fn = getattr(owner,name)
            def timed(*args,fn=fn,field=field,**kwargs):
                start = clock()
                value = fn(*args,**kwargs)
                row = getattr(self.local,"row",None)
                if row is not None:
                    row[field] = round((clock()-start)*1000,2)
                    if field == "actor":
                        row["people"] = [int(o["id"]) for o in value[0] if o.get("tracked")]
                    else:
                        row["items"] = [int(o["id"]) for o in value if o["id"] is not None]
                return value
            setattr(owner,name,timed)
        nv.nvmlInit()
        self.gpu=nv.nvmlDeviceGetHandleByIndex(0)
        self.proc=psutil.Process()
        self.t0=clock()
        self.thread=threading.Thread(target=self.monitor,daemon=True)
        self.thread.start()

    def monitor(self):
        psutil.cpu_percent()
        self.proc.cpu_percent()
        while not self.stop.wait(.35):
            try:
                gpu = nv.nvmlDeviceGetUtilizationRates(self.gpu).gpu
                mem = nv.nvmlDeviceGetMemoryInfo(self.gpu).used/2**20
            except nv.NVMLError:
                # WDDM may invalidate the handle while the discrete GPU wakes.
                try:
                    self.gpu = nv.nvmlDeviceGetHandleByIndex(0)
                except nv.NVMLError:
                    pass
                continue
            self.samples.append([clock(),psutil.cpu_percent(),self.proc.cpu_percent()/psutil.cpu_count(),gpu,mem])

    def frame(self,frame,ctx):
        cid=ctx["camera_id"]
        t=ctx["video_ts_sec"]
        rows=self.rows.setdefault(cid,[])
        if rows and t < rows[-1]["pts"] and cid not in self.done:
            self.done.add(cid)
            print("pass",cid,len(rows),rows[-1]["i"],flush=True)
        if cid in self.done:
            return self.original(frame,ctx=ctx)
        row=self.local.row=dict(pts=t,i=ctx.get("disposal_frame_index"),start=clock(),
                                drops=ctx.get("disposal_drops",0))
        result=self.original(frame,ctx=ctx)
        row.update(end=clock(),alert=bool((ctx.get("latest_overlays") or {}).get("demo_alert")))
        stream=ctx.get("disposal_stream")
        if stream:
            row["generation"]=stream.generation
            row["tracker"]=id(stream.detector.tracker) if stream.detector else None
        row["actor_tracker"]=id(ctx["coco_model"].predictor.trackers[0])
        rows.append(row)
        self.local.row=None
        return result

    def report(self):
        self.stop.set()
        self.thread.join()
        import torch,ultralytics
        summary=dict(cameras={},torch=torch.__version__,ultralytics=ultralytics.__version__,
            threads=[torch.get_num_threads(),cv2.getNumThreads()],gpu=torch.cuda.get_device_name(0),
            torch_peak_reserved_mib=round(torch.cuda.max_memory_reserved()/2**20))
        t0=max(rows[0]["end"] for rows in self.rows.values())
        t1=min(rows[-1]["end"] for rows in self.rows.values())
        summary["overlap_seconds"]=round(t1-t0,3)
        for cid,rows in self.rows.items():
            cap=cv2.VideoCapture(self.dp.incidents.cameras[cid]["source_uri"])
            count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
            both=[r for r in rows if t0 < r["end"] <= t1]
            gaps=np.diff([r["end"] for r in rows])*1000
            summary["cameras"][cid]=dict(calls=len(rows),decoded=count,skipped=count-len({r["i"] for r in rows}),
                overwritten=rows[-1]["drops"],overlap_fps=round(len(both)/max(.001,t1-t0),2),
                cold_ms=round(1000*(rows[0]["end"]-rows[0]["start"])),wall_gap_ms=stats(gaps),
                media_gap_ms=stats(np.diff([r["pts"] for r in rows])*1000),
                latency_ms=stats([(r["end"]-r["start"])*1000 for r in rows[1:]]),
                actor_ms=stats([r["actor"] for r in rows[1:]]),waste_ms=stats([r.get("waste",0) for r in rows[1:]]),
                actor_links=sum(bool(set(a["people"]) & set(b["people"])) for a,b in zip(rows,rows[1:])),
                item_links=sum(bool(set(a.get("items",[])) & set(b.get("items",[]))) for a,b in zip(rows,rows[1:])),
                alert_frames=sum(r["alert"] for r in rows),
                failures=self.dp.disposal.health.get(cid,{}).get("failures",0))
        summary["aggregate_fps"]=round(sum(r["overlap_fps"] for r in summary["cameras"].values()),2)
        scheduler = getattr(self.dp, "_slot_inference", None)
        if scheduler:
            summary["dispatches"]={f"{kind}_{size}":n for (kind,size),n in scheduler.counts.items()}
        summary["isolated_trackers"]=all(len({r[0].get(field) for r in self.rows.values()})==len(self.rows)
                                         for field in ("tracker","actor_tracker"))
        samples=np.array([s for s in self.samples if t0<=s[0]<=t1])
        if len(samples):
            summary.update(cpu=round(samples[:,1].mean(),1),process_cpu=round(samples[:,2].mean(),1),
                           gpu_busy=round(samples[:,3].mean(),1),peak_mib=round(max(s[-1] for s in self.samples)))
        gen={r.get("generation") for rows in self.rows.values() for r in rows}
        with self.dp.incidents.db() as db:
            summary["incidents"]=[dict(r) for r in db.execute("select id,source,category,state,error,review,start,confirmed from incidents")]
        summary["first_pass"]=[{k:e[k] for k in ("camera_id","id","time","action","observations")} for e in self.dp.disposal.recent if e["generation"] in gen]
        (self.root/"trace.json").write_text(json.dumps(dict(samples=self.samples,frames=self.rows)))
        (self.root/"summary.json").write_text(json.dumps(summary,indent=2))
        print(json.dumps(summary),flush=True)
        return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--slots",type=int,default=2)
    parser.add_argument("--reference",action="store_true")
    args=parser.parse_args()
    dp,root,clips=setup(args.tag,reference=args.reference)
    probe=Probe(dp,root)
    ids=[c["camera_id"] for c in clips if c["category"]=="garbage_throwing"][:args.slots]
    try:
        for cid in ids:
            ok,why,_=dp.camera_manager.start_camera(cid,"ai_active")
            assert ok,why
        while not set(ids)<=probe.done:
            if clock()-probe.t0>720:
                raise TimeoutError(probe.done)
            time.sleep(.15)
    finally:
        dp.camera_manager.stop_all()
        dp.incidents.drain(150)
        probe.report()
