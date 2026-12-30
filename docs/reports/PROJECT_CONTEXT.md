# CIVICGUARD AI – PROJECT CONTEXT

## Current verification · 29 December 2026

See the [advanced model and dataset report](../ADVANCED_MODEL_AND_DATASET_IMPROVEMENT.md), [measurements](../../evaluation/advanced_results.json) and [data index](../../evaluation/advanced_dataset_manifest.json). Deployment remains **NO-GO**. The original shadow default, saved polygons, permission exclusions, dwell and evidence workflow are preserved. The earlier Stage 3 pilot and the newer 14-video paired cohort are both consumed. Reserve different sites for future final tests.

The current saved-zone replay produced two records, Bags disposal and Warehouse entry. The extra parking region previously present on Bags is now absent. Do not restore an old zone file or enlarge the Sidewalk region. In isolated review, Stage 3 and the YOLO26s actor trial both scored 25.0% disposal F1 including weak negatives and 89.7% entry F1. Parking improved from zero of six to five locked matches with three false positives. A nearest-vehicle audit supports four distinct matches with four false positives, including three repeated alerts and a signal stop. Use the conservative 57.1% F1 for planning. The candidate averaged 13.65 sampled calls/s against 16.99 for the baseline on one RTX 2050.

Set `CIVICGUARD_ACTOR_PROFILE=yolo26s` only for an experimental process. The 1280 parking setting permits low-confidence association while preserving the 0.55 decision gates. The local trained `CIVICGUARD_WASTE_PROFILE=litter26n` and `CIVICGUARD_GARBAGE_PROFILE=advanced_group` are research ablations. Neither beat existing disposal performance. Check active model metadata and fallback status. The group head gave 33.3% F1 against 51.1% for Stage 3 on the same 60 development clips.

The two [Colab notebooks](../../training/notebooks/) pair with the validated ZIPs in `outputs/advanced/packages/`. Training ran locally. Cloud execution and upload require the user to choose an authorized runtime and data. All 124 unit tests and 102 pipeline checks passed. Chrome played all 44 paired clips. Nine had partial pre/post context. The incident test now isolates its denial audit file. See the [development log](DEVELOPMENT_LOG.md) for the one synthetic audit append preserved during verification.

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

> **Permanent Technical Memory for CivicGuard AI (`AI_Civic_Monitoring`)**
> Last Verified Analysis: `2026-12-04` | Canonical Runtime: `dashboard_pro.py` | Branch: `main` (`f9113b9`)

## Console update · 2026-12-19

[CONSOLE.md](../CONSOLE.md) documents the current interface, design references, local setup, test scope and release limitations. This update supersedes older UI descriptions below. The canonical app still uses Flask/Jinja, local assets, role guards, CSRF and the existing detection pipeline. The wall leads the overview. Desktop telemetry lives in the sidebar and moves below the wall on compact screens. The ledger and camera review operate within the newest 50 events. Evidence remains bounded to 12 frames per category.

The shared theme uses charcoal surfaces, white light-mode panels and indigo controls. The overview adds a six-slot status indicator, per-camera recent incident counts and all-time percentage bars. Analytics uses a category ring, risk shares, daily stacks and the top eight camera totals with high-risk segments. New assets include `static/mark.svg`, `static/intersection.webp`, `frontend/static/css/console.css` and `frontend/templates/_telemetry.html`. The zone editor loads snapshots on demand, projects normalized camera polygons to the displayed dimensions, saves changed polygons together and reports storage errors. A named snapshot never falls through to a different feed. The status response indicates whether direct MJPEG processing needs to remain attached. The isolated suite now passes 102 checks.

---

## 1. Project Overview

- **Project Name:** CivicGuard AI (`AI_Civic_Monitoring` / Smart Civic Monitoring System)
- **Objective:** Automate real-time monitoring of urban and campus surveillance feeds to detect, contextually verify, score, log, and archive civic violations — specifically **Littering**, **Trespassing**, and **No-Parking** infractions.
- **Problem Statement:** Manual CCTV monitoring across public areas is labor-intensive, error-prone, and reactive. Meanwhile, naive single-frame object detectors trigger excessive false positives (e.g., classifying a held plastic bottle as littering, a walking pedestrian outside a restricted perimeter, or a moving car passing through a no-parking zone).
- **Proposed Solution:** A Python/Flask/YOLOv8/ByteTrack surveillance platform (`dashboard_pro.py`) paired with a multi-source video acquisition layer (`backend/video_source.py`) and an interactive dark/light/system-mode Operations Center dashboard (`frontend/templates/index.html`, `frontend/static/js/dashboard.js`, `frontend/static/css/style.css`). Raw detections pass through **per-ID tracking**, **2D perspective-aware ground-plane polygons**, and **multi-frame / temporal state machines** before an event is verified, risk-scored, saved as JPEG evidence, and dispatched to the UI.
- **Intended Users:** Municipal civic enforcement teams, campus/facility security officers ("Officer In-Charge" / Security Operations), and academic reviewers/developers maintaining the system.
- **Main Capabilities:**
  - Multi-source live monitoring: Laptop/USB webcam (`cv2.VideoCapture`), local video file, and public live CCTV/traffic streams (HLS `.m3u8` / MJPEG / RTSP via external `ffmpeg`/`ffprobe` wrapper).
  - Dual-model YOLOv8 object detection + ByteTrack multi-object tracking (`models/detectors/best.pt` for 8 litter classes; `models/detectors/yolov8n.pt` for COCO `person`, `car`, `motorcycle`, `bus`, `truck`).
  - Context-aware verification pipelines: 5-stage Littering state machine, per-track Trespassing zone persistence, and per-track stationary + dwell-time No-Parking verification.
  - Interactive browser-based polygon zone calibration saved atomically to `config/zones_config.json`.
  - Real-time MJPEG stream (`/video_feed`), 2-second AJAX telemetry polling (`/api/status`, `/api/events`, `/api/latest-event`), Chart.js analytics, toast notifications, and evidence lightbox inspection.

---

## 2. Current Development Status

- **Overall Development Stage:** Demo-ready final-year major project Operations Console centered on `dashboard_pro.py` (with `backend/auth.py`, `backend/video_source.py`, modular frontend/templates/CSS/JS, offline bundled fonts/icons, SQLite RBAC authentication, and a 66-assertion sandboxed test suite `test_pipeline.py`).
- **Completed Features:**
  - Secure authentication & RBAC (`backend/auth.py`, `create_user.py`, `/login`, `/logout`, `/account/password`, `/admin/users`): SQLite `users`, `login_attempts`, and `user_wall_preferences` tables, Werkzeug `scrypt` password hashing, server-side `session_version` revocation, idle + lifetime timeouts, CSRF validation (`X-CSRFToken` / form `csrf_token`), brute-force lockout, open-redirect validation, strict CSP & security headers, and `logs/auth_audit.log`.
  - **6-Tile Overview Camera Wall & Multi-Camera Manager (`backend/camera_manager.py`):** 3×2 responsive grid (2×3 tablet, 16:9 tiles, `2×2` and `Spotlight` modes) on Overview (`#dashboard`) plus slim real-telemetry strip (clock/date, `Cameras Online`, `AI Slot Budget`, process uptime, real `psutil` CPU/RSS sparkline), per-tile camera picker saved per user in SQLite, drag-and-drop tile swap, Pause/Refresh/Snapshot/AI-Toggle/Expand controls, Enlarged MJPEG modal (`Open in Live Surveillance`), Admin `Manage Cameras` modal (`Test Connection`, `videos/` path sandboxing, SSRF scheme/private-IP blocking, credential masking), and automatic `?v=<mtime>` static asset cache-busting.
  - **Honest AI ACTIVE vs PREVIEW Isolation:** Configurable `MAX_ANALYZED_CAMERAS` (`2` default on CPU via `CIVICGUARD_MAX_ANALYZED_CAMERAS` / `config/cameras.json`), lazy isolated `(best.pt, models/detectors/yolov8n.pt)` ByteTrack contexts per analyzed camera, HTTP `409` + swap modal when full, zero inference/fake boxes on `PREVIEW` tiles, concurrency-bounded JPEG snapshot scheduler (`<= 3` concurrent `/api/cameras/<id>/snapshot.jpg?seq=...`, `IntersectionObserver` + hidden-tab pausing), and per-camera normalized v2 polygons in `config/zones_config.json`.
  - **VideoSource Fixes (`backend/video_source.py`):** Preserves `"RECONNECTING"` status during stream retries until `max_reconnects` exhaustion, and supports seamless looping (`loop=True`) for `SOURCE_FILE` wall playback.
  - Dual-model YOLOv8n inference (`best.pt` custom garbage + `models/detectors/yolov8n.pt` COCO) with guarded model loading and pre-detection raw-frame capture (`clean_frame`) so zone overlays never occlude YOLO inputs.
  - ByteTrack (`bytetrack.yaml`, `persist=True`) per-ID tracking with `TRACK_GRACE_FRAMES = 8` missing-track decay for zone pipelines.
  - Context-aware 5-stage Littering state machine (`process_garbage_relation`), perspective-aware polygon verification (`cv2.pointPolygonTest`), and stationary envelope filtering (`STATIONARY_WINDOW_FRAMES = 10`, `STATIONARY_MOVEMENT_PIXELS = 25`).
  - Thread-safe atomic JSON ledger (`logs/violation_history.json`) with optional `camera_id`/`camera_name`/`track_id`, collision-safe evidence filenames (`evidence/<cat>/YYYYMMDD_HHMMSS_ffffff_<cam>.jpg`), per-camera filters & chart breakdown, and parallel `logs/alerts.txt`.
  - Isolated 85-assertion test harness (`test_pipeline.py`) and read-only label validator (`scripts/labels/validate_test_data.py`).
