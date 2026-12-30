"""Aggregate the six-source Chrome runs. Never use elapsed wall time as evidence PTS."""
import json
import re
from pathlib import Path
import sqlite3
import statistics as st

from evaluation.ai_slot_report import BASE, check_evidence, digest, read
from evaluation.ai_slots import stats
from evaluation.prepare_wall_media import verify, timestamps

CLIPS=read(Path("videos/demo_videos/manifest.json"))["clips"]


def display(folder):
    rec=read(folder/"display.json")
    log=read(folder/"decode.json")
    cameras={}
    for clip in CLIPS:
        cid=clip["camera_id"]
        length=float(clip["final"]["duration"])
        rate=int(clip["final"]["nb_frames"])/length
        frames=log["frames"][cid]
        metric=dict(source_fps=round(rate,3),duration=length)
        captures=[r for r in frames.values() if r[0]>=rec["mark"]]
        metric.update(decode_ms=stats([r[3] for r in captures]),
                      worker_jpeg_ms=stats([r[4] for r in captures]),
                      jpeg_frames=sum(r[4]>0 for r in captures))
        if not rec["native"]:
            # Correlate a loaded object URL with the exact worker frame via X-Frame-Seq.
            data=[(ts,*frames[str(seq)]) for ts,seq in rec["old"][cid]
                  if ts>=rec["mark"] and str(seq) in frames]
            times=[t[0] for t in data]
            media=[t[2] for t in data]
            shown=len(data)-1
            metric.update(read_to_raf_ms=stats([t[0]-t[1] for t in data]),
                          encoded_to_raf_ms=stats([t[0]-t[6] for t in data]))
        else:
            all_frames=rec["native"][cid]
            current=[t for t in all_frames if t[6]==all_frames[-1][6]]
            data=[t for t in current if t[0]>=rec["mark"]]
            times=[t[0] for t in data]
            media=[t[1] for t in data]
            shown=data[-1][2]-data[0][2]
            metric.update(compositor_to_display_ms=stats([t[3] for t in data]),
                          decoder_pipeline_ms=stats([t[4] for t in data if t[4] is not None]),
                          frame_callback_fps=round((len(data)-1)*1000/(times[-1]-times[0]),3),
                          browser_drops=data[-1][5]-data[0][5])
            annotated=[r for r in current if r[7]!=""]
            if annotated:
                alerts=[r for r in annotated if r[9]>80]
                metric.update(annotated_callbacks=len(annotated),
                    mismatches=sum(round(r[1]*rate)!=int(r[7]) for r in annotated),
                    alert_callbacks=len(alerts),
                    first_overlay_s=round((annotated[0][0]-current[0][0])/1000,2),
                    first_banner_s=round((alerts[0][0]-current[0][0])/1000,2) if alerts else None)
        elapsed=(times[-1]-times[0])/1000
        duration=media[-1]-media[0]+length*sum(a>b for a,b in zip(media,media[1:]))
        metric.update(seconds=round(elapsed,2),frames=shown,fps=round(shown/elapsed,3),
                      speed=round(duration/elapsed,5),equivalent_duration_s=round(length*elapsed/duration,3),
                      update_interval_ms=stats([b-a for a,b in zip(times,times[1:])]))
        cameras[cid]=metric
    mem=log["memory"]
    summary=read(folder/"summary.json")
    return dict(display=cameras,peak_python_rss_mib=round(max(r[1] for r in mem)/2**20),
                peak_child_rss_mib=round(max(r[2] for r in mem)/2**20),inference=summary)


