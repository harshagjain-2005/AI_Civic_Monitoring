# CivicGuard reliability review, 27–28 December 2026

**Decision.** Suitable for a supervised demonstration using the documented test zones. **No-go for unattended deployment or enforcement.** All event labels are research or review signals. No identification or automatic penalties were added.

## Status against the previous review

| Limitation | Status | Evidence |
|---|---|---|
| Ambiguous Wirosaban outline | PARTIALLY RESOLVED | Reversible editor preview passed in Chrome. The operator chose to preserve the original. Its crossing remains active. |
| New polygon validation | RESOLVED AND VERIFIED | Browser tests plus server and coordinate tests, including invalid dimensions, repeated vertices, rounding collapse and crossings. |
| Public CCTV availability and recovery | PARTIALLY RESOLVED | All six configured public sources delivered frames across two tests. Two ran together, one with AI. Recovery was tested on loopback HLS. No external fault injection, RTSP field test or long soak. |
| Disposal accuracy | NOT RESOLVED | New training and 35 validation settings did not beat the prior 43.5% development F1 within the same normal-alert budget. Earlier independent recall was zero. |
| Parking | PARTIALLY RESOLVED | Eliminated partial stationary dwell, improved stop timing and recovered the second demo with optional higher resolution. No independently labeled parking benchmark. |
| One-host zone consistency | RESOLVED AND VERIFIED | Cooperating processes using the revisioned API preserved different-source writes, rejected a stale edit, and observed disable/delete/re-enable without restart. Chrome passed active AI edits after fixing a lock timeout. |
| Multi-host fleet | NOT RESOLVED | No distributed ownership, event store or failover test. Migration plan below. |
| Reliability and performance | PARTIALLY RESOLVED | Bounded stream retries and buffering, worker cleanup, snapshot decoding and Chrome playback checked. Saturation, network variability and generalization remain risks. |
| New independent accuracy certification | BLOCKED | No fresh, sufficiently sized, independently annotated, scene-disjoint set covering the required subtypes and hours. Held-out and quarantined clips were left alone. |

## Checkpoint and evaluation boundaries

The worktree already contained a substantial reorganization, including untracked source. Git HEAD alone cannot restore it. `outputs/reliability/before.zip` is the pre-edit local source snapshot, including the original zone JSON and base commit `8fbea81d8682a44e098e05f661fbfe3cfcd4d492`. The archive passed its integrity test. It excludes video, credentials, databases and model weights. No reset, commit, external footage transfer or paid job was performed.

The live JSON changed during the break between sessions. `outputs/reliability/resume-zones.json` preserves the newer state. The six demo camera entries differ from the original. In particular, the first garbage source has a full-frame exclusion, the second has an extra parking region, and the second trespass source has a parking rule. Visibility alone does not disable a rule. Tests use isolated temporary stores and fixed demo regions. Do not expect those events from different live rules. The original [zone report](ZONE_CONFIGURATION.md), [dataset evaluation](../evaluation/garbage/IWDD.md), [action study](../evaluation/garbage/ACTION.md) and [independent result](../evaluation/garbage/INDEPENDENT.md) remain available.

## Boundary review

`evaluation/zone_audit.py` read 16 effective records across 11 source keys including default, plus two fallback polygons from YAML and zero SQLite policies. One old adjacent duplicate on `cam_kr_spatic_46` is collapsed in memory. One effective ring failed validation. The eight original Wirosaban trespass points in 480×270 pixels were

```text
(20,135) (70,113) (75,124) (109,112) (128,132) (30,167) (32,171) (40,170)
```

