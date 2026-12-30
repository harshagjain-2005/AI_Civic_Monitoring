# CivicGuard simultaneous AI monitoring

## Recommendation

Keep **two active AI slots** on the RTX 2050 Laptop GPU (4 GiB). Five fresh Chrome sessions with two analyzed files and four previews produced ten verified first-pass events and ten available evidence packages. Each session produced one Sidewalk throw and one Kerb placement. All 2,550 first-pass frames arrived in order. This measures repeatability on familiar Academic Demo footage. It does not estimate accuracy on new scenes or establish real-time performance on live CCTV.

### Start and operate

From PowerShell, close any older CivicGuard instance with Ctrl+C and run

```powershell
Set-Location -LiteralPath 'D:\AI_Civic_Monitoring'
& .\.venv-garbage-gpu\Scripts\python.exe .\start_garbage_demo.py
```

1. Keep the laptop on mains power. Verify the console shows Academic Demo, YOLO26n, 960 px and device 0. Open <http://127.0.0.1:5000/> and sign in with your existing administrator account.
2. Open **Overview**, select the six-tile wall and use the camera selectors for **Garbage Throwing 1 – Sidewalk toss** and **Garbage Throwing 2 – Bags left at the kerb**. Other tiles may remain in preview. Free any occupied slots using their AI buttons.
3. For a fresh record after a previous rehearsal, use **Manage cameras → Stop** on each file. In **Evidence Dossier**, select each source in turn and use **New analysis session** before restarting. This optional administrator action keeps historical evidence. Simply toggling AI or restarting the server can reuse the file's existing duplicate-prevention key.
4. Return to **Overview**. Click **AI** once on each of the two garbage tiles. Both should change from queued to **AI ACTIVE** after model startup. The sidebar should show **2 / 2**. Leave the wall visible. Changing focus alone does not allocate a second slot.
5. A preview promotion starts file processing at the beginning. Let both actions finish. Check the red tile alert, **Violations** demo history and **Evidence Dossier**. File loops can replay the overlay without republishing an incident in the same analysis session.
6. Click **AI** again to release a slot, or use the existing swap dialog. For the original monitoring profile stop the demo process, then run the following in a fresh PowerShell window.

```powershell
Set-Location -LiteralPath 'D:\AI_Civic_Monitoring'
& .\.venv-garbage-gpu\Scripts\python.exe .\dashboard_pro.py
```

## Diagnosis and changes

* The slot manager admitted both cameras. The old paired runs showed 3.10/3.06 and 2.59/2.55 completed calls per second. Each camera had its own model instances, frame lock and trackers. Both rates were similar, yet neither run verified a first-pass incident. The loss was already present in worker traces upstream of the UI.
* A file producer waited for the first cold frame only. Subsequent decoded frames overwrote a one-item mailbox when inference or evidence work fell behind. In the instrumented baseline Sidewalk lost 217 frames and Kerb lost 88. Of those, 217 and 87 were recorded overwrites. One Kerb frame never completed before the pass boundary. Promoting a running preview could also start observation partway through the action.
* Acknowledging each analyzed file frame before reading another restored both events with the original independent models. The reader waits outside locks, checks stop and worker state every 50 ms and can never accumulate a file backlog. Live and webcam readers still favor a fresh frame and may drop older pending frames. Preview timing, video controls and detection settings are unchanged. Files can advance slower than real time when inference is busy.
* Each camera runs a single synchronous detector request at a time. A FIFO scheduler shares raw CUDA inference across registered slots. The oldest request waits up to 12 ms for a second compatible image if another slot exists. Equal shapes, types, detector and options are required. Incompatible work runs singly in arrival order. A slot handling evidence cannot hold the GPU queue. One actor/waste pair serves these slots, separate from the direct source models. CPU, OpenVINO, legacy and disabled configurations retain the previous isolated factory.
* Each worker receives its own result and runs the installed Ultralytics ByteTrack callbacks with its own predictor state. Waste tracking, temporal state, capture clock, zone projection, overlay and incident session stay camera-local. Checkpoint size defaults are restored for subsequent requests after an override. Model weights, thresholds, association rules, human review, slot limit and detection algorithms stay unchanged.
* Evidence validation decoded the stored JPEG sequence holding the disposal service lock. Another camera's routine health update could wait for that transaction. Health now has a separate lock, with publication, policy checks and database writes still serialized as before. During the Kerb confirmation call, Sidewalk completed 4–13 additional inferences in each of the five wall trials. The publishing camera itself can still pause. A file loop clears temporal state while retaining recent worker health.
* OpenCV reported 12 decoder threads per file by default. Registered files now request one FFmpeg decoder thread each, with fallback to the normal backend. Torch and OpenCV compute threads were already one each. This caps CPU competition on the six-tile wall. Different system power conditions prevent isolating the decoder change's contribution.
* Mode changes avoid joining workers under the telemetry lock. A stopped worker that exceeds the join timeout retains its old context and cannot write into a replacement. Wall preview start and cleanup recheck the current slot state. No changes were made to the frontend, stored polygons, model files or historical evidence.

