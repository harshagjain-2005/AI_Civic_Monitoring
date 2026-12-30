# CIVICGUARD AI – BASELINE ACCURACY EVALUATION REPORT

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

> **Evaluation Date:** `2026-12-04`  
> **Evaluated Pipeline:** Unmodified canonical runtime ([dashboard_pro.py](../../backend/dashboard.py), [backend/video_source.py](../../backend/video_source.py), [config/zones_config.json](../../config/zones_config.json), [config/cameras.json](../../config/cameras.json))  
> **Reproducible Harness:** [evaluation/baseline/evaluate.py](../../evaluation/baseline/evaluate.py) (`evaluation/baseline/logs/baseline_results.json`)

---

## 1. Evaluation Overview

This document establishes an empirical **baseline performance evaluation** of the unmodified CivicGuard AI detection, tracking, spatial-zone, and temporal-verification pipeline prior to any model replacement, threshold tuning, or algorithm changes.

### Existing System Configuration (Preserved Verbatim)
- **Models & Weights:**
  - **Person & Vehicle Detector:** Pretrained COCO YOLOv8n ([models/detectors/yolov8n.pt](../../models/detectors/yolov8n.pt)), filtered to `person` and `VEHICLE_LABELS = ("car", "motorcycle", "bus", "truck")`.
  - **Garbage Detector:** Custom-trained YOLOv8n ([best.pt](../../models/detectors/best.pt)), 8 classes (`can`, `lifesaver`, `mask`, `plasticbottle`, `plasticbottlecap`, `plasticcover`, `thermocoal`, `wood`), 3,007,208 parameters, 8.1 GFLOPs.
  - **Tracking Algorithm:** Ultralytics ByteTrack (`tracker="bytetrack.yaml"`, `persist=True`), with synthetic coordinate fallback `center[0] * 10000 + center[1]` when `box.id is None`.
- **Confidence Thresholds ([dashboard_pro.py](../../backend/dashboard.py)):**
  - `GARBAGE_CONFIDENCE = 0.60`
  - `PERSON_CONFIDENCE = 0.55`
  - `VEHICLE_CONFIDENCE = 0.55`
- **Temporal & Spatial Verification Rules ([dashboard_pro.py](../../backend/dashboard.py)):**
  - **Trespassing:** `persons + vehicles` bottom-center `ground_point` inside `TRESPASS_ZONE` (`cv2.pointPolygonTest >= 0`) for `VERIFY_FRAMES = 10` consecutive frames (regardless of motion), `TRACK_GRACE_FRAMES = 8`, `EVIDENCE_COOLDOWN = 5`s.
  - **No-Parking:** `vehicles` bottom-center `ground_point` inside `NO_PARKING_ZONE` for `VERIFY_FRAMES = 10` frames AND stationary (`envelope_radius <= 25 px` over `STATIONARY_WINDOW_FRAMES = 10` frames) for `MIN_STATIONARY_FRAMES = 8` frames; **no** `EVIDENCE_COOLDOWN` applied in `process_frame()`.
  - **Littering:** 5-stage state machine requiring Stage 1 Association (`<= 0.18 * frame_width`, `MIN_ASSOCIATION_FRAMES = 5`), Stage 2 Separation (`>= 0.25 * frame_width`, `MIN_SEPARATION_FRAMES = 5`), Stage 3 Stability (`<= 25 px` step, `MIN_STATIONARY_FRAMES = 8`), Stage 4 Persistence (`MIN_GARBAGE_PERSISTENCE = 2.0`s since separation), `EVIDENCE_COOLDOWN = 5`s.
- **Calibrated Zones on Disk ([config/zones_config.json](../../config/zones_config.json)):**
  - `trespass_zone`: `[[158, 120], [724, 704], [306, 706]]` (calibrated on `1280×720` Yogyakarta street camera).
  - `no_parking_zone`: `[[830, 320], [1020, 253], [1156, 312], [939, 411]]` (calibrated on `1280×720` Yogyakarta plaza).
- **Testing Environment:** Windows, Python `3.13.5`, `torch 2.14.1+cpu`, `ultralytics 8.4.177`, `opencv-python 5.0.0.93`, CPU `12th Gen Intel Core i5-12450H` (`CUDA=False`).

