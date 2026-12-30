"""Assess recent stationary support before the five second dwell on exposed roads."""
import json
from math import dist
from .actors import OUT


def evaluate():
    data=json.loads((OUT/"detector_screen.json").read_bytes())
    summary=[]
    for name in ("roads_yolov8n","roads_yolo26s"):
        boxes=json.loads((OUT/"actors"/(name+".json")).read_bytes())["rows"]
        for cid,alerts in data[name][0]["predictions"].items():
            for p in alerts:
                t=p["confirmed"]
                x,y,r,b=p["meta"]["bbox"]
                anchor=((x+r)/2,b)
                # Prior five-second occupancy using a quarter of box width as foot tolerance.
                earlier=[items for _,now,items in boxes[cid] if t-10<=now<t-5]
                seen=sum(any(c in (2,3,5,7) and score>=.25 and dist(anchor,((l+a)/2,bottom))<=(r-x)*.25
                             for l,_,a,bottom,score,c in items) for items in earlier)
                summary.append(dict(detector=name,cid=cid,zone=p["meta"]["zone_id"],time=t,
                    ticks=len(earlier),support=seen,prior_majority=len(earlier)>=20 and seen>len(earlier)/2))
    (OUT/"occupancy.json").write_text(json.dumps(summary,indent=1))
    for item in summary:
        print(item)


if __name__=="__main__":
    evaluate()
