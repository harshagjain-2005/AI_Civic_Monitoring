"""Create compact public measurements without source paths, secrets or image data."""
from collections import Counter
from math import dist
from pathlib import Path
import json
import re
import sqlite3
import numpy as np

from .catalog import BASE, OUT, digest, hashes, read
from evaluation.stage3_score import aggregate as summarize

CATS=("garbage","trespassing","noparking")


def save(name,content):
    payload=json.dumps(content,ensure_ascii=False,indent=2,allow_nan=False)
    Path("evaluation",name+".json").write_text(payload+"\n",encoding="utf8")


def data_index(lock):
    cases=[]
    for c in lock["cases"]:
        fields=("cid","family","group","width","height","frames","fps","clock","sha256","label_hash",
                "annotated","entry","parking","max_drift","correlation","official")
        rec={name:c[name] for name in fields if name in c}
        rec["split"]="paired_evaluation_consumed"
        rec["events"]={kind:[{k:v for k,v in e.items() if k!="foot" or kind=="noparking"}
                            for e in es] for kind,es in c["targets"].items()}
        cases.append(rec)
    collections={}
    for kind in ("boxes","temporal"):
        path=BASE/kind/"manifest.json"
        doc=read(path)
        stats={}
        for split in sorted({r["split"] for r in doc["records"]}):
            rows=[r for r in doc["records"] if r["split"]==split]
            stats[split]=dict(groups=len({r["group"] for r in rows}),samples=len(rows))
            if kind=="boxes":
                stats[split].update(boxes=sum(r["boxes"] for r in rows),empty=sum(r["boxes"]==0 for r in rows),
                    original_splits=Counter(r["original_split"] for r in rows))
            else:
                stats[split].update(day=Counter(r["day"] for r in rows),labels=Counter(r["event"] for r in rows),
                    windows=sum(r["windows"] for r in rows),no_features=sum(not r["windows"] for r in rows))
        collections[kind]=dict(doc["summary"],file=path.as_posix(),sha256=digest(path),stats=stats)
    return dict(version=1,training=collections,
        test=dict(lock_sha256=digest(OUT/"lock.json"),created=lock["created"],sources={
            "caviar":dict(url="https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/",
               license="CC BY-SA, EC Funded CAVIAR project IST 2001 37540",
               annotations="Derived occupancy episodes in seconds, XML lower centers at 25 Hz, two views of one mall"),
            "iwdd":dict(url=collections["temporal"]["source"],license=collections["temporal"]["license"],
               annotations="Timing exceptions only. Publisher first onset in seconds, supplementary parked car/van boxes anchored by hand"),
            "street":dict(source="Yogyakarta public city camera views, local 2026-12-29 samples",
               license="Permission for redistribution unknown. Local evaluation only",
               annotations="Visual ground-contact locations and hypothetical occupancy zones. Signal stop negative")
        },protocol=lock["protocol"],limitations=lock["annotations"],raw_pixels_included=False,
        zone_units="Entry and parking rectangles in source pixels. Full monitored view on all clips. Footprints in pixels.",
        cases=cases))


def comparison(lock,pair):
    # Paired source-group resampling. Treat all mall views as a single cluster.
    groups={r["cid"]:("lisbon" if r["family"]=="caviar" else str(r["group"])) for r in lock["cases"]}
    delta={}
    rng=np.random.default_rng(317)
    for cat in CATS:
        rows=[[r for r in pair[p]["rows"] if r["category"]==cat] for p in lock["profiles"]]
        assert [r["cid"] for r in rows[0]]==[r["cid"] for r in rows[1]]
        units=sorted({groups[r["cid"]] for r in rows[0]})
        sample=rng.integers(0,len(units),size=(10000,len(units)))
        scores=[]
        for arm in rows:
            counts=np.array([[sum(r[k] for r in arm if groups[r["cid"]]==g)
                              for k in ("tp","fp","fn")] for g in units])
            tp,fp,fn=counts[sample].sum(axis=1).T
            scores.append(np.divide(2*tp,2*tp+fp+fn,out=np.full(len(tp),np.nan),where=tp+fn>0))
        diff=scores[1]-scores[0]
        m,n=[pair[name]["metrics"][cat] for name in lock["profiles"]]
        delta[cat]=dict(groups=len(units),f1=n["f1"]-m["f1"],valid_draws=int(np.isfinite(diff).sum()),
            exploratory_interval=np.nanpercentile(diff,[2.5,97.5]).tolist() if len(units)>=3 else None)
    return delta


def nearest_stationary(lock,root,result):
    """Post-hoc sensitivity only. Repeated alerts cannot claim the second closest car."""
    rows=[]
    db=root/"sandbox/logs/incidents.sqlite3"
    conn=sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        for case in lock["cases"]:
            refs=case["targets"].get("noparking")
            if refs is None:
                continue
            row=next(r.copy() for r in result["rows"] if r["cid"]==case["cid"] and r["category"]=="noparking")
            zone,=[z["id"] for z in case["zones"]["zones"] if z["type"]=="no_parking"]
            targets=set()
            delays=[]
            count=duplicates=0
            for ts,meta in conn.execute("SELECT confirmed,meta FROM incidents WHERE source=? "
                    "AND category='noparking' ORDER BY confirmed",(case["cid"],)):
                count+=1
                detail=json.loads(meta)
                if detail["zone_id"]!=zone:
                    continue
                x,_,right,bottom=detail["bbox"]
                foot=((x+right)/2,bottom)
                nearest=min(((dist(foot,e["foot"]),i) for i,e in enumerate(refs)
                             if e["start"]+4.5<=ts<=e["stop"]),default=None)
                if nearest is None or nearest[0]>45:
                    continue
                i=nearest[1]
                if i in targets:
                    duplicates+=1
                    continue
                targets.add(i)
                delays.append(ts-refs[i]["start"])
            assert count==row["tp"]+row["fp"]
            row.update(tp=len(targets),fp=count-len(targets),fn=len(refs)-len(targets),
                       duplicates=duplicates,latencies=delays)
            rows.append(row)
    finally:
        conn.close()
    return dict(rule="Post hoc, nearest eligible anchor only, earliest confirmation per anchor",
                **summarize(rows))


