"""File-only, single-class disposal verification for the academic demonstration.

Keep the shared state machine's stability, identity, landing, departure, retrieval
and spatial-policy checks. A tracked item may split off a carried bundle in flight.
"""
from collections import deque
from math import dist

from .temporal import Reasoner, center, key, scale, separation


class AcademicReasoner(Reasoner):
    def __init__(self, cfg, policy):
        super().__init__(cfg, policy)
        self.history = deque(maxlen=90)
        self.reported = deque(maxlen=32)

    def _observe(self, t, now, point, actors, inspect):
        # A person bending to lift a sack can disappear for several detections.
        # Measure co-motion in a recent window with one consistent tracked owner.
        nearby = [(k,a) for k,a in actors.items() if separation(point, a) <= .24]
        if len(nearby) != 1:
            if len(nearby) > 1:
                t.samples.clear()
            return
        owner, actor = nearby[0]
        pos, unit = center(actor), scale(actor)
        if owner != t.actor or (t.samples and now-t.samples[-1][0] > self.cfg["maximum_observation_gap_seconds"]):
            t.samples.clear()
            t.actor = owner
        t.samples.append((now,point,pos))
        while now-t.samples[0][0] > 1.5:
            t.samples.popleft()
        for i,(stamp,origin,base) in enumerate(t.samples):
            if len(t.samples)-i < 3 or now-stamp < self.cfg["minimum_interaction_seconds"]:
                break
            if min(dist(origin,point), dist(base,pos)) < max(6.,.18*unit):
                continue
            # Both trajectories must move together, including intermediate samples.
            if any(dist((p[0]-origin[0],p[1]-origin[1]),(q[0]-base[0],q[1]-base[1])) > .18*unit
                   for _,p,q in list(t.samples)[i:]):
                continue
            t.stage, t.unit = "carrying", unit
            t.origin, t.actor_origin = point, pos
            t.last_actor_center, t.last_actor = pos, now
            self.note(now, "observed_transport", t.item["id"])
            return

    def _diverged(self, t, point, actor, now):
        # Transport alone, or walking away from an unchanged object, is insufficient.
        if dist(t.initial,point) < .35*t.unit:
            return False
        if not super()._diverged(t, point, actor, now):
            return False
        if t.origin[1] > t.actor_origin[1] + .2*t.unit:
            t.motion = "placement"
        self.note(now, "separated", t.item["id"])
        return True

    def _split(self, now, t, point, actors):
        # Small falling objects often have too little inter-frame IoU for ByteTrack.
        # Link a *new tracked* target only via a distinct intermediate detection
        # between a previously transported item and the observed destination.
        if now-t.first > .35 or len(self.history) < 2:
            return
        for stamp, carried, _ in reversed(self.history):
            if now-stamp > .85:
                break
            if now-stamp < .12:
                continue
            for oid,owner,origin,base,unit in carried:
                actor = actors.get(owner)
                if actor is None or oid == t.item["id"] or separation(point,actor) < .16:
                    continue
                if any(k != owner and separation(point,a) < .25 for k,a in actors.items()):
                    continue
                length = dist(origin, point)
                if not .38*unit <= length <= 1.3*unit or point[1]-origin[1] < .18*unit:
                    continue
                if any(dist(p,point) < .08*unit for ts,_,items in self.history
                       if ts <= stamp for _,p in items):
                    continue
                dx,dy = point[0]-origin[0],point[1]-origin[1]
                for ts,_,items in self.history:
                    if ts <= stamp:
                        continue
                    for mid_id,mid in items:
                        if mid_id == oid:
                            continue
                        mx,my = mid[0]-origin[0],mid[1]-origin[1]
                        along = (mx*dx+my*dy)/(length*length)
                        if not .24 < along < .82 or abs(mx*dy-my*dx)/length > .12*unit:
                            continue
                        # A stationary object along the path cannot establish flight.
                        # Compare by location because its tracker ID can change too.
                        if any(dist(p,mid) < .06*unit for prev,_,past in self.history
                               if prev <= stamp for _,p in past):
                            continue
                        t.actor, t.unit = owner,unit
                        t.origin, t.actor_origin = origin,base
                        t.last_actor_center, t.last_actor = center(actor),now
                        t.motion, t.stage, t.release = "throw","released",stamp
                        t.anchor, t.since, t.observations = point,now,1
                        self.note(now,"split_in_flight",t.item["id"])
                        return

    def step(self, now, size, actors, items, stable=True, inspect=None):
        if self.last == now:
            return []
        if not stable or (self.last is not None and not 0 < now-self.last <= self.cfg["maximum_observation_gap_seconds"]):
            self.history.clear()
            self.reported.clear()
        people = [a for a in actors if a["label"]=="person" and a.get("tracked",True) and a.get("id") is not None]
        events = super().step(now,size,people,items,stable)
        if not stable:
            return []
        persons = {key(a):a for a in people}
        carried, positions = [], []
        for obj in items:
            if obj["confidence"] < self.cfg["new_track_threshold"]:
                continue
            point = center(obj)
            positions.append((obj["id"],point))
            t = self.tracks.get(obj["id"])
            if not t or t.last != now:
                continue
            actor = persons.get(t.actor)
            if t.stage == "carrying" and actor and separation(point,actor) <= .16:
                carried.append((obj["id"],t.actor,point,center(actor),t.unit))
            elif t.stage == "observing":
                self._split(now,t,point,persons)
        while self.history and now-self.history[0][0] > 2.:
            self.history.popleft()
        self.history.append((now,carried,positions))
        output = []
        for event in events:
            t = self.tracks[event["track_id"]]
            if any(owner == t.actor and abs(t.release-stamp) <= 2.5 and dist(t.anchor,p) <= .65*t.unit
                   for owner,stamp,p in self.reported):
                self.note(now,"same_disposal",event["track_id"])
                continue
            self.reported.append((t.actor,t.release,t.anchor))
            # On replay another piece of the same bundle may settle first. Match
            # the local landing area across passes, keeping the measured box for evidence.
            x,y = t.anchor
            radius = .5*t.unit
            event["receipt_bbox"] = [max(0.,x-radius), max(0.,y-radius),
                                     min(size[0],x+radius), min(size[1],y+radius)]
            output.append(event)
        return output