Edge 5 from (128,132) to (30,167) crosses closing edge 8 from (40,170) to (20,135). The small loop could represent a mistake or a deliberate coverage limit. Reversing vertices 6–8 preserves all vertices. OpenCV raster fill goes from 3,089 to 3,505 pixels, adding 416, removing zero, IoU 0.8813. This cannot establish site intent. [Shapely make_valid](https://shapely.readthedocs.io/en/stable/reference/shapely.make_valid.html) can return multiple geometries. A validated single crossing reversal fits the existing one-ring editor without a new dependency.

Open **Zone Configuration → Wirosaban → Trespassing → Preview uncrossed boundary**. Compare against a current frame, then use **Undo** or cancel. Saving requires explicit action. Chrome tested preview, undo, no pre-save change, save and re-read on a copy of that outline using offline media. The live external test used the unchanged outline. Server validation checks both normalized geometry and reference-pixel rounding. The full source must validate on save. A corrupt config suspends zone decisions and returns an error until a readable replacement arrives.

## Streaming

`backend/video_source.py` previously used recursive retry, buffered stderr until failures, considered process creation live and could block joining a stalled decoder. The decoder now drains errors without displaying URLs, uses the [FFmpeg I/O timeout](https://ffmpeg.org/ffmpeg-protocols.html), interrupts blocked pipes and waits for actual frames. Initial wait is bounded at 40 s, subsequent read wait at 10 s, with a stop check every 200 ms. A first attempted connection took about 30 s in the raw probes. Consecutive retry delay doubles up to 8 times the base, capped at 30 s, with the existing retry limit. Access rejection stays terminal. Stream health exposes last decode age, dropped frames, repeated-frame freezes and cumulative retries. Frames older than two seconds are discarded. A sampled image identical for 15 s triggers a retry. A static camera can resemble a frozen one, and a changing timestamp overlay can mask a freeze.

- **External.** `probe.json` records eight distinct checksums each from Margo, Teteg, Wirosaban, Kemantren and Gajah Wong. Terban timed out in the initial 30 s probe. `live.json` then recorded about 65 s through two actual CameraPipeline workers. Wirosaban supplied 214 rendered frames at 960×540 with AI and two projected regions, Terban 66 at 480×270 in preview. Both produced JPEG thumbnails. The first live samples were numbers 11 and 12. No retries, queue drops or freezes in sampled counters. Wirosaban median sampled inference time was 47.8 ms. System-normalized process CPU averaged 2.31%, peak sampled parent RSS 1,429 MiB, excluding child decoders. Shutdown took 0.19 s with zero remaining child processes. These are short, variable-rate observations. Pixel overlay changes and track activity do not establish survey alignment or a valid external violation.
- **Simulated fault.** `tests/stream_recovery.py` publishes generated moving patterns only on loopback, returns HTTP 503, then restores service. The first run took 12.192 s from outage to retry and 0.054 s from restoration to the next decoded frame. Ten more frames and zero leftover children were verified. Network recovery time includes reader buffering and retries. The short restoration interval is specific to when the server resumed. Actual municipal streams were never interrupted.
- Workers use decoded file presentation time with frame-rate fallback and monotonic capture time for streams. Direct live input now carries its capture timestamp and resets tracking state on connection generation changes. Receipt time cannot measure upstream camera or HLS delay.

## Parking and trespass

`backend/dashboard.py` previously judged motion over the latest ten samples and required stationary time for only 80% of zone dwell. Slow movement at higher frame rates could pass. `update_zone_track` now checks an anchored bottom-center position for the whole interval, with size-scaled tolerance, three observations minimum and bounded grace for missing observations. Movement, actual outside observations, rewind and a gap beyond grace restart the timer. Existing footpoint entry, exit hysteresis, separate region/track keys, and spatial duplicate suppression remain. A partial box alone is insufficient. An ID switch can restart unverified dwell. Very slow drift below tolerance, near-boundary jitter, camera motion, queues and prolonged traffic stops remain ambiguous. No ground-plane calibration was available. [ByteTrack](https://github.com/FoundationVision/ByteTrack) supports association across confidence bands. [Zhao et al.](https://openaccess.thecvf.com/content/CVPR2021W/AICity/papers/Zhao_Good_Practices_and_a_Strong_Baseline_for_Traffic_Anomaly_Detection_CVPRW_2021_paper.pdf#page=4) discuss trajectory-based road masking. The existing per-camera polygon supplies spatial context here.

**Stationary seconds** on a parking zone is optional. Blank inherits the unchanged five-second default. Different dwell values invalidate only affected track geometry. In the 5 Hz scale probe, truck detections above the rounded 0.55 cutoff were 8, 13, 28, 0, 1 and 20 at sizes 640, 960, 1280, 512, 416 and 800. These are frame counts, not true-positive labels. Higher resolution recovered enough tracked observations at the same dwell. The opt-in affects the shared person/vehicle pass only when a parking region is enabled. Validate cost and other detections on each installation.

**Matched six-clip development replay.** The same stride per file gave 721 inference calls over 2,142 decoded frames, using source media time and overlapping copies of each region. Reported rates count inference calls per elapsed replay second including decode. A demo hit means one correct-category incident during the manifest episode. Multiple hits count as extras. Approximate physical stops are also compared separately because episode matching gives credit to an early alert. Timing labels are approximate and these clips are development positives.

| Run | Blue car | Truck | Parking TP/FP/FN | Precision / recall / F1 | Parking FPS | Six-clip FPS | Snapshot checks |
|---|---|---|---|---|---:|---:|---|
| Previous | 9.8 s | Miss | 1/0/1 | 100 / 50 / 66.7% | 18.11 | 17.42 | 3/3 |
| Revised default | 11.3 s | Miss | 1/0/1 | 100 / 50 / 66.7% | 16.63 | 15.46 | 3/3 |
| Revised 1280 | 11.4 s | 7.708 s | 2/0/0 | 100 / 100 / 100% | 13.23 | 15.20 | 4/4 |

Blue car stops around 6.6 s. The old alert was about 1.8 s early versus stop + 5 s, now about 0.3 s early at default size and 0.2 s early at 1280. Truck stops around 2 s, giving a delay of about 5.71 s. A strict cutoff at 11.6 s would disallow all three blue-car alerts. These observations do not certify an exact physical stop. Both clips are long enough for five seconds of dwell. Trespass produced one alert each at 5.005 and 4.667 s across runs, about 1.205 and 1.267 s after entry. TP/FP/FN 2/0/0 in each, no duplicates. All snapshots returned HTTP 200 and decoded. There are no independent parking or trespass negative hours here. False alerts per negative hour are unmeasured. Synthetic tests cover 2, 5, 10 and 30 Hz, drift, departure, a short stop, brief occlusion, long gaps, independent vehicles and overlaps. They cannot estimate road accuracy.

## Disposal research and measurements

**Prior evidence.** [MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping/tree/f07cce9f43839482425cb6668e6580f1efb616db) supplies binary clip labels, a first onset and coarse event subtypes. It does not establish site permissions or every object/actor trajectory. The earlier 60-clip raw replay found 0/0/30 TP/FP/FN at 13.89 FPS for original and 2/1/28 at 14.44 FPS for hybrid. The hybrid's single extra alert was off-time, with zero alerts in normal videos. Both static and dynamic recall are insufficient. The prior MC3 action replay achieved 10/6/20 at 14.56 FPS and decoded 16/16 stored sequences. The prior independent evaluation had 0/0/5 for all three profiles across 12 clips. No new fitting or comparisons used that footage.

**Diagnosis.** Only 1/29 approximate target boxes overlapped a raw waste proposal at IoU ≥0.30 in the previous probe. ByteTrack cannot associate an object with no proposal. Extra low-confidence associations did not establish correct identities. Small fast objects, occlusions, night scenes and short visible paths require localized labels. A single full-view temporal head can react to bag handling or people without proving release location or actor identity. The existing action validation produced four off-time false positives on positive clips plus two normal-clip alerts. It recovered 5/15 dynamic, 5/15 static and 1/5 night events. Default warm-up and evidence windows also exceed much of the demo action. The existing retrieval, pickup, carrying, passers-by, actor transfer, disappearance, wind, static waste and authorized collection checks have synthetic coverage. The current change in `garbage_monitoring/config.py` lets a true interior outrank a neighboring boundary within the same policy category. Exclusions, permitted collection and bin rules retain priority. These tests do not establish field rejection rates by activity.

**Model review.** The [MIVIA baseline](https://doi.org/10.1016/j.imavis.2026.106125) uses image features and temporal adaptation. The [X3D temporal localization study](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Almorsy_X3D-Based_Illegal_Waste_Dumping_Detection_with_Temporal_Localization_WACVW_2026_paper.pdf#page=1) motivated evaluating onset localization separately from clip recognition. [ERISLab](https://huggingface.co/ERISLab/iwdd2027-eris) describes a 16-frame, 5 Hz ViT window classifier and threshold decoder. Public benchmark overlap, license and split provenance were insufficient for an independent comparison. No external checkpoint or code from that repository ran. [VideoMAE Kinetics](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics), [the fine-tuning guide](https://huggingface.co/docs/transformers/en/tasks/video_classification) and [Hiera](https://github.com/facebookresearch/hiera) offer transfer approaches. They need new feature extraction and task-specific supervision. Hiera distinguishes code and weight terms. The existing [MC3-18](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.mc3_18.html) and [R3D-18](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.r3d_18.html) KINETICS400_V1 caches use existing pinned hashes `a90a0ba3…` and `b3b3357e…` respectively. See [full digests](../garbage_monitoring/video_features.py) and [TorchVision's weight notice](https://github.com/pytorch/vision#pre-trained-model-license). No new model download, dependency or cloud job. Local research use does not resolve distribution, camera or deployment rights.

**Actual new training.** On the 4 GiB RTX 2050, 15.65 GiB RAM and i5-12450H, trained four transfer heads on the locked 316 training videos. The loss ranks the annotated onset over distant early and late peaks and retains hard negative mining. Frozen feature version `k400-rgb112-5hz-16x4-v1`. Supervised 150 positives and 163 negatives. Three positives lacked an onset window. Seed 317, 32 epochs maximum, patience seven, AdamW, batch 16. Peak allocated GPU memory 983.7 MiB. Best checkpoints were saved atomically and reloaded. Validation uses the same 30 positives and 30 negatives, 786.303 s negative video, one prediction within ±2 seconds of first onset per clip. Extras count as FP. Negative rate counts only alerts on negative clips. Decision delay is decision time minus annotated onset on hits. Every row below uses cached development features. No full-system FPS or evidence reliability can be inferred from those caches.

| Head | TP / FP / FN | Precision | Recall | F1 | Negative alerts/hour | Delay p50 / p95 s |
|---|---|---:|---:|---:|---:|---|
| Prior MC3 context, rescored | 10/6/20 | 62.5% | 33.3% | 43.5% | 9.16 | 2.00 / 2.40 |
| New R3D motion | 3/4/27 | 42.9% | 10.0% | 16.2% | 0 | 1.23 / 1.92 |
| New R3D context | 4/3/26 | 57.1% | 13.3% | 21.6% | 0 | 1.82 / 2.75 |
| New MC3 motion | 5/2/25 | 71.4% | 16.7% | 27.0% | 0 | 1.60 / 1.92 |
| New MC3 context | 3/2/27 | 60.0% | 10.0% | 17.1% | 0 | 1.60 / 3.40 |
| Best mixed score, 50% prior context and 50% new motion | 8/3/22 | 72.7% | 26.7% | 39.0% | 4.58 | 1.90 / 2.35 |

All listed rows had zero duplicate matches. The trial prioritized zero normal alerts during early stopping. Its best head is `outputs/reliability/fit/mc3_18_motion.pt` at epoch 3, threshold .90, SHA-256 `9d2d64958b5160db14bae8b102b9be2ecc8632540f918412c1482a32f4c41402`. A second experiment scanned 35 blend/threshold settings. Under the previous allowance of two normal alerts, the prior context head still won. Zero observed alerts over 0.2184 negative hours cannot verify ≤0.5 per hour. No replacement was promoted. Original shadow remains the default and the previous trained profile remains opt-in.

**Evidence.** Both original-profile demo clips produced no disposal event. With the existing action review profile the sidewalk toss was missed and the bags clip produced one review at 7.833 s with release estimated at 5.935 s. Under a ±2 s match to the demo interval start, TP/FP/FN 1/0/1, precision 100%, recall 50%, F1 66.7%, delay 1.83 s, zero duplicates, no negative hours. The isolated database and Chrome playback checks passed for its 48 timestamped JPEG frames at width 960 with overlay. Post-roll was truncated by the end of the input. This is the existing playable review sequence, not an MP4 export. Parking and trespass use JPEG snapshots only. A simulated storage failure was tested. No operational storage-service guarantee follows from one review. The two action replays under heavy contention took 163.28 s and 41.64 s for 282 calls combined, about 1.38 calls/s. An NMS timing warning occurred. Keep evaluations sequential.

**Next data and training.** Secure rights for longer, diverse local recordings. Label boxes near release, short track continuity, actor-object associations, release and landing, persistence, retrieval, collection and authorized bins. Group by camera and visually similar site before any split. Train a size-aware detector on these boxes with hard negatives, then a causal candidate verifier with the actual destination policy. Recheck proposal recall before tuning ByteTrack. Calibrate thresholds on development data and freeze them. Reserve fresh sites, night and occlusion cases, multiple actors, small objects and long incident-free sessions for one blind run. Even under a stationary Poisson assumption, zero alerts would require about six independent negative hours for a one-sided 95% upper bound near 0.5/h. Broader coverage is essential.

## Configuration, concurrency and failure handling

`backend/dashboard.py` previously rejected a changed JSON file until restart, and a frame lock could hold the editor behind model loading and inference. A stable sidecar OS lock in `backend/zones.py` now serializes the read, per-source revision comparison, merge and atomic replacement. Microsoft byte locks and POSIX flock are selected by platform. Only Windows was exercised. The file is flushed and synced before replacement, with bounded Windows sharing retries. Every frame, zone API read, policy read and wall lookup checks the disk version. Readers retry a racing replacement and revalidate records. Disabled/deleted regions leave the projection and affected dwell state is discarded. The editor polls every four seconds in a visible tab. Dirty drafts get a warning. Legacy revisionless clients cannot establish the age of a form created before submission. Include `revision` on all writes for stale-edit protection.

Two heavy Chrome runs timed out at active AI save before the lock change. Model computation now runs outside the short per-source decision lock. A frame with an outdated revision is discarded before parking/trespass decisions. Disposal separately checks policy version before storage. A deterministic stalled-model test and the Chrome retry passed. Two simultaneous session writes gave one HTTP 200 and one 409. Two Python processes retained independent camera updates and rejected a same-source race. A third process verified persisted deletion after startup. In the final run 12 updates observed by a worker polling every 10 ms took 25.59–40.33 ms from submission, median 27.445 ms. An earlier loaded run reached 148.04 ms. These are measured ranges. Application visibility is on the next successful lookup, subject to frame cadence, I/O and scheduling. A suspended browser refreshes when active.

**Single host only.** The lock coordinates cooperating local writers. It does not elect one owner per stream or replicate incident history. Run one camera owner. For separate hosts, first move versioned source documents to transactional storage with a unique key per source. Backfill and verify counts and normalized polygons against the JSON snapshot. Require a revision compare-and-swap transaction, publish changes through an outbox, and poll authoritative revisions periodically and on reconnect. Lease inference ownership with fencing tokens and deduplicate events by durable identifiers. Keep evidence in access-controlled shared storage. Shadow-read and compare before cutover. Test crashes, stale writers, delivery loss, duplicate ownership, restore and failback. Retain the prior JSON snapshot and allow only one writer system at a time.

## Verification and reproduction

The confirmation replay with 1280 repeated the same four events and no extra incidents. It used 721 calls in 57.07 s (12.63 calls/s), peak sampled process RSS 1,664.8 MiB, mean normalized process CPU 9.95% and peak Torch GPU allocation 174.9 MiB. Allocation excludes other device consumers. A second controlled outage took 12.358 s to retry and 0.124 s to receive a frame after restoration. Results vary with machine load. The scripts use temporary databases and do not upload footage.

| Check | Result and local record under `outputs/reliability/` |
|---|---|
| Unit | 78 passed in `unit_check.log`. Initial discovery without `-t .` shadowed the application package. Correct discovery passed. |
| Integration | `integration_check.log` passed login/role/CSRF, failure atomicity, corrupt file suspension and recovery, revision conflict, overlap dedup, in-flight save, dwell simulation, disposal rules, direct input keys and restart. |
| Processes | `sync_check.log` passed both conflicting and independent writers, refresh and restart. A racing replacement seen during a prior run led to bounded re-read before publishing. |
| Chrome | `browser3.log` passed all six players, layout, repair, persistence, invalid edits, conflict-safe draft handling, playback transport and live AI disable/re-enable. `browser/repair-preview.png` shows the Wirosaban geometry on test media, not the actual street. |
| Recovery and public feeds | `hls_check.log`, `probe.json`, `live.json` and `live.log`. |
| Analysis and evidence | `zones.json`, `scale.log`, `multi.json`, `size1280/multi.json`, `confirm/size1280/multi.json`, `action.json`, `playback.json` and `fit/`. Previous matching replay in `outputs/zone_upgrade/multi.json`. |
| Regression | `pipeline_check.log` 102 passed, zero failed. `smoke_final.log` passed login/pages/APIs, 23 assets, video decode and six detector / ByteTrack frames. |

**Run locally** in PowerShell from the repository root. Start a fresh server process to load the changed Python modules. Future zone edits apply without restarting. Use the existing credentials at [the console](http://127.0.0.1:5000/).

```powershell
Set-Location D:\AI_Civic_Monitoring
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
& $py -B dashboard_pro.py
```

For CPU use `.\.venv\Scripts\python.exe -B dashboard_pro.py`. To try the higher-resolution parking pass, set `$env:CIVICGUARD_PARKING_IMGSZ = '1280'` before launching the GPU environment with the default PyTorch backend. To try only the previous disposal review profile, set `$env:CIVICGUARD_GARBAGE_PROFILE = 'action'` and `$env:CIVICGUARD_GARBAGE_MODE = 'review'` before launch. It requires one enabled full-view monitored polygon without allowed or exclusion regions. Keep operational exclusions intact. Use the isolated replay to check the demos. Unset the overrides or start from a clean shell for original shadow and normal resolution.

**Offline tests and repeat training.** Use the existing environments, local lock manifests, feature caches and weights. FFmpeg, Node and Chrome are required for the media and browser checks. Run the heavier steps sequentially.

```powershell
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
& $py -B -m evaluation.zone_audit
& $py -B -m unittest discover -s tests -t .
& $py -B -m tests.zone_integration
& $py -B -m tests.zone_process
& $py -B -m tests.stream_recovery
& $py -B -m tests.zone_browser
& $py -B -m tests.pipeline
& $py -B -m tests.smoke
$run = 'outputs/reliability/repeat-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$env:REPLAY_OUTPUT = $run
& $py -B -m outputs.reliability.replay multi
& $py -B -m outputs.reliability.replay multi 1280
& $py -B -m outputs.reliability.replay action
& $py -B -m training.iwdd_train "$run/fit" --localize
& $py -B -m evaluation.garbage.iwdd_consensus "$run/fit"
```

The machine-local replay helper and external probes remain in the ignored run folder. `-m outputs.reliability.probe` and `-m outputs.reliability.live` contact the configured public cameras. Recheck authorization and configuration before repeating them. Source-specific probes are separate from offline regression. The output folder is local and not part of a clean Git checkout.

**Files changed.** Application changes are in `backend/{dashboard,camera_manager,video_source,zones}.py`, `frontend/templates/index.html`, `frontend/static/js/zones.js`, `garbage_monitoring/{config,web}.py` and the lock exclusion in `.gitignore`. Training and evaluation changes are in `training/iwdd_train.py`, `evaluation/garbage/iwdd_consensus.py` and `evaluation/zone_audit.py`. Tests are `tests/{demo_zones,stream_recovery,test_stream_health,test_zones,zone_browser,zone_integration,zone_process}.py` and `tests/zone_browser.cjs`. Guides are `docs/ZONE_CONFIGURATION.md` and this report.

**Rollback.** Stop the server. Preserve any subsequent changes first. `rollback-source.zip` contains only pre-change versions of modified existing files, including a reconstructed ignore file with this run's one added lock rule removed. It excludes all zone configuration, auth stores, footage, evidence and weights. Extract outside the live source tree, compare against later changes and restore only the files you intend to roll back. The new standalone evaluation, test and report files are inert. The previous test sources do not import them. Never replace current camera or zone configuration from the older full snapshot as part of a code rollback.

```powershell
$restore = 'outputs/reliability/restore-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
Expand-Archive -LiteralPath 'outputs/reliability/rollback-source.zip' -DestinationPath $restore
git diff --no-index -- "$restore/backend/dashboard.py" 'backend/dashboard.py'
```

To restore all prior source files after comparison, run `Copy-Item -Path "$restore/*" -Destination . -Recurse -Force` from the project root, then restart the server. This overwrites files in the source-only archive. A code rollback removes the new per-zone dwell behavior. Keep a separate copy of current v3 data.
