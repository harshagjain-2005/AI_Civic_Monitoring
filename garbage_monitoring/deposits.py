"""Optional anonymous review of bulky deposits without stable waste IDs."""
from collections import deque
from dataclasses import dataclass
from math import dist
from uuid import uuid4

import cv2
import numpy as np

from .config import destination
from .temporal import scale, separation


def near(a, b):
    x,y,u,v = a
    l,t,r,s = b
    return dist(((x+u)/2,(y+v)/2), ((l+r)/2,(t+s)/2)) <= max(u-x,v-y,r-l,s-t)*.8


@dataclass
class Change:
    box: tuple
    area: tuple
    before: np.ndarray
    mask: np.ndarray
    onset: float
    settled: float
    flow: float
    count: int = 0
    clear_since: float | None = None
    missing_since: float | None = None


class Deposits:
    """Require approach motion, nearby person, surface change and visible clearance.

    No person is named as the owner. Short occlusions defer the decision.
    Each stream has its own small grayscale history and bounded proposal list.
    """
    def __init__(self, cfg, policy, size):
        self.cfg, self.policy, self.size = cfg, policy, size
        self.history = deque(maxlen=min(120, int(cfg["buffer_limit_mb"]*2**20/4/57600)))
        self.pending = []
        self.recent = deque(maxlen=64)

    def reset(self):
        self.history.clear()
        self.pending.clear()
        self.recent.clear()

    @staticmethod
    def incoming(a, b, area):
        # Local flow toward the landing, excluding the interior of the patch.
        x,y,r,s = area
        pad = min(32, max(10,r-x,s-y))
        top, left = max(0,y-pad), max(0,x-pad)
        roi = np.s_[top:s+pad,left:r+pad]
        prev, cur = a[roi], b[roi]
        flow = cv2.calcOpticalFlowFarneback(prev, cur, None, .5, 3, 13, 3, 5, 1.2, 0)
        yy,xx = np.indices(prev.shape)
        dx,dy = (x+r)/2-left-xx, (y+s)/2-top-yy
        # Reject uniform exposure changes and movement away from the patch.
        toward = (flow[:,:,0]*dx + flow[:,:,1]*dy)/np.maximum(1,np.hypot(dx,dy))
        fringe = (np.abs(dx) > (r-x)/2) | (np.abs(dy) > (s-y)/2)
        moving = fringe & (cv2.absdiff(prev,cur) > 24) & (toward > 1.5)
        return float(moving.sum()/max(1,(s-y)*(r-x)))

    def propose(self, now, box, gray):
        x,y,r,s = box
        foot = ((x+r)/2,s)
        if destination(self.policy, foot, self.size) != "monitored":
            return
        w,h = self.size
        area = (round(x*320/w),round(y*180/h),round(r*320/w),round(s*180/h))
        l,t,u,v = area
        if min(u-l,v-t)<4 or max(u-l,v-t)>72 or (u-l)*(v-t)<55:
            return
        sl = np.s_[t:v,l:u]
        start = now-self.cfg["minimum_persistence_seconds"]
        pre = [im[sl] for ts,im,_ in self.history if start-2.4 <= ts <= start-1.3]
        if len(pre)<3:
            return
        before = np.median(pre,axis=0).astype(np.uint8)
        mask = cv2.absdiff(gray[sl],before) > 40
        if mask.mean() < .45:
            return
        # A change must introduce structure, not just darken the ground.
        edges = cv2.Canny(gray,50,110)[max(0,t-1):v+1,max(0,l-1):u+1]
        if np.count_nonzero(edges) < max(5,(u-l+v-t)*.25):
            return
        frames = [(ts,im) for ts,im,_ in self.history if start-1.6 <= ts <= start+.45]
        hits = [(ts,self.incoming(prev,im,area))
                for (_,prev),(ts,im) in zip(frames,frames[1:])
                if (cv2.absdiff(prev[sl],im[sl]) > 25).mean() > .14]
        if not hits:
            return
        onset,flow = max(hits,key=lambda p:p[1])
        if flow < .10:
            return
        people = {}
        for ts, _, actors in self.history:
            if onset-1.0 <= ts <= start+1.0:
                for a in actors:
                    if (a["label"] == "person" and a.get("tracked",True) and a.get("id") is not None
                            and separation(((x+r)/2,(y+s)/2),a) < .55
                            and .08 < max(r-x,s-y)/scale(a) < 1.2):
                        people.setdefault(a["id"],[]).append((ts,a))
        if len(people) != 1:
            return
        views = next(iter(people.values()))
        if len(views)<2:
            return
        # Observed motion away, or disappearance of the actual silhouette
        # against a recovered background. A lost track by itself is insufficient.
        stamp,actor = min(views,key=lambda pair:separation(foot,pair[1]))
        away = any(ts>stamp and separation(foot,a)>separation(foot,actor)+.20 for ts,a in views)
        ax,ay,ar,ab = actor["bbox"]
        body = np.s_[max(0,round(ay*180/h)):round((ay*.3+ab*.7)*180/h),
                     max(0,round(ax*320/w)):round(ar*320/w)]
        occupied = next(im[body] for ts,im,_ in self.history if ts==stamp)
        clear = [im[body] for ts,im,_ in self.history if ts >= now-.6]
        if not away and (not occupied.size or len(clear)<3 or
                         any((cv2.absdiff(occupied,z)>30).mean()<.32 for z in clear) or
                         (cv2.absdiff(clear[0],clear[-1])>25).mean()>.15):
            return
        return Change(box,area,before,mask,onset,start,flow)

    def step(self, now, gray, actors, regions):
        if not self.history or now-self.history[-1][0] >= .075:
            self.history.append((now,gray.astype(np.uint8),actors[:48]))
        gray = self.history[-1][1]
        for box in sorted(regions,key=lambda b:(b[2]-b[0])*(b[3]-b[1]),reverse=True)[:4]:
            if len(self.pending)>=12 or any(near(box,p.box) for p in self.pending):
                continue
            p = self.propose(now, box, gray)
            if p:
                self.pending.append(p)
        for p in self.pending.copy():
            x,y,r,s = p.box
            l,t,u,v = p.area
            point = ((x+r)/2,(y+s)/2)
            if now-p.onset > self.cfg["candidate_expiry_seconds"]:
                self.pending.remove(p)
                continue
            occupied = any(separation(point,a) <= (.18 if a["label"]=="person" else .02) for a in actors)
            fraction = float((cv2.absdiff(gray[t:v,l:u],p.before)[p.mask]>30).mean())
            if occupied or fraction < .55:
                p.clear_since = None
                if p.missing_since is None:
                    p.missing_since = now
                if now-p.missing_since > self.cfg["maximum_observation_gap_seconds"]:
                    self.pending.remove(p)
                continue
            p.missing_since = None
            if p.clear_since is None:
                p.clear_since = now
            p.count += 1
            if (p.count < 4 or now-p.clear_since < .5 or
                    now-p.settled < self.cfg["retrieval_grace_seconds"] or
                    now-p.onset < self.cfg["post_event_seconds"]):
                continue
            self.pending.remove(p)
            yield dict(id=uuid4().hex, action="suspected_deposit", actor_type="unassigned",
                       actor_id=None, track_id=None, label="unclassified object", bbox=list(p.box),
                       release=p.onset, landed=max(p.onset,p.settled), eligible=now, time=now,
                       observations=p.count, wrist_distance=None, support="indirect",
                       confidence=round(fraction,4), score_type="changed_pixel_fraction",
                       inward_motion_ratio=round(p.flow,4),
                       reason="Inward motion, nearby person, visible clearance and persistent new object")

    def duplicate(self, event):
        for t,box,indirect in self.recent:
            if (indirect or event["action"]=="suspected_deposit") and abs(event["release"]-t)<self.cfg["retrieval_grace_seconds"] and near(event["bbox"],box):
                return True
        self.recent.append((event["release"],event["bbox"],event["action"]=="suspected_deposit"))
        return False
