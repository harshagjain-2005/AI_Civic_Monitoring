"""
Smart Civic Monitoring — Canonical Runtime
============================================================
Single entry point for the AI Civic Monitoring System.

    python dashboard_pro.py

This file integrates the detection/verification engine originally
prototyped as a standalone desktop script in legacy/main1.py into the Flask
dashboard. The camera loop, tracking, association, temporal
verification, risk scoring, evidence handling and event history logic
are adapted from legacy/main1.py; the desktop-only parts of legacy/main1.py
(cv2.imshow, cv2.waitKey, the blocking while-loop, module-level camera
open) are NOT used here — camera lifecycle is Flask-driven via
/start and /stop, and frames are streamed via /video_feed.

HONEST SCOPE STATEMENT (see also "Known limitations" in project docs):
This system performs AI-based, context-aware civic violation
verification using visual detection (YOLOv8), object tracking
(ByteTrack), spatial context (person/vehicle-object association,
ground-contact point, perspective-aware ground-plane polygons),
temporal persistence, and evidence-based decision making. It does
NOT perform full 3D scene reconstruction, does NOT recognize human
intent, and does NOT guarantee 100% accuracy or make legal
determinations. Polygons model the ground/restricted area as
projected into this fixed camera's 2D image plane; a real
homography/perspective transform could be added later (see
POLYGON CONFIGURATION section) but is not implemented here.
"""

from flask import Flask, Response, send_file, send_from_directory, redirect, render_template, jsonify, request, url_for
import cv2
import atexit
import os
import sys
import time
import math
import json
import threading
import re
import tempfile
from collections import deque
from datetime import datetime, timezone
from contextlib import ExitStack
import hashlib
from . import zones as zone_model
from garbage_monitoring.config import destination, settings as disposal_settings

import numpy as np
from . import auth, demo_cleanup, dossier, evidence_media as media, incidents as ledger, parking_geometry
from .paths import CONFIG, DETECTORS, FRONTEND, ROOT
from . import actor_profiles
from garbage_monitoring.pipeline import Service as DisposalService
from garbage_monitoring.web import register_reviews
from .camera_manager import (
    CameraManager,
    MODE_OFF,
    MODE_PREVIEW,
    MODE_AI,
    sanitize_stream_url,
    validate_stream_url,
    validate_video_file_path,
)

# ============================================================
# VIDEO SOURCE ABSTRACTION (video_source.py)
# ============================================================
# Provides a unified VideoSource that wraps webcam, local video
# file, and public live streams (HLS/MJPEG/RTSP) behind a
# single open/read/release interface, with automatic reconnection
# for stream failures.

try:
    from .video_source import (
        VideoSource, make_video_source,
        SOURCE_WEBCAM, SOURCE_FILE, SOURCE_STREAM,
    )
    _VIDEO_SOURCE_AVAILABLE = True
except ImportError as _vs_err:
    _VIDEO_SOURCE_AVAILABLE = False
    SOURCE_WEBCAM = "webcam"
    SOURCE_FILE   = "file"
    SOURCE_STREAM = "stream"
    print(f"[WARN] video_source.py not found: {_vs_err}. "
          f"Multi-source support unavailable; webcam-only mode.")

# Path to the camera presets configuration file
CAMERAS_CONFIG_FILE = os.environ.get(
    "CIVICGUARD_CAMERAS_CONFIG",
    str(CONFIG / "cameras.json")
)

# ============================================================
# OPTIONAL / GUARDED IMPORT: ultralytics
# ============================================================
# Model loading can fail (missing weights, missing GPU/torch issues,
# etc). The dashboard must stay up even if detection is unavailable,
# so this import — and the model loading below — is guarded rather
# than allowed to crash the whole Flask process (requirement: handle
# "model loading failure" without crashing the server).

try:
    from ultralytics import YOLO
    _ULTRALYTICS_IMPORT_ERROR = None
except Exception as _e:                                   # pragma: no cover
    YOLO = None
    _ULTRALYTICS_IMPORT_ERROR = str(_e)


app = Flask(
    __name__,
    root_path=str(ROOT),
    template_folder=str(FRONTEND / "templates"),
    static_folder=str(FRONTEND / "static"),
    static_url_path="/static",
)
auth.configure_security(app)

_ASSET_BOOT_VERSION = str(int(time.time()))


@app.context_processor
def inject_asset_helpers():
    """Appends file mtime cache-busters to static CSS/JS assets."""
    def asset_url(filename):
        clean = str(filename or "").lstrip("/")
        fpath = os.path.join(app.static_folder or "static", clean)
        try:
            ver = str(int(os.stat(fpath).st_mtime_ns))
        except OSError:
            ver = _ASSET_BOOT_VERSION
        return url_for("static", filename=clean, v=ver)
    return {"asset_url": asset_url}


# ============================================================
# ERROR HANDLERS & AUTHENTICATION / ACCOUNT ROUTES
# ============================================================

@app.errorhandler(401)
def handle_401(_err):
    if auth.wants_json_response():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    return render_template("errors/401.html"), 401


@app.errorhandler(403)
def handle_403(_err):
    if auth.wants_json_response():
        return jsonify({"ok": False, "error": "Administrator privileges required."}), 403
    return render_template("errors/403.html"), 403


@app.errorhandler(404)
def handle_404(_err):
    if auth.wants_json_response():
        return jsonify({"ok": False, "error": "Resource not found."}), 404
    return render_template("errors/404.html"), 404


@app.errorhandler(500)
def handle_500(_err):
    if auth.wants_json_response():
        return jsonify({"ok": False, "error": "Internal server error."}), 500
    return render_template("errors/500.html"), 500


@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = auth.is_safe_next_url(request.args.get("next") or request.form.get("next") or "/")
    if auth.get_current_user() is not None:
        return redirect(next_url)

    no_users_yet = auth.count_active_admins() == 0
    error = None
    username_val = ""
    status_code = 200

    if request.method == "POST":
        username_val = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user, err_msg, code = auth.authenticate_user(username_val, password)
        if user is not None:
            auth.login_user_session(user)
            return redirect(next_url)
        error = err_msg
        status_code = code

    return render_template(
        "login.html",
        error=error,
        username=username_val,
        next_url=next_url,
        no_users_yet=no_users_yet,
        is_locked=(status_code == 429),
    ), status_code


@app.route("/logout", methods=["POST"])
@auth.login_required
def logout():
    user = auth.get_current_user()
    if user:
        camera_manager.on_viewer_left(f"user:{user['id']}")
    auth.logout_user_session()
    return redirect(url_for("login"))


@app.route("/account/password", methods=["GET", "POST"])
@auth.login_required
def change_password():
    user = auth.get_current_user()
    error = None
    success = None

    if request.method == "POST":
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if not auth.verify_user_password(user["id"], current_pw):
            error = "Current password is incorrect."
        elif new_pw != confirm_pw:
            error = "New password and confirmation do not match."
        else:
            ok, err = auth.update_user_password(user["id"], new_pw, actor=user["username"])
            if ok:
                refreshed = auth.get_user_by_id(user["id"])
                auth.login_user_session(refreshed)
                success = "Password updated and active sessions rotated."
            else:
                error = err

    return render_template(
        "change_password.html",
        error=error,
        success=success,
        camera_running=camera_running,
        source_label=current_source_label,
        total_violations=len(_operational_history()),
    )


@app.route("/admin/users", methods=["GET", "POST"])
@auth.admin_required
def admin_users():
    actor = auth.get_current_user()
    error = None
    success = None

    if request.method == "POST":
        action = (request.form.get("action") or "").strip()

        if action == "create":
            uname = request.form.get("username") or ""
            role = request.form.get("role") or "operator"
            pw = request.form.get("password") or ""
            created, err = auth.create_user(uname, pw, role=role)
            if created:
                success = f"Created {created['role']} user '{created['username']}'."
            else:
                error = err

        elif action == "toggle_active":
            try:
                uid = int(request.form.get("user_id") or 0)
                active = (request.form.get("active") == "1")
                ok, err = auth.set_user_active(uid, active, actor_id=actor["id"])
                if ok:
                    success = "User status updated."
                else:
                    error = err
            except ValueError:
                error = "Invalid user ID."

        elif action == "change_role":
            try:
                uid = int(request.form.get("user_id") or 0)
                new_role = request.form.get("role") or ""
                ok, err = auth.set_user_role(uid, new_role, actor_id=actor["id"])
                if ok:
                    success = "User role updated."
                else:
                    error = err
            except ValueError:
                error = "Invalid user ID."

        elif action == "unlock":
            uname = (request.form.get("username") or "").strip()
            auth.unlock_user_attempts(uname)
            success = f"Cleared login lockout for '{uname}'."

        elif action == "reset_password":
            try:
                uid = int(request.form.get("user_id") or 0)
                new_pw = request.form.get("new_password") or ""
                ok, err = auth.update_user_password(uid, new_pw, actor=actor["username"])
                if ok:
                    success = "Password reset and user sessions invalidated."
                else:
                    error = err
            except ValueError:
                error = "Invalid user ID."
        else:
            error = "Unknown action."

    return render_template(
        "admin_users.html",
        users=auth.list_users(),
        error=error,
        success=success,
        camera_running=camera_running,
        source_label=current_source_label,
        total_violations=len(_operational_history()),
    )


# ============================================================
# CONFIGURATION — CONFIDENCE THRESHOLDS
# ============================================================
# Each model/class gets its own explicit threshold. Previously
# (legacy/main1.py) VEHICLE_CONFIDENCE was defined but never actually
# applied — vehicles were filtered using the same coarse call-level
# threshold as everything else. Fixed here: the model.track() call
# uses the *minimum* of the two COCO thresholds so nothing is
# dropped too early, and then each detection is re-checked against
# its own class-specific threshold in the detection loop below
# (see run_person_vehicle_detection).

GARBAGE_CONFIDENCE = 0.60
PERSON_CONFIDENCE = 0.55
VEHICLE_CONFIDENCE = 0.55

_COCO_CALL_CONFIDENCE = min(PERSON_CONFIDENCE, VEHICLE_CONFIDENCE)

VEHICLE_LABELS = ("car", "motorcycle", "bus", "truck")
NOPARK_DEBUG = os.environ.get("CIVICGUARD_NOPARK_DEBUG", "").lower() in (
    "1", "true", "yes", "on"
)

# ============================================================
# CONFIGURATION — TEMPORAL VERIFICATION
# ============================================================
# All thresholds are centralized here (not scattered through the
# code) so they're easy to tune for a real deployment/camera.

MIN_ASSOCIATION_FRAMES = 5        # littering: frames person must be near garbage
MIN_SEPARATION_FRAMES = 5         # littering: frames person must be away after being near
MIN_STATIONARY_FRAMES = 8         # littering: frames garbage must stay still
MIN_GARBAGE_PERSISTENCE = 2.0     # littering: seconds garbage must remain after separation
VERIFY_FRAMES = 10                # trespass/no-parking: consecutive frames inside polygon

PERSON_GARBAGE_DISTANCE_RATIO = 0.18   # association distance, normalized to frame width
SEPARATION_DISTANCE_RATIO = 0.25       # separation distance, normalized to frame width
STATIONARY_MOVEMENT_PIXELS = 25        # max frame-to-frame garbage movement to count as "stationary"
STATIONARY_WINDOW_FRAMES = 10          # recent footpoint window used to absorb tracker jitter

EVIDENCE_COOLDOWN = 5              # seconds between evidence saves for the same continuous event

HIGH_RISK_THRESHOLD = 70           # risk >= this value counts toward the "High-Risk Events" KPI

TRACK_GRACE_FRAMES = 8             # frames a tracked person/vehicle may vanish (occlusion/track-ID
                                    # flicker) before its zone-persistence state is reset to "left"

# Phase 1: Time-based dwell, spatial deduplication, boundary hysteresis & entity filtering
TRESPASS_DWELL_SECONDS = float(os.environ.get("CIVICGUARD_TRESPASS_DWELL_SEC", "1.2"))
TRESPASS_GRACE_SECONDS = float(os.environ.get("CIVICGUARD_TRESPASS_GRACE_SEC", "2.0"))
NOPARK_DWELL_SECONDS = float(os.environ.get("CIVICGUARD_NOPARK_DWELL_SEC", "5.0"))
NOPARK_GRACE_SECONDS = float(os.environ.get("CIVICGUARD_NOPARK_GRACE_SEC", "3.0"))
PARKING_JITTER = os.environ.get("CIVICGUARD_PARKING_JITTER") == "1"
TRESPASS_INCLUDE_VEHICLES = os.environ.get("CIVICGUARD_TRESPASS_INCLUDE_VEHICLES", "").lower() in ("1", "true", "yes", "on")
ZONE_EXIT_HYSTERESIS_PX = 10.0      # dist >= 0 enters; must drop below -10px to exit
SPATIAL_DEDUP_IOU = 0.50
SPATIAL_DEDUP_GROUND_RATIO = 0.15
SPATIAL_DEDUP_TTL_SECONDS = 45.0
STATIC_LITTER_AGE_SECONDS = 10.0
STATIC_LITTER_RADIUS_PX = 15.0
TRACK_EVICTION_TTL_SECONDS = 60.0

# ============================================================
# CONFIGURATION — PERSPECTIVE-AWARE GROUND POLYGONS
# ============================================================
# These replace the old axis-aligned rectangles with polygons, so a
# restricted ground area that appears as a non-rectangular shape in
# a real CCTV camera's perspective (e.g. a trapezoid because the far
# edge of a lot is smaller in the image than the near edge) can be
# modeled directly.
#
# HOW TO ADJUST FOR YOUR CAMERA:
#   Easiest: use the in-dashboard "Zone Calibration" panel (sidebar)
#   — it shows a live snapshot from your camera, you click points
#   directly on the restricted floor area, and it saves the polygon
#   for you (persisted to config/zones_config.json, survives restarts).
#   Manual alternative: edit the points below directly; go around the
#   shape in order (clockwise or counter-clockwise both work with
#   cv2.pointPolygonTest as long as the points aren't crossed).
#
# The defaults below are intentionally NOT a generic centered
# rectangle — they're trapezoids (narrower at the top of the frame,
# wider at the bottom), because a real ground-plane restricted area
# viewed by a CCTV camera converges toward the horizon/vanishing
# point rather than staying a fixed-width box. They are still only
# illustrative placeholders; calibrate them to your real camera via
# the Zone Calibration panel or by editing config/zones_config.json.
#
# This is 2D image-plane polygon modeling, not 3D reconstruction —
# see the module docstring's honest scope statement. The structure
# (a fixed polygon in image pixel-space) is what a future
# homography/perspective transform would replace/extend; no such
# transform is implemented here.

TRESPASS_ZONE = np.array([
    [60, 140],
    [260, 140],
    [300, 420],
    [20, 420],
], dtype=np.int32)

NO_PARKING_ZONE = np.array([
    [380, 150],
    [580, 150],
    [620, 420],
    [340, 420],
], dtype=np.int32)

ZONES_CONFIG_FILE = os.environ.get("CIVICGUARD_ZONES_CONFIG", str(CONFIG / "zones_config.json"))
# Keep historical relative paths in event records when using the default storage.
_EVIDENCE_REF = os.environ.get("CIVICGUARD_EVIDENCE_DIR", "evidence")
EVIDENCE_DIR = os.environ.get("CIVICGUARD_EVIDENCE_DIR", str(ROOT / "evidence"))
LOGS_DIR = os.environ.get("CIVICGUARD_LOGS_DIR", str(ROOT / "logs"))
HISTORY_FILE = os.environ.get("CIVICGUARD_HISTORY_FILE", os.path.join(LOGS_DIR, "violation_history.json"))
ALERTS_FILE = os.environ.get("CIVICGUARD_ALERTS_FILE", os.path.join(LOGS_DIR, "alerts.txt"))

ALLOWED_EVIDENCE_CATEGORIES = {"garbage", "trespassing", "noparking"}


def atomic_json_dump(filepath, data, indent=2):
    """Atomically writes JSON data to a file using a temp file in the same
    directory and os.replace. This guarantees that readers never see a
    partially-written or truncated file, and on POSIX/Windows (Python 3.3+),
    os.replace is an atomic rename."""
    dirname = os.path.dirname(filepath) or "."
    os.makedirs(dirname, exist_ok=True)
    temp_fd, temp_path = tempfile.mkstemp(dir=dirname, prefix=os.path.basename(filepath) + ".tmp_")
    try:
        with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        # Windows can briefly disallow replacing a document open in another
        # worker. Keep the existing writer lock across bounded retries.
        for attempt in range(5):
            try:
                os.replace(temp_path, filepath)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 4:
                    raise
                time.sleep(.01 * (2 ** attempt))
        return True
    except Exception as e:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        raise e


# ============================================================
# DIRECTORIES
# ============================================================

os.makedirs(os.path.join(EVIDENCE_DIR, "garbage"), exist_ok=True)
os.makedirs(os.path.join(EVIDENCE_DIR, "trespassing"), exist_ok=True)
os.makedirs(os.path.join(EVIDENCE_DIR, "noparking"), exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)


# ============================================================
# ZONE CALIBRATION — persistence for operator-defined polygons
# ============================================================
# Versioned documents are immutable after publication. A per-source lock
# orders commits with inference, and the file lock serializes server threads.

_zones_lock = threading.RLock()
_zone_frames = {}
_zone_decisions = {}
_zone_documents = {}
_zone_projections = {}
_zone_error = None
_zone_disk = {}
_zone_file_version = None


def _version_on_disk():
    try:
        stat = os.stat(ZONES_CONFIG_FILE)
        return stat.st_mtime_ns, stat.st_size, stat.st_ino
    except FileNotFoundError:
        return None


def _frame_lock(cid):
    with _zones_lock:
        return _zone_frames.setdefault(cid, threading.RLock())


def _decision_lock(cid):
    with _zones_lock:
        return _zone_decisions.setdefault(cid, threading.RLock())


def _zone_entry(cid):
    return _zone_documents.get(cid) or zone_model.migrate(cid, {}, {}, "")


def _publish_zones(cid, entry):
    global TRESPASS_ZONE, NO_PARKING_ZONE
    _zone_documents[cid] = entry
    _zone_projections.pop(cid, None)
    if cid == "default":
        first = zone_model.project(entry)
        TRESPASS_ZONE, NO_PARKING_ZONE = (
            first[k] if first[k] is not None else np.empty((0, 2), dtype=np.int32)
            for k in zone_model.LEGACY
        )
    target = "direct" if cid == "default" else cid
    rows = entry["zones"]
    policy = zone_model.policy_for(rows)
    ids = [z["id"] for z in rows if z["enabled"] and z["type"] == "monitored_zones"]
    with disposal.lock:
        if any(policy.values()) or target in disposal.policies or entry.get("disposal_managed"):
            if policy != disposal.policies.get(target) or ids != disposal.zone_ids.get(target):
                disposal.policies[target] = policy
                disposal.zone_ids[target] = ids
                disposal.versions[target] = disposal.versions.get(target, 0) + 1


