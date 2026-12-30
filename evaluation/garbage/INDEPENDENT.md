# CivicGuard garbage event evaluation | 26–27 December 2026

**Decision — Keep the default original profile in shadow mode.** All three profiles missed all five primary events. The trained model's gain on development footage did not carry over to this sample. A supervised demonstration of pending review and playback on known examples is feasible. Unscripted detection demonstrations and deployment are no-go.

[Per-video counts, hashes and controls](independent_results.json) · [Prior model selection and environment](ACTION.md) · [Dataset audit](IWDD.md)

## Independent footage and protocol

The [MIVIA-IWDD-500 release](https://github.com/MiviaLab/IllegalWasteDumping/tree/f07cce9f43839482425cb6668e6580f1efb616db) supplied independent publisher annotations. The evaluation used existing public test labels, without relabeling around predictions. These are weak first-visible-action timestamps and clip types. They do not distinguish every throw from a drop, describe all releases, establish authorization, or provide verified tracks. This is an internal subset evaluation, with no claim to an official leaderboard result. Footage and evidence remain local.

- The earlier split used 316 training clips and 60 development clips. The [frozen manifests](iwdd_lock.json) left 16 screened public test scenes. [The evaluation harness](iwdd_holdout.py) checked official split, prior exposure exclusions, hashes, IDs and scene group disjointness. Earlier integrity checks and scene screening used these files. No selected test video was used for fitting, threshold selection or validation in this experiment. Source camera IDs and complete pretraining provenance are unavailable, so site independence cannot be guaranteed.
- Before inference the harness fixed the code, weights, configuration, clip selection and ±2 s tolerance. SHA ordering within daytime strata reserved one static and two normal clips. The only dynamic example and night scene went to evaluation. This sampling affects prevalence. After the freeze, visual inspection before reading predictions flagged vid0479 as a possible shared forest cleanup shoot with training vid0030 and vid0099. The primary analysis excludes it. The full locked analysis below retains it.
- All 13 replays per profile are consumed. Keep `datasets/MIVIA-IWDD-500/splits/test.jsonl` unchanged for provenance. `consumed_test.jsonl` includes the flagged scene. `future_test.jsonl` holds only the three unscored clips. Neither this reserve nor these 13 clips may inform the next model selection. The reserve needs additional new sites and dynamic examples before another final test.
- All profiles used the current project implementation switches, identical media, a full-frame monitored review zone, per-video stream state and isolated SQLite storage. [Replay](replay.py) decoded the complete files and called `dashboard_pro.process_frame` at stride `max(1, round(source_fps / 5))` using video timestamps. All sampled timestamp lists matched. The machine used an RTX 2050 with 4 GiB VRAM and an i5-12450H. No live CCTV, network jitter or concurrent camera load was benchmarked.
- [Scoring](iwdd.py) matches at most one same-stream release estimate within ±2 s of the publisher onset per positive video. Extra predictions count as FP, including additional matching predictions counted as duplicates. An off-time alert alone yields both FP and FN. Decision latency is the earliest matching decision time minus onset. Throughput aggregates processed frames over replay elapsed time, including decode and using rounded per-clip FPS. Frame processing quantiles time the application call separately.

## Primary comparison

12 videos, 268.342 source seconds, 142.409 negative seconds, 5 positives, 7 negatives, 1,384 sampled frames per profile.

| Profile | TP / FP / FN | Precision | Recall | F1 | FP per source hour | Alerts per negative hour | Duplicates | FPS |
|---|---|---|---|---|---|---|---|---|
| Original rules | 0 / 0 / 5 | undefined | 0% | 0% | 0 | 0 | 0 | 15.11 |
| Previous hybrid | 0 / 0 / 5 | undefined | 0% | 0% | 0 | 0 | 0 | 16.07 |
| Trained MC3-18 context | 0 / 0 / 5 | undefined | 0% | 0% | 0 | 0 | 0 | 1.60 |

No profile generated a review. Precision, duplicate fraction, matched latency p50/p95 and evidence reliability all lack denominators. F1 uses 2TP / (2TP + FP + FN). All three databases passed integrity checks with zero saves attempted, zero rows, zero reported processing failures and zero retries. There were no independent false positives to attribute.

The observed zero alerts over 0.03956 negative hours cannot verify ≤0.5/h. Even assuming a stationary Poisson process, the one-sided 95% upper bound is about 75.7/h. Roughly six independent negative hours with zero alerts would be the minimum under that assumption. Real camera variation requires broader coverage. The 85% recall and 87% F1 targets failed. The 90% precision and 100% playable evidence targets are unassessed.

| Profile | Frame p50 / p95 ms | Peak process / sampled GPU MiB | Median clip FPS | FPS excluding vid0398 for timing only |
|---|---|---|---|---|
| Original | 40.620 / 89.684 | 2008.4 / 589 | 15.33 | 15.33 |
| Hybrid | 39.688 / 74.644 | 2024.6 / 583 | 18.61 | 16.50 |
| Trained | 68.798 / 143.426 | 1986.2 / 629 | 9.90 | 9.51 |

One trained processing call on vid0398 lasted 716,217.62 ms during a run interrupted between sessions. The cause is unresolved. The primary 1.60 FPS retains the delay. The last column removes that entire clip from each timing calculation after the fact. No events were removed. Recheck throughput under controlled conditions on development footage before sizing hardware.

**All 13 frozen clips** included 294.542 s, 168.609 negative seconds and 1,515 sampled frames per profile. Counts remained 0 TP, 0 FP, 5 FN and zero duplicates. FPS was 12.68, 13.24 and 1.69 respectively.

## Cases and failure localization

| Clip | Independent label and visual context | Result for all three |
|---|---|---|
| 0075 | Static at 16 s, distant and partly hidden by car door | Miss |
| 0296 | Static at 5 s near piles, blur and partial blockage in a 6.52 s clip | Miss |
| 0390 | Static at 28 s, box beside pickup and trailer | Miss |
| 0398 | Dynamic at 5 s near distant roadside edge | Miss |
| 0455 | Static at 8 s, bulky placement in shade with partial blockage | Miss |
| 0216 | Lit night street | No alert |
| 0412, 0422 | Crowd crossing and market activity | No alerts |
| 0413, 0453 | Collection trucks in snow and rain | No alerts |
| 0457, 0471 | People near existing burning waste and group beach cleanup | No alerts |

Static abandonment scored 0/4 and dynamic disposal 0/1. Multiple people were detected in 192 sampled frames per profile. Silence across both classes gives little assurance about discrimination or correct actor association. No independent drop-only, fully occluded, or true low-light positive was established. All primary clips have high illumination labels, including the night scene. On the **development** low-light subset all profiles missed static 0129 and 0386. Only the trained profile matched dynamic 0429, estimating 1.416 s against 1 s. Synthetic behavior tests exercise throws, drops, placement, vehicle interaction and tracking loss separately.

### Where the detections failed

1. [WasteDetector.associate](../../garbage_monitoring/vision.py) ran ByteTrack on every sampled frame. Each profile returned 3,344 raw waste proposals. Assigned-ID observations numbered 642 original and 909 each hybrid and trained. These are repeated boxes, with unknown target overlap. On 0398 all 199 proposals yielded zero tracked boxes, and 0455 also had no tracked boxes. The prior [development probes](IWDD.md) found only 1 of 29 approximate target boxes overlapped a proposal at IoU ≥0.30. Missing target observations limit the tracking path. The annotations cannot establish ID-switch rates or isolate detector and tracker errors.
2. [Stream.observe](../../garbage_monitoring/pipeline.py) recorded a carrying state on 30 original and 46 hybrid frames, with no observed released state. No indirect hybrid proposal became a review either. Even with ideal detections, the direct tracked path's warm-up and post-event requirements fit the ±2 s window on only 1/5 original (10 s plus 10 s) and 4/5 hybrid (2 s plus 7 s). This optimistic feasibility check ignores stability resets. Clip 0296 cannot meet either window.
3. On these eligible full views [ActionStream.step](../../garbage_monitoring/action_runtime.py) supplied the trained trigger independently of ByteTrack. The tracker still ran for overlays. There was no fallback or action-generated incident. The 112×112 full-view representation, distant motion, limited context and scene shift are plausible issues. The test trace lacks per-window logits, so exact causal attribution is unavailable. No test replay was used to tune the model.

## Development follow-up

The [previous integrated validation](ACTION.md) on 30 positive and 30 normal videos yielded 0/0/30, 2/1/28 and 10/6/20 TP/FP/FN respectively. The trained profile reached 43.48% F1 and 1.733/2.400 s matched latency p50/p95, with two normal alerts in 786.305 s. Confusions included activity near a scooter, a flashing vehicle in rain and activity before the labeled disposal. These results influenced selection.

After the independent misses, [iwdd_refine.py](iwdd_refine.py) compared 120 threshold, prior-window support and fusion combinations on cached development features only. The two MC3 heads were hash-checked. The grid retained the context offset. Each row below is the best F1 under its normal-alert budget.

| Normal alert limit | Setting | TP / FP / FN | Precision | Recall | F1 | Normal alerts/h |
|---|---|---|---|---|---|---|
| 2 | Existing context ≥0.90 | 10 / 6 / 20 | 62.50% | 33.33% | 43.48% | 9.16 |
| 1 | Also require previous ≥0.70 | 8 / 5 / 22 | 61.54% | 26.67% | 37.21% | 4.58 |
| 0 | 75% motion + 25% context ≥0.925 | 3 / 2 / 27 | 60.00% | 10.00% | 17.14% | 0 |

**The largest measured trained-model loss on development was weak action response.** Of 30 positives, 10 matched, 17 had complete windows but never reached 0.90, one reached threshold only outside the matching interval and two had matching candidates suppressed by the trigger's rearm logic. These counts apply to cached development windows only. Stricter filtering sacrificed recall. No decoder or runtime setting was promoted.

Next, use training scenes to label actor and object crops, visibility, release and landing intervals, retrieval, authorized disposal and collection. Compare a higher-resolution local motion view alongside full-frame context on development groups. Retain hard negatives from rain, vehicles and existing piles. Check causal buffering for short clips and close events. Freeze the next choice before scoring independent, rights-cleared multi-site recordings with long negative sessions and separately annotated distant throws, drops, darkness and occlusion.

## End-to-end evidence and regression

With zero independent triggers, the positive workflow needed separate, intentionally selected **development controls**. [The control replay](iwdd_demo_check.py) used local video, the selected models, tracking, temporal validation and the application's normal pending-review writer in isolated databases. No production incident was created. The four pending reviews span three distinct sources. They are suspected events requiring human review.

| Profile / clip | Decoded frames in dashboard | Seconds before / after estimated release | Truncated roll |
|---|---|---|---|
| Hybrid 0292 | 56 | 2.60 / 8.40 | Pre |
| Trained 0107 | 20 | 2.44 / 1.36 | Both |
| Trained 0292 | 24 | 2.95 / 1.65 | Both |
| Trained 0429 | 16 | 1.42 / 1.58 | Both |

- All four reviews persisted and were readable after reopening SQLite. OpenCV decoded all stored JPEG sequences, eight exported snapshots and the expected MP4 frame counts. FFmpeg decoded four H.264 exports with `-xerror`. These exports are derived from the dashboard's stored JPEG sequences.
- [The browser check](iwdd_playback.py) copied the databases into temporary local storage. [Headless Chrome](iwdd_playback.cjs) logged into the actual dashboard using an ephemeral account on loopback, selected each pending item, played through the last frame, sought to release and loaded its overlay. All 116 distinct stored frame indices across the four reviews loaded. Truncated context limits review value even when decoding succeeds. This small control run cannot establish field reliability.
- Local sample from 0107 — [interaction snapshot](../../outputs/iwdd_independent/demo_action/b1510fa1f43e05f724fb9dc81f7a3e2f/interaction.jpg) and [H.264 review](../../outputs/iwdd_independent/demo_action/b1510fa1f43e05f724fb9dc81f7a3e2f/review.mp4). These links require the local ignored outputs.
- **66/66 garbage tests and 102/102 pipeline checks passed.** The isolated regression suite verified sustained trespass (6a), sustained no-parking (8), moving vehicle rejection (24a), uncalibrated cameras (33), ID change and cooldown behavior (36c), and vehicle exclusion from person trespass (36d). These are controlled checks. No fresh live-camera accuracy claim follows.

## Reproducibility and scope

This phase added only evaluation tools, this report, the [machine-readable summary](independent_results.json) and a Git ignore exception for the report. The output directory `outputs/iwdd_independent` contains the freeze, scope rationale, profile configs, per-clip logs, scores, development grid, regression log, isolated databases and playback reports. The [breakdown script](iwdd_breakdown.py) checks persisted review counts and creates the two local partition manifests without opening reserve videos. The action checkpoint remains `models/garbage_monitoring/iwdd_action.pt`. See [ACTION.md](ACTION.md) for training, opt-in operation and rollback. No media or weights were added to version control.

Historical one-time commands, in order, from the project root using the existing environments. **Do not repeat these inference stages on consumed footage.** The harness requires fresh output directories.

```powershell
$gpu = '.\.venv-garbage-gpu\Scripts\python.exe'
& $gpu -B -m evaluation.garbage.iwdd_holdout lock
& $gpu -B -m evaluation.garbage.iwdd_holdout original
& $gpu -B -m evaluation.garbage.iwdd_holdout hybrid
& $gpu -B -m evaluation.garbage.iwdd_holdout action
& $gpu -B -m evaluation.garbage.iwdd_demo_check hybrid
& $gpu -B -m evaluation.garbage.iwdd_demo_check action
```

Repeatable checks using retained outputs and cached development features. Scoring verifies the historical freeze against the pre-move local backup and unchanged weights. Archive verification applies only to saved predictions. The browser step requires local Chrome and Node with WebSocket support. Media export uses FFmpeg. If deployment files have since changed, preserve the historical results.

```powershell
$gpu = '.\.venv-garbage-gpu\Scripts\python.exe'
$py = '.\.venv\Scripts\python.exe'
& $gpu -B -m evaluation.garbage.iwdd_holdout score --source-archive outputs/layout_backup_20261227/before.zip
& $gpu -B -m evaluation.garbage.iwdd_refine
foreach ($profile in 'hybrid','action') {
    $folder = "outputs/iwdd_independent/demo_$profile"
    & $py -B -m evaluation.garbage.iwdd_playback $folder --media-only
    & $py -B -m evaluation.garbage.iwdd_playback $folder --browser-only
}
& $gpu -B -m evaluation.garbage.iwdd_breakdown
& $py -B -m unittest discover -s tests/garbage_monitoring
& $py -B test_pipeline.py
```
