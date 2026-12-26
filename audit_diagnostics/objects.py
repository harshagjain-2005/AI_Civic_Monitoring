"""Validate on temporary copy; save aggregate measurements and a raw detector sensitivity check."""
from replay import tmp, dp, cv2, np, json, OUT, shutil, Path
import yaml, time
from ultralytics import YOLO
weights="runs/detect/train/weights/best.pt"
src=Path("datasets/test_detection")
dest=tmp/"test"
for d in ["images","labels"]: shutil.copytree(src/d,dest/d)
data=yaml.safe_load(Path("datasets/test_detection.yaml").read_text())
data["path"]=dest.as_posix()
cfg=tmp/"data.yaml"
cfg.write_text(yaml.safe_dump(data))
summary={}
for cutoff in (.001,.60):
    result=YOLO(weights).val(data=str(cfg),split="test",imgsz=640,conf=cutoff,device="cpu",batch=16,
        workers=0,project=str(tmp/"validation"),name=str(cutoff),verbose=False,plots=False)
    summary[str(cutoff)]=dict(macro=result.box.mean_results(),by_class={data["names"][int(c)]:result.box.class_result(i)
        for i,c in enumerate(result.box.ap_class_index)},ms=result.speed)
    (OUT/"objects.json").write_text(json.dumps(summary,indent=2,default=float))
# Explicit greedy matching at fixed confidence, with runtime default prediction NMS.
def iou(a,b):
    x,y,X,Y=a
    p,q,P,Q=b
    intersection=max(0,min(X,P)-max(x,p))*max(0,min(Y,Q)-max(y,q))
    return intersection/((X-x)*(Y-y)+(P-p)*(Q-q)-intersection+1e-10)
counts=np.zeros((8,3),int)
for f in sorted((dest/"images").glob("*.jpg")):
    img=cv2.imread(str(f))
    h,w=img.shape[:2]
    gt=[]
    for row in (dest/"labels"/(f.stem+".txt")).read_text().splitlines():
        if not row.strip(): continue
        c,x,y,b,a=map(float,row.split())
        gt.append((int(c),((x-b/2)*w,(y-a/2)*h,(x+b/2)*w,(y+a/2)*h)))
    boxes=dp.garbage_model.predict(img,conf=.60,imgsz=640,verbose=False)[0].boxes.data.tolist()
    for *b,score,c in sorted(boxes,key=lambda r:-r[-2]):
        v,i=max(((iou(a,b),j) for j,(k,a) in enumerate(gt) if k==c), default=(0,None))
        if v>=.5:
            counts[int(c),0]+=1
            gt.pop(i)
        else: counts[int(c),1]+=1
    for c,b in gt: counts[c,2]+=1
summary["fixed60_tp_fp_fn"]=counts.tolist()
summary["total"]=counts.sum(axis=0).tolist()
summary["images"]=len(list((dest/"images").glob("*.jpg")))
summary["nms"]=dp.garbage_model.predictor.args.iou
(OUT/"objects.json").write_text(json.dumps(summary,indent=2,default=float))
print(summary)
report={}
for clip in ["jogja_margo","seoul_spatic46","caltrans_la196"]:
    src=cv2.VideoCapture("baseline_evaluation/clips/"+clip+"_baseline.mp4")
    n=int(src.get(7))
    picks=set(np.linspace(0,n-1,20,dtype=int))
    frames=[]
    for i in range(n):
        ok,frame=src.read()
        if i in picks: frames.append(frame)
    src.release()
    report[clip]={}
    for size in (640,960,1280):
        counts=np.zeros((3,5),int)
        seen=np.zeros(3,int)
        ms=[]
        for frame in frames:
            t=time.perf_counter()
            res=dp.coco_model.predict(frame,conf=.1,imgsz=size,device="cpu",verbose=False)[0]
            ms.append(1000*(time.perf_counter()-t))
            before=counts.sum(axis=1)
            for *b,score,c in res.boxes.data.tolist():
                if c in [0,2,3,5,7]:
                    for k,cut in enumerate([.55,.30,.10]):
                        if score>=cut: counts[k,[0,2,3,5,7].index(c)]+=1
            seen+=counts.sum(axis=1)>before
        report[clip][size]=dict(counts_55_30_10=counts.tolist(),frames_with_target=seen.tolist(),median_ms=round(float(np.median(ms)),1))
        (OUT/"sensitivity.json").write_text(json.dumps(report,indent=2))
print(report)
