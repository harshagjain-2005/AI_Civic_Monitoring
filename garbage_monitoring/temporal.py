"""Deterministic source-time reasoning. No inference, I/O or wall clock here."""
from collections import deque
from dataclasses import dataclass, field
from math import dist, hypot
from uuid import uuid4
from .config import destination


def center(a):
    x, y, r, s = a["bbox"]
    return ((x+r)/2, (y+s)/2)


def scale(a):
    x, y, r, s = a["bbox"]
    return max(1., s-y, (r-x)*.65)


def separation(point, a):
    x, y, r, s = a["bbox"]
    u, v = point
    return hypot(max(x-u, u-r, 0), max(y-v, v-s, 0))/scale(a)


def key(a):
    return a["label"], a["id"]


@dataclass
class Episode:
    last: float
    item: dict
    uid: str = field(default_factory=lambda: uuid4().hex)
    actor: tuple | None = None
    samples: deque = field(default_factory=lambda: deque(maxlen=96))
    stage: str = "observing"
    wrist: float | None = None
    origin: tuple | None = None
    actor_origin: tuple | None = None
    unit: float = 1.
    release: float | None = None
    anchor: tuple | None = None
    since: float = 0.
    departed: bool = False
    closest: float = float("inf")
    last_actor: float = 0.
    last_actor_center: tuple | None = None
    motion: str = "placement"
    observations: int = 0
    pickup: bool = False
    initial: tuple | None = None
    first: float = 0.
    hand_supported: bool = False
    wrist_checked: float = -100.


