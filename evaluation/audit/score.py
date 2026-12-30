"""Separate clip-level event evaluation, with and without vehicle trespass GT."""
import json,cv2,numpy as np
from collections import Counter
from pathlib import Path
out=Path(__file__).resolve().parent
runs=json.loads((out/"replay.json").read_text())["runs"]
gt=json.loads(Path("evaluation/baseline/annotations/ground_truth_events.json").read_text())["events"]
zones=json.loads(Path("config/zones_config.json").read_text())
stats={}
for run in runs:
    if "jogja_margo_baseline" not in run["path"]: continue
    step=run["step"]
    rows=json.loads((out/f"jogja_step{step}.json").read_text())
    detail={}
    for cat in ("trespassing","noparking"):
        poly=np.array(zones["trespass_zone" if cat=="trespassing" else "no_parking_zone"],np.int32)
        for subset in (["all","person"] if cat=="trespassing" else ["all"]):
            labels=[g for g in gt if g["category"]==cat and g["status"]=="confirmed" and
                    g["video"]==Path(run["path"]).name and (subset=="all" or g["object_category"]==subset)]
            events=[e for e in run["events"] if e["cat"]==cat]
            matches=[]
            for e in events:
                x,y,X,Y=e["box"]
                d=cv2.pointPolygonTest(poly,(float((x+X)//2),float(Y)),True)
                for g in labels:
                    a,b,A,B=g["gt_region"]
                    if g["start_sec"]-3<=e["t"]<=g["end_sec"]+3 and a-30<=(x+X)/2<=A+30 and b-30<=(y+Y)/2<=B+30:
                        matches.append([e["frame"],g["event_id"],round(e["t"]-g["start_sec"],4),round(d,2)])
                        labels.remove(g)
                        break
            tp=len(matches)
            fp=len(events)-tp
            fn=len(labels)
            detail[cat+"_"+subset]=dict(tp_fp_fn=[tp,fp,fn],matches_frame_id_delay_edge=matches,
                missed=[g["event_id"] for g in labels],f1=2*tp/(2*tp+fp+fn))
    ids={}
    for i,label,tid,(x,y,X,Y),score in rows:
        if label=="car" and 820<=(x+X)/2<=950 and 275<=(y+Y)/2<=365:
            ids.setdefault(tid,[]).append(i)
    detail["car_center_window_ids"]={k:[min(v),max(v),len(v)] for k,v in ids.items()}
    detail["label_counts"]=dict(Counter(r[1] for r in rows))
    detail["motorcycle_in_parking_region"]=sum(1 for i,l,t,(x,y,X,Y),s in rows
        if l=="motorcycle" and 940<=(x+X)/2<=1140 and 255<=(y+Y)/2<=375)
    detail["waste"]=[r for r in rows if r[1]=="waste"]
    stats[step]=detail
print(stats)
(out/"score.json").write_text(json.dumps(stats,indent=2))