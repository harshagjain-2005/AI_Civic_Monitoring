"""Chrome CDP exercise for a local, camera-isolated Stage 2 sandbox."""
from pathlib import Path
import json
import logging
import secrets
import subprocess
import sys
import threading

from werkzeug.serving import make_server
from .evidence_stage2 import setup


def main(out, mode):
    out = out.resolve()
    if mode in ("slots","mixed"):
        from .ai_slots import setup as slot_setup, Probe
        from .academic_demo import verify_evidence
        if "--unified" in sys.argv:
            from .unified import setup as unified_setup
            dp, root, clips = unified_setup(out)
        else:
            dp, root, clips = slot_setup(out.name, "academic_demo" if mode=="slots" else "original")
        assert out == root
        cameras = [c["camera_id"] for c in clips]
        if mode=="slots" and "--unified" not in sys.argv:
            probe = Probe(dp,root)
            if "--playback" in sys.argv:
                from .playback_probe import PlaybackProbe
                timing = PlaybackProbe(dp, root)
    elif mode=="academic":
        from .academic_demo import setup as academic_setup, verify_evidence
        dp, root = academic_setup(out), out
    elif mode=="advanced":
        from .advanced.paired import setup
        dp, root = setup(out.name, out)[0:2]
    elif mode=="independent":
        from .stage3_independent import OUT, sandbox
        assert out == OUT.resolve()
        dp, root = sandbox(json.loads((out/"lock.json").read_bytes())["cases"])
    else:
        dp, root = setup(out, fresh=mode in ("workers","missing"))
    if mode=="missing":
        # Real historical metadata in an otherwise empty sandbox. No originals moved.
        historical = json.loads(Path("logs/violation_history.json").read_bytes())
        dp.incidents.migrate(historical[:1])
    password = secrets.token_urlsafe(24)+"aZ4"
    user = "check_"+secrets.token_hex(5)
    admin, error = dp.auth.create_user(user, password, "admin")
    assert admin, error
    if mode not in ("slots","mixed"):
        cameras = list(dp.incidents.cameras)
    dp.auth.save_user_wall_preferences(admin["id"], slots=cameras)
    stats = {}
    import time
    telemetry = "--progressive" in sys.argv
    timings = {}
    process = dp.camera_manager.process_frame

    def instrument(frame, ctx):
        cid, t = ctx["camera_id"], ctx["video_ts_sec"]
        result = process(frame,ctx=ctx)
        if telemetry:
            ov = ctx.get("latest_overlays") or {}
            box = any(ov.get(k) for k in ("vehicles","persons","garbage"))
            alert = bool(ov.get("demo_alert") or ov.get("banners"))
            timings.setdefault(cid,[]).append([round(time.time()*1000),ctx["disposal_frame_index"],box,alert])
        row = stats.setdefault(cid, dict(calls=0, loops=0, tracks=0, first=t, windows=0))
        if mode in ("academic","slots"):
            alert = (ctx.get("latest_overlays") or {}).get("demo_alert")
            row["alert"] = bool(alert and alert["actor_bbox"] and alert["bbox"])
            if "--unified" in sys.argv:
                row["alert"] |= bool((ctx.get("latest_overlays") or {}).get("banners"))
            row["alert_frames"] = row.get("alert_frames",0) + int(row["alert"])
            if row["alert"]:
                row.setdefault("first_alert_pass",row["loops"]+1)
        if t < row.get("last",0):
            row["loops"] += 1
        row.update(calls=row["calls"]+1,last=t,maximum=max(t,row.get("maximum",0)),
                   tracks=max(row["tracks"],sum(len(tr.tracked_stracks)
                              for tr in ctx["coco_model"].predictor.trackers)),
                   windows=max(row["windows"],dp.disposal.health.get(cid,{}).get("action_windows",0)))
        return result

    dp.camera_manager.process_frame = instrument

    @dp.app.get("/api/stage2-progress")
    @dp.auth.admin_required
    def progress():
        if mode in ("mixed","slots"):
            return dict(stats=stats, frames={c["camera_id"]:int(c["final"]["nb_frames"]) for c in clips},
                        groups={c["category"]:[v["camera_id"] for v in clips
                        if v["category"]==c["category"]] for c in clips},
                        wall=[{k:c[k] for k in ("id","is_ai","is_preview","ai_state","ai_completed","running","ai_fps")}
                              for c in dp.camera_manager.list_cameras(include_uri=False)])
        return stats

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1",0,dp.app,threaded=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        subprocess.run(["node",str(Path(__file__).with_suffix(".cjs")),str(server.server_port),
                        str(root/("browser-"+user)),str(out),mode,user,*sys.argv[3:]],
                       input=password,text=True,check=True,timeout=1200 if telemetry else 750)
    finally:
        server.shutdown()
        dp.camera_manager.stop_all()
        if telemetry:
            (out/"analysis-timing.json").write_text(json.dumps(timings))
        if mode=="slots" and "--playback" in sys.argv:
            timing.finish()
        if mode in ("mixed","slots"):
            dp.incidents.drain(150)
            if mode=="slots" and "--unified" not in sys.argv and probe.rows:
                probe.report()
            (out/"verification.json").write_text(json.dumps(dict(stats=stats, assets=verify_evidence(root)),indent=2))
        if mode=="workers":
            (out/"benchmark.json").write_text(json.dumps(stats,indent=2))
        if mode=="academic":
            dp.incidents.drain()
            with dp.incidents.db() as db:
                assert not db.execute("SELECT 1 FROM decisions").fetchone()
            assert not dp._operational_history()
            report = dict(stats=stats, events=list(dp.disposal.recent), assets=verify_evidence(root))
            (out/"verification.json").write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])
