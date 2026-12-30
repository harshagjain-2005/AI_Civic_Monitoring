"""Build optional silent wall renditions. Originals, inference and evidence stay untouched."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from backend.paths import ROOT


def timestamps(path):
    raw = subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_packets","-show_entries","packet=pts_time","-of","json",str(path)])
    return sorted(float(p["pts_time"]) for p in json.loads(raw)["packets"])


def build(source, output):
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    target = output/(digest+".mp4")
    original = timestamps(source)
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=output) as tmp:
            work = Path(tmp)/"wall.mp4"
            subprocess.run(["ffmpeg","-nostdin","-v","error","-threads","2","-i",str(source),
                "-map","0:v:0","-an","-sn","-dn","-vf","scale=800:-2:flags=bicubic",
                "-fps_mode","passthrough","-c:v","libx264","-threads","2","-preset","veryfast",
                "-crf","18","-pix_fmt","yuv420p","-movflags","+faststart",str(work)],check=True)
            verify(original,work)
            work.replace(target)
    error = verify(original,target)
    print(source.name,len(original),"frames",error,"s max PTS delta",target.stat().st_size,"bytes")


def verify(original, path):
    scaled = timestamps(path)
    if not original or len(original)!=len(scaled):
        raise ValueError("Frame count changed")
    delta = max(abs(a-b) for a,b in zip(original,scaled))
    if delta > .0001:
        raise ValueError("Source presentation timestamps changed")
    return delta


if __name__=="__main__":
    folder=ROOT/"videos"/"demo_videos"
    output=ROOT/"outputs"/"video_playback"/"wall"
    output.mkdir(exist_ok=True,parents=True)
    for row in json.loads((folder/"manifest.json").read_bytes())["clips"]:
        source=(ROOT/row["local_path"]).resolve()
        if not source.is_relative_to(folder) or source.suffix.lower()!=".mp4":
            raise ValueError("Expected a local demo video")
        build(source,output)
