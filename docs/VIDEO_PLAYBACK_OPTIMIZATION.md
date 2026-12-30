# CivicGuard demo playback

## What the operator sees

Start the same Academic Demo server from PowerShell. Restart any already running instance and reload the dashboard so the server and scripts match.

```powershell
Set-Location -LiteralPath 'D:\AI_Civic_Monitoring'
& .\.venv-garbage-gpu\Scripts\python.exe .\start_garbage_demo.py
```

Open <http://127.0.0.1:5000/>. On Overview select the six registered demonstration recordings. Enable the two existing AI slots on the desired tiles. For the presentation use Sidewalk and Kerb.

* **Preview** plays from the recording's own clock at 1×. The source FPS is the nominal frame rate. AI FPS measures completed inference work separately.
* **Preview · Analyzing** shows progress through a complete analysis pass. The unannotated image continues while the GPU processes every frame. The application can create evidence during this interval. A verified incident can therefore appear in history before the corresponding replay banner.
* **AI replay next loop** means the complete frame-indexed overlay track has arrived. The browser starts applying it at a loop boundary. **AI replay · 1×** shows results from that completed pass of the same recording and zone revision. The AI workers continue independently. Repeating the overlay does not submit events or create evidence. For a presentation, allow both tiles to reach replay before discussing the boxes.
* The label refers to the selected source's playback. The camera status and availability badges still describe current worker health. A replay is a historical rendering of the file, not a live inference result.
* Original-resolution media is used in expanded view and Live View. Each player has its own clock. Opening a different view can start a new playback loop. This does not reset the AI worker.

## Diagnosis

The original file reader intentionally waited for the AI worker before reading another frame. The same path drove the wall and MJPEG views. It also imposed a file FPS cap and encoded full and thumbnail JPEGs even if nobody needed them. A preview reached its throttle after decoding a frame, causing some decoded previews to be discarded. Wall polling admitted up to three concurrent snapshots every 180 ms across six tiles. This left both the source clock and the number of distinct browser updates dependent on server work. Fast clips suffered most.

The original six-tile test showed 1.87–2.75 visible updates per second. Sidewalk and Kerb inference completed 9.93 and 8.82 calls/s. Median raw frame acquisition took 7.26 and 8.72 ms, with 7.93 and 6.80 ms in worker JPEG encoding. Delivery to the browser's next animation tick took a median 74 and 97 ms from the end of the corresponding read. The wall could not show continuous motion even when a worker was ahead of the next snapshot request.

## Implementation

1. The existing registered file worker retains the full-resolution decode, file timestamps, per-frame acknowledgment, inference scheduler, independent ByteTrack states, temporal rules and evidence calls. It now renders and encodes fallback JPEGs on demand for supported recordings. The ordinary browser wall does not request a JPEG per display update.
2. Authenticated camera-specific MP4 range requests let the browser control playback. The server accepts the active camera's registered demo path and current playback token. The native path is restricted to short MP4 recordings inside the demo directory. Raw live feeds, arbitrary files and non-demo cameras retain their existing paths.
3. A per-camera cache records presentation metadata only. It excludes pixels and the actor matching patch. Publishing requires a complete consecutive sequence with matching media timestamps. The ceiling is 1,800 frames, 60 seconds and 8 MiB of serialized overlay data per slot. Activation and revision changes invalidate old data. If the source file changes, the saved identity is no longer eligible. The six tested inputs are constant frame rate. A variable-rate file that fails the time check cannot publish this overlay track.
4. The browser uses video frame callbacks and source presentation time to look up the exact overlay. It composites the matching decoded image and graphics together, clears the previous image on a loop seek and suppresses an unmatched overlay. Zone polygons use the original coordinate system. Browser frame loss cannot discard AI input. Ordinary preview rendering stays on the native video element.
5. A full-resolution six-player pilot reached approximately 1×, but system CPU rose to 46.1% and Python's child processes reached about 2,023 MiB summed RSS. It also revealed three callbacks on loop seeks that retained the previous overlay. The final version explicitly clears that state and uses local 800-pixel-wide H.264 wall copies. FFprobe confirmed identical presentation timestamps and frame counts across all six originals and wall copies. The copies total 6,617,554 bytes. They are display-only and never enter the models or evidence pipeline.

