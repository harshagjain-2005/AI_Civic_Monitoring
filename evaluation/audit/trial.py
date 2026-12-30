"""Exploratory ablation on known footage only. Inject crop detections into parking rule in memory."""
from .replay import dp, OUT, cv2, np, json,time
from unittest.mock import patch
from collections import Counter
original=dp.run_person_vehicle_detection
emit=dp.create_verified_event
stats=[]
for crop,threshold,accept in [(False,.55,.55),(False,.10,.30),(True,.55,.55),(True,.10,.30),(True,.10,.25)]:
    model=dp.YOLO("models/detectors/yolov8n.pt")
    cap=cv2.VideoCapture("evaluation/baseline/clips/jogja_margo_baseline.mp4")
    fps=cap.get(5)
    ctx=dict(camera_id="trial",camera_name="trial",garbage_tracks={},trespass_tracks={},nopark_tracks={},
             garbage_model=object(),coco_model=model,zones=dict(trespass_zone=None,no_parking_zone=dp.NO_PARKING_ZONE))
    j=0
    events=[]
    times=[]
    counts=Counter()
    hits=Counter()
    def detect(frame,model):
        x0,y0=(800,160) if crop else (0,0)
        view=frame[y0:460,x0:1200].copy() if crop else frame
        t=time.perf_counter()
        r=model.track(view,conf=threshold,persist=True,tracker="bytetrack.yaml",verbose=False)[0]
        times.append(1000*(time.perf_counter()-t))
        vehicles=[]
        for box in r.boxes:
            c=model.names[int(box.cls[0])]
            conf=float(box.conf[0])
            if c not in dp.VEHICLE_LABELS or conf<accept:continue
            x,y,X,Y=map(int,box.xyxy[0])
            b=(x+x0,y+y0,X+x0,Y+y0)
            pt=dp.vehicle_ground_point(b)
            center=(pt[0],(y+Y)//2+y0)
            tid=int(box.id[0]) if box.id is not None else center[0]*10000+center[1]
            counts[c]+=1
            if c=="motorcycle" and 970<=center[0]<=1110 and 285<=center[1]<=345: hits[tid]+=1
            vehicles.append(dict(id=tid,bbox=b,center=center,ground_point=pt,confidence=conf,label=c))
        current[:]=vehicles
        return [],vehicles
    def event(**kw):
        v=next(v for v in current if v["id"]==kw["track_id"])
        events.append([i,round(i/fps,2),v["label"],v["id"],v["bbox"],round(kw["confidence"],3),kw["persistence"]])
        return emit(**kw)
    current=[]
    with patch.object(dp,"run_garbage_detection",return_value=[]),patch.object(dp,"run_person_vehicle_detection",detect),patch.object(dp,"create_verified_event",event):
        for i in range(int(cap.get(7))):
            ok,f=cap.read()
            if i!=round(j*fps/10): continue
            dp.process_frame(f,ctx,video_ts_sec=i/fps)
            j+=1
    cap.release()
    stats.append(dict(crop=crop,pre=threshold,post=accept,processed=j,counts=counts,roi_tracks=hits,events=events,median_ms=float(np.median(times))))
    print(stats[-1],flush=True)
    (OUT/"trial.json").write_text(json.dumps(stats,indent=2))
