# Layout migration and verification | 27 December 2026

[Current tree and component guide](PROJECT_STRUCTURE.md) · [Run instructions](../README.md)

## Before the move

The checkout mixed 42 root files, including one active Flask console, four historical dashboards, command-line experiments, research notes, detector binaries, user provisioning and top-level tests. The `app/` directory was empty. The old README described prototypes as starting points. Flask inferred asset directories from the module location. Several paths relied on the process directory. Training, evaluation and distribution checkpoints shared locations, and old reports contained machine-specific links.

The application already had a useful shared disposal package, a per-camera manager and an input abstraction. They were retained. The active camera callbacks, routes and rule state stay in one application module to avoid changing shared globals and time-dependent behavior. No algorithm, business rule, threshold, model content, database schema or frontend asset content was intentionally changed. The default profile remains `original` in `shadow` mode.

## Move inventory

The migration transferred **210 files**. A trailing slash represents the entire directory, including local ignored artifacts. Relative names below that directory stayed the same. [The local file-by-file manifest](../outputs/layout_backup_20261227/moves.json) records all 210 paths. The two root launchers were recreated after moving their implementations.

| Previous path | Current path | Files |
|---|---|---:|
| `static/` | `frontend/static/` | 22 |
| `templates/` | `frontend/templates/` | 17 |
| `audit_diagnostics/` | `evaluation/audit/` | 22 |
| `baseline_evaluation/` | `evaluation/baseline/` | 102 |
| `runs/detect/train/weights/best_openvino_model/` | `models/detectors/best_openvino_model/` | 3 |
| `yolov8n_openvino_model/` | `models/detectors/yolov8n_openvino_model/` | 3 |
| `BASELINE_ACCURACY_REPORT.md` | `docs/reports/BASELINE_ACCURACY_REPORT.md` | 1 |
| `CIVICGUARD_TECHNICAL_AUDIT.md` | `docs/reports/CIVICGUARD_TECHNICAL_AUDIT.md` | 1 |
| `CONSOLE.md` | `docs/CONSOLE.md` | 1 |
| `DEVELOPMENT_LOG.md` | `docs/reports/DEVELOPMENT_LOG.md` | 1 |
| `GARBAGE_THROWING_EVALUATION_REPORT.md` | `docs/reports/GARBAGE_THROWING_EVALUATION_REPORT.md` | 1 |
| `GARBAGE_THROWING_IMPLEMENTATION_LOG.md` | `docs/reports/GARBAGE_THROWING_IMPLEMENTATION_LOG.md` | 1 |
| `GARBAGE_THROWING_IMPROVEMENT_PLAN.md` | `docs/reports/GARBAGE_THROWING_IMPROVEMENT_PLAN.md` | 1 |
| `PROJECT_CONTEXT.md` | `docs/reports/PROJECT_CONTEXT.md` | 1 |
| `auth.py` | `backend/auth.py` | 1 |
| `camera_manager.py` | `backend/camera_manager.py` | 1 |
| `clip_test_label_edges.py` | `scripts/labels/clip_test_label_edges.py` | 1 |
| `convert_test_labels.py` | `scripts/labels/convert_test_labels.py` | 1 |
| `dashboard.py` | `legacy/dashboard.py` | 1 |
| `dashboard1.py` | `legacy/dashboard1.py` | 1 |
| `dashboard_live.py` | `legacy/dashboard_live.py` | 1 |
| `dashboard_pro.py` | `backend/dashboard.py` | 1 |
| `dashboard_pro_old.py` | `legacy/dashboard_pro_old.py` | 1 |
| `evaluate_baseline.py` | `evaluation/baseline/evaluate.py` | 1 |
| `evaluation/garbage/iwdd_export.py` | `training/iwdd_export.py` | 1 |
| `evaluation/garbage/iwdd_features.py` | `training/iwdd_features.py` | 1 |
| `evaluation/garbage/iwdd_train.py` | `training/iwdd_train.py` | 1 |
| `evaluation/garbage/train_waste.py` | `training/train_waste.py` | 1 |
| `inspect_bad_labels.py` | `scripts/labels/inspect_bad_labels.py` | 1 |
| `kernel.errors.txt` | `outputs/kernel.errors.txt` | 1 |
| `main.py` | `legacy/main.py` | 1 |
| `main1.py` | `legacy/main1.py` | 1 |
| `noparking_detect.py` | `legacy/noparking_detect.py` | 1 |
| `predict.py` | `scripts/predict.py` | 1 |
| `requirements_claude.txt` | `legacy/requirements_claude.txt` | 1 |
| `runs/detect/train/weights/best.pt` | `models/detectors/best.pt` | 1 |
| `test_pipeline.py` | `tests/pipeline.py` | 1 |
| `test_public_cctv.py` | `tests/manual/public_cctv.py` | 1 |
| `test_yolo.py` | `tests/manual/yolo.py` | 1 |
| `train.py` | `training/train.py` | 1 |
| `trespassing_detect.py` | `legacy/trespassing_detect.py` | 1 |
| `validate_test_data.py` | `scripts/labels/validate_test_data.py` | 1 |
| `video_source.py` | `backend/video_source.py` | 1 |
| `video_source.zip` | `legacy/video_source.zip` | 1 |
| `webcam_detect.py` | `legacy/webcam_detect.py` | 1 |
| `yolov8n.pt` | `models/detectors/yolov8n.pt` | 1 |
| `zones_config.json` | `config/zones_config.json` | 1 |

