"""Read-only source timestamp, checksum, category, zone and picture audit after replay."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import sys

import cv2
import numpy as np


def read(path):
    return json.loads(path.read_bytes())


def sources(out):
    if (out/"lock.json").exists():
        return {item["cid"]:item for item in read(out/"lock.json")["cases"]}
    assert (out/"zone_sha256.txt").exists()
    cfg = read(out/"sandbox/config/zones_config.json")["cameras"]
    clips = read(Path("videos/demo_videos/manifest.json"))["clips"]
    return {v["camera_id"]:dict(zones=cfg[v["camera_id"]], path=v["local_path"], family="demo")
            for v in clips}


def small(image):
    return cv2.resize(image,(160,90),interpolation=cv2.INTER_AREA)


def inspect(out):
    inputs = sources(out)
    base = out/"sandbox"
    archive = base/"logs/incidents.sqlite3"
    db = sqlite3.connect(archive.resolve().as_uri()+"?mode=ro",uri=True)
    reports = []
    try:
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        for uid,cid,cat,m,state in db.execute("SELECT id,source,category,meta,state FROM incidents"):
            item = inputs[cid]
            zone = json.loads(m)["zone_id"]
            kind = dict(noparking="no_parking",trespassing="trespassing",garbage="monitored_zones")[cat]
            assert any(z["enabled"] and z["type"]==kind and z["id"]==zone for z in item["zones"]["zones"])
            pictures = defaultdict(list)
            roles = set()
            for role,path,info in db.execute("SELECT role,path,info FROM assets WHERE incident=?",(uid,)):
                meta = json.loads(info)
                file = (base/"evidence"/path).resolve()
                assert file.is_relative_to((base/"evidence").resolve())
                raw = file.read_bytes()
                assert len(raw)==meta["bytes"] and sha256(raw).hexdigest()==meta["sha256"]
                roles.add(role)
                if role=="clip":
                    cap = cv2.VideoCapture(str(file))
                    stamps = meta["timestamps"]
                    assert len(stamps)==meta["samples"] and all(a<b for a,b in zip(stamps,stamps[1:]))
                    for t in stamps:
                        ok,img = cap.read()
                        assert ok
                        pictures[round(t,5)].append((role,small(img)))
                    assert not cap.read()[0]
                    cap.release()
                else:
                    img = cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
                    assert img is not None
                    if role=="original":
                        pictures[round(meta["time"],5)].append((role,img))
            assert {"original","annotated","clip"} <= roles
            assert roles <= {"original","annotated","before","onset","decision","after","clip"}
            cap = cv2.VideoCapture(item["path"])
            errors = defaultdict(list)
            idx = 0
            while pictures:
                ok,img = cap.read()
                assert ok, (cid,list(pictures)[:3])
                pts = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
                if idx==0:
                    origin = pts
                t = pts-origin if item["family"]=="street" or item.get("clock")=="pts" else idx/cap.get(cv2.CAP_PROP_FPS)
                for role,stored in pictures.pop(round(t,5),[]):
                    frame = small(img) if role=="clip" else img
                    errors[role].append(float(np.mean(cv2.absdiff(stored,frame))))
                idx += 1
            cap.release()
            reports.append(dict(source=cid,category=cat,state=state,assets=len(roles),
                                frames=len(errors["clip"]),max_downsampled_frame_mae=max(errors["clip"]),
                                snapshot_mae=max(errors["original"])))
    finally:
        db.close()
    return reports


if __name__=="__main__":
    folder = Path(sys.argv[1])
    rows = inspect(folder)
    print(rows)
    with (folder/"source_audit.json").open("x") as f:
        json.dump(rows,f,indent=2)

