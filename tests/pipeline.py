"""
CivicGuard / AI Civic Monitoring — Safe Verification Pipeline Test Harness
==========================================================================
Isolated, non-destructive test suite for the verification pipeline and
data persistence layer.

SAFETY GUARANTEES:
- Operates strictly inside an isolated temporary directory (tempfile).
- Never modifies, overwrites, or deletes production files:
    * logs/alerts.txt
    * logs/violation_history.json
    * config/zones_config.json
    * evidence/*
    * model weights
    * datasets
- Uses synthetic detections and in-memory fixtures.
- Cleans up all temporary test artifacts upon completion.

Run with:
    python test_pipeline.py
"""

import os
import re
import sys
import json
import time
import shutil
import tempfile
import numpy as np

# Freeze the original rule contract. V2 has its own regression and API suite.
os.environ["CIVICGUARD_GARBAGE_MODE"] = "legacy"

# ============================================================
# 1. SETUP ISOLATED TEST SANDBOX BEFORE IMPORTING APPLICATION
# ============================================================

_sandbox = tempfile.TemporaryDirectory(prefix="civicguard_safe_test_", ignore_cleanup_errors=True)
_sandbox_dir = _sandbox.name

# Configure environment variables so dashboard_pro & auth bind strictly to the sandbox
os.environ["CIVICGUARD_ZONES_CONFIG"] = os.path.join(_sandbox_dir, "zones_config.json")
os.environ["CIVICGUARD_EVIDENCE_DIR"] = os.path.join(_sandbox_dir, "evidence")
os.environ["CIVICGUARD_LOGS_DIR"] = os.path.join(_sandbox_dir, "logs")
os.environ["CIVICGUARD_HISTORY_FILE"] = os.path.join(_sandbox_dir, "logs", "violation_history.json")
os.environ["CIVICGUARD_ALERTS_FILE"] = os.path.join(_sandbox_dir, "logs", "alerts.txt")
os.environ["CIVICGUARD_AUTH_DB"] = os.path.join(_sandbox_dir, "users.db")
os.environ["CIVICGUARD_AUTH_LOG"] = os.path.join(_sandbox_dir, "logs", "auth_audit.log")
os.environ["CIVICGUARD_SECRET_KEY"] = "test-sandbox-secret-key-do-not-use-in-prod-32bytes"
os.environ["CIVICGUARD_CAMERAS_CONFIG"] = os.path.join(_sandbox_dir, "cameras.json")
os.environ["CIVICGUARD_VIDEOS_DIR"] = os.path.join(_sandbox_dir, "videos")
os.environ["CIVICGUARD_MAX_ANALYZED_CAMERAS"] = "2"

# Ensure sandbox directories exist
os.makedirs(os.path.join(_sandbox_dir, "logs"), exist_ok=True)
os.makedirs(os.path.join(_sandbox_dir, "videos"), exist_ok=True)
if os.path.isfile(os.path.join("config", "cameras.json")):
    shutil.copyfile(os.path.join("config", "cameras.json"), os.environ["CIVICGUARD_CAMERAS_CONFIG"])
os.makedirs(os.path.join(_sandbox_dir, "evidence", "garbage"), exist_ok=True)
os.makedirs(os.path.join(_sandbox_dir, "evidence", "trespassing"), exist_ok=True)
os.makedirs(os.path.join(_sandbox_dir, "evidence", "noparking"), exist_ok=True)

# Now safely import application module
from backend import dashboard as dp

# STRICT ASSERTION: Verify that all paths in dp & auth point exclusively inside the sandbox
assert dp.HISTORY_FILE.startswith(_sandbox_dir), f"UNSAFE: HISTORY_FILE points to {dp.HISTORY_FILE}"
assert dp.ALERTS_FILE.startswith(_sandbox_dir), f"UNSAFE: ALERTS_FILE points to {dp.ALERTS_FILE}"
assert dp.ZONES_CONFIG_FILE.startswith(_sandbox_dir), f"UNSAFE: ZONES_CONFIG_FILE points to {dp.ZONES_CONFIG_FILE}"
assert dp.EVIDENCE_DIR.startswith(_sandbox_dir), f"UNSAFE: EVIDENCE_DIR points to {dp.EVIDENCE_DIR}"
assert dp.auth.get_auth_db_path().startswith(_sandbox_dir), f"UNSAFE: AUTH_DB points to {dp.auth.get_auth_db_path()}"
assert dp.auth.get_auth_log_path().startswith(_sandbox_dir), f"UNSAFE: AUTH_LOG points to {dp.auth.get_auth_log_path()}"
assert dp.CAMERAS_CONFIG_FILE.startswith(_sandbox_dir), f"UNSAFE: CAMERAS_CONFIG_FILE points to {dp.CAMERAS_CONFIG_FILE}"
assert dp.camera_manager.get_max_analyzed_cameras() == 2

results = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    results.append((name, status, detail))
    print(f"[{status}] {name}" + (f"  ({detail})" if detail else ""))


def reset_state():
    """Resets in-memory tracking states and clears only sandbox test files."""
    dp.garbage_tracks.clear()
    dp.trespass_tracks.clear()
    dp.nopark_tracks.clear()
    dp.violation_history.clear()
    dp._next_event_id = 1
    dp.active_event = None
    dp.last_alert = "No Active Alerts"
    dp.last_garbage_save = 0
    dp.last_trespass_save = 0
    dp.last_nopark_save = 0

    # Clean only sandbox evidence folders
    for cat in ("garbage", "trespassing", "noparking"):
        d = os.path.join(_sandbox_dir, "evidence", cat)
        if os.path.isdir(d):
            for fname in os.listdir(d):
                try:
                    os.remove(os.path.join(d, fname))
                except OSError:
                    pass

    # Clean only sandbox log files
    for f in (dp.ALERTS_FILE, dp.HISTORY_FILE):
        if os.path.exists(f):
            try:
                os.remove(f)
            except OSError:
                pass


def blank_frame():
    return 255 * np.ones((480, 640, 3), dtype="uint8")


def person(pid, cx, cy, conf=0.8):
    x1, y1, x2, y2 = cx - 20, cy - 40, cx + 20, cy + 40
    return {
        "id": pid,
        "bbox": (x1, y1, x2, y2),
        "center": (cx, cy),
        "ground_point": dp.person_ground_point((x1, y1, x2, y2)),
        "confidence": conf,
        "label": "person",
    }


def vehicle(vid, cx, cy, conf=0.8):
    x1, y1, x2, y2 = cx - 40, cy - 25, cx + 40, cy + 25
    return {
        "id": vid,
        "bbox": (x1, y1, x2, y2),
        "center": (cx, cy),
        "ground_point": dp.vehicle_ground_point((x1, y1, x2, y2)),
        "confidence": conf,
        "label": "car",
    }


print("\n============================================================")
print("CIVICGUARD ISOLATED TEST HARNESS — EXECUTING IN SANDBOX")
print(f"Sandbox Location: {_sandbox_dir}")
print("============================================================\n")

# ============================================================
# TEST 0 — Backward compatibility: loading a legacy history file
# ============================================================

_legacy_records = [
    {
        "timestamp": "2026-08-01 10:15:00",
        "violation": "LITTERING",
        "confidence": 0.82,
        "risk": 70,
        "persistence": 12,
        "association": 0.6,
        "evidence": "evidence/garbage/20260801_101500.jpg",
    },
    {
        "timestamp": "2026-08-02 11:20:00",
        "violation": "TRESPASSING",
        "confidence": 0.9,
        "risk": 85,
        "persistence": 15,
        "evidence": "evidence/trespassing/20260802_112000.jpg",
    },
]

with open(dp.HISTORY_FILE, "w", encoding="utf-8") as _f:
    json.dump(_legacy_records, _f, indent=2)

dp.violation_history = dp.load_history()
dp._next_event_id, _backfilled = dp._backfill_missing_ids(dp.violation_history)

check("TEST 0a: Legacy history loads without crashing in sandbox", len(dp.violation_history) == 2)
check("TEST 0b: All legacy records preserved", len(dp.violation_history) == len(_legacy_records))
ids = [r.get("id") for r in dp.violation_history]
check("TEST 0c: Every record assigned unique integer id", all(isinstance(i, int) for i in ids) and len(set(ids)) == len(ids), f"ids={ids}")
check("TEST 0d: _next_event_id continues correctly", dp._next_event_id == max(ids) + 1)

# ============================================================
# TEST 1 — Garbage alone -> no littering verified
# ============================================================

reset_state()
frame_width = 640

for i in range(15):
    state = dp.process_garbage_relation(
        track_id=1, garbage_center=(300, 300), garbage_confidence=0.75,
        persons=[], frame_width=frame_width,
    )

