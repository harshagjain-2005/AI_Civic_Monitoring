# CivicGuard detection improvement, stage 1

28 December 2026 · Local research and supervised review only

## Decision

Keep **original / shadow** as the default. Keep the prior MC3 context profile (`action`) and its pinned weights intact. The new `stage1` profile is an opt-in research comparison. No automatic confirmation, enforcement, zone edits, evidence migration or changes to retention were made.

The failure has two distinct paths. **Weak target coverage and insufficient time** block the original rules. **Poor transfer to other scenes and premature responses** dominate the trained action path. Preview-only scheduling and saved policies independently decide whether either path can run. An empty littering gallery alone cannot identify which stage failed.

## Scope and controls

I used the supplied continuation instructions and the repository [skill](../SKILL.md). No separate Master Prompt 1 text was available in the conversation or project documentation. The starting point was the existing [reliability review](RELIABILITY.md) and its training histories, including the unsuccessful configurations. I reviewed the [historical baseline](reports/BASELINE_ACCURACY_REPORT.md), [technical audit](reports/CIVICGUARD_TECHNICAL_AUDIT.md), [early disposal evaluation](reports/GARBAGE_THROWING_EVALUATION_REPORT.md), [trial](../evaluation/garbage/TRIAL.md), [IWDD split and probes](../evaluation/garbage/IWDD.md), [action training](../evaluation/garbage/ACTION.md), [independent evaluation](../evaluation/garbage/INDEPENDENT.md) and [zone work](ZONE_CONFIGURATION.md). The working tree contains earlier reorganization and untracked files. The local pre-edit source and UI snapshots and hashes are in `outputs/stage1/{before.zip,ui-before.zip,before.json}`.

1. Check the archived detections, model artifacts, labels, integration and historical selection rule.
2. Compare every saved localization grid under the same false-alert allowance. Recover only the discarded winner. Test sampling, spatial scale, scene bias and operating points separately.
3. Check the selected candidate through the application with isolated storage. Test worker admission, failure recovery, review visibility and parking cost.
4. Retain previous functionality and disclose all development-set selection and remaining risks.

Reused the 78-test and 102-regression baseline logs, two six-feed availability checks, process-level configuration synchronization, browser zone and stream recovery results. No new external camera probing. Trespass code and thresholds stayed unchanged. The last paired replay detected warehouse and corridor entry once each at 5.005 and 4.667 s. Two positive demos cannot establish field precision. No independent parking negatives have appeared since the previous study.

**Protocol.** Same [locked manifests](../evaluation/garbage/iwdd_lock.json) and one same-stream estimate within ±2 s of the first annotated onset. Extra alerts count as false positives. An off-time-only alert also leaves a miss. Delay is decision time minus onset. The allowance for comparison is at most two alerts on 786.305 s of normal video, the retained head's measured count. This is far above the operational target. All model and threshold comparisons here are development measurements. The previous primary independent sample yielded 0 TP, 0 FP, 5 FN for every tested profile, with no attempt to save. It was already consumed. No test, reserve or quarantined videos entered this work. No new independent certification is possible from this material.

## Why the four models lost

The prior and new heads use the same Kinetics backbones, local feature cache and weak supervision. None adds a new camera, action, annotated item, spatial target or temporal sample. MC3 and R3D operate on a whole-view 112×112 RGB resize. A window has 16 accepted frames targeting 5 Hz, nominal span 3 s, hop 0.8 s. Context compares against up to four earlier windows. The action model has no explicit release point, actor, landing or permission label.

The earlier `fit02` objective ranked the onset over early activity. The reliability trial also penalized late peaks. Late unloading can itself be real activity in a clip with only one labeled onset. Crucially, the new selection objective demanded **zero normal alerts** during early stopping and saved only one checkpoint per run. Selecting under that constraint and blending those winners afterwards missed better intermediate weights. This is a selection effect. The different loss, grid and epoch choices prevent assigning all differences to the loss.

