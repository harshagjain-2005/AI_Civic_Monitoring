"""Static installation settings and per-camera, normalized disposal policies."""
import os
from pathlib import Path
import cv2
import numpy as np
import yaml

ZONES = ("monitored_zones", "authorized_bin_zones", "exclusion_zones", "permitted_collection_zones")
DEFAULTS = Path(__file__).resolve().parents[1] / "config" / "garbage_monitoring.yaml"


def settings(profile=None):
    cfg = yaml.safe_load(Path(os.getenv("CIVICGUARD_GARBAGE_CONFIG", DEFAULTS)).read_text(encoding="utf8"))
    profiles = cfg.pop("profiles", {})
    profile = profile or os.getenv("CIVICGUARD_GARBAGE_PROFILE", cfg.get("profile", "original"))
    if profile != "original":
        if profile not in profiles:
            raise ValueError("Unknown garbage profile")
        cfg.update(profiles[profile])
    cfg["profile"] = profile
    if not 0 < cfg.get("match_threshold", .8) <= 1 or not 1 <= cfg.get("track_buffer_frames", 12) <= 600:
        raise ValueError("Invalid tracker settings")
    if cfg.get("enable_deposit_motion") and (not cfg["enable_scene_change"] or cfg["buffer_limit_mb"] < 4):
        raise ValueError("Deposit motion requires scene changes and at least 4 MiB of buffer")
    cfg["mode"] = os.getenv("CIVICGUARD_GARBAGE_MODE", cfg["mode"])
    cfg["device"] = os.getenv("CIVICGUARD_GARBAGE_DEVICE", cfg["device"])
    if cfg["device"] == "auto":
        cfg["device"] = "cpu"
        try:
            import torch
            if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2*2**30:
                cfg["device"] = "0"
        except (ImportError, OSError, RuntimeError):
            pass
    if cfg["mode"] not in {"legacy", "disabled", "shadow", "review"}:
        raise ValueError("Unknown garbage mode")
    if not 0 < cfg["detection_floor"] < cfg["high_threshold"] <= cfg["new_track_threshold"] < 1:
        raise ValueError("Invalid tracker confidence bands")
    for k, v in cfg.items():
        if k.endswith(("_seconds", "_mb", "_days")) and not 0 < v < 10000:
            raise ValueError(k)
    for p in cfg["cameras"].values():
        validate(p)
    return cfg


def validate(value):
    if not isinstance(value, dict) or set(value).difference(ZONES):
        raise ValueError("Expected an object of named polygon lists")
    for key, polys in value.items():
        if not isinstance(polys, list):
            raise ValueError(key)
        for points in polys:
            try:
                a = np.asarray(points, np.float32)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(key) from None
            if (a.ndim != 2 or a.shape[1] != 2 or not 3 <= len(a) <= 64 or
                    not np.isfinite(a).all() or a.min() < 0 or a.max() > 1 or
                    cv2.contourArea(a) < 1e-6):
                raise ValueError(f"{key} needs nondegenerate normalized polygons")
    return {key: value.get(key, []) for key in ZONES}


def destination(policy, point, size):
    x, y = (float(a / b) for a, b in zip(point, size))
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return "unknown"
    for key, label in (("exclusion_zones", "excluded"), ("authorized_bin_zones", "authorized"),
                       ("permitted_collection_zones", "authorized"), ("monitored_zones", "monitored")):
        boundary = False
        for poly in policy.get(key, []):
            d = cv2.pointPolygonTest(np.asarray(poly, np.float32), (x, y), True)
            if d > .005 or (label != "monitored" and d >= 0):
                return label
            boundary |= d >= -.005
        if boundary:
            return "boundary"
    return "unknown"