### Imports and resource references

| Callers | Update |
|---|---|
| Flask, provisioning, review blueprint and tests | `auth` → `backend.auth`, `camera_manager` → `backend.camera_manager`, `video_source` → `backend.video_source`. The package uses relative imports internally. |
| Tests, baseline, audit and garbage replays | `dashboard_pro` → `backend.dashboard`. The original `dashboard_pro.py` command and import still work. External scripts importing other moved root modules should adopt the new names. |
| Flask and archived Flask prototypes | Resolve asset and template locations explicitly. URL paths including `/static/`, `/video_feed`, `/evidence/` and `/api/` are unchanged. Static files and Jinja templates moved byte-for-byte. |
| Runtime and auth | `backend/paths.py` anchors defaults to the checkout. The auth loader reads the root `.env`. The calibration default is now `config/zones_config.json`. Update any manually set `CIVICGUARD_ZONES_CONFIG` override pointing to the old file. Evidence references keep their historical relative form by default. |
| Models and clips | Both initial and isolated model pairs, baseline, benchmark, audit probes, training, prediction, legacy tools and manual tests use the relocated detector paths. The optional garbage weights resolver is anchored to the repository. Baseline clip paths were updated in live manifests and code. Recorded measurements and their historical hashes retain original names. |
| Training and metrics | `evaluation.garbage.iwdd_features`, `iwdd_train`, `iwdd_export` and `train_waste` moved under `training`. The feature loader still verifies the original evaluation lock. Development diagnostics, reports and tests import the new modules. |
| Audit and checks | Run probes with `python -m evaluation.audit.<module>`. Tests use package-qualified fixtures. The browser helper honors `CHROME_PATH` and otherwise uses the standard Windows Chrome location or `google-chrome` from PATH. |
| Guides and historical reports | Local Markdown links now resolve from each document. Guide commands use current paths. Snapshot descriptions, measurement IDs, historical trees, old line references and archived JSON remain historical. |

The application has no separate TypeScript or npm build, container configuration or VS Code launch configuration in this checkout. No virtual environment, Git internals, operational database, recording or evidence directory was relocated. New local training runs, private stores and the rollback archive are covered by `.gitignore`. Existing tracked files remain tracked until a maintainer reviews the migration. No changes were staged or committed.

### Items kept for review

