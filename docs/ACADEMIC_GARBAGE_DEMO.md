# CivicGuard Academic Demo for garbage disposal

Use this profile for a supervised presentation of the two recorded examples. Both recordings contributed training images. Describe the results as a controlled rehearsal. The saved restrictions are simulated and the AI records demonstration events separately from operational violations.

## Start in PowerShell

Stop a previous CivicGuard server with Ctrl+C in its own console. Open a fresh PowerShell window and run

```powershell
Set-Location -LiteralPath 'D:\AI_Civic_Monitoring'
& .\.venv-garbage-gpu\Scripts\python.exe .\start_garbage_demo.py
```

Open [CivicGuard](http://127.0.0.1:5000/) and sign in as an administrator. Check the **Academic Demo** banner, **YOLO26n**, and **Automatic alerts for demonstration files**. The tested console showed `device 0` on the RTX 2050. If it shows `cpu`, close other GPU workloads and restart before the presentation. The launcher uses the existing automatic device selection and only sets environment variables in this process. A missing or altered checkpoint blocks demo startup.

## Show each incident

1. Open **Live view**. Use **Configure Source** to open the drawer if needed. Select **Video File** and use **Local demonstration clips** to retain the corresponding saved polygon.
2. Select **Garbage Throwing 1 - Sidewalk toss**, click **Start Monitoring** and check for **AI active**. Allow the complete action and walk-away to play. With a high processing load the verifier can miss part of the trajectory. Let the recording loop if necessary.
3. Watch for **LITTERING DETECTED**, the person and garbage boxes, the action and the detector score. Each alert follows a verified action. Boxes follow visible track evidence and may disappear when the person leaves. The right-hand **AI-detected littering** card shows the most recent published detection for the selected camera.
4. Allow the clip to finish recording, then stop the camera. Open **Violations ? AI-detected demonstration violations** and click the entry. You can also use **Evidence Dossier ? Littering**, choose **AI-detected demo** in the review filter and click **Refresh**. Choose **Annotated**, **Original**, or **Play clip**. Saving and encoding the clip can take several seconds. There is no acceptance step.
5. Repeat with **Garbage Throwing 2 - Bags left at the kerb**. This is a placement. Run one file at a time. Keep its monitoring polygon unchanged.

The dashboard uses the incident archive as persistent AI history. AI entries have a separate publication marker and no human decision. They are excluded from the operational table, counters, risk summaries and exports. Use an administrator login to see demo evidence. Existing manually reviewed records keep their decisions. The first automated analysis uses its own session so it can publish without changing those records. A changed source, changed zone revision or explicit new session can produce a new record.

A replay normally reuses the same incident. For a fresh presentation after practice, stop the file camera. In **Evidence Dossier**, choose that file under **Source**, click **New analysis session** and confirm before starting the new pass. Do this separately for each file you want to repeat. Previous evidence is retained. An existing preview also needs to be stopped before creating a separate session.

To return to general monitoring, press Ctrl+C in the demo console, then run

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe .\dashboard_pro.py
```

## What was verified

The downloaded results and resume archives passed CRC and manifest SHA-256 checks. The standalone checkpoint, the result archive's checkpoint and `models/detectors/garbage_demo_yolo26n.pt` share SHA-256 `9ac65ebd66016cd6fa93d29546617bd5065ab8cd71b49f3c2c1a130b285a26ef`. The local model is YOLO26n detection, 2,533,886 parameters, one class (0 = garbage). Floating-point weights were finite. Python 3.13.5, Ultralytics 8.4.177, PyTorch 2.14.1+cu126, ByteTrack and an RTX 2050 with 4 GB ran the application.

Kaggle ran 39 epochs with a best epoch of 25. The exported checkpoint's validation report gives 100% precision, 57.5% recall, 78.7% mAP50 and 58.4% mAP50–95 on only 12 validation images with 12 labeled boxes. Epoch 25 in the training CSV has 59.608% mAP50–95. These values came from different evaluation passes.

### Object localization

At 960 pixels and confidence 0.25, one-to-one matching at IoU ≥ 0.50 reproduced 101/106 Sidewalk and 50/50 kerb observations. The baseline file gave 0/156. The following comparison uses locally decoded full frames and the existing rehearsal labels. Repeated observations can belong to one object.

| Input | Confidence | Matched out of 156 | Unmatched predictions |
|---|---:|---:|---:|
| 640 | 0.25 | 113 | 2 |
| 960 | 0.10 | 152 | 12 |
| 960 | 0.25 | 151 | 4 |
| 960 | 0.35 | 150 | 4 |
| 960 | 0.45 | 149 | 2 |
| 960 | 0.55 | 146 | 1 |
| 960 | 0.65 | 137 | 0 |

The exported 0.10 run had 11 unmatched predictions. The local decode had 12. The selected 0.25 results agreed. The profile uses 960 px FP32, 0.25 to retain detection candidates, 0.35 for stronger tracking evidence and 0.45 for new tracks and flight support. The ByteTrack matching threshold is 0.92. Testing every third frame at all three offsets with recorded detections recovered the Sidewalk throw more consistently than 0.83. Kerb tracking is vulnerable to severe sampling loss, so use the GPU and avoid skipping frames.

### Full application events

The new weights alone produced no incidents with the original verifier. Small thrown fragments received new tracking IDs in flight. The kerb sacks were visible before being moved, which activated cleanup protection, and the bending person intermittently lost tracking. The general timing windows also extended beyond the available footage.

The file-only profile requires sustained joint motion with a tracked person. It supports a new landing track only with intermediate flight evidence for a carried bundle. It rejects an already stationary intermediate or landing object. A previously visible bag must move, separate and settle after transport. Zone checks, a stable scene, observed departure, a retrieval grace period and a post-release window remain required. Nearby pieces associated with one action share one incident. A later pass can match the same landing area while evidence uses the individual detected box. The incident clip includes the already observed post-release footage and retains time after verification.

| Video | Full frames | Release | Stable landing | Decision | Result |
|---|---:|---:|---:|---:|---|
| Sidewalk | 342 | 5.60 s | 6.00 s | 9.90 s | One suspected throw |
| Kerb | 168 | 5.50 s | 5.83 s | 8.00 s | One suspected placement |

Times are observed video positions and vary with frame sampling. The recording timestamp in the Dossier is the local processing time. The clip uses original sampled frames. When the capture buffer has a gap the background encoder can retrieve actual missing samples from the same registered recording after checking its path, size and modification time. These extra samples contribute only to evidence. An incomplete clip is flagged if the footage is still insufficient.

The two previously saved kerb entries refer to the same action at 5.5 s in separate sessions with camera revisions 3 and 4. The revision 3 clip starts at 3.33 s instead of the requested 1.50 s, so the archive correctly flagged short pre-roll. The later recording has the requested coverage. The existing evidence and decisions are retained.

Four extra MIVIA development clips from groups absent from this detector's manifest produced zero reviews. Both labeled dumping events were missed and both normal clips remained clear. This small check cannot establish general accuracy. Keep the general profile for regular use. No new temporal model was trained.

## Reproduce the isolated checks

From the project root, run

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe -B -u -m evaluation.academic_demo
& .\.venv-garbage-gpu\Scripts\python.exe -B -u -m evaluation.academic_demo --development 70 178 102 15
& .\.venv-garbage-gpu\Scripts\python.exe -B -m unittest discover -s tests -t . -p 'test_*.py'
```

The replay commands require the local data and NVIDIA GPU. Each writes to a new timestamped folder under `outputs/garbage_demo/integration`. No training occurs. The first command runs the full frame pipeline. The second uses only development footage and a full-frame test polygon in isolated storage. For the actual browser test, use the command below with a fresh output folder. It starts an isolated local dashboard, uses temporary credentials, checks for the red alert in the video pixels, opens the demo history and plays the evidence in Chrome.

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe -B -u -m evaluation.evidence_browser ('outputs/garbage_demo/integration/browser-' + (Get-Date -Format yyyyMMdd-HHmmss)) academic
```

The earlier detector and manual review baseline reports are in `outputs/garbage_demo/integration`. See `final/report.json`, `final/model-check.json`, `localization.json`, `tracker_checks.json`, `chrome_final/live-report.json`, `chrome_final/live.json`, `chrome_final/verified-assets.json` and `development_final/report.json`. The model and recorded evidence are local files excluded from Git. Keep the original Kaggle download as a backup.

## Automatic publication browser check

The isolated Chrome run used two complete passes per video and continued until an alert was visible. Sidewalk first alerted on pass one at 10.00 s. The kerb placement first alerted on pass three at 8.00 s. Processing load affects how many frames the verifier observes. Both videos supplied detector training images.

The final run limited OMP_NUM_THREADS, MKL_NUM_THREADS and OPENBLAS_NUM_THREADS to 1 for that test process. No model or tracking parameters changed. The archive held one AI record per file with five images and one playable 1080p H.264 clip each. No administrative decision or operational alert was created. The clips include four additional samples each from the registered source to cover gaps. Earlier attempts included missed passes and partial clips before the sample recovery change.

See `outputs/garbage_demo/integration/ai_publication/verification.json` and `academic.json` in the same folder. The screenshot bundle includes the Sidewalk live banner from a separate browser pass and the history and detail views from reopening the final test archive. Scores can vary between passes.
