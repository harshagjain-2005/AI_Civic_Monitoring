"""Optional local corroboration of a small moving object in a fixed full view.

The output is an anonymous proposal. This cannot establish object type, intent,
ownership or legality. No calibrated camera geometry is assumed.
"""
from collections import deque
from math import hypot
from uuid import uuid4

import cv2
import numpy as np


class Release:
    shape = (480, 270)

    def __init__(self):
        self.history = deque(maxlen=50)
        self.checked = -float("inf")

    @property
    def nbytes(self):
        return sum(img.nbytes for _, img, _ in self.history)

    def step(self, now, frame, actors):
        if self.history:
            gap = now-self.history[-1][0]
            if gap < 0 or gap > .4:
                self.history.clear()
                self.checked = -float("inf")
            elif gap < .095:
                return
        w, h = self.shape
        sx, sy = frame.shape[1]/w, frame.shape[0]/h
        gray = cv2.cvtColor(cv2.resize(frame, self.shape, interpolation=cv2.INTER_AREA),
                            cv2.COLOR_BGR2GRAY)
        boxes = [(a.get("id") if a["label"] == "person" and a.get("tracked") else None,
                  (x/sx, y/sy, r/sx, b/sy))
                 for a in actors[:48] for x,y,r,b in [a["bbox"]]]
        self.history.append((now, gray, boxes))
        if now-self.checked < .19 or now-self.history[0][0] < 3.4 or len(actors) >= 48:
            return
        self.checked = now
        # A settled change must outlive the incoming motion. Reject illumination
        # pulses and unsettled camera backgrounds before looking for a path.
        before = [im for t, im, _ in self.history if 2.6 <= now-t <= 3.6]
        after = [im for t, im, _ in self.history if now-t <= 1.2]
        if len(before) < 4 or len(after) < 5:
            return
        base = before[0]
        change = cv2.absdiff(gray, base)
        if np.count_nonzero(change > 25) > .15*w*h:
            return
        mask = (change >= 40).astype(np.uint8)
        for im, ref in ((before[-1], base), (after[0], gray), (after[len(after)//2], gray)):
            mask[cv2.absdiff(im, ref) > 20] = 0
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        proposals = [(x,y,a,b) for x,y,a,b,area in stats[1:].tolist()
                     if min(a,b) >= 3 and max(a,b) <= min(36, 4*min(a,b))
                     and area >= max(12, .4*a*b)]
        for x,y,a,b in sorted(proposals, key=lambda p: -p[2]*p[3])[:12]:
            result = self.verify(now, x, y, a, b, base, before, after)
            if result is None:
                continue
            release, landed, support, fraction = result
            return dict(id=uuid4().hex, action="suspected_release", actor_type="unassigned",
                        actor_id=None, track_id=None, label="unclassified object",
                        bbox=[round(x*sx), round(y*sy), round((x+a)*sx), round((y+b)*sy)],
                        release=release, landed=landed, time=now, eligible=now,
                        wrist_distance=None, observations=support, confidence=fraction,
                        support="indirect", score_type="persistent_pixel_fraction",
                        reason="Downward motion beside a tracked person, new persistent patch and departure. "
                               "Object type and ownership unknown.")

    def verify(self, now, x, y, a, b, base, before, after):
        roi = np.s_[y:y+b, x:x+a]
        cx, cy = x+a/2, y+b/2
        old, new = base[roi], after[-1][roi]
        delta = new.astype(float)-old
        sign = 1 if np.median(delta) > 0 else -1
        changed = sign*delta >= 35
        if changed.mean() < .48:
            return
        # A small stable fragment on the edge of a moving shadow, pallet or
        # vehicle is not an isolated landing. Inspect the surrounding ground.
        pad = max(3, min(a, b)//2)
        if min(x, y, base.shape[1]-x-a, base.shape[0]-y-b) < pad:
            return
        around = np.s_[y-pad:y+b+pad, x-pad:x+a+pad]
        border = cv2.absdiff(base[around], after[-1][around]) > 32
        border[pad:pad+b, pad:pad+a] = False
        if border.sum() > .20*(border.size-a*b):
            return
        if any((cv2.absdiff(old, im[roi])[changed] > 20).mean() > .15 for im in before):
            return
        if any((cv2.absdiff(new, im[roi])[changed] > 25).mean() > .25 for im in after):
            return
        # Establish first sustained arrival, excluding people and vehicle pixels.
        settled = now
        for t, im, boxes in reversed(self.history):
            if (cv2.absdiff(new, im[roi])[changed] > 25).mean() > .25:
                break
            if any(l < x+a and r > x and u < y+b and d > y for _,(l,u,r,d) in boxes):
                return
            settled = t
        if not 1.1 <= now-settled <= 2.0:
            return
        candidates = {}
        for t, _, boxes in self.history:
            if settled-.9 <= t <= settled:
                for tid, (l,u,r,d) in boxes:
                    height = d-u
                    if (tid is not None and height >= 25 and .05*height <= max(a,b) <= .36*height
                            and max(l-cx, cx-r, 0) < .5*height and abs(cy-d) < .45*height):
                        candidates.setdefault(tid, []).append((t, (l,u,r,d)))
        if len(candidates) != 1:
            return
        tid, poses = next(iter(candidates.items()))
        if len(poses) < 3:
            return
        def distance(box):
            l,u,r,d = box
            return hypot((l+r)/2-cx, d-cy)/max(1, d-u)
        nearest = min(distance(box) for _, box in poses)
        departure = [distance(box) for t, _, boxes in self.history if now-t < .5
                     for i, box in boxes if i == tid]
        if len(departure) < 2 or min(departure) < max(.42, nearest+.2):
            return
        # Trace a transient, similarly coloured component above the landing.
        # A body edge or stationary object alone cannot satisfy this test.
        value = float(np.median(new[changed]))
        height = poses[-1][1][3]-poses[-1][1][1]
        left, right = max(0, int(cx-height*.45)), min(base.shape[1], int(cx+height*.45))
        top = max(0, int(cy-height*.85))
        path = []
        area = np.s_[top:y+b, left:right]
        for t, im, boxes in self.history:
            if not settled-1.0 <= t < settled:
                continue
            actor = next((box for i, box in boxes if i == tid), None)
            if actor is None:
                continue
            patch = im[area].astype(np.float32)
            moving = ((sign*(patch-base[area]) > 30) & (np.abs(patch-value) < 40)).astype(np.uint8)
            for _, (l,u,r,d) in boxes:
                moving[max(0,int(u)-top):max(0,int(d)+1-top),
                       max(0,int(l)-left):max(0,int(r)+1-left)] = 0
            _, _, components, centers = cv2.connectedComponentsWithStats(moving)
            for info, (px, py) in zip(components[1:], centers[1:]):
                px, py = px+left, py+top
                if not .12*a*b <= info[4] <= 2.5*a*b or py >= cy-b*.35:
                    continue
                l,u,r,d = actor
                contact = max(l-px, px-r, 0) <= .22*height and u+.12*height < py < u+.78*height
                for release, ox, oy in path:
                    if (0 < t-release <= .5 and oy+.06*height <= py and
                            hypot(ox-px, oy-py) <= .55*height and
                            hypot(px-cx, py-cy) < hypot(ox-cx, oy-cy) and
                            abs(px-cx) <= .27*height and settled-t <= .65):
                        return release, settled, len(after), float(changed.mean())
                if contact:
                    path.append((t, px, py))

