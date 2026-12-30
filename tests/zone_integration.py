"""Run in its own process with python -B -m tests.zone_integration."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

import numpy as np

from evaluation.garbage.replay import isolate
from garbage_monitoring.config import destination
from tests.garbage_monitoring.test_disposal import CFG, clip


def rectangle(x, right):
    return [[x, .1], [right, .1], [right, .9], [x, .9]]


def zone(kind, uid, points, **options):
    return dict(id=uid, name=uid, type=kind, color="#ff00ab", points=points, **options)


def check(root):
    from backend import dashboard as dp
    assert Path(dp.ZONES_CONFIG_FILE).is_relative_to(root)
    assert Path(dp.disposal.path).is_relative_to(root)
    password = secrets.token_urlsafe(24) + "Aa2"
    for role in ("admin", "operator"):
        user, error = dp.auth.create_user("zone_" + role, password, role)
        assert user, error

    def login(role="admin"):
        c = dp.app.test_client()
        token = re.search(r'name="csrf_token"\s+value="([^"]+)"', c.get("/login").text)[1]
        res = c.post("/login", data=dict(username="zone_"+role, password=password, csrf_token=token))
        assert res.status_code in (302, 303), res.status_code
        with c.session_transaction() as s:
            return c, {"X-CSRFToken": s["_csrf_token"]}

    client, headers = login()
    def read(cid):
        return client.get("/api/zones?camera_id="+cid).get_json()

    def post(cid, zones, revision=0):
        return client.post("/api/zones", headers=headers,
                           json=dict(camera_id=cid, zones=zones, revision=revision))

    left, right = rectangle(.01,.45), rectangle(.55,.99)
    rows = [zone(k, k+suffix, pts) for k in ("trespassing","no_parking","monitored_zones")
            for suffix, pts in (("_left",left), ("_right",right), ("_overlap",left))]
    rows.extend([zone("authorized_bin_zones","bin",rectangle(.24,.35)),
                 zone("trespassing","off",rectangle(.01,.99),enabled=False)])
    op, op_headers = login("operator")
    assert op.get("/api/zones?camera_id=lab").status_code == 200
    assert op.post("/api/zones", headers=op_headers, json=dict(camera_id="lab", zones=rows,revision=0)).status_code == 403
    assert client.post("/api/zones", json={}).status_code == 403
    assert dp.app.test_client().get("/api/zones").status_code == 401
    assert dp.app.test_client().get("/api/zones/unknown/video").status_code in (302,401)
    demo = next(c for c in dp.camera_manager.list_cameras(include_uri=True)
                if c["source_uri"].startswith("videos/demo_videos/"))
    assert op.get("/api/zones/"+demo["id"]+"/video").status_code == 403
    print("PASS RBAC and CSRF")
    for value in ([[0,0],[1,1]], [[0,0],[.3,.3],[.6,.6]], [[0,0],[1,1],[0,1],[1,0]],
                  [[0,0],[1,0],[0,0]], [[0,0],[1.1,0],[0,1]], [[0,0],[1,0],[0,float('nan')]]):
        assert post("lab",[zone("trespassing","a",value)]).status_code == 400
    assert post("lab",[rows[0],rows[0]]).status_code == 400
    for params in ("width=0&height=240", "width=640", "width=no&height=no", "height=-2"):
        assert client.get("/api/zones?camera_id=lab&"+params).status_code == 400
    assert not read("lab")["zones"]
    print("PASS invalid boundaries and duplicate IDs")
    assert post("lab",rows).status_code == 200
    saved = read("lab")
    assert len(saved["zones"]) == 11
    assert read("other")["zones"] == []
    assert dp.get_zones_for_camera("lab",640,480)["count"] == 11
    assert len(dp.get_zones_for_camera("lab",320,240)["regions"]) == 10
    assert dp.get_zones_for_camera("lab",320,240)["trespass_zone"][1].tolist() == [144,24]
    with patch.object(dp,"atomic_json_dump",side_effect=OSError("disk full")):
        assert post("lab",[],1).status_code == 500
    assert read("lab") == saved
    assert client.post("/logout",headers=headers).status_code in (302,303)
    client, headers = login()
    assert read("lab") == saved
    print("PASS durable metadata, scaling, independent sources, failed save, logout and login")
    path = Path(dp.ZONES_CONFIG_FILE)
    raw = path.read_bytes()
    path.write_bytes(b"{")
    assert client.get("/api/zones?camera_id=lab").status_code == 503
    assert not dp.get_zones_for_camera("lab")["configured"]
    path.write_bytes(raw)
    assert read("lab") == saved
    print("PASS suspend on corrupt configuration, recover without restart")
    sessions = [login(),login()]
    def compete(i):
        c, h = sessions[i]
        return c.post("/api/zones", headers=h, json=dict(camera_id="race", revision=0, zones=rows[i:i+1])).status_code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(compete,[0,1])) == [200,409]
    assert len(read("race")["zones"]) == 1
    print("PASS concurrent readers cannot overwrite a newer revision")
    cam = "lab"
    ctx = dict(camera_id=cam, camera_name="Lab", garbage_tracks={},trespass_tracks={},nopark_tracks={},
               garbage_model=object(),coco_model=object(), zones=dp.get_zones_for_camera(cam,640,320))
    img = np.zeros((320,640,3),np.uint8)
    def actor(x, ident):
        return dict(id=ident, label="person", bbox=(x-15,75,x+15,160), ground_point=(x,160),
                    center=(x,115),confidence=.9)
    people = [actor(100,1),actor(530,2),actor(320,3)]
    vehicles = [dict(actor(x,i),label="car") for x,i in [(160,4),(460,5)]]
    with patch.object(dp,"run_person_vehicle_detection",return_value=(people,vehicles)), \
         patch.object(dp.disposal,"process",return_value=[]), patch.object(dp,"create_verified_event") as log:
        for i in range(72):
            dp.process_frame(img,ctx,i/10)
        hits = [(call.kwargs["category"],call.kwargs["track_id"],call.kwargs["zone_id"]) for call in log.call_args_list]
        assert sorted(hits) == [("noparking",4,"no_parking_left"),("noparking",5,"no_parking_right"),
                                ("trespassing",1,"trespassing_left"),("trespassing",2,"trespassing_right")],hits
        assert post(cam,[],1).status_code == 200
        dp.process_frame(img,ctx,7.3)
        assert not ctx["nopark_tracks"] and not ctx["trespass_tracks"]
        assert not dp.get_zones_for_camera(cam)["configured"]
    print("PASS separate tracks, overlap dedup, disabled zones and live removal")
    # A blocked decoder/model must not prevent an operator disabling a rule.
    started, resume = threading.Event(), threading.Event()
    def stall(*args, **kwargs):
        started.set()
        assert resume.wait(8), "Save stalled behind inference"
        return people, vehicles
    assert post(cam, rows, 2).status_code == 200
    with patch.object(dp, "run_person_vehicle_detection", side_effect=stall), \
         patch.object(dp.disposal, "process", return_value=[]), ThreadPoolExecutor(1) as pool:
        job = pool.submit(dp.process_frame, img, ctx, 8.)
        assert started.wait(3)
        try:
            assert post(cam, [], 3).status_code == 200
        finally:
            resume.set()
        job.result(timeout=5)
        assert not ctx["nopark_tracks"] and not ctx["trespass_tracks"]
    print("PASS save during stalled inference, discard superseded frame")
    test_parking(dp)
    assert post("reviewlab",rows).status_code == 200
    policy = dp.disposal.policies["reviewlab"]
    assert destination(policy,(185,160),(640,320)) == "authorized"
    assert destination(policy,(470,160),(640,320)) == "monitored"
    assert destination(policy,(320,160),(640,320)) == "unknown"
    # Deterministic observed trajectories exercise the existing temporal verifier.
    with patch.dict(dp.disposal.cfg, CFG):
        dp.disposal.recent.clear()
        for off in (0,280):
            context = {}
            for t, actors, objects in clip(offset=off):
                dp.disposal.process(context,"reviewlab",t,img,actors,None,objects)
            if not off:
                assert not dp.disposal.recent
        assert [e["zone_id"] for e in dp.disposal.recent] == ["monitored_zones_right"]
    assert client.put("/api/garbage/policies/reviewlab", headers=headers,json={"monitored_zones":[left]}).status_code == 200
    assert len(read("reviewlab")["zones"]) == 8
    assert read("reviewlab")["revision"] == 2
    print("PASS multiple dumping areas, authorized exclusion, temporal review, compatibility API")
    files = [c["source_uri"] for c in dp.camera_manager.list_cameras(include_uri=True)
             if c["source_uri"].startswith("videos/demo_videos/")]
    keys = []
    for path in [files[0], files[1], files[0]]:
        res = client.post("/start",headers=headers,json={"source_type":"file","source_url":path})
        assert res.status_code == 200, res.text
        keys.append(client.get("/api/status").json["direct_zone_id"])
        assert client.post("/stop",headers={**headers,"Accept":"application/json"}).status_code == 200
    assert keys[0] and keys[0] != keys[1] and keys[0] == keys[2]
    print("PASS stable per-file direct input keys")
    assert post("default",[],read("default")["revision"]).status_code == 200
    checked = {cid: read(cid) for cid in ["default","lab","reviewlab","race"]}
    subprocess.run([sys.executable, "-B", "-c", """
