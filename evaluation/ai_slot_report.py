"""Validate isolated run data, aggregate first passes and export a JSON report."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import statistics

from evaluation.academic_demo import verify_evidence
from evaluation.ai_slots import BASE


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_evidence(path):
    # Browser runs already verified every asset after draining the encoder.
    record = path/"verification.json"
    assets = read(record)["assets"] if record.exists() else verify_evidence(path)
    packages = []
    with sqlite3.connect((path/"logs/incidents.sqlite3").resolve().as_uri()+"?mode=ro", uri=True) as db:
        decisions = db.execute("SELECT count(*) FROM decisions").fetchone()[0]
        for uid,source,scope,session,state,raw in db.execute("SELECT id,source,scope,session,state,meta FROM incidents"):
            m = json.loads(raw)
            files = [a for a in assets if a["id"]==uid]
            roles = {f["role"]:f["sha256"] for f in files}
            for f in files:
                assert digest(path/"evidence"/f["path"])==f["sha256"]
            assert m["source"]==source and m["session"]==session
            if m.get("publication")=="ai_demo":
                assert m["profile"]=="academic_demo" and scope=="demo"
            packages.append(dict(id=uid,source=source,scope=scope,session=session,state=state,
                                 action=m.get("subtype"),publication=m.get("publication"),roles=sorted(roles),
                                 distinct_images=roles.get("original")!=roles.get("annotated"),
                                 clip_samples=sum(a["samples"] or 0 for a in files if a["role"]=="clip")))
    return dict(decisions=decisions,packages=packages,verified_asset_count=len(assets))


def trial(path):
    result = read(path/"summary.json")
    trace = read(path/"trace.json")
    events = result["first_pass"]
    sources = result["cameras"]
    for cid,c in sources.items():
        frames = trace["frames"][cid]
        c["first_generation"] = frames[0].get("generation")
        c["index_sequence_complete"] = [r["i"] for r in frames]==list(range(c["decoded"]))
        c["actor_tracker_instances"] = len({r["actor_tracker"] for r in frames})
        c["waste_tracker_instances"] = len({r["tracker"] for r in frames if r.get("tracker")})
        c["missing_waste_context_at_completion"] = sum(not r.get("tracker") for r in frames)
        c["event_count"] = sum(e["camera_id"]==cid for e in events)
        c["pass_wall_seconds"] = round(frames[-1]["end"]-frames[0]["start"],3)
    result["sample_count"] = len(trace["samples"])
    result["trace_sha256"] = digest(path/"trace.json")
    result["evidence"] = check_evidence(path)
    if (path/"wall.json").exists():
        wall = read(path/"wall.json")
        if not any(c.get("tag")=="complete" for c in wall):
            result["incomplete"] = True
            for c in sources.values():
                c["frames_in_video"] = c.pop("decoded")
                c["unobserved_at_interruption"] = c.pop("skipped")
        result["browser"] = {
            "previews":sum(c["running"] and c["is_preview"] for c in wall[0]["wall"]),
            "active":sum(c["ai_state"]=="active" for c in wall[0]["wall"]),
            "third_refused":any(c.get("thirdRefused") for c in wall),
            "published":next((c["published"] for c in wall if "published" in c),[]),
            "tile_pixel_checks":[c["tileAlert"] for c in wall if "tileAlert" in c],
            "playback":read(path/"slots.json") if (path/"slots.json").exists() else None}
    return result


def aggregate(runs):
    cameras = list(runs[0]["cameras"])
    generations, ok, roles = set(), 0, {"original","annotated","before","after","onset","clip"}
    actions = Counter()
    for r in runs:
        evidence, ui = r["evidence"], r["browser"]
        events = {e["id"]:(e["camera_id"],e["action"]) for e in r["first_pass"]}
        assert r["isolated_trackers"] and not evidence["decisions"]
        assert ui["previews"]==4 and ui["active"]==2 and ui["third_refused"]
        assert ui["playback"] and all(p["decoded"]>0 for p in ui["playback"]["plays"])
        assert sorted(p["source"] for p in ui["playback"]["plays"])==sorted(cameras)
        assert all(c["index_sequence_complete"] and not c["failures"] for c in r["cameras"].values())
        packages = evidence["packages"]
        for p in packages:
            # Receipt sessions are deterministic per file/revision. Each
            # isolated first pass creates a fresh temporal generation.
            generation = r["cameras"][p["source"]]["first_generation"]
            assert generation and generation not in generations
            generations.add(generation)
            assert p["state"]=="available" and p["publication"]=="ai_demo"
            assert p["distinct_images"] and p["clip_samples"] and set(p["roles"])==roles
            assert events[p["id"]]==(p["source"],p["action"])
            assert [p["id"],p["source"],"available","ai_detected","demo"] in ui["published"]
            actions[p["source"],p["action"]] += 1
        ok += int(sorted(p["source"] for p in packages)==sorted(cameras) and len(events)==len(cameras))
    def median(values):
        return round(statistics.median(values),2)
    stats = dict(trials=len(runs),paired_successes=ok,unique_analysis_generations=len(generations),
                 actions={f"{k[0]}/{k[1]}":v for k,v in actions.items()},
                 verified_assets=sum(r["evidence"]["verified_asset_count"] for r in runs),
                 peak_mib=max(r["peak_mib"] for r in runs),
                 median={k:median([r[k] for r in runs]) for k in ("cpu","process_cpu","gpu_busy","aggregate_fps")},
                 cameras={})
    for cid in cameras:
        cs = [r["cameras"][cid] for r in runs]
        stats["cameras"][cid] = dict(total_frames=sum(c["calls"] for c in cs),
            skipped=sum(c["skipped"] for c in cs), fps_median=median([c["overlap_fps"] for c in cs]),
            p95_gap_median_ms=median([c["wall_gap_ms"][1] for c in cs]),
            worst_gap_ms=max(c["wall_gap_ms"][2] for c in cs),
            p95_latency_median_ms=median([c["latency_ms"][1] for c in cs]))
    return stats


def main():
    import sys
    names = sys.argv[1:]
    runs = {name:trial(BASE/name) for name in names}
    walls = [r for r in runs.values() if r.get("browser",{}).get("playback")]
    mixed = {}
    for path in BASE.glob("mixed*/wall.json"):
        checks = read(path)
        mixed[path.parent.name] = dict(
            checks=[{k:v for k,v in check.items() if k not in ("groups","frames","stats","wall")} |
                    (dict(active={c["id"]:c["ai_completed"] for c in check["wall"] if c["is_ai"]},
                          previews=sum(c["is_preview"] for c in check["wall"])) if "wall" in check else {})
                    for check in checks],evidence=check_evidence(path.parent))
    zones = Path("config/zones_config.json")
    assert all(digest(BASE/name/zones)==digest(zones) for name in names)
    test_log = (BASE/"regression.log").read_bytes().replace(b"\x00",b"").decode("utf8","replace")
    tests = re.search(r"Ran (\d+) tests in (\S+)s",test_log)
    assert tests and re.search(r"(?m)^OK\b",test_log)
    report = dict(scope="Controlled file rehearsal on familiar footage. No independent accuracy claim.",
        regression=dict(tests=int(tests[1]),seconds=float(tests[2]),status="OK"),
        slot_limit=2, arrays="median, p95, maximum in milliseconds for all *_ms arrays",
        definitions="See docs/AI_SLOT_CONCURRENCY_OPTIMIZATION.md for run labels, power and first-pass boundaries.",
        zones_sha256=digest(zones),weights_sha256=digest(Path("models/detectors/garbage_demo_yolo26n.pt")),
        detector_microbenchmark=read(BASE/"micro/detectors.json"), browser_summary=aggregate(walls),
        mixed=mixed,runs=runs)
    print(json.dumps(report["browser_summary"],indent=2))
    Path(__file__).with_name("ai_slot_concurrency_results.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
