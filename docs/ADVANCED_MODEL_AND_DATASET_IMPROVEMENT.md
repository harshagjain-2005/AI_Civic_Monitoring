# CivicGuard advanced model and dataset evaluation

29 December 2026 · Local experiments on the RTX 2050 · **NO-GO for deployment**

## Decision and scope

Keep the existing original model and shadow default. The experimental actor detector is available for supervised comparison. The two newly trained disposal heads and object detector remain research artifacts. No test sequence was used to choose weights, thresholds, regions of interest for training, or timing parameters. All paired clips are now consumed. No identity recognition, enforcement action, remote training or video upload occurred.

The [structured results](../evaluation/advanced_results.json) contain per-source errors, confidence intervals, training settings and measurements. The [dataset index](../evaluation/advanced_dataset_manifest.json) records origins, class counts, scene groups, clocks, derived visit intervals, footprints and split provenance. Local source videos, evidence, model binaries and detailed manifests stay outside Git.

## 1. What carried forward

I checked the [Stage 1 experiments](DETECTION_IMPROVEMENT_STAGE_1.md), [Stage 2 evidence workflow](EVIDENCE_IMPROVEMENT_STAGE_2.md), [Stage 3 assessment](FINAL_SYSTEM_EVALUATION_STAGE_3.md), [reliability notes](RELIABILITY.md), both historical project reports, training exports and prior scores. Before edits I regenerated the [Stage 3 summary](../evaluation/stage3_final_results.json) in memory and compared it to the stored JSON and checked the existing pilot source lock. The pre-change commit was `8fbea81d8682a44e098e05f661fbfe3cfcd4d492` with extensive existing working-tree changes. The local baseline, status, pre-change source snapshot and experiment plan are in `outputs/advanced/{initial.json,status.txt,source.zip,plan.md}`.

| Prior comparison | Verified result | How to interpret it |
|---|---|---|
| Disposal development | 60 videos, 38 groups, 12 TP, 5 FP, 18 FN, 70.6% precision, 40.0% recall, 51.1% F1 | Two alerts on 786.305 negative seconds, 9.16 per negative hour |
| Prior pilot | Disposal 1/1 with 0 FP, entry 3/13 with 0 FP, parking 1/3 with 1 FP | Consumed. Used as development evidence here |
| Demonstrations | Six sources produced records both with sampled replay and with actual workers using isolated fixtures. Saved zones then gave three records across two sources | A workflow check, not a generalization estimate |
| Matched storage | 41,169,032 bytes saved, 47.4177% smaller, 30/30 corresponding media hashes equal | The `comparison/after` arm. The separate CRF 23 arm named `matched` changed five clips and is excluded from that claim |
| Regression and stability | 116 unit and 102 pipeline tests. External 1,850.3 s, controlled 3,606.7 s | Earlier runs. External preview did not establish sustained multi-camera inference |

## 2. Failure analysis

### Disposal

Of 18 development misses, 15 never crossed the selected temporal threshold. The affected IDs are 0001, 0004, 0026, 0058, 0129, 0157, 0195, 0246, 0349, 0365, 0386, 0400, 0483, 0486 and 0494. The other three estimates were early. Each adds one FP and one FN under the fixed ±2 s matching rule.

| Clip | Reference onset, s | Predicted release, s |
|---|---:|---:|
| 0128 | 7 | 1.38 |
| 0316 | 6 | 3.00 |
| 0334 | 21 | 10.78 |

Normal clips 0448 and 0500 account for the two other false alerts. All missed cases had windows. The prior onset-context traces show zero tracked waste frames in 11 of the 18 misses, zero person frames in seven and zero raw waste frames in three. These counts overlap. Even a nearby proposal could be unrelated to the released item. Weak first-onset labels cannot establish the exact hand, object or landing. The evidence store received all 17 original proposals. There is no evidence of 18 missing writes.

The original motion branch already tests spatial support, release, displacement, landing, persistence, retrieval, ambiguity and departure. It remains bounded and subject to zone policy. The learned full-view branch mixes scene context and a motion crop. Its anonymous proposals cannot prove who dropped something, whether the item was waste, the exact destination or permission. Neither this work nor the prior project gives a reliable general solution for small objects or abandonment. Broadening the temporal gate would also admit early responses and unrelated gestures.

### Entry and parking

Lower-center proximity uses 40 px for people and 45 px for vehicles. The earlier entry misses break down as follows. The indices are zero-based in the prior pilot's target lists.

| Primary observable failure | Cases | Interpretation |
|---|---|---|
| No nearby tracked person | Walk2 1,2 · Browse2 1 · LeftBox 1 · LeftBag_PickedUp 3 · Meet_WalkTogether1 1 | Six of ten. Detection, confidence filtering or localization failed to supply a usable anchor |
| Only one supporting tick | Walk2 0 · Meet_WalkTogether1 0 | One of 13 and one of 18 ticks respectively, insufficient for dwell |
| Fragmented support | LeftBox 0 | Four observations in 63 ticks with three IDs |
| Interrupted support | LeftBag_PickedUp 0 | Three observations in 17 ticks with one ID |

A track-free interval cannot establish whether ByteTrack or the upstream detector dropped a particular actor. Sparse support and poor box recall made detector coverage the first priority. The entries use configured occupancy including people already present, 1.2 s dwell and 2 s grace. The same geometry and callbacks produced successful alerts for other tracks. Neither incorrect polygon scaling nor downstream evidence loss was demonstrated as the dominant cause.

The Teteg three-wheeler lacks a dedicated supported COCO class. It had intermittent nearby tracks (55/325 ticks, two IDs). Its neighboring scooter had zero support in 195 ticks. A generic car label on the three-wheeler can yield a spatial match without reliable class recognition. At Kemantren, a real traffic wait passed stationary verification at 31.359 s. A separate contextual trial required a majority of support in the five seconds preceding dwell, with at least 20 observations within a quarter of one box width. It would have rejected the queue and two of three correct YOLO26s decisions at their original confirmation times. I rejected that rule. The earlier association-floor gain alone does not establish queue awareness. Stationarity remains a reason for review.