- **Partially Completed Features:**
  - **Public Live CCTV Stream Reconnect:** UI & `/api/cameras` preset dropdown are fixed and functional, and UI displays `RECONNECTING`/`ERROR` states cleanly, **but** `VideoSource._handle_stream_failure()` + `_connect()` in `backend/video_source.py` still overwrites `status` from `"RECONNECTING"` to `"ERROR"` on failed reconnects (left untouched per non-UI scope boundary).
  - **Active Event Track / Dwell Sec Metadata:** `_active_event.html` honestly displays `"Not recorded"` for Track ID / Dwell seconds because `create_verified_event()` does not persist those fields into `violation_history.json`.
  - **Garbage Verification History Validation:** Live/historical evidence exists in `evidence/garbage/` (53 files) and early `logs/alerts.txt`, but `logs/violation_history.json` (103 verified events from `2026-10-25` to `2026-11-13`) contains 57 `NO PARKING` and 46 `TRESPASSING` events and `0` `LITTERING` events (purposeful empty state shown in UI).
- **Pending Features:**
  - Relational database storage (SQLite/PostgreSQL) replacing flat JSON array (`violation_history.json`).
  - Per-camera / resolution-normalized polygon calibration (`config/zones_config.json` currently stores one global set of absolute pixel coordinates).
  - Concurrent multi-camera monitoring (system operates on a single active source at a time).
  - True multi-frame best-shot evidence buffering (currently scores and saves the single verification-trigger frame).
  - External alerting (SMS/Email/Webhook dispatch) and License Plate Recognition (ANPR).
