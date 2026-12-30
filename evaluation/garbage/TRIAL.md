# CivicGuard disposal trial, 26 December 2026

**No-go for deployment.** Keep the original profile and shadow mode. The experimental hybrid is for supervised replay. Reviews indicate suspected activity. The application makes no determination of identity, intent or legality.

## Audit and sequence

1. Read the existing root [skill](../../SKILL.md) and validate it with skill-creator. Preserve the local camera registry and README edits. Freeze the original code at 8fbea81d8682a44e098e05f661fbfe3cfcd4d492 and reproduce the miss.
2. Review available models and data. Freeze an onset test, keep the demo separate, and run original and alternative pipelines on the same validation streams.
3. Retain the existing attributed branch and add optional anonymous deposit review. Test the hypothesis that a trajectory into a changed surface plus observable clearance can recover bulky items.
4. Check evidence, privacy boundaries and failure cases. Lock the validation choice, then evaluate separate footage. Keep rollout conditional on measured gains.

The working baseline archive, original YAML, package freeze, hashes, process logs and per-source predictions are under `outputs/disposal_trial`. No production camera policy, review or incident record was created by the trial.

- `backend/video_source.py::VideoSource.read` supplies media timestamps and loop information. `backend/camera_manager.py::CameraPipeline` hands the latest frame to an asynchronous worker. Its PTS can differ from wall time, and frames can be dropped. Direct file playback in `dashboard_pro.py::generate_frames` uses frame index divided by nominal FPS. Replay is a controlled file test, not a live throughput claim.
- `dashboard_pro.py::process_frame` calls separate tracked person/vehicle and waste detectors on clean pixels. The 0.55 person gate and occlusion leave no accepted person at the first toss in the demo. The first clear sightings afterward are around 11.92 s. Changing the shared COCO detector would also affect parking and trespassing.
- `garbage_monitoring/vision.py::WasteDetector` used a fixed 12-frame buffer at every sampling rate. `temporal.py::Reasoner` needs a consistent label and ID through co-motion, separation, landing and departure. The local eight labels are can, lifesaver, mask, plastic bottle, bottle cap, plastic cover, thermocoal and wood. Bulky furniture and filled waste bags have no dedicated class. In the demo the baseline proposed bottles and caps, without a usable thrown-item trajectory.
- `vision.py::Scene.update` detected persistent changes but `pipeline.py::Stream.observe` only logged them. A ten-second warm-up and ten-second post window also exclude short examples. These misses remain in the denominator. Empty monitored areas disable escalation.
- `repository.py::Repository.save` already transacted JPEGs and metadata together. Before this change only three frames were decoded to check readability. Random per-run keys could also duplicate a review on deterministic file loops.

## Model and data decisions

