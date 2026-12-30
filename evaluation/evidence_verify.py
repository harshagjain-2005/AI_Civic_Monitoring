"""Independent post-run checks, using actual asset responses and original demo frames."""
from pathlib import Path
import hashlib
import json
import sys

import cv2
import numpy as np

from .evidence_stage2 import setup


def verify(out):
    out = out.resolve()
    dp, root = setup(out,False)
    app = dp.app
    assert dp.incidents.path.is_relative_to(root)
    assert dp._counts_from_history()[1] == 0
    client = app.test_client()
    assert client.get("/api/incidents").status_code==401
    ids = {}
    for role in ("admin","operator"):
        import secrets
        password = secrets.token_hex(16)+"aA1"
        user, error = dp.auth.create_user("verify_"+secrets.token_hex(6),password,role)
        assert user,error
        c = app.test_client()
        with c.session_transaction() as session:
            session["_csrf_token"]="local"
        result = c.post("/login",data=dict(username=user["username"],password=password,csrf_token="local"))
        assert result.status_code==302
        ids[role]=c

    admin = ids["admin"]
    def index(q=""):
        response=admin.get("/api/incidents"+q)
        assert response.status_code==200
        return response.json
    data = index()
    n = data["total"]
    assert len(data["items"]) == n
    assert index("?scope=live")["total"]==0
    assert index("?scope=test")["total"]==n
    assert index("?from=2100-01-01")["total"]==0
    assert [index("?limit=1&page="+str(i+1))["items"][0]["id"] for i in range(n)]==[r["id"] for r in data["items"]]
    manifest=json.loads(Path("videos/demo_videos/manifest.json").read_bytes())["clips"]
    sources={r["camera_id"]:r for r in manifest}
    reports=[]
    with dp.incidents.db() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT count(*) FROM incidents").fetchone()[0]==n
        assert not db.execute("SELECT 1 FROM observations").fetchone()
    for card in data["items"]:
        uid=card["id"]
        row=admin.get("/api/incidents/"+uid).json
        src=sources[row["source"]]
        assert index("?source="+row["source"])["total"]==1
        expected=("garbage" if "monitored_zones" in src["roi"] else
                  "trespassing" if "trespass_zone" in src["roi"] else "noparking")
        assert row["category"]==expected,src["roi"].keys()
        assets={r["role"]:r for r in row["assets"]}
        assert "clip" in assets and "annotated" in assets and "original" in assets
        reports.append(dict(source=row["source"],category=expected,review=row["review"],state=row["state"],
                       reason=row["error"],start=row["start"],confirmation=row["confirmed"],
                       attempts=None,assets=len(assets),latency_seconds=round(row["ready"]-row["created"],3)))
        with dp.incidents.db() as db:
            reports[-1]["attempts"]=db.execute("SELECT attempts FROM incidents WHERE id=?",(uid,)).fetchone()[0]
        for role,asset in assets.items():
            assert asset["valid"]
            with admin.get(asset["url"]) as response:
                assert response.status_code==200 and response.mimetype==asset["mime"]
                raw=response.data
            assert hashlib.sha256(raw).hexdigest()==asset["sha256"]
            assert len(raw)==asset["bytes"]
            assert client.get(asset["url"]).status_code==401
            if expected=="garbage" and row["review"]!="accepted":
                assert ids["operator"].get(asset["url"]).status_code==404
            if role=="clip":
                with admin.get(asset["url"],headers={"Range":"bytes=1-20"}) as r:
                    assert r.status_code==206 and len(r.data)==20
                cap=cv2.VideoCapture(str(dp.incidents.root/"incidents"/uid/"clip.mp4"))
                frames=[]
                while True:
                    ok,frame=cap.read()
                    if not ok: break
                    frames.append(cv2.resize(frame,(160,90),interpolation=cv2.INTER_AREA))
                cap.release()
                assert len(frames)==asset["samples"]
            else:
                img=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
                assert img.shape[:2]==(asset["height"],asset["width"])
                if role=="original":
                    original=img
        movie=cv2.VideoCapture(src["local_path"])
        fps=movie.get(cv2.CAP_PROP_FPS)
        clip=assets["clip"]
        assert all(a<b for a,b in zip(clip["timestamps"],clip["timestamps"][1:]))
        sample_map={round(t*fps):i for i,t in enumerate(clip["timestamps"])}
        main=round(assets["original"]["time"]*fps)
        diffs=[]
        pos=0
        while movie.grab():
            if pos in sample_map or pos==main:
                ok,frame=movie.retrieve()
                assert ok
                if pos==main:
                    original_delta=cv2.mean(cv2.absdiff(original,frame))[:3]
                    reports[-1]["snapshot_mae"]=round(float(np.mean(original_delta)),3)
                if pos in sample_map:
                    scaled=cv2.resize(frame,(160,90),interpolation=cv2.INTER_AREA)
                    diffs.append(float(np.mean(cv2.absdiff(scaled,frames[sample_map[pos]]))))
            pos+=1
        movie.release()
        assert len(diffs)==len(frames)
        reports[-1].update(max_downsampled_frame_mae=round(max(diffs),3),max_gap=round(clip["max_gap"],4),
                            duration=round(clip["duration"],4),frames=len(diffs))
        print(reports[-1],flush=True)
    assert sum(r["assets"] for r in reports)==data["asset_count"]
    (out/"verified.json").write_text(json.dumps(reports,indent=2))
    dp.camera_manager.stop_all()


if __name__=="__main__":
    verify(Path(sys.argv[1]))
