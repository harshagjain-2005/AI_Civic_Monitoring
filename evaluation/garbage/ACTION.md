# CivicGuard disposal action training · 26 December 2026

**Research only. Keep the default original/shadow profile.** Local transfer learning ran on the existing RTX 2050. No Colab upload, remote training, identity attribution or automated confirmation. See [prior evaluation](IWDD.md) and [machine-readable training and replay results](action_results.json).

## Why this experiment

The previous validation had 30 positive and 30 normal clips. The original detector found no events. Hybrid found two static deposits, no throws and one unmatched late review. Only 1/29 approximate target boxes overlapped a raw proposal at IoU ≥0.30. Neither profile reached a tracked release. Even perfect proposals could match at most 6/30 original or 16/30 hybrid onsets within the available warm-up and post windows. A tracker cannot recover a reliable trajectory from absent boxes. There are no linked object labels to demonstrate an ID-switch improvement. This experiment leaves ByteTrack thresholds and the shared person detector unchanged.

## Research and model choice

- Greco et al., [MIVIA reference baseline](https://doi.org/10.1016/j.imavis.2026.106125), sample up to 8 FPS with 64-frame sequences, SigLIP2 frame features and a local–global temporal adapter. The reported F1 of 0.79 has a different protocol and cannot be compared directly to our onset matches.
- [Kim et al.](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Kim_K-Fold_Ensemble_of_Hiera_and_VideoMAE_for_Illegal_Waste_Dumping_WACVW_2026_paper.pdf) combine Hiera and VideoMAE V2 with classification and timestamp regression. The development score uses a wider contest tolerance. [Hiera](https://github.com/facebookresearch/hiera) has Apache 2.0 code and CC BY-NC 4.0 weights. [VideoMAE Base](https://huggingface.co/MCG-NJU/videomae-base-finetuned-kinetics/tree/488eb9a0565f257b32866000305c8178965eb9f6) is Kinetics-400, CC BY-NC 4.0. Neither generic backbone directly supplies an IWDD output. Multi-fold full transformer training was not attempted on 4 GiB.
- [X3D localization](https://openaccess.thecvf.com/content/WACV2026W/WasteVision/papers/Almorsy_X3D-Based_Illegal_Waste_Dumping_Detection_with_Temporal_Localization_WACVW_2026_paper.pdf) is another compact alternative. [IWDD training code](https://github.com/00200200/Video-Waste-Dumping-Detection---IWDD) describes local training. No independently verified compatible dumping checkpoint from these implementations was used.
- [ERISLab IWDD](https://huggingface.co/ERISLab/iwdd2027-eris/tree/b8e7746ced33249bed5a80bc38a618fa09dab05b) is a task-specific MIT-tagged checkpoint. Its card describes frozen ImageNet-21k ViT-B/16 with adapters and a temporal head over 16 frames at 5 FPS. Our local validation is drawn from MIVIA's public training set. ERIS disjointness could not be verified, so scoring it would risk contamination. The [YOLOv8m](https://huggingface.co/rohitbinoj/illegal-dumping-yolov8m/tree/315127da85ea3bc59f88a12e5b55cf30786338e0) and [YOLO11](https://huggingface.co/manthankharote/Illegal-Dumping-YOLOv11/tree/9d53382314e3260786fb955b1cdb97feedddc0aa) repositories surfaced object weights without a verified temporal onset interface. No external repository code ran.
- Local comparison used [TorchVision R3D-18](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.r3d_18.html) and [MC3-18](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.video.mc3_18.html), both KINETICS400_V1. Full SHA-256 digests are pinned in [video_features.py](../../garbage_monitoring/video_features.py). The downloads matched the published hash prefixes. Model loading uses weights-only deserialization with strict keys. [TorchVision's license notice](https://github.com/pytorch/vision#pre-trained-model-license) distinguishes its BSD code from upstream model terms.

## Scope and data

The [public MIVIA training release](https://github.com/MiviaLab/IllegalWasteDumping/tree/f07cce9f43839482425cb6668e6580f1efb616db) and the [authors' description of the training task](https://mivia.unisa.it/iwddcontest2027/) were the basis for this local research benchmark. The earlier audit recommended written clearance. A general-use license for the footage and derived weights was not established. This run relied on the designated training purpose and your explicit request for local fine-tuning. No claim of broader authorization. Obtain terms before publishing, sharing or deploying. Cite Greco, Ricciardi, Sansone and Vento, *Benchmarking illegal waste dumping detection: A public video dataset and a reference baseline*, Image and Vision Computing, 2026.

Only the locked [train and validation manifests](iwdd_lock.json) are used. Public test and quarantined footage were excluded. The 316 training clips span 129 estimated groups. There are 153 positives, of which 150 have a window center within the ±1.25 s weak training radius, and 163 normal clips. Three positives supplied no onset loss. Feature normalization uses training windows only. No object annotations were inferred from an onset.

All normal clips contribute both average and hardest-window loss. Spot checks include carrying bags and litter pickup (vid0099, vid0030), collection trucks (vid0191, vid0214), pre-existing bags and pedestrians (vid0301) and ordinary movement (vid0118). The source has a binary label and a static/dynamic subtype for positives. It provides no independent authorization labels. These examples support binary dumping discrimination. Camera policy remains responsible for permitted bins and collection areas.

## Training and validation

- Machine was a Core i5-12450H, 8 cores and 12 threads, 15.65 GiB addressable RAM and a 4 GiB RTX 2050. The PyTorch environment uses Python 3.13.5, Torch 2.14.1+cu126, TorchVision 0.29.1+cu126, OpenCV 5.0.0.93 and NumPy 2.5.4.
- Input uses a full-view RGB resize to 112×112 to retain border activity. This distorts aspect ratio and loses small-object detail. Sampling differs from Kinetics pretraining. A causal sampler targets 5 FPS and emits 16-frame windows every four accepted frames, with 3.0 s between the first and last frame at exactly 5 FPS. Clips with no complete window receive no prediction. No padding or future frames.
- Frozen 3D convolutional features were cached for 10,006 windows per backbone over the 376 videos, taking 376.4 s. Peak Torch tensor allocation was 444 MiB for feature extraction and 984 MiB for the second training sweep. This excludes CUDA runtime and unrelated GPU allocations.
- Each fit updates the pretrained 512→400 Kinetics projection and a new 96-unit head. The context winner has 833,906 trainable parameters. The projection's weight change had L2 norm 1.206. No convolutional layers were unfrozen. The pooled comparison uses the last feature map average. Motion adds changes and spatial extrema from layers 3 and 4. Context also compares each window to the mean of up to four preceding windows.
- The training loss combines onset-neighborhood classification, within-clip ranking and bounded offset regression. The second experiment adds a ranking penalty for an earlier response more than three seconds before onset. This addresses early triggers that suppress the true event. Repeated activity outside annotated onsets is incompletely labeled.
- Seed 317, AdamW, batch 16 clips, classifier rate 0.00015, other rate 0.0006, weight decay 0.02, gradient clipping at 2, deterministic Torch algorithms. Up to 32 epochs with seven epochs of patience. Thresholds 0.35 to 0.99 were scanned on validation. Selection prioritizes at most two normal-clip alerts, then event F1, then fewer false positives. This is an experimental operating point, not a deployment acceptance threshold. The same development clips informed early stopping, thresholds and architecture choice. Scores are optimistic and not independent test accuracy.
- The checkpoint is an atomic best-weight export, not an optimizer resume bundle. Each reload verifies validation F1. Full per-epoch grids and selected predictions are under `outputs/iwdd_training/fit01` and `fit02`. Re-running the four second-stage fits from cached features produced four identical checkpoint hashes in `repeat`.

### Cached-window selection

| Training | Backbone and features | Best / total epochs | Threshold | TP / FP / FN | Precision | Recall | F1 |
|---|---|---:|---:|---|---:|---:|---:|
| Initial | R3D pooled | 5 / 12 | .90 | 4 / 7 / 26 | 36.4% | 13.3% | 19.5% |
| Initial | R3D motion | 12 / 19 | .95 | 5 / 9 / 25 | 35.7% | 16.7% | 22.7% |
| Initial | MC3 pooled | 4 / 11 | .90 | 5 / 6 / 25 | 45.5% | 16.7% | 24.4% |
| Initial | MC3 motion | 2 / 9 | .90 | 6 / 7 / 24 | 46.2% | 20.0% | 27.9% |
| Earlier-response penalty | R3D motion | 4 / 11 | .75 | 5 / 6 / 25 | 45.5% | 16.7% | 24.4% |
| Earlier-response penalty | R3D context | 5 / 12 | .65 | 6 / 11 / 24 | 35.3% | 20.0% | 25.5% |
| Earlier-response penalty | MC3 motion | 3 / 10 | .90 | 8 / 4 / 22 | 66.7% | 26.7% | 38.1% |
| Earlier-response penalty | **MC3 context** | **6 / 13** | **.90** | **10 / 6 / 20** | **62.5%** | **33.3%** | **43.5%** |

The winner's training loss decreased from 1.726 to 0.540 by epoch 6. The MC3 motion variant had higher precision but missed two additional events. Context recovered five static and five dynamic onsets. No test-set evaluation was run.

## Integrated validation against the previous implementation

CivicGuard replay used the same 7,596 sampled times across 60 official-training development clips as the earlier hybrid run. Both media identity and timestamp lists were checked. The app evaluates frames at stride max(1, round(FPS / 5)). The classifier also samples by media time. The integrated scores below take precedence over cached measurements. A true positive requires one same-stream estimate within ±2 s of the first annotated visible action. Extra or late predictions count as false positives. A miss is counted when there is no match, even if the clip is too short.

| Profile | TP / FP / FN | Precision | Recall | F1 | Normal-clip alerts | Replay FPS |
|---|---|---:|---:|---:|---:|---:|
| Original | 0 / 0 / 30 | undefined | 0% | 0% | 0 | 13.89 |
| Hybrid | 2 / 1 / 28 | 66.7% | 6.7% | 12.1% | 0 | 14.44 |
| MC3 action | 10 / 6 / 20 | 62.5% | 33.3% | 43.5% | 2 | 14.56 |

- Action matched 5/15 static, 5/15 dynamic and 1/5 night positives. There were 0 duplicate matches. The 2 normal-clip alerts imply 9.16 per negative hour over 786.305 s. The earlier hybrid had none on these clips. This deterioration rules out default activation.
- Onset-to-review p50/p95 was 1.733 / 2.4 s. Processing p50/p95 was 41.796 / 86.108 ms. Peak process RSS was 2028.2 MiB and sampled device memory 1979 MiB. Separate repeat training and regression checks overlapped parts of the replay, so use throughput only as a rough local measurement. Every stored evidence sequence was decoded (16/16). Short post-roll was flagged for 16 sequences.
- The action branch recovered both prior static hits (vid0292 and vid0381). In vid0076 it triggered early and again near onset. Vid0316 and vid0334 triggered around vehicle activity before the labeled throw. Vid0181 triggered late during continued unloading. A person near a scooter in vid0434 and a vehicle with flashing lights in rain in vid0500 are normal examples that need more coverage. These are visual observations, not causal attribution to a particular feature. No tracker changes were justified.
- The full garbage-monitoring suite passed 66 tests and the isolated legacy pipeline passed 102 checks. Existing dashboard, camera, video input, storage, detector and ByteTrack source files were compared with the prior snapshot. Only the new action profile changes the existing YAML configuration.

## Runtime and fallback

Selected checkpoint `outputs/iwdd_training/fit02/mc3_18_context.pt` is exported to `models/garbage_monitoring/iwdd_action.pt` (3,364,789 bytes). It requires the frozen backbone `models/garbage_monitoring/mc3_18-a90a0ba3.pth`. Both are local and Git-ignored. Head SHA-256 is `c6c90dbeba6649940afb48df1c8d767efbf84c1636ecdcf70ee30b32eb1fbe76`. Do not share the head or source media without clearance.

Use a separate PowerShell session from the project root for supervised local evaluation. The server does not download anything. Use the project's existing camera policies and only authorized sources.

```powershell
$gpu = '.\.venv-garbage-gpu\Scripts\python.exe'
$env:CIVICGUARD_GARBAGE_PROFILE = 'action'
$env:CIVICGUARD_GARBAGE_DEVICE = '0'
$env:CIVICGUARD_GARBAGE_MODE = 'shadow'
& $gpu dashboard_pro.py
```

For pending review evidence, explicitly set `$env:CIVICGUARD_GARBAGE_MODE = 'review'` before starting the server. The action classifier requires a single full-frame monitored rectangle with corners (0,0), (1,0), (1,1), (0,1) and no allowed, exclusion or collection polygons. Never remove policies to trigger the model. A partial view, protected area, unavailable model or failed hash check uses the previous hybrid logic. Empty policies cannot escalate. Check `action_active` and `action_error` on the existing admin health endpoint. A load failure is latched until the stream is recreated.

The temporal model is an alternative review trigger for eligible views. It does not use or assign actor IDs, require the old object-release gates or claim a precise landing. The stored box represents the whole field of view. The legacy schema's landed field holds decision time for rendering, not an observed landing. The confidence is an uncalibrated score. An excursion triggers once at ≥0.90, then needs three low windows and at least 15 s to rearm. Closely spaced events may merge. Source gaps, policy changes, loops and seeks use the existing stream reset logic. The optional model shares read-only weights, keeping temporal history per stream. The normal garbage and actor trackers still supply the existing overlays.

Evidence stores through the decision using the existing pending SQLite/JPEG review path. Post-roll may be shorter than the old seven-second policy and is marked truncated. Existing collection, retention and approval controls still apply. No incident was confirmed. The isolated CPU API check on vid0292 produced a pending review and decoded all 24 annotated frames through the admin endpoint. This was a Flask test-client check, not a live-camera or browser playback claim.

To restore the default after stopping the server, use

```powershell
Remove-Item Env:CIVICGUARD_GARBAGE_PROFILE,Env:CIVICGUARD_GARBAGE_DEVICE,Env:CIVICGUARD_GARBAGE_MODE -ErrorAction SilentlyContinue
& $gpu dashboard_pro.py
```

## Reproduce locally

Use the two existing environments and locked dataset described in [IWDD.md](IWDD.md). Use fresh output folders. The optional `--download` flag only obtains missing official Kinetics weights with full hash checks. Existing feature caches are reused after source, version and model checks. For a fresh extraction, preserve the previous cache separately. No public test folder is needed.

```powershell
$gpu = '.\.venv-garbage-gpu\Scripts\python.exe'
$run = 'outputs/iwdd_rerun'
& $gpu -B -m training.iwdd_features --download --device cuda:0 --batch 8
& $gpu -B -m training.iwdd_train "$run/fit01" --device cuda:0
& $gpu -B -m training.iwdd_train "$run/fit02" --device cuda:0 --onset-rank
& $gpu -B -m training.iwdd_export "$run/fit02"
& $gpu -B -m evaluation.garbage.iwdd_dev "$run/action" --profile action --device 0
& $gpu -B -m evaluation.garbage.iwdd_report $run "$run/action_results.json"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/garbage_monitoring
.\.venv\Scripts\python.exe -B test_pipeline.py
```

The export refuses to overwrite a different model. A different training result needs a separate evaluation and a reviewed change to the pinned action digest in `config/garbage_monitoring.yaml`. Check `settings.json`, `selection.json`, individual histories and the actual predictions. A new GPU, driver, library version or changed preprocessing can affect results.

## Limitations and next experiment

Keep this model research-only. There are only 0.2184 negative hours. The small number of scenes, weak timestamps, short videos and repeated development comparisons are major sources of uncertainty. Do not use this validation result as evidence that an alert identifies illegal conduct. Extend the benchmark with rights-cleared long negative CCTV sessions, real bin use, retrieval, collection crews and multiple camera sites. Annotate individual releases, actor trajectories and landing regions. Evaluate a spatial verifier on new sites, especially for bag handling, parked vehicles, glare and rain. Use a separate, adequately powered blind set for any final decision.