## Five dashboard trials

Chrome used an authenticated local dashboard on a random loopback port. Each process had a new file-only registry, a copy of the saved zones, temporary admin, independent databases and evidence directory. Both AI buttons were clicked on the actual wall. The dashboard refused a third slot in every trial. The shorter clip kept looping until the longer first pass finished. Event generation IDs and the first media-clock rewind separate first-pass results from replays.

| Run | Sidewalk FPS | Kerb FPS | Total FPS | CPU % | GPU % | Peak MiB | Verified / available |
|---|---:|---:|---:|---:|---:|---:|---:|
| wall2 | 11.26 | 9.00 | 20.26 | 37.8 | 36.6 | 397 | 2 / 2 |
| wall3 | 10.80 | 8.31 | 19.11 | 31.7 | 30.8 | 397 | 2 / 2 |
| wall4 | 10.42 | 8.74 | 19.16 | 35.0 | 31.1 | 403 | 2 / 2 |
| wall5 | 10.84 | 8.74 | 19.58 | 32.0 | 29.8 | 397 | 2 / 2 |
| wall6 | 10.92 | 8.90 | 19.82 | 30.6 | 28.9 | 397 | 2 / 2 |

| Metric | Sidewalk | Kerb |
|---|---:|---:|
| Frames analyzed per first pass | 342 / 342 | 168 / 168 |
| Median FPS | 10.84 | 8.74 |
| Median p95 completion gap, ms | 134.98 | 167.43 |
| Worst completion gap across runs, ms | 2364.53 | 1396.58 |
| Maximum gap on video clock, ms | 33.33 | 83.33 |
| Median p95 processing latency, ms | 120.67 | 125.24 |
| Adjacent frames sharing an actor ID per pass | 279 / 341 | 123 / 167 |
| Adjacent frames sharing a waste ID per pass | 294 / 341 | 167 / 167 |
| First-pass alert frames | 45 | 37 |

All ten clips played to the end in Chrome at 1920 × 1080. The evidence checks validated hashes, JPEG dimensions, differing original and annotated images, all clip frames, source IDs, action, session and publication. Each incident has six assets including before, onset and after images. No manual decisions were recorded. The legacy raw incident review column can show `unknown` for AI publications. The actual metadata records `ai_demo` and the authenticated API returns `ai_detected` in demo scope.

Worker alerts and API publications were checked throughout. In wall4–wall6, the test also checked the red alert pixels on both browser tiles. Earlier captures could precede the snapshot refresh. [Sidewalk alert](../outputs/ai_concurrency/wall6/slots-cam_demo_garbage_throwing_01-alert.png), [Kerb alert](../outputs/ai_concurrency/wall6/slots-cam_demo_garbage_throwing_02-alert.png) and [Dossier](../outputs/ai_concurrency/wall6/slots-dossier.png) are local test artifacts.

## Profiling and controls

All runs used the local CUDA virtual environment with PyTorch 2.14.1+cu126 and Ultralytics 8.4.177. The comparison below uses the actual registered workers without Chrome or previews. Measurements varied substantially with power and background load. The first baseline used battery power with GPU clocks sometimes down to 210 MHz. A second series on mains power tested the scheduling tradeoff under comparable conditions.

