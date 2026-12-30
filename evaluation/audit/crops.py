"""Exploratory probe only. Broad region hits do not establish object identity."""
from .replay import dp, OUT, cv2, np, time, json, Path, tmp
from PIL import Image
from collections import Counter
root=Path("datasets/garbage/litter.v1i.yolov8")
def groups(split):
    return {f.stem.split(".rf.")[0]:f for f in (root/split/"images").glob("*.jpg")}
tr=groups("train")
result={}
for split in ("test","valid"):
    other=groups(split)
    result[split]=[]
    for key in sorted(tr.keys()&other.keys()):
        with Image.open(tr[key]) as a,Image.open(other[key]) as b:
            result[split].append([key,a.size,b.size,bool(a.size==b.size and np.array_equal(np.asarray(a),np.asarray(b)))])
cap=cv2.VideoCapture("evaluation/baseline/clips/jogja_margo_baseline.mp4")
pts=set(np.linspace(0,1123,40,dtype=int))
samples=[]
for i in range(1124):
    ok,im=cap.read()
    if i in pts: samples.append((i,im))
cap.release()
for mode,x0,y0,x1,y1 in [("full",0,0,1280,720),("plaza",800,160,1200,460),("tight",915,225,1171,385)]:
    rows=[]
    times=[]
    for i,im in samples:
        t=time.perf_counter()
        preds=dp.coco_model.predict(im[y0:y1,x0:x1].copy(),conf=.1,imgsz=640,verbose=False)
        times.append(1000*(time.perf_counter()-t))
        for x,y,X,Y,s,c in preds[0].boxes.data.tolist():
            if c==3 and 970<=(x+X)/2+x0<=1110 and 285<=(y+Y)/2+y0<=345:
                rows.append([i,round(s,4),round((x+X)/2+x0),round((y+Y)/2+y0)])
    result[mode]=dict(n=40,ms=float(np.median(times)),rows=rows,
        hit_frames=[len({i for i,s,x,y in rows if s>=cut}) for cut in (.55,.30,.10)])
    print(mode,result[mode]["hit_frames"],result[mode]["ms"])
(OUT/"crops.json").write_text(json.dumps(result,indent=2))
print(result["valid"],result["test"])