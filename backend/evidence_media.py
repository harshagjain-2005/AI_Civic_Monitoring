"""Native-resolution sampled evidence. Files are immutable once published."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

import cv2
import numpy as np


def safe(root, relative):
    base = Path(root).resolve()
    path = (base / relative).resolve()
    if not path.is_relative_to(base) or path == base:
        raise ValueError("Evidence path outside archive")
    return path


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(path, raw):
    """Link only complete same-volume writes. Never replace an existing asset."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid4().hex+".tmp")
    try:
        with tmp.open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            if checksum(path) != hashlib.sha256(raw).hexdigest():
                raise FileExistsError("Existing asset has different content")
    finally:
        tmp.unlink(missing_ok=True)


def jpeg(frame):
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 91])
    if not ok or not data.size:
        raise ValueError("JPEG encoding failed")
    return data.tobytes()


def decode(data):
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None or not data.endswith(b"\xff\xd9"):
        raise ValueError("Invalid JPEG")
    return image


def area(box):
    return max(0, box[2]-box[0])*max(0, box[3]-box[1])


def overlap(a, b):
    common = area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
    return common/max(1, area(a)+area(b)-common)


def select(meta, frames):
    """Prefer a clear view of the tracked object close to entry/confirmation."""
    if (meta.get("publication") == "ai_demo" or meta.get("profile") == "academic_demo") and meta.get("bbox"):
        # The landing box belongs to the verified decision frame, not to the
        # earlier airborne item. Keep the original before/onset frames separate.
        decision = next((f for f in frames if abs(f[0]-meta["confirm"]) < .001), None)
        if decision:
            return decision[0], decision[1], dict(box=meta["bbox"], score=meta["confidence"])
    target = meta["confirm"] if meta["category"] == "noparking" else meta["start"]
    candidates = sorted(frames, key=lambda f: abs(f[0]-target))[:7]
    best = None
    for t, raw, objects in candidates:
        obj = next((o for o in objects if o["id"] == meta.get("track_id") and
                    o["kind"] == meta.get("kind")), None)
        if obj is None and abs(t-meta["confirm"]) < .001 and meta.get("bbox"):
            obj = dict(box=meta["bbox"], score=meta.get("confidence") or 0)
        image = decode(raw)
        crop, obstruction = image, 0
        if obj:
            l, u, r, b = [max(0, int(v)) for v in obj["box"]]
            crop = image[u:b, l:r]
            if not crop.size:
                continue
            obstruction = max((overlap(obj["box"], other["box"]) for other in objects
                               if other is not obj and other["id"] != meta.get("track_id")), default=0)
        sharp = cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var()
        score = -abs(t-target) + .12*min(sharp/400, 1)
        if obj:
            score += 1 + .25*obj["score"] - .2*obstruction
        if best is None or score > best[0]:
            best = score, t, raw, obj
    if best is None:
        raise ValueError("No readable candidate")
    return best[1:]


def draw_demo_alert(frame, alert):
    """Render a verified file event on a display copy or decoded evidence copy."""
    h, w = frame.shape[:2]
    sx, sy = w/alert["size"][0], h/alert["size"][1]
    unit = max(.22, min(w/1280, h/720))
    font, white, red = cv2.FONT_HERSHEY_SIMPLEX, (255,255,255), (36,28,218)
    stroke = max(1, round(2*unit))

    def caption(text, cx, bottom, scale, color):
        (width,height),base = cv2.getTextSize(text,font,scale,stroke)
        pad = max(2,round(7*unit))
        left = max(0,min(int(cx-width/2)-pad,w-width-2*pad))
        bottom = max(height+base+2*pad,min(h-1,int(bottom)))
        cv2.rectangle(frame,(left,bottom-height-base-2*pad),(left+width+2*pad,bottom),color,-1)
        cv2.putText(frame,text,(left+pad,bottom-base-pad),font,scale,white,stroke,cv2.LINE_AA)

    for box, label, color in (
        (alert.get("actor_bbox"), "PERSON", red),
        (alert.get("bbox"), "GARBAGE", (24,85,194)),
    ):
        if box is None:
            continue
        x,y,r,b = [round(v*k) for v,k in zip(box,(sx,sy,sx,sy))]
        cv2.rectangle(frame,(x,y),(r,b),color,max(2,round(4*unit)),cv2.LINE_AA)
        caption(label,(x+r)/2, y if y > h*.16 else b+36*unit, .65*unit, color)
    caption("LITTERING DETECTED",w/2,h*.90,1.12*unit,red)
    caption(f"RECORDED  /  {alert['subtype'].upper()}  /  {alert['confidence']:.0%} DETECTOR",
            w/2,h*.956,.6*unit,(25,22,37))
    return frame


