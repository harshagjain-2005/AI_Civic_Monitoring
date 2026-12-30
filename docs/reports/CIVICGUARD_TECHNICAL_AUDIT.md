# CivicGuard technical audit and implementation roadmap

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

**21 December 2026 · Decision for the engineering team · Hold production rollout**

| Decision | Recommendation |
|---|---|
| What can be used today? | Supervised offline demonstrations and engineering replay. Keep preview distinct from active analysis. |
| What should be funded first? | Correct event timing, camera coverage, reconnects, alert loss and evidence integrity. Label new camera-disjoint footage. Keep the current models as controls. |
| What should wait? | Enforcement, unsupervised 24/7 operation, broad camera onboarding, expensive training and accelerator purchases. |
| Best fit | **Balanced, staged**. One AI stream on the existing CPU to start. Use the two-slot wall only within measured capacity. Gate any extra model on event-level benefit. |

**Reading guide.** [Findings](#1-executive-summary) · [Baseline](#6-measured-baseline) · [Bugs](#7-confirmed-defects-and-root-causes) · [Research](#8-model-and-technology-research) · [Design](#10-recommended-event-logic) · [Work packages](#13-file-level-change-plan) · [Acceptance](#16-validation-and-acceptance) · [Configurations](#19-three-implementation-configurations)

## 1. Executive summary

CivicGuard can track objects, apply polygons and timers, and persist reviewable stills. Its strongest capability is detecting **sustained visible presence in a calibrated zone**. Its most serious failures occur between seeing an object and deciding what happened.

- **Calibration changes the answer from four alerts to zero.** In a 960×540, 10 Hz approximation of the camera wall, registered Margo produced zero alerts on the known clip. Projecting the matching default zones into an isolated context produced three trespass and one parking alerts. Only two of nine registered sources have named zones. Unconfigured cameras deliberately skip both tests.
- **The rules can issue a first alert after exit.** A simulated person was inside for three observations, then outside. CivicGuard verified at 1.2 s. A car leaving after 3.2 s of observed occupancy was verified at 5 s. Two distinct people verified together yielded only one alert. These defects persist with perfect input boxes.
- **On the only labeled positive CCTV clip**, the full-rate global-zone path matched 3 of 4 person-labeled targets and 1 of 3 parking targets. The supplied six-target trespass definition includes two motorcycles. Under that definition it matched 3 of 6. No duplicates on this run. A 45-second sample cannot establish precision in service.
- **Both night stress clips returned zero accepted target boxes over 883 frames** despite visible traffic in Seoul. Parked motorcycles had no accepted motorcycle tracks in the positive clip. Image scale and confidence filtering warrant controlled tests.
- **Littering remains unvalidated.** The custom detector found 85 of 195 labeled objects under a fixed-score still-image test. No labeled disposal action was available. Five different simulated bystanders passing a stationary item caused a littering alert without a release.
- **Operational continuity is fragile.** One failed reopen left the reader stuck on attempt one. Last-viewer logout turned off both AI workers. With two local files the wall displayed about 10 FPS per tile while analysis ran at 6.4 and 7.1 Hz. A failed image write can still return a path.

**Recommendation.** Treat all current “VERIFIED” events as machine-generated candidates. Start with continuity, rules and a credible evaluation set. Benchmark an Indian traffic specialist on difficult zones, then decide whether training is justified. Keep disposal in research mode until positive clips and hard negatives pass a separate gate.

## 2. Workspace and scope

I audited the working tree on `feature/frontend-uiux-polish`, HEAD `b2ab9a064cf34c7b3ddc32c0ddcf310037a317c2`. Multiple source, configuration and documentation files already differed from HEAD. Line numbers below refer to that working copy. [Run manifest](../../evaluation/audit/replay.json) records SHA-256 hashes for runtime files, model weights, zones, registry, annotations and videos. `DP` means [dashboard_pro.py](../../backend/dashboard.py), `CM` means [backend/camera_manager.py](../../backend/camera_manager.py) and `VS` means [backend/video_source.py](../../backend/video_source.py).

**Evidence conventions.** “Measured” refers to this audit. “Archived” refers to supplied records. “Code” describes reachable behavior, which can still need field reproduction. “Hypothesis” identifies an unproven cause. New settings, sizes, budgets and gates are proposals. No production code, model, source data, calibration or existing history was changed. No training, model download, live municipal stream test, webcam session or public server launch was needed. Tests used temporary auth, configuration, logging and evidence locations and local clips.

| Area inspected | Role and audit implications |
|---|---|
| [README](../../README.md), [console guide](../CONSOLE.md), [context](PROJECT_CONTEXT.md), [development log](DEVELOPMENT_LOG.md) | README selects DP. Context section 19 includes older claims about absent authentication, global-only zones, no eviction and fixed-frame rules. Current paths supersede them. The older [baseline report](BASELINE_ACCURACY_REPORT.md) and [results JSON](../../evaluation/baseline/logs/baseline_results.json) describe different results. |
| DP, CM, VS, `backend/auth.py`, `create_user.py`, `config/` | Active Flask app, camera workers, source abstraction, account/session management, nine registered sources plus a separate preset list. User DB and secret material were left alone. |
| `frontend/templates/`, `frontend/static/js/`, `frontend/static/css/`, `docs/console/` | Jinja views, wall and zone editors, evidence and risk panels, charts, local assets and UI screenshots. A screenshot is historical UI evidence only. |
| `training/train.py`, `scripts/predict.py`, `datasets/`, `runs/detect/`, root weights and IR folders | Real weights are in the root and training run. `app/`, `models/`, `outputs/` and task-specific parking/trespass dataset directories have no files. `coco8` has four train and four val images for smoke testing. |
| `videos/`, `evaluation/baseline/`, `evidence/`, `logs/` | Two demo MP4s now exist despite older notes. Three additional CCTV MP4s, two rendered AVIs in `runs/`, review mosaics, annotations, historical JPEGs, text alerts and JSON history. See sections 6 and 7. |
| `test_pipeline.py`, `evaluation/baseline/evaluate.py`, `scripts/labels/validate_test_data.py`, `scripts/labels/inspect_bad_labels.py`, `scripts/labels/convert_test_labels.py`, `scripts/labels/clip_test_label_edges.py` | Regression and baseline harnesses plus test-copy conversion and checking. I inspected the conversion scripts without running them because they write label files. |
| Earlier applications | `legacy/dashboard.py:15–44` summarizes text logs and image directories. `legacy/dashboard_live.py:84–246`, `legacy/dashboard1.py:127–457` and `legacy/dashboard_pro_old.py:127–457` are separate older engines. `legacy/main.py:73–222` and `legacy/main1.py:339–537,728,922,1395–1584` are standalone variants. Do not combine their historical alerts with current outcomes. |
| Smaller scripts and artifacts | `legacy/noparking_detect.py:29–83` and `legacy/trespassing_detect.py:43–95` use rectangular presence checks. `legacy/webcam_detect.py:15–45` saves object detections. `tests/manual/yolo.py:4–9` and `scripts/predict.py:4–11` run predictions, `tests/manual/public_cctv.py:4–35` probes a stream. `legacy/video_source.zip` contains a source copy. `outputs/kernel.errors.txt` contains compiler diagnostics with no attributable run. |

## 3. Current monitoring workflow

```mermaid
flowchart TD
  A[Registered file, webcam, HLS or RTSP] --> B[VideoSource and CameraPipeline]
  B --> C[Preview JPEG only]
  B --> D[Latest pending AI frame and per-camera time]
  E[Direct source via MJPEG generator] --> F[Shared source, global zones and models]
  F --> G[process_frame]
  D --> G
  G --> H[Raw frame to two YOLO and ByteTrack calls]
  H --> I[Person and vehicle ground points]
  H --> J[Waste track and nearest person]
  I --> K[Zone, dwell, movement and suppression]
  J --> L[Association, separation, stability and timer]
  K --> M[Rule transition]
  L --> M
  M --> N[Annotated JPEG, text alert, JSON append and live event]
  N --> O[Flask status, incident panels, gallery and analytics]
  G --> P[Cached overlay rendered on display frame]
```

1. **Acquisition.** VS:66–123,217–240,365–440,504–521,541–640 uses FFmpeg filters and BMP pipe for streams, an OpenCV fallback when the binary is absent, and local capture for files/webcams. A bounded deque (VS:342–343) drops oldest frames on overflow but reads FIFO. At 10 Hz its 15 slots could hold about 1.5 s of frames. Actual queue age remains unmeasured.
2. **Wall.** CM:471–537,580–645,684–719,806–909,1148–1205,1250–1282. Off, preview and AI are separate. First-six preview activation depends on viewer activity. Streams target at most 480 px wide at 4 FPS for preview and 960 px at 10–15 FPS for AI. Files are locally paced. The AI worker pulls the latest pending frame, loads named zones, and runs a private model pair per active camera. The display encodes JPEGs independently. Its FPS counter measures published frames. The in-memory track count includes retained entries.
3. **Direct source.** DP:2469–2548,2580–2635,2747–2877. Registered IDs can route to CM. Otherwise the shared source is read from `generate_frames`. Streams submit work to a separate loop (DP:1655–1689). Direct file/webcam processing is in the MJPEG generator. It depends on viewers, and file time uses a generator-local index. Global default pixel polygons may be unrelated to the selected scene. A file loop, client reconnect or concurrent clients can break timeline continuity.
4. **Inference.** DP:2077–2176 copies the raw frame before tinting overlays. The installed Ultralytics `engine/predictor.py:177–201,225–245` letterboxes, converts BGR to RGB, reorders and scales inputs. Default input size 640 with rectangular padding possible for PyTorch, NMS IoU 0.70. No site-specific enhancement or calibration transform precedes inference. DP converts boxes to integer image pixels. The wall can skip waste inference on alternate ticks when the preceding call exceeded 200 ms. Cached waste overlays can persist across skipped ticks.
5. **Decisions and output.** DP:2184–2437 draws boxes and applies three rule paths. DP:1889–1980 scores the already marked image, writes one JPEG, appends text, saves normalized JSON and updates the shared active event and optionally the camera. The verification banner is added after the save. There is no pre/post evidence clip, durable review decision or alert delivery queue.
6. **UI and storage.** `backend/auth.py:131–178,657–737,802–875` provides SQLite auth/preferences, role/session and CSRF checks. Events use JSON. DP:2913–3057,3183–3186,3375–3443,3831–3842 derives risk, counts, timeline and recent rows from history. `frontend/static/js/dashboard.js:732–822` polls status and the latest event. Two arrivals between polls can yield one live notification even if both persist. The rendered recent table contains 50 records and the gallery up to 12 per category. Drill-down filters over those rows cannot reconcile a larger all-history total.

## 4. Existing model and algorithm inventory

| Component and location | Effective settings | Implication |
|---|---|---|
| COCO `models/detectors/yolov8n.pt`, DP:315–321,1559–1604,1806–1882 | Pretrained nano, person ≥0.55, car/motorcycle/bus/truck ≥0.55. `track` gets the minimum cutoff before per-class filtering. | No dedicated Indian vehicle head, explicit auto-rickshaw, bicycle or pedicab policy. Rider boxes can still be people. |
| Custom YOLOv8n `models/detectors/best.pt`, DP:1758–1803 | Confidence ≥0.60. Eight labels, listed below. Results keep ID, box, center and confidence but discard waste class. | No throw, dump, release, bag ownership, bin or action label. `last.pt` is a different checkpoint. |
| ByteTrack in Ultralytics 8.4.177 | `persist=True` on each model. Installed `cfg/trackers/bytetrack.yaml:5–11` uses high/low/new 0.25/0.10/0.25, buffer 30 updates, match 0.80 and fused scores. | `trackers/byte_tracker.py:334,447–449` uses a second low-score band. It is empty after the application's 0.55/0.60 cuts. Thirty updates span different durations at different processing rates. |
| Identity and geometry | Missing ID becomes `cx*10000+cy`. Person and vehicle bottom-center are used (DP:1026–1073). Entry at signed distance ≥0, exit candidate below −10 px. | Pixel-derived ID changes with jitter. Contact is a proxy vulnerable to truncation, slope, riders and occlusion. Exit tolerance varies in physical units. |
| Zone storage | `config/zones_config.json:3–70` contains a 1280×720 default triangle and quadrilateral. Seoul, Wirosaban and Teteg entries start at 72, 198 and 308. DP:539–590,3256–3305 resolves normalized named polygons and pixel fallbacks. | Seoul is absent from the current registry. Wirosaban and Teteg have saved profiles. There is no named Margo profile. Either polygon can set the single configured flag. The global path returns pixel coordinates without scaling. |
| Time and duplicates | DP:332–362,1092–1165,2129–2130. Explicit time enables dwell. Otherwise 10 inside observations, 8 stationary for parking, missing grace 8 frames. Timed tracks expire after 60 s unseen in normal processing. | Dedup matches IoU ≥0.5 or nearby feet within max(8 px, 0.15 box diagonal). Nominal TTL 45 s but refresh removes absent records after 4.5 s at either default grace. Identity is not required. |
| Runtime alternatives | `models/detectors/yolov8n_openvino_model/` and `models/detectors/best_openvino_model/` contain XML/BIN, batch 1, fixed 640², no indicated INT8 quantization. DP:1559–1575,2440–2449 selects PyTorch for auto. | The OpenVINO fallback catches constructor exceptions. Deferred compile or first-forward failures need a health check. Recheck outputs after any backend switch. |

**Training record.** `training/train.py:1–11` loads COCO nano and requests ten 640-pixel epochs using `datasets/garbage/litter.v1i.yolov8/data.yaml`. `runs/detect/train/args.yaml:1–40,70–105` records CPU, batch 16, optimizer auto, seed 0, nominal lr0 0.01, patience 100, close_mosaic 10 and box/cls/DFL gains 7.5/0.5/1.5. Do not infer the actual optimizer LR from lr0 under auto. `results.csv:2–11` ends at 2,973.49 s. Epoch 9 has the highest recorded validation mAP50–95, 0.47421, versus 0.47166 at epoch 10. A short run and one split give insufficient evidence to attribute the gap to undertraining. The training YAML's tracker default does not override runtime ByteTrack.

## 5. Task-by-task audit

| Monitoring Task | Current Approach | Existing Problems | Recommended Approach | Expected Benefits | Priority |
|---|---|---|---|---|---|
| Restricted-zone presence / trespassing | Person bottom-center, dwell, hysteresis, cooldown | **Partially working** for presence. Unauthorized entry is unproven. Exit and concurrency bugs, small misses. | Per-zone occupancy and directional entry rules, visible-time accumulation and track-specific visits | Avoid post-exit alarms and lost simultaneous entries | P0 |
| No-parking | Vehicle contact, short dwell, recent position envelope | **Unreliable**. Missed scooters, creep and temporary stops qualify, no site rule. | Calibrated curb occupancy, robust stop tests, queue veto and policy-based duration | Separate traffic from sustained parking | P0 |
| Littering / abandonment | Nearby person, separation, low step motion and persistence | **Unreliable** attribution. No verified positive CCTV sample. | Separate new-object, release and persistence signals with possible abstention | Reject bystanders, carried items and temporary placements | P0 restrict, P2 develop |
| Throwing from vehicles / bulk dumping | No distinct implementation | **Not implemented** as tasks. No vehicle association or trajectory evidence. | Independent event classes with source-region and post-scene verification | Prevent unsupported claims, cover additional events after validation | P2 |
| Object detection and tracking | Two persistent nano detectors with tracking | **Partially working**. No accepted targets on both stress clips. ID continuity unscored. | Recover low-score associations, validate ROI crops and domain models | More usable observations for downstream rules | P1 |
| Wall, preview, recording status and reconnect | Threaded sources and latest-frame AI | **Partially working**. Recovery and unattended operation fail tested cases. Preview has no AI. | Supervised workers with health, age and rule coverage | Observable downtime and sustainable capacity | P0 |
| Evidence, incident review, analytics | JPEG, text, JSON and polling | **Partially working**. Write failures can appear successful. Risk is an uncalibrated heuristic. | Transactional event registry, evidence states and explicit reviewer decisions | Traceable incidents and credible counts | P0 |

**Current decision rules**

- **Trespass** (DP:2252–2330) defaults to people only. `CIVICGUARD_TRESPASS_INCLUDE_VEHICLES` opts all supported vehicles in. A track needs three inside observations and 1.2 s elapsed from the first. Grace is 2 s. A person visible from startup can count. There is no prior outside state, entry direction, schedule, credential or permission check. A legitimate maintenance visit is indistinguishable from an intrusion on these signals.
- **Parking** (DP:1417–1445,1466–1488,2332–2412) requires ≥5 s since entry and ≥4 s since apparent stability, each with at least three qualifying observations. The last ten footpoints must fit around the midpoint of their coordinate extrema within 8% of current box diagonal, clipped to 8–35 px. Grace is 3 s. One-off verification and spatial suppression operate without a category cooldown. A queue that pauses for five seconds can qualify.
- **Waste** (DP:1234–1350,2200–2250) compares item center to the closest person box. At 1280 px, near means ≤230.4 px and far ≥320 px or nobody detected. Five associations, five separation observations, eight small steps (≤25 px each) and two seconds from separation can trigger. The deadband resets separation. A 15 px spot registry tries to ignore old unattended litter after ten seconds. A near person can be different on every frame, no release is required, and apparent stability can accumulate before separation. A genuine dropped object first visible after departure lacks association. Crowds may prevent separation. Litter rules run even without zones.

## 6. Measured baseline

### 6.1 Protocol and reproduction

Windows, i5-12450H (8 cores, 12 logical), 16.80 GB physical RAM reported by psutil, Python 3.13.5, torch 2.14.1+cpu, Ultralytics 8.4.177, OpenCV 5.0.0. CUDA was unavailable to this installation. OpenVINO reported CPU, GPU.0 and GPU.1. Only CPU was used. GPU utilization, VRAM, power and thermal throttling were not measured. These are short runs on a shared laptop, without power or load control.

The existing [suite](../../evaluation/audit/suite.txt) passed **102/102** assertions including synthetic detections, Flask test-client paths, auth, persistence, wall behavior and phase-one regression tests (`test_pipeline.py:36–72,1079–1228`). That establishes tested invariants only. [Additional probes](../../evaluation/audit/probes.py) replace detector returns in memory and exercise the real rule and persistence path. [Wall test](../../evaluation/audit/wall.py) uses the actual registered local files, models, worker threads and JPEG encoders. There was no browser latency measurement.

Run from the root in PowerShell using the existing environment. Copy the audit folder first if preserving this run's outputs. Scripts refresh their **own** output files. Capture settings and production data remain separate. Allow several minutes. Run one experiment at a time.

```powershell
$python = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
$env:YOLO_OFFLINE = "true"
$env:YOLO_AUTOINSTALL = "false"
$env:YOLO_CONFIG_DIR = (Resolve-Path ".\audit_diagnostics").Path
& $python -B test_pipeline.py
& $python -B -m evaluation.audit.inventory
& $python -B -m evaluation.audit.replay
& $python -B -m evaluation.audit.score
& $python -B -m evaluation.audit.probes
& $python -B -m evaluation.audit.objects
& $python -B -m evaluation.audit.wall
& $python -B -m evaluation.audit.compare
& $python -B -m evaluation.audit.crops
& $python -B -m evaluation.audit.trial
```

[Replay](../../evaluation/audit/replay.py) reads local media sequentially, loads fresh model pairs and calls DP `process_frame` with frame index divided by nominal FPS. It observes the real detector functions and event writer. It checks JPEG decoding and event membership in the temporary JSON. The timestamp convention matches `evaluation/baseline/evaluate.py:249–279`. It assumes constant frame rate. It does not simulate live packet loss, viewer timing, variable presentation timestamps or adaptive wall stride. Results below are indexed from frame zero.

### 6.2 Throughput and detections

[Raw measurements](../../evaluation/audit/replay.json). G/P/V are accumulated accepted waste/person/vehicle boxes, including repeats across frames. FPS includes sequential reading, processing and instrumentation. p95 is the 95th percentile of `process_frame` time in ms. CPU is process time normalized to all 12 logical processors. RSS is maximum sampled working set after frames, in MiB, in a process reused between runs.

| Clip and context | Processed / header | Source FPS | G/P/V | Events | Processing FPS | p95 ms | CPU % | RSS |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| Jogja global, 1280×720 | 1124/1124 | 24.98 | 5/1128/1934 | 4 | 12.53 | 92.4 | 64.4 | 489 |
| Seoul named, 1280×720 | 583/583 | 29.13 | 0/0/0 | 0 | 12.64 | 96.6 | 65.1 | 555 |
| Caltrans without zones, 1280×720 | 300/300 | 15 | 0/0/0 | 0 | 12.42 | 106.4 | 64.0 | 564 |
| Jogja global, every third frame | 375/1124 | 24.98 | 0/365/620 | 4 | 11.70 | 105.6 | 66.1 | 553 |
| Demo Margo file, first 150 | 150/874 | 24.97 | 0/27/14 | 0 | 12.06 | 119.6 | 64.1 | 606 |
| Demo Pasar Beas file, first 150 | 150/875 | 25 | 0/0/10 | 0 | 12.52 | 119.9 | 64.3 | 641 |
| Parking AVI, first 120, 1920×1080 | 120/906 | 24 | 0/0/88 | 0 | 10.26 | 116.2 | 63.3 | 601 |
| Parking AVI -2, first 120, 1920×1080 | 120/2968 | 24 | 0/0/88 | 0 | 10.91 | 109.3 | 64.6 | 608 |

All 2,922 requested inference frames completed across these eight runs. Three complete CCTV clips contain about 85 seconds of unique footage. Do not count the sampled replay as extra ground truth. The two demo files have no named zones. The AVIs are pre-annotated moving-camera outputs and the same initial counts suggest overlapping content. Use them for decode stress only. Archived JSON has full AVI passes, which were not rerun in full.

**Jogja timing.** 45 s of video took 89.73 s. Average model forward times were 31.46 ms waste and 33.11 ms COCO, reported by Ultralytics. Corresponding mean calls including tracking and extraction were 36.09 and 37.18 ms. Total frame processing averaged 77.45 ms with median 73.13 ms. These timings exclude loading the pair but include first inference. At this rate processing every 25 FPS frame live would fall behind.

### 6.3 Event accuracy and identity

[Annotations](../../evaluation/baseline/annotations/ground_truth_events.json) · [Scorer](../../evaluation/audit/score.py) · [Results](../../evaluation/audit/score.json) · [Full track trace](../../evaluation/audit/jogja_step1.json)

Only Jogja has positive labels. Follow the supplied one-to-one chronological matching rule for this regression. Require category and clip, time within the annotated interval ±3 s and predicted box center in the rectangular target region padded 30 px. Exclude two uncertain labels from the target count. No blind relabeling or legal-policy verification was performed. The person-only row is a sensitivity analysis based on `object_category`, including a pedicab rider. The two trespass rows share the same footage.

| Jogja definition | TP / FP / FN | Precision | Recall | F1 | Miss rate | Mean onset to first match |
|---|---|---:|---:|---:|---:|---:|
| Trespass, supplied mixed targets | 3 / 0 / 3 | 1.000 | 0.500 | 0.667 | 50.0% | 2.98 s |
| Trespass, person labels only | 3 / 0 / 1 | 1.000 | 0.750 | 0.857 | 25.0% | 2.98 s |
| Parking, supplied occupancy labels | 1 / 0 / 2 | 1.000 | 0.333 | 0.500 | 66.7% | 10.90 s |
| Disposal | 0 / 0 / 0 | undefined | undefined | undefined | undefined | undefined |

Precision 1.000 here means just three matched alerts or one matched alert. Exact two-sided 95% binomial lower bounds under an independent-trial assumption would be only 29% (3/3) and 2.5% (1/1), and this single-scene sample is correlated. There were zero unmatched alerts in 0.0125 calibrated camera-hours, arithmetically 0/h. Even an ideal homogeneous Poisson model permits about **240/h** at the one-sided 95% upper bound (`−ln(0.05)/0.0125`). This sample gives no usable operational false-alarm rate. There is no defined true-negative opportunity set for specificity, classical FPR or overall accuracy. IDF1, HOTA, ID switches and person/vehicle box mAP require frame-level identity and box labels. Their absence cannot be filled by counting track IDs.

| Frame, source time and ID | Match and observation |
|---|---|
| 62 · 2.48 s · 8 | `tr_01`, 2.48 s from clip start. Two people close together. Credited as one supplied event. |
| 427 · 17.10 s · 35 | `np_01` car, 10.90 s from annotated entry. Bottom-center just 3.52 px inside the polygon. Risk 97. The label starts at entry. Independent parking eligibility is unknown. |
| 798 · 31.95 s · 80 | `tr_06`, 3.95 s after annotated onset. A large waste box also appears over the roadway at 0.757, without a disposal alert. |
| 1027 · 41.12 s · 92 | `tr_05`, 2.52 s delay. The person on the pedicab qualifies as a person detection. |

The supplied overlays in `evaluation/baseline/visualizations/predicted_events/jogja_calibrated/` at those four indices were visually reviewed. All four fresh temporary JPEGs decoded at source dimensions and all four records were present on disk. The same checks passed for all four every-third-frame alerts. The latter matched at 66, 429, 798 and 1038. Risk for the car changed from 97 to 85. The sampled 8.33 Hz replay preserved the alert count on this clip only.

**Misses and tracking.** `tr_02` and `tr_03` are motorcycle targets outside the default policy, `tr_04` a missed pedestrian. Both parked scooters `np_02/03` were missed. Full Jogja returned **zero motorcycle boxes** among 1,934 vehicle observations (1,888 car, 45 bus, 1 truck). Parked scooters are visible in the archived `_run_sandbox/keyframes/jogja_calibrated/f0125.jpg`. The car-center window x=820–950, y=275–365 contains ID 19 on frames 238–239 and 35 on 541 frames between 302 and 901. This suggests fragmentation. A formal switch count requires identity annotations. The full run saw 23 distinct person, 25 vehicle and 2 waste IDs. The five waste returns were at frames 47, 48, 794, 798 and 799. The Seoul frame `_run_sandbox/keyframes/seoul_wall_uncalibrated/f0146.jpg` shows distant traffic and glare despite zero accepted detections. Its old overlay describes an older calibration state.

**Reconciling the archives.** Earlier Markdown reports 7 alerts, trespass F1 0.444 and parking F1 0.286. The supplied JSON contains 4, the same frames as this fresh run. The code now writes back context clocks (DP:2419–2435), resets the separation deadband, evicts stale entries and implements spatial suppression. The old report's unresolved-bug list is unsafe as a current backlog. The old comparison cannot isolate which change produced the difference. `evaluation/baseline/evaluate.py:44–46,96–117,214,273–275` also clears an existing sandbox, writes snapshots and can create dataset caches. That is why the audit uses a separate runner.

### 6.4 Waste objects on still images

[Object experiment](../../evaluation/audit/objects.py) · [Metrics](../../evaluation/audit/objects.json). Fresh temporary copy of `datasets/test_detection`, 126 images and 195 boxes, `best.pt` CPU at 640. Ultralytics validation used batch 16, workers 0. The validator reports class means at a smoothed max-F1 point on the retained curve (`ultralytics/utils/metrics.py:892`). Its precision and recall are not guaranteed to equal raw fixed-threshold counts.

| Validation candidate floor | Macro P | Macro R | mAP50 | mAP50–95 | Mean forward ms/image |
|---|---:|---:|---:|---:|---:|
| 0.001, full curve | 0.6157 | 0.6066 | 0.6270 | 0.4193 | 44.0 |
| 0.60, truncated curve | 0.7015 | 0.4465 | 0.4213 | 0.3014 | 43.4 |

**Fixed operating point.** Separate single-image `predict`, confidence 0.60, NMS IoU 0.70, descending score, one unused same-class annotation per detection at IoU ≥0.50. Measured **85 TP, 18 FP, 110 FN**. Micro P 82.5%, R 43.6%, F1 57.0%, FNR 56.4%. Single-image rectangular preprocessing, ordering, matching and aggregation can differ from batch validation. These are still images without tracking.

| Class | Training instances before loader checks | Test GT | TP / FP / FN | Fixed recall | Full AP50–95 |
|---|---:|---:|---|---:|---:|
| can | 218 | 28 | 14 / 2 / 14 | 50.0% | .644 |
| lifesaver | 21 | 2 | 0 / 1 / 2 | 0% | .049 |
| mask | 88 | 12 | 7 / 0 / 5 | 58.3% | .582 |
| plasticbottle | 446 | 60 | 23 / 5 / 37 | 38.3% | .371 |
| plasticbottlecap | 224 | 22 | 0 / 3 / 22 | 0% | .139 |
| plasticcover | 253 | 34 | 21 / 2 / 13 | 61.8% | .554 |
| thermocoal | 229 | 27 | 16 / 4 / 11 | 59.3% | .487 |
| wood | 72 | 10 | 4 / 1 / 6 | 40.0% | .392 |

Caps have substantial training representation yet fail the fixed-score test. The two lifesaver examples give little information. Training longer will not supply missing scene scale, negative examples or release annotations.

### 6.5 Targeted experiments with the current weights

**Threshold and scale.** [Sensitivity results](../../evaluation/audit/sensitivity.json). Twenty evenly spaced frames per complete clip, raw `predict` at 0.10 then score filtering, same five COCO target classes, no tracker. Counts are proposals of unknown precision. In the table each cell gives frames with a target at 0.55 / 0.30 / 0.10, then median call time.

| Clip | 640 | 960 | 1280 |
|---|---|---|---|
| Jogja | 20 / 20 / 20 · 36.6 ms | 20 / 20 / 20 · 78.7 ms | 20 / 20 / 20 · 129.8 ms |
| Seoul | 0 / 17 / 20 · 56.7 ms | 2 / 18 / 20 · 69.4 ms | 8 / 20 / 20 · 127.9 ms |
| Caltrans | 0 / 0 / 8 · 35.8 ms | 0 / 0 / 6 · 65.4 ms | 0 / 0 / 13 · 129.8 ms |

Seoul at 640 and 0.30 produced 3 person and 20 car candidates. Caltrans still had none at 0.30 even at 1280. Jogja at 0.55 produced zero motorcycle candidates across all three sizes on these samples. A blanket resolution increase has high cost and inconsistent return.

**Focused parking ablation.** [Crop probe](../../evaluation/audit/crops.json) used 40 evenly spaced Jogja frames. At 0.30 a motorcycle center fell within x=970–1110, y=285–345 in 0 full frames, 28 frames using the plaza crop (800,160)–(1200,460), and 8 with a tighter crop. At 0.55 every variant had 0/40. This tests proposal availability. It does not establish vehicle identity.

[Parking-only experiment](../../evaluation/audit/trial.py) · [Event boxes and scores](../../evaluation/audit/trial.json). Five independent 450-frame passes at approximately 10 Hz on the 1280×720 source, PyTorch nano, ByteTrack, current parking polygon and unmodified parking rule. An isolated detector adapter returned only vehicles, translated crop boxes to original coordinates and varied detector input floor and downstream score floor. The other two tasks were disabled. No project thresholds changed.

| Field of view | Pre/post confidence | Motorcycle observations in target window | Parking events by frame and class | Median detector + tracker |
|---|---|---:|---|---:|
| Full | .55 / .55 | 0 | 427 car | 35.7 ms |
| Full | .10 / .30 | 0 | 125 truck, 380 car | 38.3 ms |
| Plaza | .55 / .55 | 5 | 125 car | 42.4 ms |
| Plaza | .10 / .30 | 269 | 125 car, 425 car, 495 and 1079 motorcycle | 43.8 ms |
| Plaza | .10 / .25 | 308 | Same four frames and classes | 43.6 ms |

The .30 crop result includes twelve motorcycle IDs in the window. Visual review of frames 495 and 1079 shows a clustered row. The two alert boxes span x=987–1115 and 978–1146, with centers near (1051,307) and (1062,307). Both cover multiple scooters. Frame 125 at 5.0 s shows an upper car, before the labeled car's 6.2 s start. The current scorer could credit that early box to the later car because it is within tolerance and a broad region. This makes any claim of recovered individual violations premature. The trial supports ROI-assisted detection, a better matcher and a site review of the top boundary. Do not deploy these thresholds from this clip.

**Camera binding.** [Comparison](../../evaluation/audit/compare.json). Both 450-frame passes used a 960×540 resize and source-time sampling near 10 Hz. The registered `cam_id_jogja_margo` context returned `configured=false` and zero events. A diagnostic projection of the default geometry by 0.75 on each axis produced events at 105, 425, 784 and 1027. This comparison uses OpenCV area interpolation and sequential processing. FFmpeg and live scheduling may differ. Projecting a known matching view for a test gives no basis to reuse it on another camera.

**Wall load.** [Worker results](../../evaluation/audit/wall.json). Four seconds settling, then 15 seconds per stage. Both sources have 12 FPS file caps and no saved zones. AI Hz counts completed calls, display Hz counts frame sequence increments. Counts can differ at window boundaries.

| Stage | Published / analyzed | Display / AI Hz | Mean AI ms | Process CPU / end RSS |
|---|---:|---:|---:|---|
| Margo alone | 155 / 154 | 10.33 / 10.27 | 77.2 | 65.0% / 538 MiB |
| Margo with second file | 158 / 96 | 10.53 / 6.40 | 155.4 | 86.1% / 716 MiB combined |
| Pasar Beas with Margo | 153 / 106 | 10.20 / 7.07 | 140.9 | Same combined process |

The file timestamps advanced about 6.1–6.2 source seconds during each 15 wall seconds. These files play slowly under the current pacing. Camera-manager throughput is distinct from live coverage. Last-viewer departure switched both modes to off. See section 7 for the separate outage test.

**Backend check.** [Comparison script](../../evaluation/audit/compare.py), first 35 Jogja frames, serial calls to both `track` methods, warm timing over final 30. PyTorch CPU first 203 ms, warm median/p95 **66.9/74.7 ms**. Existing OpenVINO 2026.5.0 IRs with `intel:cpu` first 995 ms, warm **107.2/181.0 ms**. Aggregate COCO returns were 112 vs 115 across all classes and 35 frames. Waste counts were zero for both. Shapes, padding and numeric output may differ. This tests the wrappers as used, without proving a general backend ranking or matching DP:1564–1567's earlier timings.

## 7. Confirmed defects and root causes

### 7.1 Counterexamples

[Probe inputs](../../evaluation/audit/probes.py) and [recorded results](../../evaluation/audit/probes.json). Each controlled scene gets clean track dictionaries and a 640×320 frame. Unless noted, detections arrive at 10 Hz. Assertions in the existing suite cover positive transitions and simple negatives. These probes test different boundaries, using no model uncertainty.

| Finding | Reproduced behavior | Explanation and source |
|---|---|---|
| R1 · Verification after exit | Person inside at 0, .1, .2 s then clearly outside until 2.4 s triggered at 1.2 s. Car inside through 3.2 s then outside triggered at 5 s. | DP:1446–1488 retains timers during grace and evaluates the transition without requiring `inside`. The event can even use a current outside box. |
| R2 · Missing time credited | Person seen at 0, .1 and 1.8 s triggered at 1.8. With no processing between .1 and 70 s both person and vehicle triggered on their third observation at 70. | DP:1406–1415,1466–1473,1492–1517,2414–2417 updates last seen before expiry and checks unseen tracks after processing. No coverage or maximum observation gap requirement. |
| R3 · Legitimate simultaneous alerts lost | Two people separated by 390 px stayed 9 s. Both entries became verified but only ID 1 was saved. Two distant waste tracks also both verified while only one was recorded. | DP:1345–1348,1481–1488,2221–2246,2291–2319 applies a camera/category 5 s cooldown after consuming a one-frame transition. There is no retry. |
| R4 · Slow drift and short stops | A vehicle moving 1 px per tick traveled 50 px by its alert at 5 s. A 6 s stop fired at 5. A 6 px/tick control did not. An ID change at a stationary location produced just one alert, as desired. | DP:1424–1445 sees a 4.5 px recent radius under an 8 px floor. The local window advances with the vehicle. Actual displacement over the full dwell, queue motion and permission are absent. |
| R5 · Invalid disposal attribution | One stationary item, five successive person IDs for one observation each, then no people, alerted at 2.5 s. An item moving 5 px/tick also alerted at 2.5 s. A carried object did not create a waste alert. | DP:1281–1348 aggregates association across identities and treats missing detections as separation. Step distance can remain small during sustained movement. |
| R6 · Both missed and stale disposal | An item first seen after departure yielded no alert. After five near and five away observations, an item absent from 1.0 to 39.9 s verified on reappearance at 40.0 s with the same ID. | DP:1268–1276,1311–1346,2414–2417 never establishes continuous post-release visibility. This probe forces same-ID return. ByteTrack recovery over that gap was not tested. |
| R7 · False evidence success | Mock `imwrite=False` returned a filename with no file. Injected history I/O failure returned an event in memory but absent from disk. | DP:1899–1911 ignores the Boolean result. DP:851–866 mutates memory before persistence, catches failure and returns success. DP:1944–1976 publishes without a durable acknowledgement. |
| R8 · Risk changes with sampling | Identical confidence .8, context 1 and five seconds produced 78 at 15 observations and 100 at 60. | DP:934–942 adds 45×confidence, 0.5 per observation capped at 60 observations, and 35×context, capped at 100. DP:967–989 uses annotated crop sharpness. Neither measure is calibrated event probability. |
| R9 · Reconnect state stalls | A mocked capture failed mid-stream, then its first reopen failed. Five reads left `RECONNECTING` at 1/3 with one open attempt. No external connection. | [Fault injection](../../evaluation/audit/wall.py), VS:377–378,524–535,603–609,642–688. Failed reopen leaves a closed handle. The next read returns early. CM:776–790 immediately continues on RECONNECTING. A busy loop is possible. |

### 7.2 Additional implementation and operational risks

- **Coverage and ownership.** DP:186–189 calls CM:1197–1205 on logout. When the viewer map empties it stops all non-off pipelines, unlike the preview-only hidden/reaper path. The last-viewer callback ended both tested AI files. A service must distinguish viewer leases from commissioned monitoring. The direct generator is a separate monitoring path and `_reset_tracking_state` (DP:1638–1652) clears dictionaries without resetting model predictors. CM:439–452 likewise clears application state. Model reuse across loops, cached overlays on newer frames and in-flight state resets deserve explicit discontinuity tests.
- **Zone integrity.** DP:475–495,3259–3303 checks point count and casts numbers. It does not fully validate distinct vertices, self-intersection, area, reference bounds or scene identity. Seoul contains a repeated first vertex. A moved PTZ camera or a changed crop can invalidate even normalized coordinates. CM:1367–1406 edits/deletes source registrations separately from zones. Verify calibration on source replacement. Screen coordinates alone cannot establish where a vehicle touches the road.
- **Event consistency.** [Inventory](../../evaluation/audit/inventory.txt) found 135 unique JSON IDs (78 trespass, 57 parking), all 135 evidence paths present, 240 total JPEGs (127/60/53 trespass/parking/waste), 105 unreferenced by current JSON, 241 text lines and 19 auth log lines. A separate count found 103 JSON camera IDs null and 32 Teteg. Legacy formats or log rotation could explain mismatches. These are not adjudicated false alarms. Preserve them until retention review. `save_history` rewrites the complete array per event. List scans and single-process locks limit multiworker safety. `active_event` and `/api/latest-event` expose a single latest incident across cameras.
- **Credentials and dependencies.** CM:73–149 validates public stream URLs, normally blocks private destinations and removes embedded username/password. Query parameters can survive. VS:603–609 prints a failed URI. Authenticated private RTSP needs a managed connector, redacted logs and allowlisted egress. Keep raw credentials outside browser settings. `requirements.txt` lacks explicit OpenVINO, FFmpeg and LAP pins. LAP 0.5.14 is installed and `trackers/utils/matching.py:14` checks for ≥0.5.12. `legacy/requirements_claude.txt` also omits psutil. Avoid automatic runtime installation. The available FFmpeg tools were found locally.
- **Evaluation defects.** DP emits `garbage` while `evaluation/baseline/evaluate.py:325–330,345–395` compares literal categories including `littering`. A waste event could be dropped from that category's totals. The scorer accepts missing geometry (`293–303`), handles uncertain overlaps as FP even though excluded from GT, and lacks required target class/identity checks. The current zero-waste data masks this mismatch. Mixed runs share snapshot folders and old images. Results must be versioned by run.
- **Timing and capacity.** The wall stores one pending AI frame without recording overwritten sequence numbers. `actual_fps` is the display rate. DP:2164–2175 can reduce waste sampling as load rises. The UI can claim a live stream while inference fails (CM:704–719,892–902). A displayed box can belong to an older frame. The file index advances on AI-mode reads and may differ from actual media position after preview or looping. Reconnect count is reset on success, so capture lifetime outage metrics separately.

### 7.3 Attribution of poor performance

| Layer | Evidence | What remains uncertain and how to resolve it |
|---|---|---|
| Detector and preprocessing | Small scooters missing, no accepted night boxes, crop/threshold response | Test paired frames stratified by target pixel height, visibility and lighting. Compare native crops, resize and candidate scores with fixed labels. |
| Dataset and annotation | Mixed-format rejection, 7 tiny training targets by the area proxy below, zero small-area test examples, no disposal positives | Measure scale and negative prevalence on the intended streams. Identify missing classes and labeling ambiguity before fine-tuning. |
| Association and decisions | Low-score tracking band starved, R1–R6 reproducible without neural inference | Replay hand-labeled tracks through the rules, then swap in predictions. Attribute each first failure to proposal, class, association, geometry, timer or suppression. |
| Site policy and geometry | Unconfigured Margo, boundary sensitivity, two incompatible trespass definitions | Obtain zone owner sign-off, reference landmarks and independent policy labels. Resolve posted restrictions, permitted stops and access windows. |
| Infrastructure | R7–R9, viewer stop and measured AI/display gap | Run long-duration outage and storage tests. Separate source quality, scheduling, compute, evidence, API and browser latency. |

Motion blur, headlight bloom, rain, shadow, compression, crowding, viewpoint, small pixel footprint and occlusion are plausible contributors. No controlled experiment here assigns a percentage of failures to any one of them. I compared the installed detector under different thresholds, crops and backends. Alternative learned detectors remain research candidates.

## 8. Model and technology research

The linked primary sources report results on different tasks, splits, thresholds and hardware. They are screening evidence. Only section 6 contains CivicGuard measurements. Availability means the publisher lists a checkpoint or implementation. No third-party checkpoint was downloaded or executed. License labels are a first pass. Verify exact code, weights, data, redistribution and service obligations before use.

### 8.1 Detectors and tracking

All Ultralytics models and integrations below require review of the publisher's [AGPL-3.0 and Enterprise terms](https://www.ultralytics.com/license). A separate upstream tracker license does not change that integration's terms. For the current [YOLO26 tables](https://docs.ultralytics.com/models/yolo26/), CPU figures are warm single images on 8 EPYC 9655 cores using ONNX Runtime FP32. GPU figures use RTX PRO 6000 TensorRT FP16. They exclude preprocessing and external postprocessing. Expect different figures on this laptop.

| Exact option and weights | Published signal | CivicGuard decision, cost and integration |
|---|---|---|
| [YOLOv8n](https://docs.ultralytics.com/models/yolov8/) `models/detectors/yolov8n.pt` and local `best.pt` | Local evidence in section 6 | Keep both as controls. Lowest effort, known CPU cost, weak night and tiny-object results. Retrain waste only on corrected, site-representative data. |
| [YOLO26n and YOLO26s](https://docs.ultralytics.com/models/yolo26/) `yolo26n.pt`, `yolo26s.pt` | COCO 640 AP50–95 40.9/48.6, end-to-end heads 40.1/47.8. Table CPU 5.49/15.83 ms, GPU 0.447/0.592 ms. | First general challenger is nano. Small only on ROI or if capacity permits. Low API effort, retest tracking, output head and NMS behavior. Fine-tune after a frozen comparison. CPU candidate vs GPU-preferred small. |
| [YOLO11n](https://docs.ultralytics.com/models/yolo11/) `yolo11n.pt` | COCO 640 AP 39.5, published CPU 8.66 ms | Secondary compatibility control if YOLO26 export is problematic. No reason to introduce another permanent detector. Same API and license family. |
| [IISc UVH-26 MV YOLOv11-S](https://huggingface.co/iisc-aim/UVH-26) `UVH-26-MV-YOLOv11-S.pt` and `UVH-26-MV-RT-DETRv2-S.pth` | [UVH v1 paper, Table 5](https://arxiv.org/html/2511.02563v1) reports three common vehicle classes only. YOLO11S mAP50–95 .4293 vs .3055 COCO weights. Paper's RT-DETR-S .6441 vs .3299. No local FPS. | **Highest relevance for Indian vehicles.** Test YOLO11-S first in parking ROI. Map names to policy groups and retain the person model. RT-DETRv2-S needs its own configs, transforms and tracker adapter. Medium/high work. Prefer GPU for sustained use. Apache-2.0 model card with explicit underlying YOLO caveat. No evidence here of scooter event recall. |
| [RT-DETR-R18](https://github.com/lyuwenyu/RT-DETR) COCO checkpoint | COCO AP 46.5 at 640, 217 FPS T4 TensorRT FP16, 20M parameters | Apache-2.0 repository. GPU alternative to YOLO. More integration work for boxes, preprocessing, scores and export. Prefer domain weights first. Fine-tune on local traffic if justified. |
| [D-FINE-N](https://github.com/Peterande/D-FINE) COCO nano checkpoint | 42.8 COCO AP, 4M parameters, 2.12 ms batch 1 on T4 TensorRT FP16 | Apache-2.0 repository. Efficient GPU challenger when a separate stack is acceptable. Medium/high integration. No direct evidence on these views. Defer until an export and task-specific comparison are affordable. |
| [SAHI v0.15.0](https://github.com/obss/sahi/releases) or fixed OpenCV crops | MIT slicing library, no weights. [Paper](https://arxiv.org/abs/2202.06934) reports AP improvements with aerial baselines. | Use one padded original-resolution crop first, with coordinate reversal and duplicate fusion before tracking. Low/medium effort. No required retraining. Each extra tile costs inference and can clip context. Dense tiling is too expensive by default. |
| [ByteTrack](https://github.com/FoundationVision/ByteTrack), ECCV 2022, installed `bytetrack.yaml` | MOT17 test 77.3 IDF1, 63.1 HOTA, 29.6 FPS on V100 with its detector | Keep first. Upstream MIT. No additional weights for association. Low CPU overhead relative to detection. Separate detector admission from track initiation and event acceptance. |
| [BoT-SORT and BoT-SORT-ReID](https://github.com/NirAharon/BoT-SORT), installed `botsort.yaml` | MOT17 IDF1 79.5/80.2, HOTA 64.6/65.0. No comparable CPU timing. | Upstream MIT. [Ultralytics integration](https://docs.ultralytics.com/modes/track/) defaults to no ReID locally. Medium cost. Test without appearance first. Optional appearance weights require separate review. Use only short-lived per-camera association if it materially reduces confirmed fragmentation. No cross-camera identity system is required. |

### 8.2 Selective models for context and behavior

| Option and availability | External benchmark or constraint | Use, cost and decision |
|---|---|---|
| [YOLO26n-pose](https://docs.ultralytics.com/models/yolo26/) `yolo26n-pose.pt` | COCO pose AP 56.9, published CPU 7.16 ms at 640 | Low/medium integration. Run on clear person crops to test wrist motion, never gate on a missing wrist. No initial tuning. Model pose correctness separately from item release. Ultralytics terms. |
| [YOLO26n-seg and YOLO26n-sem](https://docs.ultralytics.com/models/yolo26/) `yolo26n-seg.pt`, `yolo26n-sem.pt` | Instance mask AP 34.3 at 640, CPU 8.92 ms. Semantic Cityscapes mIoU 78.3 at 1024×2048, CPU 52.33 ms. | Use instance footprints on ambiguous edge cases or semantic masks as zone-editor suggestions. Medium work. Human calibration is still required. Local masks needed for special objects. Avoid continuous semantic inference. Ultralytics terms. |
| [YOLOE-26s](https://docs.ultralytics.com/models/yoloe/) `yoloe-26s-seg.pt` | Text and example-box prompts, docs place it above 30 mAP on LVIS minival. No verified site speed. | Medium effort, offline open-vocabulary and example-guided label proposals. A small reviewed support set can seed few-shot adaptation. Generic visual prompt IDs need mapping. No automatic alerts. Ultralytics terms. |
| [Grounding DINO Tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny), Swin-T | [Official model zoo](https://github.com/IDEA-Research/GroundingDINO) reports 48.4 zero-shot COCO AP for GroundingDINO-T. Apache-2.0 card. | Text prompts for bags, sacks, cartons and bins. GPU-preferred offline labeling. Medium integration via Transformers. No initial fine-tuning. Prompt and scene sensitivity make unreviewed labels risky. |
| [SAM 2.1 Hiera Tiny](https://huggingface.co/facebook/sam2.1-hiera-tiny) | [Meta checkpoints](https://github.com/facebookresearch/sam2) report SA-V J&F 76.5 and 91.2 FPS on compiled A100, Apache-2.0. | GPU-preferred, medium/high integration. Propagate corrected masks through clips to reduce annotation work. Check drift after occlusion. Needs prompts and says nothing about permission. |
| [ResNet-18 + bidirectional GRU, Putzu et al., WACV 2026 workshop](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Putzu_A_Lightweight_Temporal_Detection_Framework_for_Illegal_Waste_Dumping_in_WACVW_2026_paper.pdf) | Validation window F1 .65, private test F1 .34 (P .39, R .30). No verified ready-to-use head or site speed. | Best low-cost **experiment** for dumping. Start from torchvision ImageNet features. Train a local temporal head. Cache features and use completed clips, since bidirectionality uses future context. Medium effort. Check backbone terms separately. |
| [Torchvision R3D-18 KINETICS400_V1](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.video.r3d_18.html) | 63.2% Kinetics-400 top-1, 40.70 GFLOPs per published setup. [BSD-3-Clause code](https://github.com/pytorch/vision/blob/main/LICENSE). | Candidate clips only. GPU preferred, medium effort and a new classification head. Check pretrained weight and source dataset permissions. Compare against the cheaper GRU. |
| [VideoMAE Base fine-tuned on Kinetics](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics) | [Model zoo](https://github.com/MCG-NJU/VideoMAE/blob/main/MODEL_ZOO.md) has multi-view ViT-B results around 81% top-1 on Kinetics. HF card CC BY-NC 4.0. | Research comparison only under those terms. GPU, 16-frame clips, high cost and local fine-tuning. No assumption of production rights or transfer to short throws. |
| [GEN-VLKT-S R50](https://github.com/yueliao/gen-vlkt), HICO checkpoint | HICO-DET default full mAP 33.75. Deployment rights and comparable latency unverified. | Research reference for person–object pairing. High effort and GPU cost. Static interaction predictions alone cannot establish temporal release. Prefer track geometry plus a local action head. |
| [VadCLIP](https://github.com/nwpu-zxr/VadCLIP), UCF-Crime/XD-Violence features and checkpoints | [Paper](https://arxiv.org/abs/2308.11681) reports 88.02% AUC on UCF-Crime. Apache-2.0 repo, separate feature/data terms. | High integration, GPU feature extraction and site calibration. Consider offline anomaly mining only. Rare normal behavior can score highly. |
| [Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) | Apache-2.0 card, video input. No verified CivicGuard event benchmark or comparable latency. | Optional local second opinion on redacted clips. GPU memory varies with frame count and visual tokens. High latency and hallucination risk. No fine-tuning initially. Require evidence timestamps, allow unknown, keep off the alert path. |

## 9. Comparative decision

| Investment | Local evidence | Relative effort / recurring cost | Decision rule |
|---|---|---|---|
| Repair state transitions and camera binding | R1–R6 and paired calibration test | Low–medium / negligible | Required before model selection. Pass every controlled counterexample. |
| Tune the existing tracker and targeted ROI | Motorcycle-window response but merged boxes | Medium / one extra crop per scheduled tick | Keep only if event recall improves at fixed false alarms/hour and duplicates stay within budget. |
| Indian vehicle weights | Exact domain relevance, no local model run | Medium / extra detector or replacement vehicle stage | Compare per-class AP and event outcomes for two-/three-wheelers, trucks and queues. Keep general person coverage. |
| Larger general model | Night score and scale sensitivity only | Medium / potentially high | Test nano then small. Promote only if site-disjoint gains justify latency and heat. |
| Action recognition | No real labeled positives locally | High / bounded by proposal rate | Collect clips first. Compare rules, GRU and a stronger video model at equal proposal recall. |
| Full-time segmentation, anomaly or VLM | No measured need for continuous use | High / high | Defer. Use offline annotation and selective review where they reduce measured work. |

Freeze footage, calibration, site policy and matching. Start with current code, then test timing and ownership fixes, lower-score association, targeted crops, one detector substitution and candidate verification in sequence. Save paired per-camera errors and 95% camera-day bootstrap intervals. Use ground-truth tracks as a rule-only ceiling and hand-corrected boxes with predicted IDs as a tracking diagnostic. Change one variable per run. Select the least expensive configuration meeting section 16.

## 10. Recommended event logic

The following designs are proposals for review. Preserve preview, account management, camera registry, dashboard, polygon editor and the DP function boundary while extracting testable rules behind it.

### 10.1 Common state and time

Pass a record with source ID, stream generation, sequence number, capture UTC, monotonic receive time, presentation timestamp (PTS), dimensions, calibration version and image. Use PTS for files, with validated nominal FPS only as fallback. For live timing use source PTS with discontinuity checks or monotonic ingest time, never inference completion. Measure source age separately. On seek, loop, source replacement, outage, camera movement or calibration change, finish the old generation, reject late outputs and reset both tracker internals and rule state. Require fresh observations before resuming.

Separate raw track, physical visit, review event and notification. A stable visit can survive a short ID split. Grace preserves identity while visibility is uncertain. Only two consecutive qualified observations separated by a bounded interval can contribute that interval. A clear observed exit cancels unverified dwell. A short occlusion pauses it. A detector miss cannot prove either an exit or an object release.

```python
# Proposed logic for a per-visit update, simplified
if obs.generation != visit.generation or obs.t <= visit.last_t:
    return discard_stale_observation()
dt = obs.t - visit.last_t
if dt > rule.max_gap or obs.scene_changed:
    return restart_candidate_from(obs)
if obs.confirmed_exit:
    return close_visit_and_reset(obs)
eligible = obs.visible and obs.inside and obs.policy_active and obs.task_ok
if eligible and visit.previous_eligible:
    visit.support_seconds += dt
visit.last_t, visit.previous_eligible = obs.t, eligible
if eligible and visit.support_seconds >= rule.duration and coverage_ok(visit):
    key = (obs.camera, obs.generation, obs.zone_version, rule.id, visit.id)
    return record_candidate_once(key, visit, obs)  # durable insert or retry
```

Use an expiry sweep even when no frames arrive. Do not return a candidate on ambiguous geometry. Maintain a one-to-one assignment between unmatched observations and recent visits by compatible class, predicted ground position, size, elapsed time and motion. Prefer continuing IDs. Never merge two simultaneously observed tracks just because boxes overlap. Rearm after confirmed departure and a site-specific clear interval. A unique event key enforces idempotence. Rate-limit **notifications** only after durable per-visit recording.

### 10.2 Restricted zones

1. Bind a reviewed reference frame to each source, image aspect, crop and scene version. Validate normalized point range, distinct vertices, simple polygons, minimum area, excluded regions and line orientation. Supply a replay preview at the real analysis resolution. Warn when the scene drifts. Disable affected rules until recalibration.
2. Distinguish “presence at startup,” “entry from outside,” “wrong-way crossing,” “exit” and “re-entry.” A directional rule requires a trajectory segment crossing the finite line in the configured sense. Maintain signed-distance hysteresis scaled by uncertainty in the ground plane. Smooth footpoints with a short median. Use ankle keypoints only when confident. On slopes use separate local calibrations.
3. Support zone-specific classes, time zone, days, active periods and documented authorized exceptions. Treat permission as unknown without a trusted independent signal. For person-only areas explicitly decide treatment of riders and workers. Avoid identity inference.
4. Compare 0.5, 1.0, 1.2 and 2 s of supported presence for ordinary zones. A high-priority line crossing may open a provisional review earlier. Sweep short grace and minimum visible fraction. Test boundary jitter, people passing in opposite directions, tight pairs, brief exits, startup, long outages and actual re-entry.

**Judgment.** Fix state and coverage first. Three of four person-labeled targets matched once in the illuminated night scene in Jogja, while clean boxes still reproduced false and lost alerts. If proposal recall remains low on new cameras, test the general nano challenger and then local fine-tuning. The two night stress clips require camera qualification before target promises.

### 10.3 No-parking

1. Define curb or bay polygons, lane corridors, signal approaches, pickup/loading exceptions and exclusion masks. Obtain approved site duration and hours. Distinguish presence, stationary stop, parked candidate, review, departure. A zero-stop restriction is a separate rule with separate approval.
2. Survey at least four well-spread non-collinear ground correspondences for each approximately planar surface. Fit a homography and check error at independent points near and far. Use bottom-center with uncertainty, lower-mask contacts or wheel contacts. Avoid mapping the roof. If calibration is poor, work within a small bay using local pixel scale and mark borderline cases uncertain.
3. Estimate median speed and displacement from an anchored footprint over the entire stop plus a short rolling window. An exploratory grid might test speed <0.2–0.5 m/s and excursion <0.5–1.5 m with a separate higher motion threshold to resume. Choose thresholds above measured localization noise. Do not infer physical units from raw pixels. A queue veto looks for nearby vehicles stopping and advancing together in the traffic lane. Suspend the timer during traffic controls, obstruction or ambiguous loading.
4. Evaluate 30, 60 and 120 s **only as engineering scenarios** until the site supplies the policy. Require high supported coverage and current stationary contact. Preserve bay occupancy over brief occlusions without inventing unseen dwell. Resolve identity changes by geometry and motion. Do not merge adjacent scooters or a replacement vehicle. Store initial stop, intermediate proof, threshold crossing and departure.
5. Run the vehicle ROI on native frames upstream of preview scaling. Compare a padded wide crop and the existing full pass. Transform boxes back, reconcile duplicates, then track once per camera and class group. Include auto-rickshaws, scooters, buses, vans, trucks and permitted vehicles. The 45 s regression clip cannot prove a 60 s rule. Relabel eligibility at the end of required stationary support.

### 10.4 Litter, abandonment and dumping

Separate **static waste present**, **new unattended object**, **observed release**, **throw**, **bulk unloading** and **authorized disposal**. Route static waste to a sanitation review if desired. Attribution requires visible supporting evidence.

| Stage | Positive evidence | Counterevidence or abstention |
|---|---|---|
| Proposal | Person or vehicle near disposal surface, local foreground change, newly visible item, or release-like motion | Camera pan, scene cut, lighting transition. Always keep a low-rate scene-change path to catch tiny or late-visible objects. |
| Association | Same actor and object move together, consistent hand or vehicle opening proximity normalized by person/vehicle size | Passing crowd, pre-existing bag, object attached to another actor, changing nearest ID |
| Release | Wrist–object divergence, plausible short trajectory, item leaves actor region, or visible unloading sequence | Simple arm swing, carrying, handing to another person, temporary occlusion. Pose reliability falls on small people. |
| Verification | Compare aligned pre-event background to the settled surface after the actor clears. Check object rest against a fixed anchor, repeated visibility and departure. | Pickup, cleanup, bin placement, permitted collection, return to retrieve, shadows and reflections. A missing actor alone is inconclusive. |
| Decision | Visible release plus a new persistent outside-bin item supports a disposal review. A new persistent item without visible release supports an unattributed change. | If association or trajectory is unresolvable, mark uncertain and queue review only when useful. |

Keep a compressed 5–10 s pre-event buffer and 10–30 s post-event evidence for this task. During a candidate use the highest useful native cadence for short motions. Compare 3, 5 and 10 s of confirmed settled-object persistence plus a longer return window where permitted. Use motion-compensated background differences or masks with shadow rejection and frozen updates under a candidate. A thrown item may leave the frame or be subpixel. Explicitly classify unobservable cases. A vehicle throw needs a source track, a visible departure from that region and a consistent landing area. Do not assign it to a nearby pedestrian or infer an occupant.

**Why hybrid.** The current nearest-person logic can be fooled with perfect boxes. A lightweight temporal classifier on actor + item + surrounding clips can reject look-alikes. Scene persistence can reject a convincing gesture with no new item. Evaluate both jointly and independently. A classifier invoked only on current garbage tracks will inherit every missed proposal. Track trigger recall with random untriggered windows and an independent scene-change proposal. Keep a rule-only baseline and disable consequential disposal alerts until a blind test demonstrates utility.

### 10.5 Proposed configuration example

This is a design sketch for a future schema. The present app will not read it. The example is disabled until calibration and policy approval.

```yaml
camera_id: site_a_gate_01
enabled: false
timezone: Asia/Kolkata
calibration_version: pending
reference_size: [1920, 1080]
analysis_hz: 8
max_observation_gap_s: 0.5
minimum_visible_fraction: 0.8
tracker:
  detector_floor: 0.10
  high: 0.30
  new_track: 0.45
  low: 0.10
zones:
  - id: gate
    geometry_ref: pending_review
    rule: entry
    classes: [person]
    require_prior_outside: true
    supported_seconds: 1.2
    hours: null
  - id: curb
    geometry_ref: pending_review
    rule: stationary_occupancy
    policy_duration_s: null
    require_queue_check: true
disposal:
  mode: shadow
  pre_s: 8
  post_s: 20
```

Null policy data must keep the relevant rule disabled. These confidence values are sweep seeds. Low-score observations may repair association without independently starting a visit, counting toward high-quality proof or triggering an alert.

## 11. Dataset and model training strategy

### 11.1 What exists and what must be repaired

The local Roboflow export declares CC BY 4.0, project `akash-my5s0/litter-vw3ru-h7yrt` v1. Its README describes 1,282 images and no export augmentation. That does not describe training-time augmentation. [Inventory script](../../evaluation/audit/inventory.py) checked image integrity, matching stems, row shapes, classes, area, coordinates, hashes and repeated rows. Geometry screening used 0.0001 boundary tolerance. It cannot judge semantic correctness.

| Original split | Images / label files | Box rows / polygon rows | Mixed files | Empty files | Boxes or polygon envelopes below 0.25% of image area |
|---|---:|---:|---:|---:|---:|
| Train | 899 / 899 | 1,281 / 270 | 4 | 0 | 7 / 1,551 |
| Valid | 257 / 257 | 355 / 81 | 1 | 1 | 2 / 436 |
| Test | 126 / 126 | 157 / 38 | 0 | 2 | 0 / 195 |

- No unmatched stems, invalid rows under the basic geometry check or exact repeated annotation lines. **The installed loader rejects every mixed file** at `ultralytics/data/utils.py:464–468`. The five files list 52 train and 13 validation instances. This was reproduced on temporary image copies with `verify_image_label`. See the exact files under `mixed` in [probes.json](../../evaluation/audit/probes.json). It does not establish what the older training environment actually consumed.
- Convert polygon envelopes to clipped center/width/height detection boxes in a **new version** of every split, preserving polygon originals. Use the pattern in `scripts/labels/convert_test_labels.py:12–46`, apply edge tolerance only to numerical drift, and manually review large outliers. Require a clean loader pass, class map and visual overlay audit before training. Report examples rejected by the actual loader and check stale caches.
- No identical SHA-256 images across original splits. Two train/valid and five train/test pre-`.rf.` stem collisions had different dimensions in [the crop audit](../../evaluation/audit/crops.json). Check visual near-duplicates and capture groups before concluding independence. All three test image directories contain the same 126 image hashes. `datasets/test_detection` has the converted boxes. The evaluation YAMLs use absolute local paths and alias train, val and test to `images`. Never train or select checkpoints on those YAMLs.
- Area below 0.25% is an audit proxy equivalent to a 32×32 square within 640², before aspect and padding effects. Almost no such training targets and none in test means the primary fixed-camera failure mode is barely represented. Zero empty train files also suggests a shortage of clean negative frames. Manually check masks worn on faces, wood, lifesavers, carried bottles, confusing pavement and visually ambiguous labels before consolidating classes.

### 11.2 External sources worth testing

| Source | Useful content | Limit and use conditions |
|---|---|---|
| [IISc UVH-26 v1](https://huggingface.co/datasets/iisc-aim/UVH-26), [release paper](https://arxiv.org/abs/2511.02563), [weights](https://huggingface.co/iisc-aim/UVH-26/tree/main/weights), [class file](https://huggingface.co/iisc-aim/UVH-26/blob/main/uvh_classes.txt) | 26,646 Bengaluru CCTV frames, about 2,800 cameras, 14 categories including two-/three-wheelers. First choice for vehicle adaptation. | Dataset CC BY 4.0. Verify box conventions, including rider plus vehicle, category IDs and source splits. No parking time, policy or person-only ground truth. |
| [MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping) | 500 surveillance videos, 250 positive and 250 negative, 400 training and 100 public test. Static/dynamic dumping, onset and difficult normal activities. | Best public behavior starting point. Weak onset labels, limited dense interaction detail. Verify access and use rights, particularly commercial and redistribution rights. Do not substitute bulk dumping for small hand throws. |
| [TACO paper](https://arxiv.org/abs/2003.06975) and [toolkit](https://github.com/pedropro/TACO) | Contextual litter masks and clutter. Seed pretraining and taxonomy alignment. | Static imagery. Review image-level licensing and attribution separately from the MIT toolkit. |
| [Roboflow Universe TACO export](https://universe.roboflow.com/mc886/taco-trash-detection-vlvbx) | Page lists CC BY 4.0. Convenient detector export for comparison. | Check provenance, version and original rights. Assume possible overlap with TACO. Never pool an export and its original into different splits. |
| [MOT17](https://motchallenge.net/data/MOT17/), [VisDrone](https://github.com/VisDrone/VisDrone-Dataset) | Pedestrian identity and elevated small-object stress tests | Check each dataset's terms before acquisition or reuse. Neither certifies local event policy. Use the same detector for tracker comparisons. |
| [India Driving Dataset](https://indiadrivingdata.org/) | Supplementary Indian road objects and road context | Driving perspective is different. Use only for a measured remaining class gap with approved terms. Prefer fixed cameras for final validation. |

### 11.3 Local collection and annotation

Use approved fixed cameras with a documented purpose, owner, lawful access, notice arrangements and separate permission to retain or train. For positive disposal clips, stage consented actions on a controlled site with recoverable props. Keep scripted and naturally occurring tests separate. A publicly accessible stream alone does not establish training rights.

1. **First pilot.** Select 6–10 independent views across at least three locations. Preserve native 720p/1080p or higher, original timestamps, bit rate and frame rate. Seek 15–30 FPS for short actions where available. Retain representative 480p, night and low-bitrate views for a stress set. Collect 30–60 authorized camera-hours initially, sampled across peak crowds, local market days, dawn/dusk, glare, rain, puddles and camera vibration. Start with 100–200 eligible events per task and twice as many hard-negative clips where feasible. Use this sample to discover errors. Size launch evaluation separately.
2. **Coverage growth.** Target 3,000–8,000 diverse labeled frames initially across sites. Add up to 10,000–25,000 only where learning curves and missing strata justify it. Aim for hundreds of distinct examples per priority size/lighting group and 1,000+ instances of common traffic classes. For disposal target 300–800 distinct positives and 600–1,600 hard negatives across actors, object types, vehicle situations and sites before deep temporal fine-tuning. This funds meaningful subgroup splits and makes a cheap feature-head trial possible. Expand to independent acceptance counts in section 16. Count incidents and camera-days, never adjacent frames as independent events.
3. **Labels.** Person, rider attribute, cycle, motorcycle/scooter, auto/e-rickshaw, car, van/LCV, bus, truck, cart, relevant local exceptions. Waste categories should map to visible evidence such as bag/sack, rigid container, bottle/can, wrapper/paper, bulky debris, unidentified deposited object and receptacle. Avoid training tiny subclasses that reviewers cannot separate. Include authorized collection vehicles and workers as context. For each track label box, persistent anonymous ID, class, ground contact, visibility, occlusion, truncation and optional keypoints/mask. For parking additionally annotate bay/lane, stop, departure and traffic state.
4. **Temporal schema.** Store clip/site/source generation, rule version, zone ID, object and actor links, prior outside, crossing, occupancy, stop start, policy-eligible instant, hold/release/flight/landing, settled state, exit, retrieval, cleanup and end. Mark left/right censoring at clip boundaries, unknown permission, uncertain identity and ignore regions. Separate “visible action” from “site violation.” Annotate dense short release windows at native rate, interpolate routine tracks at 2–5 Hz with correction at turns and occlusions.
5. **Negatives.** Include ordinary sidewalk traffic, workers, legal access, adjacent lanes, traffic lights, congestion, bus stops, loading, stalled vehicles, double rows of scooters, deliveries, bags carried or passed, bin use, setting down then retrieving items, sweeping, pickups, wind-blown litter and moving shadows. Add reviewed false alarms and missed events each cycle. Sample random no-alert time to expose hidden misses.
6. **Quality and leakage.** Split by site, then camera, day and contiguous source sequence before sampling, approximately 70/15/15 by groups. Keep all crops, overlapping clips, augmented copies, synchronized neighboring views and repeated staged takes with their originals. Reserve entire locations and a later time block for blind tests. For few sites use leave-one-site-out development plus an untouched final site. Deduplicate by hash and visual similarity. Double-label at least 15–20%, adjudicate all disputes on actions and policy, report timing differences, box agreement by size and pair-link accuracy. Freeze a manifest and signed-off taxonomy before training.

### 11.4 Cost-controlled training sequence

| Run | Starting recipe after approval | Selection and stop condition |
|---|---|---|
| Frozen controls | Existing models, then UVH vehicle and YOLO26n. Sweep detector floor .10/.20/.30, track high .25/.35, new .35/.45/.55, event score and minimum coverage independently. Set low < high and retain low boxes. | Select per class and view type on validation only. Check proposal recall, false alarms/hour, duplicate rate, latency and cost. Keep test clips locked. |
| Small detector transfer | Start from the best measured pretrained nano or small. Try 640 plus selected native ROIs, then 960 only if small AP justifies it. Batch 8–16 or gradient accumulation, 40–80 epochs maximum, 3 warm-up epochs, AdamW lr 0.001, weight decay 0.0005 and cosine decay. Consider 3–5 frozen-backbone epochs on a small set. | Use normal family-specific detector losses. For v8 retain box/cls/DFL defaults first. Patience 10–15. Save best few by validation AP and compare downstream recall at the false-alarm budget. Repeat finalists across three seeds. |
| Site adaptation | Preserve generic person and vehicle capability with mixed replay. Balance by event, site, size and class. Cap repeated rare scenes. Use moderate brightness/gamma, exposure noise, JPEG/H.264 simulation, resize, blur, rain and partial occlusion from observed conditions. | Audit per-condition deltas, especially regression on old sites. Use focal/class reweighting only after sampling baselines. Avoid vertical flips, impossible perspective and geometric augmentation that breaks zones. Apply consistent transforms across time. |
| Temporal verifier | Extract frozen ResNet-18 features on a 2–6 s actor-plus-context window, 16–32 samples plus denser release snippets. Train GRU 128–256 hidden units, dropout .2, AdamW 1e−3 head, batch 8–16, 15–30 epochs, patience 5. Try weighted BCE for binary onset windows or cross-entropy for multiclass actions. | Compare against persistence alone. Label a short interval around the release. If useful unfreeze upper layers at 1e−5 to 1e−4. Test causal vs buffered bidirectional delay. Only then compare R3D/VideoMAE if rights and capacity allow. |

Track run ID, code and artifact hashes, camera split, permissions, seeds, environment, calibration version, thresholds, per-class curves, errors, timing and resource samples in versioned JSON/CSV initially. MLflow is optional. Keep footage and sensitive review notes out of external telemetry. Review failure clusters monthly or after a camera change. Add high-uncertainty examples and random controls to the next training split, preserve the original test manifest, shadow-test a candidate and retain a rollback checkpoint.

## 12. Proposed monitoring architecture

```mermaid
flowchart LR
  A[Approved source] --> B[Supervised capture and timestamping]
  B --> C[Compressed circular buffer]
  B --> D[Bounded latest-frame scheduler]
  B --> P[Preview and health]
  D --> E[Shared detector service]
  E --> F[Ordered per-camera trackers]
  F --> G[Versioned geometry and temporal rules]
  G --> H[Candidate with support and uncertainty]
  C --> I[Optional ROI, pose or clip verifier]
  H --> I
  H --> J[Decision and visit key]
  I --> J
  J --> K[Durable event and evidence jobs]
  C --> K
  K --> L[Protected evidence and indexed metadata]
  L --> M[Review UI, alerts and audit trail]
  M --> N[Reviewed labels and error analysis]
```

- **Ownership.** One capture owner and exactly one ordered tracker state per camera generation. Let Flask issue authenticated commands and read status and snapshots. Start with a single supervised worker process and a bounded local queue. Multiple web processes must not each start readers. Persist the desired service state. Keep preview viewer-driven. A durable admin stop must survive a restart.
- **Ingestion.** Support approved RTSP/HLS or files. Probe decode, timebase, keyframe spacing, orientation and actual resolution before activating rules. Prefer source timestamped packets in a compressed ring, decode once and derive lower-rate preview and AI views. Preserve full resolution for ROI and evidence when allowed. Drop stale AI work before inference, record skipped sequence numbers and invalidate coverage on excessive gaps. Preserve order for tracker updates. Never feed a new scene into a stale generation.
- **Recovery.** Model explicit connecting, live, degraded, reconnecting, blocked and offline states. A failed reopen must schedule another independent attempt. Use a monotonic deadline, interruptible exponential backoff with jitter and a cap, stop on authorization errors, and supervise initial open failures. Detect frozen or repeated frames separately from complete silence. Close and reap old FFmpeg processes before switching generation. Report wall time since last good capture and last successful AI separately.
- **Compute.** A common person/vehicle pass is the starting point. Keep at least one broad proposal path. Schedule parking crops where target size requires them. Gate waste work using approved zones, actors and independent scene change plus periodic background probes. Use a bounded priority queue for clips. Shed optional enrichment before core coverage. When batching, run stateless `predict` across sources, demultiplex in timestamp order and maintain separate tracker instances. Sharing a single persistent `track` predictor among streams would mix identities.
- **Confidence.** Store raw detector score, localization uncertainty, observed coverage, track continuity, normalized motion, dwell, actor link, rule reason and clip score separately. First use hard eligibility gates plus ordinal review priorities. After independent labels exist, fit per-task logistic or isotonic calibration on validation camera-days, report reliability bins, Brier score and expected calibration error. Select thresholds by review capacity and false alarms/hour. Keep uncertainty visible.
- **Evidence consistency.** Assign event UUID and a unique visit key in SQLite with transactions and a durable outbox on one node. Store pending → ready / failed → reviewed or expired transitions. Write raw frame/clip to a protected temporary path, verify return value, size, decode and SHA-256, then atomically rename. Complete the row and outbox together. A filesystem rename and a database commit are separate operations, so reconcile on restart and support idempotent retries. Publish ready evidence only. If evidence fails, report degraded capture and a review exception. Store an overlay derivative separately. Select images for visibility, blur and event phase using unpainted pixels.
- **Record and review.** Save source UTC, PTS, generation, policy and model versions, source dimensions, per-track box/ground history, mask or candidate evidence, entry/eligible/trigger times, supported seconds, gap counters, hashes, reviewer, decision and reason. Use cursor-based events and per-camera pagination instead of one global latest response. Compute separate counts for machine proposals, reviewed confirmations, dismissals and incomplete cases. Preserve existing routes and import legacy history with unknown fields marked explicitly.
- **Observability.** Per camera log 1-minute capture/analysis rates, age p50/p95/p99, lag, drops, freezes, reconnects, inference failures, queue saturation, active vs retained tracks, invalid zones, CPU/RSS/GPU/VRAM, evidence failures, unreviewed age, candidate/confirmed counts and reviewer overrides. Alarm on missing heartbeats, time regression, prolonged zero detections relative to a comparable busy period, scene shift, bad focus or storage pressure. A quiet camera can be legitimate. Test that “no violations,” “rule inactive” and “camera blind” display differently.

## 13. File-level change plan

These are proposed changes for approval. No patch to the application is included. Effort is relative engineering scope for one experienced engineer with access to test data. **S** is roughly 1–3 engineering days, **M** 4–10 days, **L** multiple weeks. Data access, independent review and site commissioning can dominate elapsed time. Costs below are incremental over the current CPU setup.

| Work item and evidence | Files and implementation | Benefit, cost, effort and risk | Required verification |
|---|---|---|---|
| P0.1 · Misleading confirmation and dormant rules, sections 5–7 | DP:1917–1980,2221–2249,2291–2405,2913–3057, `frontend/templates/_active_event.html:7–16`, `_violations_table.html`, `_wall.html`, `frontend/static/js/core.js:474–505`, `dashboard.js:720–822`. Show “candidate,” per-rule coverage, evidence state and review status. Separate policy flag for shadow-only disposal. | Avoid unsupported conclusions. Flask/Jinja/JS, negligible compute, S. Preserve historical labels with provenance. | Review role permissions, old records, counters and all overlay labels. An unconfigured camera displays both inactive rules. |
| P0.2 · Invalid baseline and category drift, section 6 | `evaluation/baseline/evaluate.py:31–76,96–117,237–277,293–408`. Generate run-specific output, use dataset copies, canonicalize categories, require geometry, log head configuration, class, identity and censoring. Add `tests/test_event_metrics.py`. | Reliable comparison, Python/NumPy and optional SciPy assignment, low compute, S–M. New matching will break historical comparability. | Freeze legacy results, fixtures for waste FP/FN, ambiguous target, overlapping vehicles, duplicate, missing box and unsupported latency. |
| P0.3 · Post-exit, missing-time and repeat failures R1–R3 | DP `update_zone_track`, `decay_missing_tracks`, `evict_stale_tracks`, `refresh_spatial_dedup`, `process_frame`. Extract `app/rules/visits.py`. Expire before update, guard current state, accumulate observed support, clear confidence on reset, dedup once per visit. | Fix incorrect and lost events independently of detector. Python/deque, low CPU, M. Over-strict gaps can reduce recall. | Replay [probes](../../evaluation/audit/probes.py) with expected behavior inverted for defects. Two simultaneous candidates, no outside verification, one stay after ID change, two events after genuine re-entry. |
| P0.4 · Unbound or stale zones, section 6.5 | DP:475–592,3226–3305, CM:1367–1406, `frontend/static/js/zones.js:233–289`, `config/cameras.json` and `config/zones_config.json`. Add versioned reference, per-rule validity, scene fingerprint, review and invalidation on changed source/FOV. | Correct coverage with negligible CPU, OpenCV, M. Avoid accidentally enabling legacy profiles. | Round-trip 480/960/1280/1920 same-view coordinates to within 1 px. Reject collinear, repeated, crossing or out-of-bounds polygons, wrong aspect/crop, stale revisions. |
| P0.5 · Recovery stall R9 | VS `open/read/_connect/_handle_stream_failure/_stream_reader`, CM:721–804. Implement deadline-driven retry state independent of open handle. Bound read, drain errors, supervise initial failures and clear generation on reconnect. | Restores monitoring. FFmpeg, threading, low CPU, M. Risk of reconnect storms or leaked readers. | Mock fail/fail/recover, blocked, timeout, repeated frame and stop during backoff. Verify finite retries, no tight loop, no stale frames or event spanning outage. |
| P0.6 · Non-durable evidence R7 | DP:770–866,889–915,1889–1980,2690–2734. New `app/events/store.py` and `evidence.py`. Validate JPEG, transaction, unique key, outbox and startup reconciliation. | Prevent false success, SQLite, disk I/O, M–L. Migration and partial failures need rollback. | Inject false return, full disk, permission failure, crash between rename/commit, concurrent cameras and duplicate retry. Shadow compare migrated counts and hashes. |
| P0.7 · Viewer and worker lifetime | DP:185–190,1638–1709,2469–2684,2747–2877. CM `reset_cv_state/stop/on_viewer_left/_ai_worker_loop`. Route direct sources through the same source owner, isolate preview leases and admin intent. | Sustained operation, Python worker and service supervisor, M–L. Thread shutdown races. | Zero, one and multiple viewers, logout, loop, reconnect and application restart. No double processing or undisposed workers. |
| P1.1 · ID and proposal loss | DP:1758–1882,2440–2450, new `config/trackers/` and `app/vision/detector.py`. Separate tracking/detection thresholds, explicit class mapping, float boxes, stable IDs, padded native ROIs, pre-track fusion, fallback IDs barred from proving dwell. | Recover small detections. Ultralytics/LAP/OpenCV, extra crop cost, M. More weak boxes and duplicate risk. | Paired full/ROI, score and cadence sweep. Compare track coverage, IDF1, event recall, FP/h and merged-target count. |
| P1.2 · Entry semantics | DP:1026–1074,2252–2330, `app/rules/entry.py`, zone editor. Implement directed crossings, occupancy mode, schedule, class policy and boundary uncertainty. | Explainable access review. OpenCV, zoneinfo with time-zone data on Windows, low CPU, M. Ambiguous permissions remain. | People already inside, crowd, riders, staff exception, both directions, schedule transitions and occlusion. |
| P1.3 · Parking drift R4 | DP:1417–1478,2332–2412, `app/rules/parking.py`. Store ground reference, full-stop displacement, coverage, speed, lane/queue state and configured duration. | Reject creeping traffic. NumPy/OpenCV, low CPU, M. Poor homography can bias distance. | Test near/far targets, queues, ID fragmentation, loading, long stop, vehicle replacement and class confusion. |
| P1.4 · Disposal failure R5–R6 | DP:1188–1350,2198–2250, `app/rules/disposal.py`. Track actor–item pairs, onset, prior scene, anchored rest, bounded gaps and retrieval. Save shadow proposals only. | Fewer bystander attributions. OpenCV background and ring, medium CPU/memory, M–L. Lighting changes mimic deposits. | Carry, new-after-exit, five actors, handoff, return, throwing, vehicle unload, night, occlusion and no-item controls. Require separate actor evidence. |
| P1.5 · Risk, reporting and lag R8 | DP:934–989,1991–2075,3375–3443, CM:684–719,883–909,1466–1507, `frontend/static/js/wall.js`, `charts.js`, `dashboard.js` and `frontend/templates/_telemetry.html`. Record support seconds, overlay age, event cursor, AI Hz, faults and review outcomes. | More trustworthy triage. SQLite/psutil, low CPU, M. Coalesce UI updates without dropping records. | Re-sample same case at 3/8/12 Hz. Two events between polls must both appear. Reconcile filtered history and totals. |
| P1.6 · Dataset contamination risk | `scripts/labels/convert_test_labels.py`, `scripts/labels/clip_test_label_edges.py`, `scripts/labels/validate_test_data.py`, new `tools/build_dataset.py`, versioned YAML and `training/train.py:1–11`. Use split-safe outputs, provenance, loader validation and explicit run paths. | Avoid rejected samples and misleading scores. Python/Pillow/Ultralytics, low CPU, M plus annotation. Risk of losing masks. | Verify all source hashes unchanged, all converted boxes overlay correctly, no rejected files, no reused holdout and no camera overlap. |
| P2.1 · Model improvements | `training/train.py`, `scripts/predict.py`, DP `load_yolo_model/_create_isolated_model_pair`, `app/vision/`. Implement checkpoint manifest and detector adapter. Evaluate UVH and YOLO26 before local transfer. | Improve site recall if justified. Training GPU optional, cost measured per branch, M–L. License and class-map risks. | Blind paired comparison, per-class and small-target AP, event gates, clean-machine load, rollback. |
| P2.2 · Temporal verification | New `app/vision/clip_verifier.py` and `app/events/clip_buffer.py`, DP `create_verified_event`. Asynchronous candidate queue, pre/post evidence and reviewed temporal classifier. | Add behavior evidence. PyTorch/torchvision and FFmpeg or PyAV, bounded GPU and storage costs, L. Candidate bias and delayed results. | Ablate rule-only, scene change, GRU and optional pose. Check proposal misses using continuous labels. |
| P2.3 · Runtime and installation | `requirements.txt`, DP:1559–1604, CM:580–720, VS:66–123. Pin CPU/tracking dependencies and optional accelerator profiles. Warm up actual frames and test fallback. Add admission control. | Predictable deployment and throughput, medium effort and hardware-dependent cost. Quantization drift and oversubscription. | Offline reinstall, first-forward failure, throughput at increasing stream counts, export parity, memory soak and recovery. |
| P3 · Commissioning and privacy | `backend/auth.py:802–875`, `create_user.py`, VS:603–609, CM:73–149, DP evidence routes, `CONSOLE.md` and service runbook. Source approval, secret store, access audit, retention job, backup and recovery process. | Reduced exposure and verifiable operations. TLS, storage, service management, L including governance. Avoid unintended deletion or disclosure. | Permission matrix, masked previews, redaction, simulated expiry and hold, restoration drill and independent site sign-off. |

## 14. Prioritized implementation roadmap

This plan covers future work after review. Run storage and rule changes against a sandbox until rollback and acceptance tests pass.

| Order | Scope | Deliverable and exit condition |
|---|---|---|
| 0 · Before pilot | P0.1–2, P0.4 and source authorization from P3 | Freeze this baseline and test manifests, mark all outputs candidates, disable consequence paths, confirm site definitions, require calibrated profiles. Reproduce regression results and flag unconfigured views. |
| 1 · Critical correctness | P0.3, P0.5 and immediate write checks from P0.6 | Fix current-inside checks, observed support, simultaneous events, write validation and retry state. Existing 102 checks and new negative fixtures pass, with explicit updates where requirements changed. |
| 2 · Operational integrity | Complete P0.6–7 and P1.5 | Single source owner, durable event storage and fault telemetry. Demonstrate unattended service and restart with no phantom or lost ready events. |
| 3 · Accuracy without training | P1.1–4 | Replay per-camera policies, tracking and ROI experiments, select alert thresholds on validation. Demonstrate improvements with matched cases and human review. Keep unsupported scenes disabled. |
| 4 · Data and models | Start P1.6 collection alongside step 1 after authorization. Execute P2.1 only after the baseline gate. | Label held-out sites, correct loader failures, compare frozen challengers, train only if the proposal/association error budget justifies it. |
| 5 · Advanced behavior | P2.2 | Pre/post clips, scene-change verifier, optional action classification with positive and negative evaluation. Keep research-only classes separate. |
| 6 · Capacity and field qualification | P2.3, P3 and section 16 | Optimize the measured bottleneck, perform failure drills and a multi-site shadow pilot. Approve each camera, rule and schedule separately. |

**Quick fixes for the first change set.** Add an explicit current-observation guard, prevent stale intervals from counting, preserve distinct same-category events, verify image writes, repair reconnect scheduling, surface coverage and canonicalize evaluation labels. These changes fit the existing functions. **Larger changes** include removing the second capture lifecycle, durable outbox, calibration management, track-level dataset tooling and selective clip inference. Keep separate reviewable releases and a regression manifest for each.

## 15. Hardware and deployment requirements

**Current machine.** Use the existing CPU and PyTorch as the baseline. Reserve one active stream until the 24-hour capacity test. The short two-file test reached 86% process CPU and missed AI ticks. The two-slot software limit has no measured performance guarantee. CUDA support cannot be inferred from OpenVINO device names. Confirm actual GPU identity, drivers, supported operations, power limits and decode capacity on the pilot host before budgeting.

**Capacity calculation.** At 77.45 ms per sequential analysis, a hypothetical serial worker at 70% occupancy has about `0.70 / 0.07745 ≈ 9.0` analysis slots/s across all cameras before additional work. Eight Hz for one stream is a sensible starting test. Two at 8 Hz would demand 1.24 worker-seconds/s before enrichment. Parallel workers contend for cores and memory bandwidth. The worker benchmark is more informative than linear FPS multiplication.

- Measure decode, resize, both forwards, NMS/association, rule update, encoding, storage and delivery separately. Limit torch/OpenCV thread counts when competing processes saturate cores. Benchmark steady load with power and thermals recorded. Use integrated video decode only after comparing output quality and driver stability.
- Compare FP32 PyTorch with ONNX Runtime CPU and explicit OpenVINO CPU at matched input shapes. Measure one-stream latency separately from throughput. Record execution provider, operator fallback and compilation warmup. Try async requests only if ordering is enforced. The existing static IRs were slower here. Do not assume a format switch improves this host.
- On a supported NVIDIA system test TensorRT FP16 at batch 1 then bounded microbatches with a maximum wait budget. Only attempt INT8 after an approved calibration set of about 500–1,000 representative images spanning cameras, small objects, rain and night. Keep final test data separate. Reject conversions losing more than 1 absolute AP point or 2 percentage points of priority recall, or breaching false-alarm and latency limits. Benchmark each task and target hardware.
- For sizing, one 2 Mb/s compressed stream uses roughly 5 MB for a 20 s ring or clip. At 100 such clips/day that is 500 MB/day before indexes, stills, replicas and audit logs. The same 20 s as raw BGR 1080p at 15 Hz requires about 1.87 GB. Prefer encoded circular segments and bounded decoded windows. Size from measured upper bitrates, trigger concurrency, approved retention and backup policy. Reserve free disk and stop accepting new evidence as ready on storage failure.
- For a field node budget reliable mains/UPS, synchronized clocks, durable SSD, thermal margin, restricted camera network, watchdog, restart policy and secure storage. Use a [production WSGI server](https://flask.palletsprojects.com/en/stable/deploying/) behind TLS, for example Waitress on Windows, with long-lived stream connections provisioned separately. DP:3842 runs the development server. Move model ownership out of replicated web imports before scaling processes.

## 16. Validation and acceptance

### 16.1 Measurement contract

1. Freeze model and code hashes, input media, camera profiles, zone/stopping policy versions, ground truth, time convention and thresholds. Hold back real sites and future dates. Evaluate full source frames offline, target-rate replay and live scheduling separately.
2. For detection report per-class P/R/F1 at the operating point, AP50, AP50–95, small AP and recall by native target size, including <16, 16–31, 32–63 and ≥64 px height. Keep ignored/truncated labels explicit. For tracking use [TrackEval](https://github.com/JonathonLuiten/TrackEval) with dense anonymous IDs for HOTA, IDF1, fragmentation, coverage and switches per 100 trajectories. Measure effective association through the full dwell interval.
3. For each rule start the valid alert interval at policy eligibility. Record first appearance separately. Match by source, generation, zone, class, time, trajectory or annotated bay and an identity-consistent overlap. Use deterministic maximum one-to-one assignment with predeclared minimum overlap or calibrated distance. No credit for early parking claims. Require a release/landing interval and pair link for attributed disposal. Uncertain events go to independent adjudication or a prespecified ignore set. Count extra alerts on the same eligible visit as FP. Report abstention and unobservable rate alongside recall.
4. Report TP, FP, FN, precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, F1 `2TP/(2TP+FP+FN)`, FNR and review load. Define negatives as labeled eligible non-violating visits, stops or action windows for FPR `FP/(FP+TN)` and accuracy. Count a negative opportunity once and report duplicate notifications separately. For continuous monitoring use false incidents per analyzed camera-hour plus scheduled downtime and end-to-end misses. Never label disconnected time a true negative.
5. Log onset → eligible → first decision → durable evidence → UI receipt. Report source-time and wall-time p50/p95/p99, maximum observed gaps, eligible hours, covered hours, joint trigger recall and classifier recall conditional on trigger. Stratify by site, camera height, class, occlusion, crowd level, lighting and weather. Include missing data and camera-day uncertainty intervals.

### 16.2 Proposed release gates for a human-review pilot

These proposed engineering targets require operational approval. They carry no legal authority. Negotiate with operators using review capacity and consequences. A camera can pass one task and remain disabled for another.

| Dimension | Proposed target on untouched data | How to test |
|---|---|---|
| Event quality | Person-zone P ≥95%, R ≥90%. Parking P ≥95%, R ≥90%. Disposal P ≥90%, R ≥80% for review only. Report F1 and 95% intervals. | At least 200 independent eligible positives per task across ≥5 held-out cameras where feasible, ≥50 per critical stratum before relying on it. Use additional data when intervals remain wide. No unvalidated stratum silently enabled. |
| Alert burden | Combined false alerts ≤0.05 per analyzed camera-hour, duplicate visits alerted twice ≤1%. | Continuous blind footage including long idle periods. At this limit ten 24/7 cameras can generate 12 false reviews/day. Lower the limit if that exceeds staffing. |
| Statistical support | One-sided 95% lower bounds ≥90% precision and ≥85% recall for entry/parking, ≥85% and ≥75% for disposal. Upper bound on FP/h within budget. | Use Wilson or exact intervals and site/day bootstrap. With zero false events the Poisson shortcut requires about 60 representative camera-hours just to put the upper bound near 0.05/h. Plan ≥300 hours spread across conditions and extend if clustered. |
| Tracking and observation | ≥95% of otherwise eligible, visible visits retain a usable identity through the decision. Initial IDF1 ≥0.85, ≤5 switches per 100 complete trajectories. | Score dense clips including same-class crossings, dense scooters, IDs after buses, visible exits and re-entry. Compare to corrected boxes. |
| Service | ≥8 analyzed FPS per admitted live stream for entry, p95 capture age <500 ms, ≥99.5% scheduled analysis coverage over the pilot. | Distinguish preview FPS and actual analysis. Measure frame timestamps, drops and freezes. For throws validate burst capture at native cadence. Do not infer motion coverage from mean FPS. |
| Latency | p95 first review candidate ≤2 s after eligibility for zone tasks, ≤5 s after the required post-window for disposal. | Measure on synchronized clocks with real encoding, storage and browser polling. Also report total elapsed from onset, including required dwell. |
| Integrity and recovery | Zero ready events with missing evidence, zero silent worker deaths, no cross-camera state leakage. Recovery p95 ≤45 s after an accessible source returns. | Kill process during writes, simulate credential rejection, packet loss, long disconnect and disk pressure. Test alerting when upstream remains unavailable. |
| Endurance and capacity | First 24 h then 72 h continuous load test, followed by ≥14 days of supervised shadow operation. Sustained resource target ≤75% CPU/GPU and ≤80% RAM/VRAM. | Include two simultaneous events, multiple viewers, power cycle, driver failure and one extra requested stream. Track RSS after warmup for unbounded growth. Reject excess streams visibly. |

**Field matrix.** Exercise 480p through 1080p and intended higher resolutions, 5–30 FPS, variable rate, time jumps, day/night transitions, rain, reflections, moving shadows, camera shake, compression, blur, partially and wholly occluded actors, crowds and unseen sites. Use repeated normal stops and allowed access. Test partial BMP reads, dropped connections, frozen sources that still deliver bytes, changed resolutions after reconnect, file loops and loss of display clients. Replay exact failures after each release. Roll back or disable a rule on quality regression, unavailable calibration, credential denial, monitoring gaps or lost evidence. Keep preview and fault reporting available.

### 16.3 Privacy, review and accountability

- Commission cameras only for a documented, approved purpose and approved regions. Establish applicable authority, notice, processor arrangements, data subject handling and permissions for collecting, labeling, exporting and retaining footage. Obtain local review for Indian deployment against the [MeitY enforcement timeline](https://www.meity.gov.in/documents/act-and-policies/enforcement-timeline-for-the-dpdp-act-2025-gDOxUjMtQWa) and applicable rules. Foreign demonstration feeds require separate source and jurisdiction review. No legal clearance is inferred here.
- Mask private areas before analysis where feasible. Use short-lived within-camera IDs. No biometric matching, face identity, cross-camera tracking or plate reading is needed. Blur people and plates in routine review copies where feasible. Limit restricted originals to justified cases.
- Require per-role and per-site access, TLS, secure cookies, encrypted evidence and backups, controlled key rotation, and audit trails for views, exports, edits, reviews and deletions. Keep credentials and URL tokens out of browser payloads, stdout and telemetry. Log hashes and access events without embedding media.
- For an initial policy subject to approval, overwrite non-triggered buffer immediately at the ring limit, expire rejected clips within 24–72 hours, and require review or expiry of pending clips within seven days. Confirmed cases follow the approved case schedule, with documented holds and periodic review. Apply expiry to derivatives and backups and test deletion. Authorize training copies separately.
- Require an identified human reviewer to see the surrounding clip, valid rule and exceptions before any consequential action. Record reasons, reversals and appeal handling. Ambiguous source identity, missing context or low quality must preclude a confirmed violation. Review samples of dismissed and untriggered footage to detect systematic misses.

## 17. Production-readiness assessment

**No-go for unattended operation or consequential enforcement.** The app is a useful replay and supervised candidate-review prototype. A successful 102-check suite, four readable alerts and correct suppression in one ID-change fixture are valuable foundations. They do not settle the post-exit, lost-event, attribution, recovery and storage defects.

| Capability | Current decision | Evidence needed to change it |
|---|---|---|
| Local preview and supervised replay | Suitable for engineering use with authorized media | Confirm source health and calibration status each session. |
| Person-zone review | Best first pilot after P0 fixes | Independent entry labels, sustained coverage, site schedule and entry/exit tests. |
| Parking review | Hold beyond engineering trials | Per-vehicle identity, small-vehicle recovery, queue handling, duration-approved labels and multi-day precision. |
| Litter, throwing, vehicle dumping | Shadow research only | Positive and hard-negative temporal evidence, independently measured proposal recall and reviewed event attribution. |
| 24/7, multi-camera service | Hold | Durable ownership and evidence, automatic recovery, soak and resource gates on actual streams. |
| Consequential action | Human decision required | Site authorization, policy validity, traceable evidence, case review and independent operational sign-off. |

## 18. References and reproducibility index

The model, dataset and engineering comparisons above link directly to their sources. Published numbers are specific to the cited evaluation setup. Pin the exact repository revision, model hash and license text before implementing. In particular, the UVH model card uses “RT-DETRv2-S” while the evaluation table abbreviates its entry to “RT-DETR-S.” Verify the checkpoint/config pairing before comparing.

| Local evidence | How to use it |
|---|---|
| [Suite output](../../evaluation/audit/suite.txt), [inventory](../../evaluation/audit/inventory.txt), [controlled cases](../../evaluation/audit/probes.json) | Filtered assertion results, original data counts, fault and rule reproductions. |
| [Replay manifest](../../evaluation/audit/replay.json), [event scores](../../evaluation/audit/score.json), [original annotations](../../evaluation/baseline/annotations/ground_truth_events.json) | Run inputs, versions, hashes, performance, support and matching. |
| [Full](../../evaluation/audit/jogja_step1.json) and [sampled](../../evaluation/audit/jogja_step3.json) detector traces | Per accepted box in order of frame, label, anonymous local track ID, xyxy box and score. These are model predictions. |
| [Objects](../../evaluation/audit/objects.json), [sensitivity](../../evaluation/audit/sensitivity.json), [crop hits](../../evaluation/audit/crops.json), [parking trials](../../evaluation/audit/trial.json) | Validation arrays are P, R, AP50, AP50–95. Sensitivity columns are person, car, motorcycle, bus, truck. Crop hits count frames with a candidate in the labeled area. |
| [Wall](../../evaluation/audit/wall.json) and [paired comparison](../../evaluation/audit/compare.json) | Mocked recovery, actual file workers, projected-zone simulation and CPU-only backend test. |

**Additional engineering sources**

- [Ultralytics tracking API](https://docs.ultralytics.com/modes/track/) and [SAHI slicing paper](https://arxiv.org/abs/2202.06934) describe tracker configuration and small-object inference. The installed source and YAML determine this audit's thresholds.
- [OpenVINO latency guide](https://docs.openvino.ai/2025/openvino-workflow/running-inference/optimize-inference/optimizing-latency.html), [ONNX Runtime quantization](https://onnxruntime.ai/docs/performance/quantization) and [TensorRT benchmarking](https://docs.nvidia.com/deeplearning/tensorrt/latest/performance/benchmarking.html) inform the proposed backend tests.
- [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) and [secret management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) support credential isolation and audit logging.
- The [WACV 2026 dumping study](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Putzu_A_Lightweight_Temporal_Detection_Framework_for_Illegal_Waste_Dumping_in_WACVW_2026_paper.pdf#page=4) and [MIVIA benchmark](https://github.com/MiviaLab/IllegalWasteDumping) are especially relevant to the gap between development validation and blind testing. The paper was checked through indexed page excerpts. Dataset and model links are research leads, with no assertion of rights to use individual samples.

## 19. Three implementation configurations

These are procurement and design starting points. Stream counts require admission testing on the target node. All configurations require the P0 correctness and integrity fixes before field use.

| Configuration | Compute and software | Detection and evidence | Trade-off |
|---|---|---|---|
| **Minimum cost** | Existing i5, 16 GB class RAM, SSD, PyTorch CPU, one AI stream at a tested 5–8 Hz, preview on demand | Existing nano weights, ByteTrack, site-bound rules, timed visits, low-rate ROI probes, SQLite and selected snapshots plus short local evidence buffers. Keep disposal offline. | Lowest cash cost. Reduce camera scope if the 8 Hz pilot target fails. Appropriate for supervised development. |
| **Balanced — recommended** | Begin on the existing host at one admitted AI stream. For sustained multi-camera work trial a 32 GB machine with a supported 8–12 GB NVIDIA GPU or a measured Intel alternative. Use accelerated decode and FP16 only after parity checks. | Current control vs YOLO26n for people, UVH YOLO11-S on selected vehicle regions if it wins, separate per-camera tracking, queue-aware parking, event clips, SQLite outbox and human review. Candidate-only scene-change and GRU experiments. | Best match to the existing code and observed errors. Limits routine compute while retaining native pixels for difficult areas. Add cameras or hardware only after soak results. |
| **Advanced** | Size from pilot traces, starting with 32–64 GB RAM per node and a supported 16–24 GB GPU class for testing. Redundant capture/service capacity, monitored storage and failover. | GPU microbatch detector, isolated trackers, calibrated ground planes, optional instance masks, selective pose and video verification. PostgreSQL and protected object storage if several nodes need concurrent access. Independent evidence reconciliation and observability. | Highest cost and operational burden. Justifiable after validated accuracy and demand exceed a single node. No guarantee of resolving unobservable actions. |

**Decision requested for the next phase.** Approve the balanced plan in stages, beginning with P0 correctness, reproducible evaluation and authorized data collection. Keep model purchases and training behind the measured detector-error gate. The first field success criterion is a reliably recorded, reviewable, correctly timed visit on one commissioned camera, including failures, occlusions and concurrent visitors.
