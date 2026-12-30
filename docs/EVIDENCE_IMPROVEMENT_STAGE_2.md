# CivicGuard AI evidence and incident management · Stage 2

28 December 2026 · Local development evaluation · [Structured results](../evaluation/evidence_stage2_results.json)

## Decision and scope

Keep original / shadow as shipped. Enable the experimental `stage1` profile only for a controlled review. Both the prior `action` fallback and the experimental checkpoint remain intact. No new training, threshold changes, shorter parking dwell, operational camera connections or edits to saved zones. No incident was injected into the working installation. All write tests used private stores. **No production clearance.**

The two-pass replay produced four distinct rule-confirmed suspected incidents and one separate administrator-only disposal proposal. All five had an original, an annotated image, support images and a playable H.264 clip. Two had the full requested context. Three were explicitly partial at source boundaries. The sidewalk event never reached review eligibility. Evidence reliability and model recall have different denominators.

I reused [Stage 1](DETECTION_IMPROVEMENT_STAGE_1.md), [the reliability report](RELIABILITY.md), [development results](../evaluation/garbage/stage1_results.json), the selection record in `outputs/reliability/fit/selection.json`, both garbage skill files, the saved models and the validated zone and worker behavior. The 60-video development result remains 11 TP, 6 FP and 19 FN, or 64.7% precision, 36.7% recall and 46.8% F1. The opt-in 1280 parking setting previously recovered both demos with about 9% lower throughput. I held it constant here. The prior 89 unit and 102 pipeline checks provided the regression baseline. No independent validation data were used.

## Prioritized findings and disposition

Status refers to the tested scope. The replay uses one known occurrence per positive source and category. Two passes of the same file count once. No historical incidents were merged based on resemblance.

| Priority and issue | Status | Finding and action |
|---|---|---|
| 1 · Missing littering in the former gallery | RESOLVED AND VERIFIED | The gallery read published JSON, not the administrator queue. The default shadow mode saves no reviews. The existing history had no garbage rows. The new admin dossier includes pending reviews. The bags review, its 48-frame sequence, a timed MP4 and an isolated idempotent acceptance test all passed. |
| 1 · Sidewalk detection | NOT RESOLVED | The saved full exclusion remains respected. Even the separate full-view test fixture produced zero proposals in 11 action windows per pass. There was no eligible event for storage. |
| 1 · Unexpected parking under Bags | RESOLVED AND VERIFIED | The registry ID `cam_demo_garbage_throwing_02` has both disposal monitoring and enabled no-parking geometry (`ae68df45-4108-4b70-a4ed-056319bc7b86`). Two historical parking records have that camera ID. A vehicle can satisfy that rule. The title of a video cannot determine its category. The historical frames alone cannot establish dwell or prove those specific decisions correct. No reclassification. |
| 2 · Duplicates on repeat | RESOLVED AND VERIFIED | The previous independent track state restarted at loop boundaries. Eight zone callbacks yielded eight JSON entries on two passes. The identical eight callbacks now yield four entries. Tests cover proximity, overlap, temporary ID switch, true re-entry, concurrent file claims, restart and deliberate replay. |
| 2 · Historical duplicates and unlinked files | BLOCKED | Missing original sessions, media offsets, continuous tracks and links prevent defensible attribution. The historical audit found 105 unreferenced JPEGs including 53 under garbage. All retained. |
| 2 · Multi-process and live continuity | PARTIALLY RESOLVED | SQLite serializes claims and file receipts. Live continuity is local to a camera worker. Different independent live ingests of the same physical scene, long losses and very crowded tracks remain ambiguous. |
| 3 · Snapshot relevance, partial clips | PARTIALLY RESOLVED | Entry, stationary decision and estimated disposal onset replace arbitrary latest-frame selection. Images and movie samples matched their sources. Short clips and real observation gaps still limit context. |
| 3 · Invalid writes, database, restart and retries | RESOLVED AND VERIFIED | A failed OpenCV write could return a path and history could appear in memory before commit. Encoded bytes, paths, hashes, durable states and bounded retries now have injected failure tests. The archive reopened successfully. |
| 3 · Sustained disk exhaustion, media retention | PARTIALLY RESOLVED | Capacity failures are explicit. Lost input cannot be recreated. Retention reporting requires local disposition. A completely unavailable database cannot durably acknowledge an event. |
| 4 · 12-image limit, cards, retrieval, scoring | RESOLVED AND VERIFIED | The previous `_evidence_gallery(12)` limited each category on the server and the client counted that subset. The new endpoint counts the full filtered set. Browser playback, categories, review, refresh and missing evidence were exercised. |
| 4 · Throughput and high load | PARTIALLY RESOLVED | Off-thread JPEG compression recovered most of the measured throughput loss. Storage and CPU increased. A slow-worker test uncovered early post-roll closure, addressed below. No sustained capacity claim. |

