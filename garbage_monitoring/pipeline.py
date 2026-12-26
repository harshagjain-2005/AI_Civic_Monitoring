"""Bounded per-source disposal state. Shadow emits diagnostics only."""
from collections import deque
from datetime import datetime
import hashlib
import json
import threading
import time
from uuid import uuid4

import cv2

from .config import destination, settings, validate
from .repository import Repository
from .temporal import Reasoner
from .vision import Inspector, Scene, WasteDetector


class Stream:
    def __init__(self, cfg, policy, now, size):
        self.cfg = cfg
        self.generation = uuid4().hex
        self.initial, self.size = now, size
        self.reasoner = Reasoner(cfg, policy)
        self.scene, self.inspector = Scene(), Inspector(cfg)
        self.ring, self.pending = deque(), []
        self.nbytes = 0
        self.native = deque()
        self.native_bytes = 0
        self.inspections = {}
        self.detector = None
        self.last_crop = -100.
        self.last = None

    def buffer(self, now, frame):
        if self.ring and now-self.ring[-1][0] < .095:
            return
        width = min(frame.shape[1], 960)
        thumb = cv2.resize(frame, (width, round(frame.shape[0]*width/frame.shape[1])))
        ok, buf = cv2.imencode(".jpg", thumb, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            raise OSError("JPEG encoding failed")
        self.ring.append((now, buf.tobytes()))
        self.nbytes += buf.size
        span = self.cfg["pre_event_seconds"] + max(self.cfg["post_event_seconds"],
                 self.cfg["retrieval_grace_seconds"], self.cfg["minimum_persistence_seconds"]) + 3
        while self.ring and (self.nbytes + self.native_bytes > self.cfg["buffer_limit_mb"]*2**20 or now-self.ring[0][0] > span):
            self.nbytes -= len(self.ring.popleft()[1])

    def observe(self, now, frame, actors, items, model):
        # Keep native samples only while tracking likely interactions. Reserve 75% for evidence.
        if any(t.stage == "carrying" for t in self.reasoner.tracks.values()):
            self.native.append((now, frame.copy()))
            self.native_bytes += frame.nbytes
        while self.native and (self.native_bytes > self.cfg["buffer_limit_mb"]*2**18 or now-self.native[0][0] > 1.):
            self.native_bytes -= self.native.popleft()[1].nbytes
        if self.cfg["mode"] == "review" and self.reasoner.policy.get("monitored_zones"):
            self.buffer(now, frame)
        warm = now-self.initial >= self.cfg["background_warmup_seconds"]
        if self.cfg["enable_scene_change"]:
            regions = self.scene.update(frame, actors, now, warm, self.cfg["minimum_persistence_seconds"])
            for box in regions:
                if now-self.last_crop < 1 or model is None:
                    break
                x,y,r,s = box
                if destination(self.reasoner.policy, ((x+r)/2,s), self.size) in ("authorized","excluded"):
                    continue
                self.last_crop = now
                check = self.inspector.crop(frame, box, model)
                self.reasoner.note(now, "unattended_object" if check else "uncertain_change", box)
        if not self.scene.stable:
            self.pending.clear()
            self.initial = now
        events = self.reasoner.step(now, self.size, actors, items, self.scene.stable,
                                    lambda a, p: self.inspector.wrists(frame, a, p))
        live = {t.uid for t in self.reasoner.tracks.values()}
        self.inspections = {uid: v for uid,v in self.inspections.items() if uid in live}
        if model is not None and self.native and now-self.last_crop >= .5:
            for state in self.reasoner.tracks.values():
                if state.stage != "released" or state.uid in self.inspections:
                    continue
                pre = min(self.native, key=lambda pair: abs(pair[0]-state.release))
                x, y = state.origin
                self.last_crop = now
                self.inspections[state.uid] = self.inspector.crop(pre[1], (x-14,y-14,x+14,y+14), model)
                break
        self.last = now
        for e in events:
            e["release_crop"] = self.inspections.get(e["id"])
            if e["release"] < self.initial+self.cfg["background_warmup_seconds"]:
                self.reasoner.note(now, "warmup", e["track_id"])
                continue
            self.pending.append(e)
        for e in list(self.pending):
            state = self.reasoner.tracks.get(e["track_id"])
            if (not state or state.uid != e["id"] or
                    now-state.last > self.cfg["maximum_observation_gap_seconds"]):
                self.pending.remove(e)
                self.reasoner.note(now, "uncertain_post_window", e["track_id"])
            elif now >= e["release"] + self.cfg["post_event_seconds"] and (
                    self.cfg["mode"] != "review" or self.ring and self.ring[-1][0] >= e["time"]):
                if state.last != now:
                    continue
                self.pending.remove(e)
                e["eligible"] = e["time"]
                e["time"] = now
                yield e


class Service:
    def __init__(self, path, cfg=None):
        self.cfg = settings() if cfg is None else cfg
        self.mode = self.cfg["mode"]
        self.path = path
        self.config_hash = hashlib.sha256(json.dumps(self.cfg,sort_keys=True).encode()).hexdigest()
        self.lock = threading.RLock()
        self.repo = None
        self.health = {}
        self.recent = deque(maxlen=100)
        self.policies = dict(self.cfg["cameras"])
        self.cleanup = 0
        self.versions = {}
        try:
            self.storage()
        except Exception as exc:
            self.failure("storage", exc)

    def storage(self):
        with self.lock:
            if self.repo is None:
                self.repo = Repository(self.path, self.cfg["retention_days"])
                self.policies.update(self.repo.policies())
            return self.repo

    def configure(self, cid, raw):
        policy = validate(raw)
        with self.lock:
            self.storage().configure(cid, policy)
            self.policies[cid] = policy
            self.versions[cid] = self.versions.get(cid, 0) + 1
        return policy

    def failure(self, cid, exc):
        with self.lock:
            row = self.health.setdefault(cid, {})
            row.update(last_error=type(exc).__name__, failed_at=time.time(), failures=row.get("failures",0)+1)
            if row["failures"] <= 3:
                print(f"[disposal] {cid} {type(exc).__name__}: {exc}")

    def process(self, context, cid, now, frame, actors, model, observations=None):
        size = (frame.shape[1], frame.shape[0])
        capture = context.get("disposal_capture")
        if capture is not None and time.monotonic()-capture > self.cfg["maximum_observation_gap_seconds"]:
            context.pop("disposal_stream", None)
            with self.lock:
                row = self.health.setdefault(cid, {})
                row.update(stale=row.get("stale", 0)+1, updated=time.time(), stable=False)
            return []
        session = context.get("disposal_stream")
        version = self.versions.get(cid, 0)
        epoch = context.get("disposal_epoch", 0)
        if (session is None or session.cid != cid or session.size != size or session.version != version
                or session.epoch != epoch or session.last is not None and
                (now < session.last or now-session.last > self.cfg["maximum_observation_gap_seconds"])):
            session = Stream(self.cfg, self.policies.get(cid, {}), now, size)
            session.version, session.epoch, session.cid = version, epoch, cid
            context["disposal_stream"] = session
        if session.last == now:
            return []
        try:
            if observations is None:
                if model is None:
                    raise RuntimeError("Waste detector unavailable")
                if session.detector is None:
                    session.detector = WasteDetector(self.cfg)
                observations = session.detector.detect(model, frame)
            for event in session.observe(now, frame, actors, observations, model):
                event.update(camera_id=cid, generation=session.generation, size=size, mode=self.mode,
                             configuration_hash=self.config_hash, pipeline_version=2,
                             timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             policy_hash=hashlib.sha256(json.dumps(session.reasoner.policy, sort_keys=True).encode()).hexdigest(),
                             models=["yolov8n COCO", "local waste v8n", "YOLO26n-pose" if event["wrist_distance"] is not None else "pose unavailable"])
                with self.lock:
                    if (version != self.versions.get(cid, 0) or context.get("disposal_epoch",0) != epoch
                            or context.get("disposal_stream") is not session):
                        return []
                    if self.mode == "review":
                        frames = [(t,b) for t,b in session.ring if t >= event["release"]-self.cfg["pre_event_seconds"]]
                        self.storage().save(event, frames)
                    self.recent.append(event)
            with self.lock:
                if time.monotonic() >= self.cleanup and self.repo:
                    self.repo.purge()
                    self.cleanup = time.monotonic()+3600
                row = self.health.setdefault(cid, {})
                row.update(generation=session.generation, timestamp=now, updated=time.time(),
                           drops=context.get("disposal_drops",0),
                           capture_age_ms=round(1000*(time.monotonic()-capture),1) if capture else None,
                           frames=row.get("frames",0)+1, tracks=len(session.reasoner.tracks),
                           stable=bool(session.scene.stable), buffer_bytes=session.nbytes+session.native_bytes,
                           pose_error=session.inspector.error, configured=bool(session.reasoner.policy.get("monitored_zones")),
                           diagnostics=list(session.reasoner.diagnostics)[-8:])
            return [(d, getattr(session.reasoner.tracks.get(d["id"]), "stage", "observing"))
                    for d in observations if d["confidence"] >= self.cfg["new_track_threshold"]]
        except Exception as exc:
            self.failure(cid, exc)
            context.pop("disposal_stream", None)
            return []
