"""Check retained local evidence through an isolated, authenticated dashboard."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import cv2
import numpy as np

from .export_trial import export
from .replay import isolate


def check(folder,media_only=False,browser_only=False):
    folder = folder.resolve()
    db = folder/"disposal.sqlite3"
    if not folder.is_relative_to(Path("outputs/iwdd_independent").resolve()) or not db.is_file():
        raise ValueError("Only isolated replay results are supported")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        isolate(root,"review")
        os.environ["CIVICGUARD_GARBAGE_DEVICE"] = "cpu"
        with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True) as src, sqlite3.connect(root/"logs/disposal.sqlite3") as dst:
            if src.execute("PRAGMA integrity_check").fetchone()!=("ok",):
                raise ValueError("Database failed integrity check")
            src.backup(dst)
            reviews = src.execute("SELECT id,meta FROM reviews WHERE status='pending'").fetchall()
        if not reviews:
            print("No reviews to play")
            return
        if not browser_only and not any((folder/uid).exists() for uid,_ in reviews):
            export(folder)
        result = {}
        for uid,raw in reviews:
            meta = json.loads(raw)
            event = folder/uid
            if browser_only:
                result[uid] = dict(video=meta["source_file"],frames=len(meta["timestamps"]))
                continue
            for file in ("interaction.jpg","after.jpg"):
                if cv2.imdecode(np.frombuffer((event/file).read_bytes(),np.uint8),cv2.IMREAD_COLOR) is None:
                    raise ValueError("Bad still")
            video = event/"review.mp4"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(video),"-f","null","-"],
                           check=True,timeout=60)
            result[uid] = dict(video=meta["source_file"],frames=len(meta["timestamps"]),
                               before=meta["release"]-meta["evidence_start"],
                               after=meta["evidence_end"]-meta["release"])
        if not browser_only:
            (folder/"media.json").write_text(json.dumps(result,indent=2))
        if media_only:
            print("Media passed",len(result),"reviews")
            return
        from backend import dashboard as dp
        from werkzeug.serving import make_server
        if not Path(dp.disposal.path).is_relative_to(root):
            raise ValueError("Non-isolated storage")
        password = secrets.token_urlsafe(24)+"Ac4"
        user,error = dp.auth.create_user("trial_operator",password,"admin")
        if not user:
            raise RuntimeError("Temporary account failed")
        server = make_server("127.0.0.1",0,dp.app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            reply = subprocess.run(["node",str(Path(__file__).with_suffix(".cjs")),str(server.server_port),
                                    str(root/"chrome")],input=password,text=True,stdout=subprocess.PIPE,
                                   timeout=90+30*len(reviews),check=True)
            browser = [json.loads(line) for line in reply.stdout.splitlines()]
            if len(browser)!=len(reviews) or {r["uid"] for r in browser}!=set(result):
                raise ValueError("Wrong dashboard queue")
            for info in browser:
                record = result[info["uid"]]
                if not info["width"] or info["frames"]!=record["frames"]:
                    raise ValueError("Dashboard skipped frames")
                record["browser"] = info
            (folder/"playback.json").write_text(json.dumps(result,indent=2))
            print("Passed",len(reviews),"reviews",sum(v["frames"] for v in result.values()),"frames")
        finally:
            server.shutdown()
            dp.camera_manager.stop_all()


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--media-only",action="store_true")
    modes.add_argument("--browser-only",action="store_true")
    args = p.parse_args()
    check(args.folder,args.media_only,args.browser_only)
