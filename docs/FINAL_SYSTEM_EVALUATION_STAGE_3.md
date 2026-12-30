# CivicGuard AI • Stage 3 implementation and evaluation

28–29 December 2026 • Local research • [Structured results](../evaluation/stage3_final_results.json) • [Run and recovery](#run-and-recovery)

## Decision

**Keep the shipped original detector in shadow mode.** The optional Stage 3 disposal model detected 12 of 30 labeled development events, with five false positives. The previous best integrated model found 11 with six false positives. A new motion check found a later sidewalk drop. Both garbage clips generated human-review candidates in the isolated demonstration. These results still fall short of reliable detection.

The independent pilot comprised 11 clips, 423.668 seconds, 2,122 sampled calls and 17 reference events across three tasks. It caught one of one dumping event, three of 13 restricted-area entries and one of three vehicle stays. A motorcyclist waiting for cross traffic triggered another parking alert. All six incident clips played in Chrome after a fresh backend load. Two had incomplete temporal coverage. These counts are too small and too concentrated by site to estimate deployment accuracy.

| Use | Decision | Conditions |
|---|---|---|
| Academic demonstration | **CONDITIONAL GO** | Use the six documented videos, the supplied demonstration polygons in an isolated store, GPU profile and an administrator for reviews. All six produced records in both the fixed replay and final worker test. Explain partial evidence, delayed recognition and the difference between an incident and a confirmed violation. |
| Supervised experimental monitoring | **CONDITIONAL GO** | A controlled, attended research pilot with site permission, explicit boundaries, independent manual observation of misses, restricted local storage and operator review. Start with one AI feed. Record quality, frame age and gaps. Never depend on the alert to initiate a safety response. |
| Operational or punitive use | **NO-GO** | Recall, parking false positives, incomplete evidence, live frame age, unverified site generalization and retention governance preclude use. No identity inference, automatic sanction or claim of illegality. |

## Starting point and what was preserved

I used the [reliability audit](RELIABILITY.md), [Stage 1 study](DETECTION_IMPROVEMENT_STAGE_1.md), [Stage 2 archive evaluation](EVIDENCE_IMPROVEMENT_STAGE_2.md), [Stage 1 results](../evaluation/garbage/stage1_results.json), [Stage 2 results](../evaluation/evidence_stage2_results.json), [prior holdout study](../evaluation/garbage/INDEPENDENT.md), the two garbage skill files and the local fit, tracking, policy and browser artifacts. The 105 unit and 102 pipeline checks reported in Stage 2 were the regression floor. The baseline is a dirty, reorganized checkout at Git HEAD `8fbea81d8682a44e098e05f661fbfe3cfcd4d492`. A Git reset would lose work.

Before implementation I archived 226 source/configuration entries, 361 historical images and two history files, and made a SQLite backup of the disposal database. There was no live incident database at that checkpoint. Local records are under `outputs/stage3/checkpoint/` with status, manifests, hashes and recovery ZIPs. The original Stage 2 inventory also matched at intake. The scoped implementation plan is in `outputs/stage3/plan.md`. All replay, auth, browser, migration and fault writes used isolated stores. Raw videos, screenshots, credentials, SQLite files and checkpoints stay local and outside Git.

**The live workspace changed independently of the evaluation during a session gap.** The initial sidewalk entry was a hidden, enabled full-frame exclusion at revision 2. The later file contains a visible, enabled near-full monitored quadrilateral at revision 4. Its save time is 19:25 local. The operational history grew from 256 to 257 records and an incident database appeared. All original records remain and the original alert bytes form a prefix of the current log. The current database passed SQLite integrity checks, with 22 demo, 91 live and 144 unknown records, zero test records. I left these later changes intact. Of 7,417 protected files, ten differed on reconciliation. Seven are intentional code/configuration edits, and three are the changed zone file and two appended history files. All 361 original images, inventoried weights, datasets, videos, prior runs and prior output files matched their original hashes. See `preservation` in the JSON. The archive is private.

## What the baseline numbers measure

Stage 1 previously measured about 9% lower parking throughput at 1280 than 640 on the two parking examples. Stage 2's before and refined passes measured 6.820 and 6.756 calls/s. The eight zone callbacks went from eight to four stored events across two passes, removing four repeats. Playable archive movies went from zero to five, including one disposal proposal. All 30 assets and five Chrome playbacks passed, although just two clips had the full requested time interval. The earlier inventory covered 600 files. These are historical results. The paired test below starts from the already refined Stage 2 checkout.

The comparable disposal test uses 60 locked development clips, 38 scene groups, 30 positives, 30 negatives, 7,596 observations and 786.305 negative seconds. One match per video within ±2 seconds of the published first onset. An off-time detection costs an FP and a miss. Another prediction on a matched clip is an FP. Use the detection time for latency and the estimated release for matching. The same detected event can cover several physical releases.

| Implementation | TP / FP / FN | Precision | Recall | F1 | Qualification |
|---|---:|---:|---:|---:|---|
| Original | 0 / 0 / 30 | undefined | 0% | 0% | Integrated development replay |
| Hybrid | 2 / 1 / 28 | 66.7% | 6.7% | 12.1% | Same split, motion and object verification |
| Early action model | 10 / 6 / 20 | 62.5% | 33.3% | 43.5% | Integrated, see Stage 1 prior |
| Reliability trial | 5 / 2 / 25 | 71.4% | 16.7% | 27.0% | Cached validation, separate zero-normal-alert selection rule, excluded from paired claims |
| Stage 1 | 11 / 6 / 19 | 64.7% | 36.7% | 46.8% | Integrated opt-in model |
| Stage 2 | 11 / 6 / 19 | 64.7% | 36.7% | 46.8% | Stage 1 result carried over. Evidence work did not independently remeasure this split |
| Stage 3 | **12 / 5 / 18** | **70.6%** | **40.0%** | **51.1%** | Integrated opt-in model. All 60 clips used the selected hash without fallback |

The development F1 gain is 4.26 percentage points. A paired bootstrap over the 38 groups, 10,000 draws with seed 317, yields a broad 95% interval from −15.2 to +24.8 points. The same data guided model selection. Both Stage 1 and Stage 3 produced two normal-clip alerts, **9.16 per negative hour**, and zero duplicate matches. Stage 3 decision delay was 1.15 / 2.09 seconds at median / p95. All 17 review sequences were readable. Development throughput was 5.69 sampled calls/s, median / p95 processing 76.9 / 306.6 ms, peak process RSS 2,096 MiB and sampled GPU memory 1,165 MiB. Median per-video process CPU and device GPU were 9.95% and 37.7%. This run overlapped the local stress test. The old 13-clip test remains consumed. No result here makes the previous five independent misses disappear.

## Failure investigation

For every development clip the JSON stores group, subtype, lighting, first onset, window support, peak scores, predicted releases, actor and object support near applicable intervals, the earlier reason and the final evaluation. The underlying camera-local traces are in `outputs/stage1/integrated/`, `outputs/stage3/diagnosis/` and `outputs/stage3/integrated/`. Manual observations below describe visible confounders. They cannot prove which pixels caused a neural score.

Stage 1 had 16 below-threshold misses, two where an earlier alarm had disarmed the trigger and one other off-time-only miss. Seven of the 19 misses had no nearby person detection, 12 lacked a tracked waste item and two lacked even a raw proposal. The action route can still fire anonymously. Object association failures explain why relying on a continuously tracked tiny item would lose coverage.

| Development ID suffix | Observation and failure | Stage 3 change |
|---|---|---|
| 0001, 0004, 0026, 0058 | Pole/bin occlusion, distant vehicle, furniture near lower edge, dim bag and shadow on steps | All missed. The first motion prototype proposed a furniture shadow and a light change |
| 0076 | Overhead activity by trees, earlier extra release at 14.8 s plus true hit near 34 s | One match at 32.02 s, close to tolerance edge |
| 0125, 0181 | Unloading into existing waste, unloading behind a van. 0181 previously fired around 17.7 s for a 24 s label | Both recovered at 6.80 and 24.34 s |
| 0128, 0157, 0365 | Prior matches lost. 0128 had two nearby person observations and zero raw waste proposals | 0128 fires at 1.38 s for a 7 s label. The other two go quiet |
| 0129, 0195, 0246 | Monochrome scooter near a car, parked-car occlusion, night van | All missed |
| 0316, 0334 | Early peaks around vehicle activity or a distant forest road. Strong near-onset scores arrived during suppression | Still off-time at 3.00 and 10.78 s for labels 6 and 21 s |
| 0349, 0386, 0400 | Distant pile and car, IR silhouette, obstructed or privacy-masked car door | All missed |
| 0442, 0484 | Partial actor behind roadside objects, partial vehicle | Recovered at 7.22 and 6.87 s |
| 0448, 0500 | Normal activity including an animal or a person and rain with flashing vehicle lights | Both still false alarms, releases at 0.78 and 2.52 s |
| 0483, 0486, 0494 | Distant curb, signs, foliage and distant car | All missed |

### Sidewalk sequence

I checked the 342 decoded frames, full-scene and close-up sheets and 114 stride-three calls at 30 source FPS. Local sheets are `diagnosis/frames0.jpg` through `frames300.jpg`. The source is a cut from exposed training video 0317. It is a diagnostic example. No filename, coordinates or expected time enter the detector.

* The person enters around frame 44, with detections from about 66. An arm movement is visible near 155–161. Light pieces appear separate near 163 and reach the tree bed near 174–178. Another light object moves near 217–220 and appears settled by about 230.
* A darker object separates around 254–256, lands by 279–282 near image position (690,390) and remains through frame 341 as the person departs. The item type, intent and permission cannot be established. The first-onset reference is about 5.5 seconds. The last drop is a distinct later movement.
* With an eligible full view, Stage 1 processed all 11 action windows and peaked at 0.488 around 7 s against 0.85. The same local person ID appeared in all 35 relevant observations. Raw waste boxes appeared in 26, often on a torso or a very broad region. No stable waste track survived. The original 10 s warm-up and long post-event requirement also leave almost no opportunity in 11.4 s of footage. With the initial saved exclusion the full-view route was blocked before classification.
* The Stage 3 sampled run estimated release / landing / decision at 8.50 / 9.40 / 10.60 s. The detected patch was (668,372)–(720,404). The 0.760 score measures the persistent pixel fraction. The final asynchronous worker proposed an earlier movement at 7.10 s and decided at 9.40 s. These timing differences matter. **The sampled detection is outside ±2 s of first onset** and scores as an FP plus FN under that rule. The review clip nevertheless shows the later drop. The worker result alone cannot establish repeatable first-onset localization.
* A near-full hand-drawn polygon also keeps the full-view action branch off. In the editor, an administrator can select a monitored disposal zone, choose **Preview full frame**, review coverage, then Undo or explicitly Save. This edits only the selected outline. Authorized areas, collection zones, enabled exclusions or additional monitored polygons still prevent the whole-view shortcut. Do not expand a camera boundary merely to reproduce the demo.

## Data and model selection

The [MIVIA publisher manifest](https://raw.githubusercontent.com/MiviaLab/IllegalWasteDumping/f07cce9f43839482425cb6668e6580f1efb616db/README.md) describes 400 training and 100 public-test videos. The [contest](https://mivia.unisa.it/iwddcontest2027/index.html) describes a balanced benchmark. I treated the release as research material and kept media and learned weights local. Public availability does not settle deployment rights. There are binary labels and one timestamp, without exhaustive hand trajectories, actor and material boxes, intent labels or authoritative camera IDs.

| Partition | Clips / groups | Static / dynamic / normal | Night / low light | Resolutions | FPS range |
|---|---|---|---|---:|---|
| Train | 316 / 129 | 75 / 78 / 163 | 29 / 18 | 29 | 6–60 |
| Development | 60 / 38 | 15 / 15 / 30 | 6 / 3 | 10 | 6–50 |
| Quarantine | 108 / 62 | 30 / 31 / 47 | 14 / 7 | 15 | 6–59.94 |
| Prior test pool | 16 / 16 | 5 / 1 / 10 | 1 / 0 | 8 | 12.36–30 |

I verified split hashes and group and byte-hash separation. [The input audit](../evaluation/garbage/IWDD.md) flagged 31 clips for timing, duration or onset problems. Its frame and reflected-view near-duplicate screen found no active cross-split similarity at 0.85, maximum 0.812. Grouping cannot guarantee site independence. Most footage is bright. Distant, overhead, oblique and night scenes, bulky bags, small light pieces, vehicle unloading and existing piles have different cues. Material-specific coverage, especially bottles, cannot be counted reliably from these labels. Three training positives lacked an eligible onset window. Training used 150 usable positives and 163 negatives. The new lobby and street examples stayed out of fitting. Carrying, retrieval, temporary placement, walking, normal bin handling, clutter, rain, animals and passing traffic informed the audit. Sanitation and permission labels remain sparse. I did not invent box annotations or treat footage without a clear license as training data.

### Experiments actually run

* **Threshold and temporal selection.** On the Stage 1 features, thresholds 0.75 / 0.80 / 0.85 / 0.90 / 0.95 produced TP–FP pairs 12–11, 12–8, 11–6, 7–3 and 2–2. The first two produced four and three negative alerts. Retain the two-normal-alert development selection budget. With the new head, waiting zero, one, two, three or four hops produced F1 of 51.1, 51.1, 47.8, 40.0 and 40.9%. Extra delay had no demonstrated benefit. The shared cooldown requires 15 s and three scores below 60% of the operating threshold to rearm.
* **Small items.** Prior 29-target development probes yielded 1 match at 640, 3 at 1280 and 5 using tiles. Medians were 11.3 / 21.5 / 43.0 ms with 51 / 116 / 206 proposals. These are proposal matches, not event scores. I tested a consistent local crop across each 16-frame window, selected using smoothed clipped motion. A global branch preserves scene context. The frozen MC3 encoder extracted 9,998 aligned windows across 376 clips in 965.39 s with 313 MiB peak allocated CUDA memory.
* **Training.** I trained two 833,906-parameter temporal heads using the frozen Kinetics encoder, sequence-level context, onset ranking and offset regression. Each mixed training sequence uses one random interpolation factor for all its frames. Validation and runtime mix the global and local features equally. This preserves motion order. Seed 317, batch 16, AdamW, learning rates 0.0006 and 0.00015 for the projection, weight decay 0.02, gradient norm cap 2, dropout 0.32 and 0.25, localization radius 1.25 s, rank weight 0.5, offset weight 0.25. Fixed learning rates, maximum 32 epochs, patience seven. Thirteen thresholds from 0.5 through 0.999 were evaluated at each epoch. Match quality under the alert budget determined selection. Loss is an optimization diagnostic.
* **Verification.** The bounded grayscale history covers at most 50 samples at 480 × 270. It checks background stability, an isolated sustained change, downward movement through two transient observations, a nearby unique temporary person track, separation and departure. It rejects plausible body or vehicle pixels and resets on discontinuities. It cannot infer ownership. Full-view proposals and local releases share a cooldown. The first version proposed three development events including shadows and a sack edge. Shape and surrounding-ground checks removed all three. The refined local branch added **zero** development hits. Its sidewalk success is exploratory.
* **Safety.** The Stage 3 head is loaded with byte-size, SHA-256, architecture and feature-version checks and restricted weight loading. Fallback is Stage 1, then the prior action head, then the existing hybrid path. Missing or incompatible models are visible in health. A fallback run must be excluded from a selected-head benchmark. Policy checks and review gates remain in place. Pixel fractions and action scores have distinct labels in the dossier, history and export.

| Feature input | Selected / stopped epoch | Train / validation loss at selection | Threshold | TP / FP / FN | Precision / recall / F1 | Last F1 | Fit wall / peak CUDA |
|---|---|---|---:|---|---|---:|---|
| Motion crop only | 11 / 18 | 0.376 / 2.154 | 0.900 | 8 / 9 / 22 | 47.1 / 26.7 / 34.0% | 15.4% | 10.91 s / 1,003 MiB |
| Global and motion crop | 21 / 28 | 0.398 / 2.040 | 0.925 | 12 / 5 / 18 | 70.6 / 40.0 / 51.1% | 40.0% | 15.40 s / 1,501 MiB |

Crop-only recovered just one static event. The combined head recovered five static and seven dynamic events. Both detected one nighttime positive. Final validation losses rose to 2.475 and 2.197 while training losses fell. Saving the last epoch would have hurt both runs. The selected mixed head at 0.90 would instead produce 10 TP / 9 FP with three normal alerts. At 0.975 only five hits remain. The scores are uncalibrated and more permissive triggering can consume the cooldown early. Both intermediate weights, full loss histories, threshold grids and settings remain under `outputs/stage3/fit/{crop,mixed}/`. The opt-in copy is `models/garbage_monitoring/iwdd_stage3.pt`, SHA-256 `a8c82685abe76594e77a1a32555d4d05eaa1a94e6f01ea29111207ebd9b7e7d2`. No existing head was replaced.

I deferred end-to-end unfreezing, additional schedules, another hard-negative retrain and detector fine-tuning. The current transfer head already overfits, there are few positive groups with reliable localization, and no new verified box corpus. A heavier backbone would also compete with the two detectors and video encoding on 4 GiB. The frozen-feature route was actually trained on this host.

## Research and engineering choices

I checked primary papers, repositories and model cards, and queried Hub metadata for five candidate repositories. The JSON records their revisions, license tags and listed weight files. File availability is distinct from loading a checkpoint safely or having production rights. I ran the local verified models. I did not execute remote training code or rely on an unreviewed pickle. Published rates below have different labels, crops and hardware.

| Approach and primary sources | Evidence and decision |
|---|---|
| [Almorsy et al., X3D](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Almorsy_X3D-Based_Illegal_Waste_Dumping_Detection_with_Temporal_Localization_WACVW_2026_paper.pdf) and [Bhat et al., onset estimation](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Bhat_Boundary-Sensitive_Start-Time_Estimation_with_Onset-centric_temporal_detection_for_Illegal_Waste_WACVW_2026_paper.pdf) | The X3D paper reports 0.839 F1 and 0.774 temporal score in its Table 2 setting. Bhat separates onset timing from classification. Window ranking and a bounded delay experiment address the same timing problem here. Their results do not transfer to this split or imply a distributable, verified project checkpoint. |
| [Hiera and VideoMAE ensemble](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Kim_K-Fold_Ensemble_of_Hiera_and_VideoMAE_for_Illegal_Waste_Dumping_WACVW_2026_paper.pdf), [VideoMAE base](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics), [Video Swin Tiny](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.swin3d_t.html) | VideoMAE Kinetics-400 safetensors are tagged CC BY-NC 4.0. Swin3D-T has a K400 checkpoint and 77.715% top-1 with 32-frame inputs and multi-clip testing. Both require adapted temporal labels and new decoding / pre-processing. Full fine-tuning and multiple folds compete for memory on this GPU. Neither card provides accuracy for this camera population. |
| [PyTorchVideo models](https://raw.githubusercontent.com/facebookresearch/pytorchvideo/main/docs/source/model_zoo.md), [Torchvision MC3](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.mc3_18.html) | Published K400 checkpoints include X3D-XS at 69.12% top-1 and 0.91 GFLOPs per view, and SlowFast R50 4×16 at 75.34% and 36.69 GFLOPs. The reported protocols use 30 views. X3D is the most promising low-cost next encoder. SlowFast needs a two-rate input path. MC3 has 63.96% K400 top-1 and 43.34 GFLOPs. Its existing cached features and verified local inference made comparable validation practical. [Torchvision](https://github.com/pytorch/vision/blob/main/LICENSE) and [PyTorchVideo](https://github.com/facebookresearch/pytorchvideo/blob/main/LICENSE) code terms do not confer clearance to redistribute training videos. |
| [ERIS weight card](https://huggingface.co/ERISLab/iwdd2027-eris) and [adapter code](https://github.com/arkel23/PEI2V_WasteVision27) | MIT-tagged `iwdd_s4.pth`, frozen image ViT-B/16, adapters and temporal head, 16 frames at 5 Hz. Viable research comparator. The default decoder predicts one onset per video and the listed code uses its own Torch/timm environment. Public-test window exposure and possible overlap with evaluation groups prevent a clean independent claim here. No comparable independent rate was established. |
| [YOLO26](https://docs.ultralytics.com/models/yolo26/), [Ultralytics licensing](https://www.ultralytics.com/license), [RT-DETR R50](https://huggingface.co/PekingU/rtdetr_r50vd) | The small YOLO26 default head reports 40.9 COCO mAP. Ultralytics offers AGPL-3.0 and enterprise terms. RT-DETR has Apache-2.0-tagged safetensors and reports 53.1 COCO AP, 108 FPS on T4. Both general detectors need labeled tiny items and camera-local verification. The latter also requires a different predictor adapter. Retain the working actor detector. |
| [Rebotnix illegal waste](https://huggingface.co/rebotnix/rb_illegal_waste), [Grounding DINO Tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny), [TACO](https://github.com/pedropro/TACO) and [SAHI](https://github.com/obss/sahi) | Rebotnix lists `kineva_illegal_waste.pth`, CC BY-NC-SA 4.0, for deposits. A static pile cannot establish a new disposal. Grounding DINO has Apache-2.0-tagged safetensors and text-conditioned boxes, useful for **offline, human-checked** labeling. No validated small-release score for these feeds. TACO provides litter masks and categories, with image-specific rights. Tiling increases proposal cost and overlap handling. The measured proposal yield above did not justify continuous tiling. |
| [LogicHOI](https://github.com/weijianan1/LogicHOI), [ByteTrack](https://github.com/FoundationVision/ByteTrack), [CAVIAR](https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/) | LogicHOI has MIT code and DETR initialization for HICO-DET / V-COCO. Still-image interactions cannot by themselves prove release direction or persistence. Confirm dataset rights before training. ByteTrack's MIT implementation associates low-scoring detections with existing tracks. The detector gate and tracker must be evaluated together. CAVIAR's XML and object handling sequences enable tests of entry, re-entry and retrieval without a face model. |

No published minimum RAM, 4 GiB throughput or relevant event precision could be verified for several alternatives. I have left those values unknown. A vendor speed figure cannot establish sustainable host capacity.

## Independent evaluation

**This is a consumed pilot.** I fixed the selected head, threshold 0.925, policy, 1280 parking setting, jitter option, matching code, annotations, file hashes and source code before processing. The one-time start receipt records SHA-256 `d11282bf1d0a3ac20ab87c87c18781c188ea0be1966a36b827a5e7a6f84de473` for the lock. See `outputs/stage3/independent/{lock.json,started,scores.json}`. The JSON contains the measurement and input hashes without footage. This is a prospective test of model predictions, with manual ground-truth inspection before scoring. It is neither double-blind nor independently adjudicated. Do not reuse these clips for a future claim of unseen performance, even though the historical manifest is still named `future_test.jsonl`.

* **IWDD** used the final three group-separated public-test reserves, only after all model choices. The 13 previously consumed clips were excluded. 0417 contains static unloading from a car beside an existing pile. The publisher's reference onset is 4 s. 0466 shows handling at bins, 0283 a littered park with people. The latter two are short, challenging negatives. No fresh dynamic dumping example was available.
* **Lobby** used five publisher sequences and XML from the [EC Funded CAVIAR project / IST 2001 37540](https://homepages.inf.ed.ac.uk/rbf/CAVIAR/), [Grenoble dataset, CC BY-SA](https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/). Walk2, Browse2, LeftBox, LeftBag_PickedUp and Meet_WalkTogether1 share a wide-angle view at 384 × 288, 25 FPS. The publisher does not label every stationary bystander. The same hypothetical rectangle (115,84)–(235,213) applies to all. I converted individual XML boxes to bottom-center feet, omitted the object role, required 1.2 seconds continuously inside for first entry and merged subsequent same-ID visits within the two-second grace. There were 13 episodes. Frame indices align with XML, which ends one frame before the decoded end. LeftBox is unscored for garbage because abandonment of a package has no waste label. The other four are exploratory garbage negatives.
* **Street and park** used three approximately 65-second, 1280 × 720 local captures from enabled public sources, with no audio or credential data exported. Teteg and Kemantren had three manually marked stationary stays. One was a three-wheeler outside the explicit vehicle vocabulary. The second Kemantren zone covered moving road traffic. Gajahwong's play area was a negative for entry and parking. All three were exploratory disposal negatives based on visual inspection. These are new recordings from three views, not proof of novel camera identities or legal restrictions. No operational zones were applied to the test.
* **Exposure** comprised seven scene groups or views by available metadata, including the five sequences from one lobby. Exact-byte and known scene overlap with the training/development groups and six videos were excluded. Camera identities are incomplete. The independent media were never used to fit or choose models. The 11 videos span 0.1177 unique hours. The task-specific denominators overlap.
* **Matching** used all decoded frames and a stride of at least one, rounded source FPS divided by five. Media index/rate was used for IWDD and XML index/25 for CAVIAR. The street clock used strictly increasing presentation times relative to the first frame. A maximum-cardinality one-to-one matching requires the same source, class and designated zone. Release must be within ±2 s of onset. Entry confirmation must fall within the episode ±0.2 s with an annotated foot within 0.2 s and 40 pixels. Parking confirmation must be within the stay, at least 4.5 s after its annotated start with 45-pixel proximity. The half-second allowance is annotation tolerance only. The detector still required 5 s of stationarity. Extras are FPs, with a duplicate flag where eligible. An unmatched reference is an FN. The evaluation excludes unannotated tasks. No extra unscored predictions were observed.

| Module | Videos / hours | TP / FP / FN | Precision / recall / F1 | Negative seconds / alerts | Duplicate rate | Delay p50 / p95 | Calls/s | Captured / fully covered |
|---|---|---|---|---|---|---|---:|---|
| Disposal | 10 / 0.1081 | 1 / 0 / 0 | 100 / 100 / 100% | 375.85 / 0 | 0/1 | 3.19 / 3.19 s | 9.14 | 1 of 1 / 1 full |
| Entry | 6 / 0.0721 | 3 / 0 / 10 | 100 / 23.1 / 37.5% | 65.02 / 0 | 0/3 | 1.84 / 2.27 s | 13.02 | 3 of 3 / 2 full |
| Parking | 3 / 0.0542 | 1 / 1 / 2 | 50 / 33.3 / 40% | 65.02 / 0 | 0/2 | 7.99 / 7.99 s | 7.32 | 2 of 2 / 1 full |

The pooled processing rate was 9.55 calls/s. Per-module rates include co-running tasks. The six predictions yielded six original images, six annotated images and six playable clips, 36/36 assets retrieved and checked, with all six source/category metadata associations correct. A false parking decision can still have correctly labeled and readable evidence. Two partial incidents remained marked partial. A separate read-only audit matched all 319 decoded clip frames to actual source times, verified all 36 hashes, and confirmed that every recorded zone was enabled for the indicated category. Worst downsampled frame MAE was 2.195 and worst clean snapshot MAE was 2.724 out of 255. The archive survived a fresh process and the Chrome review test. Only one disposal occurrence matched. Its release estimate was 5.26 s and its decision 7.19 s. The two publisher-labeled negatives total just 20.95 seconds. There is no independent proof of throwing accuracy.

The recorded negative-only rate was 0 per hour on each task. The wrong parking alert occurred in a **positive video** in its other zone, giving 18.46 FP per hour over all parking footage. At zero observed alerts, the one-sided 95% Poisson upper bound is approximately 3 divided by negative hours. Here the bounds are about 28.7/h for disposal and 166/h for each other task. Even with ideal stationary independent exposure, about six alert-free negative hours per module would be needed for an upper bound near 0.5/h. In practice multiple sites, crowd, lighting and weather strata are required.

Nominal 95% Wilson intervals for precision / recall are 20.7–100 / 20.7–100% for disposal, 43.8–100 / 8.2–50.3% for entry and 9.5–90.5 / 6.1–79.2% for parking. Shared scenes reduce effective independence. **None of the three modules has demonstrated the 90% precision, 85% recall, 87% F1 and ≤0.5 negative alerts/h objectives.**

### Error review and next development work

Only Browse2 and two stays in LeftBag_PickedUp matched. Nearby tracked-person support was sparse in the small overhead views. In Walk2 it occurred on just one of 38 eligible observation ticks. In the two missed LeftBox episodes it occurred on four of 94. One matched Browse2 interval had three nearby IDs and two transitions. These are nearest-foot diagnostics, not identity-switch ground truth. Unlabeled bystanders, overlapping people, occlusion, bottom-center foot bias and weak tracks limit interpretation.

At Kemantren the curb scooter matched at 7.99 s. The second prediction at 31.359 s was a rider waiting in an intersection. The vehicle was nearly motionless for over five seconds. That satisfies the geometric rule but is a false parking event under the annotations. Both Teteg stays were missed. The three-wheeler had 55 supported ticks of 325 across two nearby IDs, the scooter zero of 195. Kemantren's curb target had five nearby IDs, six changes and 20 interrupted runs across 42 supported ticks out of 326. These counts include localization error. Do not lower confidence or shorten dwell on these results.

Keep all settings frozen for this pilot. Return to development footage for overhead person detection, calibrated entry geometry, vehicle-type coverage, queue/exit modeling and annotated release versus retrieval. Use site-configured parking areas away from travel lanes and an approved stop duration. Reserve a different group of continuous, independently annotated sites before the next test. Neither hand-adjusting this pilot's zones nor scoring it again would be an independent improvement.

## No-parking and trespass development checks

The parking ablation replayed the same two clips at 140 and 94 observations with media timestamps. All kept the class-specific confidence checks and the configured five-second dwell. The adaptive test probes at high resolution every fifth call or when neither of the prior two calls saw an in-zone vehicle. The ROI test pads the parking bounds, runs at 640 and maps points back to the full image. Only these diagnostics temporarily replaced the detector wrapper. The initial parking ablation predates the jitter option.

| Actor input | Blue car / truck calls with a ground point inside | Stays found | Combined calls/s |
|---|---|---:|---:|
| 640 | 106 / 12 | 1 of 2 | 11.79 |
| 1280 | 106 / 56 | 2 of 2 | 12.69 |
| Adaptive 640 and 1280 | 106 / 29 | 2 of 2 | 13.18 |
| Padded crop | 107 / 72 | 1 of 2 | 15.25 |
| 1280 with 0.10 association input | 106 / 57 | 1 of 2 | 13.55 |

The 640 run included cold start. The speeds are descriptive, with unequal concurrent load. The crop lost context. More occupied frames did not ensure a stable foot position. The lower input floor split truck observations across two IDs and did not justify changing the actor gate. Fixed 1280 produced better truck coverage than the adaptive mode for little observed cost.

In the first real worker run the truck failed despite a correct sampled result. A full-frame-rate trace independently reproduced the miss. Near 4.54, 5.14 and 5.54 s the bottom center briefly moved just beyond its fixed stop radius. There was also a 1.43 s gap and another temporary ID. The new opt-in rule defers a *modest* displacement, up to twice the diagonal-scaled radius, for at most 0.20 s. It requires a prompt return to the original anchor and cannot confirm during an unresolved excursion. A large displacement, longer excursion or actual boundary exit resets the stop. Rewind and prolonged absence also reset it. There is no sliding anchor or shorter dwell. The repeated worker test recorded both stays and all four other demo records. Queueing, perspective, frequent movement and very sparse observations remain failure modes.

Entry uses the person's bottom-center foot, boundary hysteresis, 1.2 s confirmation and 2 s grace. Vehicle entry stays disabled by default. Controlled tests exercised adjacent and overlapping boundaries, invalid geometry, multiple people and vehicles, different zone IDs, disappearance, re-entry, ID changes, exit, small boundary jitter and continuous stays. Parking tests covered 2, 5, 10 and 30 Hz, a custom eight-second dwell, slow drift, stops below dwell, short and long gaps, rewind and departure. These checks validate state transitions separately from the detector. A partially overlapping footprint whose foot remains outside is not an entry under the configured approximation.

## Six-video application validation

Source registration, authentication, decoding, real inference, source-local ByteTrack, policy and temporal checks, duplicate suppression, archive jobs, SQLite, authenticated API, gallery, review and restart ran with isolated test stores. The test polygons are those in the demo manifest. An identical second source pass added **zero** records. The browser started each actual registered worker, waited for a source loop, then stopped it. This was sequential. All workers started at media time zero.

| Source | Sampled start → decision, s | Worker start → decision, s | Sampled / worker movie frames | Sampled / worker context |
|---|---|---|---:|---|
| Sidewalk | 8.50 → 10.60 | 7.10 → 9.40 | 34 / 48 | short post / short post |
| Bags at kerb | 4.90 → 6.25 | 4.90 → 6.25 | 57 / 53 | full / observation gap |
| Warehouse | 3.80 → 5.01 | 3.75 → 4.95 | 46 / 52 | full / full |
| Corridor | 3.33 → 4.67 | 3.40 → 4.73 | 34 / 36 | short pre / short pre |
| Blue car | 6.40 → 11.40 | 6.57 → 11.57 | 57 / 61 | short post / short post |
| Truck | 1.70 → 7.71 | 1.74 → 7.67 | 48 / 52 | short pre and post / same |

Each route produced two pending disposal proposals and four zone events, six distinct sources, six records and 36 indexed assets. No confirmed disposal was written to the working installation. A record is not proof of a true violation. The worker had fewer samples on some files under load. The worker's 0.583 s Bags gap is explicitly flagged. The sampled version recovered that interval. Fixed pre/post requests extend beyond several source files, so looped beginnings cannot supply missing aftermath. The worker's six-point parking traces span 5.00 s and 5.94 s, versus 5.00 and 6.01 s on fixed replay. The trace and video must be reviewed together, particularly across occlusion.

Of the six sampled movies, two had full requested context and four were partial. Of the six worker movies, one had full context and five were partial. This is a separate measure from six successful playbacks in each run. The [saved-zone comparison](#what-this-installation-actually-detects) explains why a routine launch will give different results.

### Development follow-up after the pilot

I returned to the two high-rate parking traces and replayed their tracked coordinates and inside flags through the actual state machine. At five seconds, the original rule emitted once for Blue and missed Truck. With the brief jitter allowance it emitted at 11.13 and 7.67 s respectively. At 10 and 15 seconds neither short file supported a confirmation. Four synthetic stationary queues of 4, 6, 12 and 20 seconds at 10 Hz produced 3, 2 and 1 triggers at the three dwell values, independent of jitter. These are timer checks, excluded from detection metrics. They show why queue context and approved zones matter. I made no further adjustment to the frozen rule.

## Processing and resource budget

The host was a Windows laptop with an i5-12450H, 12 logical CPUs, 15.65 GiB usable RAM and an NVIDIA RTX 2050 with 4 GiB VRAM. The GPU environment had Python 3.13.5, Torch 2.14.1+cu126, torchvision 0.29.1, Ultralytics 8.4.177, OpenCV 5.0, Flask 3.1.3 and FFmpeg 9.0.2. Browser testing used Node 22 and Chrome through the DevTools Protocol. This is the measured host. No minimum hardware qualification was performed.

Each two-pass sequential comparison decodes 4,284 frames and processes 1,442 observations. Stride is max(1, round(source FPS / 10)). Times use media clocks. Loop throughput measures completed calls inside the source loops. Wall rate includes per-source setup and waiting for evidence jobs. CPU is the process share across logical processors, GPU is sampled device utilization, RSS is peak process memory and GPU MiB is peak sampled device usage. Other processes, concurrent trials, power state, GPU clocks, warm-up, encoding and cache state affect these values.

| Run | Records | Loop / wall calls/s | Wall s | CPU / GPU % | RSS / GPU MiB | Total bytes |
|---|---:|---:|---:|---:|---:|---:|
| Stage 2 historical, Stage 1 head | 5 | 6.76 / 6.69 | 215.52 | 10.4 / 30.0 | 1828 / 473 | 86,813,707 |
| Revised storage, Stage 1, CRF 23 | 5 | 15.87 / 15.68 | 91.95 | 13.2 / 33.7 | 1829 / 608 | 39,764,661 |
| Stage 3, CRF 21, before jitter | 6 | 14.16 / 13.84 | 104.17 | 12.5 / 33.3 | 1838 / 644 | 64,561,102 |
| Stage 3, CRF 21, with jitter | 6 | 5.79 / 5.73 | 251.56 | 11.1 / 28.2 | 1810 / 701 | 64,561,142 |

The fastest run exceeds the historical rate. The final sampled pass missed it. At one point the GPU reported only 232 MHz. The variation is too large to attribute the difference to any one branch, including jitter. See the additional same-session control below. Sequential throughput cannot be multiplied by the number of simultaneous cameras.

### Time spent per operation

The faster Stage 1 / CRF 23 run was instrumented. Durations below are median and p95 milliseconds. Timing scopes overlap. Encoders run off the inference thread. The action distribution includes observations with no ready window.

| Operation | Median / p95 ms |
|---|---:|
| Zone read and track state advance, separately | 0.07 / 0.09 and <0.01 / 0.06 |
| ByteTrack update | 0.66 / 1.09 |
| Actor pre-processing, inference, post-processing | 1.94 / 5.38, 12.29 / 19.81, 1.79 / 3.35 |
| Actor pass inclusive | 18.40 / 31.14 |
| Waste pre-processing, inference, post-processing | 1.52 / 2.05, 8.05 / 14.31, 1.95 / 3.51 |
| Waste pass inclusive | 12.77 / 20.09 |
| Action update, whole frame | <0.01 / 31.41, 45.43 / 67.51 |
| Zone event callback | 24.72 / 225.15 |
| Database read and write | 1.32 / 43.77, 7.09 / 73.12 |
| JPEG encode | 8.32 / 13.71 |
| H.264 encode and validation, complete archive job | 2284 / 3303, 2680 / 3935 |

Mean decode cost was 4.30 ms per decoded frame. Separate synchronized uint8 transfers at 640 and 1280 took 0.24 / 0.26 and 0.57 / 0.70 ms. On the slower final replay, whole-frame time was 116.2 / 269.3 ms, the new local release check 9.90 / 17.14 ms and action update 0.02 / 164.23 ms. The code reuses the clean input until drawing on a private display image. Retained asynchronous evidence has its own storage. I kept native precision, per-camera trackers and isolated detector state. No benefit was established for half precision, compilation, ONNX, TensorRT or cross-camera batches. None contributed to the reported speeds.


### Same-session storage and speed control

I restored verified pre-edit source into a new private folder and ran the archived and revised code consecutively with identical videos, Stage 1 profile, 1280 parking, default stationary rule, two passes and CRF 21. All five incidents, all 30 source/category/role keys, **30 of 30 SHA-256 hashes** and all 246 decoded movie samples matched. Timing and storage were measured before browser work. See `paired_storage` and `replays.comparison/after` in the result file. An earlier interrupted attempt in `outputs/stage3/paired/` was excluded.

| Source tree | Loop / wall calls/s | Elapsed s | CPU / GPU % | RSS / GPU MiB | SQLite bytes | Total bytes |
|---|---:|---:|---:|---:|---:|---:|
| Pre-edit archive | 2.65 / 2.62 | 550.27 | 6.7 / 25.2 | 1814 / 473 | 41,275,392 | 86,822,107 |
| Revised | 4.21 / 4.18 | 345.34 | 9.3 / 27.6 | 1814 / 473 | 106,496 | 45,653,075 |

The storage reduction was 41,169,032 bytes, **47.4%**. SQLite held 10,052 free 4 KiB pages in the old database after writing staged evidence. New databases use full auto-vacuum and returned those pages at commit. The revised database had no free pages. Historical stores were left unchanged. No live compaction was attempted. Checkpointing, space for a second copy and downtime would be needed before considering migration. The observed rate rose 59% on this pair. Order and clock state were uncontrolled and the result is below 6.76 calls/s, so it cannot establish a sustained improvement.

CRF 23 in the other matched run reduced total bytes by 54.2% against the historical result. The 25 stills matched the archived control. Only the five movies changed. Maximum downsampled frame error rose from 0.820 to 0.871. Preserve CRF 21 by default pending review of small objects under adverse lighting. Avoid deleting the compatibility snapshots or disposal review sequences while the existing workflows still refer to them.

## Evidence quality and storage

Sizes below are exact byte counts for `finaldemos`. Support is the sum of before, onset or decision, and after JPEGs. Metadata is the incident JSON payload within SQLite. The last column excludes metadata, indexes and legacy files.

| Source | Original | Annotated | Support | H.264 | Metadata | Asset total |
|---|---:|---:|---:|---:|---:|---:|
| Sidewalk | 723457 | 728896 | 2169640 | 5151965 | 1247 | 8773958 |
| Bags | 349369 | 359890 | 1029392 | 3053480 | 1247 | 4792131 |
| Warehouse | 228456 | 255260 | 738815 | 3406341 | 1061 | 4628872 |
| Corridor | 142560 | 157441 | 425690 | 1108188 | 1074 | 1833879 |
| Blue | 730567 | 745815 | 2170336 | 10915884 | 1151 | 14562602 |
| Truck | 865687 | 881516 | 2467475 | 8720808 | 1267 | 12935486 |


The six incidents stored 47,526,928 bytes of indexed assets and 64,561,142 bytes including other logs, staging database, compatibility and review storage. All-in mean was about 10.76 MB per incident. At this mix, 10 incidents/day would add about 108 MB/day and 100/day about 1.08 GB/day. These are illustrative decimal units. An empty 4,096 MiB asset quota fits about 542 mean asset sets before reserves. Simultaneous staging, longer stays, more movement, other archives and filesystem overhead require extra capacity.

The native-size clean JPEG is an untinted, lossy frame. Preserve the source recording separately when required. Annotated and support images are derivatives. The selector avoids redundant observations at nearby requested times. H.264 uses variable presentation timing. Requested context is bounded and gaps, short starts and short endings remain visible. A failed encoder or exhausted quota can yield an explicit degraded or failed state. Do not clear those records to improve success counts.

On the final sampled and worker runs, 36/36 assets per run passed checksums and authenticated retrieval. All 12 originals and 12 overlays decoded. The verifier checked byte counts, MIME types, range requests (206), dimensions, source/category, SQLite integrity, foreign keys, scope, pagination and empty staging after drain. It matched 276/276 sampled and 302/302 worker movie frames against the corresponding original video timestamps. Worst frame mean absolute errors after resizing to 160 × 90 were 0.820 and 0.818 out of 255. Worst native original snapshot MAE was 2.175. These averages do not establish tiny-object legibility. The slowest creation-to-ready intervals were 18.37 and 50.45 s. Access was denied to anonymous clients (401) and operators fetching protected pending disposal media (404). A separate test exercised unavailable historical media in an isolated store.

## Monitoring, tracking and recovery

**Capacity recommendation.** Start with one analyzed stream and allow previews only while age and resource budgets permit. Two simultaneous AI slots are a research configuration. The tested two-slot setup refused a third with HTTP 409 and supported replacement. The software permits other configured limits. No higher capacity was validated. A pair of lightweight test patterns cannot establish two-camera real-world detection capacity.

Camera and stream generations keep trackers and delayed results local. The worker reports completed inference separately from preview frames, latest-frame replacements, inference age and decoder health. An admitted feed waiting for its first result can show queued. There is no general waiting list. A stale result after two seconds is unavailable. Inspect freshness as well as LIVE status. Bounded latest-frame replacement limits lag and can lose a fast throw. Preview FPS and model FPS differ.

Actor tracking retains YOLOv8n's existing gate and class-specific tests, ByteTrack high/low/new 0.25/0.10/0.25, match 0.80 and 30-frame buffer. The upstream 0.55 confidence gate limits low-score association. The 0.10 diagnostic did not improve event yield. Waste tracking uses the separate custom detector. The trial profiles use a 0.10 floor, 0.20 high, 0.35 new, 0.83 match and 0.75 s lost horizon. Use real source times for dwell and reset on discontinuities. Tracking IDs are ephemeral. A longer track alone is insufficient evidence of correct identity.

### Sustained trials

Both long trials began during the initial investigation, before all implementation changes. They characterize the starting worker architecture. Only the shorter interruption, browser and regression tests exercised the revised path. Samples are roughly two seconds apart. Decoder counters can reset when a source is reopened.

| Trial | Duration and workload | Observations |
|---|---|---|
| External public Wirosaban feed | **30 min 50.32 s**, one preview only | 924 polls, 913 LIVE, 10 reconnecting, 1 connecting. 3,217 displayed frames, 1.74/s. Two retries, 4,375 reported drops and zero freeze flags. Age median / p95 / max 2.215 / 8.102 / 12.89 s. 484 polls exceeded two seconds. |
| Two local FFmpeg HLS test patterns | **60 min 6.71 s** total, approximately half preview and half shadow AI | Preview A / B 3.94 / 3.80 frames/s. AI interval about 1,810 s, 14,574 / 14,212 completed calls, 8.05 / 7.85 per second. Replacements 2,564 / 2,655. Final decoder drops 612 / 619, retries 3 / 8, zero freeze flags. |
| Two local loopback workers with the warehouse video | **66.43 s**, revised code under load | An event at 30.55 s triggered a 23 s interruption on B. Recovery by 62.28 s, four retries. Two recorded entry episodes marked partial with short context and an observation gap. 103 authenticated JPEG fetches with local decoding took median 85.67 ms, p95 284.75 ms. This excludes camera acquisition and screen presentation. |


Local AI stream ages were 1.00 / 1.03 s at p95 and 12.24 / 12.86 s maximum. A and B had 16 and 22 samples older than two seconds. Inference median / p95 / maximum was 59.8 / 425.8 / 13,490 ms on A and 60.8 / 460.3 / 13,072 ms on B. B returned to LIVE near 148, 631 and 2,432 s after HTTP 503 windows at 120–145, 600–625 and 2,400–2,425 s. Additional retries occurred on both feeds. The loopback logs include segment rename conflicts and connection resets. The separate recovery test took 12.313 s to retry and 0.113 s from restoration to a frame. No freeze flag does not establish that every source frame was fresh.

Local AI process CPU median / p95 / peak was 6.05 / 12.55 / 14.5%, device GPU 30 / 60 / 100%, process RSS median / peak 1108 / 1238 MiB, device VRAM 886 / 1191 MiB. External preview CPU p95 was 0.26%, RSS median / peak 213 / 592 MiB. Other GPU work confounded device utilization, especially in the preview phase. Shutdown took 0.159 s local and 0.073 s external with no remaining child processes. The sample series show no clear monotonic runaway. They do not exclude a slower leak, establish overnight recovery or repeat a sustained test on the final detector. Six earlier connection successes cannot establish that capacity either.

## Saved zones and synchronization

### What this installation actually detects

I reran the six videos once with the same optional Stage 3 profile, 1280 parking and jitter, using a private copy of the actual saved camera entries. The full configuration SHA-256 was `594d1939a51cec2103c7cb9bac5c161ca41df9adc067da6c71f5438c4ad6501c` before and after. This distinction matters for reproducing the demonstration.

| Video | Enabled saved policy | Observation with that policy |
|---|---|---|
| Sidewalk | Near-full monitored area | 114 calls, zero action windows. No proposal |
| Bags | Full monitored area plus parking | 14 windows, disposal proposal at 6.25 s. Additional stationary vehicle from 0 to 5.00 s, partial context |
| Warehouse | Entry | One entry confirmed at 5.61 s |
| Corridor | Parking only | No alert. No active entry polygon |
| Blue | Parking | No stay. All six reference trace points from the successful demo replay lay 36.8–38.6 pixels outside the saved outline |
| Truck | Parking | No stay. All six reference trace points were 6.0–13.0 pixels outside |

Three records in 721 calls over 192.45 s, one pending disposal review and two zone events. All 17 assets passed checksum, type, enabled-zone and readability checks. All 159 movie frames mapped to source times. The parking record on Bags was associated with an actual configured parking zone. Its presence does not establish a violation. One supporting frame coincided with another selected observation. Footpoint distance uses the 1920 × 1080 source and the stored polygon, without hysteresis. Boundary and module choices must reflect the intended monitored area. I left all saved entries unchanged.

### Editor and process checks

The audit found 11 configurations including default, 16 effective polygons and one invalid outline. The legacy adjacent repeat for `cam_kr_spatic_46` is normalized in memory. Two writers retained unrelated updates and rejected a stale revision. Twelve same-host submissions reached the observer in median 59.44 ms (47.83–84.94 ms). A third process loaded the deletion. Browser and integration checks covered edit, undo, save failure, resize, display scale, multiple polygons, live AI, corrupt configuration recovery, discarded stale inference, enable/disable, deletion and restart. Use a single Flask worker process and local filesystem. The process test verifies local configuration exchange only. Replicated scheduling, distributed locking and cross-host failover were outside the tested design.

**Wirosaban requires visual approval.** Edges 5 and 8 cross. At 480 × 270 the original points are (20,135), (70,113), (75,124), (109,112), (128,132), (30,167), (32,171), (40,170). The preview keeps the first five and reverses the final three to (40,170), (32,171), (30,167). This changes filled coverage from 3,089 to 3,505 pixels, adding 416 and removing zero. IoU is 0.8813. A geometrically valid outline may monitor an unintended area. The original remains in place. Check the actual camera image and obtain boundary approval before an administrator saves a repair.

![Wirosaban original crossing and unsaved proposal on the same grid](stage3_wirosaban.svg)

## Regression and browser verification

* Both full regression passes finished with **116/116 unit tests** and **102/102 pipeline checks**. The final unit run took 19.113 s. New checks cover local release, carrying, retrieval, ambiguous actors, continuity, policy conflicts, matching, storage behavior and monitoring state. The pipeline checked status counts, analytics timeline, authorization, ByteTrack and cooldowns, two-slot admission and swapping, 20 rapid monitor switches with zero leaked worker threads, and clean shutdown.
* All 11 zone integration groups, both incident integration groups, process tests and HLS recovery checks passed. Incident tests covered close tracks, occlusion, ID changes, loop suppression, re-entry and idempotent authorized disposal acceptance without changing assets. CPU smoke decoded a video, ran both detectors and ByteTrack across six frames, and checked login, pages, APIs, templates and 25 assets.
* Real Chrome loaded the Flask dashboard, verified the gallery totals and category filters, opened each incident, displayed clean and annotated images, played each movie to its end, marked a non-disposal event Investigate and rechecked the decision and ordered IDs after reload. The worker archive was reopened in a new process with the same decision. The test exercised the independent archive separately. Light and dark layouts, missing media, release-score labels, session permissions and zone editing were exercised. Tests used local accounts confined to sandboxes.
* Review screenshots remain private under `outputs/stage3/`. Look in `fullview/` for `repair-preview.png`, `full-view-preview.png`, `editor.png`, `wall.png` and `fullscreen.png`. See `finalworkers/workers-dossier.png`, `finalworkers/workers-light.png`, `finalworkers/restart-cam_demo_garbage_throwing_01.png`, `finaldemos/replay-action.png` and `independent/independent-dossier.png`. The same directories hold per-camera captures. The JSON includes playback counts and durations. See `commands.txt`, the corresponding logs, `verified.json`, `source_audit.json`, `samples.jsonl` and `fit/` for the underlying runs. The PNGs and videos are excluded from the public report.


## Run and recovery

### Supported configuration

Use a single local process. Start in a fresh PowerShell session at the repository root with the existing environment and account. See [first installation](../README.md#first-installation) and [GPU setup](../evaluation/garbage/README.md) for dependency installation. Python packages are in `requirements-garbage.txt`, including the base requirements, LAP and NVIDIA telemetry. FFmpeg and FFprobe must be on PATH. The CDP browser tests require Chrome and Node. Do not run multiple servers against these stores.

| Component | Recommended baseline | Research setting |
|---|---|---|
| Models | `models/detectors/best.pt` and `models/detectors/yolov8n.pt`, native FP32, original disposal profile in shadow | `stage3` in review, verified MC3 and mixed head, threshold 0.925, explicit eligible monitored area |
| Input | Default 640 actor input. Prefer sustained native-quality frames and a single AI camera | 1280 for parking on GPU. Adaptive and ROI options were diagnostic only. Retain jitter off unless evaluating |
| Timing | Entry dwell / grace 1.2 / 2 s, parking 5 / 3 s, site-specific longer dwell where justified | Aim for at least 10 actual observations/s for short releases. MC3 samples up to about 5 Hz, 16 frames, hop 4. Insufficient cadence or gaps greater than 0.75 s compromise context |
| Waste tracking | Original high 0.25, new 0.45, match 0.80, buffer 12. Keep per-camera policy | Trial tracker and cooldown described above. Never relax an exclusion to improve a score |
| Archive | Keep original-size quality 91 stills and CRF 21 H.264, veryfast preset, two encoder threads | CRF 23 is optional after review. Valid range 16–26. No spatial downscaling was adopted |
| Storage | Preserve free space for staging, legacy records and new evidence. Review warnings at 80% of archive or staging and free space below the larger of 1 GiB or twice staging | Plan site-specific quotas and retention with an administrator. No automatic purge of historical evidence |

The incident archive environment prefix is `CIVICGUARD_EVIDENCE_`. Defaults are `PRE=4`, `POST=4`, `SPAN=16` seconds, `FPS=6`, `BUFFER_MB=48`, `LIMIT_MB=4096`, `STAGING_MB=512`, `CRF=21` and `RETENTION_DAYS=0`. The MB settings use MiB. A positive retention age identifies items for review. The separate disposal buffers and sequences have their own settings in [the policy file](../config/garbage_monitoring.yaml). Check usage on both volumes. Low disk space can interrupt capture.

### Start the normal application

~~~powershell
Set-Location D:\AI_Civic_Monitoring
$env:PYTHONUTF8 = '1'
$env:CIVICGUARD_GARBAGE_MODE = 'shadow'
$env:CIVICGUARD_GARBAGE_PROFILE = 'original'
$env:CIVICGUARD_GARBAGE_DEVICE = 'cpu'
$env:CIVICGUARD_MAX_ANALYZED_CAMERAS = '1'
.\.venv\Scripts\python.exe -B dashboard_pro.py
~~~

Open [the console](http://127.0.0.1:5000/) and sign in. Flask serves both the frontend and the API. Choose a source, verify enabled zones and enable AI monitoring. Check completion rate and age. Preview alone does not run recognition. Shadow suppresses automatic disposal alerts. Parking and trespassing remain enabled where configured. Stop with Ctrl+C. CPU smoke passed, but full-speed CPU monitoring was not established.

For normal GPU use after stopping the CPU server, keep the same mode and profile, set `$env:CIVICGUARD_GARBAGE_DEVICE = '0'` and launch `.\.venv-garbage-gpu\Scripts\python.exe -B dashboard_pro.py`. For explicitly supervised experiments, set the following in a separate shell before launching that GPU command. These affect the application's regular stores. Use the isolated replay below for a demonstration.

~~~powershell
$env:CIVICGUARD_GARBAGE_MODE = 'review'
$env:CIVICGUARD_GARBAGE_PROFILE = 'stage3'
$env:CIVICGUARD_GARBAGE_DEVICE = '0'
$env:CIVICGUARD_MAX_ANALYZED_CAMERAS = '1'
$env:CIVICGUARD_PARKING_IMGSZ = '1280'
$env:CIVICGUARD_PARKING_JITTER = '1'
~~~

Verify profile and health before interpreting results. The local head, `models/garbage_monitoring/mc3_18-a90a0ba3.pth` and configured hashes are required. Use an admin to inspect the Evidence Dossier, context flags and original frames. Keep proposals pending until reviewed. A positive review can update real history. The default tests never require that action on live data.

### Reproduce the isolated six-video demonstration

Use a new output name every time. The benchmark helper creates private accounts and storage in the sandbox when required, loads only the six registered videos and installs the manifest polygons. Each verification/browser step reopens its named sandbox. Run in order, stopping on any nonzero exit code. The worker trial depends on host speed. The fixed replay has a reproducible observation schedule.

~~~powershell
Set-Location D:\AI_Civic_Monitoring
$env:PYTHONUTF8 = '1'
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
$run = 'outputs/recheck-' + [guid]::NewGuid().ToString('N')
$env:EVALUATION_PROFILE = 'stage3'
$env:EVALUATION_CRF = '21'
$env:EVALUATION_JITTER = '1'
& $py -B -u -m evaluation.stage3_profile "$run/sampled"
& $py -B -u -m evaluation.evidence_verify "$run/sampled"
& $py -B -u -m evaluation.evidence_browser "$run/sampled" replay
& $py -B -u -m evaluation.evidence_browser "$run/workers" workers
& $py -B -u -m evaluation.evidence_verify "$run/workers"
& $py -B -u -m evaluation.evidence_browser "$run/workers" restart
& $py -B -u -m evaluation.stage3_saved "$run/saved"
& $py -B -u -m evaluation.stage3_media "$run/saved"
~~~

Use the last two commands specifically for the saved-zone comparison. The regular fixture verifier assumes one incident per demo source and installs test zones. Do not use it on the saved-zone or independent archive. A new, isolated matched storage comparison is possible on this installation with `& $py -B -u -m evaluation.stage3_compare "$run/comparison"`. It requires the private pre-edit checkpoint.


### Training, tests and result reconstruction

The project already contains the locked MIVIA manifests, local videos, labels, verified MC3 model and global feature caches. In this installation, keep `outputs/stage1/windows` and `outputs/iwdd_training/k400-rgb112-5hz-16x4-v1` intact. Only on a prepared installation missing those caches, use `& $py -B -u -m training.iwdd_features --device cuda:0 --models mc3_18` and, if the windows directory is absent, `& $py -B -u -m evaluation.garbage.stage1_windows outputs/stage1/windows`. Caches depend on the locked corpus and exact model bytes.

~~~powershell
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
$run = 'outputs/trial-' + [guid]::NewGuid().ToString('N')
$env:PYTHONUTF8 = '1'
& $py -B -u -m training.stage3_features "$run/crops" --device cuda:0
& $py -B -u -m training.stage3_train "$run/crops" "$run/fit" --device cuda:0
Get-FileHash -Algorithm SHA256 "$run/fit/mixed/mc3_18_context.pt"
Get-FileHash -Algorithm SHA256 models/garbage_monitoring/iwdd_stage3.pt
& $py -B -u -m evaluation.garbage.iwdd_dev "$run/integrated" --profile stage3 --device 0
~~~

Training writes new candidates. The development replay explicitly uses the installed, hash-checked head. The original export from `outputs/stage3/fit/mixed/mc3_18_context.pt` and the installed copy both have the selected digest above. The local head is 3,364,789 bytes, encoder 46,841,888 bytes, waste detector 6,213,802 bytes and actor detector 6,549,796 bytes. A different candidate requires its own validated profile and digest. Keep it separate and retain the existing fallback chain. No blind evaluation command is part of this workflow.

~~~powershell
& $py -B -m unittest discover -s tests -t .
& $py -B -u -m tests.pipeline
& $py -B -m tests.incident_integration
& $py -B -m tests.zone_integration
& $py -B -m tests.zone_process
& $py -B -m tests.stream_recovery
& $py -B -m tests.zone_browser --out "$run/zones"
.\.venv\Scripts\python.exe -B -m tests.smoke
& $py -B -m evaluation.stage3_results "$run/summary.json"
~~~

The summary command reconstructs the archived Stage 3 measurements from the original local `outputs/stage3` tree and writes a new file. It requires the original private artifacts. It does not report on any newly trained candidate. Neither it nor the media audit runs inference on the reserved test videos. Both Python environments passed `pip check`. The final audit reproduced the JSON, parsed 36 Python files, checked six JavaScript files and reverified all 38 locked code/weight entries and all 11 pilot video hashes.

### Revert safely

1. Stop the server, allow active capture jobs to finish and close the dedicated PowerShell session to discard its process-level overrides. In a fresh shell use the normal application block above. Explicitly set `CIVICGUARD_PARKING_JITTER=0` if it was set persistently. Clear a trial parking resolution by running `[Environment]::SetEnvironmentVariable('CIVICGUARD_PARKING_IMGSZ',$null,'Process')`. Keep any pre-existing operator settings separate.
2. If source rollback is needed, first preserve the **current** sources, policies, live zones, authentication, evidence and logs. Use SQLite's online backup facility or an offline consistent backup for the current databases. Verify the checkpoint archive SHA-256 values in the JSON before reuse.
3. Extract only to a new comparison directory. Compare the files below and restore only relevant pre-edit code hunks, retaining later user changes. New modules can remain unreferenced. The pre-edit archive predates the newer incident store and zone revision. Do not restore an older database, history or zone file over newer records. Do not reset Git or remove outputs.

~~~powershell
$review = 'outputs/rollback-review-' + [guid]::NewGuid().ToString('N')
Get-FileHash -Algorithm SHA256 outputs/stage3/checkpoint/source.zip
Expand-Archive -LiteralPath outputs/stage3/checkpoint/source.zip -DestinationPath $review
git diff --no-index -- "$review/backend/dashboard.py" backend/dashboard.py
~~~

A difference exit status from the last command is expected when code has changed. The paired comparison already exercised the extracted pre-edit implementation in a separate tree. A rollback does not reclaim previously allocated SQLite pages. Keep `history.zip`, `disposal.sqlite3`, manifests, model directories and evidence under the same access restrictions as the original records.

## Implementation inventory

The following paths are relative to the project root. The comparison is against the working source snapshot. Git status also includes pre-existing reorganization changes.

| Area | Existing files changed |
|---|---|
| Runtime | `backend/camera_manager.py`, `backend/dashboard.py`, `backend/dossier.py`, `backend/evidence_media.py`, `backend/incidents.py` |
| Models | `config/garbage_monitoring.yaml`, `garbage_monitoring/action_model.py`, `garbage_monitoring/action_runtime.py`, `garbage_monitoring/pipeline.py`, `garbage_monitoring/video_features.py`, `training/iwdd_train.py` |
| UI | `frontend/templates/index.html`, `_evidence_gallery.html`, `_incidents.html`, `_violations_table.html` in the same directory, and `frontend/static/js/{dashboard,incidents,wall,zones}.js` |
| Evaluation and tests | `evaluation/evidence_browser.cjs`, `evaluation/evidence_browser.py`, `evaluation/evidence_stage2.py`, `evaluation/garbage/iwdd_dev.py`, `evaluation/garbage/replay.py`, `tests/zone_browser.cjs`, `tests/zone_browser.py`, `tests/zone_integration.py` |
| Guides | `README.md`, `docs/PROJECT_STRUCTURE.md`, `evaluation/garbage/README.md` |

New files include `garbage_monitoring/release.py`, `training/stage3_features.py`, `training/stage3_train.py`, `tests/test_stage3.py`, this report, `docs/stage3_wirosaban.svg` and `evaluation/stage3_final_results.json`. New Python modules under `evaluation/` use the prefix `stage3_` and the names `compare`, `diagnose`, `dwell`, `independent`, `interruption`, `media`, `parking`, `preservation`, `profile`, `release`, `results`, `saved`, `score`, `soak`, `stationary` and `temporal`. The trained head and all private experiment files remain outside Git. No modifications to prior split files, detector weights, saved camera policies or history are required to use the opt-in features.


## Limitation register and next decisions

| Limitation | Status | Basis and required action |
|---|---|---|
| Last-epoch checkpoint bias | RESOLVED AND VERIFIED | Validation-selected epochs 11 and 21 both beat their final epochs. Keep the intermediate exports and alert budget |
| Overfitting and calibration | PARTIALLY RESOLVED | Frozen transfer, interpolation, weight decay and early stopping helped selection. Validation loss still rises and the nominal F1 gain has a wide interval |
| General disposal detection and hard negatives | NOT RESOLVED | 18 development misses, five false positives and 9.16 alerts per negative hour. One unseen positive provides little assurance |
| Tiny objects and release association | PARTIALLY RESOLVED | Motion-assisted later drop in the demo. No extra development hit from the refined rule. Obtain genuine small-item and retrieval trajectories |
| Sidewalk first onset | PARTIALLY RESOLVED | Both fixture runs produced reviewable evidence. The sampled run was late. Saved near-full geometry remains ineligible |
| Early alarms suppress a later release | NOT RESOLVED | Two earlier misses showed disarming. 0316 and 0334 remain off-time. Longer lookahead lost events. Keep conservative rearming until multi-release annotations are available |
| Partial areas, authorized bins and collection permissions | PARTIALLY RESOLVED | Tests reject the full-view route when exceptions exist. Precise localized action inference within partial polygons is still unavailable |
| Dataset diversity and independent exposure | BLOCKED | All local IWDD reserves consumed. No new blind dynamic release or sufficient negative hours. Need permissioned multi-site material and a second annotator |
| Entry across scenes | NOT RESOLVED | 3 of 13 pilot episodes detected. Improve small overhead people and validate footpoint placement on new sites |
| Parking, queue discrimination and ID gaps | PARTIALLY RESOLVED | Two fixture stays recovered with jitter. Pilot found one of three, plus a wait mistaken for parking. Test longer stops and class coverage |
| Worker start, slots and observability | PARTIALLY RESOLVED | All final workers began at time zero, slot and replacement tests passed. Reconnects and stale results can still hide brief actions |
| Sustained throughput and camera capacity | PARTIALLY RESOLVED | Paired speed improved and memory stayed bounded in the observed runs. Final 5.79 calls/s missed the historical rate. Two real feeds remain unqualified |
| Controlled repeat suppression | RESOLVED AND VERIFIED | No extra record on the second identical pass. Close-track, occlusion, re-entry and repeated acceptance tests passed |
| Completed asset integrity, type and source | RESOLVED AND VERIFIED | All fixture and pilot assets retrieved and all corresponding movies played. These checks cover emitted records only |
| Evidence missing for an undetected event | NOT RESOLVED | Ten pilot entry misses and two parking misses produced no corresponding event evidence. Independent source retention is needed to audit misses |
| Temporal coverage | PARTIALLY RESOLVED | Explicit partial states preserve gaps, including the worker Bags gap. Frames before the file starts, after it ends or during an outage cannot be reconstructed |
| Storage and historical provenance | PARTIALLY RESOLVED | 47.4% smaller paired storage on a new database. Existing databases, compatibility copies and historical unlinked images remain intact |
| Controlled interruption recovery | RESOLVED AND VERIFIED | Both long local and short revised tests resumed. Two outage-related records correctly exposed incomplete context |
| External reliability | NOT RESOLVED | 30 min 50 s preview only, 484 stale polls. No continuous multi-day external AI trial |
| Local configuration synchronization | RESOLVED AND VERIFIED | Concurrent edits, revision conflicts, active-worker updates, deletion and fresh backend checks passed |
| Multi-host state | NOT RESOLVED | No replicated store or multi-host ownership test. Operate on one host |
| Wirosaban monitoring area | BLOCKED | Unsaved proposal adds 416 pixels. Requires visual approval by an authorized administrator |
| Privacy, security and operational controls | PARTIALLY RESOLVED | Authentication, role checks, CSRF and local isolation were tested. Access reviews, external exposure, encryption, retention governance, disaster recovery and independent security assessment remain open |

### Next evaluation

1. Prioritize training-only annotations for first release, subsequent releases, picking up, normal disposal, vehicle unloading, existing piles, temporary placement, small objects and darkness. Capture independent people counts and ground contact under occlusion. Record physical stop and departure plus queue context instead of attributing intent from a clock.
2. I reserved **three additional, unscored Lisbon shopping-centre sequences with publisher XML** in `outputs/stage3/future/lisbon/` from the [EC Funded CAVIAR project, IST 2001 37540](https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/) under its stated CC BY-SA terms. Their checksums are in `future_reserve`. They cover crossing paths, re-entry and waiting from a different site. Keep the complete site out of development, including synchronized companion views. This is only an entry reserve. Fresh, annotated disposal and parking sites are still needed.
3. Compare an efficient temporal encoder and a localized, human-checked actor/item detector on development groups. Select by event metrics and negative exposure with separate calibration groups. Before testing again, freeze features, hashes, duration, policy and matching, independently adjudicate uncertain events and collect substantially more than six negative hours per task across sites.
4. Repeat the sustained test with the final profile under controlled power and encoding load. Include overnight camera outages, packet delay, disk pressure, restarts, source age and end-to-end presentation timing. Maintain restricted local access, documented camera permissions and human review, including an independent sample of missed events. No automatic enforcement.

**Final disposition.** Retain the opt-in research results, the original shadow default and the local review workflow. The system can demonstrate the full chain in an isolated setting. The observed detection errors and incomplete operational evidence preclude unsupervised deployment.

