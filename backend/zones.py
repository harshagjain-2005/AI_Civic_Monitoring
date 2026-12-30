"""Per-source zone documents. Coordinates are fractions of the uncropped frame."""
import os
from contextlib import contextmanager
from datetime import datetime, timezone
import math
import re
from uuid import uuid4, uuid5, NAMESPACE_URL

import cv2
import numpy as np

from garbage_monitoring.config import ZONES as POLICIES, validate as validate_policy

LEGACY = {"trespass_zone": "trespassing", "no_parking_zone": "no_parking"}
KINDS = {
    "trespassing": ("Trespassing", "#fb536c"),
    "no_parking": ("No parking", "#38bdf8"),
    "monitored_zones": ("Garbage dumping", "#f59e0b"),
    "authorized_bin_zones": ("Authorized disposal", "#22c58b"),
    "permitted_collection_zones": ("Permitted collection", "#14b8a6"),
    "exclusion_zones": ("Disposal exclusion", "#a78bfa"),
}


@contextmanager
def writer_lock(path):
    """One stable lock inode beside the atomically replaced JSON on this host."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(str(path) + ".lock", "a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        # Closing the descriptor releases the OS lock even on a failed save.
        yield


def now():
    return datetime.now(timezone.utc).isoformat()


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def intersects(a, b, c, d):
    for axis in (0, 1):
        if max(min(a[axis], b[axis]), min(c[axis], d[axis])) > min(max(a[axis], b[axis]), max(c[axis], d[axis])):
            return False
    return cross(a, b, c)*cross(a, b, d) <= 0 and cross(c, d, a)*cross(c, d, b) <= 0


def validate_polygon(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 64:
        raise ValueError("Use 3 to 64 vertices per boundary.")
    if any(not isinstance(p, list) or len(p) != 2 or
           any(type(v) not in (float, int) or not 0 <= v <= 1 or not math.isfinite(v) for v in p)
           for p in points):
        raise ValueError("Coordinates must be finite numbers inside the frame.")
    if len(set(map(tuple, points))) != len(points):
        raise ValueError("Each vertex must be distinct.")
    edges = list(zip(points, points[1:] + points[:1]))
    for i, (a, b) in enumerate(edges):
        c = points[i-1]
        if cross(c, a, b) == 0 and sum((c[k]-a[k])*(b[k]-a[k]) for k in (0, 1)) > 0:
            raise ValueError("Edges cannot double back.")
        for j in range(i+2, len(edges)):
            if i == 0 and j == len(edges)-1:
                continue
            if intersects(a, b, *edges[j]):
                raise ValueError("Polygon edges cannot cross or touch.")
    if cv2.contourArea(np.asarray(points, np.float32)) < 1e-6:
        raise ValueError("Draw a larger, nonzero area.")


def new_zone(cid, kind, points, number, stamp, legacy=False):
    title, color = KINDS[kind]
    uid = uuid5(NAMESPACE_URL, f"civicguard/{cid}/{kind}/{number}") if legacy else uuid4()
    return dict(id=str(uid), camera_id=cid, name=f"{title} {number}", type=kind, points=points,
                color=color, enabled=True, visible=True, created_at=stamp, updated_at=stamp)


def dimensions(width, height):
    if any(type(x) is not int or not 1 <= x <= 32768 for x in (width, height)):
        raise ValueError("Invalid frame dimensions.")
    return width, height


def migrate(cid, entry, policy, stamp):
    """Read v1/v2 without writing on startup. An explicit empty v3 list wins."""
    if "zones" in entry:
        return entry
    w, h = dimensions(entry.get("reference_width", 1280), entry.get("reference_height", 720))
    zones = []
    for key, kind in LEGACY.items():
        pts = entry.get("normalized", {}).get(key)
        if not pts and entry.get(key):
            pts = [[x/w, y/h] for x, y in entry[key]]
        if pts:
            # Repeated clicks or an explicit closing point do not change coverage.
            pts = [p for i, p in enumerate(pts) if not i or p != pts[i-1]]
            if len(pts) > 3 and pts[-1] == pts[0]:
                pts.pop()
            zones.append(new_zone(cid, kind, pts, 1, stamp, True))
    for kind in POLICIES:
        for i, pts in enumerate(policy.get(kind, []), 1):
            zones.append(new_zone(cid, kind, pts, i, stamp, True))
    return dict(zones=zones, revision=0, reference_width=w, reference_height=h)


def policy_for(rows):
    return {kind: [z["points"] for z in rows if z["enabled"] and z["type"] == kind]
            for kind in POLICIES}


def replace_types(cid, current, updates):
    """Legacy endpoints update only their own types, preserving IDs by position."""
    remaining = {kind: list(points) for kind, points in updates.items()}
    result = []
    for row in current:
        kind = row["type"]
        if kind not in remaining:
            result.append(row)
        elif remaining[kind]:
            result.append(dict(row, points=remaining[kind].pop(0), enabled=True))
    for kind, polygons in remaining.items():
        for points in polygons:
            result.append(new_zone(cid, kind, points, 1+sum(z["type"] == kind for z in result), now()))
    return result


def build(cid, current, submitted, width, height):
    dimensions(width, height)
    if not isinstance(submitted, list):
        raise ValueError("Expected a list of zones.")
    old = {z["id"]: z for z in current["zones"]}
    stamp, seen, rows = now(), set(), []
    for z in submitted:
        if not isinstance(z, dict) or z.get("camera_id", cid) != cid:
            raise ValueError("Invalid zone or source mismatch.")
        uid = z.get("id", str(uuid4()))
        if not isinstance(uid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", uid) or uid in seen:
            raise ValueError("Invalid or repeated zone ID.")
        seen.add(uid)
        kind, name, color = z.get("type"), z.get("name"), z.get("color")
        if not isinstance(kind, str) or kind not in KINDS:
            raise ValueError("Choose a supported zone type.")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError("Use a zone name of 1 to 80 characters.")
        if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
            raise ValueError("Invalid display color.")
        if any(type(z.get(key, True)) is not bool for key in ("enabled", "visible")):
            raise ValueError("Enabled and visible must be booleans.")
        previous = old.get(uid, {})
        validate_polygon(z.get("points"))
        # Rounding at the editor resolution must not collapse a valid ring.
        pixels = np.rint(np.asarray(z["points"]) * (width, height))
        validate_polygon((pixels / (width, height)).tolist())
        row = dict(id=uid, camera_id=cid, type=kind, name=name.strip(), color=color,
                   points=z["points"], enabled=z.get("enabled", True), visible=z.get("visible", True),
                   created_at=previous.get("created_at", stamp), updated_at=previous.get("updated_at", stamp))
        if kind == "no_parking" and "dwell_seconds" in z:
            seconds = z["dwell_seconds"]
            if type(seconds) not in (float, int) or not 1 <= seconds <= 86400:
                raise ValueError("Parking dwell must be between 1 and 86400 seconds.")
            row["dwell_seconds"] = seconds
        if row != previous:
            row["updated_at"] = stamp
        rows.append(row)
    validate_policy(policy_for(rows))
    managed = current.get("disposal_managed", False) or any(
        z["type"] in POLICIES for z in current["zones"] + rows)
    return dict(zones=rows, reference_width=width, reference_height=height,
                disposal_managed=managed, revision=current["revision"]+1)


def project(entry, w=None, h=None):
    if w is None and h is None:
        w, h = entry["reference_width"], entry["reference_height"]
    dimensions(w, h)
    regions = []
    for z in entry["zones"]:
        if z["enabled"]:
            polygon = np.rint(np.asarray(z["points"]) * (w, h)).astype(np.int32)
            regions.append(dict(id=z["id"], name=z["name"], type=z["type"], polygon=polygon,
                                color=z["color"], visible=z["visible"], dwell_seconds=z.get("dwell_seconds")))
    first = {key: next((r["polygon"] for r in regions if r["type"] == kind), None)
             for key, kind in LEGACY.items()}
    return dict(**first, regions=regions, configured=bool(regions), revision=entry["revision"],
                count=len(entry["zones"]))


def persisted(entry):
    projections = project(entry)
    pixels = {k: projections[k].tolist() if projections[k] is not None else [] for k in LEGACY}
    return dict(entry, **pixels, normalized={
        key: next((z["points"] for z in entry["zones"] if z["type"] == kind and z["enabled"]), [])
        for key, kind in LEGACY.items()})


def draw(frame, regions):
    visible = [r for r in regions if r["visible"]]
    if not visible:
        return
    layer = frame.copy()
    colors = [tuple(bytes.fromhex(r["color"][1:])[::-1]) for r in visible]
    for r, color in zip(visible, colors):
        cv2.fillPoly(layer, [r["polygon"]], color)
    cv2.addWeighted(layer, .15, frame, .85, 0, frame)
    for r, color in zip(visible, colors):
        cv2.polylines(frame, [r["polygon"]], True, color, 2, cv2.LINE_AA)
        x, y = r["polygon"].min(axis=0)
        cv2.putText(frame, r["name"], (int(x), max(20, int(y)-6)), cv2.FONT_HERSHEY_SIMPLEX, .55, color, 2)