- `legacy/dashboard1.py` and `legacy/dashboard_pro_old.py` were identical by SHA-256. Both remain. The historical dependency list differs from the active requirements.
- `legacy/video_source.zip` contains a historical Python file. The kernel diagnostic moved to `outputs/`. Both remain local and ignored.
- The empty `app/`, prior generated run data and the old baseline scratch directory were retained. They do not provide the active application. Do not publish private footage, local checkpoints or sandbox state.
- The original YOLO training run retains its historical plots, parameters and local last checkpoint. Its distributed best checkpoint is now in `models/detectors/`. Starting new training does not replace the active detector automatically.

## Validation performed

| Check | Observed result |
|---|---|
| Preservation | 283 entries verified against the backup. All 210 moved files matched before compatibility edits. 5,640 protected files matched after relocation, including local inputs, detector weights, records and snapshots. Both operational SQLite stores passed read-only integrity checks. All 87 project Python files compiled and 197 local Markdown links resolved in this checkout. |
| Regression | 66 garbage tests passed through both discovery commands. 102 isolated pipeline checks passed, covering authentication, trespassing, parking, camera isolation, evidence and zones. |
| HTTP startup | The compatibility launcher ran from another working directory with temporary stores. Login and a static script returned HTTP 200. The anonymous profile API returned HTTP 401. |
| Frontend and APIs | Signed-in pages, five JSON endpoints, template loading and all 22 static assets passed. Node parsed the JavaScript files. Authenticated headless Chrome played all 116 stored frames across four prior development reviews on loopback. |
| Inference | `videos/garbage_throwing.mp4` decoded at 854×480. Both PyTorch detectors loaded, six sampled frames exercised ByteTrack, and an isolated CPU replay processed 30 frames. A bounded retry decoded one 1280×720 frame from a registered public HLS camera with FFmpeg. |
| Tooling | Both environments passed `pip check`. Four training and five evaluation CLIs opened help. The label validator counted 126 images, 126 label files and 195 annotations with zero missing or invalid entries. Scoring stored predictions reproduced the original score file hash. |
| Skill | Both skill entries passed the installed `skill-creator` validator. A fresh Codex `skills/list` request found `garbage-detection` with no catalog errors. The canonical root skill was preserved. |

These are compatibility checks. They do not establish event accuracy or continuous camera availability. The team did not retrain models, rescore fresh video, run long multi-camera load tests, test every remote feed or webcam, execute legacy experiments, or benchmark OpenVINO. GPU training entry points were checked without starting a training run.

### Historical scoring

The December holdout guards compare code and weight digests. The migrated code cannot masquerade as the old inference run. To verify existing predictions, use the local pre-move source archive. Scoring reads archive members for hash checks only. Inference and new locks reject this flag.

```powershell
.\.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.garbage.iwdd_holdout score --source-archive outputs/layout_backup_20261227/before.zip
```

## Rollback

The private backup lives under `outputs/layout_backup_20261227/` on the original machine. The original HEAD was `8fbea81d8682a44e098e05f661fbfe3cfcd4d492`. The working tree included uncommitted changes and ignored reports. A hard reset would lose that work.

1. Stop Flask and any evaluation or training jobs. Keep the entire backup folder private. Its ZIP SHA-256 is `998090304977837fe7d11dda1052c03536f186c3017352936f953ff10b1249ec`.
2. From the repository root, run the first command for a dry run. The helper refuses changed or conflicting files. Preserve any subsequent work and reconcile it against `before.json`, `after.json` and `moves.json` if the dry run reports a conflict.
3. Run the second command only when restoring this workspace. The helper saves the reorganized files in a new `outputs/layout_displaced_*` directory and restores the affected pre-migration files from `before.zip`. It does not reset Git, overwrite operational records or erase newly created unrelated files. Empty directories may remain.

```powershell
.\.venv\Scripts\python.exe -B outputs/layout_backup_20261227/restore.py
.\.venv\Scripts\python.exe -B outputs/layout_backup_20261227/restore.py --apply
```

Restart with `.\.venv\Scripts\python.exe -B dashboard_pro.py`. The rollback helper was exercised in an isolated copy and verified against the original hashes. The archive intentionally excludes the virtual environments, local datasets, production evidence and account database. These stayed at their original locations.