check("TEST 1: Garbage alone never verifies", state["verified"] is False and len(dp.violation_history) == 0)

# ============================================================
# TEST 2 — Person briefly near garbage -> no verification
# ============================================================

reset_state()

for i in range(2):  # below MIN_ASSOCIATION_FRAMES (5)
    state = dp.process_garbage_relation(
        track_id=2, garbage_center=(300, 300), garbage_confidence=0.75,
        persons=[person(101, 305, 305)], frame_width=frame_width,
    )

check("TEST 2: Brief association alone never verifies", state["verified"] is False and len(dp.violation_history) == 0)

# ============================================================
# TEST 3 — Full littering sequence: associate, separate, stabilize, persist
# ============================================================

reset_state()
track_id = 3

for i in range(7):
    state = dp.process_garbage_relation(
        track_id=track_id, garbage_center=(300, 300), garbage_confidence=0.8,
        persons=[person(102, 305, 302)], frame_width=frame_width,
    )

assoc_ok = state["association_frames"] >= dp.MIN_ASSOCIATION_FRAMES
far_x = 300 + int(frame_width * dp.SEPARATION_DISTANCE_RATIO) + 50

for i in range(7):
    state = dp.process_garbage_relation(
        track_id=track_id, garbage_center=(300, 300), garbage_confidence=0.8,
        persons=[person(102, far_x, 300)], frame_width=frame_width,
    )

sep_ok = state["separation_frames"] >= dp.MIN_SEPARATION_FRAMES
stat_ok = state["stationary_frames"] >= dp.MIN_STATIONARY_FRAMES

time.sleep(dp.MIN_GARBAGE_PERSISTENCE + 0.1)
state = dp.process_garbage_relation(
    track_id=track_id, garbage_center=(300, 300), garbage_confidence=0.8,
    persons=[person(102, far_x, 300)], frame_width=frame_width,
)

verified_ok = state["verified"] is True and state["littering_verified_this_frame"] is True

if state["littering_verified_this_frame"]:
    avg_conf = sum(state["confidence_history"]) / len(state["confidence_history"])
    assoc_score = min(state["association_frames"] / 20.0, 1.0)
    risk = dp.calculate_risk(avg_conf, state["stationary_frames"], assoc_score)
    dp.create_verified_event(
        violation="LITTERING", category="garbage", confidence=avg_conf, risk=risk,
        frame=blank_frame(), bbox=(280, 280, 320, 320),
        persistence=state["stationary_frames"], association=assoc_score, evidence_dir="garbage",
    )

event_created = len(dp.violation_history) == 1 and dp.violation_history[0]["violation"] == "LITTERING"
evidence_saved = event_created and dp.violation_history[0]["evidence"] and os.path.exists(dp.violation_history[0]["evidence"])

check("TEST 3a: Association stage reached", assoc_ok)
check("TEST 3b: Separation stage reached", sep_ok)
check("TEST 3c: Stability stage reached", stat_ok)
check("TEST 3d: LITTERING VERIFIED after full sequence", verified_ok)
check("TEST 3e: Verified event written to history + evidence saved in sandbox", event_created and evidence_saved)

# ============================================================
# TEST 4 — Person outside trespass polygon -> no trespassing
# ============================================================

reset_state()

for i in range(15):
    p = person(201, 20, 20)
    inside = dp.point_in_zone(p["ground_point"], dp.TRESPASS_ZONE)
    verified_now, entry = dp.update_zone_track(dp.trespass_tracks, p["id"], inside, p["confidence"], None)

check("TEST 4: Person outside polygon never verifies", inside is False and entry["frames_inside"] == 0 and len(dp.violation_history) == 0)

# ============================================================
# TEST 5 — Person briefly inside trespass polygon -> no verification
# ============================================================

reset_state()

for i in range(3):
    p = person(202, 150, 260)
    inside = dp.point_in_zone(p["ground_point"], dp.TRESPASS_ZONE)
    verified_now, entry = dp.update_zone_track(dp.trespass_tracks, p["id"], inside, p["confidence"], None)

check("TEST 5: Brief polygon entry never verifies", inside is True and verified_now is False and len(dp.violation_history) == 0)

# ============================================================
# TEST 6 — Person persists inside trespass polygon -> VERIFIED
# ============================================================

reset_state()

for i in range(dp.VERIFY_FRAMES + 2):
    p = person(203, 150, 260)
    inside = dp.point_in_zone(p["ground_point"], dp.TRESPASS_ZONE)
    verified_now, entry = dp.update_zone_track(dp.trespass_tracks, p["id"], inside, p["confidence"], None)
    if verified_now:
        avg_conf = sum(entry["confidence_history"]) / len(entry["confidence_history"])
        risk = dp.calculate_risk(avg_conf, entry["frames_inside"], context_score=1.0)
        dp.create_verified_event(
            violation="TRESPASSING", category="trespassing", confidence=avg_conf, risk=risk,
            frame=blank_frame(), bbox=p["bbox"], persistence=entry["frames_inside"],
            association=None, evidence_dir="trespassing",
        )
        break

event_ok = len(dp.violation_history) == 1 and dp.violation_history[0]["violation"] == "TRESPASSING"
no_assoc_field = "association" not in dp.violation_history[0] if event_ok else False

check("TEST 6a: Sustained polygon presence -> TRESPASSING VERIFIED", verified_now and event_ok)
check("TEST 6b: Trespassing event correctly omits association", no_assoc_field)

# ============================================================
# TEST 7 — Vehicle briefly crosses no-parking polygon -> no verification
# ============================================================

reset_state()

for i in range(4):
    v = vehicle(301, 480, 275)
    inside = dp.point_in_zone(v["ground_point"], dp.NO_PARKING_ZONE)
    verified_now, entry = dp.update_zone_track(dp.nopark_tracks, v["id"], inside, v["confidence"], None)

check("TEST 7: Vehicle briefly crossing zone never verifies", inside is True and verified_now is False and len(dp.violation_history) == 0)

# ============================================================
# TEST 8 — Vehicle persists inside no-parking polygon -> VERIFIED
# ============================================================

reset_state()

for i in range(dp.VERIFY_FRAMES + 2):
    v = vehicle(302, 480, 275)
    inside = dp.point_in_zone(v["ground_point"], dp.NO_PARKING_ZONE)
    verified_now, entry = dp.update_zone_track(dp.nopark_tracks, v["id"], inside, v["confidence"], None)
    if verified_now:
        avg_conf = sum(entry["confidence_history"]) / len(entry["confidence_history"])
        risk = dp.calculate_risk(avg_conf, entry["frames_inside"], context_score=1.0)
        dp.create_verified_event(
            violation="NO PARKING", category="noparking", confidence=avg_conf, risk=risk,
            frame=blank_frame(), bbox=v["bbox"], persistence=entry["frames_inside"],
            association=None, evidence_dir="noparking",
        )
        break

event_ok8 = len(dp.violation_history) == 1 and dp.violation_history[0]["violation"] == "NO PARKING"
check("TEST 8: Sustained polygon presence -> NO PARKING VERIFIED", verified_now and event_ok8)

# ============================================================
# TEST 9 — Continuous violation does not spam; exit + reentry creates new event
# ============================================================

reset_state()
event_count_after_first = None

for i in range(dp.VERIFY_FRAMES + 40):
    v = vehicle(303, 480, 275)
    inside = dp.point_in_zone(v["ground_point"], dp.NO_PARKING_ZONE)
    verified_now, entry = dp.update_zone_track(dp.nopark_tracks, v["id"], inside, v["confidence"], None)
    if verified_now:
        avg_conf = sum(entry["confidence_history"]) / len(entry["confidence_history"])
        risk = dp.calculate_risk(avg_conf, entry["frames_inside"], context_score=1.0)
        dp.create_verified_event(
            violation="NO PARKING", category="noparking", confidence=avg_conf, risk=risk,
            frame=blank_frame(), bbox=v["bbox"], persistence=entry["frames_inside"],
            association=None, evidence_dir="noparking",
        )
        if event_count_after_first is None:
            event_count_after_first = len(dp.violation_history)

check("TEST 9a: No duplicate event spam for continuous presence", len(dp.violation_history) == 1 == event_count_after_first)

# Exit zone for 3 frames
for i in range(3):
    dp.update_zone_track(dp.nopark_tracks, 303, False, 0.8, None)

