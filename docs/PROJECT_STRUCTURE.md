# CivicGuard project structure

The [Stage 3 report](FINAL_SYSTEM_EVALUATION_STAGE_3.md) documents the opt-in disposal head, camera health, evidence storage, tests and recovery. The evaluation scripts are in `evaluation/stage3_*.py` and the [results](../evaluation/stage3_final_results.json) are shareable metrics. Private stores, recordings and screen captures remain under the ignored `outputs/stage3/` directory.

Start at [the setup guide](../README.md). See [file moves and rollback](REORGANIZATION.md) to translate older references. Paths in commands are relative to the checkout.

## Find the code to change

| Task | Start here | Verify with |
|---|---|---|
| Add or change a page | [dashboard routes and context](../backend/dashboard.py), [base template](../frontend/templates/base.html), page partials and matching JS | `python -B -m tests.smoke` and a signed-in browser |
| Camera registration, previews and capacity | [CameraManager](../backend/camera_manager.py), `config/cameras.json`, `wall.js`, `sources.js` | `python -B test_pipeline.py` |
| File decoding, webcam, FFmpeg or reconnects | [VideoSource](../backend/video_source.py) and `make_video_source` | Local smoke test and an authorized live source |
| Authentication, accounts and CSRF | [auth.py](../backend/auth.py), `create_user.py`, login and admin routes | Pipeline login and role tests |
| Trespassing and no-parking | `get_zones_for_camera`, `run_person_vehicle_detection`, `update_zone_track`, `decay_missing_tracks` and `process_frame` in [dashboard.py](../backend/dashboard.py) | Pipeline tests 6, 8, 24, 33 and 36 |
| Zone calibration | `api_zones`, `save_zones_config`, `config/zones_config.json`, `frontend/static/js/zones.js` | Pipeline tests 37a–37d |
| Shared detection and tracking | `_create_isolated_model_pair` and `process_frame` in the backend, plus [WasteDetector.associate](../garbage_monitoring/vision.py) | Verify independent per-camera trackers and replay |
| Disposal reasoning | [pipeline.py](../garbage_monitoring/pipeline.py), [temporal.py](../garbage_monitoring/temporal.py), [deposits.py](../garbage_monitoring/deposits.py), [action_runtime.py](../garbage_monitoring/action_runtime.py) | `python -B -m unittest discover` and isolated development replays |
| Disposal review | [repository.py](../garbage_monitoring/repository.py), [web.py](../garbage_monitoring/web.py), `_publish_review`, `disposal.html` and `disposal.js` | `test_review.py` and browser playback |
| Evidence or history | `save_evidence`, `create_verified_event`, `normalize_event_record`, `evidence`, `api_events` in the backend | Isolated pipeline and review suites |
| Train or benchmark | [Training instructions](../evaluation/garbage/ACTION.md), [dataset audit](../evaluation/garbage/IWDD.md), [independent evaluation](../evaluation/garbage/INDEPENDENT.md) | CLI help, data checks and development results |

### Runtime boundaries

`dashboard_pro.py` starts `backend.dashboard.main`. Compatibility imports refer to the same module object so callers share the Flask application, camera lifecycle and event history. The main module still owns the Flask routes, event rules and stateful callbacks. Keeping them together preserves the lifetime of camera state, locks and existing monkeypatch points. The earlier desktop trespass and parking scripts are separate prototypes.

A registered camera uses the registry and its own worker. A direct session uses the start and stop routes. Both feed frames to the application processing path. The browser requests MJPEG and JSON over the existing routes. `backend/paths.py` owns backend defaults for the checkout, frontend, configuration and detectors. The top-level `garbage_monitoring` package is also imported by training and evaluation, so it can run without starting the Flask app.

## Directory tree

The tree groups repetitive files and generated collections. All repository source directories and local data roots are included. The [move inventory](REORGANIZATION.md) lists each relocated source, document and model plus the original and destination paths for whole asset collections.

