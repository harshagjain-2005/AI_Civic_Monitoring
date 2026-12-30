# CivicGuard disposal monitoring runbook

Read the [Stage 3 evaluation and operating instructions](../../docs/FINAL_SYSTEM_EVALUATION_STAGE_3.md) and [benchmark data](../stage3_final_results.json) before selecting an experimental profile. Keep `original` and `shadow` as defaults. The opt-in `stage3` profile requires the locally trained hash-verified head, MC3 weights and an explicitly eligible full view for action recognition. Admin review is required.

**No unused IWDD holdout remains in this installation.** The historical `future_test.jsonl` entries 0417, 0466 and 0283 were consumed once in the Stage 3 pilot alongside the new lobby and street clips. Keep all manifests unchanged for provenance. Use new annotated sites for future final tests.

Run PowerShell from the project root. The existing CPU environment and model files remain usable. Use one app process for a single camera owner. The default is shadow. It replaces automatic litter alerts with diagnostics and leaves parking and trespass active.

## Start on this laptop

~~~powershell
.venv-garbage-gpu\Scripts\python.exe -m pip check
.venv-garbage-gpu\Scripts\python.exe -B dashboard_pro.py
~~~

The device setting auto selects CUDA 0 if PyTorch sees CUDA with over 2 GiB free, otherwise CPU. The benchmarked GPU path uses FP32. Use the original .venv interpreter and set $env:CIVICGUARD_GARBAGE_DEVICE = 'cpu' to force CPU. If a GPU failure occurs after startup, stop the process and restart on CPU. Do not run the two servers concurrently.

To recreate the separate environment on a clean machine with Windows Python 3.13 and matching NVIDIA support, run the following once. These downloads include a roughly 2.6 GB torch wheel.

~~~powershell
py -3.13 -m venv .venv-garbage-gpu
.venv-garbage-gpu\Scripts\python.exe -m pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu126
.venv-garbage-gpu\Scripts\python.exe -m pip install -r requirements-garbage.txt
.venv-garbage-gpu\Scripts\python.exe -B -m garbage_monitoring.weights pose taco
~~~

The download script verifies pinned Hugging Face SHA-256 values, refuses to replace existing files and stores weights under models/garbage_monitoring. Only pose is used online. TACO is for offline comparison. Keep the original models/detectors/yolov8n.pt and models/detectors/best.pt checkpoints. The local detector is custom trained. The script cannot reconstruct it from a public model card.

## Commission a camera

1. Log in as an administrator and start one configured camera in AI mode. Open **Administration → Disposal review**. Review the latest camera ID, frames, capture age, drops, stable state, error count, pose availability and configuration status. Refresh after changes. Direct webcam/file sessions share the name direct. Do not commission direct mode for interchangeable sources. Use unique registered cameras.
2. Open **Camera disposal policy**. Load the exact camera ID and edit the polygons using the original image's width and height. Divide pixel x by width and pixel y by height. The example is illustrative only. The monitored region represents a ground surface. The inner polygon represents an authorized destination. Draw the bin opening and an adequate margin for perspective. Avoid overlapping boundaries and private regions.
3. Save and test in shadow with authorized footage. A saved policy overrides the YAML camera entry and is stored in the review database. Empty monitored_zones disables attributed reviews. Saving resets only that camera's evidence. A boundary point is uncertain. Excluded, bin and permitted collection regions take precedence.
4. For a supervised engineering trial on authorized media, stop the app, set $env:CIVICGUARD_GARBAGE_MODE = 'review' and restart. Keep shadow for unvalidated operational cameras. Inspect pre-event, interaction and after frames. Never rely on a box alone. Confirmation projects a reviewed event into the existing dashboard history. Rejection and inconclusive decisions stay in the review system. If projection fails, retry the same decision or restart for idempotent recovery.
5. Set continuous_cameras in config/garbage_monitoring.yaml to the chosen registered IDs only if monitoring should persist after logout. This preserves already active workers. It does not start offline cameras at boot. Set native_cameras for approved sources needing full source resolution and remeasure performance. Otherwise the wall uses the existing 960 px stream mode. File sources retain their original frame size.

