"""Loopback HLS dropout during an actual zone detection with authenticated JPEG requests."""
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time

import cv2
import numpy as np
import requests
from werkzeug.serving import make_server

from .stage3_soak import feeds, isolate, MODE_AI


def run(out):
    out = out.resolve()
    if not out.is_relative_to(Path("outputs").resolve()):
        raise ValueError("Use outputs/")
    out.mkdir(exist_ok=False)
    root = out/"sandbox"
    isolate(root,"shadow")
    os.environ.update(CIVICGUARD_EVALUATION="1", CIVICGUARD_GARBAGE_DEVICE="0",
                      CIVICGUARD_EVIDENCE_POST="10")
    clip = next(r for r in json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
                if "trespass_zone" in r["roi"])
    (root/"config/zones_config.json").write_text(json.dumps(dict(version=3,cameras={"soak_b":clip["roi"]})))
    with feeds(root/"stream", False, Path(clip["local_path"])) as (ids,fault):
        from backend import dashboard as dp
        assert dp.incidents.path.is_relative_to(root)
        password = secrets.token_hex(18)+"Aa2"
        user,error = dp.auth.create_user("trial_"+secrets.token_hex(6), password,"admin")
        assert user,error
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1",0,dp.app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url = "http://127.0.0.1:"+str(server.server_port)
        client = requests.Session()
        client.trust_env = False
        token = re.search('name="csrf_token"\\s+value="([^"]+)"', client.get(url+"/login",timeout=10).text)[1]
        r = client.post(url+"/login",data=dict(username=user["username"],password=password,
                                             csrf_token=token),timeout=15,allow_redirects=False)
        assert r.status_code==302
        cams = [dp.camera_manager.get_pipeline(cid) for cid in ids]
        samples, latency = [], []
        original = dp.create_verified_event
        triggered = []
        def emit(*a,**kw):
            result = original(*a,**kw)
            if kw["category"]=="trespassing" and not triggered:
                triggered.append(time.monotonic()-start)
                fault.set()
                print("Drop",triggered[0],flush=True)
            return result
        dp.create_verified_event = emit
        start = time.monotonic()
        try:
            for cam in cams:
                assert cam.start(MODE_AI,async_open=True)[0]
            recovered = None
            last = 0
            while time.monotonic()-start < 100:
                now = time.monotonic()-start
                if triggered and now-triggered[0]>23:
                    fault.clear()
                states = [cam.to_status_dict(include_uri=False) for cam in cams]
                sample = [{k:s[k] for k in ["id","ai_state","ai_completed","ai_fps","status","ai_replaced",
                                            "stream_health"]} for s in states]
                samples.append(dict(t=now,outage=fault.is_set(),cameras=sample))
                if states[1]["status"]=="LIVE":
                    begin = time.perf_counter()
                    response = client.get(url+"/api/cameras/soak_b/snapshot.jpg?seq="+str(last),timeout=8,
                                          allow_redirects=False)
                    if response.status_code==200:
                        decoded = cv2.imdecode(np.frombuffer(response.content,np.uint8),cv2.IMREAD_COLOR)
                        assert decoded is not None
                        last = int(response.headers["X-Frame-Seq"])
                        latency.append((time.perf_counter()-begin)*1000)
                    else:
                        assert response.status_code==204
                if (triggered and not fault.is_set() and states[1]["ai_state"]=="active" and
                        states[1]["stream_health"]["retries"]>0):
                    recovered = recovered or now
                    if now-recovered>4:
                        break
                time.sleep(.25)
        finally:
            dp.camera_manager.stop_all()
            server.shutdown()
            server.server_close()
            (out/"samples.json").write_text(json.dumps(samples))
        dp.incidents.drain(90)
        with dp.incidents.db() as db:
            events = [dict(row) for row in db.execute("SELECT source,category,state,error FROM incidents")]
        result = dict(seconds=now,triggered=triggered,recovered=recovered,events=events,
                      jpeg_calls=len(latency),http_decode_p50_p95_ms=np.percentile(latency,[50,95]).tolist()
                      if latency else None, final=samples[-1])
        (out/"result.json").write_text(json.dumps(result,indent=2))
        print(result,flush=True)
        assert triggered and events and recovered and latency


if __name__=="__main__":
    run(Path(sys.argv[1]))

