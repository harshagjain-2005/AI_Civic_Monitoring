"""Static installation settings and per-camera, normalized disposal policies."""
import os
from pathlib import Path
import cv2
import numpy as np
import yaml

ZONES = ("monitored_zones", "authorized_bin_zones", "exclusion_zones", "permitted_collection_zones")
DEFAULTS = Path(__file__).resolve().parents[1] / "config" / "garbage_monitoring.yaml"


def settings():
    cfg = yaml.safe_load(Path(os.getenv("CIVICGUARD_GARBAGE_CONFIG", DEFAULTS)).read_text(encoding="utf8"))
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
        if not isinstance(polys, list) or len(polys) > 32:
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
        for poly in policy.get(key, []):
            d = cv2.pointPolygonTest(np.asarray(poly, np.float32), (x, y), True)
            if d >= 0:
                return label if d > .005 or label != "monitored" else "boundary"
            if d >= -.005:
                return "boundary"
    return "unknown"
