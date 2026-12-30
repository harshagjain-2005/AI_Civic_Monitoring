"""Refine measurements on high resolution recorded vehicles before the normal dwell test."""
import math

import cv2
import numpy as np


def wheel_contact(frame, box):
    """Estimate a slanted car's contact line from two visible, separated circular rims."""
    x, y, r, b = box
    w, h = r-x, b-y
    if w < 160 or not 1.15*h < w < 3*h or min(x, y) < 0:
        return None
    gray = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 1.2)
    rims = []
    for level in (70, 100, 130, 160, 190):
        mask = cv2.threshold(gray, level, 255, cv2.THRESH_BINARY)[1]
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            l, t, a, d = cv2.boundingRect(contour)
            u, v = l+a/2, t+d/2
            if not (.06*w <= min(a,d) and max(a,d) <= .16*w and .65 <= a/d <= 1.3
                    and .42*h < v < .93*h and .58 < cv2.contourArea(contour)/(a*d) < .91):
                continue
            rims.append((u,v,d))
    pairs = [(p,q) for p in rims for q in rims
             if p[0] < .35*w and q[0] > .65*w and .52*w < q[0]-p[0] < .82*w
             and .12*h < abs(p[1]-q[1]) < .48*h and .7 < p[2]/q[2] < 1.43
             and max(p[1],q[1]) > .73*h]
    if not pairs:
        return None
    # Approximate tyre radius as 1.5 rim radii. Median across contrast levels.
    a, c = np.median(pairs, axis=0)
    return round(x+(a[0]+c[0])/2), round(y+(a[1]+c[1])/2+.75*(a[2]+c[2])/2)


def stationary_point(frame, vehicle, previous):
    """Measure body translation against a fixed reference, never integrating small steps.

    Partial occlusion changes detector box edges. Require agreement of textured
    patches on opposite sides or fall back to the measured ground point.
    """
    point = vehicle["ground_point"]
    x, y, r, b = vehicle["bbox"]
    w, h = r-x, b-y
    if min(w,h) < 100 or not vehicle.get("tracked"):
        return point, None
    radius = max(3., min(12., .018*math.hypot(w,h)))
    if previous is None or math.dist(point,previous[0]) > 2*radius:
        patches = []
        for fraction in (.27, .73):
            u, v = int(x+w*fraction), int(y+h*.52)
            a, d = min(56,w//8), min(48,h//7)
            image = cv2.cvtColor(frame[v-d:v+d,u-a:u+a],cv2.COLOR_BGR2GRAY)
            if image.std() < 12:
                return point, None
            patches.append((u-a,v-d,image))
        return point, (point,patches)
    anchor, patches = previous
    shifts = []
    pad = math.ceil(2*radius)
    for u,v,image in patches:
        top, left = max(0,v-pad), max(0,u-pad)
        area = frame[top:v+image.shape[0]+pad,left:u+image.shape[1]+pad]
        scores = cv2.matchTemplate(cv2.cvtColor(area,cv2.COLOR_BGR2GRAY),image,cv2.TM_CCOEFF_NORMED)
        _, score, _, (i,j) = cv2.minMaxLoc(scores)
        if score < .8:
            return point, previous
        shifts.append((left+i-u,top+j-v))
    if math.dist(*shifts) > radius/2:
        return point, previous
    dx,dy = np.mean(shifts,axis=0)
    return (round(anchor[0]+dx),round(anchor[1]+dy)), previous

