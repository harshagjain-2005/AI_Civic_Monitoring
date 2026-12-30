"""Bounded per-source disposal state. Shadow emits diagnostics only."""
from collections import deque
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
from uuid import uuid4

import cv2

from .config import destination, settings, validate
from .deposits import Deposits
from .repository import Repository
from .temporal import Reasoner
from .vision import Inspector, Scene, WasteDetector


class Stream:
    def __init__(self, cfg, policy, now, size):
        self.cfg = cfg
        self.generation = uuid4().hex
        self.initial, self.size = now, size
        if cfg.get("profile") == "academic_demo":
            from .academic import AcademicReasoner
            self.reasoner = AcademicReasoner(cfg, policy)
        else:
            self.reasoner = Reasoner(cfg, policy)
        self.scene, self.inspector = Scene(), Inspector(cfg)
        self.deposits = (Deposits(cfg,policy,size) if cfg.get("enable_deposit_motion")
                         and cfg["enable_scene_change"] and policy.get("monitored_zones") else None)
        self.ring, self.pending = deque(), []
        self.demo_event = None
        self.nbytes = 0
        self.native = deque()
        self.native_bytes = 0
        self.inspections = {}
        self.detector = None
        self.last_crop = -100.
        self.last = None
        self.action = None
        self.action_error = None
        self.use_action = False
        self.release = None
        if cfg.get("enable_action"):
            from .action_runtime import supported
            self.use_action = supported(policy)
            if self.use_action and cfg.get("enable_small_release") and cfg["buffer_limit_mb"] >= 16:
                from .release import Release
                self.release = Release()

    def buffer(self, now, frame, force=False):
        if self.ring and (self.ring[-1][0] == now or not force and now-self.ring[-1][0] < .095):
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
        while self.ring and (self.buffer_bytes > self.cfg["buffer_limit_mb"]*2**20 or now-self.ring[0][0] > span):
            self.nbytes -= len(self.ring.popleft()[1])

    @property
    def buffer_bytes(self):
        return (self.nbytes + self.native_bytes + (len(self.deposits.history)*57600 if self.deposits else 0)
                + (sum(f.nbytes for f in self.action.local) if getattr(self.action,"local",None) else 0)
                + (self.release.nbytes if self.release else 0))

    def observe(self, now, frame, actors, items, model):
        # Keep native samples only while tracking likely interactions. Reserve 75% for evidence.
        if any(t.stage == "carrying" for t in self.reasoner.tracks.values()):
            self.native.append((now, frame.copy()))
            self.native_bytes += frame.nbytes
        while self.native and (self.native_bytes > self.cfg["buffer_limit_mb"]*2**18 or now-self.native[0][0] > 1.):
            self.native_bytes -= self.native.popleft()[1].nbytes
        if self.cfg["mode"] == "review" and self.reasoner.policy.get("monitored_zones"):
            self.buffer(now, frame)
        if self.use_action:
            try:
                if self.action is None:
                    from .action_runtime import ActionStream
                    self.action = ActionStream(self.cfg)
                    self.action_error = self.action.fallback_error
                candidate = self.action.step(now, frame)
            except Exception as exc:
                # A bad checkpoint or unavailable device must not silence the
                # existing detector. Reset its warm-up when it takes over.
                self.action_error = type(exc).__name__
                self.action = None
                self.use_action = False
                self.release = None
                self.initial = now
            else:
                self.last = now
                if self.release is not None and not self.action_error:
                    # Share the action refractory period. A single visible drop
                    # must not also emit a second whole-scene proposal.
                    trigger = self.action.trigger
                    if trigger.armed and candidate is None:
                        candidate = self.release.step(now, frame, actors)
                        if candidate:
                            trigger.disarm(now)
                    else:
                        self.release.history.clear()
                if candidate is not None:
                    if self.cfg["mode"] == "review":
                        self.buffer(now, frame, force=True)
                    yield candidate
                return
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
            self.demo_event = None
            self.pending.clear()
            if self.deposits:
                self.deposits.reset()
            self.initial = now
        if self.deposits and self.scene.stable:
            for event in self.deposits.step(now, self.scene.last, actors, regions):
                if event["release"] >= self.initial+self.cfg["background_warmup_seconds"]:
                    self.pending.append(event)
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
            if e["action"] == "suspected_deposit":
                self.pending.remove(e)
                if self.cfg["mode"] == "review":
                    self.buffer(now, frame, force=True)
                if not self.deposits.duplicate(e):
                    yield e
                continue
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
                if not self.deposits or not self.deposits.duplicate(e):
                    yield e


