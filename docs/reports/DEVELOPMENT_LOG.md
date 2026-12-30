# CIVICGUARD AI – DEVELOPMENT LOG

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

## Purpose

This file maintains the chronological development history of **CivicGuard AI (`AI_Civic_Monitoring`)**, recording development sessions, architectural changes, bug fixes, testing executed, real test results, and recommended next steps.

For the authoritative current technical specification of the codebase, always read `PROJECT_CONTEXT.md` first. Earlier sessions' details are appended chronologically and must **never** be erased or rewritten.

---

## Initial Project Analysis

- **Analysis Date:** `2026-12-04`
- **Project Status at Time of Analysis:** Functional final-year major project demonstration build centered on `dashboard_pro.py` (2,255 lines) with `backend/video_source.py` (584 lines), custom YOLOv8n garbage weights (`models/detectors/best.pt`), COCO YOLOv8n (`models/detectors/yolov8n.pt`), ByteTrack tracking (`bytetrack.yaml`), interactive Flask/Chart.js frontend (`frontend/templates/index.html`, `frontend/static/js/dashboard.js`, `frontend/static/css/style.css`), and an isolated 43-assertion verification suite (`test_pipeline.py`).
- **Existing Features Observed:**
  - Multi-source `VideoSource` backend (`webcam`, `file`, `stream`) and frontend source-selector UI panel.
  - Guarded dual-YOLOv8 + ByteTrack inference (`run_garbage_detection`, `run_person_vehicle_detection`).
  - 5-stage Littering verification state machine (`process_garbage_relation` with bbox-edge distance, separation, stability, and post-separation persistence).
  - Perspective-aware 2D ground-plane polygon verification (`TRESPASS_ZONE`, `NO_PARKING_ZONE`) using bounding-box bottom-center `ground_point` and `TRACK_GRACE_FRAMES = 8` missing-track decay.
  - Stationary envelope filtering (`STATIONARY_WINDOW_FRAMES = 10`, `STATIONARY_MOVEMENT_PIXELS = 25`) in `update_zone_track(..., require_stationary=True)` for No-Parking.
  - Atomic JSON incident ledger (`logs/violation_history.json` — 103 recorded events: 57 `NO PARKING`, 46 `TRESPASSING`, 0 `LITTERING` between `2026-10-25` and `2026-11-13`), text audit log (`logs/alerts.txt` — 209 lines), and JPEG evidence archive (`evidence/` — 53 garbage, 60 noparking, 95 trespassing).
  - Risk scoring (`calculate_risk`) and single-frame Laplacian blur clarity scoring (`compute_evidence_quality`).
  - Interactive browser polygon Zone Calibration (`/api/snapshot`, `/api/zones`, `config/zones_config.json`).
  - 2-second AJAX dashboard polling (`/api/status`, `/api/events`, `/api/latest-event`), Chart.js analytics, toast alerts, evidence lightbox, and Dark/Light/System theme selector.
- **Confirmed Bugs Identified:**
  1. `/api/cameras` returns `{"streams": ...}` while `frontend/static/js/dashboard.js` reads `data.cameras || []`, breaking public preset loading in `#stream-preset-select`.
  2. `VideoSource._handle_stream_failure()` calls `_connect()`, which overwrites `self.status = "ERROR"` on failure; `generate_frames()` then sees `"ERROR" != "RECONNECTING"` and permanently stops monitoring on the first failed reconnect rather than retrying up to `max_reconnects`.
  3. `/start` returns HTML `redirect("/")` even for AJAX callers when `camera_running` is already `True` or on fallback webcam open failure, and lacks `ValueError` handling on `fps_cap`.
  4. Dead `#table-empty-notice` DOM selector in `dashboard.js` (`applyTableFilters`), and lightbox selector mismatches between `dashboard.js` and `_active_event.html` / `_violations_table.html`.
  5. Hardcoded UI telemetry (`"STREAMING 30 FPS"`, `"RES: 640×480"`, `"NOT AVAILABLE"` for Camera/Zone/Track, `cv2.VideoCapture(0)` in `_system_status.html`, and hardcoded `is-pending` on stepper steps `02`/`03`).
  6. Duplicate constants (`VIOLATION_TO_CATEGORY`, `CATEGORY_LABEL`) and unused/dead symbols (`evidence_cooldown_ok` param, unused `last_nopark_save` write, unused `_evidence_timestamp`) in `dashboard_pro.py`.
  7. Missing locking around `video_source_obj.read()` / `process_frame()` in `generate_frames()`, shared non-thread-safe YOLO `.track(persist=True)` across concurrent `/video_feed` clients, and no Ultralytics tracker reset in `_reset_tracking_state()`.
  8. `test_pipeline.py` Tests 7–9 omit `require_stationary=True`, leaving No-Parking stationary-vs-moving filtering uncovered by automated tests.
- **Suspected Issues Identified (Not Runtime-Reproduced):**
  - Visual flicker or frame-to-overlay lag in `SOURCE_STREAM` mode due to asynchronous `_submit_live_frame` / `_latest_live_output` fallback to raw frames.
  - Potential `ffmpeg` `stdout.read()` blocking on stalled streams in `FFmpegVideoCapture`.
  - Non-consecutive `separation_frames` accumulation in `dashboard_pro.py` when a person lingers between `0.18 * W` and `0.25 * W` (unlike `legacy/main1.py`, which reset `separation_frames = 0`).
  - Lack of OpenCV `VideoCapture` fallback for `SOURCE_STREAM` when external `ffmpeg`/`ffprobe` binaries are absent from `PATH`.
- **Existing Limitations Identified:**
  - Single global absolute-pixel `config/zones_config.json` (not normalized `[0..1]` and not scoped per camera/source).
  - Frame-count persistence (`VERIFY_FRAMES = 10`) instead of FPS-independent wall-clock duration.
  - Unbounded growth of `track_id` keys in `garbage_tracks`, `trespass_tracks`, and `nopark_tracks` over long uptime.
  - No database (flat JSON file rewritten on every event) and no user authentication/authorization.
  - `TRESPASS_ZONE` tests `persons + vehicles` (`dashboard_pro.py` line 1470), so vehicles inside the trespass zone also log `TRESPASSING`.
- **Initial Git State:**
  - Branch: `main` (up to date with `origin/main`; also exists local branch `backup-before-large-file-cleanup`).
  - Latest Commit: `f9113b92b485cd88710c2a254fbd0db0697e09d2` (`2026-11-13 18:09:08 +0530` — `"Final Major project demosnatration(added live cctv footage and updated dashboard)"`).
  - Working Tree Status: 1 modified tracked file (`config/zones_config.json`, unstaged).