## Audit and contract

The original path was file or CCTV source → camera manager or direct frame loop → YOLO and ByteTrack → projected camera zones → dwell and movement checks or disposal temporal reasoning → verified callback or review transaction → JPEG and JSON history → HTML fragments. A raw box still cannot call the archive directly. The plan was to secure state first, isolate playback identities, integrate review without promotion, then validate media and replace the visible gallery. The old alerts and gallery fragment remain available to compatibility clients.

* The local audit found 256 history entries, 131 trespass and 125 parking. All 256 had distinct paths and distinct bytes. All 361 JPEGs decoded, with 136,833,810 bytes in the image audit. The checkpoint's disposal DB contained no reviews. A separate twice-run migration against the real images yielded 256 indexed records and 256 assets with SQLite integrity OK. The registry resolved 21 demo and 91 live records. 144 remained unclassified. A current registry match is a hint about a historical source, not proof of its identity then.
* Categories use the project keys `garbage`, `trespassing` and `noparking`. Littering, garbage throwing, illegal dumping and parking aliases normalize at the boundary. Unrecognized records stay unknown. Subtype, review ID and detector-specific fields remain separate.
* A durable row records ID, category, source and label, type and scope, playback session and generation, temporary track when available, zone and related geometry when available, start, decision, optional end, source clock, local creation stamp, verification, model/profile and configuration revision, score semantics, requested interval and review linkage. Registration precedes background encoding. Local offsets are never presented as absolute recording dates. The displayed recorded time is the host's decision time. Unobserved exit times stay null.
* Candidates and rejections stay in the existing detection state machines and health diagnostics. Verified zone stays transition from active to completed on absence or session closure. A disposal action proposal is a completed observation awaiting a decision. History is explicitly historical. Review and media status are independent. Media can be pending, processing, available, partial, failed or missing. Snapshots alone do not establish an offence.
* Removing the category-wide trespass save gate lets other people qualify independently. Separate stop anchors and entry timers are maintained per region and track. Recent overlapping tracks can transfer to a successor after an ID change. Simultaneously visible IDs cannot claim each other's active record. The exit grace permits true re-entry. No identity recognition. Camera, category and media session isolate file receipts. A file identity includes normalized path, size and modification time, revision, scope and an explicit replay token. Replays match within ±1.25 source seconds with box IoU ≥0.32 or a full-view proposal. A receipt matches once per pass. Exact callbacks are cached, and primary keys protect retries. A substantially different time or box can still split a repeat. A changed file, calibration or explicit session can legitimately produce another set.
* Rewind, file clock jumps over two seconds, worker epochs, EOF and reconnects separate tracks and observation buffers. Trackers reset on the inference thread. No dwell accrues across loops. Short forward discontinuities remain subject to existing observation and dwell rules. Use the source filter and **New analysis session** to intentionally analyze a stopped file again. A normal restart preserves the token. Known demo, local file and evaluation rows are excluded from overview, trend and risk counts. Unclassified legacy history remains in compatibility totals and is filterable separately.

## Evidence generation and durability