The prepared copies live in `outputs/video_playback/wall`, keyed by source SHA-256. When a copy is absent, playback uses the original. If the browser lacks video frame callbacks or cannot play the format, the older image feed remains available with its previous timing limits. The following optional command rebuilds missing copies and verifies their timestamps using the existing FFmpeg installation.

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe -m evaluation.prepare_wall_media
```

## Measurement method

The harness logged in to the actual Flask dashboard using headless Chrome and an isolated local admin account. It assigned two garbage AI slots and four preview tiles using the existing controls. Each trial used a fresh file-only configuration, copied polygons, independent databases and separate evidence storage. The browser used software rendering with Chrome's GPU switch disabled. PyTorch used CUDA on the RTX 2050. Real desktops can differ with graphics acceleration, refresh rate, power and other load.

* **Before** correlates each successfully loaded snapshot's sequence header and next animation tick with the decoder's media position. The observation window was about 110 seconds with both slots running. **After** uses the browser's presented-frame counter, callback media timestamps, dropped-frame counts and observed overlay frame indices. The final values are medians of five isolated trials. Effective duration is the source duration divided by observed media seconds advanced per wall second, including wraps. This allows a comparison even when the original slow preview completed barely one loop.
* **Display latency** has two different origins. Before, the server owned each decoded frame and the harness measured read completion to browser animation tick. After, the browser decodes ahead and submits frames to its compositor. The report records decoder pipeline time and compositor submission to expected display separately. Do not subtract the latter from read-to-browser latency as an end-to-end speedup. Update intervals give comparable visible cadence. At high frame rates, one callback can report several submitted frames.
* **Inference** uses the overlap of the first analysis passes after both first completions. Startup is reported separately in the JSON. CPU and NVML busy figures are averages over that interval. Device peaks use available samples approximately every 350 ms. Resident memory is sampled every second. Child-process totals include Chrome, Node and occasionally FFmpeg and may double-count shared pages. The Python worker's PyTorch peak reservation is a different measure from device-wide VRAM.
* **Evidence** checks first-pass temporal generations, camera attribution, decision frame and media time, image timestamps, asset hashes, clip frame counts and individual H.264 presentation timestamps relative to the first stored sample. Chrome also played each evidence clip through to completion. The dashboard footage is familiar demonstration material. This is a repeatability check and provides no independent accuracy estimate.

## Results

### Playback at the six-camera wall

| Recording | Source FPS | Before FPS | After FPS | Speed before → after | Source duration (s) | Before → after (s) |
|---|---:|---:|---:|---:|---:|---:|
| Sidewalk toss | 30 | 2.755 | 29.960 | 0.321× → 0.999× | 11.400 | 35.555 → 11.415 |
| Bags left at the kerb | 12 | 2.751 | 11.984 | 0.748× → 0.999× | 14.000 | 18.727 → 14.019 |
| Warehouse crossing | 59.94 | 2.288 | 59.863 | 0.124× → 0.999× | 13.013 | 104.939 → 13.025 |
| Corridor entry | 15 | 2.184 | 14.981 | 0.498× → 0.999× | 10.000 | 20.069 → 10.012 |
| Blue car | 30 | 2.220 | 29.952 | 0.247× → 0.998× | 14.000 | 56.750 → 14.022 |
| Junction truck | 29.97 | 1.873 | 29.883 | 0.247× → 0.997× | 9.409 | 38.098 → 9.437 |

| Recording | p95 browser update interval before → after (ms) | Old read to animation tick, median ms | New browser decode pipeline, median ms | New compositor to expected display, median ms |
|---|---:|---:|---:|---:|
| Sidewalk | 734 → 37 | 74 | 72.7 | 15.7 |
| Kerb | 734 → 87 | 97 | 248.7 | 15.1 |
| Warehouse | 900 → 33 | 143 | 48.8 | 15.1 |
| Corridor | 900 → 81 | 130 | 134.4 | 15.5 |
| Blue car | 901 → 50 | 140 | 100.0 | 15.3 |
| Junction | 916 → 51 | 114.5 | 99.5 | 15.4 |

Chrome reported **46 display drops** alongside 44,853 compositor frame submissions across the five measured intervals. Occasional display jitter and loop seeks remain possible. The native decoder can queue frames ahead, especially at 12 FPS. The display-only pipeline does not change analysis or evidence timestamps. The wall used the 800-pixel renditions, with no worker JPEG encodes in the measured native playback windows. In the extra view checks, both expanded view and Live View advanced at 1920-pixel source width.

### Inference and resource usage

| Metric | Original | Optimized |
|---|---:|---:|
| Sidewalk / Kerb inference FPS | 9.93 / 8.82 | 10.71 / 10.46 |
| Aggregate inference FPS | 18.75 | 21.17 |
| Sidewalk / Kerb p95 processing latency (ms) | 129.42 / 124.68 | 109.09 / 97.96 |
| System CPU | 31.9% | 34.5% |
| Python process CPU | 14.6% | 11.5% |
| GPU busy | 31.3% | 31.0% |
| Peak sampled VRAM | 397 MiB | 411 MiB |
| Peak PyTorch reservation | 168 MiB | 182 MiB |
| Peak Python RSS | 1,925 MiB | 1,873 MiB |
| Peak summed child RSS | 1,260 MiB | 1,432 MiB |

The five-run values are medians for rates and CPU/GPU utilization and maxima for peak memory. Browser work grew with the higher frame rate. These measurements apply to this machine and workload. The inference scheduler, slot limit, temporal verification, ByteTrack settings, model weights, monitoring zones and evidence decisions were left intact.

### First-pass verification

* **Sidewalk** passed 5/5 with 1,710 of 1,710 input frames. **Kerb** passed 5/5 with 840 of 840. Ten independent first-pass analysis generations produced five throws and five placements. Ten packages were available, with no duplicate records within a run, no administrator decisions and 60 verified assets. All ten clips played to the end.
* Each decision matched the stored original and annotated image timestamps. The largest measured difference between stored source-relative clip times and encoded presentation timestamps was 0.333 ms. The browser overlay frame index matched the callback media time in all 3,449 sampled annotated callbacks. Both red indications were confirmed by rendered pixel checks in every run.
* **Allow about one minute before presenting the annotated wall.** Measured from each activated browser player's first frame, the first annotated loop began at about 45.6 s on Sidewalk and 28.0 s on Kerb. Red indications first appeared at about 55.5 s and 36.0 s respectively. These are observations, never trigger conditions. Playback starts at natural speed before analysis finishes. The delay is the cost of retaining every AI input and waiting for a complete pass before replay.

Local examples include the [Sidewalk alert](../outputs/ai_concurrency/natural5/slots-cam_demo_garbage_throwing_01-replay.png), [Kerb alert](../outputs/ai_concurrency/natural5/slots-cam_demo_garbage_throwing_02-replay.png), [expanded view](../outputs/ai_concurrency/natural1/slots-expand.png), [Live View](../outputs/ai_concurrency/natural1/slots-live.png) and [evidence dossier](../outputs/ai_concurrency/natural5/slots-dossier.png).

## Regression checks and files

All **147** discovered tests passed, including five added playback tests for file eligibility, source timestamps, cache invalidation, byte limits and lazy JPEG snapshots. JavaScript syntax checks passed. See the [machine-readable report](../evaluation/video_playback_results.json) for the original run, full-resolution pilot, five final runs, individual evidence checks and per-camera statistics.

| Area | Modified or added files |
|---|---|
| Registered file handling | `backend/camera_manager.py`, `backend/video_source.py`, `backend/demo_playback.py`, `backend/dashboard.py` |
| Browser playback within existing views | `frontend/static/js/demo-playback.js`, `frontend/static/js/wall.js`, `frontend/static/js/sources.js`, `frontend/static/css/pages.css`, `frontend/templates/index.html` |
| Measurement and media preparation | `evaluation/prepare_wall_media.py`, `evaluation/playback_probe.py`, `evaluation/playback.cjs`, `evaluation/playback_report.py`, `evaluation/evidence_browser.py`, `evaluation/evidence_browser.cjs`, `evaluation/ai_slot_browser.cjs` |
| Tests and deliverables | `tests/test_demo_playback.py`, `docs/VIDEO_PLAYBACK_OPTIMIZATION.md`, `evaluation/video_playback_results.json`, six local MP4 copies in `outputs/video_playback/wall` |

### Repeat the checks

Run one browser test at a time from the project root. The isolated harness requires the existing Chrome, Node, FFmpeg and CUDA Python environment. Choose new directory names for additional trials. The report command reads the preserved original artifacts under `outputs/ai_concurrency` named `playBefore`, `playPilot`, `natural1` through `natural5` and `playback_regression.log`. The historical baseline requires the original playback implementation.

```powershell
$python = '.\.venv-garbage-gpu\Scripts\python.exe'
& $python -B -m unittest discover -s tests -t . -p 'test_*.py'
& $python -B -m evaluation.evidence_browser outputs/ai_concurrency/recheck1 slots --playback --views
2..5 | ForEach-Object {
    & $python -B -m evaluation.evidence_browser "outputs/ai_concurrency/recheck$_" slots --playback
}
& $python -B -m evaluation.playback_report
```

