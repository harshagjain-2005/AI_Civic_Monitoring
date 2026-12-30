"""One-to-one pilot scoring after a fresh process restart. No inference or selection."""
import hashlib
import json
from math import dist, sqrt
import secrets

import cv2
import numpy as np

from .stage3_independent import OUT, sandbox, digest


def eligible(category, event, prediction):
    if category=="garbage":
        return abs(prediction["start"]-event["start"])<=2
    t = prediction["confirmed"]
    a,_,b,y = prediction["meta"]["bbox"]
    foot = [(a+b)/2,y]
    if category=="trespassing":
        near = min(event["foot"], key=lambda item:abs(item[0]-25*t))
        return (event["start"]-.2<=t<=event["stop"]+.2 and abs(near[0]/25-t)<=.2
                and dist(foot,near[1:])<=40)
    return event["start"]+4.5<=t<=event["stop"] and dist(foot,event["foot"])<=45


def assign(category, events, predictions, zone):
    edges = [[j for j,e in enumerate(events) if p["meta"]["zone_id"]==zone and eligible(category,e,p)]
             for p in predictions]
    assigned = {}
    def visit(i, seen):
        for j in edges[i]:
            if j not in seen:
                seen.add(j)
                if j not in assigned or visit(assigned[j],seen):
                    assigned[j] = i
                    return True
        return False
    for i in range(len(edges)):
        visit(i,set())
    return assigned, sum(bool(e) for e in edges)-len(assigned)


def interval(k,n):
    if not n:
        return None
    p = k/n
    z = 1.96
    half = z*sqrt(p*(1-p)/n+z*z/(4*n*n))
    return [max(0,(p+z*z/(2*n)+s*half)/(1+z*z/n)) for s in (-1,1)]


def aggregate(rows):
    totals = {k:sum(r[k] for r in rows) for k in (
        "tp","fp","fn","negative_alerts","negative_seconds","duplicates","calls","elapsed",
        "source_seconds","assets","retrieved","captured","complete","correct_meta")}
    tp,fp,fn = (totals[k] for k in ("tp","fp","fn"))
    def div(k,n):
        return k/n if n else None
    n = tp+fp
    lat = [v for r in rows for v in r["latencies"]]
    return dict(totals,videos=len(rows), precision=div(tp,n), recall=div(tp,tp+fn),
                f1=div(2*tp,2*tp+fp+fn), precision_wilson=interval(tp,n),
                recall_wilson=interval(tp,tp+fn), duplicate_rate=div(totals["duplicates"],n),
                negative_per_hour=div(totals["negative_alerts"]*3600,totals["negative_seconds"]),
                fp_per_all_hours=div(fp*3600,totals["source_seconds"]),
                latency_p50_p95=np.percentile(lat,[50,95]).tolist() if lat else None,
                calls_per_s=div(totals["calls"],totals["elapsed"]),
                capture_rate=div(totals["captured"],n), category_source_rate=div(totals["correct_meta"],n),
                asset_rate=div(totals["retrieved"],totals["assets"]))


def inspect(dp, cases):
    client = dp.app.test_client()
    assert client.get("/api/incidents").status_code==401
    password = secrets.token_hex(16)+"aA2"
    user,error = dp.auth.create_user("pilot_"+secrets.token_hex(6),password,"admin")
    assert user,error
    with client.session_transaction() as s:
        s["_csrf_token"]="test"
    assert client.post("/login",data=dict(username=user["username"],password=password,
                                         csrf_token="test")).status_code==302
    data = client.get("/api/incidents?scope=test&limit=50").json
    assert data["total"]==len(data["items"])
    with dp.incidents.db() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT count(*) FROM incidents").fetchone()[0]==data["total"]
    rows = []
    for card in data["items"]:
        p = client.get("/api/incidents/"+card["id"]).json
        assert p["source"] in {r["cid"] for r in cases}
        valid = []
        for asset in p["assets"]:
            if not asset["valid"]:
                continue
            with client.get(asset["url"]) as result:
                raw = result.data
                if result.status_code!=200 or hashlib.sha256(raw).hexdigest()!=asset["sha256"]:
                    continue
            if asset["role"]=="clip":
                cap = cv2.VideoCapture(str(dp.incidents.root/"incidents"/p["id"]/"clip.mp4"))
                count = 0
                while cap.read()[0]:
                    count += 1
                cap.release()
                if count!=asset["samples"] or count==0:
                    continue
            elif cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR) is None:
                continue
            valid.append(asset["role"])
        p.update(valid=valid,capture={"original","annotated","clip"}.issubset(valid))
        rows.append(p)
    return sorted(rows,key=lambda p:p["confirmed"])