- **Tests Performed & Actual Results (`2026-12-04`):**
  - `.venv\Scripts\python.exe test_pipeline.py`: **43 passed, 0 failed, 43 total** (isolated sandbox cleaned up; production files untouched).
  - `.venv\Scripts\python.exe scripts/labels/validate_test_data.py`: **126 images, 126 label files, 195 annotations, 0 missing, 0 invalid lines**.
  - `.venv\Scripts\python.exe -m py_compile dashboard_pro.py backend/video_source.py test_pipeline.py tests/manual/public_cctv.py`: **Exit code 0** (all compiled cleanly).
  - Live Flask server, webcam capture, and public HLS stream playback (`tests/manual/public_cctv.py`): **Not executed** in this analysis-only session.

---

## Development History

### Pre-Documentation Git History (Reconstructed Strictly From `git log`)

> *Note:* Detailed session prompts, manual test logs, and runtime troubleshooting notes from commits prior to `2026-12-04` are **unavailable** in the repository. Only commit timestamps, messages, and changed file statistics from `git log` are recorded below:

- **`2026-06-14` (`db416fd` – `27eaf2a`):** Initial repository setup with standalone OpenCV detection prototypes (`legacy/main.py`, `legacy/webcam_detect.py`, `legacy/trespassing_detect.py`, `legacy/noparking_detect.py`), early inline-HTML Flask dashboards (`legacy/dashboard.py`, `legacy/dashboard1.py`), YOLO training/test scripts (`training/train.py`, `scripts/predict.py`, `tests/manual/yolo.py`), and `README.md`.
- **`2026-10-20` (`46314b6` — *"Update civic monitoring project"*):** Added `legacy/main1.py`, `legacy/dashboard_live.py`, `dashboard_pro.py`, `legacy/dashboard_pro_old.py`, full Jinja templates + CSS/JS + local Chart.js bundle, `test_pipeline.py`, `config/zones_config.json`, `models/detectors/yolov8n.pt`, and YOLOv8 garbage training run artifacts (`models/detectors/best.pt`).
- **`2026-10-26` (`a038051` — *"Improve CivicGuard live cctv camera added and violation detection"*):** Added `backend/video_source.py`, `config/cameras.json`, `tests/manual/public_cctv.py`, test-label conversion/validation scripts (`scripts/labels/convert_test_labels.py`, `scripts/labels/clip_test_label_edges.py`, `scripts/labels/inspect_bad_labels.py`, `scripts/labels/validate_test_data.py`), multi-source updates in `dashboard_pro.py`, `frontend/templates/index.html`, `frontend/static/js/dashboard.js`, `frontend/static/css/style.css`, and updated `config/zones_config.json`.
- **`2026-11-13` (`f9113b9` — *"Final Major project demosnatration(added live cctv footage and updated dashboard)"*):** Added `.live-telemetry-strip` and `.pipeline-stepper` in `frontend/templates/index.html`, `"Camera / Zone / Track: NOT AVAILABLE"` in `frontend/templates/_active_event.html`, live KPI counters in `frontend/static/js/dashboard.js`, CSS updates in `frontend/static/css/style.css`, and updated `config/zones_config.json`.

---

### 2026-12-04 – Initial Complete Project Analysis & Permanent Memory Creation

**Objective:**
Perform a complete, strictly read-only technical audit of the CivicGuard AI (`AI_Civic_Monitoring`) codebase, Git state, datasets, configuration, frontend/backend integration, and verification pipeline, and establish permanent project documentation (`PROJECT_CONTEXT.md` and `DEVELOPMENT_LOG.md`) in the repository root.

**Changes Made:**
This session involved **only project inspection, safe read-only test execution, and documentation creation**. No Python, HTML, CSS, JavaScript, JSON, model, or configuration files were modified, deleted, or refactored. Pre-existing unstaged changes in `config/zones_config.json` were preserved untouched.

**Files Modified:**
- None (strictly preserved all existing application and configuration files).

**Files Created:**
- `PROJECT_CONTEXT.md` — Comprehensive 25-section technical reference covering overview, status, stack, directory layout, real runtime architecture, module-by-module analysis, detection/tracking/zone/evidence implementations, Flask/frontend contracts, verified test results, confirmed/suspected bugs, performance debt, roadmap, and mandatory instructions for future AI sessions.
- `DEVELOPMENT_LOG.md` — Chronological development record establishing initial project baseline, reconstructed Git milestones, and session audit log.

**Bugs Fixed:**
- None (analysis and documentation phase only; 8 confirmed bugs and 4 suspected issues documented in `PROJECT_CONTEXT.md` Section 19).

**Testing Performed:**
1. Executed `.venv\Scripts\python.exe test_pipeline.py` (isolated temp sandbox).
2. Executed `.venv\Scripts\python.exe scripts/labels/validate_test_data.py` (read-only dataset check).
3. Executed `.venv\Scripts\python.exe -m py_compile dashboard_pro.py backend/video_source.py test_pipeline.py tests/manual/public_cctv.py`.
4. Executed `.venv\Scripts\python.exe -m pip list` and `where.exe ffmpeg ffprobe`.
5. Inspected `git status`, `git branch`, `git log`, and `git diff config/zones_config.json`.

**Test Results:**
- `test_pipeline.py`: **43 passed, 0 failed, 43 total** (exit code `0`; temporary sandbox cleaned up).
- `scripts/labels/validate_test_data.py`: **126 images, 126 label files, 195 annotations, 0 missing pairs, 0 invalid lines** (exit code `0`).
- `py_compile`: **Exit code 0** across all 4 checked Python files.
- Environment verification: `.venv` uses Python `3.13.5`, `Flask 3.1.3`, `ultralytics 8.4.177`, `torch 2.14.1`, `opencv-python 5.0.0.93`, `numpy 2.5.4`; system `ffmpeg.exe` & `ffprobe.exe` present at `C:\ffmpeg\ffmpeg-9.0.2-essentials_build\bin\`.
- Live camera/stream end-to-end execution: **Not tested** (outside scope of analysis-only session).

**Current Status:**
Permanent project memory (`PROJECT_CONTEXT.md` and `DEVELOPMENT_LOG.md`) created and validated against actual repository source code and safe tests. Application code remains unmodified on `main` (`f9113b9`) with pre-existing unstaged edit in `config/zones_config.json`.

**Pending Issues:**
- `/api/cameras` returns `"streams"` while `dashboard.js` reads `"cameras"` (breaks preset dropdown).
- `VideoSource._handle_stream_failure()` + `_connect()` status overwrite (`"ERROR"` clobbers `"RECONNECTING"`) halts stream retries after 1 attempt.
- AJAX `/start` edge-case redirects (`camera_running == True`, fallback error, unguarded `int(fps_cap)`).
- Static/stale UI telemetry (`30 FPS`, `640×480`, `NOT AVAILABLE`, `is-pending` stepper states, `#table-empty-notice`).
- Thread-safety / Ultralytics tracker reset gaps across `/start`–`/stop` and concurrent `/video_feed` clients.
- `test_pipeline.py` lacks `require_stationary=True` tests for moving vs stationary vehicles.
- Live Littering pipeline verification unconfirmed in `logs/violation_history.json` (0 historical `LITTERING` rows).