```text
.
├── README.md, SKILL.md, .gitignore
├── dashboard_pro.py, create_user.py, test_pipeline.py
├── requirements.txt, requirements-garbage.txt
├── .agents/skills/garbage-detection/SKILL.md   Discovery entry for the root skill
├── backend/
│   ├── __init__.py, paths.py                   Package and resource paths
│   ├── dashboard.py                            Flask application, routes and shared processing
│   ├── auth.py                                 Account database, sessions, CSRF and access checks
│   ├── camera_manager.py                       Registry, worker isolation and source validation
│   └── video_source.py                         Capture, FFmpeg and reconnect logic
├── frontend/
│   ├── templates/
│   │   ├── base.html, index.html, _icons.html
│   │   ├── _wall.html, _telemetry.html, _system_status.html
│   │   ├── _active_event.html, _evidence_gallery.html, _violations_table.html
│   │   ├── login.html, change_password.html, admin_users.html, disposal.html
│   │   └── errors/                             401, 403, 404 and 500
│   └── static/
│       ├── css/                                Tokens, layout, controls, pages and console styles
│       ├── fonts/                              Local Inter and JetBrains Mono files
│       ├── js/
│       │   ├── core.js, dashboard.js, wall.js, sources.js
│       │   ├── zones.js, charts.js, disposal.js
│       │   └── vendor/chart.umd.min.js
│       └── mark.svg, intersection.webp
├── garbage_monitoring/
│   ├── __init__.py, config.py                  Installation settings and policy validation
│   ├── pipeline.py, temporal.py, deposits.py    Stream state and event rules
│   ├── vision.py, weights.py                   ByteTrack, scene changes and weight checks
│   ├── video_features.py, action_model.py, action_runtime.py
│   └── repository.py, web.py                   SQLite review store and Flask blueprint
├── config/
│   ├── cameras.json, zones_config.json, garbage_monitoring.yaml
│   └── users.db, .secret_key                   Private local state
├── models/
│   ├── detectors/
│   │   ├── best.pt, yolov8n.pt
│   │   └── best_openvino_model/, yolov8n_openvino_model/
│   └── garbage_monitoring/                     Optional pinned backbones, pose, TACO and head
├── training/
│   ├── __init__.py, train.py                   Original YOLO training experiment
│   ├── train_waste.py                          Reviewed YOLO annotations and optional pilot
│   └── iwdd_features.py, iwdd_train.py, iwdd_export.py
├── evaluation/
│   ├── __init__.py
│   ├── baseline/
│   │   ├── evaluate.py, annotations/, clips/, failure_cases/, visualizations/
│   │   └── _run_sandbox/, logs/, reports/      Local historical run data
│   ├── audit/                                  Historical probes, comparisons and measurements
│   └── garbage/
│       ├── __init__.py, README.md, TRIAL.md, IWDD.md, ACTION.md, INDEPENDENT.md
│       ├── fixtures.py, benchmark.py, replay.py, score.py, stability.py, track_sweep.py
│       ├── iwdd.py, iwdd_download.py, iwdd_validate.py, iwdd_scenes.py, iwdd_split.py
│       ├── iwdd_audit.py, iwdd_candidates.py, iwdd_dev.py, iwdd_diagnose.py
│       ├── iwdd_refine.py, iwdd_holdout.py, iwdd_breakdown.py, iwdd_report.py
│       ├── export_trial.py, iwdd_demo_check.py, iwdd_playback.py, iwdd_playback.cjs
│       └── *.json                              Manifests, locks, probes and measured results
├── scripts/
│   ├── predict.py                              YOLO batch prediction
│   └── labels/                                 Conversion, boundary clipping and validation
├── tests/
│   ├── __init__.py, pipeline.py, smoke.py
│   ├── garbage_monitoring/                     Action, deposits, disposal, dataset, metrics and review
│   └── manual/                                 Public CCTV and YOLO probes
├── docs/
│   ├── PROJECT_STRUCTURE.md, REORGANIZATION.md, CONSOLE.md
│   ├── console/                                Responsive layout screenshots
│   └── reports/                                Historical audits, plans and development notes
├── legacy/                                     Desktop experiments, old Flask pages and archive
├── datasets/
│   ├── MIVIA-IWDD-500/                         Local official data, audit and split manifests
│   ├── garbage/, coco8/, no_parking/, trespassing/
│   └── test/, test_detection/, test_detection.yaml, test_eval.yaml
├── videos/                                     Local inputs, including garbage_throwing.mp4
├── evidence/                                   garbage/, trespassing/ and noparking/
├── logs/                                       Alerts, history, review database and auth audit
├── runs/detect/                                Historical model run artifacts and parking clips
├── outputs/                                    Local experiment runs, evidence exports and backup
├── app/                                        Pre-existing empty local directory, unused
└── .git/, .venv/, .venv-garbage-gpu/, __pycache__/   Local tooling and caches
```

## Working conventions

- Use the repository root for module commands, including `python -m evaluation.audit.inventory` and `python -m scripts.labels.validate_test_data`. The latter is read-only. The conversion and clipping tools can change annotations.
- Training and historical experiment scripts can run expensive operations or overwrite their own output when invoked. Review inputs and output paths first. In particular `python -m evaluation.baseline.evaluate` rebuilds its own sandbox. The baseline suite uses local data and calibration. Some archived audit probes require optional dependencies or earlier data.
- Prefer a fresh output directory for each new experiment. Keep measurement files and model hashes tied to the version that produced them. Do not rerun inference on consumed holdouts.
- Run Codex in the repository to discover `$garbage-detection`. The project entry points back to [the single canonical skill](../SKILL.md). No user-wide installation is needed.