| Candidate | Verification and tradeoff |
|---|---|
| [MIVIA IWDD](https://github.com/MiviaLab/IllegalWasteDumping/tree/f07cce9f43839482425cb6668e6580f1efb616db) | Public benchmark of 500 clips with static, dynamic and hard-negative cases. The [contest](https://mivia.unisa.it/iwddcontest2026/) and public repository do not establish a redistribution or model-training license for this installation. Use only as local benchmark material. No footage in Git. |
| [IWDD training repository](https://github.com/00200200/Video-Waste-Dumping-Detection---IWDD), [Hiera and VideoMAE paper](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Kim_K-Fold_Ensemble_of_Hiera_and_VideoMAE_for_Illegal_Waste_Dumping_WACVW_2026_paper.pdf), [X3D paper](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Almorsy_X3D-Based_Illegal_Waste_Dumping_Detection_with_Temporal_Localization_WACVW_2026_paper.pdf) | Relevant action research. Repository describes creating checkpoints locally. No compatible dumping-specific artifact with verified weights, licensing and independent test provenance was established. No external repository code was run. |
| [VideoMAE](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics/tree/488eb9a0565f257b32866000305c8178965eb9f6) | CC BY-NC 4.0 card, 346,161,616-byte safetensors. [Class list](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics/blob/488eb9a0565f257b32866000305c8178965eb9f6/config.json) covers Kinetics-400 without a dumping class. [Fine-tuning guidance](https://huggingface.co/docs/transformers/en/tasks/video_classification) requires target data and a new classification head. No action verifier enabled. Its training memory and latency on 4 GiB are unmeasured. |
| [ByteTrack](https://github.com/FoundationVision/ByteTrack/tree/d1bf0191adff59bc8fcfeaa0b33d3d1642552a99) | MIT reference. The installed implementation is [Ultralytics](https://github.com/ultralytics/ultralytics) 8.4.177, AGPL-3.0. Retain one tracker per stream, the 0.10 proposal floor and [two-stage association](https://docs.ultralytics.com/modes/track/). Weak links maintain IDs without independently authorizing events. |
| [YOLOv8n](https://huggingface.co/Ultralytics/YOLOv8) and [pose](https://huggingface.co/Ultralytics/YOLO26) | COCO actors and optional COCO keypoints. AGPL-3.0 cards. Pose revision 070ac3c51435984d992ba92eb3f234daf4e4500d. Local v8n is a custom checkpoint. Its dataset YAML declares CC BY 4.0, but the grant for the local checkpoint and complete image lineage remain unverified. |
| [TACO YOLO11s](https://huggingface.co/fabiocigaina/TACO-yolo11s), revision 6ee8e6fd4e4804b8d5885d09cbe373a8befcc728 | 19.19 MB. Bag/wrapper, cigarette, bottle, cap, can, other plastic, carton, cup and other. MIT card, [TACO toolkit](https://github.com/pedropro/TACO) MIT. Original image terms, [training code](https://github.com/FabioCigaina/YOLO-Litter-detection) and upstream Ultralytics obligations need independent clearance before distribution. Local hash matched HF LFS. Tested offline with tracking settings. |

The pose and TACO revision/hash pairs are pinned in `garbage_monitoring/weights.py`. Local waste SHA-256 is `ebed7435bd070229bd93fb6b9f569c226c71a902beb5922b3800940c20437737`. Actor SHA-256 is `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`. Original YAML SHA-256 is `b92c2761756a77ac917b4a9a9f0668efa5cf625c0a35c0b0fa4fd6e2cc46c689`. Checksums identify the tested files. They do not establish rights or accuracy.

## Implementation

- `config/garbage_monitoring.yaml`, `garbage_monitoring/config.py` and `vision.py` add opt-in profiles. The tracking trial uses high/new/match thresholds of 0.20/0.35/0.83 and a 0.75 s lost buffer scaled by a moving average of actual source intervals. Warm-up is 2 s, persistence 3 s, retrieval and post windows 7 s each. Original settings remain available. Shorter waits increase the risk of counting delayed retrieval.
- `deposits.py` adds a second path in hybrid mode. For stable fixed views it checks a fresh high-contrast surface, inward optical flow, a unique nearby person track, movement away or visual clearance, and surviving changes after the retrieval window. It requires a monitored landing and honors exclusions, bins and permitted collection areas. It abstains on competing people. The score is the surviving fraction of changed pixels, not a probability. The person is never assigned to this indirect event. A moving shadow, a temporarily stationary object or an unrecognized cleaner can still fool these cues.
- `pipeline.py` retains the existing throw/drop/placement and vehicle logic. It bounds motion history at 120 reduced frames, pending changes at 12 and recent cross-path comparisons at 64 per stream. Cuts, stale frames, size changes, policy changes, loops and time discontinuities discard incomplete observations. Nothing is extrapolated beyond EOF. Similar releases close together may merge. File deduplication uses a first-frame signature, camera, filename, quantized time and location. Changed sampling can still create another key.
- `backend/camera_manager.py` and `dashboard_pro.py` carry disposal-only file/source metadata. `repository.py` checks timestamps and all JPEGs. The service retries transient storage failure once with the same ID. SQLite publishes complete clips atomically, with a pending review and interaction index. Retention is seven days for unconfirmed media, enforced on startup and periodic cleanup. Confirmed evidence follows the existing operator-managed retention policy. The existing admin endpoints and CSRF gate remain in place. Only an explicit reviewer decision can project a case into incident history.
- `frontend/static/js/disposal.js` shows the file offset, score type, zone and anonymous status. Original raw detector frames, names of people and face embeddings are not archived by the new branch. Review images can still depict identifiable people. Keep the database and all experiment exports private.

## Evaluation protocol

The validation IDs come from the official training partition. No model was trained on them. [Manifest](trial_manifest.json) fixes SHA-256 pairs, split, scene descriptors, shape, rate and weak labels. Distinct files were screened for visible scene overlap. The local demo is a previously examined excerpt of **official test vid0114**, from the same courtyard as training vid0271. Neither counts toward a fresh-camera test. Results are a small internal diagnostic and cannot be reported as an official benchmark.

Replay uses original pixels, every second frame, source index / nominal FPS, review mode, explicit synthetic full-frame monitoring, no rejected or hidden intervals, and one camera per file. All candidates receive the same frame order. Each label allows one event in the same clip with estimated release within +/-2 s of onset, inclusive. Additional predictions are false positives. Extra in-window predictions count as duplicates. False alarms/hour uses only negative footage. Decision latency starts at the labeled onset. Precision, duplicate rate and evidence rate are undefined without predictions. Weak labels cannot establish object localization, intent, ownership, exact release or detailed action classification. Use `score.py` with independently adjudicated labels for stricter evaluation.

Hardware was an RTX 2050 with approximately 4 GiB VRAM, driver 610.91, Torch 2.14.1+cu126, torchvision 0.29.1+cu126, OpenCV 5.0.0.93, NumPy 2.5.4 and lap 0.5.14. The baseline used the unmodified loaded code with diagnostic trace capture. Reported FPS is frame count divided by summed per-video elapsed time from replay. GPU memory is sampled device-wide every ten processed frames. Cold starts, variable GPU clocks and concurrent diagnostics affect timing. No sustained live capacity claim follows.

Tracker sweep on saved validation detections, without pose or event scoring

| High / new / match / lost | Tracks | At least 1 s | Single observations | Weak links |
|---|---:|---:|---:|---:|
| .25 / .45 / .80 / 12 frames |17|14|0|240|
| .20 / .35 / .83 / .75 s |31|22|1|268|
| .15 / .25 / .85 / 1 s |38|28|2|126|

The middle setting is a conservative trial between the other two. More linked detections can include background errors. No IDF1 or calibrated probabilities are claimed.


## Running the trial

Start PowerShell in the project root. The installed GPU virtual environment is usable. For a fresh machine use the project's pinned `requirements-garbage.txt`, matching CUDA wheels and the locally trusted checkpoints above. Restore the local custom detector from your approved backup. The two optional model files are checked with `python -m garbage_monitoring.weights pose taco` if restoration is needed. Do not substitute an unknown pickle.

~~~powershell
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
$root = 'outputs/disposal_trial'
& $py -m pip check
& $py -B -m evaluation.garbage.fixtures $root
& $py -B -m evaluation.garbage.fixtures $root --split holdout
~~~

Only if the files are missing and you have permission, append `--fetch` to the relevant fixtures command. It verifies video and annotation hashes before publishing the local files. The separate local demo is already in `videos/garbage_throwing.mp4`. It is excluded from the scored summary. To reproduce validation, use a fresh output directory for each run. Original replays on the revised code use the original detection settings. The first recorded baseline predates the new timing and evidence instrumentation.

~~~powershell
$run = "outputs/repeat_$(Get-Date -Format yyyyMMdd_HHmmss)"
foreach ($profile in 'original','tracking','hybrid','taco') {
  & $py -B -m evaluation.garbage.iwdd $root "$run/$profile" demo 8 17 56 252 254 261 271 272 --profile $profile --keep-evidence --trace
  if ($LASTEXITCODE) { throw "Replay failed for $profile" }
}
& $py -B -m evaluation.garbage.track_sweep "$run/original"
& $py -B -m evaluation.garbage.export_trial "$run/hybrid"
~~~

The server uses an admin-only player for a timestamped JPEG sequence, with raw and annotated frame routes. The optional offline exporter requires FFmpeg with libx264 and writes one MP4, two JPEGs and metadata per retained pending **trial** case. File outputs and replay databases are outside the application retention job. Keep the trial directory private and remove it when the authorized evaluation ends. Never publish these files. A replay uses isolated accounts, temporary evidence directories and synthetic monitored areas. It does not put alerts into the running dashboard.

### Supervised local UI

Run just one dashboard process. These PowerShell variables affect only this session and its child processes.

~~~powershell
$env:CIVICGUARD_GARBAGE_PROFILE = 'hybrid'
$env:CIVICGUARD_GARBAGE_MODE = 'review'
& .\.venv-garbage-gpu\Scripts\python.exe -B dashboard_pro.py
~~~

Use a test installation. In **Administration > Disposal review > Camera disposal policy**, load the registered ID `cam_demo_garbage_throwing`. Record the current policy before changing it. For the sample only, a ground area below the van can be used for review.

~~~json
{"monitored_zones":[[[0.25,0.57],[0.78,0.57],[0.78,0.92],[0.25,0.92]]],"authorized_bin_zones":[],"exclusion_zones":[],"permitted_collection_zones":[]}
~~~

Save, then start the camera wall tile in AI mode and replay from the beginning. Preview alone does not run detection. Refresh Disposal review and inspect the before, interaction and after frames. No area was commissioned on a production camera. For a real camera, map the actual ground, authorized bin openings, permitted collection areas and exclusions before review.

For rollback stop the server, restore the previous test policy if changed, then restart with the original settings.

~~~powershell
$env:CIVICGUARD_GARBAGE_PROFILE = 'original'
$env:CIVICGUARD_GARBAGE_MODE = 'shadow'
& .\.venv-garbage-gpu\Scripts\python.exe -B dashboard_pro.py
~~~

### Optional detector training

No learning or checkpoint replacement was performed. IWDD's weak video labels are insufficient for a detector. There is no cleared camera-separated set of reviewed boxes for bulky waste, bags and the required hard negatives. The local still-image dataset lacks those target classes and documented scene splits. A generic video head has no verified in-domain gain here.

For an authorized pilot, collect separate training, validation and sealed test cameras. Use stable source and scene keys across adjacent clips. Review all objects in each selected training and validation frame. Include smaller distant items, temporary placement, recovery, bag carrying, cleaning and bin use. Empty text files designate reviewed backgrounds without any target object. Existing garbage in a negative **event** may still need a positive **box**. Mine mistaken proposals on training footage and use fresh validation footage to check changes. Do not use the holdout or demo for training.

Provide a JSON object with a `frames` list, one entry per image. Paths are relative to the manifest. Required fields include `image`, `label`, `split` (train, val or test), `source`, `scene`, image `sha256`, `permission` (documented grant), `reviewed` and `training_allowed` (both true for train/val). Test records only need split, source, scene and SHA-256. Their images are never read by the training tool. Use YOLO text rows of zero-based class and normalized center x, center y, width and height. In order, labels are can, lifesaver, mask, plasticbottle, plasticbottlecap, plasticcover, thermocoal, wood, garbage_bag and bulky_waste. The tool checks source groups, exact hashes, a conservative train/validation image similarity screen and bounds. A human still needs to audit near duplicates and class balance.

~~~powershell
& $py -B -m training.train_waste evaluation/local/frames.json outputs/box_check
& $py -B -m training.train_waste evaluation/local/frames.json outputs/box_pilot --train --device 0
~~~

Use fresh directories. The second command requests 15 epochs, batch 2, 640 px, FP32 and seed 37 from the hash-checked existing model. Hardware fit of training remains unmeasured. Keep the resulting weights separate, calibrate on validation, and repeat event-level comparisons on a new holdout before considering deployment.


## Measurements

Validation covered 3,122 processed frames across 232.82 source seconds. The five positives were 8 and 56 (dynamic) and 17, 271 and 272 (static). Negatives 252, 254 and 261 covered 120.5 seconds of parking, pedestrian and market traffic. All four pipelines had zero duplicate predictions and zero alerts on the negative footage. The measured 0/h is weak evidence. Even a stationary Poisson approximation gives an upper one-sided 95% rate near 89.5/h. The operational goal is at most 0.5/h.

| Validation | TP / FP / FN | Precision / recall / F1 | FPS | Processing p50 / p95 ms | Peak RSS / sampled GPU MiB | Playable |
|---|---|---|---:|---|---|---|
| Frozen original | 0 / 0 / 5 | undefined / 0 / 0 | 8.11 | 83.82-133.35 / 121.39-196.90 per-clip ranges | 1605.9 / 486 | no events |
| Local + tracking | 0 / 0 / 5 | undefined / 0 / 0 | 10.54 | 66.86 / 176.88 | 1610.4 / 469 | no events |
| TACO + tracking | 0 / 0 / 5 | undefined / 0 / 0 | 11.25 | 74.67 / 128.42 | 1746.7 / 638 | no events |
| Local hybrid | 1 / 0 / 4 | 1.00 / .20 / .333 | 7.12 | 120.61 / 196.82 | 1568.8 / 467 | 1/1 |

The baseline stored per-clip percentiles only. No global baseline quantiles can be reconstructed. No latency or evidence rate is estimable for runs without alerts.

The hybrid match on vid0271 was exactly at the two-second boundary. The estimate was 14.00 s for a 12 s label. A bulky item moved again after the initial placement, and the decision came at 21.52 s. Latency p50 and p95 both equal 9.52 s with one observation. A one-second rule would give **zero** matches. Static recall was 1/3, dynamic recall 0/2. The absence of matches away from the courtyard, the lost person tracks and the unrecognized bag motion argue against deployment. The 1/1 precision is unstable. No calibrated score or cross-site gain follows.

The earlier demo independently illustrates the failure mode but shares that same scene. Original, tracking and TACO each produced no event. Hybrid estimated 10.72 s for an 11 s weak label, with a pending review at 18.64 s. It detected deposition without confidently assigning a throw subtype or actor. The 0.9276 score is the changed fraction of the selected pixels.

**Selection lock** occurred at 17:34:08 IST on 26 December, after all four validation runs and before inspecting any held-out frames. Highest validation F1 with fewer false positives as tie-break selected hybrid for the experiment only. The ID list and SHA-256 of each detector and evaluator source are recorded in the trial selection JSON. Five public-test files were staged by label and duration before locking. Clip identities and weak labels were known, pixels and predictions were withheld. Scenes were checked visually after lock. One negative resembles the location in an earlier unscored clip search. There is no authoritative camera ID map. This is neither a random sample nor an independent new-site benchmark.

~~~powershell
foreach ($profile in 'original','hybrid') {
  & $py -B -m evaluation.garbage.iwdd $root "$run/holdout_$profile" 5 18 180 253 256 --profile $profile --keep-evidence
}
~~~

## Verification

~~~powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests/garbage_monitoring
& .\.venv\Scripts\python.exe -B test_pipeline.py
node --check frontend/static/js/disposal.js
~~~

- 53 disposal tests and 102 original pipeline checks passed. JavaScript syntax and GPU environment dependency checks passed. Added tests cover weak links, scene resets, file-loop duplicates, simultaneous sources, retrieval, stationary people, ambiguous actors, damaged media, a temporary write failure, duplicate matching and the training input gate. The existing suite covers pose, occlusions, person transfers, hard negatives, permissions, CSRF and idempotent review projection.
- The original demo and validation reviews were replayed from a copy of the isolated SQLite database using two temporary administrator sessions in headless Chrome. All 88 demo frames and all 86 validation frames loaded in order from the beginning through the last frame. The before, play, interaction seek and annotated overlay controls worked. The FFmpeg exports decoded to those same frame counts. No production reviews were confirmed. Neither clip proves that operational cameras can sustain that throughput.
- `evaluation/garbage/fixtures.py` verifies pinned content and checked a fresh download of vid0254 and its JSON. `replay.py` gained frame timing and decode checks. `iwdd.py` runs the isolated comparison and checks stored evidence. `track_sweep.py` replays proposals. `export_trial.py` writes offline examples. `train_waste.py` prepares scene-grouped detector inputs and optionally starts training. `requirements-garbage.txt` pins the GPU monitoring dependency. The gitignore exceptions keep this report and the unmodified supplied skill discoverable. The skill passed the bundled quick validator. No global skill was installed.


## Holdout decision

The [machine-readable results](trial_results.json) include the validation choice, run summaries and code hashes. Rechecking the hashes after holdout replay found no changes. Five separate files contributed 1,373 analyzed frames over 100.249 source seconds. Both profiles missed the static event (180) and both dynamic events (253 and 256). No duplicate or false disposal reviews were raised. Clips 5 and 18 provided only 47.915 negative seconds.

| Holdout | TP / FP / FN | Precision / recall / F1 | False alerts per negative hour | FPS | p50 / p95 ms | Peak RSS / sampled GPU MiB |
|---|---|---|---:|---:|---|---|
| Original | 0 / 0 / 3 | undefined / 0 / 0 | 0 observed | 14.35 | 52.28 / 94.61 | 1583.3 / 313 |
| Hybrid | 0 / 0 / 3 | undefined / 0 / 0 | 0 observed | 14.42 | 55.77 / 74.57 | 1604.3 / 335 |

No holdout review means evidence success, duplicate fraction, precision and decision latency are undefined. Scene changes were observed on both positive and negative clips. The distant rural event starts at 2 s near the end of warm-up. Clip 253 provides only 7.4 s after labeled onset, leaving little time for settlement and the full seven-second retrieval window. Clip 256 has brief motion near a vehicle and pre-existing bags. There was no processing failure. These are risk factors and observations, not individually proven causes. None of these clips should be re-used as an untouched test.

The desired 90% precision, 85% recall, 87% F1, 0.5 false alarms per negative hour and fully playable test evidence were **not demonstrated**. No live municipal feeds were opened and no field soak was performed. The next useful investment is licensed, scene-separated examples of people carrying, releasing, retrieving and legitimately collecting objects, with dense boxes around occlusions. Require new-camera gains and long, reviewed negatives before enabling any automatic route. Keep hybrid opt-in and human-reviewed.


### Registered file worker check

The isolated `cam_demo_garbage_throwing` AI worker read the registered MP4 with the hybrid profile and synthetic full-frame monitoring. It emitted one pending anonymous review, offset 10.72 s, decision 18.56 s, 114 buffered frames. It delivered 198 snapshot checks. Advancing to source second 28.4 took 79.44 wall seconds, with 583 analyzed frames, 127 overwritten pending frames and one stale frame. The wall source ran slower than real time. This check used the existing file reader and AI worker. The two Chrome checks used retained offline replay reviews. The worker test used a temporary database and did not populate the operational review queue.

The retained offline demo example is `outputs/disposal_trial/hybrid/4f3495def0b6be9640bf8ae6499e8044/review.mp4` and the validation example is `outputs/disposal_trial/hybrid/c2c1c1bb1ca697c402ff915821ac98ea/review.mp4`. Each has a matching interaction snapshot, post-event snapshot and metadata in its folder.

