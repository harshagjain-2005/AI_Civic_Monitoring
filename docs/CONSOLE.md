# CivicGuard AI console

CivicGuard helps an operator watch municipal cameras, review possible littering, trespassing and parking violations, and inspect the saved evidence. Administrators also manage sources, AI capacity, detection boundaries and accounts. The design assumes a shared monitoring environment with long desktop sessions and occasional phone checks. These assumptions come from the application and its permissions. Operator interviews are still needed to validate them.

![Overview with six demonstration camera tiles, local telemetry and incident counts](console/wall-demo.webp)

**Demonstration images.** All captures in this guide use a temporary installation. Two local sample clips repeat across six camera slots. The 53 incident records, timestamps, risk scores and test users are fixtures. The sign-in artwork is an original generated illustration. None of these images documents a real violation or measures model accuracy.

## Start locally

Use the existing project environment and model files. For a fresh environment, follow the [README setup](../README.md) and install the project requirements first. There is no frontend build or external font service.

On a first installation only, create an administrator and enter the password when prompted.

```powershell
.\.venv\Scripts\python.exe create_user.py --username admin --role admin
```

From the repository root, run the canonical Flask application.

```powershell
.\.venv\Scripts\python.exe dashboard_pro.py
```

Open [the console](http://127.0.0.1:5000) and sign in. Existing users keep their accounts. For an offline demonstration, use **Live view → Video File** with a local file under `videos/` or configure a file through **Manage cameras**. Use an isolated copy of the configuration and storage when rehearsing edits. The application writes real settings and incident records when run normally.

[Light camera wall](console/wall-light.webp) · [Dark analytics](console/analytics-dark.webp) · [Light analytics](console/analytics-light.webp) · [Phone analytics](console/analytics390.webp)

[Desktop sign-in](console/login1440.webp) · [Phone sign-in](console/login390.webp) · [Phone ledger](console/violations390.webp) · [Tablet analytics](console/analytics768.webp)

## Where to work

| Destination | Task and interaction |
| --- | --- |
| Overview · `#dashboard` | Check camera availability and AI capacity, assign cameras to the personal wall, change layout or expand a feed. The tile label distinguishes playback, preview and inference. |
| Live view · `#live` | Inspect the selected feed. Administrators can control registered cameras or direct sources. Check source status before starting or stopping processing. |
| Violations · `#violations` | Filter the newest 50 records by camera, category, server day or high risk. Search by ID, sort results, inspect a record or export matching rows to CSV. |
| Evidence Dossier · `#evidence` | Inspect the latest 12 saved frames per category. Enlarge the image and move between frames with the arrow keys. |
| Analytics & Risk · `#analytics` | Review all-history totals. Open **View data** for chart values or select a category, camera or risk segment to inspect recent matches. Older incidents can contribute to the chart without appearing in the recent list. |
| Zone Configuration · `#zones` | Administrators choose a camera with a frame, edit the two supported polygons and save the changes together. |
| System Status · `#system` | Inspect source and processing diagnostics, including the current operating state. |
| User Management · `/admin/users` | Administrators manage accounts. Users can change their own password from the account menu at `/account/password`. Forgotten passwords still require administrator assistance. |

### Read the wall and analytics

The six squares beside **Camera wall** follow the saved slots in numerical order, including slots currently outside the selected layout. Hover over a square for its slot number and state. Each tile also spells out its status. The number beside a camera’s clock counts matches in the latest 50 records. The percentages in the strip below the wall use all verified incidents as the denominator. Today and high risk can overlap the three categories.

![Analytics with category totals, risk percentages, daily volume and high-risk counts by camera](console/analytics-dark.webp)

In **Analytics & Risk**, the ring compares category shares and the risk bars show each tier’s percentage of verified incidents. The daily chart shows days with dated records and labels short series directly. Use **View data** for exact dates, including undated records when present. Camera bars scale against the busiest source. The pink segment shows how many of that camera’s incidents were high risk. The eight busiest sources appear in the ranking, and **View data** includes every source.

### Follow an incident across the wall and ledger

Select the clock on a tile to open that camera's recent records. Select an ID to inspect the original saved frame, time, confidence and other available evidence. The inspector shows **up to five incidents from the same camera within the current results**. Pick a thumbnail to compare events, or use Previous and Next to traverse the filtered list. The open review keeps its ordering stable as updates arrive. Close the inspector to resume work with the same filters.

![Incident inspector with same-camera thumbnails and the filtered ledger behind it](console/drawer.webp)

This interaction addresses a specific monitoring problem. An operator can compare repeated activity at one location without reconstructing a search or mistaking the current feed for a historical frame. The thumbnails share a camera and filter scope. They imply no automatic identity match or causal relationship.

### Configure zones

Use the layers button on an Overview tile or open **Zone Configuration**. Check the selected camera, pause the preview, and choose **Draw zone**. Select its type, place at least three points and press **Finish**. Repeat for additional areas and choose **Save changes**. Drag vertices to edit a zone or drag inside to reposition it. **Enabled** controls inference and **Visible** controls display. See the [zone editor guide and verification report](ZONE_CONFIGURATION.md) for the complete workflow, persistence and rollback.

## Research and design decisions

The review used public product documentation. The trade-offs below are design judgments based on documented interactions, with no claims of hands-on competitor testing.

| Reference | What informed this console |
| --- | --- |
| [Frigate Live View](https://docs.frigate.video/usage/live/) | A camera-first view and nearby alerts shorten the path from watching to review. A camera clock takes the operator directly to relevant incidents. |
| [Verkada camera grids](https://help.verkada.com/verkada-cameras/video-streaming-and-sharing/live-streaming/grids) | A personal grid supports repeat shifts. The design retains the existing saved layout and makes permission boundaries visible. |
| [AXIS Camera Station Pro](https://help.axis.com/en-us/axis-camera-station-pro) | Split views put camera identity and tools close to the image. A hover-only action would be difficult to discover on touchscreens, so the tile keeps an action strip. |
| [Milestone XProtect search results](https://doc.milestonesys.com/xprotect/xprotect-smart-client/2026r2u1/en/investigate-your-search-results) | Moving between results and detail is central to investigation. A drawer retains the surrounding list, with a second level for close inspection. |
| [UniFi Protect zones](https://help.ui.com/hc/en-us/articles/360056987954-UniFi-Protect-Manage-Camera-Zones) | Spatial configuration belongs to a specific camera. The editor requires its own image and maps saved coordinates onto that frame. |
| [Grafana dashboard controls](https://grafana.com/docs/learning-hub/intro-to-dashboards/02-what-a-dashboard-is-for/03-indicators-and-controls-on-a-dashboard/) | Scope and refresh state affect how people read a number. All-history analytics, daily counts and recent search results each state their scope. |

Three visual approaches were considered. A restrained operations console left the most room for footage and made dense lists easy to scan. A futuristic heads-up display made system activity prominent but covered the image and competed with warning colors. An editorial city photograph established a sense of place but distracted from evidence. The working views use the restrained approach, with a city image confined to sign-in. A shield with a focus mark connects both.

## Design system and interaction

- **Color.** The dark theme pairs charcoal `#0d0d12` with raised surfaces `#1b1b24` and soft white text `#f7f7fc`. The light theme uses `#f5f5fa` with white panels and ink `#191927`. Primary actions use indigo `#6051df`. Green, amber and rose indicate live, connecting and error states alongside text labels. The chart palette uses violet for littering, coral for trespassing and blue for parking. The light theme deepens each chart color for contrast. Dark, Light and System persist locally.
- **Type and spacing.** Locally served Inter handles labels and headings. JetBrains Mono distinguishes timestamps, IDs and telemetry. The spacing scale is 4, 8, 16, 24 and 32 px. Corners use 7, 11 and 14 px. The page gutter adapts from 16 to 36 px.
- **Components.** Reuse the SVG symbols, icon buttons, labeled inputs, status chips, camera tiles, metric strips, filter controls, record rows, dialogs, inspector, image viewer and notifications. [Tokens](../frontend/static/css/tokens.css) define values, [components](../frontend/static/css/components.css) define shared controls, and [console styles](../frontend/static/css/console.css) adapt the workspace. Jinja partials keep the wall, telemetry, evidence and ledger separate.
- **Responsive behavior.** A 232 px navigation column becomes a 68 px rail at 1024 px and a menu at 760 px. Telemetry moves under the wall on smaller screens. Record rows reflow at 980 px, and search stays available in the mobile ledger. Sign-in crops the aerial image into a shallow header on phones.
- **Keyboard and motion.** Use `/` for search outside editable controls, Tab and Shift+Tab to navigate, and Escape to dismiss the uppermost overlay. Closing a dialog restores focus to its trigger. The [W3C modal dialog pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) guided keyboard behavior. Controls use short 160 ms transitions and charts use 180 ms motion with reduced-motion handling.
- **Feedback and recovery.** Loading and offline feeds retain the camera identity. Empty searches offer filter clearing. Failed refreshes show interrupted updates and recover after a successful response. Save feedback distinguishes success from failed persistence. Session expiry funnels simultaneous failures into one sign-in redirect.

## Integration and limits

**Existing services.** Flask, Jinja, SQLite authentication and layouts, role checks, CSRF protection, camera registry, MJPEG, inference, tracking, evidence storage and analytics remain in place. The redesign leaves model thresholds and classification behavior unchanged.

**Browser changes.** The responsive shell, themes, camera-to-ledger links, review sequence, filtering, CSV generation and chart disclosures use the existing data. Local fonts, a sign-in-only WebP, deferred images and on-demand snapshots limit unnecessary work. Source and wall scripts coordinate preview updates and direct video processing.

**Server changes.** In [backend/dashboard.py](../backend/dashboard.py), page data includes the server date for Today and source state includes `direct_source_running` to keep active direct processing connected. A named snapshot request cannot borrow another camera's frame. The zone endpoint supports dimensions for projecting normalized points, and publishes edits only after a successful atomic write. This prevents misaligned polygons and false confirmations.

**Future work.** Full-history filtered export would require server-side filtering and paging. Cross-camera tracking, automated case linking, password self-service and new privacy masking are outside this update.

## Verification · 19 December 2026

Run the isolated project regression suite with `.\.venv\Scripts\python.exe test_pipeline.py`. Browser checks used a temporary Flask instance, local clips, synthetic data and temporary users. The browser harness and its npm dependencies were kept outside the application.

| Check | Observed result |
| --- | --- |
| Python regression | **102 passed, 0 failed**. Four added checks cover rendered controls and telemetry, camera-specific snapshot failure, zone projection and failed-write recovery. |
| Static checks | Python compilation, syntax checks for six JavaScript modules and whitespace checks passed for the implementation. |
| Responsive scan | Headless Chrome at 320, 375, 390, 768, 1024, 1440 and 1920 px. Eleven surfaces including sign-in, seven working views, users, password and a deliberate 404. No document overflow or uncaught page errors in 77 combinations. |
| Accessibility scan | axe-core with WCAG 2 A, 2 AA, 2.1 AA and 2.2 AA tags reported zero violations in the scanned states at 375, 390, 1440 and 1920 px. Automated coverage cannot establish conformance. |
| Interaction checks | Admin and operator login, six tiles, pause/resume, layout changes, camera expansion, direct video inference start/stop, incident search and inspection, nested zoom, CSV download, chart navigation, keyboard zone editing, phone menus, theme persistence, interrupted polling, recovery and expiry passed. |
| Local performance | The final wall smoke run recorded 1.71 s largest contentful paint and 0.0083 cumulative layout shift. One earlier run reached 2.94 s. These local measurements vary with decoding and machine load. Field vitals and interaction latency remain unmeasured. |

The palette review also exercised empty analytics, a 30-day series and 12 cameras with long names at 320 px. The refinement pass addressed cramped phone records, camera labels and controls, overlay focus, stale selection during refresh, recovery after network errors and duplicate redirects on expiry. Before rollout, test real stream capacity, remote HLS and USB capture on the intended hardware, then check physical touch devices, additional browsers and screen readers. No accuracy evaluation or production deployment was performed.