**Next Steps:**
1. Review `config/zones_config.json` uncommitted changes and decide whether to keep/commit or adjust calibrated polygons.
2. Fix High-Priority integration bugs in a dedicated development session:
   - Align `/api/cameras` (`streams` vs `cameras`) in `dashboard_pro.py` / `frontend/static/js/dashboard.js`.
   - Fix `VideoSource` reconnection state machine so `RECONNECTING` persists across retries up to `max_reconnects`.
   - Make all `/start` & `/stop` responses JSON-safe for AJAX callers and handle invalid `fps_cap`.
   - Add automated tests in `test_pipeline.py` for `update_zone_track(..., require_stationary=True)`, `/api/cameras`, `/api/source`, and `VideoSource` reconnect behavior.
3. Implement Medium-Priority improvements: normalized per-source zone polygons, wall-clock dwell verification, tracker reset on `/start`, track dictionary eviction, and capturing `source_label` + `track_id` in verified events.


---

### 2026-12-04 – Security Hardening (Auth/RBAC/CSRF) & Operations Console Frontend Redesign

**Objective:**
Implement production-grade authentication, role-based access control, CSRF protection, brute-force lockout, and security headers across CivicGuard AI, while redesigning the frontend into an offline-ready, video-first Operations Console and resolving documented frontend/API integration bugs.

**Changes Made:**
1. Created `backend/auth.py` and `create_user.py` providing SQLite user management (`config/users.db`), Werkzeug `scrypt` password hashing, server-side `session_version` revocation, idle/lifetime session timeouts, `X-CSRFToken` / form CSRF checks, progressive IP+username lockout, open-redirect validation, strict zero-inline-script CSP & security headers, and `logs/auth_audit.log`.
2. Integrated authentication, `/login`, `/logout`, `/account/password`, `/admin/users`, `/api/me`, `/api/analytics/timeline`, and `@admin_required` enforcement into `dashboard_pro.py`; converted `/start` and `/stop` to CSRF-protected `POST` routes with validated `fps_cap` and consistent JSON errors; fixed `/api/cameras` to return both `"cameras"` and `"streams"`; exposed real `source_width`/`source_height`/`source_fps`/`source_fps_cap` in `_system_status()` and `/api/source`; disabled Werkzeug debug/reloader by default.
3. Removed external Google Fonts CDN link, bundled `Inter` (400/500/600/700) and `JetBrains Mono` (400/600) WOFF2 fonts locally under `frontend/static/fonts/`, and unified all UI icons via `frontend/templates/_icons.html`.
4. Built modular CSS design system (`tokens.css`, `layout.css`, `components.css`, `pages.css`, `style.css`) aligning Dark, Light, and System themes, consistent category tokens (Littering=Amber, Trespassing=Red, No-Parking=Blue), and risk tiers (Green/Amber/Red).
5. Rebuilt `frontend/templates/base.html`, `index.html`, partials (`_active_event.html`, `_violations_table.html`, `_evidence_gallery.html`, `_system_status.html`), auth pages, and `401`/`403`/`404`/`500` error pages.
6. Split and upgraded client-side JS into `core.js`, `charts.js`, `zones.js`, `sources.js`, and `dashboard.js` with CSRF fetch handling, table sorting, `#table-empty-notice`, zoomable Prev/Next Evidence Lightbox Drawer, KPI/chart drill-downs, and honest live telemetry wiring.
7. Expanded `test_pipeline.py` from 43 to 66 isolated assertions and updated `README.md`, `PROJECT_CONTEXT.md`, `requirements.txt`, `legacy/requirements_claude.txt`, and `.gitignore`.

**Files Modified:**
- `dashboard_pro.py` — Auth integration, RBAC, `POST /start` & `/stop`, `/api/cameras` fix, `/api/me`, `/api/analytics/timeline`, real source telemetry, security headers, non-debug default.
- `frontend/templates/index.html`, `frontend/templates/_active_event.html`, `frontend/templates/_violations_table.html`, `frontend/templates/_evidence_gallery.html`, `frontend/templates/_system_status.html` — Redesigned templates & synchronized semantic classes.
- `frontend/static/css/style.css` — Modular CSS manifest.
- `frontend/static/js/dashboard.js` — Navigation, sorting, filtering, drill-downs, and polling controller.
- `test_pipeline.py` — Authenticated sandbox tests + 23 new security, RBAC, API, and stationary vehicle assertions.
- `.gitignore`, `requirements.txt`, `legacy/requirements_claude.txt`, `README.md`, `PROJECT_CONTEXT.md`.

**Files Created:**
- `backend/auth.py`, `create_user.py`
- `frontend/templates/base.html`, `frontend/templates/_icons.html`, `frontend/templates/login.html`, `frontend/templates/change_password.html`, `frontend/templates/admin_users.html`, `frontend/templates/errors/{401,403,404,500}.html`
- `frontend/static/fonts/{inter-latin-400..700,jetbrains-mono-latin-400,600}.woff2`
- `frontend/static/css/{tokens,layout,components,pages}.css`
- `frontend/static/js/{core,charts,zones,sources}.js`

**Bugs Fixed:**
- `/api/cameras` JSON key mismatch (`"streams"` vs `"cameras"`).
- `POST /start` & `/stop` inconsistent HTML redirects and unguarded `fps_cap`.
- Missing `#table-empty-notice` and mismatched Lightbox trigger selectors.
- Partial-to-CSS class drift across `_active_event.html`, `_violations_table.html`, `_evidence_gallery.html`, and `_system_status.html`.
- Hardcoded HUD/system telemetry (`STREAMING 30 FPS`, `RES: 640x480`, `NOT AVAILABLE`, `cv2.VideoCapture(0)`), category color mismatch, and external Google Fonts CDN dependency.
- Missing `require_stationary=True` coverage in `test_pipeline.py`.