def tracks(r):
    trace = [json.loads(line) for line in (OUT/(r["cid"]+".tracks")).read_text().splitlines()]
    data = []
    for cat, key in [("trespassing","persons"),("noparking","vehicles")]:
        for e in r["targets"].get(cat,[]):
            ids = []
            for t,actors in trace:
                if not e["start"]<=t<=e["stop"]:
                    continue
                target = e["foot"]
                if key=="persons":
                    closest = min(target,key=lambda item:abs(item[0]-25*t))
                    if abs(closest[0]/25-t)>.05:
                        continue
                    target = closest[1:]
                d,i = min(((dist([(x+w)/2,y],target),tid) for tid,x,_,w,y in actors[key]),
                          default=(float("inf"),None))
                ids.append(i if d <= (40 if key=="persons" else 45) else None)
            observed = [i for i in ids if i is not None]
            data.append(dict(category=cat,ticks=len(ids),observed=len(observed),distinct=len(set(observed)),
                             changes=sum(a!=b for a,b in zip(observed,observed[1:])),
                             runs=sum(v is not None and (j==0 or ids[j-1] is None) for j,v in enumerate(ids))))
    return data


def score(cases, predictions):
    details = []
    for r in cases:
        cid = r["cid"]
        run = json.loads((OUT/(cid+".json")).read_bytes())
        trace = tracks(r)
        for cat, targets in r["targets"].items():
            group = [p for p in predictions if p["source"]==cid and p["category"]==cat]
            kind = dict(garbage="monitored_zones",noparking="no_parking",trespassing="trespassing")[cat]
            zones = [z["id"] for z in r["zones"]["zones"] if z["type"]==kind]
            pairs, duplicates = assign(cat,targets,group,zones[0])
            details.append(dict(cid=cid,family=r["family"],category=cat,targets=len(targets),
                tp=len(pairs),fp=len(group)-len(pairs),fn=len(targets)-len(pairs),duplicates=duplicates,
                negative_alerts=0 if targets else len(group),negative_seconds=0 if targets else run["source_seconds"],
                latencies=[group[i]["confirmed"]-targets[j]["start"] for j,i in pairs.items()],
                predictions=[dict(start=p["start"],confirmed=p["confirmed"],state=p["state"],
                                  matched=next((j for j,i in pairs.items() if i==k),None))
                             for k,p in enumerate(group)], assets=sum(len(p["assets"]) for p in group),
                retrieved=sum(len(p["valid"]) for p in group), captured=sum(p["capture"] for p in group),
                complete=sum(p["state"]=="available" for p in group),
                correct_meta=sum(p["meta"]["category"]==cat and p["meta"]["source"]==cid and
                                 p["meta"]["zone_id"] in zones for p in group),
                tracks=[tr for tr in trace if tr["category"]==cat],
                **{k:run[k] for k in ("source_seconds","elapsed","calls")}))
    results = {cat:aggregate([r for r in details if r["category"]==cat])
               for cat in ("trespassing","noparking","garbage")}
    for family in ["iwdd","street","caviar"]:
        results["garbage_"+family] = aggregate([r for r in details if
            r["family"]==family and r["category"]=="garbage"])
    cases_by_id = {r["cid"]:r for r in cases}
    return dict(metrics=results,rows=details,unscored=[dict(source=p["source"],category=p["category"])
        for p in predictions if p["category"] not in cases_by_id[p["source"]]["targets"]])


if __name__=="__main__":
    lock = json.loads((OUT/"lock.json").read_bytes())
    assert digest(OUT/"lock.json")== (OUT/"started").read_text().split()[0]
    cases = lock["cases"]
    dp,root = sandbox(cases)
    result = score(cases,inspect(dp,cases))
    with (OUT/"scores.json").open("x") as f:
        json.dump(result,f,indent=2)
    print(json.dumps(result["metrics"],indent=2))
    dp.camera_manager.stop_all()