### Evaluation Methodology
1. **Object-Detection Baseline (Static Images):** Evaluated unmodified `best.pt` on [test_detection.yaml](../../datasets/test_detection.yaml) (`126` images, `195` annotated instances) at both the production cutoff (`conf=0.60`) and standard Ultralytics validation curve (`conf=0.001`). Kept strictly separate from event-level violation accuracy.
2. **End-to-End Video Pipeline Baseline:** Executed unmodified `dp.process_frame()` inside an isolated sandbox across **5 videos** (`2` existing repository `.avi` files + `3` deterministic clips recorded locally from already-configured [config/cameras.json](../../config/cameras.json) streams, including a `6th` legacy global-zone comparison pass on Seoul).
3. **1-to-1 Spatial + Temporal Event Matching:** Predicted events match ground-truth ([ground_truth_events.json](../../evaluation/baseline/annotations/ground_truth_events.json)) only if `(video, category)` match, `video_ts_sec` falls within `[start_sec - 3.0s, end_sec + 3.0s]`, and the predicted object `pred_bbox` center falls inside the annotated GT target region (`±30px` pad). Duplicate re-triggers on an already-matched GT target count as False Positives (`FP`).

---

## 2. Video Dataset Inventory

| Filename / Path | Origin | Duration | Resolution | FPS | Frames | People | Vehicles | Littering | Suitability Assessment |
| :--- | :--- |---:|---:|---:|---:| :---: | :---: | :---: | :--- |
| [parking_test.avi](../../runs/detect/runs/parking_test/parking_test.avi) | Pre-existing repo AVI | `37.75s` | `1920×1080` | `24.00` | `906` | No | Yes | No | **Unsuitable** for fixed-zone CCTV (moving dashcam with pre-burned YOLO boxes; `0` GT violations; usable only as FP stress). |
| [parking_test.avi (-2)](../../runs/detect/runs/parking_test-2/parking_test.avi) | Pre-existing repo AVI | `123.67s` | `1920×1080` | `24.00` | `2,968` | No | Yes | No | **Unsuitable** for fixed-zone CCTV (extended moving dashcam with pre-burned boxes driving into garage/glovebox). |
| [jogja_margo_baseline.mp4](../../evaluation/baseline/clips/jogja_margo_baseline.mp4) | Deterministic clip from `cam_id_jogja_margo` | `45.00s` | `1280×720` | `24.98` | `1,124` | Yes | Yes | No | **Suitable (Primary Calibrated CCTV)** — exact street scene matching `config/zones_config.json` & historical `evidence/`. |
| [seoul_spatic46_baseline.mp4](../../evaluation/baseline/clips/seoul_spatic46_baseline.mp4) | Deterministic clip from `cam_kr_spatic_46` | `20.02s` | `1280×720` | `29.13` | `583` | Yes (small) | Yes | No | **Negative / Night Stress** — uncalibrated in wall mode (`zones_configured=False`); tests nighttime recall & Littering FP. |
| [caltrans_la196_baseline.mp4](../../evaluation/baseline/clips/caltrans_la196_baseline.mp4) | Deterministic clip from `cam_us_caltrans_la196` | `20.00s` | `1280×720` | `15.00` | `300` | No | Yes (blur) | No | **Negative / Night Stress** — blurry night freeway off-ramp; zero expected violations. |

**Data Limitation Explicitly Noted:** Zero real litter-throwing CCTV test videos exist in the repository (`videos/` is empty except `README.txt`; `datasets/no_parking/` and `datasets/trespassing/` are empty; `evidence/garbage/` consists solely of 53 early laptop-webcam stills showing people holding bottles or blank frames). Following project safety rules, no unapproved random internet videos were downloaded.

---

## 3. Ground-Truth Summary

Manually verified via frame contact sheets and zoom crops ([ground_truth_events.json](../../evaluation/baseline/annotations/ground_truth_events.json), [ground_truth_events.csv](../../evaluation/baseline/annotations/ground_truth_events.csv)):

