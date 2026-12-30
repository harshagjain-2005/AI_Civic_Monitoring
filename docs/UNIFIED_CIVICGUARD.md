# CivicGuard AI presentation guide

From the project root in a fresh PowerShell session, run

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe .\dashboard_pro.py
```

Open http://127.0.0.1:5000 and sign in as an administrator. The startup message should list YOLO26n garbage, YOLOv8n COCO and device 0 for CUDA. Existing environment overrides still apply. The old garbage launcher forwards to this same entry point.

## Running a presentation

1. In Overview, select two recorded sources on the camera wall. Enable AI for both. The other four tiles can remain in preview.
2. Keep the pair active until the analysis is complete. The preview runs on its own clock. The existing AI replay shows the verified indications on matching source frames on a subsequent loop.
3. Open Violations to see automatic recorded events above operational history. Click a card to view the images or play its clip. The sidebar count and operational statistics exclude recorded demonstrations.
4. Switch off AI for the pair before moving to the next two recordings. The demo recordings use simulated restrictions. Detector scores describe detections and do not measure certainty of an offence.

## Evidence Dossier

Stop AI on affected cameras and allow pending clips to finish. The administrator can choose one of these actions.

- Open a demo incident and click **Delete demo incident**.
- Select demo checkboxes on one page and click **Delete selected**.
- Choose **Littering**, **Trespassing** or **No parking** and use the category deletion button. This removes that category's demo records across all dates, cameras and pages.
- Choose **Reset all demo history** and enter `RESET DEMO`. This includes historical demo records.
- To keep evidence and repeat the presentation, stop the file camera, choose its source filter and use **New analysis session**.

Restart AI to run detection again. Ordinary video loops retain occurrence IDs. Fresh IDs are issued for deleted occurrences or a new session. There is no change to the underlying recordings or zone configuration.

Operational records have separate controls. Only completed, finally reviewed live or non-demo file incidents are eligible after retention. The default hold is 30 days from the latest of creation, evidence readiness and final decision. A positive `CIVICGUARD_EVIDENCE_RETENTION_DAYS` overrides this default. Holds, pending work and unresolved reviews prevent deletion. A reason and typed `DELETE OPERATIONAL` are required. No automatic purge runs. The existing SQLite table `demo_deletion_audit` records all deletion batches, including the separate `operational_delete` action. Locked files remain indexed for checksum-checked cleanup at restart. Close open clips before restarting.

## Detection boundaries

- YOLO26n uses the original SHA-256-checked single garbage class and recorded disposal verifier. Only verified, in-zone demo-file events with person association may publish automatically. Operational garbage processing retains a separate general detector and review path.
- The COCO model supplies camera-local ByteTrack observations for people and vehicles. Demo publication requires a tracked actor, current zone membership, and the existing verified dwell. Parking also requires the stationary trace. Automatic publication records AI provenance without creating an administrator decision.
- Registered parking recordings use 1280-pixel inference by default. Visible paired wheel rims provide a ground-contact estimate for oblique cars. Two fixed body patches estimate translation when box edges jitter. Without sufficient visual agreement the ordinary box measurement is used. The saved polygons, dwell durations and motion limits are unchanged. This geometry is a heuristic for recorded footage and needs independent evaluation before wider use.
- Evidence capture respects the actual start and end of the file. The dossier retains source timing, and missing frames inside the available interval still produce partial evidence warnings.

## Repeating the isolated browser test

Choose a new directory name for each run. The harness creates a new file-only camera registry, copies the saved zones, and replaces Flask's network bind with a temporary local test server. It executes the dashboard launcher, opens Chrome, runs pairs, checks red captions and clips, exercises deletion and restarts AI.

```powershell
& .\.venv-garbage-gpu\Scripts\python.exe -B -m evaluation.evidence_browser outputs/ai_concurrency/unified_check slots --unified
& .\.venv-garbage-gpu\Scripts\python.exe -B -m unittest discover -s tests -t . -p 'test_*.py'
& .\.venv-garbage-gpu\Scripts\python.exe -B -m tests.pipeline
```

The six recordings are presentation rehearsals. The garbage detector was fine-tuned on related footage, and parking geometry was checked against the same recordings. These results cannot establish independent accuracy.