| Run | Sidewalk / Kerb FPS | Total | Skips S / K | CPU % | GPU % | Peak MiB | First-pass events / available packages |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original one, before1 | 3.65 / – | 3.65 | 183 / – | 34.8 | 24.1 | 319 | 1 / 1 |
| Original two, baseline2 | 3.10 / 3.06 | 6.16 | 217 / 88 | 44.5 | 29.0 | 427 | 0 / 0 |
| Acknowledgments only, bounded | 2.88 / 2.78 | 5.66 | 0 / 0 | 36.9 | 27.5 | 429 | 2 / 2 |
| Add CUDA batching, batched | 3.08 / 3.10 | 6.18 | 0 / 0 | 35.8 | 24.7 | 397 | 2 / 2 |
| Add separate health lock, paired1 | 2.96 / 2.91 | 5.87 | 0 / 0 | 35.2 | 22.9 | 397 | 2 / 2 |
| Mains reference one, ref1 | 13.77 / – | 13.77 | 11 / – | 23.3 | 28.1 | 319 | 1 / 1 |
| Mains final one, ac1 | 14.09 / – | 14.09 | 0 / – | 20.3 | 28.7 | 319 | 1 / 1 |
| Mains reference two, ref2 | 15.45 / 8.98 | 24.43 | 13 / 2 | 30.0 | 34.9 | 427 | 2 / 2 |
| Mains final two, ac2 | 11.80 / 9.08 | 20.88 | 0 / 0 | 21.6 | 32.9 | 397 | 2 / 2 |

The reference option reinstates latest-only file admission after the first frame and independent model pairs inside an isolated test process. Both mains arms use the same one-thread file decoders and lifecycle fixes. These are controlled scheduling comparisons. Only before1, before2 and baseline2 were collected on the original application. The earlier before2 run lost NVML sampling during GPU wake-up, so baseline2 repeated it with retry handling. The initial wall1 browser test stopped on a failed HTTP progress read at 96 frames per camera. Its partial trace is excluded. Subsequent runs retry that read. Additional solo and paired2 checks also completed with no skipped frames.

| Run and camera | Wall gap p95 / max ms | Latency p95 ms | Max media gap ms | Actor / waste ID links |
|---|---:|---:|---:|---:|
| before1 S | 644.76 / 2315.55 | 640.32 | 666.67 | 126 / 131 |
| baseline2 S | 433.86 / 547.72 | 431.96 | 166.67 | 98 / 102 |
| baseline2 K | 409.51 / 548.08 | 408.23 | 250.00 | 51 / 79 |
| ref1 S | 91.93 / 796.98 | 63.39 | 400.00 | 268 / 283 |
| ac1 S | 87.88 / 904.70 | 59.61 | 33.33 | 279 / 294 |
| ref2 S | 96.73 / 835.41 | 79.70 | 400.00 | 266 / 281 |
| ac2 S | 115.34 / 741.45 | 105.36 | 33.33 | 279 / 294 |
| ref2 K | 145.75 / 394.29 | 99.02 | 250.00 | 121 / 165 |
| ac2 K | 157.26 / 431.97 | 110.25 | 83.33 | 123 / 167 |

The original policy can detect both actions under lighter load. Its faster mains aggregate rate favored Sidewalk and left gaps in the analyzed video. The chosen policy trades some throughput and p95 wall latency for complete file coverage, more even service and lower memory use. On the two 1080p inputs, 12 rotated warm detector-only measurements per strategy gave median / p95 pair times of 88.25 / 134.82 ms serial, 84.61 / 119.04 ms independent and 74.49 / 95.65 ms batched. These exclude tracking, scene and evidence work. The 12 ms coalescing window is a bounded tuning choice, not a guaranteed optimum.

### Reading the measurements

* FPS counts completed application inference calls over the common interval from the later first completion through the earlier last completion. Gap and latency percentiles use each full first pass, separating cold startup. Latency includes scheduling, both detectors, tracking, verification and synchronous evidence work. Detector-level timings and startup are in the [JSON report](../evaluation/ai_slot_concurrency_results.json).
* Skips use the source frame count less distinct processed frame indices. Overwrites count replacements in the mailbox. ID links count adjacent processed observations sharing at least one tracked ID of that type. Empty scenes also break links. These are continuity diagnostics, not ground truth identity scores.
* CPU is system-wide. Process CPU is normalized across logical processors. GPU utilization and device memory use NVML samples approximately every 350 ms. Busy averages use the overlap, peak sampled device memory uses the whole run, and PyTorch also reported 168 MiB peak reserved in paired dashboard trials. Sampled memory can miss very brief spikes.
* File queues and the coalescing wait are bounded. OS scheduling, cold model startup, disk work and driver stalls have no hard wall-time guarantee. In wall3 the worst Sidewalk gap was 2.36 s during evidence publication, enough to briefly cross the existing two-second health timeout. Consecutive source frames were still analyzed. No independent live-stream reliability or higher-slot capacity is claimed.