**Testing Performed:**
1. `.venv\Scripts\python.exe -m py_compile dashboard_pro.py backend/auth.py create_user.py test_pipeline.py`
2. `.venv\Scripts\python.exe test_pipeline.py` (isolated temp sandbox)
3. Live Flask server browser verification across Dark & Light themes, 1920/1440/1280/1024px viewports, failed login, Operator RBAC, Admin tour, Zone calibration, Violations filtering/sorting, Lightbox navigation, Analytics charts, and local video `runs\detect\runs\parking_test\parking_test.avi`.
4. Live HTTP security probe verifying `401`, `403`, `429`, `Location: /`, `HttpOnly`/`SameSite=Lax`, and strict CSP headers.

**Test Results:**
- `py_compile`: **Passed (exit code 0)**.
- `test_pipeline.py`: **66 passed, 0 failed, 66 total** (post-final-edit).
- Browser E2E tour: **All steps passed, 0 console errors**; local video streamed at `24 FPS`, `1920x1080` with YOLO overlays.
- Live HTTP security check: `/video_feed` -> `401`, `/api/status` -> `401`, CSRF-less `POST /start` -> `403`, brute-force -> `[401, 401, 401, 401, 401, 429]`, open-redirect -> `302 /`.
- External public HLS streams & physical webcam hardware: **Not tested live** in this session.

**Current Status:**
Code committed on branch `feature/frontend-redesign-auth`. All existing data files (`violation_history.json`, `alerts.txt`, `evidence/`, `config/zones_config.json`) remain preserved intact.

**Pending Issues:**
- Non-UI backend issues in `backend/video_source.py` (`_handle_stream_failure()` + `_connect()` `"ERROR"` status overwrite) and `dashboard_pro.py` (concurrent `/video_feed` locking, ByteTrack predictor reset on `/start`, track dictionary eviction).
- Live Littering 5-stage trigger not yet captured on real footage (0 historical `LITTERING` entries in `violation_history.json`).

**Next Steps:**
1. Address non-UI `backend/video_source.py` reconnect state bug and `dashboard_pro.py` concurrency/tracker-reset improvements in a dedicated backend session.
2. Add normalized per-source polygon persistence (`config/zones_config.json`) and time-based dwell thresholds.


---

### 2026-12-04 – 6-Tile Multi-Camera Wall, Isolated AI Budget & Per-Camera Zones

**Objective:**
Replace the single plain-white `CAMERA OFFLINE` `Primary Optical Feed` on Overview with a commercial-grade 6-tile **Camera Wall** (`3×2` responsive grid), per-camera `PREVIEW` vs `AI ACTIVE` isolation within `MAX_ANALYZED_CAMERAS`, themed placeholder states, per-user saved layouts, and camera-aware incidents/zones.

**Changes Made:**
1. **Benchmarks & AI Budget (`MAX_ANALYZED_CAMERAS=2`):** Measured CPU-only inference (`1` AI: `12.42 FPS`, `71.5%` CPU; `2 AI + 4 Preview`: `8.46 FPS/cam` + `5.9 FPS/tile`, `99.9%` CPU, `728.2 MB` RSS) and capped default `max_analyzed_cameras=2` with lazy isolated `(best.pt, models/detectors/yolov8n.pt)` ByteTrack model pairs (`~68 MB` each).
2. **Created `backend/camera_manager.py`:** Built `CameraManager` & `CameraPipeline` workers, `videos/` path sandboxing (no `..` traversal), SSRF/scheme validation + credential stripping, `Test Connection` probe, webcam conflict rejection (`409`), AI budget enforcement + swap, and real `psutil` system telemetry.
3. **Fixed `backend/video_source.py` & `backend/auth.py`:** Fixed `_handle_stream_failure()` / `_connect()` so `"RECONNECTING"` status persists across retries, added `loop=True` for `SOURCE_FILE`, added SQLite `user_wall_preferences` per-user storage (`GET/POST /api/wall/layout`), and extended `_NON_ACTIVITY_PATHS` for wall/snapshot/stream routes.
4. **Updated `dashboard_pro.py`:** Parameterized `process_frame(frame, ctx=None)` and `create_verified_event(..., camera_id, camera_name, track_id)`, fixed pre-detection raw-frame capture (`clean_frame`) so zone overlays never blind YOLO, added v2 per-camera normalized zones (`config/zones_config.json`), collision-safe evidence filenames, `?v=<mtime>` static asset cache-busting, dark themed stream placeholders, and `/api/cameras/*` + `/api/wall/*` + `/video_feed/<id>` endpoints.
5. **Upgraded Frontend (`_wall.html`, `index.html`, `pages.css`, `wall.js`, `sources.js`, `zones.js`, `charts.js`, `dashboard.js`):** Built the 6-tile `3×2` Overview wall + slim telemetry strip, concurrency-bounded snapshot scheduler (`<= 3` simultaneous `/api/cameras/<id>/snapshot.jpg` requests + `IntersectionObserver`), Enlarged MJPEG lightbox (`Open in Live Surveillance`), Admin `Manage Cameras` & `AI Slot Budget Full` swap modals, drag-and-drop swap, auto-focus violation highlight (`12s` cooldown), per-camera zone target selector, and camera filters/chart.
6. **Offline Media Config & Docs:** Seeded 6 offline camera entries in `config/cameras.json`, created `videos/README.txt` (git-ignored `videos/`), expanded `test_pipeline.py` from 66 to 85 assertions, and added the 5-minute demo script to `README.md`.

**Files Created:**
- `backend/camera_manager.py`, `frontend/templates/_wall.html`, `frontend/static/js/wall.js`, `videos/README.txt` (git-ignored).

**Files Modified:**
- `dashboard_pro.py`, `backend/video_source.py`, `backend/auth.py`, `config/cameras.json`, `requirements.txt`
- `frontend/templates/{base,_icons,_active_event,_violations_table,_evidence_gallery,login,admin_users,index}.html`
- `frontend/static/css/pages.css`, `frontend/static/js/{sources,zones,charts,dashboard}.js`
- `test_pipeline.py`, `README.md`, `PROJECT_CONTEXT.md`, `DEVELOPMENT_LOG.md`