- **Verified Trespassing Events (`confirmed`):** **6** (all in `jogja_margo_baseline.mp4`: `gt_jogja_tr_01` pedestrian `0.0–5.6s`, `gt_jogja_tr_02` northbound scooter `0.0–2.8s`, `gt_jogja_tr_03` pink scooter rider `4.2–11.5s`, `gt_jogja_tr_04` striped-top pedestrian `4.2–11.2s`, `gt_jogja_tr_05` red-shirt pedicab rider `38.6–44.8s`, `gt_jogja_tr_06` pedestrian standing inside left edge `28.0–41.5s`).
- **Verified No-Parking Events (`confirmed`):** **3** (all in `jogja_margo_baseline.mp4`: `gt_jogja_np_01` white hatchback `6.2–40.4s`, `gt_jogja_np_02` stationary motorcycle center-left `0.0–45.0s`, `gt_jogja_np_03` stationary motorcycle center-right `0.0–45.0s`). Negative controls inside/near the zone include a fast-moving yellow bus (`~11.2s`), passing rider (`~14.0s`), pedestrians (`~37s`), and parked cars outside the polygon.
- **Verified Littering Events (`confirmed`):** **0** across all 5 videos (`0` confirmed throwing actions).
- **Uncertain / Occluded Events (`uncertain`, excluded from strict TP/FN denominators):** **2** (`gt_jogja_np_04_uncertain` heavily occluded overlapping second scooter at right border of `NO_PARKING_ZONE`, and `gt_jogja_tr_07_uncertain` dense packed row of ~10–15 parked motorcycles straddling the diagonal boundary `[158,120]-[724,704]` of `TRESPASS_ZONE`).
- **Representative Object-Detection Ground Truth:** **126** labeled images (`195` bounding boxes across 8 litter classes) in [test_detection.yaml](../../datasets/test_detection.yaml).

---

## 4. Baseline Performance Results

### 4.1 Event-Level Violation Detection (Unmodified `dashboard_pro.py` across Primary Runs)

| Violation | TP | FP | FN | Precision | Recall | F1-score |
|---|---:|---:|---:|---:|---:|---:|
| Trespassing | 2 | 1 | 4 | 66.7% (`0.6667`) | 33.3% (`0.3333`) | 44.4% (`0.4444`) |
| No-parking | 1 | 3 | 2 | 25.0% (`0.2500`) | 33.3% (`0.3333`) | 28.6% (`0.2857`) |
| Littering | 0 | 0 | 0 | N/A | N/A | N/A |

*Notes on Event Metrics:*
- **No-Parking (`F1 = 28.6%`):** The white hatchback (`gt_jogja_np_01`) generated **`4` verified events** (`ev_002`, `ev_003`, `ev_004`, `ev_005`) — **1 TP + 3 duplicate FPs** caused by ByteTrack ID switch (`19 -> 35`) during bus occlusion and zone-border/stationary resets — while **both parked motorcycles** (`gt_jogja_np_02`, `gt_jogja_np_03`) inside `NO_PARKING_ZONE` were **completely missed (2 FNs)**. Moving negative controls (yellow bus, passing scooter) were correctly ignored.
- **Trespassing (`F1 = 44.4%`):** Detected `gt_jogja_tr_01` (`ev_001`) and `gt_jogja_tr_06` (`ev_006`), then duplicated `gt_jogja_tr_06` via ByteTrack ID switch `80 -> 95` (`ev_007`, **1 duplicate FP**), while **missing 4 real targets** (`gt_jogja_tr_02`, `gt_jogja_tr_03` pink scooter, `gt_jogja_tr_04` walking pedestrian, `gt_jogja_tr_05` red-shirt pedicab). *(Note: If sidewalk-edge `gt_jogja_tr_06` were treated as curb outside rather than inside trespasser, Trespassing drops further to `TP=1, FP=2, FN=4`, Precision `33.3%`, Recall `20.0%`, F1 `25.0%`.)*
- **Littering (`N/A`):** **0 False Positives (`FP = 0`)** across `5,881` video frames (`6,464` total frames processed including Seoul dual pass), even though `best.pt` fired `5` spurious garbage bounding boxes on `jogja_margo_baseline.mp4` (`garbage_boxes_total = 5`, `unique_garbage_ids = 2`), because the 5-stage verification state machine rejected them. Precision, Recall, and F1 are **N/A** because no ground-truth litter-throwing CCTV video exists in the repository.

### 4.2 Garbage Object-Detection Baseline (`best.pt` on `datasets/test_detection.yaml`, 126 Images / 195 Instances)

*(Object-detection metrics measure raw frame bounding-box quality ONLY and do not equal end-to-end event-level Littering accuracy.)*

| Evaluation Setting | Precision | Recall | mAP@0.5 | mAP@0.5:0.95 |
|---|---:|---:|---:|---:|
| **Production Threshold (`conf = 0.60`)** | **0.7015** | **0.4465** | **0.4213** | **0.3014** |
| **Standard Validation Curve (`conf = 0.001`)** | 0.6157 | 0.6066 | 0.6270 | 0.4193 |