import json, sys
from backend import dashboard as dp
for cid, doc in json.load(sys.stdin).items():
    with dp._zones_lock:
        entry = dp._zone_entry(cid)
        assert entry["revision"] == doc["revision"] and entry["zones"] == doc["zones"]
assert dp.disposal.policies["reviewlab"]["monitored_zones"]
assert not dp.has_camera_zones("default")
print("PASS fresh backend restart including empty default and deleted zones")
"""],input=json.dumps(checked),text=True,check=True,timeout=120)
    dp.camera_manager.stop_all()


def test_parking(dp):
    def replay(samples, dwell=5):
        tracks, alerts = {}, []
        for t, x, inside in samples:
            accepted, _ = dp.update_zone_track(
                tracks, ("bay", 1), inside, .9, None, reference_point=(x, 100),
                require_stationary=True, now_ts=t, dwell_seconds=dwell, grace_seconds=3,
                bbox=(x-50, 50, x+50, 100))
            if accepted:
                alerts.append(t)
        return alerts
    for fps in (2, 5, 10, 30):
        times = [i/fps for i in range(12*fps)]
        assert replay([(t, 100, True) for t in times]) == [5.]
        assert replay([(t, 100, True) for t in times], 8) == [8.]
        assert not replay([(t, 50+t*4, True) for t in times])  # slow drive
        assert not replay([(t, 100, t < 4.) for t in times])   # departure
        assert not replay([(t, 100, False) for t in times])
    assert replay([(t,100,True) for t in (0.,1.,2.,4.,5.,6.)]) == [5.]
    assert not replay([(t,100,True) for t in (0.,1.,2.,6.,7.,8.)])
    assert not replay([(t,100,True) for t in (0.,1.,4.,0.,2.,3.)])
    assert not replay([(t,100,t!=3) for t in range(8)])
    with patch.object(dp, "PARKING_JITTER", True):
        times = [i/20 for i in range(130)]
        assert replay([(t,104 if t in (2.,2.05,5.) else 100,True) for t in times]) == [5.05]
        assert not replay([(t,104 if 2. <= t < 2.3 else 100,True) for t in times])
        assert not replay([(t,112 if t == 3. else 100,True) for t in times])
        assert not replay([(t,100,t!=3.) for t in times])
        assert not replay([(t,50+t*4,True) for t in times])
        assert not replay([(t,104 if t==4. else 100,True) for t in times if not 4.<t<4.6])
    print("PASS parking clocks, drift, short stops, exit/reentry, occlusion, gap, rewind")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        isolate(folder,"review")
        check(folder)
