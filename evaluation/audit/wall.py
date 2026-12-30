"""Exercise file sources only and simulate an outage without network."""
from .replay import dp,OUT,time,json,psutil
from unittest.mock import patch,MagicMock
from collections import defaultdict
from backend import video_source as vs, camera_manager as cm
stream=vs.VideoSource(vs.SOURCE_STREAM,"https://example.invalid/test",reconnect_interval=.01,max_reconnects=3,fps_cap=0)
stream._opened=True
stream._cap=MagicMock()
stream._stream_read_failed=True
stream._stream_frame.set()
outages=[]
with patch.object(vs,"FFmpegVideoCapture") as fake:
    fake.return_value.isOpened.return_value=False
    fake.return_value.is_blocked=False
    fake.return_value.last_error="simulated outage"
    for i in range(5):
        outages.append([stream.read()[0],stream.status,stream._reconnect_count,fake.call_count,stream._opened])
print(outages)
report={"mock_outage":outages,"stages":[]}
mgr=dp.camera_manager
ids=["cam_demo_jogja_margo","cam_demo_pasar_beas"]
pipes=[mgr.get_pipeline(i) for i in ids]
assert all(p.config["source_type"]=="file" for p in pipes)
calls=defaultdict(list)
orig=mgr.process_frame
def count(frame,ctx):
    t0=time.perf_counter()
    ts=ctx["video_ts_sec"]
    result=orig(frame,ctx=ctx)
    calls[ctx["camera_id"]].append((time.perf_counter(),ts,1000*(time.perf_counter()-t0)))
    return result
mgr.process_frame=count
proc=psutil.Process()
try:
    for n in (1,2):
        ok,err,code=mgr.start_camera(ids[n-1],cm.MODE_AI)
        assert ok,err
        time.sleep(4)
        t=time.perf_counter()
        seq=[p.frame_seq for p in pipes[:n]]
        proc.cpu_percent()
        time.sleep(15)
        dt=time.perf_counter()-t
        data=dict(wall_s=dt,cpu_pct=proc.cpu_percent()/psutil.cpu_count(),rss_mib=proc.memory_info().rss/2**20,sources={})
        for i,p in enumerate(pipes[:n]):
            a=[r for r in list(calls[p.camera_id]) if t<r[0]<=t+dt]
            data["sources"][p.camera_id]=dict(mode=p.mode,status=p.status,configured=p.cv_ctx["zones"]["configured"],
                display=p.frame_seq-seq[i],processed=len(a),source_span=a[-1][1]-a[0][1] if a else None,
                ai_hz=len(a)/dt,display_hz=(p.frame_seq-seq[i])/dt,ui_fps=p.actual_fps,
                ms=sum(x[2] for x in a)/len(a) if a else None,jpg=bool(p.get_snapshot_jpeg(False)[1]))
        print(data,flush=True)
        report["stages"].append(data)
    mgr.on_viewer_left("audit")
    report["after_viewer_left"]=[p.mode for p in pipes]
finally:
    mgr.stop_all()
    (OUT/"wall.json").write_text(json.dumps(report,indent=2))