def load_zones_config(retries=2):
    """Import prior camera JSON and SQLite/YAML policy defaults only for unmigrated sources."""
    global _zone_disk, _zone_file_version, _zone_error
    with _zones_lock:
        try:
            version = _version_on_disk()
            if not version and _zone_file_version:
                raise ValueError("Missing zone configuration")
            data = {}
            if version:
                with open(ZONES_CONFIG_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            if not isinstance(data, dict) or data.get("version", 1) not in (1, 2, 3):
                raise ValueError("Unknown zone document version")
            default = data.get("default", {key: data[key] for key in (*zone_model.LEGACY, "reference_width", "reference_height") if key in data})
            if "zones" not in default:
                default = {"trespass_zone": TRESPASS_ZONE.tolist(), "no_parking_zone": NO_PARKING_ZONE.tolist(),
                           **default}
            cameras = data.get("cameras", {})
            raw = dict(cameras, default=default)
            for key in disposal.policies:
                raw.setdefault("default" if key == "direct" else key, {})
            stamp = (datetime.fromtimestamp(version[0]/1e9, timezone.utc).isoformat()
                     if version else zone_model.now())
            docs = {}
            for cid, entry in raw.items():
                policy = disposal.policies.get("direct" if cid == "default" else cid, {})
                doc = zone_model.migrate(cid, entry, policy, stamp)
                if "zones" in entry:
                    if type(doc.get("revision")) is not int or doc["revision"] < 0:
                        raise ValueError("Invalid zone revision")
                    zone_model.build(cid, doc, doc["zones"], doc["reference_width"], doc["reference_height"])
                zone_model.project(doc)
                docs[cid] = doc
            if version != _version_on_disk():
                if retries:
                    return load_zones_config(retries-1)
                raise ValueError("Concurrent zone replacement")
            _zone_file_version = version
            _zone_disk = dict(data, cameras=cameras, default=default)
            _zone_documents.clear()
            _zone_projections.clear()
            for cid, doc in docs.items():
                _publish_zones(cid, doc)
            _zone_error = None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            if not _zone_error:
                print("[zones] Failed to load configuration:", exc)
            _zone_error = "Cannot read the zone configuration. Check the file and retry."


def _refresh_zones():
    # Lazy per-frame/GET invalidation. Atomic replacement means readers see a
    # complete version. A racing replacement is re-read before publication.
    with _zones_lock:
        if _zone_error or _version_on_disk() != _zone_file_version:
            load_zones_config()


def has_camera_zones(camera_id):
    return get_zones_for_camera(camera_id)["configured"]


def get_zones_for_camera(camera_id=None, frame_w=None, frame_h=None):
    cid = str(camera_id or "default").strip().lower()
    with _zones_lock:
        _refresh_zones()
        if _zone_error:
            return dict(trespass_zone=None, no_parking_zone=None, regions=[], configured=False,
                        revision=-1, count=0, error=_zone_error)
        key = (frame_w, frame_h)
        cached = _zone_projections.get(cid)
        if not cached or cached[0] != key:
            cached = key, zone_model.project(_zone_entry(cid), frame_w, frame_h)
            if cid in _zone_documents:
                _zone_projections[cid] = cached
        return cached[1]


class ZoneConflict(RuntimeError):
    pass


def _commit_zones(cid, updates, *, legacy=False, policy=False):
    """Serialize with decisions for this camera without waiting for model inference."""
    global _zone_disk, _zone_file_version
    # Even a revisionless legacy request must not race another in-flight
    # edit. New clients send the revision of the actual form they opened.
    with _zones_lock:
        _refresh_zones()
        rev = updates.get("revision", _zone_entry(cid)["revision"] if legacy or policy else None)
    with _decision_lock(cid), _zones_lock, zone_model.writer_lock(ZONES_CONFIG_FILE):
        _refresh_zones()
        if _zone_error:
            raise ZoneConflict(_zone_error)
        old = _zone_entry(cid)
        if type(rev) is not int or rev != old["revision"]:
            raise ZoneConflict("Zones changed elsewhere. Your edits are retained. Reload before editing again.")
        w, h = zone_model.dimensions(updates.get("reference_width", old["reference_width"]),
                                     updates.get("reference_height", old["reference_height"]))
        if policy:
            payload = {k: v for k, v in updates.items() if k != "revision"}
            rows = zone_model.replace_types(cid, old["zones"], zone_model.validate_policy(payload))
        elif legacy:
            rows = list(old["zones"])
            changed = False
            for key, kind in zone_model.LEGACY.items():
                if key not in updates:
                    continue
                changed = True
                points = updates[key]
                if not isinstance(points, list) or any(
                    not isinstance(p, list) or len(p) != 2 or any(type(n) not in (float, int) for n in p)
                    for p in points
                ):
                    raise ValueError("Expected pairs of pixel coordinates.")
                pts = [[x/w, y/h] for x, y in points]
                idx = next((i for i, z in enumerate(rows) if z["type"] == kind and z["enabled"]), None)
                if pts:
                    if idx is None:
                        rows.append(zone_model.new_zone(cid, kind, pts, 1, zone_model.now()))
                    else:
                        rows[idx] = dict(rows[idx], points=pts)
                elif idx is not None:
                    rows.pop(idx)
            if not changed:
                raise ValueError("No zone data provided.")
        else:
            rows = updates["zones"]
        entry = zone_model.build(cid, old, rows, w, h)
        if policy:
            entry["disposal_managed"] = True
        stored = zone_model.persisted(entry)
        pending = dict(_zone_disk, version=3)
        if cid == "default":
            pending.update(default=stored, **{k: stored[k] for k in zone_model.LEGACY})
        else:
            pending["cameras"] = {**pending["cameras"], cid: stored}
        if not atomic_json_dump(ZONES_CONFIG_FILE, pending, indent=2):
            raise OSError("Zone write failed")
        _zone_disk = pending
        _zone_file_version = _version_on_disk()
        _publish_zones(cid, entry)
        return entry


def _save_disposal_policy(cid, raw):
    if not isinstance(raw, dict):
        raise ValueError("Expected a disposal policy")
    entry = _commit_zones("default" if cid == "direct" else cid, raw, policy=True)
    return zone_model.policy_for(entry["zones"])


# ============================================================
# STRUCTURED EVENT HISTORY (logs/violation_history.json)
# ============================================================
# This is the primary, structured source of truth for VERIFIED
# events — used for KPI counters, the Recent Violations table, the
# Active Event panel, Analytics charts, and the Evidence gallery.
# logs/alerts.txt (below) remains a parallel human-readable
# audit trail, written on the same events, but is not re-parsed for
# the dashboard UI (avoids the fragile substring-matching approach
# used previously, which breaks the moment log wording changes).

_history_lock = threading.Lock()

VIOLATION_TO_CATEGORY = {
    "LITTERING": "garbage",
    "TRESPASSING": "trespassing",
    "NO PARKING": "noparking",
}

CATEGORY_LABEL = {
    "garbage": "LITTERING",
    "trespassing": "TRESPASSING",
    "noparking": "NO PARKING",
}


def normalize_event_record(record):
    """Normalizes any legacy or modern event record in-memory.
    Ensures backward compatibility for older records that used 'type'
    instead of 'violation', or lacked 'category', 'persistence', etc.
    Does not modify or rewrite the persistent JSON file on disk."""
    if not isinstance(record, dict):
        return {}

    ev = dict(record)

    # 1. Normalize violation name and category
    raw_violation = ev.get("violation")
    raw_type = ev.get("type")
    raw_category = ev.get("category")

    category = next((c for c in map(ledger.category, (raw_category, raw_violation, raw_type))
                     if c != "unknown"), "unknown")
    violation = ledger.NAMES.get(category, str(raw_violation or raw_type or "UNKNOWN").upper())

    ev["violation"] = violation
    ev["category"] = category

    # 2. Normalize persistence
    if "persistence" not in ev:
        ev["persistence"] = 0

    # 3. Normalize confidence and risk
    if "confidence" in ev:
        try:
            ev["confidence"] = float(ev["confidence"])
        except (ValueError, TypeError):
            ev["confidence"] = 0.0
    else:
        ev["confidence"] = 0.0

    if "risk" in ev:
        try:
            ev["risk"] = int(ev["risk"])
        except (ValueError, TypeError):
            ev["risk"] = 0
    else:
        ev["risk"] = 0

    # 4. Normalize optional camera/track metadata (backward compatible)
    if ev.get("camera_id"):
        ev["camera_id"] = str(ev["camera_id"]).strip()
    else:
        ev["camera_id"] = None
    if ev.get("camera_name"):
        ev["camera_name"] = str(ev["camera_name"]).strip()
    else:
        ev["camera_name"] = None
    if ev.get("track_id") is not None:
        try:
            ev["track_id"] = int(ev["track_id"])
        except (ValueError, TypeError):
            ev["track_id"] = None
    else:
        ev["track_id"] = None

    # 5. Normalize evidence path and filename safely for Windows & POSIX
    if ev.get("evidence"):
        ev_path = str(ev["evidence"]).replace("\\", "/")
        filename = os.path.basename(ev_path)
        ev["evidence_filename"] = filename
        ev["evidence_url"] = f"/evidence/{category}/{filename}"
    else:
        ev["evidence_filename"] = None
        ev["evidence_url"] = None

    return ev


def load_history():
    """Loads violation_history.json safely and normalizes records in memory.
    Never raises — a missing or corrupt file simply starts a fresh (and, for
    corrupt files, backed-up) history rather than crashing the server."""

    if not os.path.exists(HISTORY_FILE):
        return []

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            if isinstance(data, list):
                return [normalize_event_record(item) for item in data]
            return []
    except Exception as e:
        # Corrupt JSON: preserve the broken file for inspection
        # instead of silently discarding it, then start fresh.
        try:
            corrupt_path = HISTORY_FILE + f".corrupt-{int(time.time())}"
            os.replace(HISTORY_FILE, corrupt_path)
            print(f"[WARN] violation_history.json was corrupt ({e}); "
                  f"backed up to {corrupt_path} and starting a fresh history.")
        except Exception:
            pass
        return []


violation_history = load_history()


def _backfill_missing_ids(history):
    """Backward-compatibility fix: older logs/violation_history.json
    files (written before the 'id' field existed) may contain records
    with no 'id' key at all. Rather than crashing or discarding that
    history, every record keeps its existing 'id' if it has one, and
    any record missing a valid integer 'id' is assigned the next
    unused one, in file order. Returns the id to use for the next new
    event, and whether anything changed (so callers can decide
    whether to persist the backfill)."""

    max_existing_id = 0
    for record in history:
        record_id = record.get("id")
        if isinstance(record_id, int) and record_id > max_existing_id:
            max_existing_id = record_id

    next_id = max_existing_id + 1
    changed = False

    for record in history:
        record_id = record.get("id")
        if not isinstance(record_id, int):
            record["id"] = next_id
            next_id += 1
            changed = True

    return next_id, changed


_next_event_id, _history_backfilled = _backfill_missing_ids(violation_history)

if _history_backfilled:
    try:
        atomic_json_dump(HISTORY_FILE, violation_history, indent=2)
        print(f"[INFO] {HISTORY_FILE} contained records without an "
              f"'id' field (from an older version). Assigned IDs "
              f"{1}..{_next_event_id - 1} in file order and saved. "
              f"No records were removed.")
    except Exception as _e:
        print(f"[WARN] could not persist backfilled IDs to "
              f"{HISTORY_FILE}: {_e}. Continuing with in-memory IDs "
              f"for this session.")


def save_history(event_without_id):
    """Appends one verified event to the in-memory + on-disk history.
    Assigns a monotonically increasing 'id' (continues correctly
    across restarts since it's derived from the loaded history) so
    the frontend can detect 'this is a new event' without guessing
    from timestamps alone. Uses atomic write to prevent corruption."""

    global _next_event_id

    with _history_lock:
        event = dict(event_without_id)
        event["id"] = _next_event_id
        normalized_event = normalize_event_record(event)
        atomic_json_dump(HISTORY_FILE, violation_history + [normalized_event], indent=2)
        violation_history.append(normalized_event)
        _next_event_id += 1
        return normalized_event


# ============================================================
# ALERT LOG (logs/alerts.txt) — human-readable audit trail
# ============================================================
# Rich format (new):
#   [ts] LITTERING VERIFIED | confidence=0.87 | risk=86 | evidence=path | association=0.82 | persistence=18
#   [ts] TRESPASSING VERIFIED | confidence=0.89 | risk=82 | evidence=path | persistence=14
#   [ts] NO PARKING VERIFIED | confidence=0.91 | risk=84 | evidence=path | persistence=20
#
# Legacy format (old dashboard.py / dashboard_live.py / earlier
# dashboard_pro.py) lines such as "[ts] GARBAGE DETECTED - bottle"
# may still exist at the top of an existing alerts.txt from before
# this integration. They are never deleted or rewritten — new lines
# are only appended — so no history is lost. The dashboard UI itself
# now reads violation_history.json rather than parsing this file, so
# format differences between old and new lines cannot break the UI.

_alerts_lock = threading.Lock()
_evidence_lock = threading.Lock()


def log_alert(violation, confidence, risk, evidence, extra=""):

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    message = (
        f"[{timestamp}] {violation} VERIFIED | "
        f"confidence={confidence:.2f} | "
        f"risk={risk} | "
        f"evidence={evidence}"
    )

    if extra:
        message += " | " + extra

    print(message)

    with _alerts_lock:
        try:
            with open(ALERTS_FILE, "a", encoding="utf-8") as file:
                file.write(message + "\n")
        except Exception as e:
            print(f"[WARN] failed to write {ALERTS_FILE}: {e}")

    return timestamp


# ============================================================
# RISK SCORE
# ============================================================
# score = confidence*45 + min(persistence, 60)*0.5 + context_score*35
# risk  = min(int(score), 100)
#
# Design notes (documented per requirement):
#  - confidence in [0,1]: contributes up to 45 points. Detection
#    quality matters most, but alone cannot reach "high risk".
#  - persistence (raw frame/stability count) is capped at 60 BEFORE
#    weighting, then weighted by 0.5 -> contributes at most 30
#    points. This means persistence alone (confidence=0, context=0)
#    can never exceed 30/100 — satisfies "do not allow persistence
#    alone to trivially force risk to 100".
#  - context_score in [0,1] (association strength for littering, or
#    a fixed 1.0 for confirmed zone-entry events) contributes up to
#    35 points.
#  - Maximum possible raw score is 45+30+35=110, clipped to 100.

def calculate_risk(confidence, persistence, context_score=0.0):

    score = (
        confidence * 45
        + min(persistence, 60) * 0.5
        + context_score * 35
    )

    return min(int(score), 100)


# ============================================================
# EVIDENCE QUALITY
# ============================================================
# A lightweight, genuinely-computed (not fabricated) quality score
# for the single frame captured at verification time. Combines:
#   - clarity: Laplacian variance of the cropped detection region,
#     normalized against CLARITY_NORM (a blurry/motion-smeared crop
#     has low variance; a crisp one has high variance). This uses
#     only cv2, already a dependency — no extra libraries needed.
#   - confidence: the model's own detection confidence.
#   - context_score: the same context signal used in risk scoring
#     (association strength for littering, 1.0 for zone-entry
#     events).
#
# NOTE (honest limitation): this scores the ONE frame that triggered
# the event; it does not buffer and compare multiple candidate
# frames to pick the "best" one. True multi-frame evidence selection
# is not implemented — see "Known limitations" in the project docs.

CLARITY_NORM = 400.0


def compute_evidence_quality(frame, bbox, confidence, context_score=0.0):

    try:
        x1, y1, x2, y2 = [int(v) for v in bbox]
        h, w = frame.shape[:2]

        x1, x2 = max(0, min(x1, w - 1)), max(0, min(x2, w))
        y1, y2 = max(0, min(y1, h - 1)), max(0, min(y2, h))

        if x2 <= x1 or y2 <= y1:
            clarity_score = 0.0
        else:
            crop = frame[y1:y2, x1:x2]
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
            clarity_score = min(lap_var / CLARITY_NORM, 1.0)

    except Exception:
        clarity_score = 0.0

    quality = 0.4 * float(clarity_score) + 0.4 * float(confidence) + 0.2 * float(context_score)

    return round(float(min(max(quality, 0.0), 1.0)), 3)


# ============================================================
# GEOMETRY HELPERS
# ============================================================

def distance(point1, point2):
    return math.sqrt((point1[0] - point2[0]) ** 2 + (point1[1] - point2[1]) ** 2)


def point_to_bbox_distance(point, bbox):
    """Distance from a point to the NEAREST edge/corner of a bounding
    box (0 if the point is inside the box). This is used for
    person-garbage association instead of plain center-to-center
    distance.

    Why this matters: a person's bounding-box CENTER is roughly
    torso height. A dropped or held object is usually near waist/hand
    height, closer to the box's lower half — so on a tall person, the
    true object-to-person gap can be much smaller than the
    center-to-center distance suggests, causing missed associations
    even when the object is clearly right next to the person. Using
    distance-to-nearest-edge instead fixes that failure mode directly
    (better geometry), WITHOUT touching PERSON_GARBAGE_DISTANCE_RATIO
    or any other threshold — so this makes association more reliable
    without loosening what counts as "close"."""

    px, py = point
    x1, y1, x2, y2 = bbox

    nearest_x = min(max(px, x1), x2)
    nearest_y = min(max(py, y1), y2)

    return distance((px, py), (nearest_x, nearest_y))


def person_ground_point(bbox):
    """Approximate ground-contact point for a person: bottom-center
    of the bounding box, NOT the box center. A standing person's feet
    (not their torso/center) are what actually occupies ground-plane
    position, so this point is what gets tested against the
    perspective-aware restricted-area polygon."""

    x1, y1, x2, y2 = bbox
    return ((x1 + x2) // 2, y2)


def vehicle_ground_point(bbox):
    """Same ground-contact rationale as person_ground_point: a
    vehicle's footprint on the ground is best approximated by the
    bottom-center of its bounding box, not the box's visual center."""

    x1, y1, x2, y2 = bbox
    return ((x1 + x2) // 2, y2)


def point_in_zone(point, zone_polygon):
    """Point-in-polygon test using OpenCV. Returns True if `point`
    is inside or on the boundary of `zone_polygon`."""

    result = cv2.pointPolygonTest(
        zone_polygon,
        (float(point[0]), float(point[1])),
        False,
    )
    return result >= 0


def polygon_signed_distance(point, zone_polygon) -> float:
    """Signed Euclidean distance to polygon edge (>0 inside, 0 on edge, <0 outside)."""
    return float(cv2.pointPolygonTest(zone_polygon, (float(point[0]), float(point[1])), True))


def point_in_zone_with_hysteresis(
    point,
    zone_polygon,
    currently_inside: bool = False,
    hysteresis_px: float = ZONE_EXIT_HYSTERESIS_PX,
) -> bool:
    """Requires dist >= 0 to enter, and dist < -hysteresis_px to exit."""
    dist = polygon_signed_distance(point, zone_polygon)
    if currently_inside:
        return dist >= -abs(float(hysteresis_px))
    return dist >= 0.0


def bbox_iou(box_a, box_b) -> float:
    if not box_a or not box_b:
        return 0.0
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1, (bx2 - bx1) * (by2 - by1))
    return float(inter) / float(area_a + area_b - inter)


def _matches_spatial_record(rec: dict, bbox, ground_point) -> bool:
    if bbox and rec.get("bbox"):
        if bbox_iou(bbox, rec["bbox"]) >= SPATIAL_DEDUP_IOU:
            return True
    if ground_point and rec.get("ground_point") and bbox:
        diag = math.hypot(max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1]))
        if distance(ground_point, rec["ground_point"]) <= max(8.0, SPATIAL_DEDUP_GROUND_RATIO * diag):
            return True
    return False


def is_spatially_deduped(dedup_store: dict, category: str, bbox, ground_point, now_ts: float, track_id=None, visible=()) -> bool:
    """Returns True if an equivalent physical object in `category` was recently verified
    and remains active/overlapping (suppresses duplicate alerts on ID switch)."""
    records = dedup_store.get(category) or []
    kept = []
    matched = False
    for rec in records:
        age = now_ts - rec.get("last_seen_ts", rec.get("ts", now_ts))
        if age > SPATIAL_DEDUP_TTL_SECONDS:
            continue
        if not matched and (rec["track_id"] == track_id or rec["track_id"] not in visible) and _matches_spatial_record(rec, bbox, ground_point):
            if track_id is not None:
                rec["track_id"] = track_id
            rec["last_seen_ts"] = now_ts
            rec["bbox"] = bbox
            rec["ground_point"] = ground_point
            matched = True
        kept.append(rec)
    dedup_store[category] = kept
    return matched


def record_spatial_verified(dedup_store: dict, category: str, bbox, ground_point, track_id, now_ts: float) -> None:
    records = dedup_store.setdefault(category, [])
    records.append({
        "bbox": bbox,
        "ground_point": ground_point,
        "track_id": track_id,
        "ts": now_ts,
        "last_seen_ts": now_ts,
    })


