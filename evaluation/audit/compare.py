"""Run wall-size simulation and paired warm CPU model timing. No export or retraining."""
from .replay import dp,ROOT,OUT,tmp,cv2,np,time,json,os
from ultralytics import YOLO
import openvino
cctv=ROOT/"evaluation/baseline/clips/jogja_margo_baseline.mp4"
r={}
for name in ("registry","projected"):
    cap=cv2.VideoCapture(str(cctv))
    fps=cap.get(5)
    w,h=960,540
    cam="cam_id_jogja_margo"
    zones=dp.get_zones_for_camera(cam,w,h)
    if name=="projected":
        zones={k:np.rint(v*.75).astype(np.int32) if k.endswith("zone") else v
               for k,v in dp.get_zones_for_camera().items()}
    g,c,err=dp._create_isolated_model_pair()
    assert g and c,err
    ctx=dict(camera_id=cam,camera_name=cam,zones=zones,garbage_tracks={},trespass_tracks={},nopark_tracks={},garbage_model=g,coco_model=c)
    ai=0
    events=[]
    t=time.perf_counter()
    for i in range(int(cap.get(7))):
        ok,f=cap.read()
        if i!=round(ai*fps/10): continue
        frame=cv2.resize(f,(w,h),interpolation=cv2.INTER_AREA)
        before=len(dp.violation_history)
        dp.process_frame(frame,ctx=ctx,video_ts_sec=i/fps)
        ai+=1
        for e in dp.violation_history[before:]:
            events.append([i,round(i/fps,3),e["category"],e.get("track_id"),e["risk"],e["persistence"]])
    cap.release()
    r[name]=dict(n=ai,elapsed=time.perf_counter()-t,events=events,configured=zones["configured"])
    print(name,r[name],flush=True)
    (OUT/"compare.json").write_text(json.dumps(r,indent=2))
import atexit
atexit.register(os.chdir,ROOT)
os.chdir(tmp)
r["ov_version"]=openvino.__version__
r["devices"]=openvino.Core().available_devices
cap=cv2.VideoCapture(str(cctv))
frames=[cap.read()[1] for _ in range(35)]
cap.release()
for kind,gw,cw,device in [("torch","models/detectors/best.pt","models/detectors/yolov8n.pt","cpu"),
    ("ov","models/detectors/best_openvino_model","models/detectors/yolov8n_openvino_model","intel:cpu")]:
    g,c=YOLO(str(ROOT/gw),task="detect"),YOLO(str(ROOT/cw),task="detect")
    ms=[]
    counts=[]
    for f in frames:
        t=time.perf_counter()
        a=g.track(f,conf=.60,persist=True,tracker="bytetrack.yaml",verbose=False,device=device)
        b=c.track(f,conf=.55,persist=True,tracker="bytetrack.yaml",verbose=False,device=device)
        ms.append((time.perf_counter()-t)*1000)
        counts.append([len(a[0].boxes),len(b[0].boxes)])
    r[kind]=dict(first_ms=ms[0],warm_median_ms=float(np.median(ms[5:])),warm_p95_ms=float(np.percentile(ms[5:],95)),boxes=np.sum(counts,axis=0).tolist())
    print(kind,r[kind])
    (OUT/"compare.json").write_text(json.dumps(r,indent=2))