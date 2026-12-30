# CivicGuard · MIVIA-IWDD-500 development audit

26 December 2026 · **No-go for operational deployment.** No training, production policy changes, camera connections, dashboard changes or test inference in this phase. The original profile remains in shadow mode. Replay simulates review in isolated storage. An alert warrants human review and cannot establish illegality.

## Starting point and recovery

The [previous trial](TRIAL.md) gave the original, tracking and TACO profiles zero hits on five validation positives. Hybrid found one of five. Original and hybrid missed all three positives in the old five-clip holdout. The demo had occlusion, poor actor visibility and unreliable waste proposals. The old holdout included a distant rural event, limited post-event context and clutter near a vehicle. Those clips are excluded from fresh test use.

A source-only Git snapshot of the existing working implementation is stored in `outputs/iwdd_phase/before-iwdd.bundle`, commit `541f5d46ffb6eb66b8800137e7fc346f4ad6be43`. The parent project already tracked large binaries. An isolated repository captured 98 allowlisted implementation and UI files including uncommitted work, excluding footage, closed data, secrets and models. Bundle verification and a separate restore with byte comparison passed. Its SHA-256 is `705decff36edb2bb9dde7be29641ede8075d13618fae15cd1f8ba0759bce32e5`. This is a local recovery point. Keep it private. Restore to a new directory with

```powershell
git clone -c core.autocrlf=false outputs/iwdd_phase/before-iwdd.bundle outputs/restored-source
```

## Access, rights and labels