| Reliability head | Selected epoch / cutoff | Final training loss¹ | Train TP / 153 at selected epoch | Selected dev TP / FP / FN | Best historic epoch / cutoff with ≤2 normal alerts | TP / FP / FN at that point | F1 |
|---|---|---:|---:|---|---|---|---:|
| R3D motion | 3 / .85 | .734 | 64 | 3 / 4 / 27 | 4 / .75 | 4 / 7 / 26 | 19.5% |
| R3D context | 7 / .925 | .390 | 137 | 4 / 3 / 26 | 3 / .75 | 6 / 8 / 24 | 27.3% |
| MC3 motion | 3 / .90 | .615 | 53 | 5 / 2 / 25 | 3 / .875 | 7 / 4 / 23 | 34.1% |
| MC3 context | 12 / .975 | .324 | 127 | 3 / 2 / 27 | **6 / .85** | **11 / 6 / 19** | **46.8%** |

¹ Last logged loss, including epochs after the saved optimum. The right-hand columns are historical grid observations on cached development windows. Only the MC3 context winner was reconstructed. [Recovery code](../training/iwdd_recover.py) checks archived settings and the feature lock, trains only this head and verifies epoch, threshold, events and duplicate counts. Original outputs are untouched. The previous 35-point blend search included the reported 50/50 result of 8/3/22 (72.7% precision, 26.7% recall, 39.0% F1). It paired the prior head with the selected epoch 3 motion weights.

The recovered six-epoch loss reproduced 0.61104357 and 11/6/19. The selected epoch-12 context head's loss was 0.39316. Lower training loss did not preserve detection quality. The recovered head scores 137/153 in-sample with six FP, versus 11/30 on development. Prior context scores 130/153 in-sample. This is consistent with overfitting and scene shift. The weak training recall of motion-only heads at these cutoffs also leaves room for underfitting or overly conservative scoring. The evidence does not identify optimization failure as a single cause.

Training used Python 3.13, RTX 2050 4 GiB, i5-12450H, cached `k400-rgb112-5hz-16x4-v1`, 833,906 trainable parameters, seed 317, AdamW, 16 clips/batch, learning rates .00015 and .0006, decay .02, onset radius 1.25 s and gradient clipping at 2. The convolutional backbone remained frozen. Peak recovery allocation was 984.05 MiB. The six-epoch fit itself took 4.22 s after preparing data. Checkpoint SHA-256 is `7c4db42c1c84ffab64e84a143839288bc92815a578af9a198ce2ba0d7f6a8dac`. Prior SHA-256 remains `c6c90dbeba6649940afb48df1c8d767efbf84c1636ecdcf70ee30b32eb1fbe76`.

## Data and label quality

