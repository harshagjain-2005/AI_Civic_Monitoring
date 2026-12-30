"""Counterexamples pass explicit times and controlled detector outputs to process_frame."""
from .replay import dp, np, cv2, OUT, Path, json
from unittest.mock import patch
from ultralytics.data.utils import verify_image_label
results={}
def obj(i,x,y=140,kind="person"):
    return dict(id=i,bbox=(x-10,y-60,x+10,y),center=(x,y-30),ground_point=(x,y),confidence=.8,label=kind)
def test(key,frames):
    zone=np.array([[20,20],[580,20],[580,250],[20,250]],dtype=np.int32)
    ctx=dict(camera_id="audit",camera_name="audit",garbage_tracks={},trespass_tracks={},nopark_tracks={},
             garbage_model=object(),coco_model=object(),zones={"trespass_zone":zone,"no_parking_zone":zone})
    ev=[]
    frame=np.zeros((320,640,3),np.uint8)
    for ts,people,cars,litter in frames:
        n=len(dp.violation_history)
        with patch.object(dp,"run_garbage_detection",return_value=litter),patch.object(dp,"run_person_vehicle_detection",return_value=(people,cars)):
            dp.process_frame(frame,ctx,video_ts_sec=ts)
        ev.extend([[ts,e["category"],e["track_id"]] for e in dp.violation_history[n:]])
    results[key]=dict(events=ev,verified=[[k,i] for k in ("garbage_tracks","trespass_tracks","nopark_tracks")
        for i,t in ctx[k].items() if t.get("verified")])
p=obj(1,80)
test("two_people",[(t/10,[p,obj(2,470)],[],[]) for t in range(91)])
test("leaves_after_three",[(t/10,[p if t<3 else obj(1,610)],[],[]) for t in range(25)])
test("missing_then_back",[(t/10,[p] if t in (0,1,18) else [],[],[]) for t in range(19)])
test("timestamp_gap",[(t,[p],[obj(3,350,kind="car")],[]) for t in (0,.1,70)])
test("slow_drift",[(t/10,[],[obj(3,100+t,kind="car")],[]) for t in range(61)])
test("fast",[(t/10,[],[obj(3,100+t*6,kind="car")],[]) for t in range(61)])
test("six_second_stop",[(t/10,[],[obj(3,180,kind="car")],[]) for t in range(61)])
test("exit_before_parking",[(t/10,[],[obj(3,180 if t<33 else 615,kind="car")],[]) for t in range(60)])
test("stable_id_swap",[(t/10,[],[obj(3 if t<62 else 4,180,kind="car")],[]) for t in range(130)])
def lit(i,x):
    return dict(id=i,bbox=(x-4,103,x+4,111),center=(x,107),confidence=.82)
test("no_release_different_people",[(t/10,[obj(t,80)] if t<5 else [],[],[lit(5,80)]) for t in range(41)])
test("carried",[(t/10,[p],[],[lit(5,80)]) for t in range(41)])
test("new_after_departure",[(t/10,[p] if t<5 else [],[],[lit(5,80)] if t>=5 else []) for t in range(41)])
test("reacquired_after_gap",[(t/10,[p] if t<5 else [],[],[lit(5,80)] if t<10 or t==400 else []) for t in range(401)])
test("two_objects",[(t/10,[p,obj(2,450)] if t<5 else [],[],[lit(5,80),lit(6,450)]) for t in range(81)])
test("moving_litter",[(t/10,[p] if t<5 else [],[],[lit(5,80+t*5)]) for t in range(33)])
with patch.object(dp.cv2,"imwrite",return_value=False):
    loc=dp.save_evidence("garbage",np.zeros((20,20,3),np.uint8))
    results["false_write_return"]=[bool(loc),Path(loc).exists()]
with patch.object(dp,"atomic_json_dump",side_effect=OSError("audit fault")):
    rec=dp.save_history(dict(dp.violation_history[-1]))
    results["write_failure"]=[rec in dp.violation_history,rec in json.loads(Path(dp.HISTORY_FILE).read_text())]
results["risk_same_5s_3fps_vs_12fps"]=[dp.calculate_risk(.8,f,1.) for f in (15,60)]
results["mixed"]=[]
for split in ("train","valid"):
    d=Path("datasets/garbage/litter.v1i.yolov8")/split
    for f in (d/"labels").glob("*.txt"):
        rows=[line.split() for line in f.read_text().splitlines() if line.strip()]
        if not (any(len(r)>6 for r in rows) and any(len(r)==5 for r in rows)):continue
        # Run the real loader on a temporary copy. It can repair nonstandard JPEGs.
        from .replay import tmp,shutil
        im=next((d/"images").glob(f.stem+".*"))
        dest=tmp/im.name
        shutil.copyfile(im,dest)
        res=verify_image_label((str(dest),str(f),"",False,8,0,0,False))
        results["mixed"].append([split,f.name,len(rows),bool(res[0]),str(res[-1]).split(": ")[-1]])
(OUT/"probes.json").write_text(json.dumps(results,indent=2))
print(results)