# Re-enter zone
for i in range(dp.VERIFY_FRAMES + 2):
    v = vehicle(303, 480, 275)
    inside = dp.point_in_zone(v["ground_point"], dp.NO_PARKING_ZONE)
    verified_now, entry = dp.update_zone_track(dp.nopark_tracks, v["id"], inside, v["confidence"], None)
    if verified_now:
        avg_conf = sum(entry["confidence_history"]) / len(entry["confidence_history"])
        risk = dp.calculate_risk(avg_conf, entry["frames_inside"], context_score=1.0)
        dp.create_verified_event(
            violation="NO PARKING", category="noparking", confidence=avg_conf, risk=risk,
            frame=blank_frame(), bbox=v["bbox"], persistence=entry["frames_inside"],
            association=None, evidence_dir="noparking",
        )
        break

check("TEST 9b: Exit + re-entry creates second verified event", len(dp.violation_history) == 2)

# ============================================================
# TEST 10 — Dashboard API reflects verified events (authenticated)
# ============================================================

dp.auth.init_auth_db()
dp.auth.create_user("testadmin", "StrongAdminPass1!", role="admin")
dp.auth.create_user("testviewer", "StrongViewerPass1!", role="operator")


def extract_csrf(html_text):
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_text)
    if not m:
        m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html_text)
    return m.group(1) if m else ""


def login_as(c, username, password, next_path=None):
    login_page = c.get("/login" + (f"?next={next_path}" if next_path else ""))
    token = extract_csrf(login_page.get_data(as_text=True))
    resp = c.post(
        "/login",
        data={"csrf_token": token, "username": username, "password": password, "next": next_path or "/"},
        follow_redirects=False,
    )
    return resp, token


client = dp.app.test_client()
_login_resp, _ = login_as(client, "testadmin", "StrongAdminPass1!")
home_resp = client.get("/")
admin_csrf = extract_csrf(home_resp.get_data(as_text=True))

resp = client.get("/api/status")
data = resp.get_json()

check("TEST 10a: Active event populated", dp.active_event is not None and dp.active_event["violation"] == "NO PARKING")
check("TEST 10b: /api/status counts match", data["counts"]["noparking"] == 2)
check("TEST 10c: /api/status last_event_id matches", data["last_event_id"] == dp.violation_history[-1]["id"])

events_resp = client.get("/api/events")
events_data = events_resp.get_json()
check("TEST 10d: Violations table HTML fragment rendered", "NO PARKING" in events_data["violations_table_html"])
check("TEST 10e: Evidence gallery fragment rendered", "evidence-card" in events_data["evidence_gallery_html"])

# ============================================================
# TEST 11 — Bounding box aware distance for tall persons
# ============================================================

