"""Export a retained, isolated replay. Never open the operational review database."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import cv2


def export(folder):
    root = Path("outputs").resolve()
    folder = folder.resolve()
    if not folder.is_relative_to(root) or not (folder/"config.json").is_file():
        raise ValueError("Expected an isolated IWDD trial in outputs/")
    database = (folder/"disposal.sqlite3").resolve()
    if database.parent != folder:
        raise ValueError("Unexpected database location")
    db = sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)
    try:
        for uid,meta in db.execute("SELECT id,meta FROM reviews WHERE status='pending'"):
            event = json.loads(meta)
            if event.get("source_type") != "file" or not uid.isalnum():
                raise ValueError("Only local file replays are supported")
            report = json.loads((folder/(Path(event["source_file"]).stem+".json")).read_text())
            if not any(item["id"]==uid for item in report["events"]):
                raise ValueError("No matching replay record")
            target = folder/uid
            if target.exists():
                raise FileExistsError(target)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                tmp = Path(tmp)
                ready = tmp/"export"
                ready.mkdir()
                lines = ["ffconcat version 1.0"]
                times = event["timestamps"]
                for i,stamp in enumerate(times):
                    raw = db.execute("SELECT jpeg FROM frames WHERE id=? AND idx=?",(uid,i)).fetchone()
                    if not raw:
                        raise ValueError("Evidence unavailable")
                    (tmp/f"{i}.jpg").write_bytes(raw[0])
                    lines.append(f"file {i}.jpg")
                    if i+1 < len(times):
                        lines.append(f"duration {times[i+1]-stamp:.6f}")
                    if i == event["interaction_frame"]:
                        (ready/"interaction.jpg").write_bytes(raw[0])
                    if i == len(times)-1:
                        (ready/"after.jpg").write_bytes(raw[0])
                (tmp/"clip.txt").write_text("\n".join(lines)+"\n",encoding="ascii")
                path = ready/"review.mp4"
                subprocess.run(["ffmpeg","-v","error","-xerror","-nostdin","-f","concat",
                                "-safe","1","-i","clip.txt","-an","-c:v","libx264","-crf","18",
                                "-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2","-pix_fmt","yuv420p",
                                "-fps_mode","vfr","-movflags","+faststart",str(path)],
                               cwd=tmp,timeout=90,check=True)
                cap = cv2.VideoCapture(str(path))
                count = 0
                while cap.read()[0]:
                    count += 1
                cap.release()
                if count != len(times):
                    raise ValueError("Incomplete video")
                (ready/"review.json").write_text(json.dumps(dict(event,status="pending"),indent=2))
                ready.rename(target)
                print(event["camera_id"],count,target/"review.mp4")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    export(parser.parse_args().folder)
