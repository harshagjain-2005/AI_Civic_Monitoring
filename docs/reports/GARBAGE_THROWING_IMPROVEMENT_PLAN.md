# CivicGuard disposal monitoring design v2

> Historical record. See the [current layout](../PROJECT_STRUCTURE.md) and [setup guide](../../README.md) for the active entry points. Measurements, line numbers and example trees refer to the original revision.

This is the implementation contract for a single-camera, fixed-view, human-review pilot. It is not a claim of deployment readiness. Record changes and evidence in GARBAGE_THROWING_IMPLEMENTATION_LOG.md and quantitative results in GARBAGE_THROWING_EVALUATION_REPORT.md.

## 1. Existing implementation
dashboard_pro.process_frame runs two YOLOv8n models and ByteTrack. The 10-epoch waste model recognizes can, lifesaver, mask, plasticbottle, plasticbottlecap, plasticcover, thermocoal and wood. It has no dedicated bag or bin label. The COCO model provides actors. The legacy dashboard publishes stills and JSON history. See CIVICGUARD_TECHNICAL_AUDIT.md and audit_diagnostics for frozen measurements.

## 2. Defects verified
The 18% image-width near rule pools five different people into one count. The 25% separation gate accepts absent detections. Stability counts before separation, tolerates 25 px per step and bridges gaps. A passerby before ten seconds defeats static suppression. Five strangers and one passer separately triggered at 2.5 s, nine seconds of prehistory still triggered at 11.5 s and long missing coverage triggered at 40 s. The global cooldown loses a second item. A failed JPEG or JSON write can look successful. Coordinate-derived identities cannot establish ownership.