**Per-Class Breakdown at Production `GARBAGE_CONFIDENCE = 0.60` (`test_detection.yaml`):**
- `can`: P=`0.9130`, R=`0.7500`, mAP50=`0.7008`
- `plasticcover`: P=`0.9167`, R=`0.6471`, mAP50=`0.6325`
- `mask`: P=`1.0000`, R=`0.5833`, mAP50=`0.5850`
- `thermocoal`: P=`0.8095`, R=`0.6296`, mAP50=`0.5795`
- `wood`: P=`0.8333`, R=`0.5000`, mAP50=`0.4783`
- `plasticbottle`: P=`0.8065`, R=`0.4167`, mAP50=`0.3791`
- **`plasticbottlecap`**: P=`0.3333`, R=**`0.0455`** (`4.55%`), mAP50=`0.0150`
- **`lifesaver`**: P=**`0.0000`**, R=**`0.0000`** (`0%`), mAP50=`0.0000`

*(Observation: Setting `GARBAGE_CONFIDENCE = 0.60` causes `best.pt` Recall to drop from `60.7%` to `44.7%` and mAP@0.5 from `62.7%` to `42.1%`, missing over half of ground-truth litter items.)*

---

## 5. Processing Performance

Measured on `12th Gen Intel Core i5-12450H` (`CPU`, single-stream sequential processing, `100%` CPU per run):

| Video / Run | Mode | Frames | Proc Time (s) | Avg FPS | Garbage / Person / Vehicle Detections | Events |
|---|---|---:|---:|---:|---:|---:|
| `jogja_calibrated` | Calibrated Global (`1280×720`) | `1,124` | `119.57s` | **`9.40 FPS`** | `5` / `1,128` / `1,934` | `7` |
| `seoul_wall_uncalibrated` | Multi-Cam Uncalibrated (`1280×720`) | `583` | `60.70s` | **`9.60 FPS`** | `0` / `0` / `0` | `0` |
| `seoul_legacy_global` | Legacy Global Zone (`1280×720`) | `583` | `54.20s` | **`10.76 FPS`** | `0` / `0` / `0` | `0` |
| `caltrans_wall_uncalibrated` | Multi-Cam Uncalibrated (`1280×720`) | `300` | `27.26s` | **`11.00 FPS`** | `0` / `0` / `0` | `0` |
| `parking_test_1` (`1920×1080`) | Legacy Global (`1920×1080`) | `906` | `94.32s` | **`9.61 FPS`** | `0` / `0` / `341` | `0` |
| `parking_test_2` (`1920×1080`) | Legacy Global (`1920×1080`) | `2,968` | `328.43s` | **`9.04 FPS`** | `0` / `0` / `1,618` | `0` |

- **Processing Failures / Crashes:** `0` crashes (`6,464 / 6,464` frames decoded and processed).
- **Average Event Detection Delay:** **`2.79s`** for Trespassing (`2.56s`, `3.03s`); **`0.89s`** for No-Parking (`gt_jogja_np_01` detected `7.09s` vs `6.20s` entry).

---

## 6. Failure Analysis

Representative annotated failure frames are saved under [failure_cases/](../../evaluation/baseline/failure_cases/failure_cases_manifest.json):

1. **Duplicate No-Parking Triggers via ByteTrack ID Switch & Boundary Flicker (3× FP):**
   - White car `gt_jogja_np_01` first triggered at `f0177` (`7.09s`, `track_id=19`, `ev_002`). When a moving yellow bus passed (`~11s`), ByteTrack reassigned ID `19 -> 35`, firing duplicate `ev_003` (`12.45s`, [fp_duplicate_track_id_split_f0311.jpg](../../evaluation/baseline/failure_cases/no_parking/fp_duplicate_track_id_split_f0311.jpg)). Subsequent bottom-center jitter across the polygon boundary / stationary window reset `verified=False`, firing `ev_004` (`14.25s`, [fp_duplicate_boundary_flicker_f0356.jpg](../../evaluation/baseline/failure_cases/no_parking/fp_duplicate_boundary_flicker_f0356.jpg)) and `ev_005` (`26.06s`, [fp_outside_car_bbox_clip_f0651.jpg](../../evaluation/baseline/failure_cases/no_parking/fp_outside_car_bbox_clip_f0651.jpg), where the upper adjacent outside car also reached `IN ZONE (10)`).