def refresh_spatial_dedup(dedup_store: dict, category: str, inside_objects: list, now_ts: float, exit_grace_seconds: float) -> None:
    """Updates `last_seen_ts` for verified targets still present inside the zone and expires
    entries once the physical object has left for `exit_grace_seconds`."""
    records = dedup_store.get(category)
    if not records:
        return
    kept = []
    visible = {o.get("id") for o in inside_objects}
    claimed = {r["track_id"] for r in records if r["track_id"] in visible}
    for rec in records:
        still_present = False
        for obj in inside_objects:
            tid = obj.get("id")
            if tid != rec["track_id"] and (rec["track_id"] in visible or tid in claimed):
                continue
            if _matches_spatial_record(rec, obj.get("bbox"), obj.get("ground_point")):
                claimed.add(tid)
                rec["track_id"] = tid
                rec["last_seen_ts"] = now_ts
                rec["bbox"] = obj.get("bbox")
                rec["ground_point"] = obj.get("ground_point")
                still_present = True
                break
        absent_for = now_ts - rec.get("last_seen_ts", rec.get("ts", now_ts))
        ttl = min(SPATIAL_DEDUP_TTL_SECONDS, max(float(exit_grace_seconds), 1.0))
        if still_present or absent_for <= ttl:
            kept.append(rec)
        elif rec.get("incident_id"):
            incidents.complete(rec["incident_id"], rec["last_seen_ts"])
    dedup_store[category] = kept


def evict_stale_tracks(track_state: dict, now_ts: float, ttl_seconds: float = TRACK_EVICTION_TTL_SECONDS) -> int:
    """Removes unseen track entries older than `ttl_seconds` to bound memory."""
    removed = 0
    for tid, entry in list(track_state.items()):
        last_seen = entry.get("last_seen_ts")
        if last_seen is not None and (now_ts - float(last_seen)) > ttl_seconds:
            del track_state[tid]
            removed += 1
    return removed


# ============================================================
# GARBAGE TRACK STATE — LITTERING VERIFICATION STATE MACHINE
# ============================================================
# Ported from legacy/main1.py. A detected garbage object is NEVER by itself
# a verified violation. It must pass through:
#   STAGE 1  Association       (a person is near the garbage)
#   STAGE 2  Separation        (that person then moves away)
#   STAGE 3  Stability         (the garbage stops moving)
#   STAGE 4  Post-separation   (enough real time has passed since
#            persistence       separation, with stability holding)
#   STAGE 5  Final verification -> LITTERING VERIFIED
#
# Intermediate internal states (not shown as verified alerts):
#   ASSOCIATING / SEPARATION DETECTED / STABILIZING / VERIFYING

garbage_tracks = {}
_recent_verified_zones = {}
_static_litter_registry = {}


def create_garbage_track(track_id, center, confidence, tracks_dict=None, now_ts=None):

    now_t = float(now_ts) if now_ts is not None else time.time()
    store = garbage_tracks if tracks_dict is None else tracks_dict
    store[track_id] = {
        "center_history": deque(maxlen=30),
        "confidence_history": deque(maxlen=30),
        "association_frames": 0,
        "separation_frames": 0,
        "stationary_frames": 0,
        "person_near": False,
        "person_left": False,
        "associated_person": None,
        "first_seen": now_t,
        "last_seen_ts": now_t,
        "separation_time": None,
        "verified": False,
        "is_static_background": False,
        "last_event_time": 0,
        "last_center": center,
    }

    store[track_id]["center_history"].append(center)
    store[track_id]["confidence_history"].append(confidence)


def garbage_track_stage(state):
    """Returns a human-readable intermediate stage label for display
    purposes only. This label is informational — it is NEVER treated
    as a verified violation; only state["verified"] == True is."""

    if state.get("is_static_background"):
        return "STATIC BACKGROUND"
    if state["verified"]:
        return "VERIFIED"
    if state["separation_frames"] > 0 and state["stationary_frames"] >= MIN_STATIONARY_FRAMES:
        return "VERIFYING"
    if state["separation_frames"] > 0 and state["stationary_frames"] > 0:
        return "STABILIZING"
    if state["person_left"]:
        return "SEPARATION DETECTED"
    if state["association_frames"] > 0:
        return "ASSOCIATING"
    return "DETECTED"


def _update_static_litter_registry(static_registry: dict, garbage_center, person_near: bool, now_t: float) -> bool:
    """Marks stationary garbage present >= STATIC_LITTER_AGE_SECONDS without any prior
    person association as pre-existing static background trash."""
    spots = static_registry.setdefault("spots", [])
    matched_spot = None
    kept = []
    for sp in spots:
        if (now_t - sp["last_seen_ts"]) > TRACK_EVICTION_TTL_SECONDS:
            continue
        if matched_spot is None and distance(garbage_center, sp["center"]) <= STATIC_LITTER_RADIUS_PX:
            matched_spot = sp
            sp["last_seen_ts"] = now_t
            if person_near:
                sp["person_associated"] = True
        kept.append(sp)
    if matched_spot is None:
        matched_spot = {
            "center": garbage_center,
            "first_seen_ts": now_t,
            "last_seen_ts": now_t,
            "person_associated": bool(person_near),
        }
        kept.append(matched_spot)
    static_registry["spots"] = kept
    if matched_spot["person_associated"]:
        return False
    return (now_t - matched_spot["first_seen_ts"]) >= STATIC_LITTER_AGE_SECONDS


def process_garbage_relation(track_id, garbage_center, garbage_confidence, persons, frame_width, tracks_dict=None, now_ts=None, static_registry=None):
    """Updates one garbage track's state machine for the current
    frame. Returns the track's state dict (verified flag, frame
    counters, etc.) for the caller to act on."""

    now_t = float(now_ts) if now_ts is not None else time.time()
    store = garbage_tracks if tracks_dict is None else tracks_dict
    if track_id not in store:
        create_garbage_track(track_id, garbage_center, garbage_confidence, tracks_dict=store, now_ts=now_t)

    state = store[track_id]
    state["last_seen_ts"] = now_t
    state["center_history"].append(garbage_center)
    state["confidence_history"].append(garbage_confidence)

    closest_person = None
    closest_distance = float("inf")

    for person in persons:
        if "bbox" in person:
            d = point_to_bbox_distance(garbage_center, person["bbox"])
        else:
            d = distance(garbage_center, person["center"])
        if d < closest_distance:
            closest_distance = d
            closest_person = person

    association_distance = frame_width * PERSON_GARBAGE_DISTANCE_RATIO
    separation_distance = frame_width * SEPARATION_DISTANCE_RATIO

    # Check static-background registry before advancing association/separation
    stat_reg = _static_litter_registry if static_registry is None else static_registry
    currently_near = (closest_person is not None and closest_distance <= association_distance)
    if not state["person_near"] and _update_static_litter_registry(stat_reg, garbage_center, currently_near, now_t):
        state["is_static_background"] = True
        state["littering_verified_this_frame"] = False
        return state

    # -------------------- STAGE 1: ASSOCIATION --------------------

    if currently_near:
        state["association_frames"] += 1
        state["person_near"] = True
        state["associated_person"] = closest_person["id"]
        # Reset separation cleanly if person returns to hold/pick up object
        state["separation_frames"] = 0
        state["person_left"] = False
        state["separation_time"] = None
    elif state["person_near"]:
        if closest_person is None or closest_distance >= separation_distance:
            state["separation_frames"] += 1
            state["person_left"] = True
            if state["separation_time"] is None:
                state["separation_time"] = now_t
        else:
            # Deadband (0.18*W < d < 0.25*W): require consecutive clean separation
            state["separation_frames"] = 0
            state["person_left"] = False
            state["separation_time"] = None

    # -------------------- STAGE 3: STABILITY --------------------

    last_center = state["last_center"]
    movement = distance(garbage_center, last_center)

    if movement <= STATIONARY_MOVEMENT_PIXELS:
        state["stationary_frames"] += 1
    else:
        state["stationary_frames"] = 0

    state["last_center"] = garbage_center

    # -------------------- STAGE 4/5: FINAL VERIFICATION --------------------

    if (
        not state.get("is_static_background")
        and state["association_frames"] >= MIN_ASSOCIATION_FRAMES
        and state["separation_frames"] >= MIN_SEPARATION_FRAMES
        and state["stationary_frames"] >= MIN_STATIONARY_FRAMES
        and state["separation_time"] is not None
        and (now_t - state["separation_time"]) >= MIN_GARBAGE_PERSISTENCE
    ):
        state["littering_verified_this_frame"] = not state["verified"]
        state["verified"] = True
    else:
        state["littering_verified_this_frame"] = False

    return state


# ============================================================
# TRESPASS / NO-PARKING PER-TRACK ZONE STATE
# ============================================================
# Unlike a single global frame counter (which would conflate
# unrelated people/vehicles passing through at different times),
# each tracked person/vehicle ID gets its own persistence counter.
# This also enables the required reset-on-exit behavior: leaving the
# polygon resets frames_inside, so a person who steps out and back in
# starts a fresh verification window rather than picking up where a
# much earlier, unrelated visit left off.

trespass_tracks = {}
nopark_tracks = {}


def update_zone_track(
    track_state,
    track_id,
    inside,
    confidence,
    evidence_cooldown_ok,
    reference_point=None,
    require_stationary=False,
    now_ts=None,
    dwell_seconds=None,
    grace_seconds=None,
    bbox=None,
):
    """Advances one tracked object's zone-persistence state machine
    for the current frame. Returns (verified_now, entry) where
    verified_now is True only on the single frame verification is
    first reached for this continuous stay (duplicate-prevention).

    Supports monotonic `now_ts` + time-based `dwell_seconds`/`grace_seconds`
    alongside frame-count defaults, and scales stationary tolerance by `bbox` diagonal.
    """
    now_t = float(now_ts) if now_ts is not None else time.time()
    if track_id not in track_state:
        track_state[track_id] = {
            "frames_inside": 0,
            "missed_frames": 0,
            "verified": False,
            "confidence_history": deque(maxlen=30),
            "position_history": deque(maxlen=30),
            "stationary_frames": 0,
            "last_movement": None,
            "last_event_time": 0,
            "first_inside_ts": None,
            "stationary_since_ts": None,
            "first_outside_ts": None,
            "last_seen_ts": now_t,
        }

    entry = track_state[track_id]
    unresolved_jump = False
    if require_stationary and now_ts is not None:
        gap = now_t - entry["last_seen_ts"]
        if gap < 0 or gap > float(grace_seconds if grace_seconds is not None else 3):
            entry.update(stationary_since_ts=None, stationary_frames=0, first_inside_ts=None,
                         frames_inside=0, verified=False)
            entry["position_history"].clear()
        elif not inside:
            entry.update(stationary_since_ts=None, stationary_frames=0)
        if entry["stationary_since_ts"] is None:
            entry.pop("jump_ts", None)
    entry["last_seen_ts"] = now_t

    if inside:
        entry["frames_inside"] += 1
        entry["missed_frames"] = 0
        entry["first_outside_ts"] = None
        if entry["first_inside_ts"] is None:
            entry["first_inside_ts"] = now_t
        entry["confidence_history"].append(confidence)

        if reference_point is not None:
            entry["position_history"].append(reference_point)
            if len(entry["position_history"]) > 1:
                entry["last_movement"] = distance(
                    reference_point, entry["position_history"][-2]
                )

            recent_positions = list(entry["position_history"])[-STATIONARY_WINDOW_FRAMES:]
            recent_array = np.array(recent_positions, dtype=np.float32)
            anchor = (
                recent_array.min(axis=0) + recent_array.max(axis=0)
            ) / 2.0
            envelope_radius = max(
                distance(tuple(position), tuple(anchor))
                for position in recent_positions
            )
            if bbox is not None:
                diag = math.hypot(max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1]))
                tol_px = max(8.0, min(35.0, 0.08 * diag))
            else:
                tol_px = float(STATIONARY_MOVEMENT_PIXELS)

            if require_stationary and now_ts is not None:
                # Anchor over the full stop. A rolling frame window lets a
                # vehicle creep through the zone at high sampling rates.
                radius = max(3., min(12., .018 * diag)) if bbox is not None else tol_px
                reset_stop = entry["stationary_since_ts"] is None
                if not reset_stop:
                    shift = distance(reference_point, entry["stop_anchor"])
                    jump = entry.get("jump_ts")
                    # A boundary exit always resets above. Only defer a modest
                    # in-zone displacement with a prompt return to the fixed
                    # anchor. Never confirm a stop while a jump is outstanding.
                    if jump is not None and now_t-jump > .20:
                        reset_stop = True
                    elif shift > radius:
                        if PARKING_JITTER and shift <= 2*radius:
                            entry.setdefault("jump_ts", now_t)
                            unresolved_jump = True
                        else:
                            reset_stop = True
                if not unresolved_jump:
                    entry.pop("jump_ts", None)
                if reset_stop:
                    entry["stop_anchor"] = tuple(reference_point)
                    entry["stationary_since_ts"] = now_t
                    entry["stationary_frames"] = 0
                if not unresolved_jump:
                    entry["stationary_frames"] += 1
            elif envelope_radius <= tol_px:
                entry["stationary_frames"] += 1
                if entry["stationary_since_ts"] is None:
                    entry["stationary_since_ts"] = now_t
            else:
                entry["stationary_frames"] = 0
                entry["stationary_since_ts"] = None
    else:
        should_reset = True
        if now_ts is not None and grace_seconds is not None and entry["frames_inside"] > 0:
            if entry["first_outside_ts"] is None:
                entry["first_outside_ts"] = now_t
            if (now_t - entry["first_outside_ts"]) < float(grace_seconds):
                should_reset = False

        if should_reset:
            entry["frames_inside"] = 0
            entry["verified"] = False
            entry["stationary_frames"] = 0
            entry["last_movement"] = None
            entry["first_inside_ts"] = None
            entry["stationary_since_ts"] = None
            entry["first_outside_ts"] = None
            entry["position_history"].clear()

    verified_now = False

    if now_ts is not None and dwell_seconds is not None:
        dwell_elapsed = (now_t - entry["first_inside_ts"]) if entry["first_inside_ts"] is not None else 0.0
        dwell_ok = dwell_elapsed >= float(dwell_seconds) and entry["frames_inside"] >= 3
        if not require_stationary:
            stationary_ok = True
        else:
            st_elapsed = (now_t - entry["stationary_since_ts"]) if entry["stationary_since_ts"] is not None else 0.0
            stationary_ok = (not unresolved_jump and st_elapsed >= float(dwell_seconds)
                             and entry["stationary_frames"] >= 3)
    else:
        dwell_ok = entry["frames_inside"] >= VERIFY_FRAMES
        stationary_ok = (
            not require_stationary
            or entry["stationary_frames"] >= MIN_STATIONARY_FRAMES
        )

    if (
        dwell_ok
        and stationary_ok
        and not entry["verified"]
    ):
        entry["verified"] = True
        verified_now = True

    return verified_now, entry


def decay_missing_tracks(track_state, seen_ids, now_ts=None, grace_seconds=None):
    """Called once per frame with the set of track IDs actually
    detected this frame. Any tracked object absent this frame is
    given a short grace period before its zone-persistence state is reset."""

    for track_id, entry in list(track_state.items()):
        if track_id in seen_ids:
            continue

        entry["missed_frames"] += 1

        if now_ts is not None and grace_seconds is not None:
            last_seen = entry.get("last_seen_ts", now_ts)
            expired = (float(now_ts) - float(last_seen)) > float(grace_seconds)
        else:
            expired = entry["missed_frames"] > TRACK_GRACE_FRAMES

        if expired:
            entry["frames_inside"] = 0
            entry["verified"] = False
            entry["stationary_frames"] = 0
            entry["last_movement"] = None
            entry["first_inside_ts"] = None
            entry["stationary_since_ts"] = None
            entry["first_outside_ts"] = None
            entry["position_history"].clear()


def log_nopark_debug(vehicle, inside, entry, verified_now, reason=None):
    if not NOPARK_DEBUG:
        return

    if reason is None:
        if not inside:
            reason = "footpoint_outside_zone"
        elif entry["frames_inside"] < VERIFY_FRAMES:
            reason = "dwell_not_reached"
        elif entry["stationary_frames"] < MIN_STATIONARY_FRAMES:
            reason = "stationary_threshold_not_reached"
        elif not verified_now:
            reason = "already_verified"
        else:
            reason = "verified"

    print(
        "[NOPARK] "
        f"track_id={vehicle['id']} source={vehicle.get('track_source', 'unknown')} "
        f"class={vehicle['label']} "
        f"confidence={vehicle['confidence']:.3f} bbox={vehicle['bbox']} "
        f"footpoint={vehicle['ground_point']} inside={inside} "
        f"movement={entry.get('last_movement')} "
        f"stationary_frames={entry['stationary_frames']}/"
        f"{MIN_STATIONARY_FRAMES} "
        f"dwell_frames={entry['frames_inside']}/{VERIFY_FRAMES} "
        f"verified={entry['verified']} verified_now={verified_now} "
        f"reason={reason}"
    )


# ============================================================
# MODEL LOADING (guarded — must not crash the Flask process)
# ============================================================

garbage_model = None
coco_model = None
models_loaded = False
model_load_error = None
INFERENCE_BACKEND = os.environ.get("CIVICGUARD_INFERENCE_BACKEND", "auto").strip().lower()


def load_yolo_model(pt_path: str, openvino_dir: str = None):
    """Loads a YOLO model using the configured inference backend.
    Benchmarks on i5-12450H CPU (torch 2.14.1+cpu vs openvino 2026.5.0)
    show PyTorch `.pt` (~88ms combined) outperforms OpenVINO LATENCY (~410ms),
    so `auto` prefers `.pt` while honoring `CIVICGUARD_INFERENCE_BACKEND=openvino`
    with automatic `.pt` fallback."""
    if YOLO is None:
        raise RuntimeError(_ULTRALYTICS_IMPORT_ERROR or "ultralytics unavailable")
    if INFERENCE_BACKEND == "openvino" and openvino_dir and os.path.isdir(openvino_dir):
        try:
            return YOLO(openvino_dir, task="detect")
        except Exception as exc:
            print(f"[WARN] OpenVINO load failed for {openvino_dir}, falling back to {pt_path}: {exc}")
    return YOLO(pt_path)


if YOLO is None:
    model_load_error = f"ultralytics import failed: {_ULTRALYTICS_IMPORT_ERROR}"
    print(f"[WARN] {model_load_error}. Detection will be unavailable "
          f"until this is resolved (install ultralytics).")
else:
    try:
        print("Loading garbage detection model...")
        garbage_model = actor_profiles.load_waste(load_yolo_model)

        coco_model = actor_profiles.load(load_yolo_model)
        print("Loaded", actor_profiles.info(coco_model)["label"])

        models_loaded = True
        print("Models loaded successfully.")

    except Exception as e:
        model_load_error = str(e)
        garbage_model = None
        coco_model = None
        models_loaded = False
        print(f"[WARN] Model loading failed: {model_load_error}. "
              f"The dashboard will still run; Live Monitoring / "
              f"detection will be unavailable until model files are "
              f"present at the expected paths.")


# ============================================================
# CAMERA / RUNTIME STATE
# ============================================================

camera_running = False
cap = None                  # kept as alias; points to video_source_obj._cap
_camera_lock = threading.Lock()

# --- Video Source abstraction state ---
video_source_obj = None                 # VideoSource instance or None
current_source_type  = SOURCE_WEBCAM   # "webcam" | "file" | "stream"
current_source_label = "Webcam"        # human-readable name for UI
_direct_zone_id = "default"
current_source_url   = ""              # URL or path (empty for webcam 0)
_live_processing_thread = None
_live_processing_stop = threading.Event()
_live_frame_event = threading.Event()
_live_frame_lock = threading.Lock()
_live_input_frame = None
_live_output_frame = None
_latest_camera_frame = None

last_alert = "No Active Alerts"
# Active events are session-scoped; persisted history remains available
# in the archive but must not populate the live monitoring panel.
active_event = None

last_garbage_save = 0
last_trespass_save = 0
last_nopark_save = 0


disposal = DisposalService(os.path.join(LOGS_DIR, "disposal.sqlite3"))
general_settings = disposal_settings("original") if disposal.cfg["profile"] == "academic_demo" else None
load_zones_config()
_direct_disposal = {}


