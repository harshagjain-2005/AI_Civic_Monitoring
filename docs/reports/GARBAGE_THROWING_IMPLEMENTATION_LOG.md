# Disposal monitoring implementation log

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

## Baseline and design freeze
Verified 15/15 input hashes from evaluation/audit/replay.json and 102/102 isolated legacy tests. Saved original integration files and input hashes in outputs/garbage_before_v2.zip. No dataset or original weights changed. See GARBAGE_THROWING_IMPROVEMENT_PLAN.md for the acceptance contract.

## Decisions
Use one shared COCO inference with trustworthy track flags. Preserve its legacy thresholds for parking and trespass. Use a separate low-floor waste tracker. Bind each event to a single actor and camera generation. Group tightly related subsystems in Python modules to keep deployment small. Shadow is the safe default. No model automatically assigns responsibility.

## Implementation and verification — December 21-22, 2026

| Stage | Work completed | Decision or limitation |
|---|---|---|
| Environment | Created .venv-garbage-gpu with Python 3.13, torch 2.14.1+cu126, torchvision 0.29.1+cu126, LAP 0.5.14 and pinned app packages. Verified CUDA and pip check. | Original CPU installation retained. No global package updates. |
| Models | Retrieved pinned revisions and verified SHA-256 for YOLO26n-Pose and TACO YOLO11s. Inspected checkpoint globals and ran actual inference on CPU and GPU. | Retain original weights online. TACO missed more common-category examples. FP32 won the measured timing comparison. |
| Tracking | Added waste-specific ByteTrack, genuine identity flags, camera-local histories and a source-time state machine. | Legacy evaluation keeps the original behavior. Thresholds remain provisional. |
| Verification | Added scene comparison, selective crops, pose, policy gates and review-only evidence. | The first controlled vehicle test exposed premature departure. Require increasing separation and observed travel. A stationary hand path requires wrist support. Unattributed changes remain diagnostics. |
| Integration | Added an admin review page, protected endpoints, SQLite persistence, evidence player, policy controls and reviewed-event projection. | Use transactional JPEG sequences instead of a separate encoded archive. Unconfirmed evidence stays out of existing galleries and counts. |
| Replay fixes | The first CPU replay failed on four-coordinate actor masks. Corrected scaling, added actor-mask tests and made replay stop on processing failures. | Reran all clips. The first GPU pass showed an unexplained Jogja slowdown, so added NVML, maximum frame time and two further GPU passes. |
| Camera lifecycle | Corrected failed reopen retry, input timestamps, stale-frame handling and reset behavior. Added camera-specific logout persistence and native resolution options. | A camera policy change initially reset unrelated streams. Isolated policy revisions and added two regression tests. |
| Final checks | 43 new tests and 102 legacy tests passed. Node syntax and GPU pip checks passed. Matched input hashes, frame counts, original zone-event counts and model hashes were checked. | The zone configuration was different after the session gap. Preserved its current contents. No claim about who changed it. |
| Field validation | 2,007 frames per matched replay. Accelerated 24-hour logic simulation. | Labeled real disposal positives, dense identity annotations, continuous live soak and full operator acceptance remain outstanding. No fine-tuning or enforcement enabled. |

## Files and recovery

Modified existing .gitignore, dashboard_pro.py, backend/camera_manager.py, backend/video_source.py, frontend/templates/base.html and test_pipeline.py. The original harness explicitly selects legacy mode. The original requirements file and supplied weights were left intact.

Added config/garbage_monitoring.yaml, requirements-garbage.txt and the garbage_monitoring package with __init__, config, pipeline, repository, temporal, vision, web and weights modules. Added frontend/templates/disposal.html and frontend/static/js/disposal.js. Added tests/garbage_monitoring/test_disposal.py, test_metrics.py and test_review.py. Added evaluation/garbage with README, benchmark, replay, score, stability and results_2026_12_22.json. Added the design, this log and the evaluation report.

Machine-local artifacts include the GPU environment, verified weights in models/garbage_monitoring, the rollback ZIP and raw outputs in outputs. They are intentionally excluded from version control. Keep the original uncommitted work intact. The archive passed its internal ZIP check. Consult [startup and rollback instructions](../../evaluation/garbage/README.md) and [the evaluation report](GARBAGE_THROWING_EVALUATION_REPORT.md) before changing shadow mode.