2. **Missed Small/Stationary Parked Motorcycles inside No-Parking Zone (2× FN):**
   - Stationary scooters `gt_jogja_np_02` and `gt_jogja_np_03` sat inside `NO_PARKING_ZONE` for all `1,124` frames yet produced **0 YOLO detections** at `conf=0.55` ([fn_missed_parked_motorcycles_f0140.jpg](../../evaluation/baseline/failure_cases/no_parking/fn_missed_parked_motorcycles_f0140.jpg)).
3. **Missed Pedestrians/Riders & Duplicate ID Switch inside Trespassing Zone (4× FN, 1× FP):**
   - `gt_jogja_tr_03` (pink scooter) and `gt_jogja_tr_04` (walking pedestrian) went completely undetected by `models/detectors/yolov8n.pt` across `F105–F288` ([fn_missed_pink_scooter_pedestrian_f0140.jpg](../../evaluation/baseline/failure_cases/trespassing/fn_missed_pink_scooter_pedestrian_f0140.jpg)). Meanwhile `gt_jogja_tr_06` triggered twice (`track_id 80 -> 95` at `31.03s` and `40.16s`), while `gt_jogja_tr_05` (foreground red-shirt pedicab) reached only `IN ZONE (3)` before the clip ended ([fp_dup_and_fn_pedicab_f1003.jpg](../../evaluation/baseline/failure_cases/trespassing/fp_dup_and_fn_pedicab_f1003.jpg)).
4. **Zero Nighttime CCTV Recall on Elevated Street Feeds (`seoul_spatic46_baseline.mp4`, `caltrans_la196_baseline.mp4`):**
   - Across `583` frames of a busy 6-lane Seoul urban avenue with ~20 cars/buses and sidewalk pedestrians, `models/detectors/yolov8n.pt` @ `conf=0.55` produced **`0` person detections and `0` vehicle detections** ([fn_night_zero_yolo_detections_seoul_f0150.jpg](../../evaluation/baseline/failure_cases/no_parking/fn_night_zero_yolo_detections_seoul_f0150.jpg)).
5. **Unsuitable Pre-Annotated Dashcam `.avi` Files ([unsuitable_moving_dashcam_preannotated_pt1_f0750.jpg](../../evaluation/baseline/failure_cases/no_parking/unsuitable_moving_dashcam_preannotated_pt1_f0750.jpg)):**
   - Existing `parking_test.avi` files are moving in-car dashcam recordings with pre-burned Ultralytics boxes (including false `bus 0.27` on buildings and `car 0.28` on the car dashboard) and `1920×1080` resolution incompatible with `config/zones_config.json`.
6. **Historical Held-Bottle Webcam Alerts ([legacy_held_bottle_not_throwing.jpg](../../evaluation/baseline/failure_cases/littering/legacy_held_bottle_not_throwing.jpg)):**
   - Legacy `2026-06`/`2026-07` captures in `evidence/garbage/` fired solely on held bottles; modern 5-stage state machine blocks them, though high `GARBAGE_CONFIDENCE = 0.60` suppresses true small-object recall (`44.65%`).

---

## 7. Root Cause Analysis

### A. Confirmed Implementation Problems
1. **No Spatial/Zone De-Duplication or Cooldown on No-Parking:** `process_frame()` omits `EVIDENCE_COOLDOWN` for No-Parking and immediately clears `verified = False` + `frames_inside = 0` on a single out-of-zone frame (`dashboard_pro.py` lines `1256–1260`, `1960`). Any brief ID switch (`>8` frames occlusion) or 1px polygon-edge jitter causes repeated false-positive alerts for the same stationary car.
2. **Vehicles Counted as Trespassing Objects (`persons + vehicles`):** `TRESPASS_ZONE` iterates over `persons + vehicles` (`dashboard_pro.py` line `1884`), causing motorcycles/scooters to trigger `TRESPASSING` rather than isolating pedestrian intrusion.
3. **Dwell Measured in Frames (`VERIFY_FRAMES = 10`):** At `~9.4–25 FPS`, 10 frames equals **`0.4s–1.06s`**, far too brief to distinguish real parking from slowing/stopping vehicles or single-second boundary clips.
4. **Conflicting Cooldown Bug in Multi-Camera Context & Non-Global Persistence:** In `process_frame(frame, ctx)`, `l_t_save = now` updates a local variable without writing back to `ctx["last_trespass_save"]` (same for `l_g_save` -> `ctx["last_garbage_save"]`).