### Saved boundaries and operating mode

The saved configuration changed since Stage 3. I replayed a read-only copy of the six current camera documents with Stage 3 in isolated review mode, 1280 parking input and jitter verification. There were 721 inference calls in 85.53 s, 8.43 calls/s including overhead. Both current records had original and annotated images plus playable clips. All 12 assets and 103 clip frames were checked against the source.

| Demo | Current outcome | Reason |
|---|---|---|
| Sidewalk | No disposal record, zero action windows | The revision 4 quadrilateral is near full view. The action and small-release branches require explicit full coverage with no permitted or excluded areas. The remaining spatial checks did not confirm a release |
| Bags | One disposal proposal, 14 windows | Revision 3 has a full monitored zone. Its hidden overlay still applies. The earlier additional parking region is absent, accounting for the third historical record |
| Warehouse | One entry | Enabled restricted area intersects a qualifying track |
| Corridor | No entry event | Only a no-parking region is configured |
| Blue car | No parking alert | All six earlier stationary samples lie 36.8–38.6 px outside the matching saved boundary |
| Truck | No parking alert | All six samples lie 6.0–13.0 px outside the boundary |

Valid exclusions are separate from model misses. The previously flagged crossing edges in the Wirosaban live entry boundary were left alone. The fresh research rectangle is confined to a scratch store. The saved zones file SHA-256 is `148d3af4378503e86855b323835f6a80313bce8042a57ce14d5987ca512a894f`. No automatic expansion, permission changes, edits to saved dwell, or use of an overlay visibility toggle as a policy override occurred. The shadow default and the explicitly enabled review workflow yield different records.

## 3. Technology and source review

I checked implementation examples, publisher information and checkpoint metadata. License statements describe the specific artifacts inspected. They do not establish blanket rights over training images, footage, model outputs or third-party checkpoints.