def annotate(meta, t, raw, obj):
    frame = decode(raw)
    automatic = meta.get("publication") == "ai_demo"
    if automatic and meta["category"] == "garbage":
        return jpeg(draw_demo_alert(frame,meta))
    for poly in meta.get("polygons", []):
        cv2.polylines(frame, [np.int32(poly)], True, (255, 204, 44), 3, cv2.LINE_AA)
    if obj and not meta.get("full_view"):
        l, u, r, b = map(int, obj["box"])
        cv2.rectangle(frame, (l, u), (r, b), (0,0,230) if automatic else (42, 187, 255), 3)
    if automatic:
        label = meta["subtype"].upper()+" DETECTED"
        scale = max(.45, frame.shape[1]/1400)
        text = f"{label}  |  {t:.2f} s  |  {meta['confidence']:.0%} detector"
        (w,h), _ = cv2.getTextSize(text,cv2.FONT_HERSHEY_SIMPLEX,scale,2)
        cv2.rectangle(frame,(0,0),(w+24,h+28),(18,18,209),-1)
        cv2.putText(frame,text,(12,h+10),cv2.FONT_HERSHEY_SIMPLEX,scale,(255,255,255),2,cv2.LINE_AA)
        return jpeg(frame)
    subtype = meta['subtype'].replace("_"," ").removeprefix("suspected ")
    title = f"Suspected {subtype}   |   {t:.2f} s"
    if meta["category"] == "noparking":
        title += f"   |   Stationary at decision {max(0, meta['confirm']-meta['start']):.2f} s"
    elif meta.get("full_view"):
        title += "   |   Estimated onset, actor unassigned"
    scale = min(1., max(.34, frame.shape[1]/1500))
    for color, width in [((12, 12, 12), 5), ((255, 255, 255), 1)]:
        cv2.putText(frame, title, (8, max(17, int(38*scale))), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, color, width, cv2.LINE_AA)
    return jpeg(frame)


def command(*args, folder):
    return subprocess.run(args, cwd=folder, check=True, timeout=75, capture_output=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def demo_samples(path, frames, meta):
    """Fill actual time gaps only. Keep the decision frame and detector metadata untouched."""
    start, end = meta["requested"]
    first, last = frames[0][0], frames[-1][0]
    period = meta["sample_period"]
    times = [t for t,_,_ in frames]
    spans = [(a,b) for a,b in zip(times,times[1:]) if b-a > max(.5,period*2.5)]
    if first-start > .25:
        spans.append((max(0.,start)-period,first))
    if end-last > .25:
        spans.append((last,end+period))
    if not spans:
        return []
    cap = cv2.VideoCapture(str(path))
    extra = []
    try:
        for left,right in sorted(spans):
            target = left+period
            if not cap.set(cv2.CAP_PROP_POS_MSEC, max(0.,target-period)*1000):
                continue
            while target < right and cap.grab():
                t = cap.get(cv2.CAP_PROP_POS_MSEC)/1000.
                if not math.isfinite(t) or t >= right-.001 or t > end+.001:
                    break
                if t < target-.0001:
                    continue
                ok, frame = cap.retrieve()
                if not ok or list(frame.shape[1::-1]) != meta["size"]:
                    break
                extra.append((t,jpeg(frame),[]))
                target = t+period
    finally:
        cap.release()
    return extra


def video(frames, folder, *, crf=21):
    """VFR at source-time deltas. No duplicated final frame or synthetic padding."""
    if type(crf) is not int or not 16 <= crf <= 26:
        raise ValueError("Invalid evidence CRF")
    if len(frames) < 2:
        raise ValueError("Too few observations for video")
    times = [t for t, _, _ in frames]
    gaps = np.diff(times)
    if not np.isfinite(times).all() or min(gaps) < .001:
        raise ValueError("Invalid media clock")
    with tempfile.TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as tmp:
        manifest = ["ffconcat version 1.0"]
        for i, (_, raw, _) in enumerate(frames):
            name = f"{i:05}.jpg"
            (Path(tmp)/name).write_bytes(raw)
            manifest += ["file "+name, "option framerate 1000"]
            if i < len(gaps):
                manifest.append(f"duration {gaps[i]:.6f}")
        (Path(tmp)/"list.txt").write_text("\n".join(manifest)+"\n", encoding="ascii")
        command("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "concat", "-safe", "0",
                "-i", "list.txt", "-an", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-fps_mode", "vfr", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
                "-crf", str(crf), "-pix_fmt", "yuv420p", "-bf", "0", "-movflags", "+faststart",
                "clip.mp4", folder=tmp)
        probe = json.loads(command("ffprobe", "-v", "error", "-show_frames", "-show_streams",
                                   "-show_entries", "frame=pts_time:stream=width,height,duration,codec_name,avg_frame_rate",
                                   "-of", "json", "clip.mp4", folder=tmp))
        stream = probe["streams"][0]
        pts = [float(f["pts_time"]) for f in probe["frames"]]
        duration = float(stream["duration"])
        if (stream["codec_name"] != "h264" or len(pts) != len(times)
                or not np.allclose(pts, np.array(times)-times[0], atol=.003, rtol=0)
                or not math.isclose(duration, times[-1]-times[0], abs_tol=.05)):
            raise ValueError("Video failed source timestamp validation")
        command("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
                "-i", "clip.mp4", "-f", "null", "-", folder=tmp)
        return (Path(tmp)/"clip.mp4").read_bytes(), dict(
            duration=duration, width=stream["width"], height=stream["height"], fps=stream["avg_frame_rate"],
            codec="h264", crf=crf, samples=len(pts), timestamps=times, max_gap=float(max(gaps)))
