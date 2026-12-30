"""Per-stream ByteTrack, local motion proposals and optional release inspection."""
from types import SimpleNamespace
from math import dist
import cv2
import numpy as np
from .weights import checkpoint


class WasteDetector:
    def __init__(self, cfg):
        from ultralytics.trackers.byte_tracker import BYTETracker
        self.cfg = cfg
        self.last = self.period = None
        self.tracker = BYTETracker(SimpleNamespace(track_buffer=cfg.get("track_buffer_frames",12),
            match_thresh=cfg.get("match_threshold",.8), fuse_score=True,
            track_high_thresh=cfg["high_threshold"], track_low_thresh=cfg["detection_floor"],
            new_track_thresh=cfg["new_track_threshold"]))

    def _advance_clock(self, now):
        if now is not None and "lost_seconds" in self.cfg:
            if self.last is not None and now > self.last:
                delta = now-self.last
                self.period = delta if self.period is None else .8*self.period + .2*delta
                self.tracker.max_frames_lost = min(120, max(1, round(self.cfg["lost_seconds"]/self.period)))
            self.last = now

    def detect(self, model, frame, now=None):
        self._advance_clock(now)
        options = {"imgsz": self.cfg["imgsz"]} if "imgsz" in self.cfg else {}
        result = model.predict(frame, conf=self.cfg["detection_floor"], device=self.cfg["device"], **options,
                               quantize=16 if self.cfg["half"] else 32, verbose=False)[0]
        boxes = result.boxes.cpu().numpy()
        return self.associate(boxes, frame, result.names)

    def associate(self, boxes, frame, names):
        tracked = self.tracker.update(boxes, frame)
        ids = {int(row[-1]): int(row[4]) for row in tracked}
        items = []
        for i, b in enumerate(boxes):
            x, y, r, s = map(float, b.xyxy[0])
            items.append(dict(id=ids.get(i), bbox=(x, y, r, s), center=((x+r)/2, (y+s)/2),
                              confidence=float(b.conf[0]), label=names[int(b.cls[0])]))
        return items


class Scene:
    """Compare unoccupied surfaces to a slow reference. Never infer ownership from change."""
    def __init__(self):
        self.last = self.ref = self.valid = None
        self.stable = True
        self.patches = []

    def update(self, image, actors, now, ready, dwell):
        h, w = image.shape[:2]
        a = cv2.cvtColor(cv2.resize(image, (320, 180), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2GRAY).astype(np.float32)
        visible = np.full(a.shape, 255, np.uint8)
        for obj in actors:
            x, y, r, s = (np.array(obj["bbox"]) * ([320/w, 180/h]*2)).astype(int)
            cv2.rectangle(visible, (x-2, y-2), (r+2, s+2), 0, -1)
        if self.last is None:
            self.last = self.ref = a.copy()
            self.valid = visible
            return []
        shift, response = cv2.phaseCorrelate(self.last, a)
        self.stable = (np.isfinite(response) and response > .12 and np.hypot(*shift) < 1.4
                       and np.mean(cv2.absdiff(a, self.last) > 32) < .35)
        self.last = a
        if not self.stable:
            self.ref = a.copy()
            self.valid = visible
            self.patches.clear()
            return []
        mask = cv2.bitwise_and(self.valid, visible)
        self.ref[(self.valid == 0) & (visible > 0)] = a[(self.valid == 0) & (visible > 0)]
        self.valid |= visible
        diff = cv2.absdiff(self.ref, a)
        changed = ((diff > 38) & (mask > 0)).astype(np.uint8)
        cv2.accumulateWeighted(a, self.ref, .02, mask=visible if not ready else visible*(1-changed))
        if not ready:
            return []
        _, _, stats, _ = cv2.connectedComponentsWithStats(cv2.medianBlur(changed, 3))
        new, events = [], []
        for x, y, dx, dy, area in sorted(stats[1:], key=lambda t: -t[4])[:48]:
            if not (8 <= area <= 3600 and area > dx*dy*.25):
                continue
            pt = (float(x+dx/2), float(y+dy/2))
            near = min(self.patches, key=lambda p: dist(p[0], pt), default=None)
            if near and dist(near[0], pt) < 3:
                self.patches.remove(near)
                anchor, start, sent = near
            else:
                anchor, start, sent = pt, now, False
            if not sent and now-start >= dwell:
                events.append(tuple(map(int, (x*w/320, y*h/180, (x+dx)*w/320, (y+dy)*h/180))))
                sent = True
            new.append((anchor, start, sent))
        self.patches = new
        return events


class Inspector:
    def __init__(self, cfg):
        self.cfg = cfg
        self.pose = None
        self.error = None

    def wrists(self, frame, actor, item):
        if self.error or not self.cfg["enable_selective_pose"] or actor["label"] != "person":
            return None
        x, y, r, s = map(int, actor["bbox"])
        if s-y < 64:
            return None
        try:
            if self.pose is None:
                from ultralytics import YOLO
                self.pose = YOLO(str(checkpoint("pose")))
            x, y = max(0, x-16), max(0, y-16)
            k = self.pose.predict(frame[y:s+16, x:r+16], imgsz=320, verbose=False,
                                  device=self.cfg["device"], quantize=16 if self.cfg["half"] else 32)[0].keypoints
            if k is None or len(k) != 1:
                return None
            return min((dist((float(a+x), float(b+y)), item)/max(s-y, 1)
                        for a,b,c in k.data[0, 9:11].cpu().tolist() if c >= .5), default=None)
        except Exception as exc:
            self.error = type(exc).__name__
            return None

    def crop(self, frame, box, model):
        # Plain predictions never advance the separate ByteTrack instance.
        x, y, r, s = box
        radius = max(64, int(max(r-x, s-y)*1.5))
        cx, cy = int((x+r)/2), int((y+s)/2)
        left, top = max(0, cx-radius), max(0, cy-radius)
        roi = frame[top:cy+radius, left:cx+radius]
        if not roi.size:
            return None
        res = model.predict(roi, imgsz=640, conf=.35, device=self.cfg["device"],
                            quantize=16 if self.cfg["half"] else 32, verbose=False)[0]
        for b in res.boxes.cpu().numpy():
            u, v = b.xywh[0][:2]
            if dist((u+left, v+top), (cx, cy)) <= max(10, (r-x+s-y)/2):
                return {"label": res.names[int(b.cls[0])], "confidence": float(b.conf[0])}
        return None