def _reset_tracking_state():
    """Clears all per-track state. Called on /start so each camera
    session begins with a clean verification state rather than
    carrying over stale associations/counters from a previous run."""

    global last_garbage_save, last_trespass_save, last_nopark_save

    incidents.finish(_direct_disposal)
    _direct_disposal["disposal_epoch"] = _direct_disposal.get("disposal_epoch", 0) + 1
    _direct_disposal.pop("disposal_stream", None)
    garbage_tracks.clear()
    trespass_tracks.clear()
    nopark_tracks.clear()
    _recent_verified_zones.clear()
    _static_litter_registry.clear()
    last_garbage_save = 0
    last_trespass_save = 0
    last_nopark_save = 0


def _live_processing_loop():
    """Processes only the newest pending stream frame while updating cached overlays."""
    global _live_input_frame, _live_output_frame

    stream_t0 = time.monotonic()
    live_overlay_ctx = {
        "camera_id": _direct_zone_id, "camera_name": current_source_label,
        "garbage_tracks": garbage_tracks,
        "trespass_tracks": trespass_tracks,
        "nopark_tracks": nopark_tracks,
        "use_global_models": True,
        "last_garbage_save": last_garbage_save,
        "last_trespass_save": last_trespass_save,
        "last_nopark_save": last_nopark_save,
        "latest_overlays": None,
    }
    while not _live_processing_stop.is_set():
        if not _live_frame_event.wait(0.5):
            continue

        with _live_frame_lock:
            pending = _live_input_frame
            _live_input_frame = None
            _live_frame_event.clear()

        if pending is None:
            continue

        try:
            frame, captured, generation = pending
            if generation != live_overlay_ctx.get("disposal_epoch", generation):
                for key in ("garbage_tracks", "trespass_tracks", "nopark_tracks"):
                    live_overlay_ctx[key].clear()
                live_overlay_ctx["recent_verified"] = {}
                live_overlay_ctx["static_litter"] = {}
            live_overlay_ctx["disposal_capture"] = captured
            live_overlay_ctx["disposal_epoch"] = generation
            live_overlay_ctx["disposal_source"] = SOURCE_STREAM
            processed = process_frame(frame, ctx=live_overlay_ctx, video_ts_sec=captured - stream_t0)
        except Exception as e:
            print(f"[WARN] live frame processing error: {e}")
            processed = frame

        with _live_frame_lock:
            _live_output_frame = live_overlay_ctx.get("latest_overlays") or processed
    incidents.finish(live_overlay_ctx)


def _start_live_processing():
    """Starts the single stream-only detection worker."""
    global _live_processing_thread, _live_input_frame, _live_output_frame

    _live_processing_stop.clear()
    _live_frame_event.clear()
    with _live_frame_lock:
        _live_input_frame = None
        _live_output_frame = None
    _live_processing_thread = threading.Thread(
        target=_live_processing_loop,
        name="live-frame-processing",
        daemon=True,
    )
    _live_processing_thread.start()


def _stop_live_processing():
    """Stops the stream-only detection worker and clears its frames."""
    global _live_processing_thread, _live_input_frame, _live_output_frame

    _live_processing_stop.set()
    _live_frame_event.set()
    if _live_processing_thread is not None:
        _live_processing_thread.join()
        _live_processing_thread = None
    with _live_frame_lock:
        _live_input_frame = None
        _live_output_frame = None
    _live_frame_event.clear()


def _submit_live_frame(frame):
    """Replaces any pending stream frame instead of queueing a backlog."""
    global _live_input_frame

    with _live_frame_lock:
        _live_input_frame = (frame, getattr(video_source_obj, "capture_time", None) or time.monotonic(),
                             getattr(video_source_obj, "connection_generation", 0))
        _live_frame_event.set()


def _latest_live_output():
    with _live_frame_lock:
        return _live_output_frame


# ============================================================
# CAMERAS CONFIG LOADER
# ============================================================