class Service:
    def __init__(self, path, cfg=None):
        self.cfg = settings() if cfg is None else cfg
        self.mode = self.cfg["mode"]
        self.path = path
        self.config_hash = hashlib.sha256(json.dumps(self.cfg,sort_keys=True).encode()).hexdigest()
        self.lock = threading.RLock()
        # Publishing a verified event validates every evidence JPEG. Do not
        # serialize another camera's routine frame completion behind that I/O.
        self.health_lock = threading.Lock()
        self.repo = None
        self.health = {}
        self.recent = deque(maxlen=100)
        self.policies = dict(self.cfg["cameras"])
        self.cleanup = 0
        self.versions = {}
        self.zone_ids = {}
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
            self.zone_ids.pop(cid, None)
            self.policies[cid] = policy
            self.versions[cid] = self.versions.get(cid, 0) + 1
        return policy

    def failure(self, cid, exc):
        with self.health_lock:
            row = self.health.setdefault(cid, {})
            row.update(last_error=type(exc).__name__, failed_at=time.time(), failures=row.get("failures",0)+1)
            if row["failures"] <= 3:
                print(f"[disposal] {cid} {type(exc).__name__}: {exc}")

    def _save(self, cid, event, frames):
        try:
            return self.storage().save(event, frames)
        except (OSError, sqlite3.OperationalError) as exc:
            # One bounded retry with the same primary key. Do not retry invalid media.
            with self.health_lock:
                row = self.health.setdefault(cid, {})
                row.update(write_retries=row.get("write_retries",0)+1, last_write_error=type(exc).__name__)
            return self.storage().save(event, frames)

    def process(self, context, cid, now, frame, actors, model, observations=None, *, general=None):
        cfg = general or self.cfg
        if cfg.get("profile") == "academic_demo":
            # A fallback detector must never be interpreted as a demo checkpoint.
            info = getattr(model, "__dict__", {}).get("_civic_waste", {})
            if context.get("disposal_source") != "file" or info.get("active") != "academic_demo":
                context.pop("disposal_stream", None)
                return []
        size = (frame.shape[1], frame.shape[0])
        capture = context.get("disposal_capture")
        if capture is not None and time.monotonic()-capture > cfg["maximum_observation_gap_seconds"]:
            context.pop("disposal_stream", None)
            with self.health_lock:
                row = self.health.setdefault(cid, {})
                row.update(stale=row.get("stale", 0)+1, updated=time.time(), stable=False)
            return []
        session = context.get("disposal_stream")
        version = self.versions.get(cid, 0)
        epoch = context.get("disposal_epoch", 0)
        if (session is None or session.cfg is not cfg or session.cid != cid or session.size != size or session.version != version
                or session.epoch != epoch or session.last is not None and
                (now < session.last or now-session.last > cfg["maximum_observation_gap_seconds"])):
            session = Stream(cfg, self.policies.get(cid, {}), now, size)
            session.signature = hashlib.sha256(cv2.resize(frame,(64,36)).tobytes()).hexdigest()
            session.version, session.epoch, session.cid = version, epoch, cid
            context["disposal_stream"] = session
        if session.last == now:
            return []
        try:
            if observations is None:
                if model is None:
                    raise RuntimeError("Waste detector unavailable")
                if session.detector is None:
                    session.detector = WasteDetector(cfg)
                observations = session.detector.detect(model, frame, now)
            for event in session.observe(now, frame, actors, observations, model):
                source = context.get("disposal_source", "unknown")
                x,y,r,s = event["bbox"]
                zone = next((i for i,poly in enumerate(session.reasoner.policy["monitored_zones"])
                             if destination({"monitored_zones":[poly]}, ((x+r)/2,s), size) == "monitored"), None)
                if event.get("spatial_scope") == "full_view":
                    zone = 0  # ActionStream only accepts one full-frame polygon.
                event.setdefault("score_type", "detector_confidence")
                ids = self.zone_ids.get(cid, ())
                zone_id = ids[zone] if zone is not None and zone < len(ids) else f"monitored_zones[{zone}]"
                event.update(source_type=source, zone_id=zone_id,
                             source_drops=context.get("disposal_drops",0),
                             profile=cfg.get("profile","original"), decision_frame=context.get("disposal_frame_index"),
                             offset_seconds=event["release"] if source=="file" else None,
                             source_clock="video_seconds" if source=="file" else "session_or_monotonic_seconds")
                event.update(camera_id=cid, generation=session.generation, size=size, mode=self.mode,
                             configuration_hash=(self.config_hash if general is None else
                                hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()), pipeline_version=3,
                             timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                             policy_hash=hashlib.sha256(json.dumps(session.reasoner.policy, sort_keys=True).encode()).hexdigest(),
                             models=[context.get("actor_model_label","YOLOv8n COCO"),
                                     context.get("waste_model_label",cfg.get("waste_model","local waste v8n")),
                                     "YOLO26n-pose" if event["wrist_distance"] is not None else "pose not used"])
                if event.get("action_model"):
                    event.update(models=[event["action_model"]], pipeline_version=4)
                elif event["action"] == "suspected_release":
                    event.update(models=[context.get("actor_model_label","YOLOv8n COCO")+" / ByteTrack", "local release motion v1"],
                                 pipeline_version=5)
                if source=="file" and context.get("disposal_file"):
                    event["source_file"] = Path(context["disposal_file"]).name
                    # File loops can have different transient tracker IDs.
                    key = (cid,event["source_file"],session.signature,round(event["release"],1),
                           round((x+r)/32),round(s/16))
                    event["id"] = hashlib.sha256(repr(key).encode()).hexdigest()[:32]
                with self.lock:
                    if (version != self.versions.get(cid, 0) or context.get("disposal_epoch",0) != epoch
                            or context.get("disposal_stream") is not session):
                        return []
                    if self.mode == "review":
                        store = getattr(self, "incidents", None)
                        state = context.get("capture")
                        if store and state:
                            # Only completed decisions for registered demonstration files.
                            automatic = (event["profile"] == "academic_demo" and source == "file"
                                         and state["scope"] == "demo" and state["source_type"] == "file"
                                         and event["action"] in ("throw", "placement", "drop")
                                         and event.get("actor_type") == "person" and zone is not None)
                            if automatic:
                                actor = next((a for a in actors if a["label"] == "person"
                                              and a.get("tracked", True) and a["id"] == event["actor_id"]), None)
                                event.update(publication="ai_demo", actor_bbox=list(actor["bbox"]) if actor else None)
                            receipt_box = event.pop("receipt_bbox", event["bbox"])
                            event["id"] = store.key(state, "garbage", event["release"], receipt_box,
                                event.get("spatial_scope") == "full_view", event["id"], automatic=automatic)
                            event.update(session=store.demo_session(state) if automatic else state["session"], scope=state["scope"],
                                         revision=state["revision"], camera_name=state["camera_name"])
                            if automatic:
                                # A replay shows the alert again without publishing twice.
                                session.demo_event = event
                        frames = [(t,b) for t,b in session.ring if t >= event["release"]-cfg["pre_event_seconds"]]
                        if frames:
                            event["pre_roll_truncated"] = frames[0][0] > event["release"]-cfg["pre_event_seconds"]+.25
                            event["post_roll_truncated"] = frames[-1][0] < event["release"]+cfg["post_event_seconds"]-.25
                        try:
                            saved = self._save(cid, event, frames)
                        except (OSError, sqlite3.Error, ValueError, cv2.error) as exc:
                            if store and state:
                                store.disposal(dict(event, review_blocked=type(exc).__name__),state)
                            raise
                        if not saved:
                            continue
                        if store and state:
                            store.observe(state, frame, actors, force=True)
                            store.disposal(event, state)
                    self.recent.append(event)
            if time.monotonic() >= self.cleanup and self.repo:
                with self.lock:
                    if time.monotonic() >= self.cleanup:
                        self.repo.purge()
                        self.cleanup = time.monotonic()+3600
            with self.health_lock:
                row = self.health.setdefault(cid, {})
                row.update(generation=session.generation, timestamp=now, updated=time.time(),
                           drops=context.get("disposal_drops",0),
                           capture_age_ms=round(1000*(time.monotonic()-capture),1) if capture else None,
                           frames=row.get("frames",0)+1, tracks=len(session.reasoner.tracks),
                           stable=bool(session.scene.stable), buffer_bytes=session.buffer_bytes,
                           pose_error=session.inspector.error, configured=bool(session.reasoner.policy.get("monitored_zones")),
                           action_active=session.use_action, action_error=session.action_error,
                           action_windows=session.action.windows if session.action else 0,
                           action_score=session.action.last_score if session.action else None,
                           action_threshold=session.action.trigger.threshold if session.action else None,
                           action_suppressed=session.action.suppressed if session.action else 0,
                           action_sha256=session.action.sha if session.action else None,
                           action_policy_blocked=bool(cfg.get("enable_action") and
                                                      not session.use_action and not session.action_error),
                           diagnostics=list(session.reasoner.diagnostics)[-8:])
            return [(d, getattr(session.reasoner.tracks.get(d["id"]), "stage", "observing"))
                    for d in observations if d["confidence"] >= cfg["new_track_threshold"]]
        except Exception as exc:
            self.failure(cid, exc)
            context.pop("disposal_stream", None)
            return []
