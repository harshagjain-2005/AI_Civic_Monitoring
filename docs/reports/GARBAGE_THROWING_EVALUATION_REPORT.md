# CivicGuard disposal evaluation — 22 December 2026

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

**Decision — engineering shadow only.** The system passed controlled regressions and ran on the RTX 2050. No labeled positive disposal footage was available. Actual event accuracy, sensitivity to tiny litter, actor attribution and sustained service quality remain unknown. Do not enable automatic sanctions or represent these results as field validation.

## Controlled behavior

The original source passed its own 102 tests, yet five unrelated pedestrians, one passerby and a slowly drifting object could each trigger verification at 2.5 seconds. A 39-second gap could trigger at 40 seconds. The new engine rejects all four controlled failures. It separates actor histories, requires consistent object movement and observed departure, rejects missing evidence and rechecks a stationary anchor. The simultaneous test retained both episodes. Controlled throw, drop, bag placement, vehicle unloading and stationary wrist-assisted release scenarios produced review candidates. Synthetic trajectories isolate logic. They do not test whether actual camera pixels produce the required detections.

| Check | Result |
|---|---|
| Original isolated suite in legacy mode | 102 passed, 0 failed |
| New logic, storage, scoring and Flask integration | 43 passed, 0 failed |
| Accelerated fixed-object stress run | 864,000 observations, 10 Hz over 24 simulated hours, zero alerts, at most two live waste tracks, 6.315 seconds wall time |
| JavaScript syntax | node --check passed |
| GPU package consistency | pip check passed |
| UI and evidence | Flask test client rendered admin page, accessed annotated JPEGs, tested role restrictions, CSRF, failed writes, retry and exactly-once projection. No interactive browser acceptance run. |

## Model selection

The original eight-class held-out evaluation at score .60 and IoU .50 yielded 85 TP, 18 FP and 110 FN across 195 annotations. Micro precision 82.5%, recall 43.6% and F1 57.0%. Separate low-threshold validation mAP50-95 was .4193. No model training or replacement was performed. These numbers precede the change to the tracker floor. They cannot be applied to low-confidence tracking outputs.

A descriptive comparison used only cans and bottles with identical .60 score and .50 IoU gates on the same still images. The mapping from general bottles to plastic bottles is approximate. Images may contain other incompletely labeled objects. The comparison is not a new independent benchmark.

| Detector | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Local v8n | 37 | 7 | 51 | 84.1% | 42.0% |
| TACO YOLO11s | 16 | 8 | 72 | 66.7% | 18.2% |

Keep the local detector. TACO remains an offline comparison. This test says nothing about garbage bags. A validation set containing real bags and distant litter is required before choosing a replacement.

### Individual inference measurements

Median elapsed milliseconds per model on the first 35 Jogja frames, discarding five warm-ups. Waste uses ByteTrack, actor benchmark uses the COCO tracker, pose uses 320 px and TACO uses detector predictions. GPU samples overlapped other host work. Rerun in isolation before making tight hardware commitments.

| Model | CPU FP32 | CUDA FP32 | CUDA FP16 |
|---|---:|---:|---:|
| Waste | 34.06 | 29.77 | 42.77 |
| Actors | 37.44 | 31.31 | 51.39 |
| Pose | 18.69 | 39.90 | 49.91 |
| TACO | 74.90 | 30.63 | 37.47 |

CUDA FP16 did not improve the timing of this sample. The TACO output count also changed from 96 to 94. Keep FP32. Simultaneous model loading reserved 152 MiB through the PyTorch allocator on FP32 and 92 MiB on FP16. Allocator counters exclude driver and other processes. The system-level samples below are separate.

## Matched replays

[Machine-readable results](../../evaluation/garbage/results_2026_12_22.json) include video hashes, frame counts, throughput, CPU load and memory. Each run analyzed all 2,007 source frames across about 85 seconds. The test harness used a synthetic full-frame monitored area and disposable storage. It did not change operational camera settings. The table uses the matched GPU repeat and the CPU replay. Wall scheduling, network decoding, user review latency and browser rendering are excluded.

| Clip | Frames | Original CUDA FPS | New CPU FPS | New CUDA FPS | New CUDA p50 / p95 ms | CPU use during GPU run | GPU mean / sampled peak memory |
|---|---:|---:|---:|---:|---:|---:|---:|
| Caltrans | 300 | 28.63 | 10.02 | 24.28 | 28.63 / 40.41 | 8.0% | 31.8% / 281 MiB |
| Jogja | 1,124 | 32.63 | 11.27 | 28.01 | 32.15 / 45.38 | 8.8% | 37.8% / 303 MiB |
| Seoul | 583 | 36.80 | 12.28 | 30.73 | 27.53 / 47.11 | 8.3% | 34.3% / 323 MiB |

- Overall throughput computed from total frames divided by summed elapsed times was about **28.09 FPS new GPU**, **11.33 FPS new CPU** and **33.03 FPS legacy GPU**. The new GPU path was about 2.48 times the CPU path and about 15% slower than the original GPU path. The hybrid checks add work.
- Maximum sampled process RSS was 1,528.4 MiB on the final new GPU replay. GPU figures use device-wide NVML samples every ten analyzed frames. Brief peaks can be missed. The measured clips did not exercise frequent pose calls. The first Caltrans frame included cold setup and reached 2,667.56 ms.
- Earlier GPU run A measured 11.01, 2.82 and 32.09 FPS. Its unusually low Jogja throughput is unexplained. Run B measured 24.62, 27.80 and 31.73 FPS. Final matched run C appears in the table. Do not assume stable live FPS.
- The first CPU attempt exposed a two-coordinate scale vector applied to a four-coordinate box. Invalidated that run, corrected the mask, added a regression and required replay to fail on any recorded processing failure. The repeated full runs processed all frames.
- Every matched run produced zero disposal alerts. The new pipeline did record unattributed changes. Three trespassing and one parking record appeared on Jogja in each run. Other two clips produced no history rows. Counts alone cannot verify those other tasks' accuracy.
- A final check showed the existing config/zones_config.json changed since the original snapshot, during the gap between sessions. Its later hash is recorded in the results. This implementation did not restore or edit that configuration. Use the matched legacy replay for comparisons. All original footage and weight hashes remained unchanged.

## Release gates still open

No independent positive ground truth, linked actor labels, approved local policy annotations or sufficient labeled negative hours were found. Event P/R/F1, false alerts per hour, genuine duplicate rate, identity consistency, detection latency, missed-event rate and field confidence bounds cannot be established. Neither zero candidates nor the accelerated simulation closes these gates. Actual 8-hour and 24-hour live soak, outage recovery, continuous coverage, camera placement checks and review capacity remain unverified.

Use the [runbook](../../evaluation/garbage/README.md) to record and score authorized material. Reserve unseen cameras by site and date. Include pre-existing objects, legal bin use, retrieval, hand-offs, vehicle unloading, cleaning and wind as well as real positives. Annotate visibility, release, eligibility, landing, anonymous actor, object and scope. Freeze policy and thresholds before evaluating. Target at least 200 independent positives on five unseen views and 300 covered hours with separate critical-stratum results. Evaluate the confidence and service gates in the design before any operational review pilot. No additional training was justified by these clips.