## 3–5. Research, model comparison and selection
| Candidate | Evidence and constraints | Use |
|---|---|---|
|[COCO YOLOv8n](https://huggingface.co/Ultralytics/YOLOv8), local v8n waste | 6.55 and 6.21 MB files, 640 px. Local waste P .825 R .436 at .60. [Ultralytics terms](https://www.ultralytics.com/license), source waste dataset marked CC BY 4.0 | Keep as controls and initial runtime. Preserve other rules' COCO thresholds. |
|[YOLO26n-Pose](https://huggingface.co/Ultralytics/YOLO26/blob/main/yolo26n-pose.pt) | 7.88 MB, 17 COCO landmarks, [56.9 pose AP](https://docs.ultralytics.com/datasets/pose/coco/), AGPL-3.0. Wrists are evidence of proximity only. | Lazy, on credible candidates only |
|[TACO YOLO11s](https://huggingface.co/fabiocigaina/TACO-yolo11s) | 19.2 MB, 9 labels including bag/wrapper, cup, can and bottle. Card reports .234 AP50–95 and MIT. Check upstream terms and artifact safety. | Offline challenger only, compare common labels separately |
|[VideoMAE Small SSV2](https://huggingface.co/MCG-NJU/videomae-small-finetuned-ssv2/blob/main/config.json) | 87.8 MB checkpoint, [66.8 top-1](https://github.com/MCG-NJU/VideoMAE/blob/main/MODEL_ZOO.md), drop, throw, pretend and catch, no disposal policy. Rights and CCTV transfer unresolved. | Consider offline only after labeled failure analysis |
|[MTFL VADD](https://huggingface.co/erkutt/MTFL_UCF_Crime) | Littering present, 50.34% mean multiclass recognition. Requires matched Swin features and externally linked weights. MIT card does not cover all footage. | Research only |

CPU and CUDA are benchmark targets for YOLO. No inference or VRAM estimate from file size. Measure end-to-end throughput, preprocessing, peak allocation and RSS on this laptop. Pretrained first. No unverified third-party pickle loading. [ByteTrack](https://github.com/ifzhang/ByteTrack) first, [BoT-SORT](https://github.com/NirAharon/BoT-SORT) only if crossings justify it. [SAHI](https://github.com/obss/sahi) motivates localized crops. [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-tiny) and [SAM 2.1](https://huggingface.co/facebook/sam2.1-hiera-tiny) are optional offline annotation aids. Kinetics-400 lacks a littering label. [GEN-VLKT](https://github.com/yueliao/gen-vlkt), generic VLMs and large ensembles add cost without local proof. [LitterCam](https://huggingface.co/aryanshh/littercam-yolov9c/tree/main) lists a 410 MB checkpoint. [REBOTNIX](https://huggingface.co/rebotnix/rb_illegal_waste) localizes waste deposits and restricts commercial use.

## 6–8. Alternatives, architecture and workflow
A. Tracking alone loses brief and occluded items. B. Action alone confuses gestures, pickup and legal disposal. D. Background change alone lacks ownership. Choose C, a hybrid with a low-cost independent change path. [WACV novelty detector](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Zbuce_Hybrid_Temporal-Spatial_Novelty_Detection_for_Illegal_Waste_Dumping_in_Surveillance_WACVW_2026_paper.pdf) reported private F1 .40. Do not extrapolate demonstrations.

~~~mermaid
flowchart LR
 Capture --> Buffer --> Track --> Pair --> Release
 Buffer --> Align --> Change
 Release --> Inspect
 Change --> Inspect
 Inspect --> Persistence --> Policy --> Evidence --> Review
 Review --> History
~~~

Use clean timestamped frames before overlays. Record gaps and source resets. Separate observations, sanitation, action, authorized disposal and attributed review. Never infer intent or legal authority. No faces, plates or cross-camera identity.

## 9–11. Temporal logic, ownership and suppression
~~~text
observe -> same actor carries -> diverging release -> fixed landing -> departure
        -> persistent new region without pair -> unattributed
        -> unresolved action or unknown destination -> uncertain
landing -> retrieval / transfer / authorized destination -> suppress
departure + persistence + grace + monitored destination -> admin review
~~~
For each fresh time expire missing evidence first. Match by relative distance, same actor motion and ambiguity margin. No inherited IDs. Require actual travel relative to a stationary background, then independent displacement or decoupling and observed separation. Use post-release anchored persistence. Reject continuing movement, stale evidence, crowd ambiguity, pickup and bins. Keep simultaneous episodes independent. Missing observations do not prove departure. Pose and secondary crop inspection are supporting cues. Record ordinal reasons rather than invented probabilities. See config/garbage_monitoring.yaml for initial values, never fitted to the test set.

## 12. Data and adaptation
[MIVIA-IWDD-500](https://github.com/MiviaLab/IllegalWasteDumping) offers 400 train and 100 public test videos with dumping onset, static/dynamic and lighting labels. Add actor, object, release, destination, retrieval, policy and observability labels. [Throwing Action](https://github.com/erakd/Throwing-Action) requires access. [ABODA](https://github.com/kevinlin311tw/ABODA) tests abandonment, [Stipra](https://huggingface.co/datasets/TeknTrash/Stipra) lawful disposal and [TACO](https://github.com/pedropro/TACO) object classes. Verify rights and minimize personal data before acquisition. Split by site, session and date, deduplicate clips and lock test. Include hard negatives, empty scenes and rare conditions. Only adapt on measured development failures. For missed bags try a pretrained nano model, 640 px, batch 2–4, up to 40 epochs, patience 8, balanced classes, blur/compression/lighting/scale transforms. Select on validation event recall at fixed false alarm budget. Do not train on test clips.

## 13–14. Hardware
i5-12450H, 16 GB, RTX 2050 4 GB, Windows Python 3.13.5. Preserve CPU .venv. Isolate [CUDA 12.6](https://pytorch.org/get-started/previous-versions/) torch 2.14.1 and torchvision 0.29.1. Batch one. Compare CPU, CUDA FP32 then FP16. Bound buffer and secondary work. Prefer safe CPU path if GPU fails. Initial JPEG sample at 960x540, quality 85, 8 Hz projected 9–24.1 MiB per 16 seconds on the three clips.

## 15–16. Integration
garbage_monitoring owns temporal, scene, model, policy, persistence and web logic. dashboard_pro passes clean observations and projects reviewed events into legacy history using an episode key. camera_manager and video_source isolate epochs and reconnects. Add admin-only queue, media, policies, decisions and health under /api/garbage. Keep legacy, disabled, shadow (default) and review modes. Shadow cannot publish. New evidence is private before review. Preserve all old counts and category aliases. No automated fines.

## 17–18. Evaluation contract
Freeze inputs, sampling, visibility and matching before testing. Replay legacy and new separately, same cameras and frame schedules. One-to-one same-camera, class-compatible time and landing matches with consistent actors where visible. Duplicates count as FP. Report uncertainty, coverage, misses, latency, P/R/F1, FP/hour, review burden, tracking switches, IDF1, object AP by size, FPS, CPU/GPU and memory. Regress bystanders, carry, pickup, wind, moving and stationary vehicles, bin, drop, placement, simultaneous episodes, gap, reset, storage failure and unchanged other rules.
Pilot gates: P ≥.90, R ≥.80, F1 ≥.847, one-sided 95% lower P/R ≥.85/.75, upper false alerts ≤.05 per analyzed hour, duplicates ≤1%, attribution ≥95%, IDF1 ≥.85. Target ≥200 positives on ≥5 unseen cameras and ≥300 hours. Analyze day/night, crowd, weather, motion, occlusion and scale separately. At least 8 analyzed FPS, capture age p95 <500 ms, post-eligibility p95 ≤5 s, VRAM ≤3.2 GiB, process RAM ≤4 GiB, coverage ≥99.5%, zero missing evidence. Require 8 h then 24 h soak.

## 19–21. Sequence, risks and recovery
Baseline and snapshot → isolated models → tracking and reasoning → review integration → replay → validated shadow → authorized review pilot. Gate each stage with tests or document limits. Freeze affected work and log decisions before revisions. Use stable, lit, fixed views with visible ground and destinations, native 1080p and 15–30 Hz when possible. Abstain on shake, low visibility or unconfigured views. Use restricted storage and a site retention policy. Preserve original worktree changes, weights and data. Stop monitoring, set CIVICGUARD_GARBAGE_MODE=disabled or legacy, restart using .venv. For full rollback compare outputs/garbage_before_v2.zip against current edits before restoring only intended files. Never reset the whole tree. Preserve reviewed records and retry interrupted projections.

## Revision A — validated local implementation decisions

- Keep original COCO and waste weights after the local common-label comparison. Use an explicit per-stream BYTETracker for waste detections. Require a reliable actor ID. Keep the legacy COCO thresholds to avoid changing zone policies. The low floor feeds track recovery, while stronger observations drive temporal state.
- Use source time for reasoning. Isolate camera ID, epoch, policy revision and episode UUID. Each object owns at most one current actor with a margin over competitors. Clear all pair history on reassignment. Permit short unique settled-item rematches only, restarting dwell. Permit stationary-person proposals only with measurable object movement and wrist support. Require a receding actor for attributed review. A missing actor, off-camera destination or unlinked change stays uncertain. The current vehicle rule requires visible coupled movement before release and does not identify occupants.
- Keep the scene path independent. Reject unstable views using grayscale phase correlation and broad brightness changes. Mask actors during background updates. Persistent new regions can trigger one crop check per second. The source-resolution ring is limited to one second of active interaction and a quarter of the buffer budget. Compressed evidence uses the remaining capacity. No hand-constructed score is a probability.
- Use one local SQLite transaction per review with timestamped JPEG frames. The dashboard reconstructs playback and generates annotations separately. This avoids an additional browser video codec dependency. Human decisions are immutable and confirmation is projected once to legacy JSON using a unique review ID. Retain a projection retry path after a failure.
- Use FP32 on available CUDA with adequate free memory. Retain the original CPU path. Ignore FP16 and additional classifiers unless reevaluation supports a change. Keep the default shadow and never enable live cameras automatically. Follow [the runbook](../../evaluation/garbage/README.md) and [results](GARBAGE_THROWING_EVALUATION_REPORT.md).

### Implementation pseudocode

~~~text
on fresh frame:
    invalidate prior stream on changed source, missing continuity, epoch or camera policy
    reject stale live input, keep clean evidence only for configured review mode
    update actor and waste identities and independently observe changed surfaces
    for each visible item:
        observe unique co-motion or hand-supported movement
        if related object and actor diverge, estimate release and inspect the original crop
        require anchored samples, observed departure and no retrieval during grace
        suppress authorized or ambiguous destinations and duplicate episodes
    emit diagnostics in shadow
    in review mode, commit covered pre-interaction and post-event evidence as one unit
    only after admin confirmation, publish reviewed history idempotently
~~~

The runtime settings and example polygons are in [the configuration](../../config/garbage_monitoring.yaml) and [commissioning instructions](../../evaluation/garbage/README.md). See the implementation log for exact source files and residual limits.