**Bugs Fixed:**
- Pre-detection polygon fill blinding YOLO when calibrated zones overlap bounding boxes (`process_frame` now runs YOLO on un-tinted `clean_frame`).
- Plain-white `CAMERA OFFLINE` MJPEG frame clashing with Dark theme; Overview & `#live` now render themed placeholder overlays.
- `VideoSource` overwriting `"RECONNECTING"` with `"ERROR"` on failed reconnects.
- HTML5 `pattern` regex syntax errors in Chromium `/v` mode.
- Telemetry strip SVG sparkline overflowing `.strip-card`.

**Testing Performed & Results:**
- `py_compile` (`dashboard_pro.py`, `backend/auth.py`, `backend/camera_manager.py`, `backend/video_source.py`, `test_pipeline.py`): **Passed (exit code 0)**.
- `test_pipeline.py` (isolated sandbox): **85 passed, 0 failed, 85 total** (includes 20x rapid switch with 0 leaked worker threads, `409` AI budget/swap, `VIDEO_MISSING` 404, per-camera CV isolation, concurrent writes, SSRF/path/RBAC/CSRF, v2 zones, saved views, `VideoSource` reconnects).
- Playwright Live E2E (`127.0.0.1:5055`): **Passed, 0 console errors** — verified Operator vs Admin RBAC, per-user layout persistence across refresh, 6/6 live tiles, offline & missing-file placeholders, AI budget swap modal, Enlarged modal + `#live` switch, Spotlight layout, Dark & Light themes, 1920/1440/1280/1024px viewports, and live verified `NO PARKING` violation (`North Parking Gate` banner, toast, `Active Event`, `#violations`, `#evidence`).
- External public HLS streams & physical webcam hardware: **Not tested live** in this session.

**Current Status:**
Committed on branch `feature/camera-wall`. Legacy data files (`violation_history.json`, `alerts.txt`, `evidence/`, and user `config/zones_config.json`) remain preserved.


---

### 2026-12-04 – Live 6-Camera CCTV Defaults, Auto-Pause Lifecycle & Uncalibrated Zone Safety

**Objective:**
Make the 6-tile Overview Camera Wall immediately alive at login with 6 verified public live CCTV feeds auto-assigned for new/unconfigured users, add low-cost preview auto-start + idle/tab-hidden/logout auto-pause, enforce non-admin raw stream URL redaction, and prevent global `config/zones_config.json` polygons from triggering false Trespassing/No-Parking alerts on uncalibrated cameras.

**Changes Made:**
1. **Verified Public Live CCTV Registry (`config/cameras.json`):** Replaced stale/missing offline defaults and unreachable HTTP Caltrans D4 stream with 6 `ffprobe`/`ffmpeg`-verified official public HLS streams (`cam_kr_spatic_46`, `cam_id_jogja_margo`, `cam_us_caltrans_la196`, `cam_us_iowa_cr`, `cam_us_iowa_qc14`, `cam_us_caltrans_d4`) including `country`, `agency`, `attribution`, `public_notice`, `is_demo_footage`, and `fps_cap=4`, while keeping local demo fallback (`cam_gate_north`), webcam (`cam_local_webcam`), and refreshed `demo_streams`.
2. **Stream Decoder Hardening (`backend/video_source.py`):** Fixed `FFmpegVideoCapture._probe()` to prefer `avg_frame_rate` and clamp invalid HLS timebases (`>120 FPS` like `90000/1`), detected HTTP `401`/`403` errors as `BLOCKED`, added `cv2.VideoCapture` fallback if `ffmpeg` is absent (`FileNotFoundError`), and used interruptible `stop_event` exponential backoff (`<=30s`).
3. **Preview Lifecycle & Asynchronous Open (`backend/camera_manager.py`):** Added non-blocking `async_open=True` startup so slow/dead streams do not stall sibling tiles, throttled `MODE_PREVIEW` to ~`4 FPS` and `<=480px` wide Q72 JPEGs, propagated `BLOCKED` state, exposed `zones_configured` + optional `include_uri` redaction on `to_status_dict()`, and added `on_wall_visible()` / `on_wall_hidden()` / `on_viewer_left()` / `reap_idle_viewers(idle_seconds=18.0)` (`wall-idle-reaper` daemon).
4. **Backend API, Redaction & Uncalibrated Zone Safety (`dashboard_pro.py`, `backend/auth.py`):**
   - Added `_is_admin_viewer()` and stripped raw stream URLs from Operator/non-admin responses (`/api/wall/status`, `/api/cameras`, `/api/cameras/registry`, `/api/source`, SSR bootstrap).
   - Updated `_wall_preferences_for_user()` to auto-seed tiles 1–6 on first login or invalidated legacy slots while honoring saved user layouts; added `POST /api/wall/reset` and `POST /api/wall/visibility` (added to `backend/auth.py` `_NON_ACTIVITY_PATHS`).
   - Added `atexit.register(camera_manager.stop_all)` and logout `on_viewer_left()` cleanup.
   - Updated `has_camera_zones()`, `get_zones_for_camera()`, `save_zones_config()`, `api_zones()`, and `process_frame()` so uncalibrated multi-camera feeds receive `None` zones (0 false Trespass/No-Parking alerts) and display `"No zones configured - open Zone Configuration"`.
5. **Wall UI & Controls (`frontend/templates/_wall.html`, `frontend/templates/index.html`, `frontend/static/js/{wall,sources,zones,dashboard}.js`, `frontend/static/css/pages.css`):** Added `"Reset to default cameras"` button, location/agency tile subtitles, `DEMO` badge for sample footage, `BLOCKED` placeholder & status styling, `"No zones configured"` wall & live callouts with Admin navigation shortcut, and `visibilitychange` / `pagehide` / section-change visibility heartbeats.
6. **Tests & Docs (`test_pipeline.py`, `README.md`, `PROJECT_CONTEXT.md`, `DEVELOPMENT_LOG.md`):** Expanded `test_pipeline.py` from 85 to 93 offline sandbox assertions (`TEST 31`–`TEST 35`) and documented live stream replacement & offline clip fallback in `README.md`.

**Files Modified:**
- `config/cameras.json`, `backend/video_source.py`, `backend/camera_manager.py`, `dashboard_pro.py`, `backend/auth.py`
- `frontend/templates/_wall.html`, `frontend/templates/index.html`, `frontend/static/css/pages.css`, `frontend/static/js/{wall,sources,zones,dashboard}.js`
- `test_pipeline.py`, `README.md`, `PROJECT_CONTEXT.md`, `DEVELOPMENT_LOG.md`