### B. Detection & Tracking Limitations
1. **Small-Object & Nighttime Recall Failure (`models/detectors/yolov8n.pt` @ `conf=0.55`, `imgsz=640`):** Unmodified nano COCO weights miss elevated CCTV motorcycles (`0%` recall on parked scooters in `jogja`), small pedestrians, and nighttime traffic (`0` detections across 583 Seoul frames and 300 Caltrans frames).
2. **Custom Garbage Model Under-Recall at `0.60` Threshold (`best.pt`):** 10 CPU training epochs produced `mAP@0.5 = 0.627` (all-conf) dropping to `0.421` (`Recall = 44.65%`) at `GARBAGE_CONFIDENCE = 0.60`, failing completely on `lifesaver` (`0%`) and `plasticbottlecap` (`4.55%`).
3. **ByteTrack ID Fragmentation Under Partial Occlusion:** Passing buses/riders cause `track_id` jumps (`19 -> 35`, `80 -> 95`) while `TRACK_GRACE_FRAMES = 8` (~0.3s) is too short to preserve state across brief occlusions.

### C. Problems Caused by Unsuitable Footage & Insufficient Dataset Coverage
1. **Dashcam `.avi` Test Files:** Both existing repository `.avi` files are moving-camera dashcam videos with pre-baked detection boxes, making relative pixel-stability heuristics meaningless.
2. **Absence of Real Littering Video Ground Truth:** `datasets/` lacks any video sequences of a person walking, dropping/throwing waste, and walking away; `test_detection` only evaluates static single-frame bounding boxes (`126` images).

### D. Likely Problems Requiring Further Testing
1. **Consecutive Separation Reset Bug in `process_garbage_relation()`:** Intermediate distances between `0.18 * W` and `0.25 * W` neither increment nor reset `separation_frames`, potentially allowing fragmented separation counts once tested on real throwing videos.
2. **Littering Post-Separation Persistence Uses Wall-Clock `time.time()`:** On slow CPU (~`9.4 FPS`), `2.0s` wall-clock corresponds to ~`19` processed frames (~`0.76s` of a 25 FPS video), which may verify earlier/later than real video timestamps during offline file playback.

---

## 8. Final Baseline Conclusion

- **No-Parking** currently has the weakest **event precision (`25.0%`, `F1 = 28.6%`)** due to `3×` duplicate alerts on one parked car (ID switch + boundary flicker) alongside `66.7%` miss rate (`2/3` parked motorcycles undetected).
- **Trespassing** suffers from low **event recall (`33.3%`, `F1 = 44.4%`)** because `models/detectors/yolov8n.pt` misses small/occluded pedestrians and riders at `conf=0.55`.
- **Littering** has **`N/A` event F1** due to missing litter-throwing test footage (though `FP = 0` on clean CCTV), while its underlying detector (`best.pt`) achieves **`42.1% mAP@0.5` (`44.7%` recall)** at the production `0.60` threshold — losing over half of all litter instances before state-machine tracking even begins.

---

## 9. Recommended Next Steps (Priority Order)

1. **Curate/Record Clean Ground-Truth Test Videos First (Especially Littering & Multi-Angle CCTV):** Capture 5–10 unannotated static CCTV/tripod clips covering actual pedestrian trespassing, real vehicle no-parking vs slow passing traffic, and real hand-drop/throw littering events under `videos/`.
2. **Upgrade Detector Precision & Small-Object CCTV Recall:** Test higher-resolution inference (`imgsz=960` or `1280` / `yolov8s.pt` or domain-tuned VisDrone/traffic-CCTV weights) and calibrate class-specific confidence thresholds (`~0.35–0.45` for small scooters/pedestrians) before modifying verification rules.
3. **Add Time-Based Dwell (`seconds`) + Spatial Track Deduplication + Zone Hysteresis:** Convert `VERIFY_FRAMES` / `TRACK_GRACE_FRAMES` to wall-clock / video-FPS time, require zone re-entry hysteresis or spatial IoU suppression so a stationary car never triggers `4×` on ID switches, and add person-only filtering for `TRESPASS_ZONE`.
4. **Fix `ctx` Cooldown Mutation & Improve Custom Garbage Model Training:** Persist `ctx["last_*_save"]` properly, train `best.pt` past 10 epochs (e.g. 50+ epochs with small-object augmentation, balanced classes for `lifesaver`/`plasticbottlecap`/`plasticbottle`), and re-benchmark with [evaluation/baseline/evaluate.py](../../evaluation/baseline/evaluate.py) after each change.
