# CivicGuard zone configuration

## Using the editor

Start the console from the project root with `.\.venv\Scripts\python.exe -B dashboard_pro.py` and sign in at [the local console](http://127.0.0.1:5000/). Use an administrator account to change zones. Operators can inspect zones read-only.

1. On **Overview**, select a camera on a tile, then press the layers button labeled **Configure Zones**. Its count includes disabled and hidden entries. Alternatively open **Zone Configuration** in the sidebar and choose the source. Check the displayed camera name before drawing.
2. For a registered local video use the independent player to seek, play and pause. Live preview uses recent raw frames. Pausing this view freezes just the editor. If a feed was explicitly stopped, start its preview on the wall. A source without a frame still allows metadata management of saved zones.
3. Choose **Draw zone**, set a type, name and color, then place at least three vertices on the ground plane. Finish with **Finish** or by selecting the first point. Escape cancels the draft. Arrow keys move the drawing cursor, Shift increases the step and Enter places a point.
4. Select a zone from the list, especially when areas overlap. Drag a vertex or drag inside the boundary. Click an edge to add a vertex. Select a vertex and use **Remove vertex** or Delete. Undo and redo also support Ctrl+Z and Ctrl+Y. **Visible** controls display, **Enabled** controls inference. A disabled visible zone appears dashed in the editor.
5. Repeat for other zones, then **Save changes**. A successful save applies without stopping monitoring. Delete and clear require confirmation, followed by saving. Cancel, closing or changing cameras checks for unsaved work. If storage fails, correct the problem and retry while the draft remains open. If another editor saved first, review or copy your changes before using **Reload**, which discards the draft after confirmation.

## Audit and resolution

| Priority | Prior failure and cause | Implementation |
|---|---|---|
| High | `zones.js` had exactly two mutable arrays. Drawing more points extended the previous polygon. Clear submitted an empty polygon that validation rejected. | `frontend/static/js/zones.js` manages named records, an explicit drawing state, undo history, selected vertices and a saved baseline. An empty saved collection means deletion. |
| High | `backend/dashboard.py` originally read the other polygon before entering the atomic write. Simultaneous editors could overwrite a newer version. | `_commit_zones` checks revisions and modifies a single source under locks. A temporary file is flushed, synced and replaced before publishing. HTTP 409 protects stale drafts. Cooperating processes on this server reload a changed disk version before committing. |
| High | Global calibration had no stable distinction between custom files. Default polygons used raw pixel dimensions. Saving one legacy polygon could round another at the preview resolution. | Registry cameras use camera IDs. Direct inputs have stable hashed file or URL keys, with the webcam using default. Modern coordinates are normalized. Legacy partial writes replace the first enabled boundary of that type only. |
| High | `garbage_monitoring` read policies separately from YAML and SQLite. The old page could neither show nor update these. Deleted defaults could reappear if fallback data were reused. | `load_zones_config` imports previous geometry and effective policies for untouched sources. The existing disposal policy API writes through the same zone document. A saved v3 source, including an empty list, takes precedence. Existing evidence and user databases are unchanged. |
| High | `process_frame` evaluated only one polygon per category. Counters were keyed by track alone. The global entry cooldown could suppress a separate region. A save reset all tracking on the selected camera from the request thread. | Each boundary uses its own zone ID and local track ID. Per-zone entry cooldown and shared spatial deduplication preserve a single incident across overlapping regions. The inference worker clears affected geometry state and preserves unchanged regions. A per-source lock serializes decisions and saves. Inference can finish in parallel, with a revision check before using its predictions. |
| High | Cached AI geometry could override current calibration. Preview-only tiles had no zone overlays. | `render_cached_overlays` obtains the current source projection and skips stale detection overlays on revision change. Camera workers render on a display copy for AI and preview while preserving raw inference and calibration frames. |
| Medium | The old canvas sized itself from an image on window resize. Modal layout, letterboxing and DPR could produce different drawing and pointer scales. | `resize` fits the full frame once. Media and canvas share that rectangle. A resize observer and DPR-aware canvas redraw on layout and fullscreen changes. Pointer coordinates are normalized inside that rectangle. The backend projects onto the actual processing frame before drawing or testing a footpoint. |
| Medium | The old editor required a live snapshot before retrieving geometry. Navigation, concurrent responses and failed saves could disrupt work. | Source-scoped requests use generation checks, abortable live frame retrieval, separate media and zone loading, explicit response checks and navigation guards. The same DOM editor moves between a native dialog and the page. |
| Medium | Validation admitted malformed pixel data and crossings. Original footage contained legacy annotation defects. | Browser and server reject invalid new shapes, repeated vertices, intersections, reversed edges, out-of-frame coordinates and degenerate areas. Legacy repeated adjacent vertices are collapsed. Unchanged historic geometry is retained. |

## Data contract and compatibility

- `GET /api/zones?camera_id=<id>` returns `zones`, `revision`, reference dimensions and projected legacy fields. Optional width and height request a projection. Each record contains `id`, `camera_id`, `name`, `type`, `points`, `color`, `visible`, `enabled`, `created_at` and `updated_at`. Points are normalized pairs in [0, 1]. New timestamps use UTC. Older records have no original creation time, so imported timestamps approximate the migration baseline.
- `POST /api/zones` requires the authenticated admin session and CSRF header. Send the camera ID, current integer revision, entire edited zone list and reference dimensions. Legacy callers may send pixel fields. Compatibility requests without a revision are serialized, but cannot detect an outdated client snapshot. The main editor always uses revisions.
- `config/zones_config.json` is authoritative after a source is saved. Schema version 3 is written lazily. The original disk configuration was left untouched during testing. No SQL schema change was necessary. Cooperating processes on the same host use an adjacent OS lock and check the file version on reads. Camera ownership and history are still process-local, so keep one active camera owner. Use the API for changes. See the [reliability report](RELIABILITY.md) for rollout and replication constraints.
- The earlier 64-vertex safety bound is used for each polygon. The old 32-polygon disposal limit is removed. Each no-parking record can optionally set `dwell_seconds` from 1 to 86400. Leave **Stationary seconds** blank for the server default. The full interval requires a stable vehicle ground point. The configured action profile supports a single complete view only. Multiple, partial and authorized areas use existing spatial and temporal checks. Authorized disposal, exclusion and permitted collection rules take precedence over monitored disposal. Existing garbage alone is insufficient.
- Direct custom paths and registered cameras have distinct identities. Prefer the registered tile for repeat use. Exact demo paths are recognized in the local file selector. A changed URL, including a changed query, creates a different direct identity. A camera moved to a different physical viewpoint, cropped by the camera, or reassigned to different footage under the same registry ID needs recalibration.

## Original verification before the [reliability follow-up](RELIABILITY.md)

Test tools used isolated credentials, camera registries, zone copies, evidence and logs. Screenshots contain research imagery and synthetic test zones and stay in the ignored local output folder.

| Check | Observed result |
|---|---|
| `python -B -m unittest discover` | 73 passed including seven new geometry and migration tests |
| `python -B test_pipeline.py` | 102 passed, zero failures |
| `python -B -m tests.zone_integration` | Passed real login, role and CSRF checks, invalid geometry, concurrent writers, injected storage failure, logout/login, per-file identity, fresh Python process restart and empty deletions. Controlled tracks exercised independent dwell, overlap, disabled zones, live removal and permitted disposal. |
| `python -B -m tests.zone_browser` | Chrome and Node CDP passed all six tile selections, both native dimensions, drawing and editing, resize at DPR 1.5, native fullscreen, navigation, reload, deletion, failure recovery, paused snapshot transport and active AI toggles. |
| `python -B -m tests.smoke --video videos/demo_videos/garbage_throwing/garbage_throwing_02.mp4` | Decoded 1080p, ran the detector pair and ByteTrack on six frames, verified login, pages, APIs, templates and 23 assets. |

Use the standard `.venv` Python for unit, pipeline and smoke checks. The browser and integration runs used `.venv-garbage-gpu` Python, Node 22 and installed Chrome. Run commands from the project root. The browser fixture expects the six local registered demos in their original configuration.

### Local detection replay

The isolated test duplicated each source's existing polygon with a new ID through the API. It decoded 2,142 frames, processed 721 at approximately 10 Hz with media timestamps and did not loop. The results matched the previous sampled single-zone replay. Commands use the local helper in the ignored output folder.

```powershell
.\.venv-garbage-gpu\Scripts\python.exe -B -m outputs.zone_upgrade.replay multi
.\.venv-garbage-gpu\Scripts\python.exe -B -m outputs.zone_upgrade.replay action
```

| Source | Observed outcome |
|---|---|
| Sidewalk toss | No default shadow proposal. Separate action profile missed. |
| Bags by the kerb | No default shadow proposal. Separate original full-view action configuration produced a pending review at 7.83 s with a stable zone ID. Buffered evidence decoded. Post-roll was truncated. |
| Warehouse entry | One alert at 5.005 s |
| Corridor entry | One alert at 4.667 s |
| Blue car | One alert at 9.8 s. Existing stationary logic counts slow movement early. |
| Green truck | Missed. Earlier diagnostics showed intermittent vehicle detection. |

All three zone-alert snapshots returned HTTP 200 and decoded. No duplicate alerts appeared in the overlap run. The optional action trial used the original full-frame zones separately. These short development examples cannot establish deployment accuracy or legal restrictions. The default disposal warm-up and post-event windows exceed these clips' duration. No models or thresholds were changed. A local camera worker supplied the live-frame transport test. External CCTV availability and long-running network behavior were not verified.

### Files and rollback

Updated `backend/dashboard.py`, `backend/camera_manager.py`, `garbage_monitoring/config.py`, `garbage_monitoring/pipeline.py`, `garbage_monitoring/web.py`, `frontend/templates/index.html`, `frontend/templates/_wall.html`, `frontend/static/js/dashboard.js`, `frontend/static/js/sources.js`, `frontend/static/js/wall.js`, `frontend/static/js/zones.js` and `docs/CONSOLE.md`. Added `backend/zones.py`, `frontend/static/css/zones.css`, `tests/test_zones.py`, `tests/zone_integration.py`, `tests/zone_browser.py`, `tests/zone_browser.cjs` and this guide.

The local backup is `outputs/zone_upgrade/before.zip`. Stop the server and preserve the current JSON separately before rollback. Extract the archive to a separate folder and compare the updated files listed above before restoring. Earlier readers only understand one polygon per category. Keep a copy of any v3 edits. Original footage, credentials, model files and evidence are outside this archive. Screenshots are `wall.png`, `editor.png`, `page.png`, `corridor.png` and `fullscreen.png` under `outputs/zone_upgrade/`.

**Manual check needed.** The old `cam_id_jogja_wirosaban` trespassing boundary crosses itself. Select it, click **Preview uncrossed boundary** and compare against a current frame. Undo or cancel keeps the stored geometry. Only save after confirming the new coverage. A source with an invalid legacy boundary needs correction before the next full save. The old `cam_kr_spatic_46` adjacent duplicate vertex is normalized automatically. Neither change assigns an unverified physical boundary.