def load_cameras_config():
    """Loads config/cameras.json for the public stream presets list."""
    try:
        if os.path.exists(CAMERAS_CONFIG_FILE):
            with open(CAMERAS_CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        print(f"[WARN] Could not load {CAMERAS_CONFIG_FILE}: {e}")
    return {"demo_streams": [], "default_fps_cap": 10,
            "default_reconnect_interval": 5, "default_max_reconnects": 20}


# ============================================================
# DETECTION HELPERS
# ============================================================

def run_garbage_detection(frame, model=None):
    """Runs the custom garbage model with ByteTrack. Returns a list
    of dicts: {id, bbox, center, confidence}. Falls back to a
    synthetic ID (position-derived) only if tracking briefly fails to
    assign one, matching legacy/main1.py's fallback behavior."""

    detections = []
    active_model = model if model is not None else garbage_model

    if active_model is None:
        return detections

    results = active_model.track(
        frame,
        conf=GARBAGE_CONFIDENCE,
        persist=True,
        tracker="bytetrack.yaml",
        verbose=False,
    )

    for result in results:
        boxes = result.boxes
        if boxes is None:
            continue

        for box in boxes:
            confidence = float(box.conf[0])
            if confidence < GARBAGE_CONFIDENCE:
                continue

            x1, y1, x2, y2 = map(int, box.xyxy[0])
            center = ((x1 + x2) // 2, (y1 + y2) // 2)

            if box.id is not None:
                track_id = int(box.id[0])
            else:
                track_id = center[0] * 10000 + center[1]

            detections.append({
                "id": track_id,
                "bbox": (x1, y1, x2, y2),
                "center": center,
                "confidence": confidence,
            })

    return detections


def run_person_vehicle_detection(frame, model=None, *, imgsz=None):
    """Runs the COCO model with ByteTrack for persons and vehicles.
    Applies the coarse call-level threshold (min of the two
    thresholds) and then re-filters each detection against its own
    class-specific threshold — this is the fix for the legacy/main1.py issue
    where VEHICLE_CONFIDENCE was defined but never actually applied.

    Returns (persons, vehicles), each a list of dicts:
    {id, bbox, center, ground_point, confidence, label}."""

    persons, vehicles = [], []
    active_model = model if model is not None else coco_model

    if active_model is None:
        return persons, vehicles

    results = active_model.track(
        frame,
        conf=actor_profiles.association_floor(active_model, imgsz, _COCO_CALL_CONFIDENCE),
        **({"imgsz": imgsz} if imgsz else {}),
        **({"device": disposal.cfg["device"]} if disposal.mode in ("review","shadow") else {}),
        persist=True,
        tracker="bytetrack.yaml",
        verbose=False,
    )

    for result in results:
        boxes = result.boxes
        if boxes is None:
            continue

        for box in boxes:
            cls = int(box.cls[0])
            label = active_model.names[cls]
            confidence = float(box.conf[0])

            x1, y1, x2, y2 = map(int, box.xyxy[0])
            bbox = (x1, y1, x2, y2)
            center = ((x1 + x2) // 2, (y1 + y2) // 2)

            track_id = int(box.id[0]) if box.id is not None else None

            if label == "person":
                if confidence < PERSON_CONFIDENCE:
                    continue
                persons.append({
                    "tracked": track_id is not None,
                    "id": track_id if track_id is not None else center[0] * 10000 + center[1],
                    "bbox": bbox,
                    "center": center,
                    "ground_point": person_ground_point(bbox),
                    "confidence": confidence,
                    "label": label,
                })

            elif label in VEHICLE_LABELS:
                if NOPARK_DEBUG:
                    print(
                        "[NOPARK] detection "
                        f"track_id={track_id} class={label} "
                        f"confidence={confidence:.3f} bbox={bbox}"
                    )
                if confidence < VEHICLE_CONFIDENCE:
                    if NOPARK_DEBUG:
                        print(
                            "[NOPARK] rejected reason=vehicle_confidence_below_threshold "
                            f"required={VEHICLE_CONFIDENCE:.3f}"
                        )
                    continue
                vehicles.append({
                    "tracked": track_id is not None,
                    "id": track_id if track_id is not None else center[0] * 10000 + center[1],
                    "track_source": "bytetrack" if track_id is not None else "fallback_position",
                    "bbox": bbox,
                    "center": center,
                    "ground_point": vehicle_ground_point(bbox),
                    "confidence": confidence,
                    "label": label,
                })

    return persons, vehicles


# ============================================================
# EVIDENCE SAVING
# ============================================================

def save_evidence(category, frame, camera_id=None):
    """Saves the current frame to evidence/<category>/ with a
    microsecond-precision timestamped filename (plus optional camera tag
    so concurrent AI cameras never collide)."""

    ts_part = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    cam_slug = re.sub(r"[^a-z0-9_-]", "", str(camera_id or "").lower())[:16]
    filename = f"{ts_part}_{cam_slug}.jpg" if cam_slug else f"{ts_part}.jpg"
    cat_dir = os.path.join(EVIDENCE_DIR, category)
    with _evidence_lock:
        full_path = os.path.join(cat_dir, filename)
        if os.path.exists(full_path):
            filename = f"{ts_part}_{cam_slug}_{int(time.perf_counter_ns() % 10000)}.jpg" if cam_slug else f"{ts_part}_{int(time.perf_counter_ns() % 10000)}.jpg"
            full_path = os.path.join(cat_dir, filename)
        rel_path = f"{_EVIDENCE_REF}/{category}/{filename}".replace("\\", "/")

        try:
            raw = media.jpeg(frame)
            media.decode(raw)
            media.publish(media.safe(EVIDENCE_DIR, os.path.join(category,filename)), raw)
            return rel_path
        except Exception as e:
            print(f"[WARN] failed to save evidence to {full_path}: {e}")
            return None


# ============================================================
# VERIFIED-EVENT CREATION (the ONLY path that creates a user alert)
# ============================================================
# YOLO detection alone never reaches this function. Only a state
# machine transition into "verified" (littering) or a per-track zone
# counter crossing VERIFY_FRAMES for the first time in a continuous
# stay (trespassing / no-parking) calls this.

def create_verified_event(violation, category, confidence, risk, frame, bbox,
                           persistence, association=None, evidence_dir=None,
                           camera_id=None, camera_name=None, track_id=None, zone_id=None, capture=None):

    global last_alert, active_event

    evidence_quality = compute_evidence_quality(
        frame, bbox, confidence, association if association is not None else 1.0
    )

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if capture is None:
        # Compatibility callers supply a single, potentially overlaid frame.
        ctx = {}
        state = incidents.begin(ctx, camera_id or "direct", camera_name, 0., frame, None)
        incidents.observe(state, frame, [])
        meta = dict(start=0., confirm=0., verification="Verified callback, overlay only",
                    overlay_only=True)
    else:
        state, meta = capture
    meta.update(category=category, timestamp=timestamp, subtype=violation.lower(),
                track_id=track_id, zone_id=zone_id, confidence=float(confidence),
                score_type="mean detector confidence", bbox=list(bbox) if bbox else None,
                observations=int(persistence), association=association, heuristic_risk=int(risk))
    automatic = (state["scope"] == "demo" and state["source_type"] == "file"
                 and category in ("trespassing","noparking") and meta.get("tracked")
                 and zone_id in meta.get("zone_ids", []) and meta.get("required_seconds")
                 and meta["confirm"] - meta["start"] >= meta["required_seconds"]
                 and (category != "noparking" or bool(meta.get("stationary"))))
    if automatic:
        meta.update(publication="ai_demo", mode="ai_detected", demo_file_key=state.get("demo_file_key"))
    uid = incidents.key(state, category, meta["confirm"], meta["bbox"], automatic=bool(automatic))
    identity = dict(incident_id=uid, scope=state["scope"], session=state["session"])
    if not incidents.enqueue(state, uid, meta):
        return dict(identity, category=category, duplicate=True)
    if automatic:
        # The dossier is the single publication record. Do not also emit
        # an operational alert, legacy snapshot or manual disposition.
        return dict(identity, category=category, publication="ai_demo", session=incidents.demo_session(state))
    if capture is None:
        incidents.finish(ctx)
    evidence_path = save_evidence(evidence_dir or category, frame, camera_id=camera_id)

    extra_parts = []
    if camera_id:
        extra_parts.append(f"camera={camera_id}")
    if track_id is not None:
        extra_parts.append(f"track_id={track_id}")
    if association is not None:
        extra_parts.append(f"association={association:.2f}")
    extra_parts.append(f"persistence={persistence}")
    extra = " | ".join(extra_parts)

    try:
        log_alert(violation, confidence, risk, evidence_path or "unavailable", extra=extra)
    except OSError as exc:
        print("[alerts] write failed", uid, type(exc).__name__)

    event_payload = {
        **identity, "timestamp": timestamp,
        "violation": violation,
        "category": category,
        "confidence": round(float(confidence), 3),
        "risk": int(risk),
        "persistence": int(persistence),
        "evidence_quality": evidence_quality,
        "evidence": evidence_path,
    }

    if zone_id:
        event_payload["zone_id"] = zone_id
    if association is not None:
        event_payload["association"] = round(float(association), 3)
    if camera_id:
        event_payload["camera_id"] = str(camera_id)
    if camera_name:
        event_payload["camera_name"] = str(camera_name)
    if track_id is not None:
        try:
            event_payload["track_id"] = int(track_id)
        except (TypeError, ValueError):
            pass

    try:
        saved_event = save_history(event_payload)
    except OSError as exc:
        print("[history] projection failed", uid, type(exc).__name__)
        incidents.defer_history(uid,event_payload)
        return event_payload

    last_alert = f"{violation} VERIFIED" + (f" ({camera_name})" if camera_name else "")
    active_event = saved_event

    if camera_id and "camera_manager" in globals() and camera_manager is not None:
        try:
            camera_manager.record_event_on_camera(camera_id, saved_event)
        except Exception:
            pass

    return saved_event


# ============================================================
# PER-FRAME PROCESSING PIPELINE
# ============================================================
# Factored out of generate_frames() so it can also be exercised
# directly in tests (see test_pipeline.py) by feeding synthetic
# frames/detections without needing a live camera or real model
# weights.

def _demo_patch(frame, box):
    """Keep only a small torso patch for display alignment during a verified alert."""
    x,y,r,b = map(int,box)
    left,top = max(0,x+(r-x)//5),max(0,y+(b-y)//8)
    crop = frame[top:y+(b-y)//2,left:r-(r-x)//5]
    if min(crop.shape[:2]) < 12:
        return None
    return left,top,cv2.cvtColor(crop[::3,::3],cv2.COLOR_BGR2GRAY)


def _demo_display(frame, alert):
    # Match only within the immediate neighborhood of the verified camera track.
    # The display frame can be newer than inference. Never update tracker/evidence.
    patch = alert.get("patch")
    if patch is None or tuple(alert["size"]) != frame.shape[1::-1]:
        return alert
    left,top,template = patch
    x,y,r,b = alert["actor_bbox"]
    margin = int((b-y)*.60)
    u,v = max(0,left-margin),max(0,top-margin)
    roi = frame[v:top+template.shape[0]*3+margin:3,u:left+template.shape[1]*3+margin:3]
    if any(s<t for s,t in zip(roi.shape,template.shape)) or template.std() < 5:
        return dict(alert,actor_bbox=None)
    result = cv2.matchTemplate(cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY),template,cv2.TM_CCOEFF_NORMED)
    _,score,_,(cx,cy) = cv2.minMaxLoc(result)
    dx,dy = u+cx*3-left,v+cy*3-top
    return dict(alert,actor_bbox=(x+dx,y+dy,r+dx,b+dy) if score >= .6 else None)


def render_cached_overlays(frame, ctx=None, t_zone_override=None, n_zone_override=None):
    """Draws the most recent zones, AI bounding boxes, and verification labels onto
    a live display frame without blocking on synchronous YOLO inference."""
    if frame is None:
        return frame

    overlay = ctx.get("latest_overlays") if isinstance(ctx, dict) else None
    fh, fw = frame.shape[:2]

    # Cached boxes may belong to a previous revision. Always use current geometry.
    cid = (ctx or {}).get("camera_id") or (overlay or {}).get("camera_id")
    zones = get_zones_for_camera(cid, fw, fh)
    alert = (overlay or {}).get("demo_alert")
    if alert:
        alert = _demo_display(frame,alert)
    zone_model.draw(frame, zones["regions"])
    if overlay and overlay.get("zone_revision", zones["revision"]) != zones["revision"]:
        return frame

    if not overlay:
        return frame

    ow, oh = overlay.get("frame_size") or (fw, fh)
    sx = float(fw) / float(max(1, ow))
    sy = float(fh) / float(max(1, oh))

    for p in overlay.get("persons", ()):
        if alert and p["bbox"] == overlay["demo_alert"]["actor_bbox"]:
            continue
        x1, y1, x2, y2 = p["bbox"]
        bx1, by1, bx2, by2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), (0,0,255) if p.get("verified") else (0, 255, 0), 2)
        gx, gy = p["ground_point"]
        cv2.circle(frame, (int(gx * sx), int(gy * sy)), 4, (0, 255, 0), -1)
        if p.get("inside_label"):
            cv2.putText(frame, p["inside_label"], (bx1, max(16, by1 - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)

    for v in overlay.get("vehicles", ()):
        x1, y1, x2, y2 = v["bbox"]
        bx1, by1, bx2, by2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), (0,0,255) if v.get("verified") else (255, 255, 0), 2)
        gx, gy = v["ground_point"]
        cv2.circle(frame, (int(gx * sx), int(gy * sy)), 4, (255, 255, 0), -1)
        if v.get("inside_label"):
            cv2.putText(frame, v["inside_label"], (bx1, max(16, by1 - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2)

    for g in overlay.get("garbage", ()):
        if alert and alert.get("bbox") and tuple(map(int,alert["bbox"])) == g["bbox"]:
            continue
        x1, y1, x2, y2 = g["bbox"]
        bx1, by1, bx2, by2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)
        cv2.rectangle(frame, (bx1, by1), (bx2, by2), (0, 255, 255), 2)
        cv2.putText(frame, g["conf_label"], (bx1, by2 + 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
        cv2.putText(frame, g["stage_label"], (bx1, max(16, by1 - 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)

    for banner_txt, pos, col in overlay.get("banners", ()):
        cv2.putText(frame, banner_txt, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.9, col, 3)

    if alert:
        media.draw_demo_alert(frame,alert)
    return frame


def process_frame(frame, ctx=None, video_ts_sec=None):
    cid = (ctx or {}).get("camera_id") or (_direct_zone_id if camera_running else "default")
    with _frame_lock(cid), ExitStack() as frame_scope:
        return _process_frame(frame, ctx, video_ts_sec, cid, frame_scope)


def _process_frame(frame, ctx, video_ts_sec, source_id, frame_scope):
    """Runs detection + verification for one frame, draws overlays,
    and creates verified events as appropriate. When `ctx` is supplied,
    uses per-camera isolated tracks, zones, models, and cooldowns."""

    global last_garbage_save, last_trespass_save, last_nopark_save

    clean_frame = frame
    frame = frame.copy()
    frame_height, frame_width = frame.shape[:2]
    wall_now = time.time()

    if ctx is not None:
        g_tracks = ctx["garbage_tracks"]
        t_tracks = ctx["trespass_tracks"]
        n_tracks = ctx["nopark_tracks"]
        zones_dict = ctx.get("zones")
        if not zones_dict or "revision" in zones_dict:
            zones_dict = get_zones_for_camera(source_id, frame_width, frame_height)
        g_model = ctx.get("garbage_model")
        c_model = ctx.get("coco_model")
        cam_id = ctx.get("camera_id")
        cam_name = ctx.get("camera_name")
        l_g_save = float(ctx.get("last_garbage_save", 0.0) or 0.0)
        l_t_save = float(ctx.get("last_trespass_save", 0.0) or 0.0)
        l_n_save = float(ctx.get("last_nopark_save", 0.0) or 0.0)
        dedup_store = ctx.setdefault("recent_verified", {})
        static_reg = ctx.setdefault("static_litter", {})
        ts_arg = video_ts_sec if video_ts_sec is not None else ctx.get("video_ts_sec")
        if ctx.get("use_global_models") and g_model is None:
            g_model = garbage_model
        if ctx.get("use_global_models") and c_model is None:
            c_model = coco_model
        has_models = (g_model is not None or c_model is not None)
    else:
        g_tracks = garbage_tracks
        t_tracks = trespass_tracks
        n_tracks = nopark_tracks
        zones_dict = get_zones_for_camera(source_id, frame_width, frame_height)
        g_model = garbage_model
        c_model = coco_model
        cam_id = source_id if source_id != "default" else None
        cam_name = current_source_label if cam_id else None
        l_g_save = float(last_garbage_save or 0.0)
        l_t_save = float(last_trespass_save or 0.0)
        l_n_save = float(last_nopark_save or 0.0)
        dedup_store = _recent_verified_zones
        static_reg = _static_litter_registry
        ts_arg = video_ts_sec
        has_models = models_loaded

    use_time_dwell = (ts_arg is not None)
    now_t = float(ts_arg) if use_time_dwell else wall_now

    # Legacy replay callers may inject a single pixel polygon per category.
    regions = zones_dict.get("regions")
    if regions is None:
        regions = [dict(id=key, type=kind, polygon=zones_dict[key], visible=True,
                        name=zone_model.KINDS[kind][0], color=zone_model.KINDS[kind][1])
                   for key, kind in zone_model.LEGACY.items() if zones_dict.get(key) is not None]
    zone_model.draw(frame, regions)
    # Only the inference worker mutates dwell state. Preserve unchanged regions.
    state_ctx = ctx if ctx is not None else _direct_disposal
    prev = state_ctx.get("evidence_clock")
    epoch = state_ctx.get("disposal_epoch", 0)
    if prev and (prev[0] != epoch or now_t < prev[1] or
                 (state_ctx.get("disposal_source") == "file" and now_t-prev[1] > 2.0)):
        incidents.finish(state_ctx)
        for table in (g_tracks, t_tracks, n_tracks, dedup_store, static_reg):
            table.clear()
        l_g_save = l_t_save = l_n_save = 0
        state_ctx.pop("disposal_stream", None)
        for model in (g_model, c_model):
            for tracker in getattr(getattr(model, "predictor", None), "trackers", ()):
                tracker.reset()
    state_ctx["evidence_clock"] = epoch, now_t
    geometry = {r["id"]: (r["type"], r["polygon"].tobytes(), r.get("dwell_seconds")) for r in regions}
    previous = state_ctx.get("zone_geometry", {})
    if previous != geometry:
        for tracks in (t_tracks, n_tracks):
            for key in list(tracks):
                if isinstance(key, tuple) and previous.get(key[0]) != geometry.get(key[0]):
                    del tracks[key]
        for uid in list(dedup_store.get("trespass_cooldowns", {})):
            if previous.get(uid) != geometry.get(uid):
                del dedup_store["trespass_cooldowns"][uid]
        state_ctx["zone_geometry"] = geometry

    if zones_dict.get("error"):
        state_ctx.pop("disposal_stream", None)
        state_ctx["latest_overlays"] = None
        cv2.putText(frame, "ZONE CONFIG UNAVAILABLE", (20,frame_height-20),
                    cv2.FONT_HERSHEY_SIMPLEX, .6, (0,0,255), 2)
        return frame
    if not has_models:
        cv2.putText(frame, "DETECTION UNAVAILABLE (model load failed)",
                    (20, frame_height - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        return frame

    # -------------------- DETECTION (on raw un-tinted frame) --------------------
    adaptive_g_stride = int(os.environ.get("CIVICGUARD_GARBAGE_STRIDE", "1") or 1)
    if ctx is not None:
        ai_tick = int(ctx.get("ai_tick", 0))
        ctx["ai_tick"] = ai_tick + 1
        last_ms = float(ctx.get("last_inference_ms") or 0.0)
        eff_g_stride = max(adaptive_g_stride, 2 if last_ms > 200.0 else 1)
        run_g_now = (ai_tick % eff_g_stride) == 0
    else:
        run_g_now = True

    garbage_detections = (run_garbage_detection(clean_frame, model=g_model)
                          if disposal.mode == "legacy" and run_g_now else [])
    scale = os.environ.get("CIVICGUARD_PARKING_IMGSZ", "")
    demo_file = (state_ctx.get("disposal_source") == "file" and
                 incidents.cameras.get(cam_id, {}).get("is_demo_footage"))
    if demo_file and not scale:
        scale = "1280"
    options = {}
    if scale in ("800", "960", "1280") and any(r["type"] == "no_parking" for r in regions):
        options["imgsz"] = int(scale)
    persons, vehicles = run_person_vehicle_detection(clean_frame, model=c_model, **options)
    state_ctx["actor_model_label"] = actor_profiles.info(c_model if c_model is not None else coco_model)["label"]
    state_ctx["waste_model_label"] = actor_profiles.waste_info(g_model)["label"]
    if state_ctx.get("disposal_epoch", 0) != epoch:
        return frame

    capture = incidents.begin(state_ctx, cam_id or "direct", cam_name, now_t,
                              clean_frame, zones_dict.get("revision", 0))
    capture["recording_end"] = state_ctx.get("recording_end")
    if regions or disposal.mode == "legacy" or capture["pending"] or (
            disposal.mode == "review" and disposal.policies.get(cam_id or "direct", {}).get("monitored_zones")):
        incidents.observe(capture, clean_frame, persons + vehicles)

    def request_capture(actor, start, kind, rule, dwell=None, stationary=None):
        incidents.observe(capture, clean_frame, persons + vehicles, force=True)
        matched = [r for r in regions if r["type"] == rule and point_in_zone(
            actor.get("ground_point", (actor["bbox"][0], actor["bbox"][3])), r["polygon"])]
        return capture, dict(
            start=float(start) if start is not None and use_time_dwell else now_t,
            confirm=now_t, kind=kind, required_seconds=dwell if use_time_dwell else None,
            tracked=actor.get("tracked", False), size=[frame_width,frame_height],
            ground_point=actor.get("ground_point"), wheel_contact=actor.get("wheel_contact", False),
            zone_ids=[r["id"] for r in matched], polygons=[r["polygon"].tolist() for r in matched],
            source_frame=state_ctx.get("disposal_frame_index"), stationary=stationary,
            model_version=getattr(sys.modules.get("ultralytics"), "__version__", None),
            model=state_ctx["actor_model_label"] + " / ByteTrack" if kind != "waste" else state_ctx["waste_model_label"],
            verification=("Stationary dwell with 200 ms jitter check" if PARKING_JITTER else
                          "Stationary dwell") if rule == "no_parking" else
                         "Restricted zone dwell" if rule == "trespassing" else "Legacy temporal association")

    def actor_box(obj):
        return dict(bbox=obj["bbox"],ground_point=obj["ground_point"],inside_label=None,
                    label=obj["label"],track=obj["id"] if obj.get("tracked") else None)
    overlay_persons = [actor_box(p) for p in persons]
    overlay_vehicles = [actor_box(v) for v in vehicles]
    overlay_garbage = []
    overlay_banners = []
    demo_alert = None
    person_idx_map = {p["id"]: idx for idx, p in enumerate(persons)}
    vehicle_idx_map = {v["id"]: idx for idx, v in enumerate(vehicles)}

    # -------------------- DRAW PERSON / VEHICLE BOXES --------------------

    for p in persons:
        x1, y1, x2, y2 = p["bbox"]
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
        gx, gy = p["ground_point"]
        cv2.circle(frame, (gx, gy), 4, (0, 255, 0), -1)

    for v in vehicles:
        x1, y1, x2, y2 = v["bbox"]
        cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 0), 2)
        gx, gy = v["ground_point"]
        cv2.circle(frame, (gx, gy), 4, (255, 255, 0), -1)

    # -------------------- LITTERING PIPELINE --------------------

    if disposal.mode in ("shadow", "review"):
        context = ctx if ctx is not None else _direct_disposal
        stamp = float(ts_arg) if ts_arg is not None else time.monotonic()
        if context.get("disposal_pts") is not None:
            stamp = context["disposal_pts"]
        run_g_now = True
        general = general_settings if capture["scope"] != "demo" else None
        if general_settings and not disposal.policies.get(cam_id or "direct", {}).get("monitored_zones"):
            context.pop("disposal_stream", None)
            observed = []
        else:
            if general:
                # Keep the operational detector and verifier separate from recorded demos.
                if context.get("general_waste") is None:
                    context["general_waste"] = actor_profiles.load_waste(load_yolo_model, general=True)
                g_model = context["general_waste"]
                context["waste_model_label"] = actor_profiles.waste_info(g_model)["label"]
            observed = disposal.process(context, cam_id or "direct", stamp, clean_frame,
                                        persons + vehicles, g_model, general=general)
        stream = context.get("disposal_stream")
        event = getattr(stream, "demo_event", None)
        if (event and stream.scene.stable and event["camera_id"] == (cam_id or "direct")
                and 0 <= stamp-event["time"] <= 3.0):
            # Follow only the verified identities. Never attach a stale person
            # box to a bystander when the actor leaves the view.
            actor = next((p for p in persons if p.get("tracked", True)
                          and p["id"] == event["actor_id"]), None)
            obj = next((o for o,_ in observed if o["id"] == event["track_id"]), None)
            demo_alert = dict(actor_bbox=actor["bbox"] if actor else None,
                              patch=_demo_patch(clean_frame,actor["bbox"]) if actor else None,
                              bbox=obj["bbox"] if obj else None, size=event["size"],
                              subtype=event["action"], confidence=event["confidence"])
        for item, stage in observed:
            bbox = tuple(map(int, item["bbox"]))
            label = f"{item['label']} {item['confidence']:.2f}"
            cv2.rectangle(frame, bbox[:2], bbox[2:], (0, 190, 245), 2)
            cv2.putText(frame, f"{label} {stage}", (bbox[0], max(16, bbox[1]-7)),
                        cv2.FONT_HERSHEY_SIMPLEX, .48, (0, 190, 245), 1)
            overlay_garbage.append(dict(bbox=bbox, conf_label=label, stage_label=stage.upper(),track=item.get("id")))

    # Keep the expensive model calls outside the editor's commit lock. The
    # disposal service separately verifies its policy version before storage.
    # Discard a superseded frame before advancing dwell or issuing incidents.
    frame_scope.enter_context(_decision_lock(source_id))
    if state_ctx.get("disposal_epoch", 0) != epoch:
        return frame
    if "revision" in zones_dict:
        latest = get_zones_for_camera(source_id, frame_width, frame_height)
        if latest["revision"] != zones_dict["revision"]:
            state_ctx["latest_overlays"] = None
            display = clean_frame.copy()
            zone_model.draw(display, latest["regions"])
            return display

    for g in garbage_detections:
        x1, y1, x2, y2 = g["bbox"]
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 255), 2)
        cv2.putText(frame, f"GARBAGE {g['confidence']:.2f}", (x1, y2 + 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)

        state = process_garbage_relation(
            g["id"], g["center"], g["confidence"], persons, frame_width,
            tracks_dict=g_tracks, now_ts=(now_t if use_time_dwell else None),
            static_registry=static_reg,
        )

        stage_label = garbage_track_stage(state)
        cv2.putText(frame, stage_label, (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        overlay_garbage.append({
            "bbox": g["bbox"],
            "conf_label": f"GARBAGE {g['confidence']:.2f}",
            "stage_label": stage_label,
        })

        cooldown_ok = (l_g_save <= 0.0) or ((now_t - l_g_save) >= EVIDENCE_COOLDOWN)
        if state.get("littering_verified_this_frame") and cooldown_ok:
            # The legacy detector still requires an interaction and separation.
            landing_zone = None
            policy = disposal.policies.get(cam_id or "direct")
            if policy is not None:
                target = destination(policy, ((x1+x2)/2, y2), (frame_width, frame_height))
                if target != "monitored":
                    continue
                landing_zone = next((r["id"] for r in regions if r["type"] == "monitored_zones"
                                     and point_in_zone(((x1+x2)/2, y2), r["polygon"])), None)
            avg_confidence = (
                sum(state["confidence_history"]) / len(state["confidence_history"])
                if state["confidence_history"] else g["confidence"]
            )
            association_score = min(state["association_frames"] / 20.0, 1.0)
            risk = calculate_risk(avg_confidence, state["stationary_frames"], association_score)

            create_verified_event(
                violation="LITTERING",
                category="garbage",
                confidence=avg_confidence,
                risk=risk,
                frame=frame,
                bbox=g["bbox"],
                persistence=state["stationary_frames"],
                association=association_score,
                evidence_dir="garbage",
                camera_id=cam_id,
                camera_name=cam_name,
                track_id=g.get("id"), zone_id=landing_zone,
                capture=request_capture(g, None, "waste", "monitored_zones"),
            )

            l_g_save = max(now_t, 1e-6)
            state["last_event_time"] = now_t

            cv2.putText(frame, "LITTERING VERIFIED", (30, 50),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 3)
            overlay_banners.append(("LITTERING VERIFIED", (30, 50), (0, 0, 255)))

    # -------------------- TRESPASSING PIPELINE --------------------

    seen_trespass_ids = set()
    inside_trespass_objs = []
    trespass_candidates = (persons + vehicles) if TRESPASS_INCLUDE_VEHICLES else persons

    for region in regions:
        if region["type"] != "trespassing":
            continue
        for trespass_object in trespass_candidates:
            tid = trespass_object["id"]
            key = (region["id"], tid)
            seen_trespass_ids.add(key)
            prev_inside = t_tracks.get(key, {}).get("frames_inside", 0) > 0
            inside = point_in_zone_with_hysteresis(
                trespass_object["ground_point"], region["polygon"], currently_inside=prev_inside
            )
            if inside:
                inside_trespass_objs.append(trespass_object)

            verified_now, entry = update_zone_track(
                t_tracks,
                key,
                inside,
                trespass_object["confidence"],
                None,
                now_ts=(now_t if use_time_dwell else None),
                dwell_seconds=(TRESPASS_DWELL_SECONDS if use_time_dwell else None),
                grace_seconds=(TRESPASS_GRACE_SECONDS if use_time_dwell else None),
                bbox=trespass_object["bbox"],
            )

            if inside:
                t_lbl = f"IN ZONE ({entry['frames_inside']})"
                cv2.putText(frame, t_lbl,
                            (trespass_object["bbox"][0], trespass_object["bbox"][1] - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2)
                if tid in person_idx_map:
                    overlay_persons[person_idx_map[tid]]["inside_label"] = t_lbl
                elif tid in vehicle_idx_map:
                    overlay_vehicles[vehicle_idx_map[tid]]["inside_label"] = t_lbl

            if verified_now:
                if is_spatially_deduped(dedup_store, "trespassing", trespass_object["bbox"], trespass_object["ground_point"], now_t, tid, person_idx_map.keys() | vehicle_idx_map.keys()):
                    continue
                record_spatial_verified(dedup_store, "trespassing", trespass_object["bbox"], trespass_object["ground_point"], tid, now_t)

                avg_confidence = (
                    sum(entry["confidence_history"]) / len(entry["confidence_history"])
                    if entry["confidence_history"] else trespass_object["confidence"]
                )
                risk = calculate_risk(avg_confidence, entry["frames_inside"], context_score=1.0)

                emitted = create_verified_event(
                    violation="TRESPASSING",
                    category="trespassing",
                    confidence=avg_confidence,
                    risk=risk,
                    frame=frame,
                    bbox=trespass_object["bbox"],
                    persistence=entry["frames_inside"],
                    association=None,
                    evidence_dir="trespassing",
                    camera_id=cam_id,
                    camera_name=cam_name,
                    track_id=tid, zone_id=region['id'],
                    capture=request_capture(trespass_object, entry.get("first_inside_ts"),
                        "person" if tid in person_idx_map else "vehicle", "trespassing", TRESPASS_DWELL_SECONDS),
                )
                dedup_store["trespassing"][-1]["incident_id"] = (emitted or {}).get("incident_id")
                l_t_save = max(now_t, 1e-6)
                entry["last_event_time"] = now_t


    decay_missing_tracks(
        t_tracks, seen_trespass_ids,
        now_ts=(now_t if use_time_dwell else None),
        grace_seconds=(TRESPASS_GRACE_SECONDS if use_time_dwell else None),
    )
    refresh_spatial_dedup(dedup_store, "trespassing", inside_trespass_objs, now_t, TRESPASS_GRACE_SECONDS)

    # -------------------- NO-PARKING PIPELINE --------------------

    seen_vehicle_ids = set()
    inside_nopark_objs = []
    if demo_file and any(r["type"] == "no_parking" for r in regions):
        for v in vehicles:
            if v["label"] == "car" and v.get("tracked"):
                contact = parking_geometry.wheel_contact(clean_frame, v["bbox"])
                if contact is not None:
                    v["ground_point"] = contact
                    v["wheel_contact"] = True
                    overlay_vehicles[vehicle_idx_map[v["id"]]]["ground_point"] = contact

    for region in regions:
        if region["type"] != "no_parking":
            continue
        for v in vehicles:
            vid = v["id"]
            key = (region["id"], vid)
            seen_vehicle_ids.add(key)
            prev_inside = n_tracks.get(key, {}).get("frames_inside", 0) > 0
            inside = point_in_zone_with_hysteresis(
                v["ground_point"], region["polygon"], currently_inside=prev_inside
            )
            if inside:
                inside_nopark_objs.append(v)

            reference, patches = v["ground_point"], None
            if inside and demo_file:
                previous = n_tracks.get(key, {})
                reference, patches = parking_geometry.stationary_point(clean_frame, v, previous.get("patches"))
            verified_now, entry = update_zone_track(
                n_tracks,
                key,
                inside,
                v["confidence"],
                None,
                reference_point=reference,
                require_stationary=True,
                now_ts=(now_t if use_time_dwell else None),
                dwell_seconds=((region.get("dwell_seconds") or NOPARK_DWELL_SECONDS) if use_time_dwell else None),
                grace_seconds=(NOPARK_GRACE_SECONDS if use_time_dwell else None),
                bbox=v["bbox"],
            )
            if demo_file:
                # Drop the reference when a measured translation ended the stop.
                if entry.get("stationary_since_ts") == now_t and reference != v["ground_point"]:
                    patches = None
                entry["patches"] = patches
            log_nopark_debug(v, inside, entry, verified_now)
            if use_time_dwell and inside:
                # Keep a bounded record of the full stationary interval even for dwell
                # windows longer than the clip. The clip never substitutes for this trace.
                if entry.get("stationary_since_ts") == now_t or "stationary_trace" not in entry:
                    entry["stationary_trace"] = []
                trace = entry["stationary_trace"]
                if not trace or verified_now or now_t-trace[-1][0] >= 1:
                    if len(trace) >= 120:
                        trace[:] = trace[::2]
                    trace.append([now_t, *reference])

            if inside:
                n_lbl = f"IN ZONE ({entry['frames_inside']}) STILL ({entry['stationary_frames']})"
                cv2.putText(
                    frame,
                    n_lbl,
                    (v["bbox"][0], v["bbox"][1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 0), 2,
                )
                if vid in vehicle_idx_map:
                    overlay_vehicles[vehicle_idx_map[vid]]["inside_label"] = n_lbl

            if verified_now:
                if is_spatially_deduped(dedup_store, "noparking", v["bbox"], v["ground_point"], now_t, vid, vehicle_idx_map):
                    continue
                record_spatial_verified(dedup_store, "noparking", v["bbox"], v["ground_point"], vid, now_t)

                avg_confidence = (
                    sum(entry["confidence_history"]) / len(entry["confidence_history"])
                    if entry["confidence_history"] else v["confidence"]
                )
                risk = calculate_risk(avg_confidence, entry["frames_inside"], context_score=1.0)

                emitted = create_verified_event(
                    violation="NO PARKING",
                    category="noparking",
                    confidence=avg_confidence,
                    risk=risk,
                    frame=frame,
                    bbox=v["bbox"],
                    persistence=entry["frames_inside"],
                    association=None,
                    evidence_dir="noparking",
                    camera_id=cam_id,
                    camera_name=cam_name,
                    track_id=vid, zone_id=region['id'],
                    capture=request_capture(v, entry.get("stationary_since_ts"), "vehicle",
                        "no_parking", region.get("dwell_seconds") or NOPARK_DWELL_SECONDS,
                        list(entry.get("stationary_trace",()))),
                )
                dedup_store["noparking"][-1]["incident_id"] = (emitted or {}).get("incident_id")

                l_n_save = max(now_t, 1e-6)
                entry["last_event_time"] = now_t


    decay_missing_tracks(
        n_tracks, seen_vehicle_ids,
        now_ts=(now_t if use_time_dwell else None),
        grace_seconds=(NOPARK_GRACE_SECONDS if use_time_dwell else None),
    )
    refresh_spatial_dedup(dedup_store, "noparking", inside_nopark_objs, now_t, NOPARK_GRACE_SECONDS)

    for cat, targets in (("trespassing", inside_trespass_objs), ("noparking", inside_nopark_objs)):
        recent = [r for r in dedup_store.get(cat, ()) if 0 <= now_t-r["ts"] <= 3.]
        if not recent:
            continue
        label = ledger.NAMES[cat]+" DETECTED"
        pos = (30, 65 + 55*len(overlay_banners))
        overlay_banners.append((label, pos, (0, 0, 255)))
        cv2.putText(frame, label, pos, cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        for target in targets:
            if not any(r["track_id"] == target["id"] for r in recent):
                continue
            boxes, indexes = ((overlay_persons,person_idx_map) if target["label"] == "person"
                              else (overlay_vehicles,vehicle_idx_map))
            boxes[indexes[target["id"]]].update(verified=True, inside_label=label)
            x,y,r,b = target["bbox"]
            cv2.rectangle(frame, (x,y), (r,b), (0,0,255), 4)

    # Evict stale unseen tracks (> 60s) to bound long-running memory
    evict_stale_tracks(g_tracks, now_t)
    evict_stale_tracks(t_tracks, now_t)
    evict_stale_tracks(n_tracks, now_t)

    if demo_alert:
        media.draw_demo_alert(frame,demo_alert)
    if ctx is not None:
        ctx["last_garbage_save"] = l_g_save
        ctx["last_trespass_save"] = l_t_save
        ctx["last_nopark_save"] = l_n_save
        ctx["latest_overlays"] = {
            "camera_id": source_id,
            "zone_revision": zones_dict.get("revision", 0),
            "persons": overlay_persons,
            "vehicles": overlay_vehicles,
            "garbage": overlay_garbage if run_g_now else list((ctx.get("latest_overlays") or {}).get("garbage", ())),
            "banners": overlay_banners,
            "demo_alert": demo_alert,
            "frame_size": (frame_width, frame_height),
        }
    else:
        last_garbage_save = l_g_save
        last_trespass_save = l_t_save
        last_nopark_save = l_n_save

    return frame


def _create_isolated_model_pair():
    """Creates a dedicated (garbage_model, coco_model) pair per AI camera so
    Ultralytics ByteTrack predictor state never leaks across cameras."""
    if YOLO is None or not models_loaded:
        return None, None, model_load_error or "Models not loaded"
    try:
        g_mod = actor_profiles.load_waste(load_yolo_model)
        c_mod = actor_profiles.load(load_yolo_model)
        return g_mod, c_mod, ""
    except Exception as exc:
        return None, None, str(exc)


_slot_inference = None


def _slot_models():
    """Called under the manager's slot admission lock."""
    global _slot_inference
    if (disposal.mode not in ("review", "shadow") or disposal.cfg["device"] != "0"
            or INFERENCE_BACKEND == "openvino"):
        return _create_isolated_model_pair()
    if _slot_inference is None:
        from backend.slot_inference import SlotInference
        waste, actor, error = _create_isolated_model_pair()
        if error:
            return None, None, error
        _slot_inference = SlotInference(waste, actor)
    return _slot_inference.pair()


camera_manager = CameraManager(
    config_path_getter=lambda: CAMERAS_CONFIG_FILE,
    process_frame_fn=process_frame,
    zones_getter_fn=get_zones_for_camera,
    model_factory_fn=_slot_models,
    zones_configured_fn=has_camera_zones,
    render_overlays_fn=render_cached_overlays,
)
atexit.register(camera_manager.stop_all)
camera_manager.continuous_cameras = set(disposal.cfg["continuous_cameras"])
camera_manager.native_cameras = set(disposal.cfg.get("native_cameras", []))


incidents = ledger.Store(LOGS_DIR, EVIDENCE_DIR, load_cameras_config().get("cameras", []), violation_history)
disposal.incidents = camera_manager.incidents = incidents
incidents.recover_history(save_history,violation_history)


def _publish_review(event, jpeg):
    """Project confirmed SQLite rows idempotently. JSON is durable before UI visibility."""
    global _next_event_id, active_event, last_alert
    with _history_lock:
        if any(row.get("review_id") == event["id"] for row in violation_history):
            return
        path = os.path.join(EVIDENCE_DIR, "garbage", "review_" + event["id"] + ".jpg")
        media.decode(jpeg)
        media.publish(media.safe(EVIDENCE_DIR, os.path.join("garbage", os.path.basename(path))), jpeg)
        record = normalize_event_record(dict(
            id=_next_event_id, review_id=event["id"], reviewer=event["reviewer"],
            incident_id=event["id"], scope=event.get("scope"), session=event.get("session"),
            category="garbage", violation="LITTERING", action=event["action"],
            timestamp=event["timestamp"], camera_id=event["camera_id"], camera_name=event.get("camera_name") or event["camera_id"],
            track_id=event["track_id"], confidence=event["confidence"], risk=0,
            score_type=event.get("score_type","detector_confidence"), review_status=event["status"],
            offset_seconds=event.get("offset_seconds"), zone_id=event.get("zone_id"),
            pipeline_version=event.get("pipeline_version"),
            persistence=event["observations"],
            evidence=os.path.join(_EVIDENCE_REF, "garbage", os.path.basename(path))))
        atomic_json_dump(HISTORY_FILE, violation_history + [record], indent=2)
        violation_history.append(record)
        _next_event_id += 1
        active_event = record
        last_alert = "LITTERING REVIEWED (" + event["camera_id"] + ")"


register_reviews(app, disposal, _publish_review, _save_disposal_policy, _refresh_zones, camera_manager)


def _delete_evidence(ids, administrator, **options):
    global active_event, last_alert

    def check_stopped(sources):
        if (sources.intersection(camera_manager.active_ai_camera_ids()) or
                camera_running and (_direct_zone_id in sources or "direct" in sources)):
            raise demo_cleanup.Conflict("Turn off AI on the affected cameras before deleting evidence.")

    # Keep camera activation and review projection outside the deletion transaction.
    with _camera_lock, camera_manager._lock, disposal.lock, _history_lock:
        removed, sources, result = demo_cleanup.delete(
            incidents, disposal, violation_history, lambda rows: atomic_json_dump(HISTORY_FILE, rows, indent=2),
            administrator, ids, check_stopped, **options)

        def deleted(event):
            return event and (event.get("incident_id") in removed or event.get("review_id") in removed
                              or event.get("id") in removed)

        if deleted(active_event):
            active_event, last_alert = None, "No Active Alerts"
        for cid in sources:
            pipe = camera_manager.get_pipeline(cid)
            if pipe and deleted(pipe.last_event):
                pipe.last_event, pipe.last_violation_ts = None, 0.
        return result


demo_cleanup.cleanup(incidents, violation_history)
dossier.register(app, incidents, camera_manager, _delete_evidence)


# ============================================================
# CAMERA CONTROL
# ============================================================

@app.route("/start", methods=["POST"])
@auth.admin_required
def start_monitoring():
    """Start monitoring from the selected video source.

    Parameters (JSON body, form, or query string):
      source_type  : "webcam" | "file" | "stream"  (default: "webcam")
      source_url   : file path or stream URL        (default: "" -> webcam 0)
      camera_name  : display label                  (default: auto)
      fps_cap      : int, frames/sec cap for streams (default: 10)
    """
    global camera_running, cap, video_source_obj, _latest_camera_frame
    global current_source_type, current_source_label, current_source_url, _direct_zone_id

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        payload = {}

    def _param(key, default=""):
        if key in payload and payload[key] is not None:
            return str(payload[key]).strip()
        if key in request.form and request.form.get(key) is not None:
            return request.form.get(key, "").strip()
        return request.args.get(key, default).strip()

    src_type = _param("source_type", SOURCE_WEBCAM)
    src_url = _param("source_url", "")
    cam_name = _param("camera_name", "")
    raw_fps_cap = _param("fps_cap", "10")

    try:
        fps_cap = int(raw_fps_cap)
        if fps_cap < 0 or fps_cap > 120:
            raise ValueError("fps_cap out of range")
    except (ValueError, TypeError):
        if auth.wants_json_response():
            return jsonify({"ok": False, "error": "Invalid fps_cap value (must be 0-120)."}), 400
        return redirect("/")

    # Validate source_type
    if src_type not in (SOURCE_WEBCAM, SOURCE_FILE, SOURCE_STREAM):
        src_type = SOURCE_WEBCAM

    if src_type == SOURCE_FILE and not src_url:
        if auth.wants_json_response():
            return jsonify({"ok": False, "error": "Please enter a local video file path."}), 400
        return redirect("/")

    if src_type == SOURCE_FILE:
        rel_uri, resolved_file, file_err = validate_video_file_path(src_url)
        if file_err:
            if auth.wants_json_response():
                return jsonify({"ok": False, "error": file_err}), 400
            return redirect("/")
        src_url = resolved_file

    if src_type == SOURCE_STREAM and not src_url:
        if auth.wants_json_response():
            return jsonify({"ok": False, "error": "Please enter or select a stream URL."}), 400
        return redirect("/")

    if src_type == SOURCE_STREAM:
        safe_url, url_err = validate_stream_url(src_url)
        if url_err:
            if auth.wants_json_response():
                return jsonify({"ok": False, "error": url_err}), 400
            return redirect("/")
        src_url = safe_url

    req_cam_id = _param("camera_id", "")
    if req_cam_id and camera_manager.get_pipeline(req_cam_id) is not None:
        ok, err_msg, code = camera_manager.switch_monitored_camera(req_cam_id)
        if auth.wants_json_response():
            return jsonify({
                "ok": ok,
                "camera_running": ok,
                "camera_id": req_cam_id,
                "error": err_msg if not ok else "",
            }), code
        return redirect("/")

    # Build the VideoSource (or fall back to bare cv2.VideoCapture)
    with _camera_lock:
        if camera_running:
            if auth.wants_json_response():
                return jsonify({
                    "ok": False,
                    "already_running": True,
                    "error": "Monitoring is already running. Stop the current feed first.",
                }), 409
            return redirect("/")

        with _live_frame_lock:
            _latest_camera_frame = None

        if _VIDEO_SOURCE_AVAILABLE:
            if src_type == SOURCE_WEBCAM:
                uri = 0
                label = cam_name or "Webcam [0]"
            elif src_type == SOURCE_FILE:
                uri = src_url or ""
                label = cam_name or (os.path.basename(src_url) if src_url else "Video File")
            else:  # stream
                uri = src_url or ""
                label = cam_name or "Public Live Stream"

            cams_cfg = load_cameras_config()
            reconnect_interval = float(
                cams_cfg.get("default_reconnect_interval", 5))
            max_reconnects = int(
                cams_cfg.get("default_max_reconnects", 20))

            if src_type == SOURCE_STREAM:
                os.environ.setdefault(
                    "OPENCV_FFMPEG_CAPTURE_OPTIONS",
                    "fflags;nobuffer|flags;low_delay|rtsp_transport;tcp"
                )

            try:
                src = make_video_source(
                    source_type=src_type,
                    source_uri=uri,
                    camera_name=label,
                    fps_cap=fps_cap if src_type == SOURCE_STREAM else 0,
                    reconnect_interval=reconnect_interval,
                    max_reconnects=max_reconnects,
                    loop=(src_type == SOURCE_FILE),
                )
            except Exception as e:
                print(f"[WARN] Could not create VideoSource: {e}")
                if auth.wants_json_response():
                    return jsonify({"ok": False, "error": "Could not initialize video source."}), 500
                return redirect("/")

            opened = src.open()
            if not opened:
                err_detail = getattr(src, "status_detail", "") or "Source could not be opened."
                print(f"[WARN] VideoSource '{label}' could not be opened ({err_detail}).")
                src.release()
                if auth.wants_json_response():
                    msg = (
                        "Webcam device unavailable."
                        if src_type == SOURCE_WEBCAM else
                        (f"Video file could not be opened: {os.path.basename(str(uri))}" if src_type == SOURCE_FILE else f"Stream offline or unreachable: {err_detail}")
                    )
                    return jsonify({"ok": False, "error": msg}), 500
                return redirect("/")

            _reset_tracking_state()
            video_source_obj = src
            cap = src._cap   # keep cap alias for snapshot endpoint
            camera_running = True
            current_source_type = src_type
            current_source_label = label
            current_source_url = str(uri)
            identity = os.path.normcase(rel_uri) if src_type == SOURCE_FILE else str(uri)
            _direct_zone_id = ("default" if src_type == SOURCE_WEBCAM else
                               src_type + "_" + hashlib.sha256(identity.encode()).hexdigest()[:32])
            if src_type == SOURCE_STREAM:
                _start_live_processing()

        else:
            new_cap = cv2.VideoCapture(0)
            if not new_cap.isOpened():
                print("[WARN] Camera could not be opened (device unavailable).")
                new_cap.release()
                if auth.wants_json_response():
                    return jsonify({"ok": False, "error": "Webcam device unavailable."}), 500
                return redirect("/")
            cap = new_cap
            camera_running = True
            current_source_type = SOURCE_WEBCAM
            current_source_label = "Webcam [0]"
            current_source_url = ""
            _direct_zone_id = "default"

        if not _VIDEO_SOURCE_AVAILABLE:
            _reset_tracking_state()

    if auth.wants_json_response():
        return jsonify({
            "ok": True,
            "camera_running": True,
            "source_type": current_source_type,
            "source_label": current_source_label,
        })
    return redirect("/")


@app.route("/stop", methods=["POST"])
@auth.admin_required
def stop_monitoring():

    global camera_running, cap, video_source_obj, _latest_camera_frame

    with _camera_lock:
        camera_running = False
        incidents.finish(_direct_disposal)

        if video_source_obj is not None:
            if current_source_type == SOURCE_STREAM:
                _stop_live_processing()
            video_source_obj.release()
            video_source_obj = None
        elif cap is not None:
            cap.release()

        cap = None
        with _live_frame_lock:
            _latest_camera_frame = None

    mon_id = camera_manager.get_monitored_camera_id()
    if mon_id:
        pipe = camera_manager.get_pipeline(mon_id)
        if pipe and pipe.mode != MODE_OFF:
            camera_manager.stop_camera(mon_id)

    if auth.wants_json_response():
        return jsonify({"ok": True, "camera_running": False})
    return redirect("/")


# ============================================================
# EVIDENCE FILES
# ============================================================

@app.route("/evidence/<category>/<filename>")
def evidence(category, filename):
    if category not in ALLOWED_EVIDENCE_CATEGORIES:
        return "Category not found", 404
    safe_filename = os.path.basename(filename.replace("\\", "/"))
    if safe_filename != filename or not re.fullmatch(r"[^:/\\]+\.jpe?g", filename, re.I):
        return "Image not found", 404
    try:
        media.safe(EVIDENCE_DIR, os.path.join(category,filename))
    except ValueError:
        return "Image not found", 404
    cat_dir = os.path.join(EVIDENCE_DIR, category)
    if not os.path.isdir(cat_dir):
        return "Directory not found", 404
    response = send_from_directory(cat_dir, safe_filename)
    response.headers["Cache-Control"] = "private, no-store"
    return response


# ============================================================
# TEMPLATE FILTERS FOR SAFE EVIDENCE RESOLUTION
# ============================================================

@app.template_filter("evidence_filename")
def template_evidence_filename(evidence_path):
    if not evidence_path:
        return ""
    clean = str(evidence_path).replace("\\", "/")
    return os.path.basename(clean)


@app.template_filter("evidence_url")
def template_evidence_url(event_or_path, category=None):
    if not event_or_path:
        return ""
    if isinstance(event_or_path, dict):
        if event_or_path.get("evidence_url"):
            return event_or_path["evidence_url"]
        cat = event_or_path.get("category") or "garbage"
        raw_path = event_or_path.get("evidence", "")
    else:
        cat = category or "garbage"
        raw_path = str(event_or_path)
    clean = str(raw_path).replace("\\", "/")
    filename = os.path.basename(clean)
    if not filename:
        return ""
    return f"/evidence/{cat}/{filename}"


# ============================================================
# VIDEO FEED
# ============================================================

def _dark_placeholder_jpeg(title: str, subtitle: str = "") -> bytes:
    """Renders a dark-themed placeholder JPEG (never harsh white)."""
    blank = np.full((360, 640, 3), (22, 17, 11), dtype="uint8")  # BGR ~ #0B1116
    cv2.putText(blank, str(title), (40, 170),
                cv2.FONT_HERSHEY_SIMPLEX, 0.78, (226, 232, 240), 2)
    if subtitle:
        cv2.putText(blank, str(subtitle)[:58], (40, 208),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (148, 163, 184), 1)
    _, buffer = cv2.imencode(".jpg", blank, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return buffer.tobytes()


def generate_frames(camera_id=None):
    """MJPEG frame generator.

    If `camera_id` is supplied (or if legacy single-source isn't running while a
    CameraManager monitored feed is active), streams pre-encoded JPEGs directly
    from the isolated CameraPipeline worker.
    """
    global cap, camera_running, video_source_obj, _latest_camera_frame

    last_seq = -1
    stream_t0 = time.monotonic()
    file_frame_idx = 0
    while True:
        # 1. Explicit camera_id stream OR fallback to active CameraManager monitored feed
        target_id = camera_id
        if target_id is None and not camera_running:
            target_id = camera_manager.get_monitored_camera_id()

        pipe = camera_manager.get_pipeline(target_id) if target_id else None
        if pipe is not None and (camera_id is not None or not camera_running):
            st = pipe.to_status_dict()
            if st["running"]:
                seq, jpg = pipe.get_snapshot_jpeg(thumbnail=False)
                if jpg is not None and seq != last_seq:
                    last_seq = seq
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                    continue
                time.sleep(0.03)
                continue
            if st["status"] == "RECONNECTING":
                frame_bytes = _dark_placeholder_jpeg("STREAM RECONNECTING...", st.get("status_detail", ""))
            elif st["status"] == "VIDEO_MISSING":
                frame_bytes = _dark_placeholder_jpeg("VIDEO FILE NOT FOUND", st.get("status_detail", ""))
            elif st["status"] == "ERROR":
                frame_bytes = _dark_placeholder_jpeg("CAMERA ERROR", st.get("status_detail", ""))
            else:
                frame_bytes = _dark_placeholder_jpeg("FEED OFFLINE", st.get("name", ""))
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
            time.sleep(0.35)
            continue

        if not camera_running:
            frame_bytes = _dark_placeholder_jpeg("FEED OFFLINE", "Select a source and click Start Monitoring")
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
            time.sleep(0.35)
            continue

        # --- Read next frame ---
        success = False
        frame   = None

        if video_source_obj is not None:
            # VideoSource path: handles reconnect internally
            success, frame = video_source_obj.read()
            if success and getattr(video_source_obj, "did_loop", False):
                file_frame_idx = 0
                _direct_disposal["disposal_epoch"] = _direct_disposal.get("disposal_epoch", 0) + 1

            if not success or frame is None:
                vs_status = getattr(video_source_obj, "status", "ERROR")
                vs_detail = getattr(video_source_obj, "status_detail", "")

                if vs_status == "RECONNECTING":
                    # Show reconnecting overlay and keep the stream alive
                    blank = np.zeros((480, 640, 3), dtype="uint8")
                    cv2.putText(blank, "STREAM RECONNECTING...", (100, 220),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 200, 255), 2)
                    if vs_detail:
                        cv2.putText(blank, vs_detail, (150, 260),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (150, 150, 150), 1)
                    ret, buffer = cv2.imencode(".jpg", blank)
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                           + buffer.tobytes() + b"\r\n")
                    continue
                else:
                    # Permanent failure or webcam/file ended
                    print(f"[WARN] VideoSource ended "
                          f"(status={vs_status}); stopping monitoring.")
                    with _camera_lock:
                        camera_running = False
                        if current_source_type == SOURCE_STREAM:
                            _stop_live_processing()
                        video_source_obj.release()
                        video_source_obj = None
                        cap = None
                    continue

        elif cap is not None:
            # Legacy fallback path (video_source.py not loaded)
            try:
                success, frame = cap.read()
            except Exception as e:
                print(f"[WARN] camera read failed: {e}")
                success = False
                frame = None

            if not success or frame is None:
                print("[WARN] camera disconnected; stopping monitoring.")
                with _camera_lock:
                    camera_running = False
                    if cap is not None:
                        cap.release()
                        cap = None
                continue
        else:
            # No source object — just show offline
            with _camera_lock:
                camera_running = False
            continue

        # --- Process and stream frame ---
        if current_source_type == SOURCE_STREAM:
            with _live_frame_lock:
                _latest_camera_frame = frame.copy()
            _submit_live_frame(frame)
            processed_frame = _latest_live_output()
            if isinstance(processed_frame, dict):
                frame = render_cached_overlays(frame, {"latest_overlays": processed_frame})
            elif processed_frame is not None:
                frame = processed_frame
        else:
            with _live_frame_lock:
                _latest_camera_frame = frame.copy()
            try:
                if current_source_type == SOURCE_FILE and video_source_obj is not None:
                    vinfo = video_source_obj.get_info() or {}
                    src_fps = float(vinfo.get("fps") or 24.0)
                    pts = getattr(video_source_obj, "media_seconds", None)
                    v_ts = pts if pts and math.isfinite(pts) else file_frame_idx / max(1., src_fps)
                    _direct_disposal.update(disposal_source=SOURCE_FILE, disposal_frame_index=file_frame_idx,
                                            disposal_file=video_source_obj.source_uri)
                    file_frame_idx += 1
                else:
                    _direct_disposal.update(disposal_source=current_source_type, disposal_frame_index=None,
                                            disposal_file=None)
                    v_ts = time.monotonic() - stream_t0
                frame = process_frame(frame, video_ts_sec=v_ts)
            except Exception as e:
                print(f"[WARN] frame processing error: {e}")

        ret, buffer = cv2.imencode(".jpg", frame)
        frame_bytes = buffer.tobytes()
        yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")


@app.route("/video_feed")
def video_feed():
    return Response(generate_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/video_feed/<camera_id>")
def video_feed_camera(camera_id):
    if camera_manager.get_pipeline(camera_id) is None:
        return jsonify({"ok": False, "error": f"Unknown camera '{camera_id}'."}), 404
    return Response(generate_frames(camera_id=camera_id), mimetype="multipart/x-mixed-replace; boundary=frame")


# ============================================================
# DASHBOARD DATA HELPERS (shared by "/" and the /api/* routes)
# ============================================================

VIOLATION_TO_CATEGORY = {
    "LITTERING": "garbage",
    "TRESPASSING": "trespassing",
    "NO PARKING": "noparking",
}

CATEGORY_LABEL = {
    "garbage": "LITTERING",
    "trespassing": "TRESPASSING",
    "noparking": "NO PARKING",
}


def _operational_history():
    # Keep unclassified legacy rows visible but never count known demos or tests.
    return [e for e in violation_history if e.get("scope") not in ("file", "demo", "test")
            and incidents.cameras.get(e.get("camera_id"), {}).get("source_type") != "file"]


def _counts_from_history():
    counts = {"garbage": 0, "trespassing": 0, "noparking": 0}
    high_risk = 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_count = 0

    for raw_ev in _operational_history():
        ev = normalize_event_record(raw_ev)
        cat = ev.get("category")
        if cat in counts:
            counts[cat] += 1
        if ev.get("risk", 0) >= HIGH_RISK_THRESHOLD:
            high_risk += 1
        if str(ev.get("timestamp", "")).startswith(today_str):
            today_count += 1

    total = counts["garbage"] + counts["trespassing"] + counts["noparking"]
    return counts, total, high_risk, today_count


def _recent_events(limit=30):
    return [normalize_event_record(ev) for ev in reversed(_operational_history()[-limit:])]


def _evidence_timestamp(filename):
    """Parses evidence timestamp across legacy (%Y%m%d_%H%M%S),
    microsecond (%Y%m%d_%H%M%S_%f), and camera-tagged (%Y%m%d_%H%M%S_%f_<cam>) formats."""

    name = os.path.splitext(os.path.basename(filename))[0]
    m = re.match(r"^(\d{8}_\d{6}(?:_\d{6})?)", name)
    ts_part = m.group(1) if m else name

    for fmt in ("%Y%m%d_%H%M%S_%f", "%Y%m%d_%H%M%S"):
        try:
            return datetime.strptime(ts_part, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue

    return None


def _evidence_gallery(limit_per_category=12):
    gallery = {"garbage": [], "trespassing": [], "noparking": []}

    for raw_ev in reversed(violation_history):
        ev = normalize_event_record(raw_ev)
        cat = ev.get("category")
        if cat not in gallery or not ev.get("evidence"):
            continue
        if len(gallery[cat]) >= limit_per_category:
            continue

        filename = ev.get("evidence_filename") or os.path.basename(str(ev["evidence"]).replace("\\", "/"))
        gallery[cat].append({
            "filename": filename,
            "url": ev.get("evidence_url") or f"/evidence/{cat}/{filename}",
            "timestamp": ev.get("timestamp"),
            "confidence": ev.get("confidence"),
            "score_type": ev.get("score_type"),
            "review_id": ev.get("review_id"),
            "risk": ev.get("risk"),
            "violation": ev.get("violation"),
            "camera_id": ev.get("camera_id"),
            "camera_name": ev.get("camera_name"),
        })

    return gallery


def _risk_distribution():
    """Counts verified events by risk severity band, computed only
    from real violation_history entries — never fabricated. Bands:
    high (risk >= HIGH_RISK_THRESHOLD), medium (40-69), low (<40)."""

    bands = {"low": 0, "medium": 0, "high": 0}

    for ev in _operational_history():
        if ev.get("review_id"):
            continue
        risk = ev.get("risk", 0)
        if risk >= HIGH_RISK_THRESHOLD:
            bands["high"] += 1
        elif risk >= 40:
            bands["medium"] += 1
        else:
            bands["low"] += 1

    return bands


def _analytics_summary_and_timeline():
    """Computes genuine summary metrics, daily timeline buckets, and per-camera
    breakdown directly from violation_history without fabricating synthetic values."""
    by_day = {}
    by_camera = {}
    risk_sum = 0.0
    risk_count = 0
    quality_sum = 0.0
    quality_count = 0
    total = 0
    high_risk = 0

    for raw_ev in _operational_history():
        ev = normalize_event_record(raw_ev)
        total += 1
        risk = ev.get("risk", 0)
        if not ev.get("review_id"):
            risk_sum += risk
            risk_count += 1
        if risk >= HIGH_RISK_THRESHOLD:
            high_risk += 1
        eq = ev.get("evidence_quality")
        if isinstance(eq, (int, float)):
            quality_sum += float(eq)
            quality_count += 1

        ts = str(ev.get("timestamp") or "")
        day = ts[:10] if len(ts) >= 10 and ts[4:5] == "-" else "Unknown"
        if day not in by_day:
            by_day[day] = {"garbage": 0, "trespassing": 0, "noparking": 0, "total": 0}
        cat = ev.get("category")
        if cat in by_day[day]:
            by_day[day][cat] += 1
        by_day[day]["total"] += 1

        cam_key = ev.get("camera_id") or "_unrecorded"
        cam_label = ev.get("camera_name") or ("Legacy / Unrecorded" if cam_key == "_unrecorded" else cam_key)
        if cam_key not in by_camera:
            by_camera[cam_key] = {"camera_id": cam_key, "camera_name": cam_label, "total": 0, "high_risk": 0}
        by_camera[cam_key]["total"] += 1
        if risk >= HIGH_RISK_THRESHOLD:
            by_camera[cam_key]["high_risk"] += 1

    days_sorted = sorted(d for d in by_day if d != "Unknown")
    if "Unknown" in by_day:
        days_sorted.append("Unknown")

    return {
        "summary": {
            "total": total,
            "high_risk": high_risk,
            "high_risk_pct": round((high_risk / total) * 100.0, 1) if total else 0.0,
            "avg_risk": round(risk_sum / risk_count, 1) if risk_count else None,
            "avg_quality": round((quality_sum / quality_count) * 100.0, 1) if quality_count else None,
        },
        "timeline": [
            {"date": day, **by_day[day]}
            for day in days_sorted
        ],
        "by_camera": sorted(by_camera.values(), key=lambda x: (-x["total"], x["camera_name"])),
    }


def _is_admin_viewer() -> bool:
    user = auth.get_current_user()
    return bool(user and user.get("role") == "admin")


def _system_status():
    is_adm = _is_admin_viewer()
    mon_id = camera_manager.get_monitored_camera_id() if camera_manager else ""
    mon_pipe = camera_manager.get_pipeline(mon_id) if (camera_manager and mon_id) else None
    mon_dict = mon_pipe.to_status_dict(is_monitored=True, include_uri=is_adm) if mon_pipe else None

    if not camera_running and mon_dict and mon_dict.get("running"):
        return {
            "camera_running": True,
            "monitored_camera_id": mon_dict["id"],
            "models_loaded": models_loaded,
            "garbage_model_loaded": garbage_model is not None,
            "coco_model_loaded": coco_model is not None,
            "model_load_error": model_load_error,
            "tracking_active": models_loaded and mon_dict.get("is_ai", False),
            "verification_active": models_loaded and mon_dict.get("is_ai", False),
            "logging_active": os.path.exists(ALERTS_FILE) or os.path.isdir(LOGS_DIR),
            "evidence_storage_active": os.path.isdir(EVIDENCE_DIR),
            "source_type": mon_dict["source_type"],
            "source_label": mon_dict["name"],
            "source_url": mon_dict["source_uri"] if (is_adm and mon_dict["source_type"] != SOURCE_WEBCAM) else "",
            "stream_status": mon_dict["status"],
            "stream_status_detail": mon_dict["status_detail"],
            "reconnect_count": mon_dict.get("reconnect_count", 0),
            "source_width": mon_dict.get("width"),
            "source_height": mon_dict.get("height"),
            "source_fps": mon_dict.get("actual_fps"),
            "source_fps_cap": mon_dict.get("fps_cap"),
            "zones_configured": bool(mon_dict.get("zones_configured", False)),
        }

    vs_info = {}
    if video_source_obj is not None and hasattr(video_source_obj, "get_info"):
        try:
            vs_info = video_source_obj.get_info() or {}
        except Exception:
            vs_info = {}
    vs_status = vs_info.get("status") or (getattr(video_source_obj, "status", "") if video_source_obj else ("LIVE" if camera_running else (mon_dict.get("status", "OFFLINE") if mon_dict else "OFFLINE")))
    vs_detail = vs_info.get("status_detail") or (getattr(video_source_obj, "status_detail", "") if video_source_obj else (mon_dict.get("status_detail", "") if mon_dict else ""))
    width = vs_info.get("width")
    height = vs_info.get("height")
    fps = vs_info.get("fps")
    fps_val = round(float(fps), 1) if isinstance(fps, (int, float)) and fps > 0 else None
    fps_cap = getattr(video_source_obj, "fps_cap", None) if video_source_obj else None

    raw_source_url = ""
    if is_adm and current_source_type != SOURCE_WEBCAM:
        raw_source_url = sanitize_stream_url(current_source_url) if current_source_type == SOURCE_STREAM else current_source_url

    return {
        "camera_running": camera_running,
        "direct_source_running": bool(camera_running),
        "direct_zone_id": _direct_zone_id if camera_running else None,
        "monitored_camera_id": mon_id,
        "models_loaded": models_loaded,
        "garbage_model_loaded": garbage_model is not None,
        "coco_model_loaded": coco_model is not None,
        "model_load_error": model_load_error,
        "tracking_active": camera_running and models_loaded,
        "verification_active": camera_running and models_loaded,
        "logging_active": os.path.exists(ALERTS_FILE) or os.path.isdir(LOGS_DIR),
        "evidence_storage_active": os.path.isdir(EVIDENCE_DIR),
        "source_type": current_source_type if camera_running else (mon_dict["source_type"] if mon_dict else current_source_type),
        "source_label": current_source_label if camera_running else (mon_dict["name"] if mon_dict else current_source_label),
        "source_url": raw_source_url,
        "stream_status": vs_status,
        "stream_status_detail": vs_detail,
        "reconnect_count": vs_info.get("reconnect_count", 0),
        "source_width": int(width) if width else None,
        "source_height": int(height) if height else None,
        "source_fps": fps_val,
        "source_fps_cap": int(fps_cap) if isinstance(fps_cap, (int, float)) and fps_cap > 0 else None,
        "zones_configured": has_camera_zones(_direct_zone_id) if camera_running else bool(mon_dict and mon_dict.get("zones_configured")),
    }


def _wall_preferences_for_user(cams_list: list) -> dict:
    user = auth.get_current_user()
    uid = user["id"] if user else None
    prefs = auth.get_user_wall_preferences(uid) if uid else {"layout": "3x2", "slots": [], "monitored_camera_id": "", "auto_focus": True}
    valid_ids = {c["id"] for c in cams_list}
    raw_slots = prefs.get("slots") or []
    slots = [cid if (cid and cid in valid_ids) else "" for cid in raw_slots]
    had_old_nonempty = any(str(s or "").strip() for s in raw_slots)
    if not raw_slots or (had_old_nonempty and not any(slots)):
        slots = [c["id"] for c in cams_list[:6]]
    while len(slots) < 6:
        slots.append("")
    prefs["slots"] = slots[:6]
    if not prefs.get("monitored_camera_id") or prefs["monitored_camera_id"] not in valid_ids:
        mon = camera_manager.get_monitored_camera_id() if camera_manager else ""
        prefs["monitored_camera_id"] = mon if mon in valid_ids else (next((s for s in prefs["slots"] if s), "") or "")
    return prefs


def _dashboard_context():
    counts, total, high_risk, today_count = _counts_from_history()
    status = _system_status()
    analytics = _analytics_summary_and_timeline()
    is_adm = _is_admin_viewer()
    wall_cameras = camera_manager.list_cameras(include_uri=is_adm)
    wall_prefs = _wall_preferences_for_user(wall_cameras)
    ai_ids = camera_manager.active_ai_camera_ids()

    return {
        "camera_running": status["camera_running"],
        "status_label": "ONLINE" if status["camera_running"] else "OFFLINE",
        "garbage": counts["garbage"],
        "trespassing": counts["trespassing"],
        "noparking": counts["noparking"],
        "total_violations": total,
        "today_violations": today_count,
        "high_risk_count": high_risk,
        "risk_distribution": _risk_distribution(),
        "analytics_summary": analytics["summary"],
        "analytics_timeline": analytics["timeline"],
        "analytics_by_camera": analytics["by_camera"],
        "last_alert": last_alert,
        "active_event": normalize_event_record(active_event) if active_event else None,
        "last_event_id": active_event.get("id", 0) if active_event else 0,
        "server_date": datetime.now().date().isoformat(),
        "recent_events": _recent_events(50),
        "evidence": _evidence_gallery(12),
        "disposal_mode": disposal.mode,
        "academic_demo": disposal.cfg.get("profile") == "academic_demo",
        "demo_detector_ready": actor_profiles.waste_info(garbage_model)["active"] == "academic_demo",
        "trespass_zone": TRESPASS_ZONE.tolist(),
        "no_parking_zone": NO_PARKING_ZONE.tolist(),
        "verify_frames": VERIFY_FRAMES,
        "stationary_frames": MIN_STATIONARY_FRAMES,
        "stationary_window": STATIONARY_WINDOW_FRAMES,
        "stationary_px": STATIONARY_MOVEMENT_PIXELS,
        "garbage_conf": GARBAGE_CONFIDENCE,
        "person_conf": PERSON_CONFIDENCE,
        "vehicle_conf": VEHICLE_CONFIDENCE,
        "wall_cameras": wall_cameras,
        "zone_types": zone_model.KINDS,
        "wall_prefs": wall_prefs,
        "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
        "active_ai_ids": ai_ids,
        "active_ai_count": len(ai_ids),
        "telemetry": camera_manager.get_system_telemetry(),
        **status,
    }


# ============================================================
# DASHBOARD PAGE (first paint — subsequent updates via /api/*)
# ============================================================

@app.route("/")
def home():
    return render_template("index.html", **_dashboard_context())


# ============================================================
# ZONE CALIBRATION API
# ============================================================
@app.route("/api/zones", methods=["GET", "POST"])
def api_zones():
    writing = request.method == "POST"
    if writing:
        user = auth.get_current_user()
        if not user or user.get("role") != "admin":
            if user:
                auth.log_auth_event("ACCESS_DENIED", username=user["username"], role=user["role"], detail="path=/api/zones POST")
            return jsonify(ok=False, error="Administrator privileges required to modify zones."), 403
    data = request.get_json(silent=True) if writing else {}
    if not isinstance(data, dict):
        return jsonify(ok=False, error="Expected a JSON object."), 400
    query = request.args.get("camera_id", "").lower()
    cid = data.get("camera_id", query or "default")
    if (not isinstance(cid, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", cid)
            or (query and query != cid.lower()) or ("zones" in data and not (query or data.get("camera_id")))):
        return jsonify(ok=False, error="Missing or inconsistent source ID."), 400
    cid = cid.lower()
    if cid == "direct":
        cid = "default"
    _refresh_zones()
    if _zone_error:
        return jsonify(ok=False, error=_zone_error), 503
    try:
        if writing:
            entry = _commit_zones(cid, data, legacy="zones" not in data)
        else:
            with _zones_lock:
                entry = _zone_entry(cid)
        w = request.args.get("width", type=int) if not writing else None
        h = request.args.get("height", type=int) if not writing else None
        if not writing and ("width" in request.args or "height" in request.args):
            zone_model.dimensions(w, h)
        view = zone_model.project(entry, w, h)
        pixels = {k: view[k].tolist() if view[k] is not None else [] for k in zone_model.LEGACY}
        response = jsonify(ok=True, camera_id=cid, configured=view["configured"],
                           zones=entry["zones"], revision=entry["revision"], **pixels,
                           reference_width=entry["reference_width"], reference_height=entry["reference_height"])
        response.headers["Cache-Control"] = "no-store"
        return response
    except (ValueError, OverflowError) as exc:
        return jsonify(ok=False, error=str(exc), errors=[str(exc)]), 400
    except ZoneConflict as exc:
        return jsonify(ok=False, error=str(exc)), 409
    except OSError:
        return jsonify(ok=False, error="Could not save zones. Check server storage and retry."), 500


@app.get("/api/zones/<cid>/video")
@auth.admin_required
def zone_video(cid):
    """Same-origin, authenticated playback without starting or pausing a shared camera."""
    pipe = camera_manager.get_pipeline(cid)
    if not pipe or not pipe.config.get("enabled", True) or pipe.config["source_type"] != SOURCE_FILE:
        return "", 404
    _, path, error = validate_video_file_path(pipe.config["source_uri"])
    if error or not os.path.isfile(path):
        return "", 404
    return send_from_directory(os.path.dirname(path), os.path.basename(path), conditional=True, max_age=0)


@app.route("/api/snapshot")
def api_snapshot():
    """Return the most recent raw frame read by the specified or active live camera."""
    req_cam_id = str(request.args.get("camera_id", "")).strip().lower()
    if req_cam_id and not (camera_running and req_cam_id == _direct_zone_id):
        pipe = camera_manager.get_pipeline(req_cam_id)
        if pipe:
            frm = pipe.get_raw_frame()
            if frm is not None:
                _, buffer = cv2.imencode(".jpg", frm)
                resp = Response(buffer.tobytes(), mimetype="image/jpeg")
                resp.headers["X-Camera-Frame"] = "available"
                return resp
        # A different camera's frame would silently miscalibrate this camera.
        resp = Response(_dark_placeholder_jpeg("Camera frame unavailable", "Start this camera and refresh"), mimetype="image/jpeg")
        resp.headers["X-Camera-Frame"] = "unavailable"
        return resp

    frame = None
    deadline = time.time() + 1.5
    while camera_running and time.time() < deadline:
        with _live_frame_lock:
            if _latest_camera_frame is not None:
                frame = _latest_camera_frame.copy()
                break
        time.sleep(0.05)

    if frame is None and not req_cam_id:
        mon_id = camera_manager.get_monitored_camera_id()
        mon_pipe = camera_manager.get_pipeline(mon_id) if mon_id else None
        if mon_pipe:
            frame = mon_pipe.get_raw_frame()

    frame_available = frame is not None
    if frame is None:
        resp = Response(_dark_placeholder_jpeg("Start the camera for a live snapshot", "Refresh after the live feed is ready"), mimetype="image/jpeg")
        resp.headers["X-Camera-Frame"] = "unavailable"
        return resp

    ret, buffer = cv2.imencode(".jpg", frame)
    response = Response(buffer.tobytes(), mimetype="image/jpeg")
    response.headers["X-Camera-Frame"] = "available" if frame_available else "unavailable"
    return response


# ============================================================
# REAL-TIME DASHBOARD API
# ============================================================
# Polled by frontend/static/js/dashboard.js roughly every 1.5-2s. Only a
# VERIFIED event (created exclusively by create_verified_event, never
# by raw detection) ever appears here — this is what the frontend
# alert/toast system is driven from.

@app.route("/api/status")
def api_status():
    counts, total, high_risk, today_count = _counts_from_history()
    status = _system_status()

    return jsonify({
        "actor_profile": actor_profiles.info(coco_model),
        "waste_profile": actor_profiles.waste_info(garbage_model),
        "counts": {
            "littering": counts["garbage"],
            "trespassing": counts["trespassing"],
            "noparking": counts["noparking"],
            "total": total,
            "today": today_count,
            "high_risk": high_risk,
        },
        "risk_distribution": _risk_distribution(),
        "last_alert": last_alert,
        "active_event": normalize_event_record(active_event) if active_event else None,
        "last_event_id": active_event.get("id", 0) if active_event else 0,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        **status,
    })


@app.route("/api/latest-event")
def api_latest_event():
    """Raw JSON of the single most recent verified event (or null).
    Used by the frontend to build toast/alert text without needing
    to parse rendered HTML."""
    return jsonify(normalize_event_record(active_event) if active_event else None)


@app.route("/api/events")
def api_events():
    """Server-rendered HTML fragments for the sections that need to
    refresh when a new verified event occurs (Active Event panel,
    Recent Violations table, Evidence gallery, System Status). Reuses
    the exact same Jinja partials as the initial page load, so there
    is a single source of truth for markup — the frontend just swaps
    innerHTML rather than re-implementing table/card rendering in
    JavaScript."""

    ctx = _dashboard_context()
    analytics = {
        "summary": ctx["analytics_summary"],
        "timeline": ctx["analytics_timeline"],
        "by_camera": ctx["analytics_by_camera"],
    }

    return jsonify({
        "active_event_html": render_template("_active_event.html", **ctx),
        "violations_table_html": render_template("_violations_table.html", **ctx),
        "evidence_gallery_html": render_template("_evidence_gallery.html", **ctx),
        "system_status_html": render_template("_system_status.html", **ctx),
        "counts": {
            "littering": ctx["garbage"],
            "trespassing": ctx["trespassing"],
            "noparking": ctx["noparking"],
            "total": ctx["total_violations"],
            "today": ctx["today_violations"],
            "high_risk": ctx["high_risk_count"],
        },
        "risk_distribution": ctx["risk_distribution"],
        "analytics": analytics,
    })



# ============================================================
# VIDEO SOURCE API
# ============================================================

@app.route("/api/cameras")
def api_cameras():
    """Returns registered wall cameras under 'cameras' and public stream presets
    under 'streams' (and 'registered_cameras' alias)."""
    is_adm = _is_admin_viewer()
    cfg = load_cameras_config()
    streams = [
        {
            "id": s.get("id", ""),
            "name": s.get("name", ""),
            "url": sanitize_stream_url(s.get("url", "")) if is_adm else "",
            "format": s.get("format", ""),
            "notes": s.get("notes", ""),
            "fps_cap": s.get("fps_cap", 10),
            "enabled": s.get("enabled", True),
        }
        for s in cfg.get("demo_streams", [])
        if s.get("enabled", True)
    ]
    cams = camera_manager.list_cameras(include_uri=is_adm)
    return jsonify({
        "cameras": cams,
        "streams": streams,
        "monitored_camera_id": camera_manager.get_monitored_camera_id(),
        "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
    })


@app.route("/api/cameras/registry", methods=["GET", "POST"])
def api_cameras_registry():
    if request.method == "GET":
        return jsonify({
            "ok": True,
            "cameras": camera_manager.list_cameras(include_uri=_is_admin_viewer()),
            "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
            "active_ai_ids": camera_manager.active_ai_camera_ids(),
            "monitored_camera_id": camera_manager.get_monitored_camera_id(),
        })

    user = auth.get_current_user()
    if not user or user.get("role") != "admin":
        return jsonify({"ok": False, "error": "Administrator privileges required."}), 403

    payload = request.get_json(silent=True) or {}
    cam, err, code = camera_manager.create_camera(payload)
    if err:
        return jsonify({"ok": False, "error": err}), code
    return jsonify({"ok": True, "camera": cam}), code


@app.route("/api/cameras/registry/<camera_id>", methods=["PATCH", "DELETE"])
@auth.admin_required
def api_cameras_registry_item(camera_id):
    if request.method == "DELETE":
        ok, err, code = camera_manager.delete_camera(camera_id)
        if not ok:
            return jsonify({"ok": False, "error": err}), code
        return jsonify({"ok": True, "deleted": camera_id})

    payload = request.get_json(silent=True) or {}
    cam, err, code = camera_manager.update_camera(camera_id, payload)
    if err:
        return jsonify({"ok": False, "error": err}), code
    return jsonify({"ok": True, "camera": cam})


@app.route("/api/cameras/test", methods=["POST"])
@auth.admin_required
def api_cameras_test():
    payload = request.get_json(silent=True) or {}
    res = camera_manager.test_camera_connection(payload)
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/cameras/<camera_id>/start", methods=["POST"])
@auth.admin_required
def api_camera_start(camera_id):
    payload = request.get_json(silent=True) or {}
    req_mode = str(payload.get("mode", MODE_PREVIEW)).strip().lower()
    if req_mode not in (MODE_PREVIEW, MODE_AI):
        return jsonify({"ok": False, "error": "mode must be 'preview' or 'ai_active'."}), 400
    swap_id = payload.get("swap_camera_id")
    ok, err, code = camera_manager.start_camera(camera_id, mode=req_mode, swap_camera_id=swap_id)
    if not ok:
        return jsonify({
            "ok": False,
            "error": err,
            "active_ai_ids": camera_manager.active_ai_camera_ids(),
            "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
        }), code
    return jsonify({
        "ok": True,
        "camera": camera_manager.get_pipeline(camera_id).to_status_dict(
            is_monitored=(camera_id == camera_manager.get_monitored_camera_id())
        ),
        "active_ai_ids": camera_manager.active_ai_camera_ids(),
        "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
    })


@app.route("/api/cameras/<camera_id>/stop", methods=["POST"])
@auth.admin_required
def api_camera_stop(camera_id):
    ok, err, code = camera_manager.stop_camera(camera_id)
    if not ok:
        return jsonify({"ok": False, "error": err}), code
    return jsonify({
        "ok": True,
        "camera": camera_manager.get_pipeline(camera_id).to_status_dict(is_monitored=False),
        "active_ai_ids": camera_manager.active_ai_camera_ids(),
    })


@app.route("/api/cameras/<camera_id>/retry", methods=["POST"])
@auth.admin_required
def api_camera_retry(camera_id):
    payload = request.get_json(silent=True) or {}
    pipe = camera_manager.get_pipeline(camera_id)
    if pipe is None:
        return jsonify({"ok": False, "error": f"Unknown camera '{camera_id}'."}), 404
    req_mode = str(payload.get("mode") or (MODE_AI if camera_id == camera_manager.get_monitored_camera_id() else MODE_PREVIEW)).strip().lower()
    if req_mode not in (MODE_PREVIEW, MODE_AI):
        req_mode = MODE_PREVIEW
    pipe.stop()
    ok, err, code = camera_manager.start_camera(camera_id, mode=req_mode)
    if not ok:
        return jsonify({"ok": False, "error": err}), code
    return jsonify({
        "ok": True,
        "camera": pipe.to_status_dict(is_monitored=(camera_id == camera_manager.get_monitored_camera_id())),
    })


@app.route("/api/cameras/<camera_id>/ai", methods=["POST"])
@auth.admin_required
def api_camera_toggle_ai(camera_id):
    payload = request.get_json(silent=True) or {}
    if "enabled" in payload:
        enable_ai = bool(payload["enabled"])
    else:
        pipe = camera_manager.get_pipeline(camera_id)
        enable_ai = (pipe.mode != MODE_AI) if pipe else True
    swap_id = payload.get("swap_camera_id")
    ok, err, code = camera_manager.set_camera_ai(camera_id, enable_ai=enable_ai, swap_camera_id=swap_id)
    if not ok:
        return jsonify({
            "ok": False,
            "error": err,
            "active_ai_ids": camera_manager.active_ai_camera_ids(),
            "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
        }), code
    return jsonify({
        "ok": True,
        "camera": camera_manager.get_pipeline(camera_id).to_status_dict(
            is_monitored=(camera_id == camera_manager.get_monitored_camera_id())
        ),
        "active_ai_ids": camera_manager.active_ai_camera_ids(),
        "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
        "monitored_camera_id": camera_manager.get_monitored_camera_id(),
    })


@app.route("/api/cameras/<camera_id>/monitor", methods=["POST"])
@auth.admin_required
def api_camera_monitor(camera_id):
    """Switches active AI monitoring focus to `camera_id` cleanly."""
    payload = request.get_json(silent=True) or {}
    preserve_other = bool(payload.get("preserve_other_ai", False))
    ok, err, code = camera_manager.switch_monitored_camera(camera_id, preserve_other_ai=preserve_other)
    if not ok:
        return jsonify({
            "ok": False,
            "error": err,
            "monitored_camera_id": camera_manager.get_monitored_camera_id(),
        }), code

    user = auth.get_current_user()
    if user:
        auth.save_user_wall_preferences(user["id"], monitored_camera_id=camera_id)

    return jsonify({
        "ok": True,
        "monitored_camera_id": camera_manager.get_monitored_camera_id(),
        "active_ai_ids": camera_manager.active_ai_camera_ids(),
        "cameras": camera_manager.list_cameras(include_uri=_is_admin_viewer()),
    })


@app.get("/api/cameras/<camera_id>/playback.<kind>")
@auth.login_required
def demo_playback(camera_id, kind):
    """Serve only the active registered demo, never a client-supplied path."""
    pipe = camera_manager.get_pipeline(camera_id)
    if pipe is None or kind not in ("mp4", "json"):
        return "", 404
    with pipe._lock:
        clip = pipe.playback
        if (not clip or not pipe.config.get("is_demo_footage") or pipe.mode == MODE_OFF
                or pipe.config.get("source_type") != SOURCE_FILE or pipe.status != "LIVE"
                or request.args.get("token") != clip.token):
            return "", 404
        zones = get_zones_for_camera(camera_id, pipe.width, pipe.height)
        status = clip.status(zones.get("revision"))
        if not status:
            return "", 409
        if kind == "json":
            # The regions are projected into the original recording's coordinates.
            regions = [dict(name=r["name"], color=r["color"], polygon=r["polygon"].tolist())
                       for r in zones["regions"] if r["visible"]]
            header = dict(**status, revision=zones["revision"], regions=regions)
            cursor = request.args.get("from",0,type=int)
            if cursor < 0 or cursor > status["completed"]:
                return "",409
            if request.args.get("follow") == "1" and pipe.mode == MODE_AI:
                updates = clip.updates(pipe, clip.token, zones["revision"], cursor)
                def stream():
                    yield json.dumps(header).encode()+b"\n"
                    yield from updates
                return Response(stream(),mimetype="application/x-ndjson",
                                headers={"Cache-Control":"private, no-store","X-Accel-Buffering":"no"})
            frames = tuple(clip.frames[cursor:status["completed"]]) if pipe.mode == MODE_AI else ()
    if kind == "mp4":
        source = clip.wall if request.args.get("wall") == "1" and clip.wall.is_file() else clip.path
        return send_file(source, mimetype="video/mp4", conditional=True)
    return Response(json.dumps(header).encode()[:-1] + b',"frames":[' + b','.join(frames) + b']}',
                    mimetype="application/json",headers={"Cache-Control":"private, no-store"})


@app.route("/api/cameras/<camera_id>/snapshot.jpg")
def api_camera_snapshot(camera_id):
    pipe = camera_manager.get_pipeline(camera_id)
    if pipe is None:
        return jsonify({"ok": False, "error": f"Unknown camera '{camera_id}'."}), 404

    download_mode = request.args.get("download", "").lower() in ("1", "true", "yes")
    full_res = download_mode or request.args.get("full", "").lower() in ("1", "true", "yes")
    since_seq = request.args.get("seq", "")
    seq, jpg = pipe.get_snapshot_jpeg(thumbnail=not full_res)

    if jpg is not None and not download_mode and since_seq:
        try:
            if int(since_seq) == int(seq):
                return ("", 204, {"X-Frame-Seq": str(seq)})
        except ValueError:
            pass

    if jpg is None:
        st = pipe.to_status_dict()
        title = "VIDEO FILE NOT FOUND" if st["status"] == "VIDEO_MISSING" else ("FEED OFFLINE" if st["status"] == "OFFLINE" else st["status"])
        jpg = _dark_placeholder_jpeg(title, st.get("name", camera_id))

    headers = {
        "Cache-Control": "no-store",
        "X-Frame-Seq": str(seq),
    }
    if download_mode:
        ts_name = datetime.now().strftime("%Y%m%d_%H%M%S")
        headers["Content-Disposition"] = f'attachment; filename="snapshot_{camera_id}_{ts_name}.jpg"'
    return Response(jpg, mimetype="image/jpeg", headers=headers)


@app.route("/api/wall/status")
def api_wall_status():
    is_adm = _is_admin_viewer()
    counts, total, high_risk, today_count = _counts_from_history()
    cams = camera_manager.list_cameras(include_uri=is_adm)
    user = auth.get_current_user()
    prefs = _wall_preferences_for_user(cams) if user else {"layout": "3x2", "slots": [], "monitored_camera_id": "", "auto_focus": True}

    visible_arg = request.args.get("visible", "1")
    if user and visible_arg not in ("0", "false", "no"):
        camera_manager.on_wall_visible(f"user:{user['id']}", prefs["slots"])
        cams = camera_manager.list_cameras(include_uri=is_adm)

    ai_ids = camera_manager.active_ai_camera_ids()
    return jsonify({
        "ok": True,
        "cameras": cams,
        "monitored_camera_id": camera_manager.get_monitored_camera_id(),
        "max_analyzed_cameras": camera_manager.get_max_analyzed_cameras(),
        "active_ai_count": len(ai_ids),
        "active_ai_ids": ai_ids,
        "online_count": sum(1 for c in cams if c["running"]),
        "counts": {
            "littering": counts["garbage"],
            "trespassing": counts["trespassing"],
            "noparking": counts["noparking"],
            "total": total,
            "today": today_count,
            "high_risk": high_risk,
        },
        "active_event": normalize_event_record(active_event) if active_event else None,
        "last_event_id": active_event.get("id", 0) if active_event else 0,
        "telemetry": camera_manager.get_system_telemetry(),
        "wall_prefs": prefs,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })


@app.route("/api/wall/visibility", methods=["POST"])
@auth.login_required
def api_wall_visibility():
    """Updates wall visibility state so idle/hidden tabs pause preview-only streams."""
    user = auth.get_current_user()
    payload = request.get_json(silent=True) or {}
    visible = bool(payload.get("visible", True))
    viewer_key = f"user:{user['id']}"
    if visible:
        cams = camera_manager.list_cameras(include_uri=_is_admin_viewer())
        prefs = _wall_preferences_for_user(cams)
        req_slots = payload.get("slots")
        if isinstance(req_slots, list) and req_slots:
            valid_ids = {c["id"] for c in cams}
            slot_ids = [str(s or "").strip().lower() for s in req_slots[:6] if str(s or "").strip().lower() in valid_ids]
        else:
            slot_ids = prefs["slots"]
        camera_manager.on_wall_visible(viewer_key, slot_ids)
    else:
        camera_manager.on_wall_hidden(viewer_key)
    return jsonify({"ok": True, "visible": visible})


@app.route("/api/wall/reset", methods=["POST"])
@auth.login_required
def api_wall_reset():
    """Restores the user's 6 wall slots to the first 6 registered default cameras."""
    user = auth.get_current_user()
    is_adm = _is_admin_viewer()
    cams_all = camera_manager.list_cameras(include_uri=is_adm)
    default_slots = [c["id"] for c in cams_all[:6]]
    while len(default_slots) < 6:
        default_slots.append("")
    mon_id = camera_manager.get_monitored_camera_id() or (default_slots[0] if default_slots else "")
    saved = auth.save_user_wall_preferences(
        user["id"],
        layout="3x2",
        slots=default_slots,
        monitored_camera_id=mon_id,
        auto_focus=True,
    )
    camera_manager.on_wall_visible(f"user:{user['id']}", default_slots, clear_admin_stop=is_adm)
    return jsonify({
        "ok": True,
        "wall_prefs": saved,
        "cameras": camera_manager.list_cameras(include_uri=is_adm),
        "monitored_camera_id": camera_manager.get_monitored_camera_id(),
    })


@app.route("/api/wall/layout", methods=["GET", "POST"])
def api_wall_layout():
    user = auth.get_current_user()
    if not user:
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    cams = camera_manager.list_cameras(include_uri=_is_admin_viewer())
    if request.method == "GET":
        return jsonify({"ok": True, "wall_prefs": _wall_preferences_for_user(cams)})

    payload = request.get_json(silent=True) or {}
    valid_ids = {c["id"] for c in cams}
    slots_in = payload.get("slots")
    cleaned_slots = None
    if isinstance(slots_in, list):
        cleaned_slots = []
        for s in slots_in[:6]:
            sid = str(s or "").strip().lower()
            cleaned_slots.append(sid if sid in valid_ids else "")
        while len(cleaned_slots) < 6:
            cleaned_slots.append("")

    layout_in = payload.get("layout")
    if layout_in is not None and layout_in not in ("3x2", "2x2", "1x1", "spotlight"):
        return jsonify({"ok": False, "error": "Invalid layout value."}), 400

    mon_in = payload.get("monitored_camera_id")
    if mon_in is not None:
        mon_in = str(mon_in).strip().lower()
        if mon_in and mon_in not in valid_ids:
            mon_in = ""

    saved = auth.save_user_wall_preferences(
        user["id"],
        layout=layout_in,
        slots=cleaned_slots,
        monitored_camera_id=mon_in,
        auto_focus=payload.get("auto_focus"),
    )
    return jsonify({"ok": True, "wall_prefs": saved})


@app.route("/api/source")
def api_source():
    """Returns the current video source state for the UI status panel."""
    status = _system_status()
    return jsonify({
        "camera_running": status["camera_running"],
        "source_type": status["source_type"],
        "source_label": status["source_label"],
        "source_url": status["source_url"],
        "stream_status": status["stream_status"],
        "stream_status_detail": status["stream_status_detail"],
        "reconnect_count": status["reconnect_count"],
        "width": status["source_width"],
        "height": status["source_height"],
        "fps": status["source_fps"],
        "fps_cap": status["source_fps_cap"],
    })


@app.route("/api/me")
def api_me():
    """Returns the currently authenticated user profile."""
    user = auth.get_current_user()
    if not user:
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    return jsonify({
        "ok": True,
        "user": {
            "id": user["id"],
            "username": user["username"],
            "role": user["role"],
        },
    })


@app.route("/api/analytics/timeline")
def api_analytics_timeline():
    """Returns real summary metrics and chronological daily buckets from violation_history."""
    return jsonify(_analytics_summary_and_timeline())


# ============================================================
# RUN
# ============================================================

def main():
    _debug = os.environ.get("CIVICGUARD_DEBUG", "").lower() in ("1", "true", "yes", "on")
    app.run(debug=_debug, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