**Testing Performed & Results:**
- `py_compile`: **Passed (exit code 0)**.
- `test_pipeline.py` (offline sandbox): **93 passed, 0 failed, 93 total** (default 6-camera seeding vs saved prefs priority & `POST /api/wall/reset`, Operator URL redaction, uncalibrated zero-false-zones, visibility pause / idle reaper / logout cleanup, HTTP 403 `BLOCKED` state, zero leaked worker threads).
- Live 6-Stream Playwright E2E (`http://127.0.0.1:5055`): **Passed, 0 uncaught console errors** — verified all 6 public CCTV streams `LIVE` at first Operator login (`6 / 6`, `CPU 0%`, `313 MB` RSS), non-admin URL redaction, picker + `Reset to default cameras`, Dark & Light themes (`1920/1440/1280/1024px`), Admin click-to-monitor + uncalibrated zone prompt (`0` false alerts), single-stream failure isolation (`5 / 6` live) and recovery (`6 / 6 LIVE`).

**Current Status:**
Committed on branch `feature/camera-wall-live-defaults`. Legacy data files (`logs/violation_history.json`, `logs/alerts.txt`, `evidence/`, and user `config/zones_config.json`) preserved untouched.


---

### 2026-12-04 – Reproducible Baseline Accuracy Evaluation (`evaluation/baseline/evaluate.py` & `BASELINE_ACCURACY_REPORT.md`)

**Objective:**
Establish an unmodified, reproducible baseline accuracy measurement across existing repository videos, configured public CCTV feeds, and labeled garbage test images prior to changing any models, thresholds, zones, or detection algorithms.

**Work Performed (Evaluation-Only — Production Detection Code Unmodified):**
1. **Video & Archive Inventory:** Audited both pre-existing `.avi` files (`runs/detect/runs/parking_test/parking_test.avi` and `parking_test-2/parking_test.avi`, identified as moving dashcam footage with pre-burned YOLO boxes) plus 3 deterministic clips recorded from already-configured `config/cameras.json` feeds (`jogja_margo_baseline.mp4` matching `config/zones_config.json`, `seoul_spatic46_baseline.mp4`, `caltrans_la196_baseline.mp4`) and 208 historical `evidence/` captures (`0` litter-throwing CCTV clips in repo).
2. **Ground-Truth Dataset & Harness:** Built manually verified `evaluation/baseline/annotations/ground_truth_events.json` (`.csv`) and `evaluation/baseline/annotations/video_inventory.json`, and created isolated `evaluation/baseline/evaluate.py` (using `CIVICGUARD_*` sandbox overrides so production logs, evidence, and `config/zones_config.json` remain untouched).
3. **Measured Baseline Metrics (Unmodified Pipeline):**
   - **Trespassing:** `TP=2`, `FP=1` (duplicate ID switch), `FN=4` -> **Precision `66.7%`**, **Recall `33.3%`**, **F1 `44.4%`** (avg delay `2.79s`).
   - **No-Parking:** `TP=1`, `FP=3` (`3×` duplicate triggers on white hatchback), `FN=2` (missed stationary motorcycles) -> **Precision `25.0%`**, **Recall `33.3%`**, **F1 `28.6%`** (avg delay `0.89s`).
   - **Littering:** `TP=0`, `FP=0`, `FN=0` across `5,881` unique video frames (`6,464` total frames processed) -> **Precision / Recall / F1 = N/A** (insufficient throwing ground-truth video).
   - **Garbage Object Detection (`best.pt` on `datasets/test_detection.yaml`, 126 images / 195 instances):** Production `conf=0.60`: Precision `0.7015`, Recall `0.4465`, mAP@0.5 `0.4213`, mAP@0.5:0.95 `0.3014` (`conf=0.001`: mAP@0.5 `0.6270`).
   - **CPU Throughput (`i5-12450H`):** `9.04–11.00 FPS` across 1280×720 / 1920×1080 runs; `0` crashes; `0` YOLO detections across 583 nighttime Seoul frames (`conf=0.55`).
4. **Failure Capture & Report:** Saved annotated failure screenshots into `evaluation/baseline/failure_cases/{trespassing,no_parking,littering}/` and documented full root-cause findings in `BASELINE_ACCURACY_REPORT.md`.

**Files Created:**
- `evaluation/baseline/evaluate.py`, `BASELINE_ACCURACY_REPORT.md`, `evaluation/baseline/{annotations/*,clips/*,failure_cases/*,logs/baseline_results.json,visualizations/*}`.

**Production Code Untouched:**
`dashboard_pro.py`, `backend/video_source.py`, `backend/camera_manager.py`, `backend/auth.py`, `config/zones_config.json`, `logs/`, `evidence/`, and model `.pt` weights remain completely unmodified.


---

### 2026-12-04 – Operations Console Frontend UI/UX Upgrade (`feature/frontend-uiux-polish`)

**Objective:**
Elevate the entire CivicGuard AI frontend (`/login`, app shell, Overview Camera Wall, Live Surveillance, Violations Ledger, Evidence Dossier, Analytics & Risk, Zone Configuration, System Status, and User Management) into a calm, high-craft, video-first commercial operations console while strictly preserving all backend AI pipelines, RBAC, CSRF, zero-inline-script CSP, and offline assets.

**Changes Made:**
1. **Design System & Surface Hierarchy (`frontend/static/css/{tokens,layout,components,pages}.css`):**
   - Replaced flat boxes with stepped Dark luminance hierarchy (`#080c14` canvas, `#0d131f` sidebar, `#131b2b` elevated cards, `#1a2438` popovers/drawers, `#000000` strictly reserved for video viewports), crisp `1px rgba(255,255,255,0.07)` borders, optical off-white text tokens, Electric Blue (`#3b82f6`) accent, `Inter` for all UI text with `JetBrains Mono` (`tabular-nums`) restricted to metrics/timestamps/IDs/coordinates, 5px auto-hiding translucent scrollbars, and full Dark/Light/System theme parity.
2. **Auth & App Shell (`frontend/templates/{base,login,change_password,admin_users}.html`, `errors/*.html`):**
   - Upgraded `/login` to a responsive Split-Screen Security Console (collapsing cleanly under `960px`) with architectural grid/radar backdrop, capability pills, accessible password toggles, and live lockout countdown support.
   - Decluttered sidebar (`240px` / `68px` rail, removed redundant Active Feed box & bottom-left user card) and unified into a single `56px` sticky Top Bar with dynamic title/breadcrumb, consolidated status pill, interactive high-risk Notification Bell popover, and account menu.
   - Upgraded `/admin/users` with circular initials avatars, clean role/status pills, and a `Create User` modal.
