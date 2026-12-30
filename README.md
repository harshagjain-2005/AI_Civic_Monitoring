# CivicGuard AI | AI Civic Monitoring

CivicGuard is a Flask application for monitoring local video, webcams and live cameras. Operators can view camera feeds, inspect events and review evidence. Administrators manage sources, zones, accounts and suspected disposal reviews.

[Developer map](docs/PROJECT_STRUCTURE.md) · [Console walkthrough](docs/CONSOLE.md) · [File moves and rollback](docs/REORGANIZATION.md) · [Garbage detection results](evaluation/garbage/INDEPENDENT.md)

**[Stage 3 evaluation and runbook](docs/FINAL_SYSTEM_EVALUATION_STAGE_3.md)** · [Benchmark JSON](evaluation/stage3_final_results.json)

**Detection limits.** Keep `original` in `shadow` mode. It records diagnostics without automatic garbage alerts. The experimental Stage 3 profile found 12 of 30 development events. The independent pilot had only one dumping positive and low entry and parking recall. Use human review. Operational deployment remains a no-go.

For a supervised demonstration, follow the [isolated replay instructions](docs/FINAL_SYSTEM_EVALUATION_STAGE_3.md#run-and-recovery). The six demo results depend on the documented test polygons. Real saved zones can differ. The optional action model requires one exact full-frame disposal zone with no enabled exceptions. Administrators can preview this outline in Zone Configuration and undo it before saving. Keep authorized areas and exclusions intact.

## Start the application

Use the repository root as your working directory. With the existing Windows environment and account, run

```powershell
.\.venv\Scripts\python.exe -B dashboard_pro.py
```

Open [the local console](http://127.0.0.1:5000/) and sign in. **The same command starts the backend and the frontend.** Flask serves Jinja templates and local CSS, JavaScript, fonts and Chart.js at `/static/`. There is no separate frontend build, npm install or development server. Use one server process to keep camera workers and tracking state together. Stop with Ctrl+C.

### First installation

The checked environments use Python 3.13. Use FFmpeg and FFprobe on PATH for stream capture and evidence exports. Run these steps in a new checkout. Skip environment creation and account provisioning for an existing installation.

```powershell
py -3.13 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-garbage.txt
& $py -m pip check
ffmpeg -version
ffprobe -version
& $py create_user.py --username admin --role admin
& $py -B dashboard_pro.py
```

On Linux or macOS, use `python3.13 -m venv .venv` and replace the PowerShell interpreter variable with `.venv/bin/python`. Passwords are entered interactively. To add an operator, run `python create_user.py --username operator1 --role operator` with the environment active.

### Models and dependencies

- `requirements-garbage.txt` includes `requirements.txt` and the extra tracker and GPU telemetry dependencies. The backend uses Python, Flask, Werkzeug, SQLite, OpenCV, NumPy, PyYAML, PyTorch, TorchVision and Ultralytics YOLO with ByteTrack.
- Check for `models/detectors/best.pt` (custom waste detector) and `models/detectors/yolov8n.pt` (people and vehicles). Both original weights and their OpenVINO exports were relocated intact. If missing, restore from the project distribution or backup. A generic YOLO checkpoint cannot reconstruct the custom detector. The optional OpenVINO backend also needs the compatible OpenVINO runtime.
- `models/garbage_monitoring/` contains local optional weights. For the pinned selective pose model, use `python -m garbage_monitoring.weights pose` when downloads are permitted. `taco` is an optional offline comparison. The trained profile requires the existing matching `iwdd_action.pt` and `mc3_18-a90a0ba3.pth`. Keep the configured hash checks. See the [GPU setup and policy guide](evaluation/garbage/README.md).

## How the system fits together

```text
Browser → Flask routes and authentication → camera manager or direct session
VideoSource → OpenCV or FFmpeg → YOLO → ByteTrack → per-camera event rules
    ├── Trespassing and no-parking polygons, dwell times and cooldowns
    └── Disposal monitoring, temporal checks and optional action profile
Events → history and snapshots or pending SQLite reviews → dashboard and APIs
```

For eligible full-frame views the optional trained action profile can propose a review independently of the object tracks. Its weights and thresholds were left unchanged. See [the developer map](docs/PROJECT_STRUCTURE.md) for specific functions and ownership.

### Repository layout

```text
.
├── dashboard_pro.py          Console launcher and compatibility import
├── create_user.py            Interactive account management
├── test_pipeline.py          Launcher for isolated pipeline checks
├── backend/                  Flask routes, auth, cameras, video and paths
├── frontend/                 templates/ and static/ served by Flask
├── garbage_monitoring/       Shared disposal inference and review package
├── config/                   Camera, zone and detector settings, local account store
├── models/                   detectors/ and optional garbage_monitoring/ weights
├── training/                 Offline YOLO and temporal model training and export
├── evaluation/               baseline/, audit/ and garbage/ experiments and reports
├── scripts/                  Offline predictions and label utilities
├── tests/                    Regression suites, local smoke test and manual probes
├── docs/                     Component guide, screenshots, reports and migration map
├── legacy/                   Earlier experiments kept for reference
├── datasets/                 Local training and evaluation inputs
├── videos/                   Local camera files
├── evidence/                 Incident snapshots by category
├── logs/                     History, alerts, audit log and SQLite reviews
├── outputs/                  Experiment artifacts and local rollback archive
├── runs/                     Historical Ultralytics training and prediction outputs
├── .agents/skills/           Repository skill discovery
├── SKILL.md                  Canonical garbage-detection skill
├── requirements*.txt         Base and garbage dependencies
└── README.md                 This guide
```

Local data, environments and caches may be absent on a fresh checkout. The [detailed tree](docs/PROJECT_STRUCTURE.md) also lists the historical empty `app/` directory and the tooling locations.

## Use local video or CCTV

1. Put an authorized file in `videos/`. On this installation choose the registered `garbage_throwing.mp4` camera from the wall dropdown, or select **Live view → Video File** and enter `videos/garbage_throwing.mp4`. Use **Manage cameras** to register additional sources.
2. For live CCTV, choose a configured camera or add an authorized stream under **Manage cameras**. Use the connection test and preview before enabling AI. Live feeds depend on network access, upstream availability and FFmpeg. Private network destinations are blocked by default.
3. Use **Zone Configuration** on a running camera to draw the actual trespassing and no-parking polygons. Configure disposal polygons per camera in **Disposal review**. Empty monitored areas do not escalate. Keep allowed bins, collection areas and exclusion zones intact.
4. Preview shows video. AI processing requires an available analysis slot. Use **System Status** to check models, camera state and diagnostics.

### Configuration and records

Default paths resolve from the checkout. `config/cameras.json` contains camera presets, `config/zones_config.json` holds calibrated boundaries and `config/garbage_monitoring.yaml` selects disposal behavior. Set environment overrides **before** starting the process. Use absolute paths for custom storage. The auth loader reads a root `.env` without overriding existing environment variables. Some settings are read before that loader runs.

| Setting | Use |
|---|---|
| `CIVICGUARD_CAMERAS_CONFIG`, `CIVICGUARD_ZONES_CONFIG`, `CIVICGUARD_VIDEOS_DIR` | Alternate registry, calibration and video root |
| `CIVICGUARD_GARBAGE_CONFIG`, `CIVICGUARD_GARBAGE_PROFILE`, `CIVICGUARD_GARBAGE_MODE`, `CIVICGUARD_GARBAGE_DEVICE` | Disposal settings, profile, operating mode and device |
| `CIVICGUARD_MAX_ANALYZED_CAMERAS`, `CIVICGUARD_INFERENCE_BACKEND` | AI capacity and optional inference backend |
| `CIVICGUARD_AUTH_DB`, `CIVICGUARD_SECRET_KEY_FILE`, `CIVICGUARD_AUTH_LOG` | Local accounts, secret and audit paths |
| `CIVICGUARD_LOGS_DIR`, `CIVICGUARD_HISTORY_FILE`, `CIVICGUARD_ALERTS_FILE`, `CIVICGUARD_EVIDENCE_DIR` | Persistent runtime locations |

Snapshots under `evidence/{garbage,trespassing,noparking}/` are referenced by `logs/violation_history.json`. Text alerts go to `logs/alerts.txt`. Pending disposal reviews store timestamped JPEG frames in `logs/disposal.sqlite3` for authenticated playback. Review exports are separate files. Keep `config/users.db`, `config/.secret_key`, footage, evidence and runtime records private. Avoid committing credential-bearing stream URLs.

## Tests, evaluation and training

Run from the repository root with the environment active. These checks use isolated state. The smoke command needs the specified local clip.

```powershell
python -B -m unittest discover
python -B test_pipeline.py
python -B -m tests.smoke --video videos/garbage_throwing.mp4
python -B -m evaluation.garbage.replay --device cpu --limit 30 videos/garbage_throwing.mp4
```

The short replay exercises integration without measuring accuracy. For development evaluation, follow the [dataset protocol](evaluation/garbage/IWDD.md) and [training and validation guide](evaluation/garbage/ACTION.md). Use new output directories. Keep the consumed test set out of tuning and preserve the reserved footage.

```powershell
python -m training.train_waste --help
python -m training.iwdd_features --help
python -m training.iwdd_train --help
python -m training.iwdd_export --help
python -m evaluation.garbage.iwdd_dev --help
```

For actual fitting, use the commands in [ACTION.md](evaluation/garbage/ACTION.md) only with suitable rights, locked partitions, cached or verified backbone weights and a compatible CUDA environment. The original `python -m training.train` experiment immediately launches YOLO fitting on `datasets/garbage/litter.v1i.yolov8/data.yaml`. It is unnecessary for normal startup.

## Troubleshooting

| Symptom | Check |
|---|---|
| Model load warning | Verify both detector files and the interpreter. Run `python -m pip check`. Optional weights belong in the separate garbage model directory. |
| Blank feed | Check that the file is under the configured video root. For streams verify FFmpeg, FFprobe and upstream availability. Try a local file to isolate the network. |
| No disposal incidents | Check mode, active AI slot, monitored polygons and detector health. Shadow mode intentionally suppresses incidents. |
| Missing styles or scripts | Start Flask via `dashboard_pro.py`, then check `/static/js/core.js`. Avoid opening templates directly. |
| Authentication or database errors | Check paths, write permissions and the existing secret. Keep the original account database. Use `python create_user.py --username admin --reset-password` only for an authorized reset. |
| Historical score reports changed source | Follow [the migration guide](docs/REORGANIZATION.md) to verify old predictions against the pre-move archive. |

## Project team

Harsha G Jain, Akash B Madiwal, Akshath Kumar L K and Ajay Sharma. Major project in artificial intelligence and computer vision.
