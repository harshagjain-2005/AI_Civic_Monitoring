"""Summarize local measurements without exporting evidence, session IDs or stream addresses."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np

BASE = Path("outputs/stage3")


def read(p):
    return json.loads(Path(p).read_bytes())


def data(name):
    return read(BASE/name)


def series(values):
    return np.percentile(values,[50,95,100]).round(4).tolist() if values else None


def logs(name):
    return (BASE/(name+".log")).read_text(encoding="utf-16",errors="replace")


def soak(name):
    samples = [json.loads(s) for s in (BASE/name/"samples.jsonl").read_bytes().splitlines()]
    result = data(name+"/end.json")
    result.update(samples=len(samples),stat_order=["median","p95","max"])
    for mode in ("preview","ai_active"):
        subset = [s for s in samples if s["cameras"][0]["mode"]==mode]
        if not subset:
            continue
        r = {k:series([s[k] for s in subset]) for k in ("rss","cpu","gpu","vram")}
        r["rss_first_last"] = [subset[i]["rss"] for i in [0,-1]]
        r["duration_s"] = subset[-1]["seconds"]-subset[0]["seconds"]
        r["sources"] = {}
        for index in range(len(subset[0]["cameras"])):
            cams = [s["cameras"][index] for s in subset]
            a,b = cams[0],cams[-1]
            transitions = [(s["seconds"],row["state"],row["generation"]) for s,row,prev in
                           zip(subset[1:],cams[1:],cams) if (row["state"],row["generation"])!=
                           (prev["state"],prev["generation"])]
            r["sources"][a["id"]] = dict(states=Counter(row["state"] for row in cams),
                seq_per_s=(b["seq"]-a["seq"])/r["duration_s"],
                completed_per_s=(b["ai"]-a["ai"])/r["duration_s"],
                inference_ms=series([row["ms"] for row in cams if row["ms"] is not None]),
                age_s=series([row["health"]["age_seconds"] for row in cams if row["health"]["age_seconds"] is not None]),
                samples_older_than_2s=sum((row["health"]["age_seconds"] or 0)>2 for row in cams),
                transitions=transitions, last=b)
        result[mode]=r
    return result


def storage(folder):
    root = BASE/folder/"sandbox"
    archive = root/"logs/incidents.sqlite3"
    db = sqlite3.connect(archive.resolve().as_uri()+"?mode=ro",uri=True)
    try:
        meta = {}
        for uid,cid,payload in db.execute("SELECT id,source,meta FROM incidents"):
            m = json.loads(payload)
            item = {key:m.get(key) for key in ["profile","required_seconds","source_drops","score_type",
                                               "confidence","clip_crf","requested","verification"]}
            if m.get("stationary"):
                times = [row[0] for row in m["stationary"]]
                item.update(stationary_span=times[-1]-times[0], stationary_samples=len(times))
            meta[cid if cid not in meta else f"{cid}#{len(meta)+1}"] = item
            item["metadata_json_bytes"] = len(payload.encode())
            item["assets"] = {role:json.loads(info)["bytes"] for role,info in db.execute(
                "SELECT role,info FROM assets WHERE incident=?",(uid,))}
            item["asset_bytes"] = sum(item["assets"].values())
        return dict(incidents=meta,db_bytes=archive.stat().st_size,
                    free_pages=db.execute("PRAGMA freelist_count").fetchone()[0],
                    page_bytes=db.execute("PRAGMA page_size").fetchone()[0],
                    auto_vacuum=db.execute("PRAGMA auto_vacuum").fetchone()[0],
                    integrity=db.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        db.close()


def benchmark(folder, workers=False):
    info = data(folder+"/benchmark.json")
    result = dict(benchmark=info,storage=storage(folder))
    for file in ("verified","profile","restart","workers" if workers else "replay"):
        if (BASE/folder/(file+".json")).is_file():
            result[file]=data(folder+"/"+file+".json")
    if not workers:
        for r in info["runs"]:
            for review in r["reviews"]:
                review.pop("id",None)
        result["inference_calls"] = sum(r["calls"] for r in info["runs"])
        result["decoded_frames"] = sum(r["frames"] for r in info["runs"])
    for key in ("workers","restart","replay"):
        if key in result:
            result[key].pop("expected",None)
    return result


def compare_media(demos):
    """Compare each indexed asset with the corresponding original implementation asset."""
    keys = ("comparison/before/outputs/control", "comparison/after", "matched")
    baseline = None
    changes = {}
    for folder in keys:
        run = demos[folder]
        db = BASE/folder/"sandbox/logs/incidents.sqlite3"
        with sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True) as connection:
            rows = connection.execute("SELECT source,category,role,info FROM assets a "
                                      "JOIN incidents i ON a.incident=i.id")
            media = {(s,c,r):json.loads(info)["sha256"] for s,c,r,info in rows}
        connection.close()
        assert len(media)==sum(r["assets"] for r in run["verified"])==30
        assert run["inference_calls"]==1442 and run["decoded_frames"]==4284
        if baseline is None:
            baseline = media
            original = run["benchmark"]["bytes"]
        assert media.keys()==baseline.keys()
        size = run["benchmark"]["bytes"]
        changes[folder] = dict(matching_hashes=sum(media[k]==baseline[k] for k in media),
                               different_roles=sorted({k[-1] for k in media if media[k]!=baseline[k]}),
                               assets=len(media),bytes_saved=original-size,reduction=1-size/original)
    return changes


def saved_geometry():
    """Test the positions from the successful fixture replay against the saved outlines."""
    import cv2
    clips = read("videos/demo_videos/manifest.json")["clips"]
    sizes = {v["camera_id"]:[v["final"]["width"],v["final"]["height"]] for v in clips}
    zones = data("saved/sandbox/config/zones_config.json")["cameras"]
    result = {cid:dict(enabled=[z["type"] for z in doc["zones"] if z["enabled"]])
              for cid,doc in zones.items()}
    db = BASE/"finaldemos/sandbox/logs/incidents.sqlite3"
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as connection:
        for cid,m in connection.execute("SELECT source,meta FROM incidents WHERE category='noparking'"):
            region, = [z for z in zones[cid]["zones"] if z["enabled"] and z["type"]=="no_parking"]
            poly = np.array(np.array(region["points"])*sizes[cid],dtype=np.float32)
            distances = [cv2.pointPolygonTest(poly,(x,y),True) for t,x,y in json.loads(m)["stationary"]]
            result[cid].update(fixture_trace_samples=len(distances),
                               inside_saved=sum(d>=0 for d in distances),
                               signed_distance_px=[min(distances),max(distances)])
    connection.close()
    return result


def development():
    cases = data("diagnosis/cases.json")
    scores = data("temporal/mixed.json")["scores"]
    stats = defaultdict(lambda: np.zeros((2,3)))
    cpu,gpu = [],[]
    for cid,record in cases.items():
        run = data("integrated/"+cid+".json")
        assert run["health"]["action_sha256"]==data("fit/results.json")[1]["sha256"]
        on = record["onset"]
        positive = record["subtype"]!="normal"
        hit = int(positive and any(abs(e["release"]-on)<=2 for e in run["events"]))
        cpu.append(run["cpu_percent"])
        gpu.append(run["gpu_mean_percent_peak_mib"][0])
        record["stage3"] = dict(tp=hit,fp=len(run["events"])-hit,fn=int(positive)-hit,
            events=[{k:e[k] for k in ("release","time","action","confidence")} for e in run["events"]],
            peak=max((s[2] for s in scores[cid]),default=None),suppressed=run["health"]["action_suppressed"])
        for i,row in enumerate([record,record["stage3"]]):
            stats[record["group"]][i] += [row["tp"],row["fp"],int(positive)-row["tp"]]
    groups = np.stack(list(stats.values()))
    sample = np.random.default_rng(317).integers(0,len(groups),(10000,len(groups)))
    tp,fp,fn = groups[sample].sum(axis=1).transpose(2,0,1)
    f1 = 2*tp/(2*tp+fp+fn)
    return dict(cases=cases,paired_group_bootstrap_95_delta_f1=np.percentile(f1[:,1]-f1[:,0],[2.5,97.5]).tolist(),
                groups=len(groups),cpu_gpu_medians=[float(np.median(v)) for v in (cpu,gpu)],
                metrics=data("integrated/summary.json"))


def dataset():
    root = Path("datasets/MIVIA-IWDD-500")
    summary = read(root/"splits/summary.json")
    disjoint = set()
    hashes = set()
    for name,row in summary.items():
        manifest = (root/"splits"/(name+".jsonl")).read_bytes()
        assert sha256(manifest).hexdigest()==row["sha256"]
        clips = [json.loads(x) for x in manifest.splitlines()]
        audit = [read(root/"audit"/f"vid{x['id']:04}.json") for x in clips]
        row.update(light=Counter(a["light"] for a in audit),
                   resolutions=Counter(f"{a['width']}x{a['height']}" for a in audit),
                   flagged=sum(bool(a["issues"]) for a in audit),
                   rate_range=[f(a["fps"] for a in audit) for f in [min,max]])
        if name!="quarantine":
            groups = {x["group"] for x in clips}
            files = {x["sha256"] for x in clips}
            assert not (groups & disjoint or hashes & files)
            disjoint.update(groups)
            hashes.update(files)
    return summary


def assemble():
    old = read("evaluation/garbage/stage1_results.json")
    prior = read("evaluation/evidence_stage2_results.json")
    pilot = data("independent/scores.json")
    frozen = data("independent/lock.json")
    pilot["lock_sha256"] = sha256((BASE/"independent/lock.json").read_bytes()).hexdigest()
    assert (BASE/"independent/started").read_text().startswith(pilot["lock_sha256"])
    pilot.update(protocol={k:v for k,v in frozen.items() if k not in ("cases","hashes")},
                 files=frozen["hashes"],
                 videos=[data("independent/"+v["cid"]+".json") for v in frozen["cases"]],
                 inputs=[dict(cid=v["cid"],sha256=v["sha256"],family=v["family"]) for v in frozen["cases"]],
                 browser=data("independent/independent.json")["plays"])
    pilot["unique_seconds"]=sum(r["source_seconds"] for r in pilot["videos"])
    pilot["unique_calls"]=sum(r["calls"] for r in pilot["videos"])
    pilot["source_audit"]=data("independent/source_audit.json")
    pilot["unique_fps"]=pilot["unique_calls"]/sum(r["elapsed"] for r in pilot["videos"])
    experiments = {}
    for view,best in zip(("crop","mixed"),data("fit/results.json")):
        runs = data(f"fit/{view}/mc3_18_context.history.json")
        experiments[view]=dict(selected=best, settings=data(f"fit/{view}/settings.json"),
            last={k:v for k,v in runs[-1].items() if k!="grid"},grid=runs[best["epoch"]-1]["grid"])
    commands = [line.split() for line in (BASE/"commands.txt").read_text().splitlines() if line.strip()]
    demos = {folder:benchmark(folder,"workers" in folder) for folder in
             ["matched","demos","workers","finaldemos","finalworkers"]}
    for folder in ("comparison/before/outputs/control","comparison/after","saved"):
        demos[folder]=benchmark(folder)
    demos["saved"]["zone_sha256"] = (BASE/"saved/zone_sha256.txt").read_text().strip()
    demos["saved"]["geometry"] = saved_geometry()
    demos["saved"]["source_audit"] = data("saved/source_audit.json")
    sidewalk = data("diagnosis/sidewalk.json")
    sidewalk["health"].pop("generation",None)
    future = data("future/lisbon/reserve.json")
    for row in future["files"]:
        assert row["sha256"]==sha256((BASE/"future/lisbon"/row["name"]).read_bytes()).hexdigest()
        assert row["sha256"] not in {v["sha256"] for v in pilot["inputs"]}
        row.pop("url")
    audit = json.loads(logs("zoneaudit"))
    assert "Ran 116 tests" in logs("finalunits") and "OK" in logs("finalunits")
    assert "102 passed, 0 failed" in logs("finalpipeline")
    for module in ("garbage","noparking","trespassing"):
        row = pilot["metrics"][module]
        row["zero_alarm_poisson_upper_95_per_negative_hour"] = (
            float(-np.log(.05)*3600/row["negative_seconds"]) if
            row["negative_seconds"] and not row["negative_alerts"] else None)
    assert len(pilot["source_audit"])==len(pilot["browser"])==sum(
        len(row["predictions"]) for row in pilot["rows"])
    assert all(r["storage"]["integrity"]=="ok" for r in demos.values())
    assert all(int(line[-1])==0 for line in commands)
    return dict(stage=3,scope="local research only",date="2026-12-29",production_clearance=False,
        defaults=dict(mode="shadow",profile="original",parking_jitter=False),
        recommended_ai_feeds=1, tested_simultaneous_ai_feeds=2,
        gate=dict(precision=.90,recall=.85,f1=.87,negative_alerts_per_hour=.5,demonstrated=False),
        hardware=dict(cpu="i5-12450H",logical_cpus=12,ram_gib=15.65,gpu="RTX 2050",vram_gib=4),
        coverage=dict(development="60 IWDD selection clips, 38 groups",
                      pilot="11 clips, single use, seven views or groups, only one dumping positive",
                      long_trials="Initial architecture. External preview only. Local patterns, preview then AI.",
                      saved="Actual geometry copied into isolated store, one pass",
                      finaldemos="Two sampled passes with fixture polygons",
                      finalworkers="One sequential browser worker trial with fixture polygons"),
        readiness=dict(academic="CONDITIONAL GO",supervised="CONDITIONAL GO",operational="NO-GO"),
        definitions=dict(fps="completed process_frame calls per second in sequential source loops",
                         wall_fps="calls per second with application setup inside timer and archive drain",
                         evidence="decode and checksum success separate from temporal completeness",
                         uncertainty="Wilson intervals for nominal independent events, clustered views limit interpretation"),
        baseline=dict(original=[0,0,30],hybrid=[2,1,28],reliability_cached=[5,2,25],
                      action=old["prior"],stage1=old["stage1"],stage2=prior["matched"]["refined"]),
        dataset=dataset(),hub=data("hub.json"),training=experiments,development=development(),pilot=pilot,
        threshold_sweep=data("temporal/grid.json"),lookahead=data("temporal/mixed.json")["grid"],
        release_ablation={k:{i:len(r["events"]) for i,r in data(k+".json").items() if r["events"]}
                          for k in ("release","refined")},
        sidewalk=sidewalk, future_reserve=future, dwell_development=data("dwell/result.json"),
        paired_storage=compare_media(demos),
        parking=[json.loads(s) for s in (BASE/"parking/scores.jsonl").read_bytes().splitlines()],
        replays=demos,soaks={k:soak(k) for k in ("external","local")},
        interruption=data("interruption/result.json"),
        zone_audit=dict(sources=audit["sources"],effective=len(audit["effective"]),
                        invalid=[z for z in audit["effective"] if not z["valid"]],
                        adjacent=audit["normalized_adjacent_duplicates"]),
        regression=dict(units_passed=116,pipeline_passed=102,exit_codes={line[-2]:int(line[-1]) for line in commands},
                        smoke=[line for line in logs("smoke").splitlines() if line.startswith(
                            ("VideoSource decoded","Detector pair","Login, pages"))],
                        checks={k:[line for line in logs(k).splitlines() if line.startswith("PASS")]
                                for k in ["zoneprocess","zoneintegration","incidents","stream","smoke","fullview"]}),
        preservation=data("checkpoint/reconciled.json"))


if __name__=="__main__":
    dest = Path(sys.argv[1])
    result = assemble()
    with dest.open("x",encoding="utf-8") as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write("\n")