def evidence(folder,result):
    report=check_evidence(folder)
    rows=report["packages"]
    cameras=result["inference"]["cameras"]
    events=result["inference"]["first_pass"]
    ui=read(folder/"slots.json")
    wall=read(folder/"wall.json")[0]["wall"]
    assert sum(c["is_preview"] and c["running"] for c in wall)==4
    assert sum(c["is_ai"] and c["ai_state"]=="active" for c in wall)==2
    assert sorted(p["source"] for p in rows)==sorted(cameras)
    assert sorted(p["source"] for p in ui["plays"] if p["decoded"]>0)==sorted(cameras)
    assert report["decisions"]==0 and result["inference"]["isolated_trackers"]
    assert {p["id"] for p in rows}=={p["id"] for p in events}
    timelines={item["id"]:item for item in read(folder/"timelines.json")}
    trace=read(folder/"trace.json")["frames"]
    with sqlite3.connect((folder/"logs/incidents.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        for p in rows:
            uid,cid=p["id"],p["source"]
            assert p["state"]=="available" and p["publication"]=="ai_demo" and p["distinct_images"]
            assert cameras[cid]["failures"]==0 and cameras[cid]["skipped"]==0
            assert [r["i"] for r in trace[cid]]==list(range(cameras[cid]["decoded"]))
            assert timelines[cid]["frames"]==len(trace[cid])
            assert [r["i"] for r in trace[cid] if r["alert"]]==timelines[cid]["alerts"]
            timing=result["display"][cid]
            assert timing["mismatches"]==0 and timing["alert_callbacks"]>0
            confirm,raw=db.execute("select confirmed,meta from incidents where id=?",(uid,)).fetchone()
            meta=json.loads(raw)
            assets={role:(folder/"evidence"/path,json.loads(info)) for role,path,info in db.execute(
                "select role,path,info from assets where incident=?",(uid,))}
            assert abs(trace[cid][meta["decision_frame"]]["pts"]-confirm)<.0001
            assert all(abs(assets[k][1]["time"]-confirm)<.0001 for k in ("original","annotated"))
            media,info=assets["clip"]
            times=info["timestamps"]
            pts=timestamps(media)
            assert times[0]<=confirm<=times[-1] and len(pts)==len(times)
            error=max(abs(x-t+times[0]) for t,x in zip(times,pts))
            assert error<=.003
            p.update(confirmation_s=confirm,frame=meta["decision_frame"],clip_start_s=times[0],
                     clip_end_s=times[-1],max_mux_error_ms=round(error*1000,3),
                     generation=trace[cid][0]["generation"])
    report["chrome"]=ui["plays"]
    return report


def main():
    controls={name:display(BASE/name) for name in ["playBefore","playPilot"]}
    runs={}
    for i in range(1,6):
        tag=f"natural{i}"
        result=display(BASE/tag)
        result["evidence"]=evidence(BASE/tag,result)
        runs[tag]=result
    pairs=[p for r in runs.values() for p in r["evidence"]["packages"]]
    assert len({p["generation"] for p in pairs})==len(pairs)
    testlog=(BASE/"playback_regression.log").read_bytes().replace(b"\0",b"").decode("utf8","replace")
    regression=re.search(r"Ran (\d+) tests in (\S+)s",testlog)
    assert regression and re.search(r"(?m)^OK\b",testlog)
    medians={}
    for c in CLIPS:
        cid=c["camera_id"]
        src=Path(c["local_path"])
        wall=Path("outputs/video_playback/wall")/(digest(src)+".mp4")
        rows=[r["display"][cid] for r in runs.values()]
        medians[cid]={key:st.median(r[key] for r in rows) for key in
                        ("speed","fps","equivalent_duration_s","browser_drops")}
        medians[cid].update(
            median_gap_ms=st.median(r["update_interval_ms"][0] for r in rows),
            p95_gap_ms=st.median(r["update_interval_ms"][1] for r in rows),
            compositor_ms=st.median(r["compositor_to_display_ms"][0] for r in rows),
            max_rendition_pts_error=verify(timestamps(src),wall),wall_bytes=wall.stat().st_size,
            source_sha256=digest(src))
    perf={k:st.median(r["inference"][k] for r in runs.values())
          for k in ("cpu","gpu_busy","process_cpu","aggregate_fps")}
    perf["max_mib"]=max(r["inference"]["peak_mib"] for r in runs.values())
    perf["peak_python_rss_mib"]=max(r["peak_python_rss_mib"] for r in runs.values())
    perf["peak_child_rss_mib"]=max(r["peak_child_rss_mib"] for r in runs.values())
    perf["inference_fps"]={cid:st.median(r["inference"]["cameras"][cid]["overlap_fps"]
                          for r in runs.values()) for cid in next(iter(runs.values()))["inference"]["cameras"]}
    summary=dict(trials=len(runs),first_pass_packages=len(pairs),medians=medians,resources=perf,
                 regression=dict(status="OK",tests=int(regression[1]),seconds=float(regression[2])),
                 verified_assets=sum(r["evidence"]["verified_asset_count"] for r in runs.values()),
                 views=read(BASE/"natural1/views.json"))
    print(json.dumps(summary,indent=2))
    report=dict(notes="Controlled file replay. Timing arrays are median, p95 and maximum in ms. See the playback document for definitions.",
                summary=summary,controls=controls,runs=runs)
    Path(__file__).with_name("video_playback_results.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    main()