The [publisher repository](https://github.com/MiviaLab/IllegalWasteDumping/tree/f07cce9f43839482425cb6668e6580f1efb616db) links to a [400-clip training set](https://drive.google.com/drive/folders/1DgXQnvK3keGP9BKB-cqpixnKaNLl2746?usp=sharing) and [100-clip public test set](https://drive.google.com/drive/folders/1OnA3rHn5uKAMEuHsQc11oxueTT-TQQwJ?usp=sharing). Both were publicly readable without signing in or requesting team access. The [raw README](https://raw.githubusercontent.com/MiviaLab/IllegalWasteDumping/f07cce9f43839482425cb6668e6580f1efb616db/README.md) has a pending license note. The authors explicitly present a public benchmark. A general license for training, redistribution, derived weights or commercial use could not be verified. [Competition participant instructions](https://mivia.unisa.it/iwddcontest2026/) are separate. Limit this copy to local benchmark work. Obtain written terms from the authors, e.g. agreco@unisa.it, for proposed additional uses.

Local root is `datasets/MIVIA-IWDD-500`. Original files remain unchanged in `train/videos`, `train/labels`, `test/videos` and `test/labels`. Each MP4 has a matching JSON stem. The official label is the string "true" or "false". The timestamp is the first visible action in seconds or −1 for normal activity. Metadata gives video ID, duration, FPS, resolution, static/dynamic/normal, lighting and day/night. There are no item boxes, actor IDs, camera IDs, end times, zones or exhaustive release annotations. Preserve uncertain intervals. A negative can include real waste or legitimate collection.

## Integrity and partitions

All 500 unique videos and 500 JSON files downloaded. All 308,654 frames decoded with FFmpeg. Video size totals 2,215,376,991 bytes over 11,540.697 seconds (3.21 hours), 6–60 FPS and 2.90–109.52 seconds per clip. Official train has 100 static, 100 dynamic and 200 normal clips. Test has 25, 25 and 50 respectively. Each split is 10% night. Local SHA-256 hashes protect against subsequent changes. No upstream checksum list was established.

`official.json` stores the Drive file IDs. `audit/` has per-file hashes, media details, flags and reduced frame samples. Strict validation flags **31** files (24 train, 7 test). Overlapping flags include 30 nominal vs measured FPS differences over 0.015 FPS, three duration differences over a frame or 15 ms, one timing irregularity and one invalid onset. For example, vid0185 marks 12 s in 11.846 s of video, vid0019 reports 25 FPS versus 16.67 measured, and vid0351 has variable timing. Rounding can trigger conservative flags. All flagged pairs are quarantined pending review. No label was silently repaired.

| Local manifest | Official source | Clips | Static | Dynamic | Normal | Night | Estimated groups | Seconds |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| train | train | 316 | 75 | 78 | 163 | 29 | 129 | 7534.350 |
| validation | train | 60 | 15 | 15 | 30 | 6 | 38 | 1471.516 |
| test | public test | 16 | 5 | 1 | 10 | 1 | 16 | 328.753 |
| quarantine | 24 train + 84 test | 108 | 30 | 31 | 47 | 14 | 62 | 2206.078 |

Use `splits/*.jsonl` exclusively for partition selection. Quarantine groups may overlap usable groups. No official test clip enters development. Public test exclusions overlap. There are 53 previously exposed IDs including prior label scouting, 68 in previously exposed groups, 67 grouped with official training views and seven audit flags. Only 16 pass all checks. Those 16 are reserved for future evaluation. Automated integrity checks, scene fingerprints and aggregate counts included test files. No new test pixels were reviewed by a person and no new test predictions were made. A test with one dynamic positive cannot validate deployment. Even a future evaluation of this subset would differ from the official 100-clip benchmark.

Grouping uses transitive links from cropped background intensity and high-frequency correlations, SIFT feature matches with affine verification and conservative manual merges from training contact sheets and previously known overlaps. The training set includes multiple views of the same parking area, alley, van and dumping sites. Conservative merges can group unrelated views. Group sampling with seed 20261226 targets 60 validation clips, subtype balance, night coverage, duration and short-clip prevalence without using outputs. Validation excludes prior replay groups and groups linked to exposed test IDs. The [lock](iwdd_lock.json) records the group assignments and hashes of the manifests generated before scoring. All active groups and video hashes are disjoint. An additional five-frame comparison including horizontal flips found no cross-partition match at correlation ≥0.85 (maximum 0.812). Crops, lighting or large viewpoint changes can still hide matches without authoritative site IDs.

## Evaluation protocol

Replay runs `dashboard_pro.process_frame` through the existing `replay.py` harness, using clean full videos, independent streams and full-frame monitored zones. The garbage profiles run sequentially, with identical sampling at stride max(1, round(measured FPS / 5)). This varies by source and can miss brief throws. The largest retained validation PTS drift was under 1 ms. Evidence verification decodes every stored JPEG and checks pending status and at least three frames. Review media is in temporary isolated storage and is discarded on exit. Diagnostic traces stay local. Timing includes instrumentation, decode and processing in the replay loop, excluding model construction per clip. GPU memory is sampled device usage. These measurements do not establish live throughput.

The existing `iwdd.summarize` rule permits one hit per labeled positive for a same-stream predicted release within ±2 s of onset. Additional predictions count as false positives. A late-only clip scores one false positive plus one miss. This differs from the [contest scoring protocol](https://mivia.unisa.it/iwddcontest2026/). Each positive remains in the denominator even when a complete review is impossible. Negative exposure is 786.303 s (0.2184 h), including sanitation trucks, existing piles, vehicles and pedestrian activity. Zero negative alerts would still allow a one-sided 95% Poisson upper bound of about 13.7 per hour. The clips are clustered and short, so even that model is only illustrative.

## Development results

The [machine-readable summary](iwdd_results.json) records configuration, hashes, observations, diagnostics and events. Local profile outputs include per-clip details. No production data was scored.

| Profile | TP / FP / FN | Precision | Recall | F1 | FPS | Frame p50 / p95 ms | Peak RSS / GPU MiB | Evidence decoded |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 0 / 0 / 30 | undefined | 0% | 0% | 13.89 | 43.70 / 116.63 | 1904.1 / 546 | no alerts |
| Hybrid | 2 / 1 / 28 | 66.67% | 6.67% | 12.12% | 14.44 | 44.37 / 80.04 | 1908.7 / 586 | 3/3 |

Both runs processed exactly the same 7,596 sample times and produced identical raw waste boxes, classes and scores before ID assignment. Original had no alerts, so precision, evidence yield and onset latency are undefined. Both had zero negative-clip alerts and zero duplicates. The original profile had 11 positives with repeated in-window track support, one carrying state and no releases. Hybrid raised support to 13 without recovering a tracked release. Regression tests ran alongside part of the original replay, so the speed difference is descriptive only.

Hybrid had 2/15 static hits, 0/15 dynamic and 0/5 night positives. Both onsets matched within 0.4 s, on vid0292 (appliance) and vid0381 (bag). The onset-to-review p50/p95 was 7.58/7.96 s on two hits. No duplicates. No negative-clip alerts over 786.305 s of replay (0/h observed). The three pending evidence sequences decoded during replay. This check does not cover browser playback. No live dashboard or production review was opened.

### Where events were lost

- **Default event validation is the largest hard constraint on these trimmed clips.** Even an oracle release within ±2 s must occur after warm-up with enough recorded post-roll. With 10 s of each, only 35 of 183 clean official-training positives could fit and just 6 of 30 development positives. Hybrid's 2 s warm-up and 7 s post window admit 95/183 and 16/30. These are optimistic upper bounds, ignoring sampling gaps, settlement, retrieval and resets. This constraint need not apply the same way on continuous CCTV. Replaying clips with artificial padding would bias the results.
- **Waste localization is the clearest learned-model bottleneck where timing allows a review.** [WasteDetector.detect/associate](../../garbage_monitoring/vision.py) supplies all post-NMS proposals at ≥0.10, including untracked boxes. I inspected 29 visible target regions in 14 positives, drawn at 320 × 180 on sampled frames. At a lenient class-independent IoU ≥0.30, hybrid had a proposal on 1/29 frames (1/20 in clips with sufficient time). Even at 0.10 IoU just 3/29 overlapped. The one ≥0.30 box in vid0292 covered much of the pile and was labeled plastic bottle. There were no matches on the 14 dynamic samples. The 29 approximate, correlated regions are diagnostic, not a random sample, exhaustive labels or object mAP. The eight-class detector lacks dedicated filled-bag and bulky-waste classes. In vid0107 a bottle box at 5 s almost covered the car. The blue item was near the road edge.
- **Tracking and association are downstream problems.** In ±2 s windows on hybrid, 26/30 positives contained some raw waste proposal, 22 had a high-score proposal and 13 had a high-score track with at least three observations of the same ID and class spanning ≥0.4 s. Only two reached carrying in-window. Zero entered a release state in any positive trace. Among 16 timing-compatible positives, six had that much track support and none reached carrying. Only 19/30 had a tracked person in-window. Vehicle actions and occlusion complicate person-dependent rules. [Reasoner._observe](../../garbage_monitoring/temporal.py) also requires proximity, motion and consistent ownership. The traces show inadequate target inputs before association. They cannot measure ID switches or separately establish ByteTrack quality without linked reference tracks. There is no trained temporal action classifier to evaluate.
- **Hybrid catches a few persistent static changes.** Both hits came via [Deposits.propose/step](../../garbage_monitoring/deposits.py), without a tracked-waste release. In the 30 positive videos 242 proposals were considered over entire clips. Size rejected 126, contrast 74, unique nearby person 17, clearance 8, inward direction 7, edges 4, motion 1 and 5 passed. Counts are first rejections of regions, often background, not counts of lost ground-truth events. On vid0058 a small bag by a stair had no usable track. The only motion proposal failed contrast. In vid0181 cabinet unloading produced size and contrast rejections. In vid0484 the accepted region was near the vehicle rather than the actual bag landing. It lost support or was occupied from 10.0 s and was removed at 10.8 s. On vid0195 motion at 1.001 s was a passing car revealing road. [Stream.observe](../../garbage_monitoring/pipeline.py) vetoed it during warm-up. The 9 s labeled event had insufficient remaining time.
- **False alarm accounting.** The sole unmatched hybrid alert was vid0246, onset 4 s, estimated release 23.6 s, review 31.2 s. Visual inspection shows repeated unloading beside a van. A later dark item triggers the region. The public label describes only the first onset, so this is a temporal false positive plus a miss, not evidence of a spurious review on normal footage. On normal footage 25/30 clips produced motion proposals and none passed. In vid0291 and vid0324 vehicle-sized bottle boxes reached carrying but lost actor or item support. Removing those checks would risk false alarms.
- **Decision.** Preserve current defaults. The time windows cap clip recall. Improve pre-event context and target coverage first, then test tracking and temporal validation with reviewed ground truth. This evaluation cannot establish a single universal cause on live CCTV.

## Recommended data and training work

1. Verify training, derived artifact and intended deployment rights with the data and checkpoint owners. The MIVIA set alone provides weak onsets. The 29 diagnostic regions in [iwdd_probes.json](iwdd_probes.json) are deliberately incomplete, development-only marks. Never use them as training boxes. No training ran here.
2. Prioritize a detector pilot on **authorized CCTV** from the training groups. Annotate each visible bag, appliance, carton and bulky item before, during and after release. Link temporary tracks, mark occlusion, multiple releases, departure, retrieval and allowed zones. Review disagreements independently. Sample both successful and difficult cases, preserving native scale and night scenes. Label all relevant objects on selected frames. A negative action can still contain objects, so never convert a normal clip into empty detector labels automatically.
3. [WasteInsight v1](https://data.mendeley.com/datasets/p8n7nbxyw3/1) offers 447 residential bag images with boxes under CC BY 4.0. [pLitterStreet v1](https://zenodo.org/records/8288500) provides street litter images with COCO annotations under CC BY 4.0. Retain attribution and provenance and review privacy and class mappings before mixing sources. These are possible object pretraining supplements. Neither provides event ground truth. [Stipra](https://huggingface.co/datasets/TeknTrash/Stipra) describes 1,273 household disposal videos but lists OSL-3.0 with a broad free-use statement. Resolve terms and consent before considering legitimate bin disposal negatives. No supplementary footage was downloaded.
4. Split the 316 training clips further by camera group for internal pilot tuning. Keep these 60 development clips for the next controlled comparison and seal the 16 test clips. Keep all frames, crops and augmentations of a scene together. Never use unreviewed MIVIA timestamps as dense action segments. On the existing 4 GiB GPU, start with the existing small detector, batch 2 at 640 px, early stopping and explicit bag/bulky classes. Re-evaluate target recall by object size, actor coverage and ID continuity on reviewed tracks before calibrating event gates. Compare only on identical development footage. Treat a lightweight temporal verifier as a later experiment after collecting dense action intervals.
5. Collect long, authorized, continuous feeds with sufficient pre/post context and many new cameras. Include collection, legitimate disposal, carrying, retrieval, parking, night traffic and multiple actors. At least six negative hours with zero false alarms would be needed just to put the simple one-sided 95% Poisson bound below 0.5/h. Require much broader coverage and fresh dynamic positives before deployment. Obtain additional untouched sites before claiming generalization.

## Reproduction from project root

Python 3.13.5, FFmpeg/ffprobe 9.0.2, OpenCV 5.0.0.93, NumPy 2.5.4, requests 2.34.2, lap 0.5.14. GPU replay used an NVIDIA RTX 2050, Torch 2.14.1+cu126, torchvision 0.29.1+cu126, Ultralytics 8.4.177, psutil 7.2.2 and nvidia-ml-py 13.620.70. The waste and COCO SHA-256 values match [the earlier report](TRIAL.md). Configuration file SHA-256 is `be72a572c88f1a6c01ca2fbf34d0a7cc39a45a8d24ff0c6504f0a95bd4038e4a`. No new models were loaded from remote sources.

```powershell
$py = '.\.venv\Scripts\python.exe'
$gpu = '.\.venv-garbage-gpu\Scripts\python.exe'
# Only for acquiring missing public files. Local files already exist.
& $py -B -m evaluation.garbage.iwdd_download --split train --jobs 6
& $py -B -m evaluation.garbage.iwdd_download --split test --jobs 5
# Full validation. Omit --refresh to reuse matching SHA-256 checks.
& $py -B -m evaluation.garbage.iwdd_validate --jobs 4 --refresh
# Exit 1 is expected for the known 31 flags. Check for zero missing files.
# Optional fresh grouping and training contact sheets
& $py -B -m evaluation.garbage.iwdd_scenes
# Rebuild using frozen groups. Omit --locked to verify fresh grouping.
& $py -B -m evaluation.garbage.iwdd_split --locked
& $py -B -m evaluation.garbage.iwdd_audit
& $py -B -m unittest discover -s tests/garbage_monitoring
& $py -B test_pipeline.py
# Always use a new output directory for each replay.
$run = 'outputs/iwdd_recheck'
foreach ($profile in 'hybrid','original') {
    & $gpu -B -m evaluation.garbage.iwdd_dev "$run/$profile" --profile $profile --device 0
    & $py -B -m evaluation.garbage.iwdd_diagnose "$run/$profile"
}
& $py -B -m evaluation.garbage.iwdd_candidates "$run/hybrid"
```

The garbage-monitoring suite passed 60 tests, including the local corpus test. The isolated legacy pipeline harness passed 102 checks. The strict validator returned 1 for the documented 31 quarantined pairs. The frozen split and duplicate audit passed.

The original outputs are under `outputs/iwdd_phase`. See each profile's config, per-clip JSON, local traces, summary, diagnostic and cases files, plus hybrid candidates. The source snapshot predates these evaluation tools. The app, production storage and camera registry were left alone.

Only after rights and **fully reviewed YOLO frame labels** are available, use the [existing trainer](../../training/train_waste.py). Its input is a separate JSON object with a frames array. Each frame needs a train or val split, scene, source, image and label paths relative to the manifest, image SHA-256, a documented permission, and true values for training_allowed and reviewed. Use internal training groups only. This example uses a fresh output directory.

```powershell
& $gpu -B -m training.train_waste datasets/authorized_boxes/manifest.json outputs/iwdd_pilot --device 0 --train
```
