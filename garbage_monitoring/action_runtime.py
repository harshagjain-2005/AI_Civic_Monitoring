"""Offline-only optional action proposals on expressly monitored full views."""
from collections import deque
from functools import lru_cache
import hashlib
import io
import threading
from uuid import uuid4

from .video_features import (Encoder, HASHES, MODELS, VERSION, Window,
                             LOCAL_VERSION, detail_frame, local_view)


def supported(policy):
    # A clip label has no landing point. Never infer that a partial ROI,
    # permitted collection area or bin is safe to ignore.
    if any(policy.get(k) for k in ("authorized_bin_zones","permitted_collection_zones","exclusion_zones")):
        return False
    polys = policy.get("monitored_zones",[])
    if len(polys)!=1 or len(polys[0])!=4:
        return False
    points = [tuple(point) for point in polys[0]]
    return (set(points)=={(0,0),(1,0),(1,1),(0,1)} and
            all(a[0]==b[0] or a[1]==b[1] for a,b in zip(points,points[1:]+points[:1])))


_LOCK = threading.Lock()


@lru_cache(maxsize=3)
def _load(device,sha,stage1=False,stage3=False,group=False):
    import torch
    from .action_model import ActionHead
    path = MODELS/("iwdd_advanced.pt" if group else "iwdd_stage3.pt" if stage3 else
                   "iwdd_stage1.pt" if stage1 else "iwdd_action.pt")
    if path.stat().st_size>8*1024**2:
        raise ValueError("Unexpected action checkpoint size")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("Action head integrity failure")
    payload = torch.load(io.BytesIO(raw),weights_only=True,map_location="cpu")
    name = payload["name"]
    expected = LOCAL_VERSION+"-mixed" if stage3 or group else VERSION
    if group and (name!="mc3_18" or payload["variant"]!="context" or not 0<payload["threshold"]<1):
        raise ValueError("Incompatible advanced head")
    if payload["version"]!=expected or payload["sha256"]!=HASHES[name]:
        raise ValueError("Incompatible action weights")
    encoder = Encoder(name,device)
    head = ActionHead(payload["variant"])
    head.load_state_dict(payload["state"],strict=True)
    head.eval().requires_grad_(False).to(device)
    return encoder,head,payload["threshold"],name+"_"+payload["variant"]


class ActionStream:
    def __init__(self,cfg):
        from .action_model import Trigger
        self.device = str(cfg["device"])
        if self.device.isdigit():
            self.device = "cuda:"+self.device
        self.sha = cfg["action_sha256"]
        self.fallback_error = None
        self.local = None
        with _LOCK:
            loaded = None
            if cfg.get("profile") == "advanced_group":
                try:
                    candidate = cfg["group_sha256"]
                    loaded = _load(self.device, candidate, group=True)
                    self.sha = candidate
                    self.local = deque(maxlen=16)
                except (KeyError, OSError, ValueError, RuntimeError) as exc:
                    self.fallback_error = type(exc).__name__
            if loaded is None and cfg.get("profile") in ("stage3","advanced_group"):
                try:
                    candidate = cfg["stage3_sha256"]
                    loaded = _load(self.device, candidate, stage3=True)
                    self.sha = candidate
                    self.local = deque(maxlen=16)
                except (KeyError, OSError, ValueError, RuntimeError) as exc:
                    self.fallback_error = type(exc).__name__
            if loaded is None and cfg.get("profile") in ("stage1", "stage3", "advanced_group"):
                try:
                    candidate = cfg["stage1_sha256"]
                    loaded = _load(self.device, candidate, stage1=True)
                    self.sha = candidate
                except (KeyError, OSError, ValueError, RuntimeError) as exc:
                    self.fallback_error = type(exc).__name__
                    loaded = _load(self.device, self.sha)
            if loaded is None:
                loaded = _load(self.device, self.sha)
            self.encoder,self.head,threshold,self.name = loaded
            if self.local is not None:
                self.name += "_mixed"
                if self.sha == cfg.get("group_sha256"):
                    self.name += "_group"
        self.trigger = Trigger(threshold)
        self.sampler = Window()
        self.history = deque(maxlen=5)
        self.windows = 0
        self.last_score = None
        self.suppressed = 0

    def step(self,now,frame):
        if self.sampler.last is not None and (now < self.sampler.last or now-self.sampler.last > .75):
            from .action_model import Trigger
            self.history.clear()
            self.trigger = Trigger(self.trigger.threshold)
            if self.local is not None:
                self.local.clear()
        count = self.sampler.count
        pair = self.sampler.push(now,frame)
        if self.local is not None and (self.sampler.count != count or not self.local):
            self.local.append(detail_frame(frame))
        if pair is None:
            return None
        import torch
        center,clip = pair
        views = [clip]
        if self.local is not None:
            views.append(local_view(self.local)[0])
        with _LOCK,torch.inference_mode():
            x = torch.from_numpy(self.encoder.encode(views)).to(self.device)
            if self.local is not None:
                x = torch.lerp(x[:1], x[1:], .5)
            if self.head.variant=="context":
                self.history.append(x)
                seq = torch.cat(list(self.history),dim=0).unsqueeze(0)
                l,d = self.head(seq)
                logit,offset = l[0,-1],d[0,-1]
            else:
                logit,offset = self.head(x)
            score = float(logit.sigmoid().item())
        self.windows += 1
        self.last_score = score
        if not self.trigger.armed and score >= self.trigger.threshold:
            self.suppressed += 1
        release = self.trigger.step(center,now,score,float(offset.item()))
        if release is None:
            return None
        h,w = frame.shape[:2]
        return dict(id=uuid4().hex,action="suspected_disposal",actor_type="unassigned",
                    actor_id=None,track_id=None,label="full-view action",bbox=[0,0,w,h],
                    spatial_scope="full_view",release=release,landed=now,time=now,eligible=now,
                    observations=16,confidence=score,wrist_distance=None,support="indirect",
                    score_type="uncalibrated_action_score",action_threshold=self.trigger.threshold,
                    action_model=self.name,action_sha256=self.sha,
                    reason="Temporal action proposal. Onset estimated. Landing and intent unknown.")