| Technology and primary reference | What was checked | Decision for this laptop |
|---|---|---|
| [Roboflow](https://github.com/roboflow) and [Universe](https://universe.roboflow.com/) | Versioned datasets, hosted models and export tools. Neither has a single model or blanket dataset license. [Versioned export](https://docs.roboflow.com/datasets/versions/dataset-versions/exporting-data) can supply YOLO labels | Local public-export cleanup and training avoided hosted inference. No account, hosted weights, or private uploads needed for this build |
| [Supervision](https://github.com/roboflow/supervision) and [PolygonZone](https://supervision.roboflow.com/latest/detection/tools/polygon_zone/) | MIT utilities for anchor membership, counts and tracking. No weights required | Lightweight CPU operations. Replacing the existing bottom-center test would still require the current per-zone grace, dwell, revision, deduplication and evidence machinery. No measured benefit |
| [Ultralytics](https://github.com/ultralytics/ultralytics), [YOLO26](https://docs.ultralytics.com/models/yolo26/), [official assets](https://github.com/ultralytics/assets/releases/tag/v8.4.0) | AGPL-3.0 or separate enterprise terms. Compared COCO detectors with local tracking, trained the nano detector for waste. Release hashes verified for YOLO11s, YOLO26n and YOLO26s | Already integrated. Measured below. No person/vehicle retraining necessary for the comparison |
| [ByteTrack](https://github.com/FoundationVision/ByteTrack) and [Ultralytics tracking](https://docs.ultralytics.com/modes/track/) | Upstream MIT, bundled implementation follows Ultralytics terms. Motion and two-stage association, no appearance weights needed | Retain independent per-stream trackers. More permissive association was evaluated separately from final class gates. No evidence to justify an additional appearance model |
| [Alsaker littering detection](https://github.com/BaraaAlsaker/littering-detection) and [v1 release](https://github.com/BaraaAlsaker/littering-detection/releases/tag/v1.0.0) | AGPL-3.0 project, YOLO11m with person/trash tracking and temporal rules. A 40,498,732-byte best.pt is listed. The private training set and separate data permissions are unavailable | Relevant release logic, heavier detector, no verified CivicGuard class mapping. I did not execute the third-party pickle or assume it was compatible |
| [SAHI](https://github.com/obss/SAHI) | MIT slicing and merging framework. Uses a detector supplied by the caller | Evaluated the existing equivalent four-crop coverage probe, without adding a second runtime. It costs four forwards plus merging. Insufficient gain for continuous inference |
| [TACO](https://github.com/pedropro/TACO) | MIT toolkit, COCO-style instance masks. I counted 1,500 images, 4,784 annotations and 60 categories. Image license fields were missing on 715, generic CC on 319 and ODbL contributor text on 466 | A candidate for litter masks and clutter. No uniform image grant or independently verified compatible deployment checkpoint. No TACO images added to the trainer |
| [MMAction2](https://github.com/open-mmlab/mmaction2) and [Torchvision MC3-18](https://docs.pytorch.org/vision/main/models/generated/torchvision.models.video.mc3_18.html) | Apache-2.0 toolkit with pretrained recognition/localization models. Weight and dataset terms vary. Existing Torchvision video encoder provides Kinetics features with a distinct license and data provenance | The existing encoder avoids a separate compiled stack and duplicate video backbone. Train a small head on true onsets. Larger video fine-tuning belongs on a suitable GPU |
| [RF-DETR](https://github.com/roboflow/rf-detr) and [Nano revision](https://huggingface.co/Roboflow/rf-detr-nano/tree/9f201577d9415f0378084748d27e68586e6b3600) | Apache-2.0 repository and Nano card. COCO, 384 pixels, 121,926,336-byte safetensors. Local pinned revision with remote code disabled, isolated Transformers dependencies | Evaluated directly for people. High event recall came with six false alarms and substantially greater latency. Needs specialized labels for waste |
| [MIVIA IWDD](https://github.com/MiviaLab/IllegalWasteDumping), [contest](https://mivia.unisa.it/iwddcontest2027/) and [ERIS weights](https://huggingface.co/ERISLab/iwdd2027-eris) | First-onset video labels. The MIT-tagged ERIS entry uses ViT adapters and a temporal transformer. Model terms do not confer rights to clips. Benchmark overlap cannot be ruled out | Use locally locked, non-overlapping scenes. Avoid importing a competing checkpoint of uncertain overlap and extra video memory cost. Obtain permission before external processing or deployment |
| [HF waste images](https://huggingface.co/datasets/Akhila-9849/waste_littering), [PKLot](https://web.inf.ufpr.br/luizoliveira/research-interests/pklot/), [UA-DETRAC](https://sites.google.com/view/daweidu/projects/ua-detrac) | The HF dataset is tagged CC BY 4.0 for static objects. PKLot provides CC BY 4.0 occupied/vacant parking-space images. UA-DETRAC provides vehicle tracking research data, with reuse terms to verify | Useful for proposals or occupancy. None directly supplies legal parking context, dwell and traffic-stop labels for these scenes. No deployment weights assumed |

## 4. Data preparation and limitations

**Objects.** The [litter v1 card](https://universe.roboflow.com/akash-my5s0/litter-vw3ru-h7yrt) was identified from the existing 6 May 2026 export. I could not independently confirm its live card. Its bundled README says CC BY 4.0. Attribution is included. The review in `training/advanced_data.py` inspected 1,282 image files, converted 389 polygon annotations to enclosing boxes and clipped 95 rounding overruns within 0.0001. Invalid geometry and duplicate annotation rows fail validation. Three empty label files require semantic review. The dHash screen flagged 28 possible near matches, 13 crossing vendor splits. Test files were given precedence solely for duplicate screening. No vendor test image enters training or validation. Validation holds out whole filename families Monitoring, Screenshot, b and prepared. Nine remaining families train the model. These families are approximate source identifiers. Neither known camera independence nor complete semantic label accuracy can be guaranteed.

| Split | Images | Boxes | Projected area below 32² px at 640 | Empty images |
|---|---:|---:|---:|---:|
| Train | 936 | 1,516 | 27 | 1 |
| Validate | 192 | 411 | 6 | 0 |

Validation contains 204 bottle boxes and no lifesaver examples. The eight categories lack a distinct refuse bag class. Plastic covers are an incomplete proxy for wrappers. Only 1.8% of training boxes are small by the above definition. Static close-ups cannot teach release, pickup or authorization. The original waste model's training overlap is uncertain. This re-partition is a transfer experiment, not a fair independent mAP contest with that model.

**Video.** Verified existing source, label, encoder and paired-view hashes. The training set has 316 clips in 129 groups, 78 dynamic, 75 static, 163 normal, 29 at night. Validation has 60 clips in 38 groups, 15 dynamic, 15 static, 30 normal and six at night. There are 8,369 train and 1,629 validation windows. One training clip is too short for a window and supplies no supervised feature. The archive contains two aligned 3,072-dimensional float16 views per window, times, group and class metadata, and the Kinetics output projection. It excludes video frames, public test examples, timing exceptions and incident media. Validation uses the original chronological cadence. Gradient updates and normalizer fitting use training groups only. No dense interval or person-object labels were invented.

**Paired sources.** Three previously reserved and three newly obtained clips from [CAVIAR](https://homepages.inf.ed.ac.uk/rbf/CAVIARDATA1/) cover a Lisbon shopping centre, one corridor and one frontal view at 384×288, 25 Hz. Credit goes to the EC Funded CAVIAR project, IST 2001 37540. Derived visit annotations retain CC BY-SA attribution. Each decoded frame count matched its XML. Ground points use box center x and bottom y. Continuous visits of at least 1.2 s qualify. Reentries within two seconds merge. The six clips yielded 15 target visits. The Terban road rectangle adds a moving-traffic negative. The polygons simulate restricted areas and make no legal assertion.

Three new local 1280×720 public municipal recordings at Margo, Terban and Wirosaban span roughly 95 s each, without audio. The road scenes include moving motorcycles, low light, glare and a white car waiting at a signal for about half a minute. A curb region covers four stationary cars. Two additional parked vehicles in the timing subset give six positive references including a partly occluded van. All six were already present. The fresh set lacks adequately labeled motorcycle, bus and truck parking arrivals. Legal status is unknown. Redistribution rights are unverified, so no street recordings are packaged.

Five prior timing-only exclusions (0019, 0140, 0315, 0431, 0433) form a separate challenge. Three belong to the publisher's training folder, two to its test folder. None was in the project's train, validation or previously tested scene groups. The local catalog was already known. These clips are not an external disposal field study or a new official benchmark split. I checked the original onset labels and used monotonic elapsed presentation timestamps. Maximum deviation from the decoded nominal frame clock was 0.031 s. Normal and mirrored thumbnail correlation against the other locked cohorts peaked at 0.760, below the existing 0.85 duplicate screen. Four clips have a first onset, one is normal. The additional nine non-disposal views were visually screened at intervals only. Their negative exposure is weaker than the publisher labels. No second human adjudicator participated.

## 5. Candidate selection on exposed data

The development screen used 975 sampled Grenoble images and 976 road frames. Every detector saw the same frames for its task. Predictions were cached before ByteTrack. Person boxes were greedily matched at IoU ≥0.5 and score ≥0.55 against 1,363 XML objects. Moving people are better annotated than stationary bystanders, so unmatched boxes are only a proxy for false detections. Timings below exclude the first call. They include preprocessing and transfer to CPU, with no dashboard, evidence or tracker cost. `evaluation/advanced/diagnosis.py` replays the existing geometry, tracking and dwell functions on the cached proposals. It does not reproduce every fallback in the application.

| Person detector | Box matches / extras | Box P / R | Visit TP / FP / FN | Median ms | Peak allocated MiB |
|---|---:|---:|---:|---:|---:|
| YOLOv8n 640 | 64 / 1 | 98.5 / 4.7% | 3 / 0 / 10 | 10.7 | 40 |
| YOLOv8n 960 | 137 / 6 | 95.8 / 10.1% | 5 / 1 / 8 | 17.2 | 135 |
| YOLOv8n rotated | 212 / 1 | 99.5 / 15.6% | 8 / 2 / 5 | 11.4 | 91 |
| YOLO11s | 166 / 13 | 92.7 / 12.2% | 6 / 1 / 7 | 18.8 | 118 |
| YOLO26n | 76 / 0 | 100 / 5.6% | 3 / 0 / 10 | 14.4 | 71 |
| YOLO26s | 237 / 14 | 94.4 / 17.4% | 8 / 0 / 5 | 15.7 | 118 |
| RF-DETR Nano | 617 / 205 | 75.1 / 45.3% | 12 / 6 / 1 | 60.9 | 150 |

YOLO26s gave the best zero-extra-event result on this screen without rotating a particular view. RF-DETR had better box recall and slightly higher raw event F1 (0.774 versus 0.762), with materially more false events and nearly four times the median detector latency. At 0.10 association and 0.55 decision, YOLO26s had 9/2/4 visits. For people alone I kept 0.55 at both stages.

| Vehicle detector at 1280 | TP / FP / FN at 0.55 | At 0.10 association, 0.55 decision | Median ms | Peak allocated MiB |
|---|---:|---:|---:|---:|
| YOLOv8n | 1 / 1 / 2 | 1 / 2 / 2 | 39.1 | 96 |
| YOLO11s | 2 / 0 / 1 | 2 / 1 / 1 | 36.1 | 223 |
| YOLO26n | 2 / 0 / 1 | 2 / 0 / 1 | 32.1 | 107 |
| YOLO26s | 3 / 1 / 0 | 3 / 0 / 0 | 37.0 | 187 |

Three targets cannot establish reliability. Kemantren's true alert shifted from 7.99 s to 48.34 s versus the original. The 0.10 trial gives the tracker more observations, including low-confidence ones. Decisions still require 0.55. The lower floor applies only to YOLO26s calls at the tested 1280 parking setting. It can affect association for both categories on a shared camera. No dense vehicle annotations were available for defensible vehicle mAP. No alternate tracker, extra appearance network, frame rotation, repeated crops, or polygon library was required.

## 6. Training and checkpoint selection

The local machine had an i5-12450H, 15.65 GiB RAM and an RTX 2050 with 4 GiB VRAM. I used the existing GPU environment with Python 3.13.5, Torch 2.14.1+cu126, torchvision 0.29.1 and Ultralytics 8.4.177. The stated 50 W limit was not a measured power trace. Detector and temporal training ran locally. No Colab session, paid resource or upload was started.

### Waste localization

Transferred 696/708 state entries from verified COCO YOLO26n. Local pilot settings were 448 px, batch 4, seed 317, 8 epochs, AdamW at 0.001, cosine decay, AMP, no image cache and patience 7. AMP checks passed. The highest recorded validation mAP50–95 was epoch 8, which happened to be the final epoch. I reloaded the best checkpoint and validated independently of the training loop. On 192 validation images, precision was 46.8%, recall 18.9%, mAP50 16.9% and mAP50–95 11.4%. The logged final training-loop mAP50–95 was 11.8%. These are different validation passes. Peak allocated memory was 413 MiB. The final CSV records 426 s of training.

The project already has approximate boxes on 29 small development targets. At score 0.10 and IoU ≥0.30 the same-frame probe gave these results. Proposal totals count everything returned, including duplicates across crops. This is coverage, not mAP.

| Input | Existing hits / proposals | Trial hits / proposals | Median ms, existing / trial |
|---|---:|---:|---:|
| 640 | 1 / 51 | 1 / 62 | 14.6 / 17.2 |
| 1280 | 3 / 116 | 2 / 89 | 29.5 / 35.2 |
| Four overlapping crops | 5 / 206 | 5 / 226 | 62.8 / 72.2 |

The paired probes shared the GPU with a development replay. Absolute timings vary under contention. The model failed to improve small-object coverage, so the original waste detector stayed in both final arms. The new model is available only by explicit selection.

### Disposal timing

The 833,906-parameter context head consumes cached Kinetics MC3-18 features. The trials combine random mixtures of global and localized motion views, a constant feature mask per clip, training-only normalization, a first-onset ranking objective, time-offset regression and hard normal windows. Localization compares against distant responses. The group variant samples scenes with inverse square-root frequency weights. The early variant tests an extra penalty on premature responses with sampling without replacement. Neither uses fabricated dense negative labels. Both used seed 317, AMP, adaptive local batch 6, AdamW learning rates 0.0001 for the pretrained projection and 0.0006 elsewhere, cosine decay, up to 32 epochs and 7-epoch patience.

Selection prioritizes at most two negative-video alerts, then F1 and fewer alerts on the same validation set. Scores are uncalibrated. PR points are discrete chronological replays including trigger state, rather than a per-frame precision curve.

| Development method | Epoch selected / stopped | Threshold | TP / FP / FN | P / R / F1 | Negative alerts |
|---|---:|---:|---:|---:|---:|
| Stage 3 mixed view | Prior | 0.925 | 12 / 5 / 18 | 70.6 / 40.0 / 51.1% | 2 |
| Group weighted | 16 / 23 | 0.950 | 7 / 5 / 23 | 58.3 / 23.3 / 33.3% | 2 |
| Early suppression | 11 / 18 | 0.975 | 6 / 3 / 24 | 66.7 / 20.0 / 30.8% | 1 |
| Global + mixed mean | Prior | 0.850 | 11 / 4 / 19 | 73.3 / 36.7 / 48.9% | 1 |

Group and early head training took 27.7 s and 17.2 s respectively excluding extraction, with 506 and 498 MiB allocated. I stopped the group run after epoch 2, resumed from the saved optimizer, scheduler, scaler and selected state, then verified predictions after reloading the selected head. Additional equal-weight score and logit averages, including both trained heads, failed to beat the existing mixed view. The new group head's full application replay reproduced its 7/5/23 result on 7,596 calls. All 12 reviews were playable. Median/p95 confirmation latency was 1.8/2.7 s, processing was 12.62 calls/s and the GPU sample peak was 1,109 MiB. These timing conditions differed from the historical Stage 3 run. The joint experimental profile passed a separate 29-frame, four-window real-model smoke test. The fresh comparison therefore keeps the Stage 3 head, including the limited motion verifier, for both arms.

## 7. Colab handoff

| Goal | Upload this notebook | At its file prompt select |
|---|---|---|
| Object fine-tuning | [CivicGuard_Custom_Training.ipynb](../training/notebooks/CivicGuard_Custom_Training.ipynb) | `outputs/advanced/packages/CivicGuard_Objects.zip` (132,398,819 bytes) |
| Temporal head | [CivicGuard_Temporal_Training.ipynb](../training/notebooks/CivicGuard_Temporal_Training.ipynb) | `outputs/advanced/packages/CivicGuard_Temporal.zip` (115,599,919 bytes) |

1. Confirm you may process the public export or derived research features in an external runtime. The archives are local. They contain no private camera footage, incident evidence, authentication database, application secrets or personal Drive tokens.
2. Open [Google Colab](https://colab.research.google.com/), choose **File → Upload notebook** and select one notebook. Under **Runtime → Change runtime type** choose an available free GPU. Availability varies under [Colab's limits](https://research.google.com/colaboratory/faq.html). Use a fresh runtime for each workflow.
3. For optional persistence across a complete VM reset, set `SAVE_TO_DRIVE = True` in the first code cell before starting. Approve only your own Drive mount. The default keeps data in the runtime. Use **Runtime → Run all** and choose the matching ZIP when prompted. No API key or Roboflow sign-in is needed with these packages.
4. The GPU build of PyTorch comes from the Colab runtime. The notebook checks CUDA with an allocation, installs task dependencies, verifies the exact archive hash, extracts it safely, verifies all split and file fingerprints and launches the bundled trainer in a separate process. The Colab detector defaults to 35 epochs at 640 pixels with an adaptive batch, a larger trial than the laptop pilot. The temporal notebook trains the group variant on frozen features. The script prints the selected checkpoint hash and plots PR.
5. Keep the automatically offered results ZIP. It contains the best native checkpoint, manifest, environment and PR plot. The detector exports `best.pt`, validation curves, JSON and CSV. Temporal export includes `iwdd_advanced.pt`, history, PR values, events and metrics. Keep each export under a new local experiment folder. Scores and hashes from Colab will generally differ.
6. To recover, select the same runtime storage or mounted Drive, same ZIP and same `RUN_NAME` and run all again. Files live under `CivicGuard/<kind>/<archive hash prefix>/<run name>`. The loaders resume from `fit/weights/last.pt` or `resume.pt`. If the VM vanished without Drive persistence, or no epoch completed, start a new name. Use only checkpoints you produced. The local interruption exercise covered the temporal trainer. A real Colab disconnect and a detector interruption were not simulated.

I verified both package CRCs, clean extraction, data validators and training CLI imports. A local notebook dry run used the actual local exports and substituted file selection, package installation, training invocation and browser download. It verified the plots, hashes and exported ZIP contents. This does not test a remote GPU runtime.

For a new public export, sign into [Universe](https://docs.roboflow.com/datasets/universe/universe/download-a-universe-dataset) if prompted. Open the authorized project and desired version, review its license, select **Download Dataset → Download dataset → Continue**, select the YOLOv8 object format and ZIP option, then download. Preserve the README and version, extract to a new local directory, check the exact eight-class order and review source groups. If the card is unavailable or access is denied, request access from the owner. A different dataset needs a fresh manifest, leakage review and notebook build. It will fail the current notebook hash guard by design.

## 8. Local integration and rollback

| Artifact | Path | SHA-256 prefix |
|---|---|---|
| Person/vehicle candidate | `models/detectors/yolo26s.pt` | `646f8bc3fe0a6568` |
| Object trial | `outputs/advanced/detector/export/best.pt` copied to `models/detectors/litter26n.pt` | `fc720b56ffec6dac` |
| Group trial | `outputs/advanced/group/export/iwdd_advanced.pt` copied to `models/garbage_monitoring/iwdd_advanced.pt` | `1505b27694d4ab9d` |
| Early trial, offline only | `outputs/advanced/early/export/iwdd_advanced.pt` | `468217999fc289a7` |

Global and camera-isolated loaders use the same local selectors. The app checks the full digest before loading experimental detectors and then checks the task and class vocabulary. The group head also checks encoder, version and state compatibility with weights-only loading. Missing or invalid candidates fall back to the existing detectors or Stage 3, then earlier compatible heads. Verify `actor_profile` and `waste_profile` under authenticated `/api/status` and inspect the actual action digest in health. An opt-in setting alone is insufficient to establish that an experimental model loaded.

For a supervised **isolated** research process use these environment settings before starting the app with the usual launcher. Keep sandbox camera, zone, auth, event and media paths separate. The paired harness does that automatically. The code below changes process settings only and leaves the operating mode alone.

```powershell
$env:CIVICGUARD_ACTOR_PROFILE = "yolo26s"
$env:CIVICGUARD_PARKING_IMGSZ = "1280"
$env:CIVICGUARD_PARKING_JITTER = "1"
$env:CIVICGUARD_GARBAGE_PROFILE = "stage3"
$env:CIVICGUARD_GARBAGE_DEVICE = "0"
```

The comparison ran in explicit review mode inside scratch stores. To reproduce the lower-performing research ablations separately use `CIVICGUARD_GARBAGE_PROFILE=advanced_group` or `CIVICGUARD_WASTE_PROFILE=litter26n`. To roll back, close the experimental process and launch with the prior environment. If starting from clean defaults, unset the variables and restart. The shipped default remains original/shadow. Do not overwrite original detector or video checkpoints. For future cloud outputs, verify origin and hashes against the trusted job, compare class order and preprocessing, evaluate on development data and register a separate digest and filename. A checkpoint's own hash alone is not a trust source.

## 9. Paired test protocol

The local lock at `outputs/advanced/paired/lock.json` has SHA-256 `542862d0760c3ae99031153e40cccacdef86d66aeaa149045cfd6f1d9fd6fd11`. The preregistered inputs, hashes, target starts, visit intervals, dwell policies, detectors and score code were frozen before either replay. Cases were annotated independently of model output. Both arms used the same machine, source files, isolated database per arm, Stage 3 review, original waste model, full policy for disposal, configured fixture zones, 1280 parking and the original jitter check. Camera-local ByteTrack and tracking state restart per clip. Sampling uses the nearest integer stride to 5 Hz, including 5.56 Hz for the 16.67 Hz clip. The source clock is presentation time from the first frame, except for XML frame index / 25.

A maximum one-to-one match requires the same source, category and zone. Disposal matches release within ±2 s. Entry matches a decision inside the visit with ±0.2 s tolerance and within 40 px of the closest labeled foot. For parking the decision must occur during the annotated stop, at least 4.5 s after the start and within 45 px of its anchor. The 0.5 s tolerance only affects scoring. The application still enforces five seconds of dwell and three seconds of grace. Duplicate predictions are false positives. Latencies are confirmation minus reference start in video seconds. Calls/s count sampled frames over decode, inference and inline processing, excluding model construction and final asynchronous drain. CUDA peak means allocated memory in process, including cached resident models, excluding driver and other applications.

## 10. Fresh paired results

**The candidate improved stationary vehicle coverage. Entry and disposal F1 did not improve.** Under the locked procedure, both arms analyzed 14,979 decoded frames, 3,002 inference calls and 598.43 s of source time (0.1662 h) each. There were five distinct IWDD scene groups, two Lisbon viewpoints within one shopping centre and three street cameras. That is ten view or scene identifiers across nine conservative source clusters. Some sources have multiple labels. Do not sum the module durations.

| Module | Videos | Targets | Hours | Fully negative seconds | Baseline TP / FP / FN | Candidate TP / FP / FN |
|---|---:|---:|---:|---:|---:|---:|
| Disposal, including weak negatives | 14 | 4 | 0.1662 | 503.94 | 1 / 3 / 3 | 1 / 3 / 3 |
| Entry | 7 | 15 | 0.0845 | 95.00 | 13 / 1 / 2 | 13 / 1 / 2 |
| Parking | 5 | 6 | 0.0981 | 190.03 | 0 / 0 / 6 | 5 / 3 / 1 |

| Module and profile | Precision | Recall | F1 | FP per all hours | FP per negative hour | Duplicate alerts | Median / p95 latency, s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Disposal · Stage 3 | 25.0% | 25.0% | 25.0% | 18.05 | 21.43 | 0/4 | 0.19 / 0.19 |
| Disposal · YOLO26s actors | 25.0% | 25.0% | 25.0% | 18.05 | 21.43 | 0/4 | 0.19 / 0.19 |
| Entry · Stage 3 | 92.9% | 86.7% | 89.7% | 11.84 | 0 | 1/14 | 1.64 / 2.54 |
| Entry · YOLO26s | 92.9% | 86.7% | 89.7% | 11.84 | 0 | 0/14 | 1.64 / 13.58 |
| Parking · Stage 3 | Undefined | 0% | 0% | 0 | 0 | No alerts | No matches |
| Parking · YOLO26s, locked | 62.5% | 83.3% | 71.4% | 30.59 | 18.94 | 2/8 | 7.21 / 46.61 |
| Parking · YOLO26s, nearest-anchor sensitivity | 50.0% | 66.7% | 57.1% | 40.78 | 18.94 | 3/8 | 6.31 / 17.42 |

**Why the parking count needs qualification.** The two far white Margo cars are only about 24 pixels apart in ground-point coordinates. The preregistered 45-pixel rule allows the same observed car to match either. Three detections near (212,196) have essentially identical boxes. Maximum-cardinality assignment attributed one at 53.46 s to the more distant neighbor. Inspection supports one repeatedly detected car. The additional calculation in [results.py](../evaluation/advanced/results.py) requires the nearest eligible vehicle, gives it the earliest confirmation and counts repeats as duplicate FPs. This post-hoc sensitivity is separate from the untouched locked score. **Use four credible matches for planning.** No model rerun or threshold change was made. A future protocol needs per-frame vehicle boxes and visibility or occlusion flags to separate adjacent anchors.

### Errors in the new footage

- **Disposal.** Both arms detected 0433. The 0019 static case occurs near the end, leaving little post-onset context. The 0140 release occurs amid traffic, and 0431 includes an occluded interaction around a van. All three were missed. The five publisher-labeled clips alone give 1/0/3, precision 100%, recall 25%, F1 40%, with only 9.72 s of publisher-labeled negative time. The motion verifier proposed a persistent patch beside a pedestrian in the OneShopOneWait corridor. The temporal classifier proposed events on Margo and Terban. These are the three false alerts under the weaker visual-negative screen. A persistent patch or action score cannot establish a disposal by itself.
- **Entry.** The baseline missed a crossing in EnterExitCrossingPaths and a short second visit in OneStopMoveNoEnter. It duplicated the OneLeaveShopReenter visit. The candidate recovered the crossing and removed the duplicate, but in OneShopOneWait it fired early at 10.8 s and missed one qualifying visit. Another match in that clip was 30.84 s late. All six ticks of the short second OneStopMoveNoEnter visit had nearby candidate support, yet no second confirmation was emitted. Spatial proximity alone cannot prove that the same ground point remained inside continuously. Further review should distinguish hysteresis, missed rearming, merged nearby people and track history before changing dwell. The old Grenoble gain did not generalize to this mall.
- **Parking.** The baseline saw a nearby track in only 12/90 ticks at the 0140 curb car, zero at the 0431 van, and 13/475 at just one Margo anchor. YOLO26s supported the 0140 car in all 90 ticks and recovered several Margo cars. The 0431 van still had zero nearby observations. Gaps in Margo support accompanied repeated records at nearly the same locations. Temporary track identity by itself did not prevent them. The white car waiting at Wirosaban triggered at 40.35 s. Terban moving traffic produced no parking record. There is no basis to infer a parking offense from these observations.

### Uncertainty and local cost

Approximate 95% Wilson intervals for candidate precision and recall are respectively 4.6–69.9% and 4.6–69.9% for disposal, 68.5–98.7% and 62.1–96.3% for entry, and 30.6–86.3% and 43.6–97.0% for locked parking. These assume independent trials and are optimistic when events share cameras. The parking sensitivity intervals widen the concern, with precision 21.5–78.5% and recall 30.0–90.3%. A paired exploratory bootstrap over five parking clusters gives a locked F1 difference interval of 0 to +0.857. Draws without positive references are excluded. There are only two independent entry clusters, so a cluster interval is not useful. The single disposal latency cannot characterize a distribution. Even zero entry alerts over 95 negative seconds provides little support for a low hourly false-alarm rate.

| Analyzed subset | Baseline calls/s | Candidate calls/s | Baseline / candidate peak allocated MiB | Baseline / candidate records captured | Baseline / candidate full-context records |
|---|---:|---:|---:|---:|---:|
| All disposal views | 16.99 | 13.65 | 208.7 / 339.1 | 4/4 · 4/4 | 4 · 4 |
| Entry views | 20.76 | 17.25 | 208.7 / 339.1 | 14/14 · 14/14 | 11 · 11 |
| Parking views | 14.92 | 11.32 | 182.4 / 339.1 | No baseline events · 8/8 | 0 · 5 |

These are joint application costs on the indicated subsets. The candidate took 219.98 s against 176.65 s over the same 3,002 calls, about 20% less throughput. The single-stream offline replay exceeded a 5 Hz sample target, with no guarantee for a loaded wall, live reconnects, sustained thermal operation or multi-camera scheduling. This trial did not rerun the previous soak tests.

## 11. Evidence, tests and preservation

The dashboard, Evidence Dossier, normalized zones, authentication, incident schema and retention design remain in place. The detector switch is applied on both global and isolated loads. Metadata names the actual detector or anonymous action branch. The test starts a new app process for scoring, rejects anonymous access, authenticates a temporary admin, verifies SQLite integrity and foreign keys, fetches the API index and each asset, checks SHA-256 and count, decodes images and MP4s and compares the original and clip frames at recorded source timestamps. A separate Chrome run paginates every card, opens images, plays the clips to the end, checks category filters and verifies that a review persists after reload.

| Evidence measure | Baseline | Candidate |
|---|---:|---:|
| Records with originals, annotations and video | 18/18 | 26/26 |
| Correct source, category and zone | 18/18 | 26/26 |
| Retrieved and verified assets | 106/106 | 153/153 |
| Clip frames checked | 809 | 1,303 |
| Browser playbacks | 18/18 | 26/26 |
| Full / partial context | 15 / 3 | 20 / 6 |

Two baseline clips lacked full pre-roll and one lacked post-roll. Six candidate clips lacked full pre-roll. All remained playable and marked partial. Duplicate incidents still require a monitoring fix even when their evidence is intact. The original browser test assumed at most twelve records. After it timed out, I changed the test to verify each page against API IDs and reran both arms successfully. The local notebook test initially reloaded NumPy by restoring the module dictionary. Limiting the substitute to Colab I/O resolved the harness error.

- 124 unit tests passed, including eight new profile, policy and label tests. All 102 pipeline regression checks passed.
- Zone integration, incident integration, multi-process zone refresh, smoke tests including 25 assets and the six-video Chrome editor test passed. The editor covered resize, multiple polygons, invalid crossing, save error, paused snapshots and active configuration changes.
- The first unit run appended one synthetic local `ACCESS_DENIED` line for the operator review test to `logs/auth_audit.log` at 04:17 UTC. I confirmed the file excluding the final line matched the pre-run hash. I left this append-only record intact, redirected that test's audit file into its temporary directory, asserted that denial is still recorded, reran all 124 tests and confirmed the live log digest stayed unchanged. No prior audit entries were removed.
- Both notebook archives passed CRC, import and dataset validation. The notebook simulations used real local exports, without claiming a Colab run. The browser and notebook checks operated on scratch copies. Auth and evidence databases from deployment were not training inputs.

## 12. Modified files and reproduction

| Area | Files added or updated |
|---|---|
| Runtime and profiles | `backend/actor_profiles.py`, `backend/dashboard.py`, `config/garbage_monitoring.yaml`, `garbage_monitoring/action_runtime.py`, `garbage_monitoring/pipeline.py` |
| Training | `training/advanced_data.py`, `training/advanced_detector.py`, `training/advanced_fit.py`, `training/advanced_package.py`, both notebooks under `training/notebooks/` |
| Experiment harness | `evaluation/advanced/` with actors, diagnosis, occupancy, fusion, probes, lisbon, catalog, paired, trial, notebook_check and results modules. Also `evaluation/garbage/iwdd_dev.py`, `evaluation/stage3_media.py`, `evaluation/evidence_browser.py` and `evaluation/evidence_browser.cjs` |
| Tests | `tests/test_advanced.py`, `tests/test_incidents.py` |
| Measurements and documentation | `evaluation/advanced_results.json`, `evaluation/advanced_dataset_manifest.json`, this report, `docs/reports/PROJECT_CONTEXT.md`, `docs/reports/DEVELOPMENT_LOG.md` |
| Local only | Three new opt-in model copies, downloaded detector candidates, paired media, annotations, predictions, checkpoints, evidence, logs, recovery snapshots, validated package ZIPs and index under `outputs/advanced/` and `models/`. Earlier checkpoints remain available |

These commands run from the repository root. The first regenerates the summary from the consumed receipts without inference. The next two repeat local checks. No new holdout accuracy can be obtained by replaying this cohort.

```powershell
$py = ".\.venv-garbage-gpu\Scripts\python.exe"
& $py -B -m evaluation.advanced.results
& $py -B -m unittest discover -s tests -t .
& $py -B -m tests.pipeline
```

The local pilot used `training.advanced_detector outputs/advanced/boxes outputs/advanced/detector --epochs 8 --size 448 --batch 4` and `training.advanced_fit outputs/advanced/temporal outputs/advanced/group --mode group`, each as a Python module. Use a new output directory for any additional fit. The early ablation uses `--mode early`. Package generation uses `python -m training.advanced_package` on the reviewed inputs. Preserve the matched notebook and archive together because regeneration can change their hashes. New evaluations require a separate output root, new unexposed scene groups, a new lock and matching rules agreed before running inference. The historical score code and old evidence were not reset.

## 13. Data priorities and deployment gate

The current data do not resolve camera diversity, tiny action trajectories, authorization labels, group occlusion, stationary repeat alerts or signal queues. A larger detector by itself did not resolve them. The following is a proposed collection budget and annotation protocol. None of these future examples is counted in the results.

1. **Reserve sites first.** Obtain explicit permission for collection, labeling, retention and training. For each task recruit 30 distinct sites, 18 train, six development and six final. Keep synchronized views, repeated visits, calendar bursts and nearby overlapping cameras together. Reserve final files with a separate custodian. Deduplicate by SHA-256 and thumbnail similarity in original and mirrored views before release. Document source, usage restrictions, zone revision, timestamp basis, viewpoint, resolution, weather, occlusion, light level and missing frames. Retain only authorized material, avoid identifiers and exclude out-of-scope regions.
2. **Disposal.** Per site collect 25 verified events, including ten throws, five drops and ten placements followed by departure. Add 60 hard-negative episodes per site, ten each for carrying, permitted disposal, collection, pickup/retrieval, passing existing waste and ordinary hand movements. Include bottles, wrappers and bags, at least a third of events at dusk/night and a third with objects smaller than 32×32 at 640 input. Keep 10 s before and at least 20 s after. Label uncertain visibility and authorized or unknown context explicitly. Record release and landing intervals, end of persistence, retrieval or departure and local person/object links only when visible. Draw tight boxes at 5 Hz near release and 1 Hz through persistence. Mark blur, invisibility and ambiguous association. Export YOLO boxes separately from event JSONL.
3. **Entry.** Per site collect 25 visits and 25 hard negatives. Cover approaches and turnarounds, people already inside, exits, quick re-entry, groups and partial occlusion. Record accurate floor polygons before reviewing model output. Label visible foot points, continuous local track references, entry and exit times, occlusion and uncertainty at 5 Hz or better. Record both physical crossing and policy-eligible dwell. Never assign personal identity.
4. **Parking.** Per site collect 25 stays spanning arrival, stationary dwell and departure, plus 40 negatives split evenly between flowing traffic, long signal or queue waits, short drop-offs and legal stops outside the region. Include motorcycles, cars, vans, buses, trucks and unusual vehicles. Capture at least 120 s and a complete signal cycle where relevant. Annotate stop line, travel lane, legal and restricted regions, wheel contact or footprint, movement, stop and departure times, local track and occlusion. Match on continuous tracks or separated footprints to prevent a stationary duplicate from consuming a neighboring car. Keep the five-second minimum and record uncertainty about the actual parking restriction.
5. **Audit and measure.** Independently double-label every final clip and a random 20% of training footage. Resolve disagreements over class, zone, actor or timing greater than 0.5 s with an adjudicator. Retain unknown intervals outside the negative denominator. Add five continuous, fully reviewed negative hours per final site per task, giving 30 negative hours and 150 positive events per task. Include peak and off-peak traffic, rain, low light and camera movement. Freeze model hashes, time tolerances, matching and allowed zones before a single final pass. Report by site and subtype with cluster uncertainty, missed-frame rates, latency, duplicate rates and playable evidence. Record operator permissions and retention dates alongside manifests.

**Deployment remains NO-GO.** Precision ≥90%, recall ≥85% and F1 ≥87% were reached only as entry point estimates on the small paired pilot, by both arms. The lower confidence bounds do not support deployment. Disposal false alarms, missed abandonment and parking repeats are unresolved. Negative exposure is too short to assess the 0.5 per negative-hour objective. Keep shadow defaults, human review and all existing exclusions. Evaluate the next independently labeled cohort and sustained live processing on the intended hardware before any change to the operating default.