3. **Overview, 6-Tile Camera Wall & Live Surveillance (`frontend/templates/{index,_wall,_active_event}.html`, `frontend/static/js/{wall,sources}.js`):**
   - Unified sleek 6-card KPI strip with left accent bars, slim telemetry bar, frosted top overlay badges & hover-reveal footer controls on 16:9 camera tiles, calm standby state (removed raw `.m3u8` URLs and empty dashes from offline tiles), and `Start All Previews` / `Pause All` bulk actions.
   - Refactored `#live` into a compact single-row control bar with collapsible `Configure Source` drawer, 70/30 theater viewport with fullscreen toggle, neutral AI pipeline labels, 3-stage `Detected → Tracked → Verified` stepper in `_active_event.html`, and right-rail `Recent Alerts (Last 5)` feed.
4. **Violations, Evidence, Analytics, Zones & Diagnostics (`frontend/templates/{_violations_table,_evidence_gallery,_system_status}.html`, `frontend/static/js/{core,charts,zones,dashboard}.js`):**
   - Added 64×36px evidence thumbnails (`_violations_table.html`), muted `—` legacy camera indicators, client-side **Export CSV**, and a `460px` Slide-Over **Incident Inspector Drawer** with `Prev`/`Next` + keyboard navigation and Lightbox zoom.
   - Replaced `loading="lazy"` with `decoding="async"` + CSP-safe image fallback placeholders on `#evidence` (`16:9` cards, bottom glass gradient overlays, category filter tabs, and `Newest`/`Highest Risk` sort), removed raw JSON/config filenames from UI copy, refined Chart.js bars/gradients/tooltips with click drill-down, added live cursor `XY` coordinates in Zone Calibration Studio, and added a 3-column health grid in System Status.

**Files Modified:**
- `frontend/static/css/{tokens,layout,components,pages}.css`
- `frontend/static/js/{core,charts,zones,sources,wall,dashboard}.js`
- `frontend/templates/{base,login,change_password,admin_users,index,_wall,_active_event,_violations_table,_evidence_gallery,_system_status}.html`
- `frontend/templates/errors/{401,403,404,500}.html`
- `PROJECT_CONTEXT.md`, `DEVELOPMENT_LOG.md`

**Testing Performed & Results:**
- `.venv\Scripts\python.exe -m py_compile dashboard_pro.py backend/auth.py backend/camera_manager.py backend/video_source.py test_pipeline.py`: **Passed (exit code 0)**.
- `.venv\Scripts\python.exe test_pipeline.py` (isolated sandbox): **98 passed, 0 failed, 98 total**.
- Browser verification (`http://127.0.0.1:5065` isolated verification instance) across Dark & Light themes and `1920x1080`, `1440x900`, `1280x800`, and `1024x768`:
  - Confirmed **0 console errors**, **0 page errors**, **0 horizontal overflow**, and **0 broken visible images** (`50/50` Violations thumbnails, `24/24` Evidence Dossier frames, `6/6` Camera Wall streams).
  - Verified `/login` split-screen + toggle, `#dashboard` Notification popover + Wall + KPI strip, `#live` collapsible Configure Source drawer + 70/30 layout + fullscreen button, `#violations` 460px Inspector Drawer + Prev/Next + Lightbox + Export CSV, `#evidence` tabs + sort + real non-black JPEGs, `#analytics` 4 Chart.js canvases, `#zones` polygon studio + coordinates, `#system` 3-col cards, and `/admin/users` Create User modal.
  - Caught & fixed 1 minor CSS overflow in `.wall-tile-pill` (`max-width: 68%` -> `flex: 1 1 auto; min-width: 0; overflow: hidden;`) where `PREVIEW` clipped by 12px next to `OFFLINE` at `1440x900` (follow-up Chromium re-check timed out on the local webview bridge `OP_TIMEOUT`).


---

### [2026-12-09] Urban Street CCTV Stream Upgrade & Zero-Lag Streaming Optimization

- **Objective:** Replace blurry/distant/highway CCTV feeds and transient streams with 6 verified street-level `>= 1280x720` urban municipal cameras, record offline `.mp4` demo fallbacks, and eliminate the `0.9 FPS / 950.8 ms` streaming/AI lag on Intel Core i5-12450H CPU.
- **Part 1 — Verified Urban Street Streams (`config/cameras.json`, `backend/camera_manager.py`, `videos/`):**
  - Replaced all low-res/highway/expired feeds (`Caltrans D4/D7`, `Iowa DOT`, `Seoul SPATIC`, and transient Cianjur session URLs) with 6 live-verified static Wowza municipal streams (`cctvjss.jogjakota.go.id`, all `1280x720`, `20–25 FPS`):
    1. `cam_id_jogja_margo` — *Margo Utomo — Gowongan Lor* (`1280x720 @ 25fps`, kept)
    2. `cam_id_jogja_teteg` — *Margo Utomo — Utara Teteg* (`1280x720 @ 25fps`, sidewalk + curbside lane, pedestrians, cars/scooters)
    3. `cam_id_jogja_wirosaban` — *Yogyakarta — Simpang Wirosaban* (`1280x720 @ 25fps`, shopfronts, crosswalk & scooters)
    4. `cam_id_jogja_terban` — *Yogyakarta — Simpang Terban* (`1280x720 @ 25fps`, bright street intersection, parked vehicles & pedestrians)
    5. `cam_id_jogja_kemantren` — *Yogyakarta — Pendopo Kemantren* (`1280x720 @ 25fps`, gated plaza courtyard & curbside)
    6. `cam_id_jogja_gajahwong` — *Yogyakarta — Gajah Wong Edu Park* (`1280x720 @ 20fps`, bright public park/plaza)
  - Added two zero-lag offline `.mp4` demo clips (`videos/demo_jogja_margo.mp4` [`19.99 MB`] and `videos/demo_cianjur_pasar_beas.mp4` [`5.88 MB`]) plus `cam_local_webcam`.