~~~json
{
  "monitored_zones": [[[0.08,0.45],[0.92,0.45],[0.92,0.94],[0.08,0.94]]],
  "authorized_bin_zones": [[[0.17,0.56],[0.27,0.56],[0.27,0.72],[0.17,0.72]]],
  "exclusion_zones": [],
  "permitted_collection_zones": []
}
~~~

The admin endpoints are GET /api/garbage/health, GET /api/garbage/reviews, GET /api/garbage/reviews/{id}, GET /api/garbage/reviews/{id}/frames/{index}, POST /api/garbage/reviews/{id}/decision and GET/PUT /api/garbage/policies/{camera_id}. Use an authenticated administrator session and the existing X-CSRFToken header for writes. The decision body has a decision field with confirmed, rejected or inconclusive. The frame endpoint supports annotate=1 for the landing marker. The player reconstructs the clip from compressed frames and source timestamps.

Protect logs/disposal.sqlite3 and its WAL/SHM files with local access controls. Pending and nonconfirmed frame evidence expires after the configured seven days at startup or periodic processing. Metadata and confirmed evidence remain until governed by the operator's records policy. Confirmed stills enter the existing dashboard evidence gallery. No automatic redaction or legal retention determination is implemented. Review storage growth before a pilot.

## Verification and replay

~~~powershell
.venv\Scripts\python.exe -B -m unittest discover -s tests/garbage_monitoring
.venv\Scripts\python.exe -B test_pipeline.py
.venv\Scripts\python.exe -B -m evaluation.garbage.stability --hours 24
.venv\Scripts\python.exe -B -m evaluation.garbage.benchmark --objects
.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.garbage.benchmark --device 0
.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.garbage.benchmark --device 0 --half
.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.garbage.replay --mode legacy --device 0 --output outputs/baseline_run
.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.garbage.replay --mode review --device 0 --output outputs/review_run
~~~

Use a fresh output directory for every run. Default replays select all three baseline clips, temporary logs, no production history and an explicitly synthetic full-frame monitoring policy. To supply the actual policy, append --policy path/to/policy.json followed by paths to footage. Analyze original sources first. Use --stride for subsampling tests. The evaluator uses frame index divided by nominal FPS. Convert variable-rate test material with a verified timestamp map before scoring. The replay reports inference throughput, not live coverage or browser latency.

For each video provide independently adjudicated JSON labels. Required top-level fields are sha256, fully_annotated, analyzed_seconds and events. Each event needs camera_id (video stem), action, release, eligible and end in source seconds. Use the actual time the evidence requirements are met for eligible. Add landing as ground pixel [x,y], tolerance_px and an anonymous actor identifier where visible. Include observed non-event periods. Mark unobservable events observable=false and predeclare any ignore_intervals in seconds. Exclude ignored duration from analyzed_seconds. Do not count outages or unknown periods as verified negative time. Only mark fully_annotated true after complete review.

For attributed scoring, manually link prediction tracks to reference actors by adding linked_actor in a separate adjudicated prediction copy. Use track_pairs in labels for a separate IDF1 check with frame-level matches [referenceID,predictionID], null on either side when unmatched. Use independent annotations for each tracker. A location match requires a landing within tolerance, action compatibility, eligibility through end plus five seconds, and release within one second where predicted. Legacy generic disposal events receive action-agnostic credit and carry no inferred actor. Score association separately. Inspect duplicate and abstention rates.

~~~powershell
.venv\Scripts\python.exe -B -m evaluation.garbage.score path/to/labels.json outputs/review_run/video_stem.json
~~~

For an operational soak, use approved live sources for 8 hours then 24 hours. Compare scheduled time with fresh analyzed frame coverage. Sample health, system CPU, GPU utilization and process memory. Record wall-clock decision-to-browser latency. Exercise outages, camera restarts and low-storage alerts in an isolated test installation. Stop on silent failures or lost evidence. Accelerated tests cannot satisfy this gate.

## Recovery

Stop the server before changing runtime modes. Use $env:CIVICGUARD_GARBAGE_MODE = 'disabled' to stop garbage detection while other rules continue. Use 'legacy' only to reproduce the known original defects. Restore 'shadow' for diagnostics. Restart in the original CPU environment if needed. Do not delete confirmed history or the review database. The original integration files were archived in outputs/garbage_before_v2.zip. Compare before restoring to preserve subsequent work.