## Mixed coverage and regression

Two additional authenticated Chrome sessions used the original profile with garbage in shadow mode, keeping the existing human review workflow. Both exercised garbage with trespassing, trespassing with no-parking, and garbage with no-parking, four previews, third-slot refusal, two swaps and deactivation. The first used the first clip of each category for short continuity checks. The second used the other three clips and required each paired camera to advance by at least one full clip's frame count. Both passed. The longer test recorded the following cumulative worker counts, which include work in preceding combinations.

| Active combination | Successful calls at check | Recent AI FPS |
|---|---:|---:|
| Kerb and corridor | 168 / 186 | 8.97 / 9.51 |
| Corridor and junction | 486 / 287 | 9.89 / 9.26 |
| Kerb and junction | 424 / 579 | 9.07 / 10.08 |

The corridor event stayed pending review. Its package was marked partial for short pre-roll. The incident started 3.2 seconds into the recording, less than the configured four seconds of pre-roll. Its 43-frame H.264 evidence clip starts at zero with 0.2 s sample gaps. No parking incident was recorded in that run. Mixed coverage tests establish concurrent service, not category accuracy. No mixed-profile outcome was forced.

All **142 discovered unit tests** passed. The added tests cover routing and batching, unequal input geometry and settings, batch failure, slow peers, preview promotion, late worker isolation, checkpoint defaults and loop health. Every sandbox's zone file matched the original SHA-256. The demo checkpoint hash matched the existing pinned digest. The five browser databases had ten distinct temporal generations and ten distinct incident IDs. The deterministic per-file receipt keys intentionally repeat across empty databases.

### Changed files

* `backend/camera_manager.py`, `backend/video_source.py` handle admission, lifecycle, worker isolation and registered file decoder budgets.
* `backend/slot_inference.py`, `backend/dashboard.py` implement and select CUDA scheduling.
* `garbage_monitoring/pipeline.py`, `garbage_monitoring/web.py` separate health synchronization from evidence publication.
* `tests/test_slot_concurrency.py` adds regression coverage.
* `evaluation/ai_slots.py`, `evaluation/ai_slot_detectors.py`, `evaluation/ai_slot_browser.cjs`, `evaluation/evidence_browser.py`, `evaluation/evidence_browser.cjs` and `evaluation/ai_slot_report.py` provide measurement, browser validation and reporting.
* `evaluation/ai_slot_concurrency_results.json` and this document contain the results.

### Repeat the tests

Run sequentially from the project root with the GPU environment, Chrome, Node and FFmpeg installed. Use fresh output names. The harness copies only local file-camera settings and writes in `outputs/ai_concurrency`. Test logins and cookies stay in disposable local profiles. For the original captured runs, regenerate the report with the last command below. Historical baseline traces require the original pre-change code to reproduce exactly.

```powershell
$python = '.\.venv-garbage-gpu\Scripts\python.exe'
& $python -B -m unittest discover -s tests -t . -p 'test_*.py'
& $python -B -m evaluation.ai_slot_detectors repeatMicro
& $python -B -m evaluation.ai_slots repeatRef --reference
& $python -B -m evaluation.ai_slots repeatSolo --slots 1
& $python -B -m evaluation.ai_slots repeatPair
1..5 | ForEach-Object {
    & $python -B -m evaluation.evidence_browser "outputs/ai_concurrency/repeatWall$_" slots
}
& $python -B -m evaluation.evidence_browser outputs/ai_concurrency/repeatMixed mixed --full
& $python -B -m evaluation.ai_slot_report before1 before2 baseline2 bounded batched paired1 paired2 solo wall1 wall2 wall3 wall4 wall5 wall6 ref1 ref2 ac1 ac2
```



