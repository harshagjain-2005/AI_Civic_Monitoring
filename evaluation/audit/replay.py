"""Local read-only inputs. Run from repository root with .venv/Scripts/python -B."""
import hashlib, json, os, shutil, sys, tempfile, time
from pathlib import Path
OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
scratch = tempfile.TemporaryDirectory(prefix="civic_audit_")
tmp = Path(scratch.name)
for k in list(os.environ):
    if k.startswith("CIVICGUARD_"):
        del os.environ[k]
os.environ.update(YOLO_CONFIG_DIR=str(tmp), YOLO_AUTOINSTALL="false", YOLO_OFFLINE="true",
                  CIVICGUARD_SECRET_KEY=os.urandom(32).hex())
for k, path in dict(ZONES_CONFIG="config/zones_config.json", CAMERAS_CONFIG="config/cameras.json",
                   EVIDENCE_DIR="evidence", LOGS_DIR="logs", HISTORY_FILE="logs/violation_history.json",
                   ALERTS_FILE="logs/alerts.txt", AUTH_DB="users.db", AUTH_LOG="logs/auth.log").items():
    dest = tmp / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if k.endswith("CONFIG"):
        shutil.copyfile(path, dest)
    os.environ["CIVICGUARD_"+k] = str(dest)
import cv2, numpy as np, psutil, torch, ultralytics
from backend import dashboard as dp
assert dp.models_loaded and Path(dp.HISTORY_FILE).is_relative_to(tmp)
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def video(path, camera=None, limit=None, step=1):
    cap = cv2.VideoCapture(path)
    assert cap.isOpened(), path
    w,h,n = [int(cap.get(i)) for i in [3,4,7]]
    fps = cap.get(5)
    dp._reset_tracking_state()
    g, c, err = dp._create_isolated_model_pair()
    assert g and c, err
    z = dp.get_zones_for_camera(camera,w,h)
    ctx = dict(camera_id=camera, camera_name=camera, zones=z, garbage_tracks={},
               trespass_tracks={},nopark_tracks={}, garbage_model=g,coco_model=c) if camera else None
    if ctx is None:
        dp.garbage_model, dp.coco_model = g,c
    times = {"garbage":[], "coco":[], "frame":[]}
    raw = {"garbage":[], "coco":[]}
    ids = [set(),set(),set()]
    counts = [0,0,0]
    events, traces, rss = [], [], []
    old_g,old_p,old_e = dp.run_garbage_detection,dp.run_person_vehicle_detection,dp.create_verified_event
    def observe(key,func,model):
        def call(*a,**kw):
            t = time.perf_counter()
            ret = func(*a,**kw)
            times[key].append(1000*(time.perf_counter()-t))
            raw[key].append(model.predictor.results[0].speed["inference"])
            groups = [(0,ret)] if key=="garbage" else enumerate(ret,1)
            for j, group in groups:
                for d in group:
                    counts[j] += 1
                    ids[j].add(d["id"])
                    if "jogja_margo_baseline" in path:
                        traces.append([i,d.get("label","waste"),d["id"],d["bbox"],round(d["confidence"],4)])
            return ret
        return call
    def event(*a, **kw):
        e = old_e(*a,**kw)
        im = cv2.imread(e["evidence"]) if e.get("evidence") else None
        events.append(dict(frame=i,t=round(i/fps,4),cat=e["category"],track=e.get("track_id"),
                           box=kw["bbox"],confidence=e["confidence"],risk=e["risk"],
                           jpg=im is not None and im.shape[:2]==(h,w),
                           logged=e in json.loads(Path(dp.HISTORY_FILE).read_text(encoding="utf8"))))
        print(events[-1],flush=True)
        return e
    dp.run_garbage_detection,dp.run_person_vehicle_detection=observe("garbage",old_g,g),observe("coco",old_p,c)
    dp.create_verified_event=event
    proc=psutil.Process()
    print(path,camera,w,h,n,fps,z["configured"],flush=True)
    proc.cpu_percent()
    start=time.perf_counter()
    for i in range(min(n,limit or n)):
        ok,frame=cap.read()
        if not ok: raise RuntimeError((i,n))
        if i%step: continue
        t=time.perf_counter()
        dp.process_frame(frame,ctx=ctx,video_ts_sec=i/fps)
        times["frame"].append(1000*(time.perf_counter()-t))
        rss.append(proc.memory_info().rss)
        if i%250==0: print(i, round(time.perf_counter()-start,1),flush=True)
    elapsed=time.perf_counter()-start
    cpu=proc.cpu_percent()/psutil.cpu_count()
    cap.release()
    dp.run_garbage_detection,dp.run_person_vehicle_detection,dp.create_verified_event=old_g,old_p,old_e
    def summary(samples):
        return {k:[round(float(x),2) for x in [np.mean(v),np.median(v),np.percentile(v,95)]] for k,v in samples.items()}
    if traces:
        (OUT/f"jogja_step{step}.json").write_text(json.dumps(traces),encoding="utf8")
    return dict(path=path,sha256=sha(path),camera=camera,res=[w,h],header_frames=n,source_fps=fps,
                configured=z["configured"],step=step,processed=len(rss),seconds=round(elapsed,2),
                fps=round(len(rss)/elapsed,2),cpu_pct=round(cpu,2),rss_mib=round(max(rss)/2**20,1),
                ms_mean_median_p95=summary(times),forward_ms=summary(raw),counts_g_p_v=counts,
                unique_g_p_v=list(map(len,ids)),events=events)
if __name__=="__main__":
    base="evaluation/baseline/clips/"
    j=base+"jogja_margo_baseline.mp4"
    runs=[(j,), (base+"seoul_spatic46_baseline.mp4","cam_kr_spatic_46"),
          (base+"caltrans_la196_baseline.mp4","cam_us_caltrans_la196"),
          (j,None,None,3), ("videos/demo_jogja_margo.mp4","cam_demo_jogja_margo",150),
          ("videos/demo_cianjur_pasar_beas.mp4","cam_demo_pasar_beas",150),
          ("runs/detect/runs/parking_test/parking_test.avi",None,120),
          ("runs/detect/runs/parking_test-2/parking_test.avi",None,120)]
    info=dict(versions=[sys.version,torch.__version__,ultralytics.__version__,cv2.__version__],
              cuda=torch.cuda.is_available(),ram=psutil.virtual_memory().total,
              hashes={p:sha(p) for p in ["backend/dashboard.py","backend/camera_manager.py","backend/video_source.py",
              "config/zones_config.json","config/cameras.json","models/detectors/yolov8n.pt","models/detectors/best.pt",
              "evaluation/baseline/annotations/ground_truth_events.json"]},runs=[])
    for spec in runs:
        info["runs"].append(video(*spec))
        (OUT/"replay.json").write_text(json.dumps(info,indent=2),encoding="utf8")
        print(info["runs"][-1],flush=True)