* [MIVIA's label definition](https://github.com/MiviaLab/IllegalWasteDumping/blob/main/README.md) supplies a binary label and an onset. The local training split has 316 clips, 129 estimated groups, 75 static, 78 dynamic and 163 normal. Only 150 positives have a window within the training radius. One training clip has no complete window. The largest training group contributes 54 clips. Training spans 29 resolutions, 6–60 FPS and 2.90–109.52 s. Development spans 38 groups, ten resolutions, 6–50 FPS and 5.76–58.04 s. Grouping by visual similarity cannot certify distinct physical sites.
* Binary labels are close to balanced. Lighting and scene composition are skewed. Of 29 training night clips, only four are normal. Of 18 low-light clips, only two are normal. Development includes five night positives and one normal night clip. Its three low-light clips are all positive. A contextual classifier can exploit site and illumination correlations. There is no matched, long, locally labeled municipal CCTV benchmark.
* The prior audit flagged 31 of 500 pairs, including the impossible 12 s onset in 11.846 s on vid0185. The split excludes flagged pairs and exposure risks. No repaired label, invented dense negative, or relabeling around model predictions was used. Label hashes and onset/type consistency are checked separately from visual interpretation. Repeated disposal, occlusion and onset versus actual release remain ambiguous.
* The original waste detector trained ten epochs at 640 on CPU. Validation mAP50–95 peaked at .47421 at epoch 9 and ended at .47166. Its 899 training files contain 1,551 rows, including 446 plastic bottles, 253 plastic covers, 229 thermocoal, 224 caps, 218 cans, 88 masks, 72 wood and 21 lifesavers. It lacks distinct full bags, cartons and bulky items. Only seven training objects are below the previous 0.25% area proxy, none in test. The current loader rejects mixed polygon/box files (four train and one validation, 52 and 13 rows). The older training environment's treatment is unknown. No object retraining on ambiguous labels. The earlier TACO comparison already lost on common classes (16 vs 37 TP) and produced no matched event on the small trial.

## Where the verification paths lose events

**Rules.** Reused the matched 7,596-frame originals and hybrid traces. The 10 s background warm-up plus 10 s post-event window lets at most 6/30 positives match even with perfect release detection. The 2 s and 7 s hybrid settings admit at most 16/30. These are optimistic clip-specific ceilings. They cannot predict behavior on long uninterrupted CCTV. There was no padding or shortened evidence requirement.

| In the ±2 s window on 30 positives | Original | Hybrid |
|---|---:|---:|
| Any raw waste proposal | 26 | 26 |
| High score proposal | 19 | 22 |
| Three observations of a high score track and class over ≥0.4 s | 11 | 13 |
| Tracked person | 19 | 19 |
| Carrying state | 1 | 2 |
| Tracked release | 0 | 0 |

The boxes can belong to irrelevant items. Of the 16 time-compatible hybrid positives, only six had repeated track support and none reached carrying. The [reasoner](../garbage_monitoring/temporal.py) checks proximity, ambiguous ownership, co-motion or wrist contact, divergence, settlement and departure. It can reject real short paths or occluded actors. Two normal clips also reached carrying and lost actor or object support. Requiring a nearby person alone would be unsafe. [ByteTrack](https://arxiv.org/abs/2110.06864) uses low-scoring boxes for association. The installed Ultralytics 8.4.177 tracker has per-instance IDs. The waste pass already supplies detections down to .10, with .20/.35 high/new and .83 association in hybrid. The old sweep increased tracks from 17 to 31 to 38 as settings relaxed, without proving target identity. No linked truth exists for IDF1 or switch attribution. Keep the tracker settings.

The hybrid static-change branch considered 242 regions on positive clips. First rejections were size 126, contrast 74, person count 17, clearance 8, direction 7, edges 4 and motion 1. These counts describe proposals, not mutually exclusive missed incidents. Five passed. Vid0195 failed warm-up, vid0484 lost the change or became occupied, vid0246 alerted at 23.6 s against a 4 s onset in repeated unloading, and vid0292 and vid0381 matched. No region passed on the 30 normal clips. Original and hybrid event counts remain 0/0/30 and 2/1/28.

**Resolution.** The [SAHI approach](https://arxiv.org/abs/2202.06934) motivated a bounded [tile probe](../evaluation/garbage/stage1_probes.py). Used the same 29 previously marked frames from 14 development positives and local v8n, fixed .10 floor, any class and IoU ≥.30. The projected target at 112 has median width 9.8 and height 17.4 pixels, with ten widths below eight. This is a selective diagnostic with correlated, approximate boxes.

| Waste input | Frames with overlap / 29 | Raw proposals | Warm frame p50 / p95 ms |
|---|---:|---:|---:|
| 640 full | 1 | 51 | 11.33 / 17.71 |
| 1280 full | 3 | 116 | 21.47 / 32.51 |
| Four overlapping 60% crops at 640 | 5 | 206 | 43.04 / 71.31 |

Tile totals include overlaps before cross-tile merging. Both additional 1280 overlaps were the cabinet in vid0181 labeled plastic cover. Tiles also overlapped vid0246 and the flat item in vid0316, the latter labeled bottle cap. Among 14 probe frames from dynamic clips, coverage was 0, 2 and 4 respectively. All three methods covered one of 15 static samples. No tile result demonstrates tracking or an event. Cost and misclassification argue against enabling these passes.

**Temporal alternative.** In an eligible full view `Stream.observe` runs the action trigger instead of the direct object state machine. The detector and tracker still run for overlays, and detector failures can interrupt processing. An action proposal alone cannot attribute a person, verify a landing or establish intent. Full-frame support requires one monitored rectangle and no exclusions, bins or permitted collection zones. A policy conflict keeps the protected rule path. There was no relaxation of these gates.

[Timestamp-context research](https://arxiv.org/abs/1912.01326) motivated preserving the original context duration while comparing more frequent decisions. [Single-frame localization](https://arxiv.org/abs/2003.06845) motivated checking weak timing separately from dense labels. [Kim et al.](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Kim_K-Fold_Ensemble_of_Hiera_and_VideoMAE_for_Illegal_Waste_Dumping_WACVW_2026_paper.pdf) motivated grouped ensembles here. This is a different causal protocol and architecture. The [ERIS checkpoint](https://huggingface.co/ERISLab/iwdd2027-eris) is MIT-tagged and describes a ViT window classifier with a one-onset decoder. Public training overlap with these development clips could not be excluded. No external model code, data or weights were imported. The original [TorchVision weight terms](https://github.com/pytorch/vision#pre-trained-model-license) and MIVIA training-purpose limits still apply. Distribution and deployment rights remain unverified.

## Experimental comparisons

**Sampling.** The training cache grabs source frames as they become due. The dashboard benchmark first subsamples by `max(1, round(fps/5))` and then applies the model sampler. This gives 1,637 cached versus 1,629 replay windows. All 30 development positives had a complete window and some estimate within the tolerance before score filtering. Two positives had at most four standard windows. A separate [matched extraction](../evaluation/garbage/stage1_windows.py) checked media and frame counts, using the same pinned MC3 encoder. Each phase sees the original four-window history. A single cooldown spans both phases. The adjacent experiment causally averages the current and preceding scores, keeping the current offset. No future data or forced end-of-file alert.

| Matched windows, no storage | TP / FP / FN | Precision | Recall | F1 | Alerts on normal |
|---|---|---:|---:|---:|---:|
| Prior context, standard | 10 / 6 / 20 | 62.5% | 33.3% | 43.5% | 2 |
| Prior context, two phases | 10 / 6 / 20 | 62.5% | 33.3% | 43.5% | 2 |
| Reliability MC3 motion, standard | 4 / 3 / 26 | 57.1% | 13.3% | 21.6% | 0 |
| Recovered context, standard | 11 / 6 / 19 | 64.7% | 36.7% | 46.8% | 2 |
| Recovered context, two phases | 10 / 8 / 20 | 55.6% | 33.3% | 41.7% | 2 |
| Recovered, adjacent averaging | 8 / 5 / 22 | 61.5% | 26.7% | 37.2% | 1 |
| Regularized motion and contrast probe at .85 | 5 / 8 / 25 | 38.5% | 16.7% | 23.3% | 1 |
| Four-fold context ensemble at training-selected .75 | 10 / 9 / 20 | 52.6% | 33.3% | 40.8% | 4 |
| Same ensemble at .85 | 3 / 3 / 27 | 50.0% | 10.0% | 16.7% | 1 |

The saved motion model's published 5/2/25 was on cached windows. The replay phase moved vid0334 off time. The saved context model gained vid0311, reaching 4/2/26. These differences are why the integrated result takes precedence. Doubling temporal density to 3,228 windows increased early triggers, with four misses while disarmed on the recovered head. Smoothing lost brief peaks. Neither justified the extra encoder cost.

**Scene dependence.** A [5,377-parameter logistic probe](../training/iwdd_contrast.py) removed absolute appearance means, kept motion and causal differences, downweighted large groups and balanced classes by clip. A single L2-regularized CPU fit used training-only statistics and window centers for localization. The best eligible development grid point above was weak. Reducing capacity alone did not solve transfer.

The [four-fold study](../training/iwdd_groups.py) assigned each of 129 training groups intact to one of four folds of 79 clips. Each fold model trained on 237 clips with its own normalization for six fixed epochs on CPU. All 316 out-of-fold scores came from a model that excluded that scene group. The protocol was motivated by earlier development outcomes, so it is a diagnostic. The training-only grid selected .75 at the previous rate allowance, giving 23/36/130, 39.0% precision, 15.0% recall, 21.7% F1 and nine normal alerts in 4,581.52 s (7.07/h). At .85 it scored 14/21/139. Of the 130 misses at .75, 108 never crossed, 14 alerted only off time, seven were disarmed and one lacked a window. Averaging the four heads on development failed the normal-alert constraint at .75. This transfer gap and the smaller training sets limit what one can infer from a single development win.

## Full application result

[Paired results and per-clip outcomes](../evaluation/garbage/stage1_results.json) include all 60 development clips. The [report generator](../evaluation/garbage/stage1_report.py) checks the same source hashes and all 7,596 observation times against the prior integrated replay, verifies the actual action digest and compares outcome counts with the matched window runs. Both runs use isolated review storage, one eligible full-view polygon and the real actor, waste and tracking passes. Every stored frame was decoded. No action fallback, reported processing failure or duplicate match occurred.

| Profile | TP / FP / FN | Precision | Recall | F1 | Delay p50 / p95 s | Decodable sequences |
|---|---|---:|---:|---:|---:|---:|
| Retained action | 10 / 6 / 20 | 62.5% | 33.3% | 43.5% | 1.733 / 2.400 | 16/16 |
| Stage 1 | 11 / 6 / 19 | 64.7% | 36.7% | 46.8% | 1.667 / 2.303 | 17/17 |

One additional dynamic event matched, with no lost matches. Stage 1 reached 6/15 dynamic, 5/15 static, 1/5 night and 1/3 low-light positives. Recall was 2/6 on clips below 10 s, 3/13 from 10 to below 25 s and 6/11 at 25 s or longer. The repeated development comparisons make these optimistic. A descriptive paired bootstrap of 38 groups, 10,000 resamples, seed 317, put the central 95% range for the F1 change at **−2.1 to +10.9 percentage points**. This includes zero and omits selection uncertainty.

Both profiles produced 14.68 unmatched alerts per total video-hour, including timing errors, and 9.16 alerts per normal hour. Both rates use short clustered clips. Full post-roll was truncated on every sequence because the action path stores through the decision. No claim of full incident coverage. Stage 1 ran at 14.88 sampled calls/s including decode, processing p50/p95 38.818/81.582 ms, peak RSS 2,029.9 MiB, sampled device memory 495 MiB. Earlier action ran at 14.56 calls/s, 41.796/86.108 ms, 2,028.2/1,979 MiB. CPU studies and regressions overlapped parts of the new replay and the earlier run also had contention. Model creation is excluded. These differences do not establish a speedup.

### Failure inventory

* **16 silent misses** had in-time estimates below .85. Static clips were 0001, 0026, 0058, 0125, 0129, 0195, 0349, 0386, 0483 and 0494. Dynamic clips were 0004, 0246, 0400, 0442, 0484 and 0486. On 0058 the small bag near the stairs remained after the person moved away, yet the in-time score peaked at .056. In 0484 the off-time peak was .805 and the in-time peak .427. In 0442 it reached .837. A common score reduction would also admit many unrelated peaks.
* **Two early alerts blocked later matching windows.** Vid0316 estimated 0.846 s vs onset 6 s, and vid0334 estimated 10.210 s vs 21 s. Vehicle activity precedes the labeled actions. Later in-time maxima were .956 and .938. The trigger requires three calm windows and 15 s to rearm. Vid0181 was the remaining off-time miss, at 17.724 vs 24 s, with an in-time maximum .836. Vid0076 had an extra at 14.807 s before matching at 33.599 vs 34 s. These four false positives occurred in positive videos.
* **Two normal alerts.** The previous scooter scene 0434 went quiet. Vid0448 replaced it at 1.815 s, with an animal crossing grass near a person. Vid0500 retained a false alert during rain and flashing vehicle lights. These visual checks describe the scenes and do not establish model attention. Vid0365 recovered the additional hit at 2.113 vs 3 s near a car boot. Both 0365 (.85208) and 0448 (.85037) are especially close to the operating point.
* **Calibration.** The mean emitted score was .891 against .647 event precision, previously .929 against .625. This compares selected alerts with first-onset correctness, not a probability calibration curve. The ranking loss and weak labels give no probabilistic interpretation. [Temperature scaling](https://proceedings.mlr.press/v70/guo17a.html) needs representative calibration data and a defined outcome. A monotonic remapping alone cannot fix ranking. No score was converted to a probability, and the retained model's .90 threshold is unchanged.

## Monitoring and confirmation

The registered path runs `VideoSource.read` → `CameraPipeline._worker_loop` → latest-frame handoff → `_ai_worker_loop` → `dashboard.process_frame` → `Service.process` → `Stream.observe`. The legacy adaptive garbage stride does not skip the shadow/review pass. Direct file input uses a separate context. The 60-clip benchmark calls the processing function directly. Slot denial or pending-frame replacement cannot explain its low recall.

**Why the gallery was empty.** A read-only query of the local store at inspection found zero review rows, including zero confirmed rows awaiting projection. The history had 131 trespass and 125 parking entries and no garbage entries. This is a snapshot, without historical process-environment or slot logs. The default `original` profile runs in `shadow` and writes no reviews. In `review`, a candidate goes through evidence validation, then `Repository.save` creates a pending row. The admin decision route in [web.py](../garbage_monitoring/web.py) calls `_publish_review` in [dashboard.py](../backend/dashboard.py) only on confirmation. The page now distinguishes shadow, disabled and review states and links administrators to disposal review. No real review was confirmed. Synthetic tests cover retry after failed history write and one projection across repeated confirmations.

**Current saved rules.** The sidewalk source has a hidden enabled full-frame exclusion and no monitored disposal region. It must not generate a disposal review. The bags source has a hidden enabled full-frame monitored zone plus a visible parking region. Visibility does not disable analysis. The parking alert on this source reproduced in the isolated worker test. There is no evidence of a disposal event being recategorized. Previous controlled full-view action replay missed the sidewalk toss even when eligible. Its source vid0317 is a training clip. Bags derives from validation vid0381. Neither is independent evidence of accuracy.

**Worker changes.** Six wall tiles can preview video, while the configured limit is two registered AI cameras. A third request without a swap returned HTTP 409 in both live-worker tests on local files. No slot increase or rotation was introduced. Switching monitored cameras can demote an existing camera. An explicit swap now attempts to restore the previous camera if the replacement fails synchronously, reports a failed restoration and refuses a switch if demotion fails. An asynchronous remote failure after successful admission still needs operator attention.

Both registered file readers previously advanced during cold model startup, and the live freshness guard rejected their first decoded frames. For files only, the reader now publishes its first image and waits outside the locks for the first inference of a new generation. Stop or demotion interrupts the wait and a ten-second bound prevents indefinite blocking. File observation gaps still use the media clock. Live capture age, frame replacement, source-change resets and policy restrictions remain. Playback may briefly hold at startup. A stalled device beyond the bound can still skip footage.

| Two local AI workers, first loop | Sidewalk before → after | Bags before → after |
|---|---:|---:|
| Processing calls | 296 → 336 | 141 → 167 |
| Replaced pending frames | 46 → 6 | 27 → 1 |
| Stale frames | 1 → 0 | 1 → 0 |
| Largest submitted media gap, seconds | 1.333 → .100 | 1.917 → .167 |
| Action windows | 0 → 0, policy blocked | 12 → 14 |

One run each using isolated copies of the actual saved zones, so load and cadence can vary. Both runs yielded one pending bags review and zero automatic projections. Before the fix, onset/decision were 6.185/8.250 s and Chrome played 38 frames. After the fix, 5.742/7.833 s and 48 frames at width 960, including an annotated interaction check. Both rolls were marked short in the latter review. The difference is timing and coverage, not an additional detected event. This is a single-loop comparison and does not certify repeated-loop idempotency with different frame drops. The existing file key rounds release time to tenths, so varying estimates on later loops can create distinct keys.

The admin health endpoint now includes the configured profile, current registered AI IDs and limit, per-camera policy blocking, actual head hash, last score, threshold, window count and above-cutoff observations while disarmed. The review page shows slot coverage separately from past observations. These are diagnostic fields and counts, not actor attribution or calibrated probabilities. They do not redesign storage.

## Parking resolution

Matched the same local car and truck files at 140 + 94 sampled calls per size, original shadow disposal profile, one fixed demo polygon per source and the unchanged five-second stationary rule. Each clip used a fresh model pair. Timing includes replay decode and first-call warm-up. Processing percentiles exclude decode. GPU values measure peak allocated Torch tensors per clip, taking the larger peak, not total device memory.

| Shared person/vehicle input | Car / truck decision s | TP / FP / FN | Replay calls/s | Processing p50 / p95 ms | Peak GPU / RSS MiB |
|---|---|---|---:|---:|---:|
| Default 640 | 11.3 / miss | 1 / 0 / 1 | 15.27 | 36.58 / 45.42 | 56.9 / 1530.9 |
| 960 | 11.1 / miss | 1 / 0 / 1 | 15.89 | 46.10 / 58.48 | 94.5 / 1541.7 |
| 1280 | 11.4 / 7.708 | 2 / 0 / 0 | 13.90 | 53.13 / 72.35 | 117.6 / 1551.4 |

1280 recovered the truck again. Relative to 640, throughput fell 9.0%, p95 rose 59.3% and allocated GPU memory roughly doubled. Previous parking-only rates were 16.63 vs 13.23 calls/s. Sequential order and initialization affect throughput, especially the unexpectedly faster aggregate 960 run. The previous fixed-rate truck probe had 8, 13 and 28 qualifying observations at these sizes. More observations can keep a vehicle through the dwell interval. Other tracked outputs also change. Person/vehicle overlay counts across the pair were 39/484, 38/1083 and 45/1086 repeated observations. They are not labels. Ground truth for physical stop time is approximate, multiple cameras can contend for inference and negative-hour coverage is missing. Keep 1280 opt-in for validated views with a parking region. The flag applies to every such view in that process, including shared actor inference. No change was made to parking or trespass decision rules.

## Implementation, verification and reproduction

**Application.** [Action runtime](../garbage_monitoring/action_runtime.py) loads a separate local `models/garbage_monitoring/iwdd_stage1.pt` with a pinned digest, size bound, weights-only deserialization and strict keys. [Configuration](../config/garbage_monitoring.yaml) inherits the prior profile's gates. A missing or digest-mismatched stage 1 file tries the retained action model. If the action path fails, [pipeline.py](../garbage_monitoring/pipeline.py) retains hybrid checks with fresh warm-up. Health exposes the failure and actual loaded hash. The development replay rejects fallback. [Camera manager](../backend/camera_manager.py) contains the slot and startup changes. [Review API](../garbage_monitoring/web.py), [dashboard context](../backend/dashboard.py), the gallery, index and disposal templates, and [review JavaScript](../frontend/static/js/disposal.js) explain coverage and confirmation. No database/schema changes. Training, analysis and replay utilities live in `training/iwdd_{recover,contrast,groups}.py`, `evaluation/garbage/stage1_*.py` and `evaluation/garbage/iwdd_dev.py`.

**Verified locally.** Local logs and traces are under `outputs/stage1/`. Both snapshot archives passed integrity tests. File hashes for the original 25 model artifacts, prior inventoried run results, camera registry and saved zones matched the pre-edit inventory. The production review count remained zero. New evidence tests used isolated temporary stores.

| Check | Outcome | Record |
|---|---|---|
| Unit discovery | 89 passed, including 11 new tests | `unit_final.log` |
| Pipeline regression | 102 passed, 0 failed | `regression_final.log` |
| Zone integration | Auth, CSRF, concurrent edits, dwell, overlap, disposal policy, restart and direct keys passed | `zones.log` |
| Smoke | Local 1080p decode, six detector/ByteTrack frames, login, pages, APIs, templates, 23 assets | `smoke.log` |
| Dashboard | JavaScript syntax passed. Chrome playback and overlay passed on both isolated worker runs | `slots.json`, `slots_fixed.json` |
| Model and replay | Candidate recovery, scoped CPU studies, IoU and timing probes, integrated review replay, parking comparison | `recovered/`, `contrast/`, `grouped/`, `analysis.json`, `probes.json`, `integrated/`, `parking.json` |

New checks are in [slot tests](../tests/test_ai_slots.py), [action tests](../tests/garbage_monitoring/test_action.py) and [review tests](../tests/garbage_monitoring/test_review.py). Tests include blocked policy, fallback digest, stream-local suppression, slot refusal and swap restoration, cold-start file pacing, live clock continuity and role-specific empty gallery text. The prior external-feed and configuration synchronization results remain historical. Camera-worker changes were tested with local sources and controlled scheduling, without a public-network soak.

**Reproduce offline** from the project root with the existing GPU environment, locked local data, previous source-matched caches, prior replay traces and fit folders. Node and Chrome are needed for worker playback. The scripts create new result paths. The local files are Git-ignored. The application needs the separate candidate export for the optional comparison. On this machine that export is already installed. A new fit with a different digest must be reviewed before use. Do not overwrite the original model.

```powershell
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
$run = 'outputs/stage1-repeat-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
& $py -B -m training.iwdd_recover "$run/recovered"
& $py -B -m evaluation.garbage.stage1_windows "$run/windows"
& $py -B -m evaluation.garbage.stage1_analysis $run "$run/analysis.json"
& $py -B -m evaluation.garbage.stage1_probes "$run/probes.json"
& $py -B -m training.iwdd_contrast "$run/windows" "$run/contrast"
& $py -B -m training.iwdd_groups "$run/windows" "$run/grouped"
$src = "$run/recovered/mc3_18_context.pt"
$dst = 'models/garbage_monitoring/iwdd_stage1.pt'
$sha = '7c4db42c1c84ffab64e84a143839288bc92815a578af9a198ce2ba0d7f6a8dac'
if ((Get-FileHash $src).Hash -ne $sha) { throw 'Different recovery digest' }
if (!(Test-Path -LiteralPath $dst)) { [IO.File]::Copy((Resolve-Path $src).Path, (Join-Path $PWD $dst), $false) }
if ((Get-FileHash $dst).Hash -ne $sha) { throw 'Unexpected installed candidate' }
& $py -B -m evaluation.garbage.iwdd_dev "$run/integrated" --profile stage1 --device 0
& $py -B -m evaluation.garbage.stage1_system parking "$run/parking.json"
& $py -B -m evaluation.garbage.stage1_system slots "$run/slots_fixed.json"
& $py -B -m evaluation.garbage.stage1_report $run "$run/summary.json"
& $py -B -m unittest discover -s tests -t .
& $py -B -m tests.pipeline
& $py -B -m tests.zone_integration
& $py -B -m tests.smoke --video videos/demo_videos/garbage_throwing/garbage_throwing_02.mp4
node --check frontend/static/js/disposal.js
```

The report generator can also read the initial `slots.json` when present. That run predates the startup fix. Timing, frame drops and estimated onsets may vary on repeat. No model download or new dependencies are needed on this workstation.

**Operation and rollback.** In a fresh PowerShell session, launch the existing GPU environment with `& $py -B dashboard_pro.py` after setting `$py` above. The default profile stays in shadow. For supervised diagnostics only, set `$env:CIVICGUARD_GARBAGE_PROFILE='stage1'` before launch. Keep shadow for observation, or explicitly set `$env:CIVICGUARD_GARBAGE_MODE='review'` for pending review storage on authorized inputs. Check AI assignment and the admin health page. Leave exclusions and collection policies intact. To revert the trained profile, set the profile to `action` and restart. A clean environment restores original shadow. The separate opt-in parking switch is `$env:CIVICGUARD_PARKING_IMGSZ='1280'`.

For a source rollback, stop the process, compare the two local snapshots outside the live tree, and restore only the edited code and UI files after checking for later work. The UI archive stores base names. Restore templates under `frontend/templates` and `disposal.js` under `frontend/static/js`. Remove only the new profile and anchor from YAML if rolling back that change. Preserve current zones, registry, models, original results, databases and evidence. Do not use a whole-tree Git reset.

## Remaining work

**No-go for unattended use.** Precision, recall, F1 and normal-hour alert targets remain unmet. The current experiment adds one development hit, with no independent improvement established. Do not tune on the three remaining reserve clips or the consumed sample. The most useful next work is to obtain rights-cleared, camera-disjoint footage with hard negatives and small, distant, nighttime and occluded incidents. Label short object tracks, actors, release, landing, repeated activity, retrieval and permitted destinations. Review uncertain intervals independently. Measure class-aware target coverage and association before changing ByteTrack. Compare localized motion with full-frame context and use a calibration split separate from early stopping. Freeze the result before a fresh blind test. About six independent negative hours with zero alerts would only just support an illustrative one-sided 95% Poisson upper bound of 0.5/h. More sites and much broader coverage are needed. Evidence storage redesign remains outside this stage.