class Reasoner:
    def __init__(self, cfg, policy):
        self.cfg, self.policy = cfg, policy
        self.tracks = {}
        self.completed = []
        self.last = None
        self.diagnostics = deque(maxlen=64)

    def note(self, time, kind, track):
        self.diagnostics.append((time, kind, track))

    def step(self, now, size, actors, items, stable=True, inspect=None):
        gap = self.cfg["maximum_observation_gap_seconds"]
        if self.last is not None and now == self.last:
            return []
        if not stable or self.last is not None and not 0 < now-self.last <= gap:
            self.tracks.clear()
            self.completed.clear()
        self.last = now
        if not stable:
            return []
        actors = {key(a): a for a in actors if a.get("id") is not None and a.get("tracked", True)}
        for oid, t in list(self.tracks.items()):
            if now-t.last > gap or (t.release is not None and now-t.release > self.cfg["candidate_expiry_seconds"]):
                if t.stage in ("carrying", "released"):
                    self.note(now, "uncertain_lost_object", oid)
                del self.tracks[oid]
        self.completed = [p for p in self.completed if now-p[0] <= self.cfg["candidate_expiry_seconds"]]
        # Recover only a uniquely matched, already settled object across a brief tracker
        # restart. Never join different actor identities or infer a release across a gap.
        present = {o["id"] for o in items}
        replacements = {}
        for obj in items:
            oid = obj["id"]
            if oid is None or oid in self.tracks or obj["confidence"] < self.cfg["new_track_threshold"]:
                continue
            candidates = [k for k,t in self.tracks.items() if k not in present and
                          t.stage == "released" and now-t.since >= .4 and
                          t.item["label"] == obj["label"] and dist(center(obj), t.anchor) < max(3., t.unit*.05)]
            if len(candidates)==1:
                replacements.setdefault(candidates[0], []).append(oid)
        for old, new_ids in replacements.items():
            if len(new_ids) == 1:
                t = self.tracks[new_ids[0]] = self.tracks.pop(old)
                t.since, t.observations = now, 0
        results = []
        for obj in items:
            oid = obj.get("id")
            if oid is None or obj["confidence"] < self.cfg["high_threshold"]:
                continue
            point = center(obj)
            t = self.tracks.get(oid)
            if t is None or t.item["label"] != obj["label"]:
                t = self.tracks[oid] = Episode(now, obj, initial=point, first=now)
            elif t.stage == "finished":
                if dist(point, center(t.item)) < max(3, t.unit*.055):
                    t.last = now
                    continue
                t = self.tracks[oid] = Episode(now, obj, initial=point, first=now)
            t.last, t.item = now, obj
            if t.stage == "observing":
                self._observe(t, now, point, actors, inspect)
                continue
            actor = actors.get(t.actor)
            if actor is not None:
                if (dist(center(actor), t.last_actor_center) > t.unit*1.5 or
                        not .5 <= scale(actor)/t.unit <= 2.):
                    self.note(now, "ambiguous_identity", oid)
                    del self.tracks[oid]
                    continue
                t.last_actor = now
                t.last_actor_center = center(actor)
            if t.stage == "carrying":
                if actor is not None and any(k != t.actor and separation(point, a) < .09
                                             for k, a in actors.items()):
                    self.note(now, "ambiguous_ownership", oid)
                    del self.tracks[oid]
                    continue
                if actor is None:
                    if now-t.last_actor > gap:
                        self.note(now, "uncertain_missing_actor", oid)
                        del self.tracks[oid]
                    continue
                if self._diverged(t, point, actor, now):
                    t.stage = "released"
                    t.anchor, t.since = point, now
                    t.observations = 1
                continue
            if t.stage != "released":
                continue
            radius = max(3., t.unit*.055)
            if dist(point, t.anchor) > radius:
                if now-t.since >= .6 or now-t.release > 2.:
                    self.note(now, "retrieval_or_drift", oid)
                    t.stage = "finished"
                    continue
                t.anchor, t.since, t.observations = point, now, 0
            t.observations += 1
            others_near = any(k != t.actor and separation(point, a) <= .09 for k,a in actors.items())
            if others_near and now-t.since < .6:
                self.note(now, "transfer_or_ambiguous", oid)
                t.stage = "finished"
                continue
            if actor is not None:
                distance_now = separation(point, actor)
                t.closest = min(t.closest, distance_now)
                if (distance_now > .35 and distance_now-t.closest >= .15
                        and dist(center(actor), t.actor_origin) >= t.unit*.32):
                    t.departed = True
                elif t.departed and separation(point, actor) < .12:
                    self.note(now, "actor_returned", oid)
                    t.stage = "finished"
                    continue
            if (now-t.since < max(self.cfg["minimum_persistence_seconds"], self.cfg["retrieval_grace_seconds"])
                    or t.observations < 4 or others_near):
                continue
            if not t.departed and actor is not None:
                continue
            t.stage = "finished"
            zone = destination(self.policy, (point[0], obj["bbox"][3]), size)
            if zone != "monitored" or not t.departed or t.pickup:
                self.note(now, "pickup_or_cleanup" if t.pickup else zone if zone != "monitored" else "uncertain_departure", oid)
                continue
            if any(k == t.actor and dist(p, point) < radius and abs(r-t.release) < .75
                   for _, k, p, r in self.completed):
                self.note(now, "duplicate", oid)
                continue
            self.completed.append((now, t.actor, point, t.release))
            results.append(dict(id=t.uid, actor_type=t.actor[0], actor_id=t.actor[1], track_id=oid,
                                action=t.motion, label=obj["label"], bbox=list(obj["bbox"]),
                                release=t.release, landed=t.since, time=now, observations=t.observations,
                                confidence=obj["confidence"], wrist_distance=t.wrist,
                                support="strong" if t.wrist is not None and t.wrist <= .15 else "supported",
                                reason=("wrist proximity and object motion" if t.hand_supported else "co-motion") +
                                       ", divergence, anchored landing and observed departure"))
        return results

    def _observe(self, t, now, point, actors, inspect):
        # Existing static objects cannot establish ownership solely through proximity.
        if dist(point, t.initial) <= 4 and now-t.first >= self.cfg["minimum_persistence_seconds"]:
            t.pickup = True
        near = sorted((separation(point, a)+.18*dist(point, center(a))/scale(a), k)
                      for k,a in actors.items() if separation(point, a) <= .16)
        if not near or len(near) > 1 and near[1][0]-near[0][0] < .065:
            t.actor = None
            t.samples.clear()
            return
        owner = near[0][1]
        if owner != t.actor:
            t.samples.clear()
            t.actor = owner
        a = actors[owner]
        pos, unit = center(a), scale(a)
        if t.samples and dist(pos, t.samples[-1][2]) > unit*.8:
            t.samples.clear()
        t.samples.append((now, point, pos))
        while t.samples and now-t.samples[0][0] > max(1.6, self.cfg["minimum_interaction_seconds"]*2):
            t.samples.popleft()
        start, p, q = t.samples[0]
        if len(t.samples) < 3 or now-start+1e-6 < self.cfg["minimum_interaction_seconds"]:
            return
        if dist(p, point) < max(5, unit*.16):
            return
        if dist(q, pos) < max(5, unit*.16):
            # A stationary person can move an object by hand. Require visible wrist
            # contact and real object travel before loss of contact is considered.
            if (a["label"] != "person" or not inspect or now-t.wrist_checked < .5 or
                    t.pickup or separation(point, a) > .04):
                return
            t.wrist_checked = now
            t.wrist = inspect(a, point)
            if t.wrist is None or t.wrist > .10:
                return
            t.hand_supported = True
        relative = [(x[0]-y[0], x[1]-y[1]) for _, x, y in t.samples]
        if not t.hand_supported and max(dist(relative[0], r) for r in relative) > unit*.14:
            return
        t.stage, t.unit = "carrying", unit
        t.origin, t.actor_origin = point, pos
        t.last_actor_center, t.last_actor = pos, now
        if inspect and not t.hand_supported:
            t.wrist = inspect(a, point)

    @staticmethod
    def _diverged(t, point, actor, now):
        pos = center(actor)
        prediction = tuple(u+v-w for u,v,w in zip(t.origin, pos, t.actor_origin))
        delta = dist(point, prediction)/t.unit
        if delta < .13:
            # Update the last coupled sample without forgetting the stable relative offset.
            t.samples.append((now, point, pos))
            return False
        stamp, origin, actor_origin = t.samples[-1]
        if delta < .24 or separation(point, actor) < .12:
            return False
        dx, dy = (point[0]-origin[0])/t.unit, (point[1]-origin[1])/t.unit
        if t.hand_supported and hypot(dx,dy) < .22:
            return False
        t.release, t.origin, t.actor_origin = stamp, origin, actor_origin
        if t.actor[0] != "person":
            t.motion = "bulk_dumping"
        elif abs(dx) >= .4 or dy < -.2:
            t.motion = "throw"
        elif dy > .22:
            t.motion = "drop"
        return True