reset_state()
tall_person_bbox = (280, 150, 340, 430)
tall_person_center = ((280 + 340) // 2, (150 + 430) // 2)
garbage_near_feet = (345, 420)

old_dist = dp.distance(garbage_near_feet, tall_person_center)
new_dist = dp.point_to_bbox_distance(garbage_near_feet, tall_person_bbox)
threshold = frame_width * dp.PERSON_GARBAGE_DISTANCE_RATIO

check("TEST 11a: Geometry confirms bbox-distance superiority", old_dist > threshold and new_dist <= threshold)

tall_p = {
    "id": 401, "bbox": tall_person_bbox, "center": tall_person_center,
    "ground_point": dp.person_ground_point(tall_person_bbox), "confidence": 0.85, "label": "person",
}

for i in range(dp.MIN_ASSOCIATION_FRAMES + 2):
    state = dp.process_garbage_relation(
        track_id=11, garbage_center=garbage_near_feet, garbage_confidence=0.8,
        persons=[tall_p], frame_width=frame_width,
    )

check("TEST 11b: Association successfully accumulates", state["association_frames"] >= dp.MIN_ASSOCIATION_FRAMES)

# ============================================================
# TEST 12 — Sustained holding of garbage never verifies littering
# ============================================================

reset_state()
holder = person(501, 305, 302)

for i in range(40):
    state = dp.process_garbage_relation(
        track_id=12, garbage_center=(300, 300), garbage_confidence=0.8,
        persons=[holder], frame_width=frame_width,
    )

check("TEST 12: Continuous holding never verifies littering", state["verified"] is False and state["separation_frames"] == 0 and len(dp.violation_history) == 0)

# ============================================================
# TEST 13 — Zone Calibration API (in sandbox)
# ============================================================

reset_state()
new_polygon = [[10, 10], [250, 10], [250, 250], [10, 250]]

zone_post = client.post("/api/zones", json={"trespass_zone": new_polygon}, headers={"X-CSRFToken": admin_csrf})
zone_post_data = zone_post.get_json()

check("TEST 13a: Valid zone POST returns 200 ok", zone_post.status_code == 200 and zone_post_data.get("ok") is True)
check("TEST 13b: Live polygon updated in memory", dp.TRESPASS_ZONE.tolist() == new_polygon)
check("TEST 13c: Polygon persisted into sandbox config file", os.path.exists(dp.ZONES_CONFIG_FILE))

bad_post = client.post("/api/zones", json={"trespass_zone": [[1, 1], [2, 2]]}, headers={"X-CSRFToken": admin_csrf})
check("TEST 13d: Invalid polygon (<3 vertices) rejected with 400", bad_post.status_code == 400)

# ============================================================
# TEST 14 — (PHASE 1) Legacy Record Normalization
# ============================================================

legacy_sample_1 = {"timestamp": "2026-08-20 11:14:49", "type": "trespassing", "confidence": 0.901, "risk": 81, "id": 1}
norm_1 = dp.normalize_event_record(legacy_sample_1)
check("TEST 14a: Legacy 'type: trespassing' mapped to violation & category", norm_1["violation"] == "TRESPASSING" and norm_1["category"] == "trespassing")

legacy_sample_2 = {"timestamp": "2026-08-20 11:14:55", "type": "garbage", "confidence": 0.817, "risk": 80, "id": 3}
norm_2 = dp.normalize_event_record(legacy_sample_2)
check("TEST 14b: Legacy 'type: garbage' mapped to LITTERING & garbage", norm_2["violation"] == "LITTERING" and norm_2["category"] == "garbage")

legacy_sample_3 = {"timestamp": "2026-08-21 09:41:30", "violation": "TRESPASSING", "confidence": 0.712, "risk": 72, "evidence": "evidence/trespassing/20260821_094130.jpg", "id": 6}
norm_3 = dp.normalize_event_record(legacy_sample_3)
check("TEST 14c: Missing category automatically derived from violation", norm_3["category"] == "trespassing" and norm_3["evidence_filename"] == "20260821_094130.jpg")

# ============================================================
# TEST 15 — (PHASE 1) Windows & POSIX Evidence Path Resolution
# ============================================================

windows_path_event = {
    "violation": "TRESPASSING",
    "category": "trespassing",
    "evidence": "evidence\\trespassing\\20260821_094130_322197.jpg",
}
windows_url = dp.template_evidence_url(windows_path_event)
check("TEST 15a: Windows backslash path correctly resolved to URL", windows_url == "/evidence/trespassing/20260821_094130_322197.jpg", f"url={windows_url}")

posix_path_event = {
    "violation": "LITTERING",
    "category": "garbage",
    "evidence": "evidence/garbage/20260825_093321_937991.jpg",
}
posix_url = dp.template_evidence_url(posix_path_event)
check("TEST 15b: POSIX forward-slash path correctly resolved to URL", posix_url == "/evidence/garbage/20260825_093321_937991.jpg", f"url={posix_url}")

win_filename = dp.template_evidence_filename("evidence\\noparking\\20260902_163957.jpg")
check("TEST 15c: template_evidence_filename extracts clean filename from Windows path", win_filename == "20260902_163957.jpg")

# ============================================================
# TEST 16 — (PHASE 1) Atomic Persistence Safety
# ============================================================

test_target_file = os.path.join(_sandbox_dir, "test_atomic.json")
test_payload = {"system": "CivicGuard", "active": True, "count": 42}

atomic_ok = dp.atomic_json_dump(test_target_file, test_payload)
check("TEST 16a: atomic_json_dump writes valid JSON", atomic_ok and os.path.exists(test_target_file))

with open(test_target_file, "r", encoding="utf-8") as _f:
    read_back = json.load(_f)
check("TEST 16b: Atomic file content matches written data", read_back == test_payload)

# Verify no leftover temp files exist in sandbox
temp_leftovers = [f for f in os.listdir(_sandbox_dir) if ".tmp_" in f]
check("TEST 16c: Atomic write cleans up all temporary files", len(temp_leftovers) == 0, f"leftovers={temp_leftovers}")

# ============================================================
# TEST 17 — (PHASE 1) Evidence Route Security & Traversal Resistance
# ============================================================

# Create a sample evidence image in sandbox
sample_img_path = os.path.join(_sandbox_dir, "evidence", "trespassing", "sample.jpg")
with open(sample_img_path, "wb") as _f:
    _f.write(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xdb")

valid_req = client.get("/evidence/trespassing/sample.jpg")
check("TEST 17a: Authorized evidence category request succeeds", valid_req.status_code == 200)
valid_req.close()

invalid_cat = client.get("/evidence/unauthorized_cat/sample.jpg")
check("TEST 17b: Unauthorized evidence category blocked with 404", invalid_cat.status_code == 404)
invalid_cat.close()

traversal_req = client.get("/evidence/trespassing/../violation_history.json")
check("TEST 17c: Directory traversal attempt blocked with 404", traversal_req.status_code == 404)
traversal_req.close()

# ============================================================
# TEST 18 — Route Protection (Unauthenticated Rejected)
# ============================================================

anon = dp.app.test_client()
anon_home = anon.get("/", follow_redirects=False)
check("TEST 18a: Unauthenticated GET / redirects to /login", anon_home.status_code == 302 and "/login" in (anon_home.headers.get("Location") or ""))

anon_api = anon.get("/api/status", headers={"Accept": "application/json"})
check("TEST 18b: Unauthenticated /api/status returns 401 JSON", anon_api.status_code == 401 and anon_api.get_json().get("ok") is False)

anon_feed = anon.get("/video_feed")
check("TEST 18c: Unauthenticated /video_feed rejected with 401", anon_feed.status_code == 401)
anon_feed.close()

anon_ev = anon.get("/evidence/trespassing/sample.jpg")
check("TEST 18d: Unauthenticated /evidence/* rejected with 401", anon_ev.status_code == 401)
anon_ev.close()

csrf_less = client.post("/start", json={"source_type": "webcam"})
check("TEST 18e: CSRF-less POST /start rejected with 403", csrf_less.status_code == 403)

# ============================================================
# TEST 19 — Open-Redirect Protection on Login `next`
# ============================================================

evil_client = dp.app.test_client()
r_ext, _ = login_as(evil_client, "testadmin", "StrongAdminPass1!", next_path="https://evil.example/steal")
check("TEST 19a: External `next` URL blocked (redirects to /)", r_ext.status_code == 302 and r_ext.headers.get("Location", "").endswith("/"))

evil_client2 = dp.app.test_client()
r_proto, _ = login_as(evil_client2, "testadmin", "StrongAdminPass1!", next_path="//evil.example/steal")
check("TEST 19b: Protocol-relative `next` URL blocked", r_proto.status_code == 302 and r_proto.headers.get("Location", "").endswith("/"))

# ============================================================
# TEST 20 — Brute-Force Lockout & Auth Audit Log (No Passwords)
# ============================================================

bf_client = dp.app.test_client()
bf_page = bf_client.get("/login")
bf_csrf = extract_csrf(bf_page.get_data(as_text=True))
bad_codes = []
for _ in range(6):
    r_bad = bf_client.post(
        "/login",
        data={"csrf_token": bf_csrf, "username": "testviewer", "password": "WrongPassword99!"},
        follow_redirects=False,
    )
    bad_codes.append(r_bad.status_code)

check("TEST 20a: Repeated failed logins trigger 429 lockout", bad_codes[:5] == [401, 401, 401, 401, 401] and bad_codes[5] == 429, f"codes={bad_codes}")

audit_txt = open(dp.auth.get_auth_log_path(), "r", encoding="utf-8").read()
check("TEST 20b: Audit log records LOGIN_FAILED & LOGIN_LOCKED without passwords", "LOGIN_FAILED" in audit_txt and "LOGIN_LOCKED" in audit_txt and "WrongPassword99!" not in audit_txt and "StrongAdminPass1!" not in audit_txt)

dp.auth.unlock_user_attempts("testviewer")

# ============================================================
# TEST 21 — Cookie Hardening, Security Headers & Session Revocation
# ============================================================

dp.auth.create_user("testsess", "StrongSessPass1!", role="admin")
sess_client = dp.app.test_client()
s_login, _ = login_as(sess_client, "testsess", "StrongSessPass1!")
set_cookie = s_login.headers.get("Set-Cookie", "")
check("TEST 21a: Session cookie sets HttpOnly and SameSite=Lax", "HttpOnly" in set_cookie and "SameSite=Lax" in set_cookie)

s_home = sess_client.get("/")
check("TEST 21b: Security headers present (X-Frame-Options, nosniff, strict script CSP)",
      s_home.headers.get("X-Frame-Options") == "DENY"
      and s_home.headers.get("X-Content-Type-Options") == "nosniff"
      and "script-src 'self'" in (s_home.headers.get("Content-Security-Policy") or ""))

s_csrf = extract_csrf(s_home.get_data(as_text=True))
# Save cookie value before logout to verify server-side session_version revocation
old_cookie_hdr = [c.value for c in sess_client._cookies.values()] if hasattr(sess_client, "_cookies") else []
s_logout = sess_client.post("/logout", data={"csrf_token": s_csrf}, follow_redirects=False)
check("TEST 21c: POST /logout redirects to /login and clears session", s_logout.status_code == 302 and "/login" in (s_logout.headers.get("Location") or ""))
after_logout = sess_client.get("/api/status", headers={"Accept": "application/json"})
check("TEST 21d: Accessing API after logout returns 401", after_logout.status_code == 401)

# ============================================================
# TEST 22 — Role-Based Access Control (Operator vs Admin)
# ============================================================

op_client = dp.app.test_client()
login_as(op_client, "testviewer", "StrongViewerPass1!")
op_home = op_client.get("/")
op_csrf = extract_csrf(op_home.get_data(as_text=True))

check("TEST 22a: Operator can read dashboard & /api/me", op_home.status_code == 200 and op_client.get("/api/me").get_json()["user"]["role"] == "operator")
check("TEST 22b: Operator blocked (403) from POST /start", op_client.post("/start", json={"source_type": "webcam"}, headers={"X-CSRFToken": op_csrf}).status_code == 403)
check("TEST 22c: Operator blocked (403) from POST /api/zones", op_client.post("/api/zones", json={"trespass_zone": new_polygon}, headers={"X-CSRFToken": op_csrf}).status_code == 403)
check("TEST 22d: Operator blocked (403) from /admin/users", op_client.get("/admin/users").status_code == 403)

# ============================================================
# TEST 23 — UI API Contracts (/api/cameras, /api/analytics/timeline, POST /start validation)
# ============================================================

cams_json = client.get("/api/cameras").get_json()
check("TEST 23a: /api/cameras exposes both 'cameras' and 'streams'", isinstance(cams_json.get("cameras"), list) and len(cams_json["cameras"]) > 0 and "streams" in cams_json)

tl_json = client.get("/api/analytics/timeline").get_json()
check("TEST 23b: /api/analytics/timeline returns real summary and timeline", "summary" in tl_json and isinstance(tl_json.get("timeline"), list))

bad_fps = client.post("/start", json={"source_type": "stream", "source_url": "https://example.com/live.m3u8", "fps_cap": "notanint"}, headers={"X-CSRFToken": admin_csrf, "Accept": "application/json"})
check("TEST 23c: POST /start with invalid fps_cap returns 400 JSON", bad_fps.status_code == 400 and bad_fps.get_json().get("ok") is False)

missing_file = client.post("/start", json={"source_type": "file", "source_url": ""}, headers={"X-CSRFToken": admin_csrf, "Accept": "application/json"})
check("TEST 23d: POST /start with empty file path returns 400 JSON", missing_file.status_code == 400 and missing_file.get_json().get("ok") is False)

# ============================================================
# TEST 24 — No-Parking Stationary vs Moving Vehicle Verification
# ============================================================

reset_state()
# Moving vehicle crossing NO_PARKING_ZONE (35px step > STATIONARY_MOVEMENT_PIXELS=25)
for step in range(dp.VERIFY_FRAMES + 5):
    cx = 400 + step * 35
    if cx > 580:
        cx = 400 + (step % 5) * 35
    v_mov = vehicle(901, cx, 275)
    inside = dp.point_in_zone(v_mov["ground_point"], dp.NO_PARKING_ZONE)
    verified_now, entry_mov = dp.update_zone_track(
        dp.nopark_tracks, v_mov["id"], inside, v_mov["confidence"], None,
        reference_point=v_mov["ground_point"], require_stationary=True,
    )
check("TEST 24a: Moving vehicle with >25px displacement never verifies NO PARKING", entry_mov["verified"] is False)

# Stationary vehicle with small bounding-box jitter (<=6px) verifies once
reset_state()
verified_hits = 0
for step in range(dp.VERIFY_FRAMES + 5):
    jitter = (step % 3) * 2
    v_stat = vehicle(902, 480 + jitter, 275 + jitter)
    inside = dp.point_in_zone(v_stat["ground_point"], dp.NO_PARKING_ZONE)
    v_now, entry_stat = dp.update_zone_track(
        dp.nopark_tracks, v_stat["id"], inside, v_stat["confidence"], None,
        reference_point=v_stat["ground_point"], require_stationary=True,
    )
    if v_now:
        verified_hits += 1
check("TEST 24b: Stationary vehicle with small jitter verifies exactly once", verified_hits == 1 and entry_stat["verified"] is True)

# ============================================================
# TEST 25 — Path Sandboxing, SSRF Blocking & Credential Masking
# ============================================================

from backend.camera_manager import validate_video_file_path, validate_stream_url, sanitize_stream_url
import threading as _threading
import cv2 as _cv2

_, _, err_trav = validate_video_file_path("../../etc/passwd")
_, _, err_abs = validate_video_file_path(r"C:\Windows\System32\cmd.exe")
_, _, err_ext = validate_video_file_path("videos/readme.txt")
rel_ok, real_ok, err_ok = validate_video_file_path("videos/gate_sample.avi")
check("TEST 25a: Path traversal and outside paths rejected", bool(err_trav and err_abs and err_ext))
check("TEST 25b: Valid videos/ path accepted inside sandbox", err_ok is None and real_ok.startswith(os.path.realpath(_sandbox_dir)))

_, err_scheme = validate_stream_url("ftp://example.com/cam.m3u8")
_, err_loop = validate_stream_url("http://127.0.0.1:8080/video")
_, err_priv = validate_stream_url("http://192.168.1.10/live.m3u8")
_, err_meta = validate_stream_url("http://169.254.169.254/latest/meta-data")
safe_cred_url, err_cred = validate_stream_url("rtsp://admin:SuperSecret123@example.com:554/stream1")
check("TEST 25c: Disallowed schemes and private/loopback SSRF URLs blocked", bool(err_scheme and err_loop and err_priv and err_meta))
check("TEST 25d: Embedded stream credentials stripped cleanly", err_cred is None and "SuperSecret123" not in safe_cred_url and safe_cred_url == "rtsp://example.com:554/stream1")

# ============================================================
# TEST 26 — Multi-Camera Auth, CSRF, RBAC & Registry CRUD
# ============================================================

anon_client = dp.app.test_client()
unauth_wall = anon_client.get("/api/wall/status")
unauth_snap = anon_client.get("/api/cameras/cam_gate_north/snapshot.jpg")
check("TEST 26a: Unauthenticated wall API & snapshot rejected (401)", unauth_wall.status_code == 401 and unauth_snap.status_code == 401)

no_csrf_mon = client.post("/api/cameras/cam_gate_north/monitor", json={})
no_csrf_lay = op_client.post("/api/wall/layout", json={"layout": "2x2"})
check("TEST 26b: CSRF-less monitor & wall layout requests rejected (403)", no_csrf_mon.status_code == 403 and no_csrf_lay.status_code == 403)

check("TEST 26c: Operator blocked (403) from monitor switch, AI toggle & registry create", (
    op_client.post("/api/cameras/cam_gate_north/monitor", json={}, headers={"X-CSRFToken": op_csrf}).status_code == 403
    and op_client.post("/api/cameras/cam_gate_north/ai", json={"enabled": True}, headers={"X-CSRFToken": op_csrf}).status_code == 403
    and op_client.post("/api/cameras/registry", json={"id": "op_cam", "name": "Nope", "source_type": "webcam", "source_uri": "0"}, headers={"X-CSRFToken": op_csrf}).status_code == 403
))

op_lay_res = op_client.post("/api/wall/layout", json={"layout": "2x2", "slots": ["cam_id_jogja_margo", "cam_demo_jogja_margo", "", "", "", ""]}, headers={"X-CSRFToken": op_csrf})
adm_lay_res = client.post("/api/wall/layout", json={"layout": "spotlight", "slots": ["cam_demo_jogja_margo", "cam_id_jogja_teteg", "", "", "", ""]}, headers={"X-CSRFToken": admin_csrf})
check("TEST 26d: Per-user wall layout saved & isolated between Operator and Admin", (
    op_lay_res.status_code == 200 and adm_lay_res.status_code == 200
    and op_client.get("/api/wall/layout").get_json()["wall_prefs"]["layout"] == "2x2"
    and op_client.get("/api/wall/layout").get_json()["wall_prefs"]["slots"][:2] == ["cam_id_jogja_margo", "cam_demo_jogja_margo"]
    and client.get("/api/wall/layout").get_json()["wall_prefs"]["layout"] == "spotlight"
))

bad_reg = client.post("/api/cameras/registry", json={"id": "bad_cam", "name": "Bad", "source_type": "file", "source_uri": "../outside.avi"}, headers={"X-CSRFToken": admin_csrf})
good_reg = client.post("/api/cameras/registry", json={"id": "cam_test_custom", "name": "Test Custom", "source_type": "file", "source_uri": "videos/custom_test.avi", "fps_cap": 10}, headers={"X-CSRFToken": admin_csrf})
upd_reg = client.patch("/api/cameras/registry/cam_test_custom", json={"name": "Test Custom Renamed"}, headers={"X-CSRFToken": admin_csrf})
del_reg = client.delete("/api/cameras/registry/cam_test_custom", headers={"X-CSRFToken": admin_csrf})
check("TEST 26e: Admin camera registry CRUD + validation works cleanly", (
    bad_reg.status_code == 400 and good_reg.status_code == 201 and upd_reg.status_code == 200
    and upd_reg.get_json()["camera"]["name"] == "Test Custom Renamed" and del_reg.status_code == 200
))

# ============================================================
# TEST 27 — Budget Enforcement, 20x Switch Leak Check & Missing File
# ============================================================

def _make_sample_avi(filename):
    path = os.path.join(_sandbox_dir, "videos", filename)
    writer = _cv2.VideoWriter(path, _cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (320, 240))
    for i in range(12):
        frm = np.zeros((240, 320, 3), dtype=np.uint8)
        frm[:] = (20 + i * 10, 40, 60)
        writer.write(frm)
    writer.release()
    return path

_make_sample_avi("clip_a.avi")
_make_sample_avi("clip_b.avi")
_make_sample_avi("clip_c.avi")

for cid, fname in [("cam_a", "videos/clip_a.avi"), ("cam_b", "videos/clip_b.avi"), ("cam_c", "videos/clip_c.avi")]:
    client.post("/api/cameras/registry", json={"id": cid, "name": cid.upper(), "source_type": "file", "source_uri": fname, "fps_cap": 10}, headers={"X-CSRFToken": admin_csrf})

r_a = client.post("/api/cameras/cam_a/start", json={"mode": "ai_active"}, headers={"X-CSRFToken": admin_csrf})
r_b = client.post("/api/cameras/cam_b/start", json={"mode": "ai_active"}, headers={"X-CSRFToken": admin_csrf})
r_c_over = client.post("/api/cameras/cam_c/start", json={"mode": "ai_active"}, headers={"X-CSRFToken": admin_csrf})
r_c_swap = client.post("/api/cameras/cam_c/start", json={"mode": "ai_active", "swap_camera_id": "cam_a"}, headers={"X-CSRFToken": admin_csrf})
check("TEST 27a: MAX_ANALYZED_CAMERAS=2 enforced (409 when full) + atomic swap succeeds", (
    r_a.status_code == 200 and r_b.status_code == 200
    and r_c_over.status_code == 409 and r_c_swap.status_code == 200
    and set(dp.camera_manager.active_ai_camera_ids()) == {"cam_b", "cam_c"}
))

# Preview mode never fires detections/events
dp.camera_manager.set_camera_ai("cam_b", False)
dp.camera_manager.set_camera_ai("cam_c", False)
before_hist_len = len(dp.violation_history)
time.sleep(0.25)
check("TEST 27b: Preview cameras produce zero false violations", len(dp.violation_history) == before_hist_len)

# 20x rapid switch + stop thread leak check
baseline_threads = _threading.active_count()
switch_ok = True
for step_i in range(20):
    tgt = ("cam_a", "cam_b", "cam_c")[step_i % 3]
    sw = client.post(f"/api/cameras/{tgt}/monitor", json={}, headers={"X-CSRFToken": admin_csrf})
    if sw.status_code != 200:
        switch_ok = False
        break
dp.camera_manager.stop_all()
time.sleep(0.2)
worker_threads_left = [t for t in _threading.enumerate() if t.name.startswith("camera-worker-") and t.is_alive()]
check("TEST 27c: 20x monitor switching succeeds with 0 leaked camera worker threads", switch_ok and len(worker_threads_left) == 0)

# Missing file returns clean 404 without crash
missing_start = client.post("/api/cameras/cam_gate_north/start", json={"mode": "preview"}, headers={"X-CSRFToken": admin_csrf})
check("TEST 27d: Missing local video returns 404 VIDEO_MISSING cleanly", missing_start.status_code == 404)

# ============================================================
# TEST 28 — Per-Camera CV Isolation, Zones v2 & Concurrent Writes
# ============================================================

reset_state()
orig_g_fn, orig_pv_fn = dp.run_garbage_detection, dp.run_person_vehicle_detection
try:
    dp.run_garbage_detection = lambda frame, model=None: []
    dp.run_person_vehicle_detection = lambda frame, model=None: ([], [vehicle(777, 480, 275)])

    ctx_iso_a = {
        "camera_id": "cam_a", "camera_name": "Gate North",
        "garbage_tracks": {}, "trespass_tracks": {}, "nopark_tracks": {},
        "last_garbage_save": 0.0, "last_trespass_save": 0.0, "last_nopark_save": 0.0,
        "garbage_model": object(), "coco_model": object(),
        "zones": {"trespass_zone": dp.TRESPASS_ZONE.copy(), "no_parking_zone": dp.NO_PARKING_ZONE.copy()},
    }
    ctx_iso_b = {
        "camera_id": "cam_b", "camera_name": "Plaza East",
        "garbage_tracks": {}, "trespass_tracks": {}, "nopark_tracks": {},
        "last_garbage_save": 0.0, "last_trespass_save": 0.0, "last_nopark_save": 0.0,
        "garbage_model": object(), "coco_model": object(),
        "zones": {"trespass_zone": dp.TRESPASS_ZONE.copy(), "no_parking_zone": dp.NO_PARKING_ZONE.copy()},
    }
    blank_iso = np.zeros((480, 640, 3), dtype=np.uint8)
    for _ in range(dp.VERIFY_FRAMES + 1):
        dp.process_frame(blank_iso, ctx=ctx_iso_a)

    check("TEST 28a: Camera A violation tags camera_id/name & keeps Camera B isolated", (
        len(dp.violation_history) == 1
        and dp.violation_history[0].get("camera_id") == "cam_a"
        and dp.violation_history[0].get("camera_name") == "Gate North"
        and len(ctx_iso_b["nopark_tracks"]) == 0
    ))
finally:
    dp.run_garbage_detection, dp.run_person_vehicle_detection = orig_g_fn, orig_pv_fn

# Per-camera zone v2 calibration does not clobber global TRESPASS_ZONE
orig_global_t = dp.TRESPASS_ZONE.copy()
z_cam_res = client.post("/api/zones", json={"camera_id": "cam_a", "reference_width": 640, "reference_height": 480, "trespass_zone": [[10, 10], [200, 10], [200, 200]]}, headers={"X-CSRFToken": admin_csrf})
scaled_z = dp.get_zones_for_camera("cam_a", 1280, 960)
check("TEST 28b: Per-camera zones save & scale proportionally without changing global default", (
    z_cam_res.status_code == 200
    and np.array_equal(dp.TRESPASS_ZONE, orig_global_t)
    and int(scaled_z["trespass_zone"][1][0]) == 400
))

# Concurrent create_verified_event writes across 2 cameras
ev_count_before = len(dp.violation_history)
def _concurrent_ev(cid):
    for j in range(3):
        dp.create_verified_event("TRESPASSING", "trespassing", 0.9, 85, np.zeros((100, 100, 3), dtype=np.uint8), (10, 10, 50, 50), 10, evidence_dir="trespassing", camera_id=cid, camera_name=cid)
t1 = _threading.Thread(target=_concurrent_ev, args=("cam_a",))
t2 = _threading.Thread(target=_concurrent_ev, args=("cam_b",))
t1.start(); t2.start(); t1.join(); t2.join()
check("TEST 28c: Concurrent multi-camera ledger & evidence writes preserve integrity", len(dp.violation_history) == ev_count_before + 6 and len(dp.load_history()) == len(dp.violation_history))

# ============================================================
# TEST 29 — VideoSource Reconnect State Preservation
# ============================================================

from backend.video_source import VideoSource, SOURCE_STREAM
vs_reconn = VideoSource(source_type=SOURCE_STREAM, source_uri="https://example.com/live.m3u8", reconnect_interval=0.01, max_reconnects=2)
vs_reconn._connect = lambda preserve_reconnect_state=False: False
ok_r1, _ = vs_reconn._handle_stream_failure()
st_after_1 = vs_reconn.status
ok_r2, _ = vs_reconn._handle_stream_failure()
ok_r3, _ = vs_reconn._handle_stream_failure()
st_after_exhaust = vs_reconn.status
check("TEST 29: VideoSource holds RECONNECTING during retries then becomes ERROR on exhaustion", (
    (not ok_r1) and st_after_1 == "RECONNECTING" and (not ok_r3) and st_after_exhaust == "ERROR"
))

# ============================================================
# TEST 30 — /api/wall/status Contract & Cache-Busted Assets
# ============================================================

ws_res = client.get("/api/wall/status?visible=0")
ws_json = ws_res.get_json() or {}
home_html = client.get("/").get_data(as_text=True)
check("TEST 30a: /api/wall/status returns cameras, budget, telemetry & prefs", (
    ws_res.status_code == 200 and isinstance(ws_json.get("cameras"), list)
    and "max_analyzed_cameras" in ws_json and "telemetry" in ws_json and "wall_prefs" in ws_json
))
check("TEST 30b: Dashboard HTML renders Camera Wall and cache-busted static assets (?v=)", (
    'id="camera-wall-root"' in home_html and "/static/js/wall.js?v=" in home_html and "/static/css/pages.css?v=" in home_html
))

# ============================================================
# TEST 31 — Default 6 Live CCTV Seeding, Saved Prefs Priority & Wall Reset
# ============================================================

_fresh_op, _fresh_err = dp.auth.create_user("fresh_viewer", "FreshPass123!", role="operator")
assert _fresh_op is not None, _fresh_err
_fresh_client = dp.app.test_client()
_fresh_login_csrf = extract_csrf(_fresh_client.get("/login").get_data(as_text=True))
_fresh_client.post("/login", data={"username": "fresh_viewer", "password": "FreshPass123!", "csrf_token": _fresh_login_csrf}, follow_redirects=True)
_fresh_csrf = extract_csrf(_fresh_client.get("/").get_data(as_text=True))

_all_cams_now = dp.camera_manager.list_cameras(include_uri=True)
_expected_6 = [c["id"] for c in _all_cams_now[:6]]
_fresh_ws = _fresh_client.get("/api/wall/status?visible=0").get_json()
_fresh_slots = _fresh_ws["wall_prefs"]["slots"]
check("TEST 31a: New user first login auto-assigns 6 default public live CCTV cameras", (
    len(_expected_6) == 6
    and all(c.get("source_type") == "stream" for c in _all_cams_now[:6])
    and _fresh_slots == _expected_6
))

_custom_slots = [_expected_6[2], _expected_6[0], "", "", "", ""]
_fresh_client.post("/api/wall/layout", json={"slots": _custom_slots}, headers={"X-CSRFToken": _fresh_csrf})
_after_save = _fresh_client.get("/api/wall/status?visible=0").get_json()["wall_prefs"]["slots"]
check("TEST 31b: Per-user saved layout overrides auto-seeded defaults", _after_save == _custom_slots)

_orig_visible_fn = dp.camera_manager.on_wall_visible
dp.camera_manager.on_wall_visible = lambda *a, **kw: None
try:
    _reset_res = _fresh_client.post("/api/wall/reset", json={}, headers={"X-CSRFToken": _fresh_csrf})
finally:
    dp.camera_manager.on_wall_visible = _orig_visible_fn
_reset_json = _reset_res.get_json() or {}
check("TEST 31c: POST /api/wall/reset restores first 6 default cameras", (
    _reset_res.status_code == 200 and _reset_json.get("ok") is True
    and _reset_json.get("wall_prefs", {}).get("slots") == _expected_6
))

# ============================================================
# TEST 32 — Non-Admin Raw Stream URL Redaction
# ============================================================

_op_wall = op_client.get("/api/wall/status?visible=0").get_json()
_op_cams = op_client.get("/api/cameras").get_json()
_op_reg = op_client.get("/api/cameras/registry").get_json()
_op_src = op_client.get("/api/source").get_json()
_adm_wall = client.get("/api/wall/status?visible=0").get_json()
_op_stream_urls = [c.get("source_uri", "") for c in _op_wall.get("cameras", []) if c.get("source_type") == "stream"]
_op_preset_urls = [s.get("url", "") for s in _op_cams.get("streams", [])]
_op_reg_urls = [c.get("source_uri", "") for c in _op_reg.get("cameras", []) if c.get("source_type") == "stream"]
_adm_stream_urls = [c.get("source_uri", "") for c in _adm_wall.get("cameras", []) if c.get("source_type") == "stream"]
check("TEST 32: Non-admin API payloads redact stream URLs while Admin sees sanitized URLs", (
    all(u == "" for u in _op_stream_urls)
    and all(u == "" for u in _op_preset_urls)
    and all(u == "" for u in _op_reg_urls)
    and _op_src.get("source_url", "") == ""
    and any(u.startswith("https://") for u in _adm_stream_urls)
))

# ============================================================
# TEST 33 — Strict Per-Camera Uncalibrated Zones (Zero Global Bleed)
# ============================================================

reset_state()
_uncal_cam_id = _expected_6[0]
_z_uncal_dict = dp.get_zones_for_camera(_uncal_cam_id)
_z_uncal_api = client.get(f"/api/zones?camera_id={_uncal_cam_id}").get_json()

orig_g_fn2, orig_pv_fn2 = dp.run_garbage_detection, dp.run_person_vehicle_detection
try:
    dp.run_garbage_detection = lambda frame, model=None: []
    dp.run_person_vehicle_detection = lambda frame, model=None: (
        [person(501, 200, 300)],
        [vehicle(502, 480, 275)],
    )
    _ctx_uncal = {
        "camera_id": _uncal_cam_id, "camera_name": "Uncalibrated Test Cam",
        "garbage_tracks": {}, "trespass_tracks": {}, "nopark_tracks": {},
        "last_garbage_save": 0.0, "last_trespass_save": 0.0, "last_nopark_save": 0.0,
        "garbage_model": object(), "coco_model": object(),
        "zones": None,
    }
    _blank_u = np.zeros((480, 640, 3), dtype=np.uint8)
    for _ in range(dp.VERIFY_FRAMES + 2):
        dp.process_frame(_blank_u, ctx=_ctx_uncal)
finally:
    dp.run_garbage_detection, dp.run_person_vehicle_detection = orig_g_fn2, orig_pv_fn2

check("TEST 33: New uncalibrated camera returns no zones & produces 0 false Trespass/No-Parking alerts", (
    _z_uncal_dict.get("configured") is False
    and _z_uncal_dict.get("trespass_zone") is None
    and _z_uncal_dict.get("no_parking_zone") is None
    and _z_uncal_api.get("configured") is False
    and _z_uncal_api.get("trespass_zone") == []
    and _z_uncal_api.get("no_parking_zone") == []
    and len(dp.violation_history) == 0
))

# ============================================================
# TEST 34 — Visibility Pause, Idle Reaper, Logout Cleanup & HTTP 403 BLOCKED State
# ============================================================

_make_sample_avi("vis_a.avi")
_make_sample_avi("vis_b.avi")
client.post("/api/cameras/registry", json={"id": "cam_vis_a", "name": "Vis A", "source_type": "file", "source_uri": "videos/vis_a.avi", "fps_cap": 10}, headers={"X-CSRFToken": admin_csrf})
client.post("/api/cameras/registry", json={"id": "cam_vis_b", "name": "Vis B", "source_type": "file", "source_uri": "videos/vis_b.avi", "fps_cap": 10}, headers={"X-CSRFToken": admin_csrf})

dp.camera_manager.on_wall_visible("user:999", ["cam_vis_a", "cam_vis_b"])
time.sleep(0.35)
_p_va = dp.camera_manager.get_pipeline("cam_vis_a")
_p_vb = dp.camera_manager.get_pipeline("cam_vis_b")
_started_both = (_p_va.mode == "preview" and _p_vb.mode == "preview")

dp.camera_manager.on_wall_hidden("user:999")
_stopped_on_hide = (_p_va.mode == "off" and _p_vb.mode == "off")

dp.camera_manager.on_wall_visible("user:999", ["cam_vis_a"])
time.sleep(0.2)
dp.camera_manager.reap_idle_viewers(idle_seconds=-1.0)
_stopped_on_reap = (_p_va.mode == "off")

dp.camera_manager.on_wall_visible("user:999", ["cam_vis_b"])
time.sleep(0.2)
dp.camera_manager.on_viewer_left("user:999")
_stopped_on_logout = (_p_vb.mode == "off")

_vis_unauth = anon_client.post("/api/wall/visibility", json={"visible": False})
_vis_nocsrf = _fresh_client.post("/api/wall/visibility", json={"visible": False})
_vis_ok = _fresh_client.post("/api/wall/visibility", json={"visible": False}, headers={"X-CSRFToken": _fresh_csrf})

from types import SimpleNamespace
import subprocess as _subproc
from backend.video_source import FFmpegVideoCapture
_orig_subproc_run = _subproc.run
_subproc.run = lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="https error 403 Forbidden\n")
try:
    _vs_blk = VideoSource(source_type=SOURCE_STREAM, source_uri="https://example.com/blocked.m3u8", reconnect_interval=0.01, max_reconnects=1)
    _blk_opened = _vs_blk.open()
    _ff_blk = FFmpegVideoCapture("https://example.com/blocked.m3u8")
finally:
    _subproc.run = _orig_subproc_run

_vis_unauth_detail = f"started={_started_both} hide={_stopped_on_hide} reap={_stopped_on_reap} logout={_stopped_on_logout} unauth={_vis_unauth.status_code} nocsrf={_vis_nocsrf.status_code} ok={_vis_ok.status_code}"
check("TEST 34a: Wall visibility pause, idle reaper, logout cleanup & auth/CSRF guards work cleanly", (
    _started_both and _stopped_on_hide and _stopped_on_reap and _stopped_on_logout
    and _vis_unauth.status_code in (401, 403) and _vis_nocsrf.status_code == 403 and _vis_ok.status_code == 200
), _vis_unauth_detail)
check("TEST 34b: HTTP 403 stream error marks VideoSource status as BLOCKED cleanly", (
    _ff_blk.is_blocked is True and (not _blk_opened) and _vs_blk.status == "BLOCKED"
))

# Clean up test cameras from sandbox registry & stop all workers cleanly
dp.camera_manager.stop_all()
time.sleep(0.15)
for cid in ("cam_a", "cam_b", "cam_c", "cam_vis_a", "cam_vis_b"):
    client.delete(f"/api/cameras/registry/{cid}", headers={"X-CSRFToken": admin_csrf})
_leaked_final = [t.name for t in _threading.enumerate() if t.name.startswith("camera-worker-") and t.is_alive()]
check("TEST 35: camera_manager.stop_all() leaves 0 camera worker threads", len(_leaked_final) == 0, f"leaked={_leaked_final}")

# ============================================================
# TEST 36 — Phase 1 Fixes: Time Dwell, Hysteresis, Spatial Dedup, Person-Only Trespass, Static Litter & Cooldown
# ============================================================

reset_state()
_p1_poly = np.array([[100, 100], [300, 100], [300, 300], [100, 300]], dtype=np.int32)
_h_in = dp.point_in_zone_with_hysteresis((150, 150), _p1_poly, currently_inside=False)
_h_edge_stay = dp.point_in_zone_with_hysteresis((95, 150), _p1_poly, currently_inside=True)   # -5px inside hysteresis (-10px)
_h_far_exit = dp.point_in_zone_with_hysteresis((85, 150), _p1_poly, currently_inside=True)    # -15px exits cleanly
check("TEST 36a: Polygon boundary hysteresis prevents 1px edge flicker reset", _h_in and _h_edge_stay and (not _h_far_exit))

# TEST 36b: Spatial-IoU deduplication on No-Parking & Trespassing ID switches + person-only Trespassing + ctx cooldown persistence
orig_g36, orig_pv36 = dp.run_garbage_detection, dp.run_person_vehicle_detection
try:
    _veh_phase = {"tid": 19}
    _pers_phase = {"tid": 80, "extra_x": None}
    dp.run_garbage_detection = lambda frame, model=None: []
    def _pv_36(frame, model=None):
        ps = []
        if _pers_phase["tid"] is not None:
            ps.append(person(_pers_phase["tid"], 150, 260))
        if _pers_phase["extra_x"] is not None:
            ps.append(person(88, _pers_phase["extra_x"], 260))
        vs = [vehicle(_veh_phase["tid"], 480, 275)] if _veh_phase["tid"] is not None else []
        return ps, vs
    dp.run_person_vehicle_detection = _pv_36

    _ctx_p1 = {
        "camera_id": "cam_p1", "camera_name": "Phase1 Sim",
        "garbage_tracks": {}, "trespass_tracks": {}, "nopark_tracks": {},
        "last_garbage_save": 0.0, "last_trespass_save": 0.0, "last_nopark_save": 0.0,
        "garbage_model": object(), "coco_model": object(),
        "zones": {
            "trespass_zone": np.array([[50, 50], [260, 50], [260, 350], [50, 350]], dtype=np.int32),
            "no_parking_zone": dp.NO_PARKING_ZONE.copy(),
        },
    }
    _blank36 = np.zeros((480, 640, 3), dtype=np.uint8)

    # First 0.5s at 30fps (15 frames) -> < 1.2s trespass dwell & < 5.0s nopark dwell -> 0 alerts
    for fi in range(15):
        dp.process_frame(_blank36, ctx=_ctx_p1, video_ts_sec=fi * (1.0 / 30.0))
    _no_early_events = (len(dp.violation_history) == 0)

    # Advance to t=2.0s (person verifies TRESPASSING once) and t=5.6s (vehicle verifies NO PARKING once)
    for step_t in [0.6 + k * 0.25 for k in range(22)]:  # 0.6s .. 5.85s
        dp.process_frame(_blank36, ctx=_ctx_p1, video_ts_sec=step_t)
    _ev_after_first = [(e["violation"], e["track_id"]) for e in dp.violation_history]

    # Switch BOTH tracker IDs (vehicle 19->35, person 80->95) over same bboxes -> spatial dedup must suppress BOTH duplicates!
    _veh_phase["tid"] = 35
    _pers_phase["tid"] = 95
    for step_t in [6.1 + k * 0.25 for k in range(25)]:  # 6.1s .. 12.1s
        dp.process_frame(_blank36, ctx=_ctx_p1, video_ts_sec=step_t)
    _dedup_ok = (len(dp.violation_history) == 2 and _ctx_p1["last_trespass_save"] > 0.0 and _ctx_p1["last_nopark_save"] > 0.0)

    # Put a vehicle inside TRESPASS_ZONE (vehicle id 444 at 150,260) while TRESPASS_INCLUDE_VEHICLES=False -> 0 vehicle trespassing alerts!
    _pers_phase["tid"] = None
    _veh_phase["tid"] = None
    _ev_before_veh_t = len(dp.violation_history)
    dp.run_person_vehicle_detection = lambda frame, model=None: ([], [vehicle(444, 150, 260)])
    for step_t in [13.0 + k * 0.25 for k in range(8)]:
        dp.process_frame(_blank36, ctx=_ctx_p1, video_ts_sec=step_t)
    _person_only_ok = (len(dp.violation_history) == _ev_before_veh_t)

    check("TEST 36b: Time-based dwell prevents premature <1.2s / <5.0s alerts", _no_early_events)
    check("TEST 36c: Spatial-IoU dedup suppresses ID-switch duplicates & persists ctx cooldowns", _dedup_ok, f"events={_ev_after_first} total={len(dp.violation_history)}")
    check("TEST 36d: TRESPASS_ZONE ignores vehicles when TRESPASS_INCLUDE_VEHICLES=False", _person_only_ok)
finally:
    dp.run_garbage_detection, dp.run_person_vehicle_detection = orig_g36, orig_pv36

# TEST 36e: Scaled stationary tolerance + static background litter suppression + deadband reset + TTL eviction
reset_state()
_small_bbox = (100, 100, 140, 140)   # diag ~56px -> tol = 8.0px
_large_bbox = (100, 100, 380, 380)   # diag ~396px -> tol = 31.7px
_ts_small = {}
_ts_large = {}
for k in range(12):
    # Move 20px alternating (envelope radius 10px) -> >8px for tiny box (must NOT verify stationary), <=31.7px for large SUV box (DOES verify)
    dx = (k % 2) * 20
    dp.update_zone_track(_ts_small, 1, True, 0.8, None, reference_point=(120 + dx, 140), require_stationary=True, bbox=_small_bbox)
    dp.update_zone_track(_ts_large, 2, True, 0.8, None, reference_point=(240 + dx, 380), require_stationary=True, bbox=_large_bbox)
_scaled_tol_ok = (_ts_small[1]["verified"] is False and _ts_large[2]["verified"] is True)

_stat_reg = {}
_g_tracks = {}
# Present litter stationary without person for 11.0s -> marked static background
dp.process_garbage_relation(701, (300, 300), 0.85, [], 640, tracks_dict=_g_tracks, now_ts=0.0, static_registry=_stat_reg)
dp.process_garbage_relation(701, (302, 301), 0.85, [], 640, tracks_dict=_g_tracks, now_ts=11.0, static_registry=_stat_reg)
# Person later walks right near static litter then leaves -> must NEVER verify
for dt in range(6):
    dp.process_garbage_relation(701, (302, 301), 0.85, [person(1, 305, 302)], 640, tracks_dict=_g_tracks, now_ts=12.0 + dt * 0.2, static_registry=_stat_reg)
_static_bg_blocked = (_g_tracks[701]["is_static_background"] is True and _g_tracks[701]["verified"] is False)

# Deadband reset check (0.18*640=115.2 < d < 0.25*640=160)
_g_dead = {}
_s_dead = {}
for dt in range(6):
    dp.process_garbage_relation(702, (300, 300), 0.85, [person(2, 305, 302)], 640, tracks_dict=_g_dead, now_ts=float(dt), static_registry=_s_dead)
dp.process_garbage_relation(702, (300, 300), 0.85, [person(2, 500, 300)], 640, tracks_dict=_g_dead, now_ts=6.0, static_registry=_s_dead)
_sep_started = (_g_dead[702]["separation_frames"] == 1)
# Person steps into deadband x=440 (bbox ~[420..460], dist=120 between 115.2 and 160) -> must reset separation_frames to 0
dp.process_garbage_relation(702, (300, 300), 0.85, [person(2, 440, 300)], 640, tracks_dict=_g_dead, now_ts=6.5, static_registry=_s_dead)
_deadband_reset_ok = (_sep_started and _g_dead[702]["separation_frames"] == 0)

# TTL eviction > 60s
_evict_n = dp.evict_stale_tracks(_ts_large, now_ts=time.time() + 120.0)
check(
    "TEST 36e: Scaled stationary tolerance, static-litter guard, deadband reset & TTL eviction pass",
    (_scaled_tol_ok and _static_bg_blocked and _deadband_reset_ok and _evict_n == 1),
    f"tol={_scaled_tol_ok} static={_static_bg_blocked} deadband={_deadband_reset_ok} evict={_evict_n}",
)

# Console calibration and rendering regressions
from unittest.mock import patch

check("TEST 37a: Wall telemetry, review controls and stylesheet are rendered", (
    'id="wall-strip-clock"' in home_html and 'data-action="history"' in home_html
    and '/static/css/console.css?v=' in home_html
))
with patch.object(dp, "_latest_camera_frame", np.zeros((10, 10, 3), dtype=np.uint8)), \
     patch.object(dp, "camera_running", True):
    missing_frame = client.get("/api/snapshot?camera_id=missing_test_camera")
    check("TEST 37b: An unavailable named source never borrows the active frame",
          missing_frame.headers.get("X-Camera-Frame") == "unavailable")

_test_zone = {"camera_id": "cam_calibration_test", "reference_width": 640,
              "reference_height": 480, "trespass_zone": [[10, 10], [200, 10], [200, 200]],
              "no_parking_zone": [[20, 20], [120, 20], [120, 160]]}
_save = client.post("/api/zones", json=_test_zone, headers={"X-CSRFToken": admin_csrf})
_projected = client.get("/api/zones?camera_id=cam_calibration_test&width=320&height=240").get_json()
check("TEST 37c: Both saved polygons project to the displayed frame resolution", (
    _save.status_code == 200 and _projected["trespass_zone"] == [[5, 5], [100, 5], [100, 100]]
    and _projected["no_parking_zone"] == [[10, 10], [60, 10], [60, 80]]
))
with patch.object(dp, "atomic_json_dump", side_effect=OSError("simulated storage error")):
    _fail = client.post("/api/zones", json={**_test_zone, "camera_id": "cam_failed_save"},
                        headers={"X-CSRFToken": admin_csrf})
check("TEST 37d: Failed writes report an error and leave camera calibration unchanged", (
    _fail.status_code == 500 and not _fail.get_json()["ok"]
    and not dp.get_zones_for_camera("cam_failed_save")["configured"]
))

# ============================================================
# SUMMARY & CLEANUP
# ============================================================

print("\n" + "=" * 60)
passed = sum(1 for _, s, _ in results if s == "PASS")
failed = sum(1 for _, s, _ in results if s == "FAIL")
print(f"RESULTS: {passed} passed, {failed} failed, {len(results)} total")
if failed:
    print("\nFAILED TESTS:")
    for name, status, detail in results:
        if status == "FAIL":
            print(f"  - {name}: {detail}")
print("=" * 60)

# Clean up sandbox
_sandbox.cleanup()
print(f"[INFO] Test sandbox {_sandbox_dir} was cleanly removed.")
print("[INFO] Production files and directories are completely untouched.")

if failed > 0:
    sys.exit(1)