The camera supplies the unpainted inference input at its received resolution. A stream may already have been scaled upstream. A bounded JPEG ring samples by media time. Two compression threads allow one pending sample per active context. The decision frame is flushed before staging. The original snapshot is a clean JPEG of the sampled frame, not a bit-exact container extract. The separate rendering draws only relevant polygons and a matching subject when available. The selector evaluates up to seven nearby observations using temporal distance, track visibility, overlap, sharpness and detection score. Trespass targets entry, parking targets the stationary decision, and disposal targets estimated release. Full-view action scores identify neither a person nor a landing point. Supporting images use distinct available times near approach, onset, decision and aftermath. A compact time and ground-point trace supports longer parking dwell. A short clip alone cannot establish a long stay.

A new `logs/incidents.sqlite3` archive uses [SQLite WAL](https://www.sqlite.org/wal.html), foreign keys, constrained states, primary keys for incident and role, and indexed time, source and job lookups. Startup adds tables and imports an index of historical records. Existing files stay in place. Missing or undecodable snapshots are explicit. Imported single images remain partial. The old review transaction and the published history stay usable. An interrupted review-to-archive handoff can be recovered from stored JPEG sequences. Failed compatibility JSON writes can retry on startup. The two databases and the filesystem do not share a single atomic commit.

After registration, compressed observations are staged in SQLite. A worker claims due jobs inside a write transaction, then performs expensive encoding outside that transaction. Three attempts with backoff, explicit failure information and admin retry of retained observations cover transient failures. Stale owners are recovered at startup. Shutdown or interruption can finalize only the observations already staged. A successful job releases observation rows. Freed database pages can remain allocated for reuse. The archive lives under `evidence/incidents/<id>/`. Same-directory temporary writes, flush, fsync and hard-link publication avoid replacing valid files. JPEG decode, SHA-256, byte size, MIME, dimensions, role and timing metadata support validation. Local hard-link support is required. Use a single host and local storage.

FFmpeg reads numbered JPEGs with real inter-frame deltas via its [concat demuxer](https://ffmpeg.org/ffmpeg-formats.html#concat-1). The [variable frame rate output](https://ffmpeg.org/ffmpeg.html) is silent H.264, YUV420p, fast-start MP4 with two encoding threads. FFprobe checks frame count, codec, presentation times to 3 ms and duration to 50 ms. FFmpeg also decodes through the end. No last-frame padding, fabricated observations or cross-loop joins. Gaps can hold a still frame during natural playback. Check local FFmpeg and H.264 licensing before distribution.

| Environment suffix after `CIVICGUARD_EVIDENCE_` | Default | Meaning |
|---|---:|---|
| PRE / POST | 4 / 4 s | Context before onset and after the decision |
| SPAN | 16 s | Maximum event portion before the decision |
| FPS | 6 | Target sample rate, subject to actual observations |
| BUFFER_MB | 48 MiB | Per-camera compressed context cap |
| STAGING_MB | 512 MiB | Aggregate staged JPEG cap |
| LIMIT_MB | 4096 MiB | Published new archive assets, excluding historical, compatibility, temp and DB files |
| RETENTION_DAYS | 0 | Disabled by default. Positive values list older completed rejected incidents for manual archival. No automatic historical deletion. |

The original disposal repository retains its own seven-day unconfirmed sequence policy. The archive copy has a separate lifecycle. No automatic disk-space reclamation is promised. A hard capacity failure before staging leaves a visible failure but no frames to retry. Jobs cannot restore data lost before staging. Keep filesystem and DB headroom and restrict both backups and media at OS level.

## Access, review and scoring

`GET /api/incidents` accepts `category`, `source`, `scope`, `state`, `review`, `from`, `to`, `sort=oldest|newest`, `page` and `limit` (default 12 per page, maximum 60). Dates use local record time. `total` counts incidents and `asset_count` counts indexed visible assets. Cards count readable assets. `GET /api/incidents/<id>` returns details and authorized history. `GET /api/incidents/<id>/assets/<role>` resolves indexed paths, verifies hashes, uses private no-store responses and [conditional file delivery](https://flask.palletsprojects.com/en/stable/api/#flask.send_file) for byte ranges. Missing or damaged assets return 410 and the view flags missing or partial. Unknown or private records return 404 to authenticated users without access.

Existing login, role checks and CSRF remain in force. Admin POST routes under the incident are `review` with review and version, and `retry` when staged data remain. The session route is `/api/incidents/sources/<id>/new-session`. Review edits record username, time, version and decision. The drawer shows original, annotated, supporting images, video, timeline, zone, model, review and media state. The existing `/api/garbage/reviews/<id>/decision` remains authoritative for linked candidates. Accepted, rejected and investigate map to confirmed, rejected and inconclusive. Those decisions remain final. Pending and rejected proposals are administrator-only. Acceptance publishes the interaction frame once. Operators see the approved alert and authorized annotated dossier preview. Review does not modify stored images.

The dossier omits heuristic risk. In legacy views risk is `min(100, int(45 × confidence + 0.5 × min(frames, 60) + 35 × context))`. Context is 1 for zone stays or the capped association fraction in the legacy waste path. Frame rate affects this score. Reviewed disposal alerts have no scored risk. Detector confidence is a mean over observations where supplied. An MC3 action score is uncalibrated. Neither expresses accuracy, legal severity or human acceptance.

## Six-source validation

The matched replay used `tests.demo_zones.install` inside an isolated configuration, an evaluation flag, only the six local files, the opt-in GPU profile, review mode and parking at 1280. Controlled full-view monitoring for the two garbage clips is a separate test policy. No operational exclusion or authorization was disabled. Each pass decoded every source frame and called the real inference and verification pipeline at the same fixed strides before and after. Each pass had 721 inference calls. Registered workers were tested separately using Chrome and the actual Flask server. Their latest-frame scheduling is load dependent. These are development clips and smoke tests.

| Source | Frames / stride | Matched onset → decision (s) | MP4 duration and samples | Evidence result | Worker calls / peak tracks / decision (s) |
|---|---:|---|---|---|---|
| Sidewalk | 342 / 3 | none | none | 11 action windows, no eligible review | 236 / 4 / none |
| Bags at the kerb | 168 / 1 | 5.742 → 7.833 | 10.001 s · 61 | available, pending admin | 139 / 4 / 7.833 |
| Warehouse tape | 780 / 6 | 3.804 → 5.005 | 9.010 s · 46 | available within sample tolerance | 416 / 1 / 4.972 |
| Corridor | 150 / 2 | 3.333 → 4.667 | 8.668 s · 34 | short pre-roll | 120 / 2 / 4.467 |
| Blue car | 420 / 3 | 6.400 → 11.400 | 11.201 s · 57 | short post-roll | 235 / 8 / 11.367 |
| Truck at junction | 282 / 3 | 1.702 → 7.708 | 9.310 s · 48 | short pre- and post-roll | 173 / 3 / 7.708 |

Worker columns are the six-source `finalworkers` run including brief observations after looping. Each worker started at offset 0, loaded the expected test zone, reported active AI, had ByteTrack tracks, reached the end, rewound and stopped. There were 14 action windows on Bags. I used a browser-driven authenticated start and stop and an evaluation-only in-process frame counter. I did not test public camera streams or concurrent production load.

Visual inspection showed the warehouse worker at the tape, the person near the edge of the corridor polygon, the stopped blue car, and the truck inside their respective parking views. The bags sequence shows handling by parked cars and bags on the ground. The still at estimated onset alone cannot establish disposal, ownership or intent. The 48 JPEG review observations run from 0 to 7.833 s with truncated context, not a complete post-event video. The sampled MP4 spans about 1.833 to 11.833 s including follow-through. Chrome played the actual videos. A separate API verifier decoded all 246 matched movie samples and compared each with its original source at the corresponding timestamp. The worst per-frame mean absolute pixel difference after resizing both images to 160 × 90 was 0.82 / 255. The five clean snapshot comparisons at native resolution had mean absolute differences of 0.74–2.175. This checks source and timing correspondence, not classifier accuracy.

### Measured costs and reliability

| Measurement over two passes | Before | First implementation | Refined |
|---|---:|---:|---:|
| Rule-confirmed callbacks / distinct suspected stays | 8 / 4 | 8 / 4 | 8 / 4 |
| Published zone rows / unintended repeats | 8 / 4 | 4 / 0 | 4 / 0 |
| Separate disposal proposals persisted / auto-accepted | 1 / 0 | 1 / 0 | 1 / 0 |
| Compatibility snapshot successes / attempts | 8 / 8 | 4 / 4 | 4 / 4 |
| Retained JPEG sequences / frames | 1 / 48 | 1 / 48 | 1 / 48 |
| Archive original + annotated + support JPEGs | no archive | 25 | 25 / 25 valid |
| Playable MP4s / incident jobs | no MP4 attempts | 5 / 5 | 5 / 5 |
| Total time including setup within replay timer and drain | 215.39 s | 237.40 s | 215.52 s |
| Processed FPS / wall FPS | 6.820 / 6.695 | 6.154 / 6.074 | 6.756 / 6.691 |
| Normalized process CPU / sampled device GPU | 9.09% / 30.29% | 9.66% / 29.21% | 10.43% / 30.01% |
| Peak sampled process RSS / device allocation (MiB) | 1752.6 / 474.5 | 1836.6 / 472.5 | 1827.7 / 472.5 |
| Evidence + log bytes at end of run | 9,994,333 | 86,815,648 | 86,813,707 |

The original stores reopened with eight JSON entries and one review, eight readable paths and one valid review sequence. No missing references, source mismatches or incorrect category assignments were found in that sample. The old interface had no MP4 service, normalized incident table or recorded evidence-ready timestamp. Comparable baseline video retrieval, latency and archive API rates are unavailable. Early implementation and final Chrome results are from separate runs. The JSON includes per-clip median and p95 process times. Timing excludes initial application import. CPU excludes FFmpeg subprocesses, GPU figures include other device users, and RSS excludes children. Storage includes SQLite reusable pages. The refined archive itself used 37.22 MiB. These are single paired runs on a development workstation, with background variability.

* **Matched storage** — 4/4 distinct rule-confirmed events persisted, plus 1/1 eligible administrator review. 5/5 had usable snapshots and video, 2/5 met full requested context, 3/5 were partial. Each job used one attempt. All 30 indexed assets were retrieved and hash-checked after process restart. No missing or corrupt assets, wrong categories, wrong cameras or duplicate occurrences among the five. All 5 video range requests and all 5 Chrome playbacks passed. The admin-only proposal stays out of published alerts. The missed sidewalk action is outside these storage denominators.
* **Latency** — wall time from durable registration to validated final assets was 6.181, 9.542, 11.923, 14.088 and 15.718 seconds in ascending order. This includes collection at the replay's effective source speed and encoder queue time. Median 11.923 seconds. Compression on the inference thread had cost about 9.8% throughput. Moving it to bounded asynchronous work reduced the observed difference to about 0.94% versus baseline. CPU rose 1.34 percentage points and disk use grew 8.69×. No statistical significance claim.
* **Worker stress** — the separately instrumented run reached 5/5 playable clips and 29/29 readable assets with 241 movie samples. Under load, the bags stream had a 0.583 s gap and the warehouse worker exceeded a fixed 30-wall-second pending timeout. That 4.973 s partial warehouse movie had no distinct after-frame. The data remain unchanged. I renewed the timeout while new observations arrive and repeated just that source. The new job ran for 33.774 wall seconds, produced six assets and a 9.043 s clip with 54 Chrome-decoded observations, including post-roll. Only pre-roll was short. The synthetic delayed-clock regression also passed. The complete paired benchmark predates this targeted timeout change. Do not combine the corrected asset with the former run to report a perfect full-context rate.

## Tests, inspection and limits

The final unit discovery passed **105/105** including 16 archive tests. The existing pipeline suite passed **102/102** after the main integration, and `tests.zone_integration` passed its 11 printed checks including fresh-process state. The later timeout adjustment was exercised in unit discovery and the warehouse worker rerun. `tests.incident_integration` covered close simultaneous tracks, overlapping stays, ID changes, re-entry, repeat and intentional sessions, review authorization, duplicate acceptance, and immutable assets. Other coverage includes failed JPEG encoding, disk denial, staging capacity, transaction rollback, missing history, interrupted job claims with a simulated dead owner, encoder retries, conflicting decisions, concurrent file receipts, shutdown, seeking, stream interruption, authorization, CSRF, filtering, byte ranges and pagination. A simulated failed owner is not a power-loss or physical disk failure trial.

The actual browser was local headless Chrome controlled over CDP. It logged in, exercised worker APIs, opened cards and both snapshot versions, checked timestamps, filters and totals, played each clip through `ended` at accelerated test speed, changed a non-garbage review to Investigate, refreshed, and reopened a separate Flask process. Video durations are source-time durations. All five IDs, 30 assets, playback counts and the decision persisted for the matched archive. The worker archive also passed five playback checks and restart with 29 assets. Missing-image behavior passed using real legacy metadata with no corresponding test file. Real garbage was left pending. The acceptance exercise used synthetic trajectories in a disposable database.

Initial browser failures are preserved. One check sampled the previous asset count during refresh, a JavaScript edit broke a reload, and rapid detail switching timed out. The check now waits for refreshed content. The syntax error was fixed and a delayed dialog-close callback cannot clear a reopened incident. Fresh playback and restart assertions subsequently passed. Screenshots are private local artifacts in `outputs/stage2/refined/`, including [dark dossier](../outputs/stage2/refined/replay-dossier.png), [light dossier](../outputs/stage2/refined/replay-light.png), [disposal video](../outputs/stage2/refined/replay-action.png) and [parking detail](../outputs/stage2/refined/replay-cam_demo_no_parking_01.png). See [corrected warehouse detail](../outputs/stage2/slow/workers-cam_demo_trespassing_01.png). Images, footage, accounts and raw stores are excluded from Git.

## Changes and reproduction

| Files | Purpose |
|---|---|
| `backend/dashboard.py`, `backend/camera_manager.py` | Confirmation, identity and timing, tracker reset, capture, compatibility projection, shutdown and analytics |
| `backend/incidents.py`, `backend/evidence_media.py`, `backend/dossier.py` | Archive, read-only historical index, queue, rendering, validation and authenticated endpoints |
| `garbage_monitoring/pipeline.py`, `garbage_monitoring/web.py` | Review-only handoff, reconciliation and interaction-frame projection |
| `frontend/templates/index.html`, `frontend/templates/_incidents.html`, `frontend/templates/_violations_table.html`, `frontend/templates/_evidence_gallery.html` | Dossier integration and legacy score semantics |
| `frontend/static/css/incidents.css`, `frontend/static/js/incidents.js`, `frontend/static/js/dashboard.js` | Responsive cards, filters, details, playback, decisions, score labeling |
| `tests/test_incidents.py`, `tests/incident_integration.py` | Failure, persistence, association and review regressions |
| `evaluation/evidence_stage2.py`, `evaluation/evidence_verify.py`, `evaluation/evidence_browser.py`, `evaluation/evidence_browser.cjs` | Isolated replay, API / source checks and Chrome workflow |
| `evaluation/evidence_stage2_results.json`, `docs/EVIDENCE_IMPROVEMENT_STAGE_2.md` | Measurements and handoff |

From the project root in PowerShell with the existing GPU environment, Node 22, Chrome, FFmpeg and FFprobe on PATH or the default Chrome installation. Tested Python 3.13.5, Ultralytics 8.4.177, Torch 2.14.1+cu126, FFmpeg 9.0.2. Commands below identify the actual run directories. **Choose new output names for a repeat.** The creation scripts reject reuse. Playback and verification modes reopen their named sandbox, reset its test configuration and create test users. Never point them at an operational store. `baseline` was run against the checkpoint before behavioral edits, `after` before off-thread compression and `refined` after. Current code cannot reproduce an old implementation by changing just the folder name.

```powershell
$py = '.\.venv-garbage-gpu\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
& $py -B -u -m evaluation.evidence_stage2 outputs/stage2/baseline
& $py -B -u -m evaluation.evidence_stage2 outputs/stage2/after
& $py -B -u -m evaluation.evidence_stage2 outputs/stage2/refined
& $py -B -u -m evaluation.evidence_verify outputs/stage2/refined
& $py -B -u -m evaluation.evidence_browser outputs/stage2/after replay
& $py -B -u -m evaluation.evidence_browser outputs/stage2/refined replay
& $py -B -u -m evaluation.evidence_browser outputs/stage2/refined restart
& $py -B -u -m evaluation.evidence_browser outputs/stage2/workers workers
& $py -B -u -m evaluation.evidence_browser outputs/stage2/workers replay
& $py -B -u -m evaluation.evidence_browser outputs/stage2/missing missing
& $py -B -u -m evaluation.evidence_browser outputs/stage2/finalworkers workers
& $py -B -u -m evaluation.evidence_verify outputs/stage2/finalworkers
& $py -B -u -m evaluation.evidence_browser outputs/stage2/finalworkers replay
& $py -B -u -m evaluation.evidence_browser outputs/stage2/finalworkers restart
& $py -B -u -m evaluation.evidence_browser outputs/stage2/slow workers cam_demo_trespassing_01
& $py -B -u -m evaluation.evidence_verify outputs/stage2/slow
& $py -B -m unittest discover -s tests -t .
& $py -B -u -m tests.pipeline
& $py -B -u -m tests.zone_integration
& $py -B -u -m tests.incident_integration
node --check frontend/static/js/incidents.js
node --check frontend/static/js/dashboard.js
node --check evaluation/evidence_browser.cjs
```

The `workers` command runs capture then browser assertions. Both all-camera runs completed capture but had first-attempt UI assertion failures described above. The replay commands tested those persisted results in fresh servers. The single-source worker rerun passed in one invocation. The tests do not certify long-term load, model accuracy or live public streams.

### Checkpoint and rollback

1. Stop camera workers and the server. Save newer changes and back up current logs, configuration, evidence and all SQLite databases using SQLite's backup API. Preserve new incidents and their assets as a pair. Do not copy an open database without its transaction state.
2. `outputs/stage2/status.txt` records the pre-existing dirty working tree. `before.zip` is the pre-edit source and configuration snapshot (211 entries), `history.zip` contains 361 images and the original JSON and alert log, and `disposal.sqlite3` is a verified SQLite backup. `protected.json` covers 600 files including configuration, historical evidence, model artifacts, prior outputs and demo files. Both ZIPs passed integrity checks. All 600 hashes matched at recheck. No training, dataset mutation, credential export, commit or untracked cleanup was required.
3. Extract the checkpoint into a separate empty comparison directory, for example `Expand-Archive -LiteralPath outputs/stage2/before.zip -DestinationPath outputs/stage2/rollback-review`. Compare changes first. Restore only the eight edited pre-existing files (dashboard and manager, disposal pipeline and web, index, compatibility gallery and violations templates, dashboard JavaScript). Keep later user edits. The new modules and assets can stay unreferenced. Do not reset the working tree.
4. The old app still reads its original history and review formats. Leave newer archive and evidence directories intact. Only for actual data recovery, restore backup copies to a separate destination, verify integrity and reconcile newer records before switching paths. A code rollback does not require replacing data. The benchmark never initialized the live incident ledger. The additive import runs at the next normal startup.

## Priorities for Stage 3

1. Independently validate garbage recall, false alerts per negative hour and generalization using separated cameras, especially small sidewalk releases. Keep full-view scene proposals unassigned and review-only. Check camera-specific exclusions with operators before any change.
2. Run sustained multi-camera and simultaneous event tests on intended hardware, including actual failover, storage exhaustion and process interruption. Record tail latency, per-camera observation gaps and tracker fragmentation. Validate cross-worker and reverse-seek behavior with several genuine nearby events.
3. Establish a retention and access policy across both stores, approved backup and restore drills, disk alarms and intentional archival. Inspect unresolved historical links manually. Independent deployment and model promotion remain outside this stage.