def aggregate():
    lock=read(OUT/"lock.json")
    assert hashes()==lock["hashes"]
    assert digest(Path("config/zones_config.json"))==(BASE/"saved/zone_sha256.txt").read_text().strip()
    baseline=read(Path("evaluation/stage3_final_results.json"))
    pair={}
    for name in lock["profiles"]:
        root=OUT/name
        assert digest(root/"lock.json")==digest(OUT/"lock.json")
        assert (root/"started").read_text().split()[0]==digest(OUT/"lock.json")
        result=read(root/"scores.json")
        result["lock_sha256"]=digest(root/"lock.json")
        assert not result["unscored"]
        result["started"]=(root/"started").read_text().split()[1]
        cohort=result["runs"]
        result["hours"]=sum(r["source_seconds"] for r in cohort.values())/3600
        result["fps"]=sum(r["calls"] for r in cohort.values())/sum(r["elapsed"] for r in cohort.values())
        result["evidence"]=dict(records=len(result["source_audit"]),assets=sum(r["assets"] for r in result["source_audit"]),
            frames=sum(r["frames"] for r in result["source_audit"]),states=Counter(r["state"] for r in result["source_audit"]))
        browser=read(root/"advanced.json")
        assert len(browser["expected"])==len(result["source_audit"])
        assert len(browser["plays"])==len(browser["expected"]) and all(r["decoded"]>0 for r in browser["plays"])
        assert browser["assets"]==result["evidence"]["assets"]
        result["browser"]=dict(records=len(browser["expected"]),played=len(browser["plays"]),assets=browser["assets"])
        result["parking_sensitivity"]=nearest_stationary(lock,root,result)
        pair[name]=result
    for c in lock["cases"]:
        x,y=[pair[p]["runs"][c["cid"]] for p in lock["profiles"]]
        assert all(x[k]==y[k] for k in ("stride","source_seconds","frames","calls","sha256","windows"))
    pilot=read(BASE/"detector_screen.json")
    failures=pilot.pop("failures")
    for rows in pilot.values():
        for row in rows:
            row.pop("predictions")
    boxes=read(BASE/"detector/export/results.json")
    boxes["settings"].pop("project")
    saved=read(BASE/"saved/benchmark.json")
    with (BASE/"unitsafe.log").open(encoding="utf-16") as f:
        text=f.read()
        assert re.search(r"Ran 124 tests",text) and "OK" in text and "Auth audit digest preserved" in text
    with (BASE/"regress.log").open(encoding="utf-16") as f:
        text=f.read()
        assert "102 passed, 0 failed" in text
        regression=dict(re.findall(r"RESULT (tests\.\w+) (\d+)",text))
        assert len(regression)==5 and set(regression.values())=={"0"}
    result=dict(scope="Experimental development and paired research pilot. No promotion.",deployment_ready=False,
        targets=dict(precision=.90,recall=.85,f1=.87),hardware=baseline["hardware"],
        stage3=dict(development=baseline["development"]["metrics"],pilot=baseline["pilot"]["metrics"],
                    storage=baseline["paired_storage"]["comparison/after"]),
        saved=dict(zone_sha256=(BASE/"saved/zone_sha256.txt").read_text(),elapsed=saved["elapsed"],
                   fps=saved["fps"],wall_fps=saved["wall_fps"],evidence=read(BASE/"saved/source_audit.json"),
                   streams=[{k:r[k] for k in ("source","calls","frames","windows")} for r in saved["runs"]]),
        exposed_failures=failures,detector_screen=pilot,prior_occupancy=read(BASE/"occupancy.json"),
        waste_probes=read(BASE/"probes.json")["summary"],training=dict(detector=boxes,
              **{m:read(BASE/m/"export/result.json") for m in ("group","early")}),
        fusion=[{k:v for k,v in row.items() if k!="grid"} for row in read(BASE/"fusion.json")],
        integrated_group=read(BASE/"group_dev/summary.json"),all_profiles_smoke=read(BASE/"trial.json"),
        paired=pair,delta=comparison(lock,pair),packages=read(BASE/"packages/index.json"),
        verification=dict(unit=124,pipeline=102,exit_codes=regression,notebook_dry_run=read(BASE/"notebook_check.json"),
            cloud_training=False,zone_browser="PASS active AI configuration updates" in
                (BASE/"editor.log").read_text(encoding="utf-16")))
    save("advanced_dataset_manifest",data_index(lock))
    save("advanced_results",result)
    print({key:r["evidence"] for key,r in pair.items()})
    print(result["delta"])


if __name__=="__main__":
    aggregate()