- **Part 2 — Streaming & AI Zero-Lag Fixes (`backend/video_source.py`, `backend/camera_manager.py`, `dashboard_pro.py`):**
  - **OpenVINO vs PyTorch CPU Benchmark (`i5-12450H`, `torch 2.14.1+cpu`, 25 frames `960x540`):** PyTorch `.pt` averaged `88.2 ms` (`46.0 ms` COCO + `42.2 ms` garbage, `11.34 FPS`) vs OpenVINO `2026.5.0` FP32 `410.1 ms` (`2.44 FPS`). Added `load_yolo_model()` + `CIVICGUARD_INFERENCE_BACKEND` (`auto` keeps fast PyTorch `.pt`, `openvino` supported on demand).
  - **FFmpeg Single-Connection Downscale Pipeline (`backend/video_source.py`):** Switched `FFmpegVideoCapture` to single-process `image2pipe` (`-vcodec bmp`) with in-FFmpeg `-vf fps=...,scale=...:flags=fast_bilinear` (`480px @ 4 FPS` Preview, `960px @ 10–15 FPS` AI) and low-delay flags (`+nobuffer+discardcorrupt`, `-flags low_delay`), eliminating duplicate `ffprobe` connections while preserving `TEST 34b` HTTP 403 detection. Added bounded `_frame_queue` (`deque`) smoothing HLS segment bursts cleanly.
  - **Lock-Safety, Staggered Open & Decoupled Async AI (`backend/camera_manager.py`, `dashboard_pro.py`):** Fixed `pipe._lock` <-> `manager._lock` AB-BA lock inversion in `CameraPipeline.start()`, added `_worker_gen` + per-run `threading.Event` isolation to prevent stale worker overwrites during mode switches, staggered simultaneous HLS opens by `0.45s/tile`, decoupled YOLO/ByteTrack into `_ai_worker_loop()` with `render_cached_overlays()` and adaptive `CIVICGUARD_GARBAGE_STRIDE`, and updated `get_system_telemetry()` caching.
- **Verification Results:**
  - `py_compile` clean across `dashboard_pro.py`, `backend/camera_manager.py`, `backend/video_source.py`, `test_pipeline.py`.
  - `test_pipeline.py`: **98 passed, 0 failed, 98 total**.
  - Live 6-stream benchmark & browser verification (`http://127.0.0.1:5089`):
    - **Before:** blurry `352x240`/`480x270` highway feeds; `AI ACTIVE` `0.9 FPS / 950.8 ms`; `Preview` `0.7–2.4 FPS`.
    - **After:** **6 / 6 `LIVE` (`ONLINE · 6/6`) in 7s**; `AI ACTIVE` (`cam_id_jogja_margo`, `960x540`) reached `9.9 FPS` worker throughput and `84.3–112.8 ms` steady-state inference (`259.1 ms` dual-model spike triggering adaptive stride, `491.1 MB` RSS); Previews rendered smoothly at `480x270` (`3.0–4.0 FPS` steady on tiles 2–5, `1.0–3.5 FPS` on tile 6) across Overview + `#live` with **0 console errors** and **0 broken images**.

## 2026-12-19 · CivicGuard operations console

- Redesigned sign-in, camera wall, live view, incident review, evidence, analytics, zone editing, diagnostics and account surfaces in the canonical Flask application. Added local artwork, a shared mark, responsive controls and dark, light and system themes.
- Connected camera tiles to recent records. The inspector retains the selected results and exposes up to five same-camera incidents. Added accessible chart data, scoped filtering and CSV export, overlay focus management and recovery for interrupted requests.
- Kept existing role guards, detection and persistence formats. Added server-day and direct-source state, made snapshots camera-specific, projected normalized zones onto the selected frame and delayed publication of edits until the file write succeeds.
- Verified 102 isolated pipeline checks, seven browser widths on eleven surfaces, automated accessibility scans at two widths, keyboard zone saving, direct local video processing, session expiry and recovery. See [CONSOLE.md](../CONSOLE.md) for demo captures, research, setup, trade-offs and remaining device tests.

### 2026-12-19 · Color and visualization revision

- Replaced the previous mint accents with indigo controls, neutral charcoal panels and a separate high-contrast light palette. Updated the shield mark, selection states, camera controls and connection indicators.
- Added a six-slot status display, recent record counts on each history button, and percentages based on the verified total below the wall. Rebuilt Analytics & Risk around labeled category shares, risk bands, daily totals and camera rankings with high-risk segments. Existing APIs supply all values.
- Refreshed the [console screenshots and guide](../CONSOLE.md). Verified 102 pipeline checks, 77 browser layout combinations and automated accessibility scans at four widths. Checked empty data, 30 days of activity, 12 long camera names and links from the charts to recent records.

## 29 December 2026 · Advanced model, data and independent evaluation

- Reconstructed the previous Stage 3 measurements from local artifacts. Replayed the six demos with a copy of the current boundaries. Two records were supported by current settings. Earlier saved-zone results reflected an extra Bags parking region. No live geometry was changed.
- Audited 1,282 labeled image inputs, retained 936 training and 192 validation images in disjoint filename groups, and prepared 9,998 temporal windows on 316 train and 60 validation videos. Compared YOLOv8n, YOLO11s, YOLO26n/s and RF-DETR Nano on previously exposed scenes. Added integrity-checked local actor and waste switches plus a temporal research profile and explicit fallback paths.
- Ran local YOLO26n transfer learning and two MC3 context-head trials. The new box model covered 1/29 tiny targets at 640. The group and early heads scored 33.3% and 30.8% development F1, below Stage 3's 51.1%. Tested temporal interruption recovery and verified the group result in full replay. Generated two [Colab notebooks](../../training/notebooks/) with content-pinned archives in `outputs/advanced/packages/`. Verified local dry runs. No Colab training or external upload occurred.
- Locked a new 14-video, 598.43-second paired pilot before inference. Both arms returned 1/3/3 disposal and 13/1/2 entry TP/FP/FN. Parking changed from 0/0/6 to 5/3/1 under the fixed rule. Two car anchors shared the same tolerance neighborhood. A post-hoc nearest-vehicle sensitivity gave 4/4/2. Both the earlier and current pilots are consumed.
- Passed 124 unit tests, 102 pipeline checks, zone integration, process refresh, incident and smoke checks, six-video editor coverage and Chrome playback of all 44 paired records. Verified 259 assets and 2,112 clip frames. Nine records had short pre/post context. Updated browser tests to traverse all result pages.
- The first unit run appended a synthetic operator `ACCESS_DENIED` entry to the real authentication audit log. The prior bytes matched the initial fingerprint. Left the entry intact. Redirected the test to its scratch log and verified the live digest remained unchanged on rerun.
- Kept the original shadow default and **NO-GO** decision. See [implementation and research](../ADVANCED_MODEL_AND_DATASET_IMPROVEMENT.md), [paired results](../../evaluation/advanced_results.json) and [dataset manifest](../../evaluation/advanced_dataset_manifest.json).