- **Known Limitations:**
  - 2D image-plane polygons only (no homography or 3D projection).
  - Pixel-based stationary and distance thresholds (`STATIONARY_MOVEMENT_PIXELS = 25`) are not scaled to object size/camera distance or frame resolution (except `PERSON_GARBAGE_DISTANCE_RATIO` and `SEPARATION_DISTANCE_RATIO`, which scale by `frame_width`).
  - Frame-count persistence (`VERIFY_FRAMES = 10`) depends on processing FPS rather than wall-clock seconds for Trespassing and No-Parking.
  - `VideoSource` stream playback requires system `ffmpeg` and `ffprobe` binaries in `PATH` (present on this machine at `C:\ffmpeg\ffmpeg-9.0.2-essentials_build\bin\`), with no OpenCV fallback when `source_type == "stream"`.

---

## 3. Technology Stack

All technologies below were verified directly from the codebase and `.venv` environment:

| Category | Technology | Verified Version / Artifact | Purpose & Implementing Files |
| :--- | :--- | :--- | :--- |
| **Language** | Python | `3.13.5` (`.venv`) | Core backend, CV pipeline, model training/eval, test harness (`dashboard_pro.py`, `backend/video_source.py`, `test_pipeline.py`). |
| **DL Framework** | PyTorch & Torchvision | `torch 2.14.1`, `torchvision 0.29.1` (`.venv`) | Underlying neural network runtime for Ultralytics YOLOv8 models. |
| **Object Detection** | Ultralytics YOLOv8 | `ultralytics 8.4.177`, `models/detectors/yolov8n.pt`, `models/detectors/best.pt` | `models/detectors/yolov8n.pt` detects COCO persons and vehicles; custom-trained `best.pt` detects 8 garbage classes (`dashboard_pro.py`). |
| **Object Tracking** | ByteTrack (via Ultralytics) | `tracker="bytetrack.yaml"` | Multi-object Kalman + IoU/low-conf association with persistent `track_id` (`run_garbage_detection`, `run_person_vehicle_detection`). |
| **Computer Vision** | OpenCV (`opencv-python`) | `5.0.0.93` (`.venv`) | Frame capture (webcam/file), `cv2.pointPolygonTest`, `cv2.Laplacian` clarity scoring, drawing overlays, JPEG encoding (`dashboard_pro.py`, `backend/video_source.py`). |
| **Numerical Math** | NumPy | `2.5.4` (`.venv`) | Image arrays, polygon coordinates (`np.int32`), stationary envelope centroid calculations (`dashboard_pro.py`, `backend/video_source.py`). |
| **Stream Ingestion** | FFmpeg / FFprobe | `C:\ffmpeg\ffmpeg-9.0.2-essentials_build\bin\` | Subprocess `ffprobe` metadata probe + `ffmpeg` raw `bgr24` pipe decoding for live HLS/RTSP/MJPEG streams (`FFmpegVideoCapture` in `backend/video_source.py`). |
| **Web Backend** | Flask & Jinja2 / Werkzeug | `Flask 3.1.3`, `Jinja2 3.1.6`, `Werkzeug 3.1.9` | HTTP routes, MJPEG streaming (`/video_feed`), JSON telemetry APIs (`/api/*`), server-rendered HTML fragments (`dashboard_pro.py`, `frontend/templates/*.html`). |
| **Frontend Markup & Style** | HTML5 & CSS3 | `frontend/templates/*.html`, `frontend/static/css/style.css` (~2,384+ lines) | Dark/Light/System tactical UI, KPI cards, live viewport HUD, tables, lightbox modal, zone canvas, source selector. |
| **Frontend Logic** | Vanilla JavaScript (ES6+) | `frontend/static/js/dashboard.js` (1,127 lines) | SPA section switching, 2s status polling, partial DOM swapping, toast alerts, polygon calibration canvas, source selector logic. |
| **Data Visualization** | Chart.js (UMD local bundle) | `frontend/static/js/vendor/chart.umd.min.js` | Bar chart (violations by category) and horizontal bar chart (risk severity tiers). |
| **Data Storage & Config** | JSON, Plain Text, JPEG | `logs/violation_history.json`, `logs/alerts.txt`, `config/zones_config.json`, `config/cameras.json`, `evidence/**/*.jpg` | Event ledger, human-readable alert log, persisted polygons, preset public camera URLs, forensic image frames. |

*Note on `requirements.txt` vs `.venv`:* `requirements.txt` pins older versions (`Flask==3.1.2`, `numpy==2.4.1`, `opencv-python==4.13.0.92`, `torch==2.11.0`, `ultralytics==8.4.47`, `pandas==2.3.3`, `scipy==1.17.1`, `lap==0.5.13`), whereas `.venv` currently runs newer packages (e.g., `opencv-python 5.0.0.93`, `torch 2.14.1`, `ultralytics 8.4.177`) and does not list `pandas`, `scipy`, or `lap` in `pip list`.

---

## 4. Complete Project Directory Structure

```text
AI_Civic_Monitoring/
├── dashboard_pro.py            # [CANONICAL] Integrated Flask app, CV detection/tracking/verification engine & APIs (2,255 lines)
├── backend/video_source.py             # Unified VideoSource abstraction (webcam, file, FFmpeg live stream + reconnect) (584 lines)
├── config/
│   └── cameras.json            # Public demo stream presets & connection defaults (Mux, Iowa DOT, Caltrans D4, custom)
├── config/zones_config.json           # Persisted 2D polygon coordinates for trespass_zone and no_parking_zone (uncommitted changes on disk)
├── frontend/templates/
│   ├── index.html              # Main dashboard shell, source selector, live HUD, analytics, zone calibration UI (761 lines)
│   ├── _active_event.html      # Server partial: Active Event verification card + risk meter
│   ├── _violations_table.html  # Server partial: Recent verified incidents ledger table
│   ├── _evidence_gallery.html  # Server partial: Categorized forensic JPEG evidence cards
│   └── _system_status.html     # Server partial: 7 subsystem health cards
├── static/
│   ├── css/style.css           # Complete dashboard + theme + video source selector styling
│   └── js/
│       ├── dashboard.js        # Frontend controller: polling, fragments, charts, zone editor, source selector (1,127 lines)
│       └── vendor/chart.umd.min.js  # Bundled Chart.js library
├── test_pipeline.py            # Isolated sandbox test suite (43 assertions covering legacy loading, state machines, APIs, security)
├── tests/manual/public_cctv.py         # Standalone OpenCV CAP_FFMPEG probe script for a Virginia DOT HLS URL (not integrated)
├── scripts/labels/validate_test_data.py       # Read-only validator for datasets/test_detection YOLO labels (126 images / 195 annotations)
├── scripts/labels/convert_test_labels.py      # Utility: converted polygon labels from datasets/test/labels -> YOLO bbox in datasets/test_detection/labels
├── scripts/labels/clip_test_label_edges.py    # Utility: clipped tiny >1.0 or <0.0 bounding-box coordinate overflows in test_detection/labels
├── scripts/labels/inspect_bad_labels.py       # Utility: prints out-of-bounds boxes for 9 listed label files
├── training/train.py                    # Trains YOLOv8n on datasets/garbage/litter.v1i.yolov8/data.yaml (10 epochs, imgsz=640)
├── scripts/predict.py                  # Runs batch inference using best.pt on litter.v1i.yolov8/test/images
├── tests/manual/yolo.py                # Minimal YOLOv8n smoke-test script on test images
├── models/detectors/yolov8n.pt                  # Pretrained COCO YOLOv8n weights (~6.55 MB)
├── runs/detect/train/          # Custom garbage model training outputs (weights/best.pt ~6.21 MB, results.csv, args.yaml, plots)
├── runs/detect/predict*/       # Prediction output artifacts from evaluation runs
├── datasets/
│   ├── coco8/                  # Standard Ultralytics coco8 sample dataset
│   ├── garbage/litter.v1i.yolov8/  # Roboflow CC BY 4.0 litter dataset (8 classes) + zip archive
│   ├── test/ & test_detection/ # Evaluation dataset & converted bbox labels (test_eval.yaml, test_detection.yaml)
│   ├── no_parking/ & trespassing/  # Currently empty directories
├── logs/
│   ├── violation_history.json  # Structured JSON event ledger (103 events, IDs 1..103, 2026-10-25 to 2026-11-13)
│   └── alerts.txt              # Append-only plain-text alert audit log (209 lines, mixed legacy & rich formats)
├── evidence/
│   ├── garbage/                # 53 JPEG snapshots
│   ├── noparking/              # 60 JPEG snapshots
│   └── trespassing/            # 95 JPEG snapshots
├── requirements.txt            # Pinned requirements (UTF-16/binary tracked in git earlier)
├── legacy/requirements_claude.txt     # Clean UTF-8 copy of requirements.txt (15 packages)
├── README.md                   # Original project overview & installation doc
├── app/, models/, outputs/, videos/  # Empty placeholder directories
└── [Legacy Desktop / Early Prototypes — NOT part of canonical runtime]
    ├── legacy/main.py                 # Early single-frame OpenCV desktop prototype (hardcoded rectangles)
    ├── legacy/main1.py                # Desktop context-aware prototype (ByteTrack + 5-stage littering; ported into dashboard_pro.py)
    ├── legacy/webcam_detect.py        # Early garbage-only OpenCV webcam script
    ├── legacy/trespassing_detect.py   # Early person-only OpenCV webcam script
    ├── legacy/noparking_detect.py     # Early vehicle-only OpenCV webcam script
    ├── legacy/dashboard.py            # Earliest Flask HTML-string dashboard (reads alerts.txt)
    ├── legacy/dashboard1.py           # Early Flask inline-HTML dashboard with raw MJPEG loop (hash identical to legacy/dashboard_pro_old.py)
    ├── legacy/dashboard_pro_old.py    # Exact duplicate backup of legacy/dashboard1.py
    └── legacy/dashboard_live.py       # Early dark-theme inline-HTML Flask dashboard
```

---

## 5. System Architecture

### Actual End-to-End Runtime Dataflow (`dashboard_pro.py`)

```text
  [Webcam 0] / [Local Video File] / [Public HLS/RTSP/MJPEG URL]
                        │
                        ▼
        backend/video_source.py :: VideoSource / FFmpegVideoCapture
        (Webcam/File via cv2.VideoCapture; Stream via ffmpeg rawvideo pipe + reader thread)
                        │
                        ▼
        dashboard_pro.py :: generate_frames()
        ├── If SOURCE_STREAM: updates _latest_camera_frame, submits newest frame to
        │   _live_processing_loop() (background thread), encodes _latest_live_output()
        └── If SOURCE_WEBCAM / SOURCE_FILE: copies to _latest_camera_frame & calls process_frame() inline
                        │
                        ▼
        dashboard_pro.py :: process_frame(frame)
        ├── 1. Draw TRESPASS_ZONE & NO_PARKING_ZONE overlays
        ├── 2. run_garbage_detection(frame)       ──► best.pt + bytetrack.yaml (conf >= 0.60)
        ├── 3. run_person_vehicle_detection(frame)──► models/detectors/yolov8n.pt + bytetrack.yaml (min conf 0.55 -> split filter)
        ├── 4. Draw person (green) & vehicle (cyan/yellow) boxes + bottom-center ground_point dots
        ├── 5. Littering Pipeline: process_garbage_relation() (5-stage state machine + 5s cooldown)
        ├── 6. Trespassing Pipeline: point_in_zone(TRESPASS_ZONE) + update_zone_track() + decay_missing_tracks()
        └── 7. No-Parking Pipeline: point_in_zone(NO_PARKING_ZONE) + update_zone_track(require_stationary=True) + decay_missing_tracks()
                        │
                        ▼ (only on verified transition)
        create_verified_event()
        ├── compute_evidence_quality()  (Laplacian clarity + confidence + context)
        ├── save_evidence()             ──► evidence/<category>/YYYYMMDD_HHMMSS_ffffff.jpg
        ├── log_alert()                 ──► logs/alerts.txt
        ├── save_history()              ──► logs/violation_history.json (atomic temp+replace)
        └── sets global active_event & last_alert
                        │
        ┌───────────────┴───────────────────────┐
        ▼                                       ▼
  MJPEG Stream (/video_feed)            AJAX Polling every 2000ms (dashboard.js)
  <img id="cctv-stream-img">            ├── GET /api/status  -> KPI counters, camera_running, last_event_id
                                        ├── GET /api/events  -> Jinja HTML fragments (table, gallery, active event, sys cards)
                                        └── GET /api/latest-event -> Toast notification popup
```

---

## 6. Module-Wise Implementation

### `dashboard_pro.py` (2,255 lines) — Canonical Application & Verification Engine
- **Purpose:** Serves the Flask web application, orchestrates video lifecycle, executes dual-YOLO detection + ByteTrack tracking, runs spatial/temporal verification state machines, scores risk/clarity, persists logs/evidence, and exposes REST/fragment APIs.
- **Key Functions & Responsibilities:**
  - `load_zones_config()`, `save_zones_config()`: Load/persist `TRESPASS_ZONE` and `NO_PARKING_ZONE` to `config/zones_config.json` via `atomic_json_dump()`.
  - `normalize_event_record()`, `load_history()`, `_backfill_missing_ids()`, `save_history()`: Manage thread-safe (`_history_lock`) `violation_history` list and `logs/violation_history.json`.
  - `calculate_risk(confidence, persistence, context_score)`: Computes 0–100 severity risk.
  - `compute_evidence_quality(frame, bbox, confidence, context_score)`: Computes 0.0–1.0 quality using OpenCV Laplacian variance of cropped bbox.
  - `distance()`, `point_to_bbox_distance()`, `person_ground_point()`, `vehicle_ground_point()`, `point_in_zone()`: Spatial geometry helpers.
  - `create_garbage_track()`, `garbage_track_stage()`, `process_garbage_relation()`: 5-stage Littering state machine.
  - `update_zone_track()`, `decay_missing_tracks()`, `log_nopark_debug()`: Per-ID zone persistence and stationary envelope verification.
  - `run_garbage_detection(frame)`, `run_person_vehicle_detection(frame)`: ByteTrack-enabled YOLOv8 inference helpers.
  - `save_evidence()`, `create_verified_event()`, `log_alert()`: Evidence archiving and verified-event publication.
  - `process_frame(frame)`: Core single-frame pipeline invoked by `generate_frames()` and unit tests.
  - `_live_processing_loop()`, `_start_live_processing()`, `_stop_live_processing()`, `_submit_live_frame()`, `_latest_live_output()`: Asynchronous single-frame-drop worker used exclusively when `current_source_type == SOURCE_STREAM`.
  - `generate_frames()`: MJPEG multipart generator yielding offline, reconnecting, or processed frames.

### `backend/video_source.py` (584 lines) — Video Source Abstraction Layer
- **Purpose:** Encapsulates webcam (`SOURCE_WEBCAM`), local video (`SOURCE_FILE`), and live URLs (`SOURCE_STREAM`) behind `open()`, `read()`, `release()`, `is_open()`, and `get_info()`.
- **Key Classes & Functions:**
  - `FFmpegVideoCapture(uri)`: Probes stream dimensions/FPS via `ffprobe`, spawns `ffmpeg` outputting `rawvideo` `bgr24` to `stdout`, and implements `isOpened()`, `read()`, `get()`, `release()`.
  - `VideoSource`: Manages capture lifecycle, FPS throttling (`_min_frame_gap`), background `_stream_reader` thread for `SOURCE_STREAM` (retaining only `_latest_frame`), Windows webcam backend preference (`CAP_DSHOW` -> default -> `CAP_MSMF`), and `_handle_stream_failure()` reconnect logic.
  - `make_video_source(...)`: Factory configuring source-specific defaults (e.g., `fps_cap=0` for webcam/file, configurable `fps_cap` for streams).

### `test_pipeline.py` (560 lines) — Isolated Verification Harness
- **Purpose:** Runs 43 non-destructive tests (`TEST 0a` through `TEST 17c`) inside a `tempfile.TemporaryDirectory` using `CIVICGUARD_*` environment overrides and synthetic detection dicts.

### Legacy & Dataset Scripts
- `legacy/main1.py` (1,696 lines): Desktop OpenCV ancestor of `dashboard_pro.py` (used hardcoded `T_X1..T_Y2` / `P_X1..P_Y2` rectangles and global counters `trespass_counter` / `nopark_counter` rather than polygons and per-track states).
- `legacy/main.py`, `legacy/webcam_detect.py`, `legacy/trespassing_detect.py`, `legacy/noparking_detect.py`, `legacy/dashboard.py`, `legacy/dashboard1.py`, `legacy/dashboard_pro_old.py`, `legacy/dashboard_live.py`: Early standalone prototypes; unused by `dashboard_pro.py`.
- `scripts/labels/convert_test_labels.py`, `scripts/labels/clip_test_label_edges.py`, `scripts/labels/inspect_bad_labels.py`, `scripts/labels/validate_test_data.py`, `training/train.py`, `scripts/predict.py`, `tests/manual/yolo.py`, `tests/manual/public_cctv.py`: Offline dataset prep, training, evaluation, and stream-probing utilities.

---

## 7. No-Parking Detection Implementation

Implemented in `run_person_vehicle_detection()`, `vehicle_ground_point()`, `point_in_zone()`, `update_zone_track(..., require_stationary=True)`, and `decay_missing_tracks()` (`dashboard_pro.py`):

1. **Vehicle Detection:** `coco_model.track(frame, conf=0.55, persist=True, tracker="bytetrack.yaml")` detects COCO classes; `VEHICLE_LABELS = ("car", "motorcycle", "bus", "truck")` are filtered against `VEHICLE_CONFIDENCE = 0.55`.
2. **Track ID Maintenance:** Uses ByteTrack integer `box.id`. If `box.id is None` on a frame, falls back to synthetic coordinate ID `center[0] * 10000 + center[1]` (`track_source="fallback_position"`).
3. **Ground-Contact Point & Polygon Check:** Computes `vehicle_ground_point(bbox) = ((x1 + x2) // 2, y2)` (bottom-center footprint) and tests `cv2.pointPolygonTest(NO_PARKING_ZONE, ground_point, False) >= 0`.
4. **Stationary Detection & Jitter Absorption:** When `inside=True`, appends `ground_point` to `entry["position_history"]` (`maxlen=30`). Takes the last `STATIONARY_WINDOW_FRAMES` (`10`) points, finds the bounding midpoint `anchor = (min + max) / 2.0`, and computes `envelope_radius` (max Euclidean distance from any recent point to `anchor`).
   - If `envelope_radius <= STATIONARY_MOVEMENT_PIXELS` (`25` px), `entry["stationary_frames"] += 1`.
   - If movement exceeds `25` px, `entry["stationary_frames"] = 0` (prevents moving vehicles passing through the polygon from verifying).
5. **Dwell-Time & Temporal Verification:** Requires BOTH:
   - `entry["frames_inside"] >= VERIFY_FRAMES` (`10` frames)
   - `entry["stationary_frames"] >= MIN_STATIONARY_FRAMES` (`8` frames)
   *(Note: dwell time is measured in frames, not wall-clock seconds.)*
6. **Already-Present vs Newly-Arriving Vehicles:** Any stationary vehicle inside `NO_PARKING_ZONE` when monitoring starts (or arriving later) accumulates `frames_inside` and `stationary_frames` from `0` and verifies once both reach `10` and `8` frames respectively.
7. **Duplicate Prevention, Exit & Re-Entry:**
   - First time thresholds pass while `not entry["verified"]`, sets `entry["verified"] = True` and returns `verified_now = True`. Subsequent frames in the same stay yield `verified_now = False`.
   - Note: Process loop intentionally does **not** apply global `EVIDENCE_COOLDOWN` to No-Parking (`if verified_now:` on line 1544) so two different parked vehicles verifying close together are both logged.
   - If the vehicle leaves the polygon (`inside=False`), `frames_inside`, `verified`, `stationary_frames`, `last_movement`, and `position_history` immediately reset.
   - If ByteTrack temporarily drops the vehicle (`track_id not in seen_vehicle_ids`), `decay_missing_tracks()` grants `TRACK_GRACE_FRAMES = 8` missed frames before resetting its state.
8. **Evidence Generation:** Calls `create_verified_event(violation="NO PARKING", category="noparking", ..., persistence=entry["frames_inside"], evidence_dir="noparking")` and logs optional `[NOPARK]` debug diagnostics if `CIVICGUARD_NOPARK_DEBUG=1`.

---

## 8. Trespassing Detection Implementation

Implemented in `run_person_vehicle_detection()`, `person_ground_point()`, `vehicle_ground_point()`, `point_in_zone()`, `update_zone_track()`, and `decay_missing_tracks()` (`dashboard_pro.py` lines 1463–1512):

1. **Entity Detection & Tracking:** Despite README descriptions focusing on persons, the canonical runtime explicitly iterates over **`for trespass_object in persons + vehicles:`** (line 1470), testing both COCO `person` detections (`PERSON_CONFIDENCE = 0.55`) and `VEHICLE_LABELS` (`VEHICLE_CONFIDENCE = 0.55`) with ByteTrack IDs (or position fallback IDs).
2. **Restricted Polygon & Persistence:** Uses bottom-center `ground_point` against `TRESPASS_ZONE` via `point_in_zone()`. Calls `update_zone_track(trespass_tracks, id, inside, conf, None)` with `require_stationary=False` (default).
3. **Temporal Verification:** Triggers `verified_now = True` when `entry["frames_inside"] >= VERIFY_FRAMES` (`10` frames) and `not entry["verified"]`.
4. **Re-Entry & Grace Period:** Exiting `TRESPASS_ZONE` resets `frames_inside` and `verified` immediately; temporary detection loss survives up to `TRACK_GRACE_FRAMES = 8` missed frames via `decay_missing_tracks()`.
5. **Duplicate Prevention & Evidence Generation:** Checks `if verified_now and (now - last_trespass_save) >= EVIDENCE_COOLDOWN:` (`5` seconds global cooldown across all trespassing events). Creates `TRESPASSING` event in `evidence/trespassing/`, sets `last_trespass_save = now`, draws `"TRESPASSING VERIFIED"` overlay, and computes risk with `context_score=1.0`.

---

## 9. Garbage / Littering Detection

Implemented in `run_garbage_detection()`, `create_garbage_track()`, `garbage_track_stage()`, and `process_garbage_relation()` (`dashboard_pro.py` lines 698–821, 1416–1462):

- **Model & Classes:** Uses custom-trained YOLOv8n (`models/detectors/best.pt`) with `GARBAGE_CONFIDENCE = 0.60`. Trained classes (`data.yaml`): `['can', 'lifesaver', 'mask', 'plasticbottle', 'plasticbottlecap', 'plasticcover', 'thermocoal', 'wood']`. Note: `run_garbage_detection()` uses `garbage_model.track(..., persist=True, tracker="bytetrack.yaml")` and treats all 8 detected classes uniformly as garbage (does not store per-class label in the verified event).
- **5-Stage Contextual Verification State Machine:** Raw garbage detection alone never triggers a violation (labeled informational stage on frame only: `DETECTED` -> `ASSOCIATING` -> `SEPARATION DETECTED` -> `STABILIZING` -> `VERIFYING` -> `VERIFIED`):
  1. **Stage 1 (Association):** Measures `point_to_bbox_distance(garbage_center, person["bbox"])` (distance to nearest bbox edge, preventing missed associations for tall persons). If `closest_distance <= frame_width * 0.18` (`PERSON_GARBAGE_DISTANCE_RATIO`), increments `association_frames`, sets `person_near = True`. Must reach `MIN_ASSOCIATION_FRAMES = 5`.
  2. **Stage 2 (Separation):** Once `person_near` is `True`, if `closest_person is None` or `closest_distance >= frame_width * 0.25` (`SEPARATION_DISTANCE_RATIO`), increments `separation_frames`, sets `person_left = True`, and records `separation_time`. Must reach `MIN_SEPARATION_FRAMES = 5`. *(Holding garbage indefinitely never increments `separation_frames`.)*
  3. **Stage 3 (Stability):** Frame-to-frame Euclidean movement `distance(garbage_center, last_center) <= 25` (`STATIONARY_MOVEMENT_PIXELS`) increments `stationary_frames`; movement > 25 resets `stationary_frames = 0`. Must reach `MIN_STATIONARY_FRAMES = 8`.
  4. **Stage 4 (Post-Separation Time Persistence):** Wall-clock elapsed time `(time.time() - state["separation_time"]) >= 2.0` (`MIN_GARBAGE_PERSISTENCE`).
  5. **Stage 5 (Final Verification):** Sets `state["littering_verified_this_frame"] = not state["verified"]` and `state["verified"] = True`. Fires `create_verified_event()` when `(now - last_garbage_save) >= EVIDENCE_COOLDOWN` (`5`s) with `association_score = min(association_frames / 20.0, 1.0)`.
- **Current Runtime Verification Observation:** Logic passes all synthetic checks in `test_pipeline.py` (`TEST 1`, `TEST 2`, `TEST 3a-e`, `TEST 11a-b`, `TEST 12`), whereas `logs/violation_history.json` currently contains `0` `LITTERING` records (only `NO PARKING` and `TRESPASSING`).

---

## 10. CCTV and Video Processing

- **Video Sources (`backend/video_source.py` + `dashboard_pro.py`):**
  1. `webcam`: Opens device index `0` via `cv2.VideoCapture` (on Windows tries `cv2.CAP_DSHOW`, default, `cv2.CAP_MSMF`). `fps_cap=0`.
  2. `file`: Opens local file path string via `cv2.VideoCapture`. `fps_cap=0`.
  3. `stream`: Opens HLS/RTSP/MJPEG URL via `FFmpegVideoCapture` (`ffprobe` + `ffmpeg -fflags +nobuffer -allowed_extensions ALL -reconnect 1 ... -f rawvideo -pix_fmt bgr24 pipe:1`) with a daemon `_stream_reader` thread retaining only `_latest_frame`. Default `fps_cap=10` (8–10 in `cameras.json`).
- **Frame Acquisition & Processing Split (`generate_frames()`):**
  - When `camera_running == False`, generates a `640x480` white `"CAMERA OFFLINE"` JPEG every `0.3s`.
  - For `webcam` and `file`: reads synchronously via `video_source_obj.read()`, updates `_latest_camera_frame` for `/api/snapshot`, executes `process_frame(frame)` inline, JPEG-encodes via `cv2.imencode(".jpg", frame)`, and yields MJPEG boundary `--frame`.
  - For `stream`: reads via `video_source_obj.read()`, updates `_latest_camera_frame`, submits frame non-blockingly via `_submit_live_frame(frame)` to background `_live_processing_loop()`, and substitutes `_latest_live_output()` if available.
- **Public Stream Presets (`config/cameras.json`):** Configured entries: Mux Dev HLS Test Stream (`https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8`), Iowa DOT Cedar Rapids (`https://video3.iowadot.gov:8888/cedarrapids/d6tv06lb/playlist.m3u8`), Caltrans District 4 Bay Area (`http://wzmedia.dot.ca.gov/D4/S880_at_Paseo_Grande_OC.stream/playlist.m3u8`), plus Custom URL slot. Live reachability of external DOT URLs was **not** tested in this analysis session.

---

## 11. Object Detection and Tracking

- **Custom Garbage Model Training (`runs/detect/train/`):**
  - Base: `models/detectors/yolov8n.pt`, Dataset: `datasets/garbage/litter.v1i.yolov8/data.yaml` (8 classes), `epochs=10`, `batch=16`, `imgsz=640`, `device=cpu`, training time `2973.49s`.
  - Metrics (`results.csv`): Peak `mAP50 = 0.71145` / `mAP50-95 = 0.47421` (Epoch 9); Final Epoch 10 `Precision = 0.72860`, `Recall = 0.68556`, `mAP50 = 0.71013`, `mAP50-95 = 0.47166`.
- **COCO Model:** Pretrained `models/detectors/yolov8n.pt` (80 classes) filtered to `person`, `car`, `motorcycle`, `bus`, `truck`.
- **ByteTrack Integration:** Both `garbage_model.track(...)` and `coco_model.track(...)` invoke Ultralytics' built-in `bytetrack.yaml` with `persist=True` across frames.
- **Confidence Handling Fix:** `run_person_vehicle_detection()` queries YOLO with `_COCO_CALL_CONFIDENCE = min(PERSON_CONFIDENCE, VEHICLE_CONFIDENCE)` (`0.55`) and re-checks each class threshold individually (`0.55` for both currently, `0.60` for garbage).

---

## 12. Spatial and Temporal Verification

Centralized in `dashboard_pro.py` lines 104–138:

| Parameter | Value | Scope | Role |
| :--- | :--- | :--- | :--- |
| `GARBAGE_CONFIDENCE` | `0.60` | Garbage detection | Minimum YOLO confidence to process litter object |
| `PERSON_CONFIDENCE` | `0.55` | Person detection | Minimum YOLO confidence for person |
| `VEHICLE_CONFIDENCE` | `0.55` | Vehicle detection | Minimum YOLO confidence for `car`/`motorcycle`/`bus`/`truck` |
| `PERSON_GARBAGE_DISTANCE_RATIO` | `0.18` | Littering Stage 1 | Max `point_to_bbox_distance` (`frame_width * 0.18`) for association |
| `SEPARATION_DISTANCE_RATIO` | `0.25` | Littering Stage 2 | Min distance (`frame_width * 0.25`) for separation |
| `MIN_ASSOCIATION_FRAMES` | `5` | Littering Stage 1 | Frames person must stay near garbage |
| `MIN_SEPARATION_FRAMES` | `5` | Littering Stage 2 | Frames person must remain separated |
| `MIN_STATIONARY_FRAMES` | `8` | Littering & No-Parking | Required consecutive stationary frames |
| `STATIONARY_MOVEMENT_PIXELS` | `25` px | Littering & No-Parking | Max displacement (frame-to-frame for litter; window envelope radius for vehicles) |
| `STATIONARY_WINDOW_FRAMES` | `10` | No-Parking | Sliding footpoint window for jitter-tolerant anchor radius |
| `MIN_GARBAGE_PERSISTENCE` | `2.0` s | Littering Stage 4 | Minimum wall-clock seconds since separation |
| `VERIFY_FRAMES` | `10` | Trespassing & No-Parking | Consecutive frames inside polygon |
| `TRACK_GRACE_FRAMES` | `8` | Trespassing & No-Parking | Missed frames tolerated before resetting per-track state |
| `EVIDENCE_COOLDOWN` | `5` s | Littering & Trespassing | Global per-category save cooldown (not applied to No-Parking) |
| `HIGH_RISK_THRESHOLD` | `70` | Analytics & KPI | Risk >= 70 classified as High Risk |

---

## 13. Zone Configuration

- **Defaults & Persistence:** Module defaults in `dashboard_pro.py` are 4-point trapezoids in `640x480` space; on startup, `load_zones_config()` overrides them from `config/zones_config.json` (`TRESPASS_ZONE`, `NO_PARKING_ZONE` as `np.int32` arrays).
- **Current `config/zones_config.json` on Disk (modified, uncommitted):**
  - `trespass_zone`: 3 vertices (`[[158, 120], [724, 704], [306, 706]]`)
  - `no_parking_zone`: 4 vertices (`[[830, 320], [1020, 253], [1156, 312], [939, 411]]`)
  - *Note:* Coordinates extend to `x=1156, y=706`, indicating calibration against a 1280x720 source.
- **Calibration Workflow (`#zones` in `index.html` + `initZoneEditor()` in `dashboard.js`):**
  1. Fetches `/api/snapshot` (returns latest cached raw camera frame `_latest_camera_frame` with `X-Camera-Frame: available|unavailable`, or a `640x480` placeholder).
  2. Sizes `<canvas id="zone-canvas">` to `snapshotImg.naturalWidth x naturalHeight` and maps clicks via `canvas.width / rect.width` scale factors so coordinates match raw video pixels regardless of CSS scaling.
  3. Supports switching between `trespass_zone` (crimson) and `no_parking_zone` (blue), Undo, Clear, Refresh Snapshot, and Save (`POST /api/zones`), which requires `>= 3` vertices per zone, validates integers, clears active track dictionaries for modified zones, and writes `config/zones_config.json` atomically.

---

## 14. Evidence and Violation Management

- **Risk Formula:** `risk = min(int(confidence * 45 + min(persistence, 60) * 0.5 + context_score * 35), 100)` (`context_score = 1.0` for zone infractions; `min(association_frames / 20.0, 1.0)` for littering).
- **Evidence Quality Formula:** `0.4 * min(laplacian_var / 400.0, 1.0) + 0.4 * confidence + 0.2 * context_score` (`compute_evidence_quality`).
- **Evidence Files:** Saved via `cv2.imwrite` as `evidence/<category>/YYYYMMDD_HHMMSS_ffffff.jpg` (annotated frame including boxes/zones/text overlays). Served via `/evidence/<category>/<filename>` with `ALLOWED_EVIDENCE_CATEGORIES = {"garbage", "trespassing", "noparking"}` and `os.path.basename` path traversal defense.
- **Violation History (`logs/violation_history.json`):** Stores list of dicts `{id, timestamp, violation, category, confidence, risk, persistence, evidence_quality, evidence, evidence_filename, evidence_url, [association]}`. Loaded at startup via `load_history()`, normalized in memory (`normalize_event_record()`), ID-backfilled (`_backfill_missing_ids()`), and written atomically via `atomic_json_dump()`.
- **Audit Log (`logs/alerts.txt`):** Parallel append-only text log (`209` lines). Older June 2026 lines use simple legacy format (`[ts] GARBAGE DETECTED`); newer lines use `[ts] <VIOLATION> VERIFIED | confidence=... | risk=... | evidence=...`.

---

## 15. Flask Backend Architecture

Flask `app = Flask(__name__)` (`dashboard_pro.py`), hardened via `auth.configure_security(app)` and started via `app.run(debug=_debug, use_reloader=False, threaded=True)` (`debug=False` by default):

| Route | Methods | Access / CSRF | Response Type | Purpose & Notes |
| :--- | :--- | :--- | :--- | :--- |
| `/login` | `GET`, `POST` | Public (+ CSRF) | HTML | Login page with progressive brute-force lockout & safe `next` redirect |
| `/logout` | `POST` | `@login_required` + CSRF | Redirect | Increments `session_version`, clears session, writes `auth_audit.log` |
| `/account/password` | `GET`, `POST` | `@login_required` + CSRF | HTML | Change own password & rotate session |
| `/admin/users` | `GET`, `POST` | `@admin_required` + CSRF | HTML | Admin user directory (create, role change, activate/disable, unlock, reset pw) |
| `/` | `GET` | `@login_required` | HTML (`index.html`) | Renders Operations Console using `_dashboard_context()` |
| `/start` | `POST` | `@admin_required` + CSRF | JSON / Redirect | Opens `VideoSource` from JSON/form/query params; validates `fps_cap` & URL |
| `/stop` | `POST` | `@admin_required` + CSRF | JSON / Redirect | Stops monitoring thread, releases `VideoSource`/`cap` |
| `/video_feed` | `GET` | `@login_required` (`401` if anon) | `multipart/x-mixed-replace` | Streams MJPEG frames from `generate_frames()` |
| `/evidence/<category>/<filename>` | `GET` | `@login_required` (`401` if anon) | Image / `404` | Serves JPEG evidence safely within `ALLOWED_EVIDENCE_CATEGORIES` |
| `/api/zones` | `GET`, `POST` | `GET` auth; `POST` `@admin_required` + CSRF | JSON | Reads or updates `TRESPASS_ZONE` / `NO_PARKING_ZONE` (`>= 3` pts) |
| `/api/snapshot` | `GET` | `@login_required` | `image/jpeg` | Returns `_latest_camera_frame` with `X-Camera-Frame` header |
| `/api/status` | `GET` | `@login_required` | JSON | Polled every 2s: counts, `risk_distribution`, `active_event`, `_system_status()` |
| `/api/latest-event` | `GET` | `@login_required` | JSON | Returns normalized `active_event` or `null` for toasts |
| `/api/events` | `GET` | `@login_required` | JSON + HTML partials | Re-renders all 4 partials + counts + `analytics` |
| `/api/cameras` | `GET` | `@login_required` | JSON | Returns presets from `config/cameras.json` under both `"cameras"` & `"streams"` |
| `/api/source` | `GET` | `@login_required` | JSON | Returns `VideoSource.get_info()` state, resolution, fps, and `reconnect_count` |
| `/api/me` | `GET` | `@login_required` | JSON | Returns authenticated `{id, username, role}` |
| `/api/analytics/timeline` | `GET` | `@login_required` | JSON | Returns real summary stats & date-bucketed incident counts |

---

## 16. Frontend Architecture

- **Offline-First Modular Templates (`frontend/templates/`):**
  - `base.html` + `_icons.html`: Unified Lucide SVG icon macros, local WOFF2 fonts (`frontend/static/fonts/`), `<meta name="csrf-token">`, decluttered responsive sidebar (`240px` -> `68px` icon rail at `<= 1024px`), single `56px` top bar with dynamic view title/breadcrumb, consolidated status pill, Notification Bell Popover (high-risk alerts), Account Menu dropdown, Slide-Over Incident Inspector Drawer (`460px` with Prev/Next & Lightbox link), Lightbox Modal (zoom + arrow keys), and Toast viewport.
  - Auth & Error Pages: `login.html` (split-screen atmospheric console collapsing cleanly below `960px`, capability pills, password toggle, lockout countdown enhancement), `change_password.html`, `admin_users.html` (initials avatars, role/status pills, Create User modal), `errors/{401,403,404,500}.html`.
  - `index.html` + partials (`_wall.html`, `_active_event.html`, `_violations_table.html`, `_evidence_gallery.html`, `_system_status.html`): Strict zero-inline-script CSP (`script-src 'self'`), server state passed via `<script id="civicguard-bootstrap" type="application/json">`.
- **Modular CSS Design System (`frontend/static/css/`):** `tokens.css` (luminance-stepped Dark `#080c14`->`#131b2b`->`#1a2438`, `#000000` reserved for video canvases, Light & System WCAG AA parity, Electric Blue accent, `Inter` UI + `JetBrains Mono` tabular numerals, 5px auto-hiding translucent scrollbars), `layout.css`, `components.css`, `pages.css`, imported via `style.css`.
- **Modular Vanilla JS (`frontend/static/js/`):**
  - `core.js`: Bootstrap parser, `CivicGuard.csrfFetch()`, CSP-safe `.js-fallback-img` error fallback, theme persistence, account & notification bell popovers, login lockout countdown, Create User modal, zoomable Lightbox modal, toasts.
  - `charts.js`: Theme-aware Chart.js category bar, horizontal risk tier bar, camera source gradient bar, chronological timeline bar, and overview doughnut with click drill-down into `#violations`.
  - `zones.js`: Full-bleed polygon studio canvas, live cursor XY readout, vertex counters, unsaved-edits badge, CSRF `POST /api/zones`.
  - `sources.js`: Compact single-row bar + collapsible Configure Source drawer, theater fullscreen toggle, preset dropdown, CSRF `POST /start` & `/stop`, real HUD telemetry.
  - `wall.js`: 6-tile wall with frosted top overlay pills & hover-reveal footer, Start All Previews / Pause All bulk controls, concurrency-bounded snapshot scheduler, visibility auto-pause.
  - `dashboard.js`: Unified top-bar title/breadcrumb sync, SPA navigation, `/` search, category & high-risk filters, client-side CSV export, 460px Slide-Over Incident Inspector Drawer, Evidence Dossier category tabs & sorting, 2s status polling.

---

## 17. Configuration and Dependencies

- **Environment Variables (supported in `dashboard_pro.py` & `backend/auth.py`):**
  - `CIVICGUARD_CAMERAS_CONFIG` (default `config/cameras.json`)
  - `CIVICGUARD_ZONES_CONFIG` (default `config/zones_config.json`)
  - `CIVICGUARD_EVIDENCE_DIR` (default `evidence`)
  - `CIVICGUARD_LOGS_DIR` (default `logs`)
  - `CIVICGUARD_HISTORY_FILE` (default `logs/violation_history.json`)
  - `CIVICGUARD_ALERTS_FILE` (default `logs/alerts.txt`)
  - `CIVICGUARD_AUTH_DB` (default `config/users.db`, gitignored)
  - `CIVICGUARD_AUTH_LOG` (default `logs/auth_audit.log`, gitignored)
  - `CIVICGUARD_SECRET_KEY` / `SECRET_KEY` or `CIVICGUARD_SECRET_KEY_FILE` (default `config/.secret_key`, gitignored)
  - `CIVICGUARD_COOKIE_SECURE` (`1` for HTTPS; default `0` for localhost HTTP)
  - `CIVICGUARD_IDLE_TIMEOUT_MIN` (default `30` minutes), `CIVICGUARD_SESSION_LIFETIME_HOURS` (default `8` hours)
  - `CIVICGUARD_DEBUG` (`1` enables Flask debug mode; default `0`, `use_reloader=False`)
  - `CIVICGUARD_NOPARK_DEBUG` (`1`/`true`/`yes`/`on` enables verbose `[NOPARK]` stdout diagnostics)
- **Requirements:** `requirements.txt` and `legacy/requirements_claude.txt` are clean UTF-8 matching `.venv` direct dependencies (no extra pip packages required for auth/frontend).
- **Config Files:** `config/zones_config.json`, `config/cameras.json`, `datasets/garbage/litter.v1i.yolov8/data.yaml`, `datasets/test_detection.yaml`, `datasets/test_eval.yaml`, `runs/detect/train/args.yaml`.
- **System Dependency:** `ffmpeg` and `ffprobe` executables on system `PATH` are mandatory for `SOURCE_STREAM` playback in `backend/video_source.py`.

---

## 18. Testing and Validation

- **`test_pipeline.py` (Executed `2026-12-04` after final edits via `.venv\Scripts\python.exe test_pipeline.py`):**
  - **Result:** **66 passed, 0 failed, 66 total** (clean exit `0`, isolated sandbox cleaned up).
  - **Coverage:** Original 43 assertions (updated cleanly for session auth + CSRF) plus 23 new assertions covering unauthenticated blocking (`302`/`401`), CSRF rejection (`403`), open-redirect blocking, 5-attempt brute-force lockout (`429`) & non-plaintext audit logging, `HttpOnly`/`SameSite=Lax` cookies, security headers & CSP, logout session revocation, Operator vs Admin RBAC (`403`), `/api/cameras` + `/api/analytics/timeline` + `POST /start` validation, and No-Parking `require_stationary=True` moving vs stationary vehicle verification (`TEST 24`).
- **Live Browser & HTTP Security Verification (`2026-12-04`, against isolated temp copy on `http://127.0.0.1:5000`):**
  - Browser end-to-end tour passed with **0 console errors** across Dark & Light themes, 1920/1440/1280/1024px viewports, failed login, Operator RBAC, Admin full tour, Zone Calibration save, Violations filtering/sorting/empty-notice, Lightbox zoom/next, Analytics charts, and real local video `runs\detect\runs\parking_test\parking_test.avi` (`24 FPS`, `1920x1080` overlays).
  - Live HTTP security verification confirmed `401` on `/video_feed` & `/api/status`, `403` on CSRF-less `POST /start`, `[401x5, 429]` lockout progression, `Location: /` open-redirect block, `HttpOnly; SameSite=Lax` cookie, and strict CSP/security headers.
- **`scripts/labels/validate_test_data.py` (Executed `2026-12-04`):** `126` images, `126` labels, `195` annotations, `0` invalid.
- **Syntax Compilation (`py_compile`, `2026-12-04`):** Exited `0` on `dashboard_pro.py`, `backend/auth.py`, `create_user.py`, `test_pipeline.py`.

---

## 19. Known Bugs and Technical Issues

### Confirmed Bugs (Status Updated `2026-12-04`)

1. **[RESOLVED `2026-12-04`] Public Camera Preset Dropdown (`/api/cameras` Key Mismatch):** `api_cameras()` now returns both `"cameras"` and `"streams"`, and `frontend/static/js/sources.js` reads `data.cameras || data.streams || []`. Verified in live UI and `TEST 23a`.
2. **[RESOLVED `2026-12-04`] Stream Auto-Reconnect Aborts & Status Handling:** Fixed in `feature/camera-wall` (`_handle_stream_failure()` + `_connect(..., preserve_reconnect_state=True)`), and extended in `feature/camera-wall-live-defaults` with `FFmpegVideoCapture` `avg_frame_rate` FPS parsing, HTTP `401`/`403` `BLOCKED` status detection, interruptible exponential backoff (up to `30s`), and OpenCV `FileNotFoundError` fallback.
3. **[RESOLVED `2026-12-04`] AJAX `/start` HTML Redirects & Unguarded `fps_cap`:** Converted `/start` & `/stop` to CSRF-protected `POST` returning consistent JSON error codes (`400`/`409`/`500`), validated `fps_cap` (`0..120`), and verified via `TEST 23c-d`.
4. **[RESOLVED `2026-12-04`] Dead `#table-empty-notice` & Lightbox Selector Mismatch:** `#table-empty-notice` added to `_violations_table.html`; unified `[data-fullsrc]` lightbox trigger works across gallery cards, table rows, Inspect buttons, and Active Event thumbnails.
5. **[RESOLVED `2026-12-04`] Static / Stale Telemetry Labels & Incomplete Stepper:** HUD wired to `/api/source` & `/api/status` (displaying real resolution/FPS or `"—"`), `_system_status.html` uses live source context, `#pipeline-stepper` updates dynamically, and `_active_event.html` honestly reports `"Not recorded"` for unpersisted Track/Dwell Sec.
6. **[OPEN — Minor Cleanup] Duplicate & Dead Code in `dashboard_pro.py`:** Duplicate `VIOLATION_TO_CATEGORY` / `CATEGORY_LABEL` dicts, unused `evidence_cooldown_ok` param, write-only `last_nopark_save`, and unused `_evidence_timestamp` remain untouched inside `dashboard_pro.py` to avoid unrelated pipeline refactors.
7. **[OPEN — Concurrency] Cross-Thread Race Conditions on Global Capture, Track State & YOLO Trackers:** Concurrent `/video_feed` clients still share global `video_source_obj` & YOLO `.track(persist=True)` outside `_camera_lock`, and `_reset_tracking_state()` does not reset Ultralytics internal predictors. (`use_reloader=False` was fixed so models load only once.)
8. **[RESOLVED `2026-12-04`] `test_pipeline.py` Stationary Vehicle Coverage:** Added `TEST 24a` and `TEST 24b` exercising `update_zone_track(..., require_stationary=True)` for moving vs jittering stationary vehicles.

### Suspected Bugs / Edge Cases (Require Live Runtime Reproduction)

1. **`SOURCE_STREAM` Display Flicker / Stale Overlays:** Because `generate_frames()` returns raw `frame` whenever `_latest_live_output()` is `None` (initial frames) and otherwise replaces the newly read `frame` with whatever older `processed_frame` the background `_live_processing_loop()` last completed (lines 1849–1855), the displayed video lags behind or alternates between unannotated and annotated frames if inference speed < stream FPS.
2. **`FFmpegVideoCapture` Stalls / Pipe Blocking:** If `ffmpeg` fails mid-stream after outputting partial raw bytes or stalls without EOF, `self._process.stdout.read(...)` inside `_stream_reader` may block indefinitely, causing `DEFAULT_READ_TIMEOUT` (`10.0s`) reconnect cycles even while `release()` waits up to 2s on thread join.
3. **`process_garbage_relation` Partial Separation Behavior:** Unlike `legacy/main1.py` (line 450), `dashboard_pro.py` lines 787–792 do not reset `separation_frames = 0` if a person steps between `0.18 * W` and `0.25 * W`, potentially allowing non-consecutive separation frames to accumulate.
4. **[RESOLVED `2026-12-04`] External `ffmpeg` Dependency Absence Handling & Timebase/Auth Errors:** `backend/video_source.py` now parses `avg_frame_rate` before `r_frame_rate` (clamping HLS `90000/1` timebases), detects HTTP `401`/`403` as `BLOCKED`, and falls back to `cv2.VideoCapture(uri)` if `ffmpeg` is missing (`FileNotFoundError`).

### Performance Concerns

- **Unbounded Memory Growth in Track Dictionaries:** `decay_missing_tracks()` resets counters for `trespass_tracks` and `nopark_tracks` after `TRACK_GRACE_FRAMES`, and `garbage_tracks` has no pruning at all — `track_id` entries are never evicted from memory during long-running 24/7 operation.
- **CPU Inference Bottleneck:** Training ran on `device=cpu`; inference runs two full YOLOv8n + ByteTrack passes sequentially on every processed frame without batching, half-precision GPU tuning, or frame-skipping for non-stream sources (`webcam`/`file`).
- **Dual Process Loading in Flask Debug Mode:** `app.run(debug=True, threaded=True)` enables Werkzeug's reloader by default, spawning parent + child processes and potentially loading both YOLO models twice unless `use_reloader=False`.
- **Full-History JSON Rewrite on Every Event:** `save_history()` serializes and rewrites the entire `violation_history` array on every verified event (`O(N)` disk I/O growth).

### Design Limitations

- **Single Global Polygon Calibration (`config/zones_config.json`):** Stores absolute pixel coordinates for one camera angle/resolution (`1280x720` currently on disk), causing misalignment when switching to a `640x480` webcam or a different public CCTV feed.
- **Frame-Count Persistence Instead of Time-Based Dwell:** `VERIFY_FRAMES = 10` equals ~0.33s at 30 FPS vs ~1.25s at 8 FPS, which is too short for real-world parking enforcement (where parking thresholds are typically 10–60+ seconds).
- **No Authentication / Single-Camera Global State:** Global mutable state (`camera_running`, `video_source_obj`, `active_event`) prevents multi-user or simultaneous multi-camera feeds.
- **Vehicles Evaluated as Trespassers:** `persons + vehicles` are both checked against `TRESPASS_ZONE` (`dashboard_pro.py` line 1470); any vehicle entering a shared/overlapping zone also triggers `TRESPASSING`.
- **Position-Derived Fallback ID Fragility:** When ByteTrack returns `box.id is None`, `center[0] * 10000 + center[1]` changes on a 1px shift, breaking dwell tracking on low-texture frames.

---

## 20. Performance and Optimization Opportunities

1. **Per-Camera Normalized Zones:** Store polygon coordinates normalized `[0.0..1.0]` keyed by `source_id`/`camera_name` in `config/zones_config.json` and scale dynamically to `frame_width, frame_height`.
2. **Time-Based Dwell Thresholds:** Track `first_inside_time` / `stationary_since` timestamps in `update_zone_track()` so Trespassing and No-Parking durations are invariant to camera FPS (`fps_cap`).
3. **Track Dictionary Eviction (TTL/LRU):** Periodically delete `track_id` keys from `garbage_tracks`, `trespass_tracks`, `nopark_tracks` after extended absence (e.g., > 60s).
4. **Reset Ultralytics Trackers on `/start`:** Clear/reinitialize `model.predictor.trackers` when switching video sources.
5. **GPU/CUDA & Inference Frame Skipping:** Explicit CUDA device detection (`torch.cuda.is_available()`) and configurable `inference_stride` for high-FPS local files/webcams.
6. **SQLite Migration:** Replace `violation_history.json` full-file rewrites with indexed SQLite queries (`incidents` table with `source_label`, `track_id`, `vehicle_type`, `duration_sec`).

---

## 21. Multi-Camera Configuration, Environment Variables & Benchmark Limits

- **Key Environment Variables:**
  - `CIVICGUARD_MAX_ANALYZED_CAMERAS` (default `2`): caps simultaneous `AI ACTIVE` cameras (overrides `config/cameras.json` `max_analyzed_cameras`).
  - `CIVICGUARD_CAMERAS_CONFIG` (default `config/cameras.json`), `CIVICGUARD_VIDEOS_DIR` (default `./videos`), `CIVICGUARD_ALLOW_PRIVATE_STREAMS` (`1` only if testing trusted internal RTSP/HLS feeds).
  - `CIVICGUARD_INFERENCE_BACKEND` (`auto` | `pt` | `openvino`): `auto` uses PyTorch `.pt` on CPU (`88.2 ms` combined vs `410.1 ms` OpenVINO FP32 benchmarked on i5-12450H), while `openvino` loads exported `*_openvino_model/` directories if selected.
  - `CIVICGUARD_GARBAGE_STRIDE` (default `1`, adaptive `2` when `last_inference_ms > 200.0`): optional frame stride for the secondary garbage detector under heavy CPU load.
  - `CIVICGUARD_ZONES_CONFIG`, `CIVICGUARD_EVIDENCE_DIR`, `CIVICGUARD_LOGS_DIR`, `CIVICGUARD_HISTORY_FILE`, `CIVICGUARD_ALERTS_FILE`, `CIVICGUARD_AUTH_DB`, `CIVICGUARD_AUTH_LOG`, `CIVICGUARD_SECRET_KEY`.
- **Phase 0 Measured Hardware Limits (Windows, Python 3.13.5, Torch `2.14.1+cpu`, 12 logical cores, `15.65 GB` RAM, `CUDA=False`):**
  - 1 AI pair (`best.pt` + `models/detectors/yolov8n.pt`): `12.42 FPS`, `71.5%` CPU, `571.8`→`733.4 MB` RSS (`~66–68 MB` per additional isolated model pair).
  - 2 AI pairs: `6.81 FPS/cam`, `100.0%` CPU, `766.8 MB` RSS; `2 AI + 4 Preview`: `8.46 FPS/cam` AI + `5.9 FPS/tile` preview, `99.9%` CPU, `728.2 MB` RSS.
  - `1 AI + 5 Preview`: `12.21 FPS` AI + `5.9 FPS/tile` preview, `71.7%` CPU, `614.5 MB` RSS.
- **New Multi-Camera Routes & Live Wall Behavior (`dashboard_pro.py`, `backend/camera_manager.py`, `backend/video_source.py`):**
  - `GET /api/cameras` (returns registered `cameras` + `streams` presets; non-admin `source_uri` / `url` redacted), `GET/POST /api/cameras/registry`, `PATCH/DELETE /api/cameras/registry/<id>`, `POST /api/cameras/test`
  - `POST /api/cameras/<id>/start|stop|retry|ai|monitor` (`@admin_required`, CSRF)
  - `GET /api/cameras/<id>/snapshot.jpg`, `GET /video_feed/<id>`
  - `GET /api/wall/status`, `GET/POST /api/wall/layout`, `POST /api/wall/visibility`, `POST /api/wall/reset` (`@login_required`, per-user SQLite persistence + first-login 6-camera default auto-seeding)
  - **Low-Cost Wall Preview & Zero-Lag Async AI:** `FFmpegVideoCapture` streams via single-connection `image2pipe` (`-vcodec bmp`, eliminating duplicate `ffprobe` startup delays), downscaling & throttling inside FFmpeg (`480px @ 4 FPS` for `PREVIEW`, `960px @ 10–15 FPS` for `AI ACTIVE`), smoothed by a bounded `_frame_queue` (`deque`) in `VideoSource` and staggered `0.45s/tile` in `on_wall_visible()`. In `AI ACTIVE`, `_ai_worker_loop()` runs YOLO + ByteTrack asynchronously on the newest pending frame while `_worker_loop` renders smooth video via `render_cached_overlays()` without raw/annotated flicker.
  - **Strict Per-Camera Uncalibrated Zones:** New/uncalibrated cameras (`has_camera_zones(cam_id) == False`) omit global default polygons so `process_frame()` runs littering only while displaying `"No zones configured - open Zone Configuration"` until calibrated.
- **Verified Live Public Urban Street CCTV Defaults (`config/cameras.json`, all 6 static municipal feeds `1280x720`, `20–25 FPS`):**
  1. `cam_id_jogja_margo` — `Margo Utomo — Gowongan Lor` (`1280x720 @ 25fps`, Jogja Smart Service)
  2. `cam_id_jogja_teteg` — `Margo Utomo — Utara Teteg` (`1280x720 @ 25fps`, wide sidewalk & curbside lane)
  3. `cam_id_jogja_wirosaban` — `Yogyakarta — Simpang Wirosaban` (`1280x720 @ 25fps`, shopfronts, crosswalk & scooters)
  4. `cam_id_jogja_terban` — `Yogyakarta — Simpang Terban` (`1280x720 @ 25fps`, urban intersection, parked cars & pedestrians)
  5. `cam_id_jogja_kemantren` — `Yogyakarta — Pendopo Kemantren` (`1280x720 @ 25fps`, gated plaza courtyard & street curb)
  6. `cam_id_jogja_gajahwong` — `Yogyakarta — Gajah Wong Edu Park` (`1280x720 @ 20fps`, bright pedestrian park/plaza)
  - Plus offline recorded fallback clips (`cam_demo_jogja_margo` -> `videos/demo_jogja_margo.mp4`, `cam_demo_pasar_beas` -> `videos/demo_cianjur_pasar_beas.mp4`) and `cam_local_webcam` (`0`).
  *(Verified 6/6 simultaneously `LIVE` (`ONLINE · 6/6`) in 7s in Chromium & API probe: `AI ACTIVE` `960x540` up to `9.9 FPS` worker / `84.3–112.8 ms` inference with adaptive stride vs `950.8 ms / 0.9 FPS` before, `491.1 MB` RSS, `0` console errors.)*

---

## 22. Important Files for Future Development

| File | When to Inspect |
| :--- | :--- |
| `backend/camera_manager.py` | Multi-camera registry CRUD, `videos/` & SSRF validation, `CameraPipeline` threads, isolated YOLO pairs, `MAX_ANALYZED_CAMERAS` budget & `psutil` telemetry. |
| `dashboard_pro.py` | Detection, ByteTrack tracking, spatial/temporal rules, risk/clarity scoring, evidence saving, Flask routes, v2 zones, and wall APIs. |
| `backend/video_source.py` | Webcam, looping video file, HLS/RTSP/MJPEG ingestion, FFmpeg subprocess piping, FPS capping, and `RECONNECTING` state handling. |
| `config/cameras.json` | 6 verified permanent urban street CCTV defaults (`cam_id_jogja_margo`, `cam_id_jogja_teteg`, `cam_id_jogja_wirosaban`, `cam_id_jogja_terban`, `cam_id_jogja_kemantren`, `cam_id_jogja_gajahwong`) + offline `.mp4` demo clips & webcam + `demo_streams` presets. |
| `config/zones_config.json` | Version 2 per-camera normalized + default calibrated polygon coordinates. |
| `frontend/templates/index.html`, `frontend/templates/_wall.html`, `frontend/templates/_*.html` | Operations Console layout, 6-tile Camera Wall, `"Reset to default cameras"`, zone-calibration banners, modals, and data partials. |
| `frontend/static/js/{wall,sources,zones,charts,dashboard,core}.js` | Bounded snapshot scheduler, visibility auto-pause (`visibilitychange` / `pagehide` / section change), click-to-monitor switch, reset action, and zone editor. |
| `frontend/static/css/{tokens,layout,components,pages}.css` | Design tokens, Dark/Light/System themes, and responsive wall layout rules. |
| `test_pipeline.py` | Non-destructive 98-assertion offline regression suite. |

---

## 23. Development Guidelines

1. **Canonical Runtime Only:** Target `dashboard_pro.py`, `backend/camera_manager.py`, `backend/video_source.py`, `frontend/templates/`, and `static/` — never add new features to legacy prototypes (`legacy/main.py`, `legacy/main1.py`, `legacy/dashboard.py`, `legacy/dashboard1.py`, `legacy/dashboard_live.py`, `legacy/dashboard_pro_old.py`).
2. **Preserve Verification Integrity:** Raw YOLO detections must **never** directly create verified events, evidence files, or dashboard alerts — all violations must pass `process_garbage_relation()` or `update_zone_track()` -> `create_verified_event()`. Preview tiles must never show fake boxes or create events.
3. **Keep `test_pipeline.py` Non-Destructive:** All tests must bind `CIVICGUARD_*` environment variables to a temporary sandbox directory before importing `dashboard_pro`.
4. **Public Streams Legal Boundary:** Only add intentionally public, unauthenticated government/DOT or open test streams to `config/cameras.json`.
5. **Atomic Persistence:** Always use `atomic_json_dump()` / `atomic_json_write()` when writing JSON state files (`violation_history.json`, `config/zones_config.json`, `config/cameras.json`).

---

## 24. Latest Verified Project State

- **Last Updated Date:** `2026-12-04`
- **Current Git Branch:** `feature/frontend-uiux-polish` (also includes Phase 1 pipeline fixes from `feature/ai-pipeline-optimization`)
- **Latest Verified Application Status:**
  - `dashboard_pro.py`, `backend/auth.py`, `backend/camera_manager.py`, `backend/video_source.py`, `test_pipeline.py` pass Python `py_compile`.
  - Browser UI/UX verification across Dark and Light themes (`1920/1440/1280/1024px`) confirmed 0 console errors, 0 page errors, 0 broken visible images (`50/50` table thumbnails, `24/24` Evidence Dossier frames, `6/6` live wall feeds), working Notification Bell popover, 460px Incident Inspector Drawer, Lightbox, collapsible Live Source drawer, Chart.js analytics, Polygon Studio, and Admin Create User modal. (Follow-up 1-line `.wall-tile-pill` flex-shrink CSS fix in `pages.css` could not be re-queried in Chromium due to local webview bridge `OP_TIMEOUT`.)
- **Last Tested Features:**
  - `test_pipeline.py` (offline sandbox): **98 passed, 0 failed, 98 total** (`2026-12-04`).
- **Remaining / Future Notes:**
  - Run a controlled physical-clip test for Littering 5-stage trigger and physical USB webcam; public HLS camera uptime depends on third-party municipal traffic servers (`Manage Cameras` lets Admins swap dead URLs or assign offline `videos/` clips anytime).

---

## 25. Instructions for Future AI Sessions

Before making ANY code modification, first read PROJECT_CONTEXT.md completely.

Then inspect the relevant existing source files to verify the documented implementation.

Do not rely exclusively on documentation when the actual source code is available.

Understand existing dependencies and interactions before making changes.

Never rewrite an entire working module when a targeted modification is sufficient.

Never remove existing functionality to implement a new feature.

Never introduce duplicate functionality.

Preserve existing application architecture unless a change is necessary and justified.

Do not change detection thresholds, tracking logic, zone configurations or verification parameters without understanding their impact.

After every development task:

1. Explain the proposed changes.
2. Identify affected files.
3. Implement targeted modifications.
4. Run relevant tests.
5. Check Python syntax and frontend code.
6. Verify integration wherever possible.
7. Report modified files.
8. Update PROJECT_CONTEXT.md.
9. Append the development history to DEVELOPMENT_LOG.md.
10. Record test results and remaining issues.

Never claim that a feature works without verification.

Never fabricate test results.

If documentation and source code disagree, treat the actual source code as authoritative and update the documentation.
