// ==========================================================================
// CivicGuard AI — 6-Tile Overview Camera Wall & Multi-Camera Controller
// ==========================================================================
(function () {
  "use strict";

  const CG = (window.CivicGuard = window.CivicGuard || {});
  const wallRoot = document.getElementById("camera-wall-root");
  const wallGrid = document.getElementById("wall-grid");
  if (!wallRoot || !wallGrid) return;

  const isAdmin = !!(CG.bootstrap && CG.bootstrap.isAdmin);
  const bootWall = (CG.bootstrap && CG.bootstrap.wall) || {};

  let cameras = Array.isArray(bootWall.cameras) ? bootWall.cameras : [];
  let prefs = bootWall.prefs || { layout: "3x2", slots: [], monitored_camera_id: "", auto_focus: true };
  let monitoredId = bootWall.monitoredCameraId || prefs.monitored_camera_id || "";
  let maxAnalyzed = Number(bootWall.maxAnalyzedCameras || 2);
  let activeAiIds = cameras.filter((c) => c.is_ai).map((c) => c.id);
  function monitoringLabel(cam) {
    if (!cam.is_ai) return "PREVIEW";
    if (cam.ai_state === "active") return "AI ACTIVE";
    return cam.ai_state === "queued" ? "AI QUEUED" : "AI UNAVAILABLE";
  }

  const tiles = Array.from(wallGrid.querySelectorAll(".wall-tile"));
  const pausedSlots = new Set();
  const visibleSlots = new Set([0, 1, 2, 3, 4, 5]);
  const lastFetchedSeq = new Map();
  const pendingSwitchingSlots = new Set();
  const slotObjectUrls = new Map();
  const inFlightSnaps = new Set();
  const MAX_CONCURRENT_SNAPS = 3;

  let lastFocusHighlightTs = 0;
  let lastSeenWallEventId = (CG.bootstrap && CG.bootstrap.initialEventId) || 0;
  let expandModalCamId = "";
  let dragFromSlot = null;

  function camById(id) {
    return cameras.find((c) => c.id === id) || null;
  }

  CG.getCamera = camById;

  function formatUptime(sec) {
    const s = Math.max(0, Math.floor(Number(sec || 0)));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    const p = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${h}h ${p(m)}m ${p(r)}s` : `${m}m ${p(r)}s`;
  }

  function showBannerToast(msg, isError) {
    const registryMessage = document.querySelector("#camera-registry-modal:not(.hidden) #reg-test-result");
    if (registryMessage) {
      registryMessage.className = "callout " + (isError ? "callout-error" : "callout-success");
      registryMessage.textContent = msg;
      return;
    }
    const banner = document.getElementById("wall-violation-banner");
    if (banner) {
      banner.textContent = msg;
      banner.className = "wall-violation-banner" + (isError ? " cat-trespassing" : "");
      banner.classList.remove("hidden");
      clearTimeout(banner._hideTimer);
      banner._hideTimer = setTimeout(() => banner.classList.add("hidden"), 5500);
    }
  }

  // ---------- 1. Slim Overview Clock & Real Sparkline ----------
  const clockEl = document.getElementById("wall-strip-clock");
  const dateEl = document.getElementById("wall-strip-date");
  function tickStripClock() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    if (clockEl) clockEl.textContent = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
    if (dateEl) dateEl.textContent = d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  }
  tickStripClock();
  setInterval(tickStripClock, 1000);

  function updatePauseAllLabel() {
    const pauseAllBtn = document.getElementById("btn-wall-pause-all");
    if (!pauseAllBtn) return;
    const lbl = pauseAllBtn.querySelector("span");
    const allPaused = pausedSlots.size >= tiles.length;
    if (lbl) lbl.textContent = allPaused ? "Resume all" : "Pause all";
  }

  function renderTelemetryStrip(telemetry) {
    const assigned = (prefs.slots || []).filter(Boolean);
    CG.wallOnlineCount = assigned.filter(id => camById(id)?.status === "LIVE").length;
    const onlineEl = document.getElementById("wall-strip-online");
    const monEl = document.getElementById("wall-strip-monitored");
    const aiEl = document.getElementById("wall-strip-ai-budget");
    const dotsEl = document.getElementById("wall-budget-dots");
    const upEl = document.getElementById("wall-strip-uptime");
    const resEl = document.getElementById("wall-strip-resources");
    const sparkEl = document.getElementById("wall-cpu-spark");

    if (onlineEl) onlineEl.textContent = `${CG.wallOnlineCount} / ${assigned.length}`;
    if (monEl) {
      const mc = camById(monitoredId);
      monEl.textContent = mc?.is_ai ? `${monitoringLabel(mc)} · ${mc.name}` : "Wall previews";
    }
    if (aiEl) aiEl.textContent = `${activeAiIds.length} / ${maxAnalyzed}`;
    if (dotsEl) {
      let html = "";
      for (let i = 0; i < maxAnalyzed; i++) {
        html += `<span class="budget-dot ${i < activeAiIds.length ? "is-used" : ""}"></span>`;
      }
      dotsEl.innerHTML = html;
    }

    const hdrPill = document.getElementById("header-status-pill");
    const hdrDot = document.getElementById("header-status-dot");
    const hdrText = document.getElementById("header-status-text");
    if (!CG.wallOnlineCount && hdrText?.textContent.includes("/")) {
      hdrPill.className = "header-status-pill is-offline";
      hdrText.textContent = "STANDBY";
      hdrDot.className = "status-dot";
    }
    if (hdrPill && hdrText && CG.wallOnlineCount > 0) {
      hdrPill.className = "header-status-pill is-live";
      if (hdrDot) hdrDot.className = "status-dot is-live";
      hdrText.textContent = `ONLINE · ${CG.wallOnlineCount}/${assigned.length}`;
    }

    if (telemetry) {
      if (upEl) upEl.textContent = formatUptime(telemetry.uptime_seconds);
      if (resEl) {
        if (telemetry.cpu_percent !== null && telemetry.cpu_percent !== undefined) {
          const fpsTxt = telemetry.aggregate_ai_fps ? ` · ${telemetry.aggregate_ai_fps} FPS` : "";
          resEl.textContent = `CPU ${telemetry.cpu_percent}% · ${telemetry.rss_mb || "—"} MB${fpsTxt}`;
        } else {
          resEl.textContent = "—";
        }
      }
      if (sparkEl && Array.isArray(telemetry.history)) {
        const pts = telemetry.history.map((h) => h.cpu).filter((v) => typeof v === "number");
        if (pts.length >= 2) {
          const w = 72;
          const h = 24;
          const step = w / (pts.length - 1);
          const coords = pts.map((v, i) => {
            const x = (i * step).toFixed(1);
            const y = (h - Math.min(100, Math.max(0, v)) / 100 * (h - 4) - 2).toFixed(1);
            return `${x},${y}`;
          }).join(" ");
          sparkEl.innerHTML = `<polygon fill="var(--accent-bg)" points="0,24 ${coords} 72,24"/>
            <polyline fill="none" stroke="var(--accent)" stroke-width="1.8" stroke-linejoin="round" points="${coords}"/>`;
        } else {
          sparkEl.innerHTML = "";
        }
      }
    }
  }

  // ---------- 2. Sync Camera Pickers & External Dropdowns ----------
  function syncCameraSelectors() {
    const slots = prefs.slots || [];
    const camSig = JSON.stringify(cameras.map(c => [c.id, c.name, c.source_type, c.status, c.running]));
    tiles.forEach((tile, idx) => {
      const picker = tile.querySelector('[data-role="tile-picker"]');
      if (!picker) return;
      const curVal = slots[idx] || "";
      if (document.activeElement === picker) return;
      if (picker.dataset.sig === camSig) {
        if (picker.value !== curVal) picker.value = curVal;
        return;
      }
      picker.dataset.sig = camSig;
      picker.innerHTML = '<option value="">No camera assigned</option>';
      cameras.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        const typeTag = c.source_type === "webcam" ? "[CAM]" : c.source_type === "stream" ? "[NET]" : "[CLIP]";
        const stTag = c.running ? "LIVE" : (c.status === "VIDEO_MISSING" ? "MISSING" : c.status);
        opt.textContent = c.name;
        opt.title = `${typeTag} ${c.location || c.name} · ${stTag}`;
        if (c.id === curVal) opt.selected = true;
        picker.appendChild(opt);
      });
    });

    const idSig = JSON.stringify(cameras.map(c => [c.id, c.name]));
    ["violations-camera-filter", "evidence-camera-filter"].forEach((id) => {
      const sel = document.getElementById(id);
      if (!sel || document.activeElement === sel || sel.dataset.sig === idSig) return;
      sel.dataset.sig = idSig;
      const prev = sel.value;
      sel.innerHTML = '<option value="all">All Cameras</option>';
      cameras.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = c.name;
        sel.appendChild(opt);
      });
      {
        const leg = document.createElement("option");
        leg.value = "_unrecorded";
        leg.textContent = "Legacy / Unrecorded";
        sel.appendChild(leg);
      }
      if (Array.from(sel.options).some((o) => o.value === prev)) {
        sel.value = prev;
      }
    });
  }

  // ---------- 3. Render 6 Tiles (Clean Frosted Chrome & Calm Standby State) ----------
  function statusDotClass(cam, hasCamera) {
    if (!hasCamera) return "status-dot is-empty";
    const s = String(cam.status || "OFFLINE").toUpperCase();
    if (s === "LIVE" && cam.running) return "status-dot is-live";
    if (s === "CONNECTING" || s === "RECONNECTING") return "status-dot is-connecting";
    if (s === "BLOCKED") return "status-dot is-blocked";
    return "status-dot is-error";
  }

  function updateZoneWarning() {
    const warnEl = document.getElementById("wall-zone-warning");
    const txtEl = document.getElementById("wall-zone-warning-text");
    if (!warnEl) return;
    const mc = monitoredId ? camById(monitoredId) : null;
    if (mc && mc.running && mc.is_ai && mc.zones_configured === false) {
      if (txtEl) {
        txtEl.textContent = `${mc.name} checks for littering only. Set zones to enable trespassing and parking alerts.`;
      }
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }
  }

  // Count the same records the camera history action can actually open.
  let recentCounts = new Map();
  function updateHistoryButton(tile) {
    const btn = tile.querySelector('[data-action="history"]');
    const count = recentCounts.get(tile.dataset.cameraId) || 0;
    const label = btn.querySelector(".history-count");
    label.hidden = !tile.dataset.cameraId;
    label.textContent = String(count);
    btn.title = tile.dataset.cameraId
      ? `Review camera incidents · ${count} in the latest 50`
      : "Review camera incidents";
    btn.setAttribute("aria-label", btn.title);
  }
  CG.updateCameraCounts = function () {
    recentCounts = new Map();
    document.querySelectorAll("#violations-table tr[data-camera]").forEach(row => {
      const id = row.dataset.camera;
      recentCounts.set(id, (recentCounts.get(id) || 0) + 1);
    });
    tiles.forEach(updateHistoryButton);
  };
  CG.updateCameraCounts();

  const wallMap = document.getElementById("wall-map");
  function renderTiles() {
    const layout = prefs.layout || "3x2";
    wallGrid.className = "wall-grid layout-" + layout;
    document.querySelectorAll("[data-wall-layout]").forEach(btn => {
      const active = btn.dataset.wallLayout === layout;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const feedLabels = [];
    document.getElementById("wall-autofocus-chk").checked = !!prefs.auto_focus;
    const slots = prefs.slots || [];
    tiles.forEach((tile, idx) => {
      const camId = slots[idx] || "";
      if (tile.dataset.cameraId !== camId) {
        const previous = tile.querySelector('[data-role="tile-img"]');
        previous.removeAttribute("src");
        previous.classList.add("hidden");
        if (slotObjectUrls.has(idx)) URL.revokeObjectURL(slotObjectUrls.get(idx));
        slotObjectUrls.delete(idx);
        lastFetchedSeq.delete(camId);
      }
      if (tile.dataset.cameraId !== camId) {
        tile.dataset.cameraId = camId;
        updateHistoryButton(tile);
      }
      const cam = camId ? camById(camId) : null;
      const isPaused = pausedSlots.has(idx);
      const isSwitching = pendingSwitchingSlots.has(idx);
      const signal = !cam || isPaused ? "status-dot is-empty"
        : isSwitching ? "status-dot is-connecting" : statusDotClass(cam, true);
      const cell = wallMap.children[idx];
      cell.className = signal;
      cell.title = `${idx + 1} · ${!cam ? "Unassigned" : isPaused ? "Paused" : isSwitching ? "Switching" : cam.status}`;
      feedLabels.push(cell.title);


      tile.classList.toggle("is-monitored", !!(cam && (cam.is_monitored || cam.id === monitoredId)));

      const dotEl = tile.querySelector('[data-role="tile-dot"]');
      const demoBadge = tile.querySelector('[data-role="tile-demo-badge"]');
      const stTxtEl = tile.querySelector('[data-role="tile-status-text"]');
      const badgeEl = tile.querySelector('[data-role="tile-mode-badge"]');
      const imgEl = tile.querySelector('[data-role="tile-img"]');
      const native = CG.demoPlayback.sync(imgEl, overviewIsVisible() && !isPaused && !isSwitching ? cam : null);
      const phEl = tile.querySelector('[data-role="tile-placeholder"]');
      const phTitle = tile.querySelector('[data-role="placeholder-title"]');
      const phSub = tile.querySelector('[data-role="placeholder-sub"]');
      const phActions = tile.querySelector('[data-role="placeholder-actions"]');
      const hudBottom = tile.querySelector('[data-role="tile-hud-bottom"]');
      const resEl = tile.querySelector('[data-role="tile-res"]');
      const fpsEl = tile.querySelector('[data-role="tile-fps"]');
      const tsEl = tile.querySelector('[data-role="tile-ts"]');
      const pauseBtn = tile.querySelector('[data-action="pause"]');
      const aiBtn = tile.querySelector('[data-action="toggle-ai"]');
      const picker = tile.querySelector('[data-role="tile-picker"]');

      picker.title = cam ? [cam.name, cam.location, cam.agency, cam.public_notice].filter(Boolean).join(" · ") : "Choose a camera";
      tile.setAttribute("aria-label", `Camera ${idx + 1}. ${cam?.name || "Unassigned"}`);
      tile.querySelectorAll("[data-action]").forEach(btn => {
        btn.disabled = !cam || (btn.dataset.action === "snapshot" && cam.status !== "LIVE");
      });
      tile.querySelector('[data-role="zone-count"]').textContent = cam ? cam.zone_count ?? 0 : "";
      pauseBtn.setAttribute("aria-pressed", String(isPaused));
      aiBtn?.setAttribute("aria-pressed", String(!!cam?.is_ai));
      if (picker && picker.value !== camId) picker.value = camId;
      if (pauseBtn) pauseBtn.classList.toggle("is-active", isPaused);

      if (!cam) {
        if (dotEl) dotEl.className = "status-dot is-empty";
        if (demoBadge) demoBadge.classList.add("hidden");
        if (stTxtEl) stTxtEl.textContent = "EMPTY";
        if (badgeEl) {
          badgeEl.textContent = "UNASSIGNED";
          badgeEl.className = "wall-mode-badge is-preview";
        }
        if (imgEl) imgEl.classList.add("hidden");
        if (hudBottom) hudBottom.classList.add("hidden");
        if (phEl) {
          phEl.classList.remove("hidden", "is-connecting");
          if (phTitle) phTitle.textContent = "No camera assigned";
          if (phSub) phSub.textContent = "Choose a camera above";
          if (phActions) { phActions.replaceChildren(); delete phActions.dataset.state; }
        }
        if (aiBtn) aiBtn.classList.remove("is-active");
        return;
      }

      if (dotEl) dotEl.className = signal;
      if (demoBadge) {
        demoBadge.classList.toggle("hidden", !cam.is_demo_footage);
      }

      const st = String(cam.status || "OFFLINE").toUpperCase();
      if (stTxtEl) {
        stTxtEl.textContent = isSwitching
          ? "SWITCHING..."
          : isPaused
          ? "PAUSED"
          : st === "VIDEO_MISSING"
          ? "MISSING"
          : cam.is_demo_footage && st === "LIVE" ? "PLAYING" : st;
      }

      if (badgeEl) {
        if (cam.is_ai) {
          badgeEl.textContent = monitoringLabel(cam);
          badgeEl.className = "wall-mode-badge " + (cam.ai_state === "active" ? "is-ai" : "is-preview");
          badgeEl.title = cam.ai_state === "queued" ? "Waiting for the first inference" :
            cam.ai_state !== "active" ? "No recent successful inference. Check models and connection." :
            `${cam.ai_completed} calls completed · ${cam.ai_replaced} waiting frames replaced`;
        } else {
          badgeEl.textContent = "PREVIEW";
          badgeEl.className = "wall-mode-badge is-preview";
          badgeEl.title = "Preview only — Click tile to enable AI monitoring";
        }
      }
      if (aiBtn) aiBtn.classList.toggle("is-active", !!cam.is_ai);

      const isLive = cam.running && st === "LIVE" && !isPaused && !isSwitching;
      if (hudBottom) {
        hudBottom.classList.toggle("hidden", !isLive);
      }
      if (isLive) {
        if (resEl) resEl.textContent = cam.width && cam.height ? `${cam.width}×${cam.height}` : "";
        if (fpsEl) {
          fpsEl.textContent = native ? cam.playback.fps.toFixed(2)+" FPS source" : cam.actual_fps
            ? `${cam.actual_fps} FPS${cam.inference_ms ? ` · ${cam.inference_ms}ms` : ""}`
            : "";
        }
        if (tsEl && !native) tsEl.textContent = cam.frame_timestamp || "";
        const ready = native || (imgEl.complete && imgEl.naturalWidth > 0);
        phEl.classList.toggle("hidden", ready);
        phEl.classList.toggle("is-connecting", !ready);
        imgEl.classList.toggle("hidden", !ready);
        if (!ready) {
          phTitle.textContent = "Waiting for video…";
          phSub.textContent = "Requesting a frame from this camera";
          phActions.replaceChildren();
          delete phActions.dataset.state;
        }
      } else {
        if (imgEl && !isPaused) imgEl.classList.add("hidden");
        if (phEl) {
          phEl.classList.remove("hidden");
          const connecting = !isPaused && (isSwitching || st === "CONNECTING" || st === "RECONNECTING");
          phEl.classList.toggle("is-connecting", connecting);
          if (phTitle) {
            phTitle.textContent = isSwitching
              ? "Switching AI monitoring..."
              : isPaused
              ? "Preview paused"
              : st === "CONNECTING"
              ? "Connecting feed..."
              : st === "RECONNECTING"
              ? "Reconnecting stream..."
              : st === "BLOCKED"
              ? "Stream blocked"
              : st === "VIDEO_MISSING"
              ? "Video file not found"
              : st === "ERROR"
              ? "Connection unavailable"
              : cam.location || "Camera standby";
          }
          if (phSub) {
            phSub.textContent = isPaused
              ? "Tile paused to conserve bandwidth"
              : connecting && !cam.last_error ? "Waiting for the first frame"
              : cam.status_detail || cam.last_error || (cam.agency ? `${cam.agency} · Ready` : "Ready to stream");
          }
          const state = [cam.id, st, isPaused, isSwitching].join(":");
          if (phActions && phActions.dataset.state !== state) {
            phActions.dataset.state = state;
            phActions.innerHTML = "";
            if (isPaused) {
              const b = document.createElement("button");
              b.type = "button";
              b.className = "btn btn-sm btn-primary";
              b.textContent = "Resume";
              b.addEventListener("click", (e) => {
                e.stopPropagation();
                pausedSlots.delete(idx);
                updatePauseAllLabel();
                renderTiles();
                scheduleTileSnap(idx);
              });
              phActions.appendChild(b);
            } else if (isAdmin && !isSwitching && st !== "CONNECTING") {
              if (st === "ERROR" || st === "RECONNECTING" || st === "BLOCKED" || st === "VIDEO_MISSING") {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "btn btn-sm";
                btn.textContent = "Retry";
                btn.addEventListener("click", (e) => {
                  e.stopPropagation();
                  retryCamera(cam.id);
                });
                phActions.appendChild(btn);
              } else {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "btn btn-sm btn-primary";
                btn.textContent = "Start Preview";
                btn.addEventListener("click", (e) => {
                  e.stopPropagation();
                  startCamera(cam.id, "preview");
                });
                const aiStartBtn = document.createElement("button");
                aiStartBtn.type = "button";
                aiStartBtn.className = "btn btn-sm";
                aiStartBtn.textContent = "Enable AI";
                aiStartBtn.addEventListener("click", (e) => {
                  e.stopPropagation();
                  switchMonitoredCamera(cam.id, idx);
                });
                phActions.append(btn, aiStartBtn);
              }
            }
          }
        }
      }
    });
    updatePauseAllLabel();
    updateZoneWarning();
    wallMap.setAttribute("aria-label", "Wall slots. " + feedLabels.join(", "));
  }

  // ---------- 4. Concurrency-Bounded JPEG Scheduler ----------
  function overviewIsVisible() {
    const sec = document.getElementById("dashboard");
    return !!(sec && sec.classList.contains("active") && document.visibilityState === "visible");
  }

  async function fetchTileSnapshot(slotIdx) {
    if (inFlightSnaps.size >= MAX_CONCURRENT_SNAPS) return;
    if (!overviewIsVisible() || !visibleSlots.has(slotIdx) || pausedSlots.has(slotIdx)) return;

    const tile = tiles[slotIdx];
    if (tile && CG.demoPlayback.active(tile.querySelector('[data-role="tile-img"]'))) return;
    const camId = tile ? tile.dataset.cameraId : "";
    const cam = camId ? camById(camId) : null;
    if (!cam || !cam.running || cam.status !== "LIVE") return;

    const key = String(slotIdx);
    if (inFlightSnaps.has(key)) return;
    inFlightSnaps.add(key);

    try {
      const prevSeq = slotObjectUrls.has(slotIdx) ? lastFetchedSeq.get(camId) || 0 : 0;
      const url = `/api/cameras/${encodeURIComponent(camId)}/snapshot.jpg?seq=${prevSeq}&t=${Date.now()}`;
      const res = await CG.csrfFetch(url, { cache: "no-store" });
      if (res.status === 204) return;
      if (!res.ok) return;

      const seqHdr = res.headers.get("X-Frame-Seq");
      if (seqHdr) lastFetchedSeq.set(camId, Number(seqHdr) || prevSeq);

      const blob = await res.blob();
      if (tile.dataset.cameraId !== camId || pausedSlots.has(slotIdx)) return;
      const objUrl = URL.createObjectURL(blob);
      const imgEl = tile.querySelector('[data-role="tile-img"]');
      const phEl = tile.querySelector('[data-role="tile-placeholder"]');
      if (imgEl && !CG.demoPlayback.active(imgEl)) {
        const oldUrl = slotObjectUrls.get(slotIdx);
        slotObjectUrls.set(slotIdx, objUrl);
        imgEl.onload = () => {
          if (oldUrl && oldUrl !== objUrl) URL.revokeObjectURL(oldUrl);
          if (pausedSlots.has(slotIdx) || tile.dataset.cameraId !== camId) return;
          imgEl.classList.remove("hidden");
          if (phEl) phEl.classList.add("hidden");
        };
        imgEl.src = objUrl;
      } else {
        URL.revokeObjectURL(objUrl);
      }
    } catch (_) {
    } finally {
      inFlightSnaps.delete(key);
    }
  }

  function scheduleTileSnap(slotIdx) {
    fetchTileSnapshot(slotIdx);
  }

  let snapCursor = 0;
  setInterval(() => {
    if (!overviewIsVisible()) return;
    for (let step = 0; step < tiles.length; step++) {
      const idx = (snapCursor + step) % tiles.length;
      if (inFlightSnaps.size >= MAX_CONCURRENT_SNAPS) break;
      fetchTileSnapshot(idx);
    }
    snapCursor = (snapCursor + 1) % tiles.length;
  }, 180);

  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        const idx = Number(entry.target.dataset.slotIndex);
        if (entry.isIntersecting) visibleSlots.add(idx);
        else visibleSlots.delete(idx);
      });
    }, { threshold: 0.1 });
    tiles.forEach((t) => io.observe(t));
  }

  function needsCameraPreview() {
    return !document.hidden && !!document.querySelector("#live.active, #zones.active");
  }

  async function sendWallVisibility(visible) {
    const zoneId = document.querySelector("#zones.active #zone-camera-select")?.value;
    const selectedId = zoneId && zoneId !== "default" ? zoneId :
      document.getElementById("cctv-stream-img").dataset.boundCam || monitoredId || prefs.slots[0];
    try {
      await fetch("/api/wall/visibility", {
        method: "POST",
        keepalive: true,
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": CG.csrfToken(),
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify({ visible: !!visible, slots: needsCameraPreview()
          ? [selectedId]
          : prefs.slots || [] }),
      });
    } catch (_) {}
  }

  CG.onSectionChange = function (sectionKey) {
    const isDash = sectionKey === "dashboard" && !document.hidden;
    if (!isDash) {
      tiles.forEach(t=>CG.demoPlayback.dispose(t.querySelector('[data-role="tile-img"]')));
      if (expandModalCamId) closeExpandModal();
    }
    sendWallVisibility(isDash || needsCameraPreview());
    if (isDash) {
      refreshWallStatus();
      setTimeout(() => { if (overviewIsVisible()) refreshWallStatus(); }, 650);
      tiles.forEach((_, idx) => scheduleTileSnap(idx));
    }
  };

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      const visible = overviewIsVisible();
      sendWallVisibility(visible || needsCameraPreview());
      if (visible) {
        refreshWallStatus();
        tiles.forEach((_, idx) => scheduleTileSnap(idx));
      }
    } else {
      sendWallVisibility(false);
    }
  });

  window.addEventListener("pagehide", () => sendWallVisibility(false));

  // ---------- 5. Persistence & Wall APIs ----------
  async function persistWallPrefs(partial) {
    prefs = { ...prefs, ...partial };
    try {
      const res = await CG.csrfFetch("/api/wall/layout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(partial),
      });
      if (res.ok) {
        const d = await res.json();
        if (d.wall_prefs) prefs = d.wall_prefs;
      } else throw new Error("Could not save layout");
    } catch (_) {
      showBannerToast("Layout not saved. Reconnecting to your saved wall…", true);
      await refreshWallStatus();
    }
  }

  let wallRequest = 0;
  async function refreshWallStatus() {
    const request = ++wallRequest;
    try {
      const visParam = overviewIsVisible() ? "1" : "0";
      const res = await CG.csrfFetch("/api/wall/status?visible=" + visParam);
      if (!res.ok) return;
      const d = await res.json();
      if (!d.ok || request !== wallRequest) return;
      cameras = d.cameras || [];
      if (d.wall_prefs) prefs = d.wall_prefs;
      monitoredId = d.monitored_camera_id ?? monitoredId;
      maxAnalyzed = Number(d.max_analyzed_cameras || maxAnalyzed);
      activeAiIds = d.active_ai_ids || [];

      syncCameraSelectors();
      CG.syncZoneSources(cameras);
      renderTiles();
      renderTelemetryStrip(d.telemetry);

      if (d.last_event_id && d.last_event_id !== lastSeenWallEventId) {
        lastSeenWallEventId = d.last_event_id;
        if (d.active_event) CG.handleWallViolation(d.active_event);
      }
      if (expandModalCamId) updateExpandModalMeta();
    } catch (_) {}
  }

  setInterval(() => {
    if (document.visibilityState === "visible") refreshWallStatus();
    if (needsCameraPreview()) sendWallVisibility(true);
  }, 2000);

  CG.requestZonePreview = id => {
    if (document.querySelector("#zones.active")) sendWallVisibility(true);
    else if (!prefs.slots.includes(id) && isAdmin) startCamera(id, "preview");
  };
  CG.refreshZoneWall = refreshWallStatus;

  // ---------- 6. Camera Actions & Bulk Wall Actions ----------
  async function switchMonitoredCamera(camId, slotIdx) {
    if (!camId) return;
    if (!isAdmin) {
      openExpandModal(camId);
      return;
    }
    if (slotIdx !== undefined) pendingSwitchingSlots.add(slotIdx);
    renderTiles();
    try {
      const res = await CG.csrfFetch(`/api/cameras/${encodeURIComponent(camId)}/monitor`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const d = await res.json().catch(() => ({ ok: false, error: "Monitor switch failed." }));
      if (!res.ok || !d.ok) {
        showBannerToast(d.error || "Could not switch monitored camera.", true);
      } else {
        monitoredId = d.monitored_camera_id || camId;
        const liveImg = document.getElementById("cctv-stream-img");
        if (liveImg) {
          delete liveImg.dataset.boundCam;
          CG.syncLiveFeed?.(document.querySelector(".dashboard-section.active")?.id);
        }
        await refreshWallStatus();
        tiles.forEach((_, idx) => scheduleTileSnap(idx));
      }
    } catch (_) {
      showBannerToast("Network error while switching monitored camera.", true);
    } finally {
      if (slotIdx !== undefined) pendingSwitchingSlots.delete(slotIdx);
      renderTiles();
    }
  }

  async function startCamera(camId, mode, swapCameraId) {
    try {
      const res = await CG.csrfFetch(`/api/cameras/${encodeURIComponent(camId)}/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: mode || "preview", swap_camera_id: swapCameraId || null }),
      });
      const d = await res.json().catch(() => ({ ok: false }));
      if (res.status === 409 && d.active_ai_ids) {
        openSwapModal(camId, d.active_ai_ids);
        return;
      }
      if (!res.ok || !d.ok) {
        showBannerToast(d.error || "Could not start camera.", true);
      }
      await refreshWallStatus();
      tiles.forEach((_, idx) => scheduleTileSnap(idx));
    } catch (_) {
      showBannerToast("Connection error starting camera.", true);
    }
  }

  async function retryCamera(camId) {
    try {
      const res = await CG.csrfFetch(`/api/cameras/${encodeURIComponent(camId)}/retry`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const d = await res.json().catch(() => ({ ok: false }));
      if (!res.ok || !d.ok) showBannerToast(d.error || "Retry failed.", true);
      await refreshWallStatus();
    } catch (_) {
      showBannerToast("Retry request failed.", true);
    }
  }

  async function toggleCameraAi(camId, swapCameraId) {
    const cam = camById(camId);
    const nextEnabled = !(cam && cam.is_ai);
    try {
      const res = await CG.csrfFetch(`/api/cameras/${encodeURIComponent(camId)}/ai`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: nextEnabled, swap_camera_id: swapCameraId || null }),
      });
      const d = await res.json().catch(() => ({ ok: false }));
      if (res.status === 409 && d.active_ai_ids && d.active_ai_ids.length) {
        openSwapModal(camId, d.active_ai_ids);
        return;
      }
      if (!res.ok || !d.ok) {
        showBannerToast(d.error || "Could not toggle AI monitoring.", true);
      }
      await refreshWallStatus();
      tiles.forEach((_, idx) => scheduleTileSnap(idx));
    } catch (_) {
      showBannerToast("Error updating AI slot.", true);
    }
  }

  const startAllBtn = document.getElementById("btn-wall-start-all");
  if (startAllBtn) {
    startAllBtn.addEventListener("click", async () => {
      startAllBtn.disabled = true;
      pausedSlots.clear();
      const targets = (prefs.slots || [])
        .map((cid) => camById(cid))
        .filter((c) => c && !c.running);
      const responses = await Promise.all(
        targets.map((c) =>
          CG.csrfFetch(`/api/cameras/${encodeURIComponent(c.id)}/start`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ mode: "preview" }),
          }).catch(() => null)
        )
      );
      await refreshWallStatus();
      tiles.forEach((_, idx) => scheduleTileSnap(idx));
      const failed = responses.filter(response => !response?.ok).length;
      showBannerToast(failed ? `${failed} preview requests failed. Retry those cameras.` :
        targets.length ? "Preview requests sent." : "No offline cameras assigned.", !!failed);
      startAllBtn.disabled = false;
    });
  }

  const pauseAllBtn = document.getElementById("btn-wall-pause-all");
  if (pauseAllBtn) {
    pauseAllBtn.addEventListener("click", () => {
      if (pausedSlots.size >= tiles.length) {
        pausedSlots.clear();
        renderTiles();
        tiles.forEach((_, idx) => scheduleTileSnap(idx));
      } else {
        tiles.forEach((_, idx) => pausedSlots.add(idx));
        renderTiles();
      }
    });
  }

  // ---------- 7. Auto-Focus on Verified Violation ----------
  CG.handleWallViolation = function (ev) {
    if (!ev) return;
    const camId = ev.camera_id || monitoredId;
    const cat = ev.category || "trespassing";
    const cam = camById(camId);
    const label = ev.camera_name || (cam && cam.name) || "Active Camera";

    const banner = document.getElementById("wall-violation-banner");
    if (banner) {
      banner.textContent = ev.recorded ? `${ev.violation} DETECTED · ${label} · Recorded` :
        `${ev.violation} VERIFIED · ${label} (${ev.risk}/100)`;
      banner.className = `wall-violation-banner cat-${cat}`;
      banner.classList.remove("hidden");
      clearTimeout(banner._hideTimer);
      banner._hideTimer = setTimeout(() => banner.classList.add("hidden"), 8000);
    }

    if (!prefs.auto_focus) return;
    const now = Date.now();
    if (now - lastFocusHighlightTs < 12000) return;
    lastFocusHighlightTs = now;

    tiles.forEach((tile) => {
      if (tile.dataset.cameraId === camId) {
        const cls = `violation-pulse-${cat}`;
        tile.classList.remove("violation-pulse-garbage", "violation-pulse-trespassing", "violation-pulse-noparking");
        tile.classList.add(cls);
        setTimeout(() => tile.classList.remove(cls), 6500);
      }
    });
  };

  // ---------- 8. Tile Interactions, Drag-and-Drop Swap & Layouts ----------
  tiles.forEach((tile, idx) => {
    const picker = tile.querySelector('[data-role="tile-picker"]');
    if (picker) {
      picker.addEventListener("change", () => {
        const nextSlots = [...(prefs.slots || ["", "", "", "", "", ""])];
        while (nextSlots.length < 6) nextSlots.push("");
        nextSlots[idx] = picker.value || "";
        lastFetchedSeq.delete(picker.value);
        persistWallPrefs({ slots: nextSlots }).then(() => {
          renderTiles();
          scheduleTileSnap(idx);
        });
      });
    }

    const viewport = tile.querySelector('[data-role="tile-viewport"]');
    let clickTimer = null;
    if (viewport) {
      viewport.addEventListener("click", (e) => {
        if (e.target.closest(".wall-tile-footer") || e.target.closest("button") || e.target.closest("select")) return;
        const camId = tile.dataset.cameraId;
        if (!camId) return;
        clearTimeout(clickTimer);
        clickTimer = setTimeout(() => switchMonitoredCamera(camId, idx), 190);
      });
      viewport.addEventListener("dblclick", (e) => {
        if (e.target.closest(".wall-tile-footer") || e.target.closest("button") || e.target.closest("select")) return;
        e.preventDefault();
        clearTimeout(clickTimer);
        const camId = tile.dataset.cameraId;
        if (camId) openExpandModal(camId);
      });
    }

    tile.addEventListener("keydown", e => {
      if (e.target !== tile || !tile.dataset.cameraId) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openExpandModal(tile.dataset.cameraId);
      }
    });
    tile.addEventListener("click", (e) => {
      const actBtn = e.target.closest("[data-action]");
      if (!actBtn) return;
      e.stopPropagation();
      const action = actBtn.dataset.action;
      const camId = tile.dataset.cameraId;
      if (action === "zones") {
        if (camId) CG.openZoneEditor(camId);
      } else if (action === "pause") {
        if (pausedSlots.has(idx)) pausedSlots.delete(idx);
        else pausedSlots.add(idx);
        renderTiles();
        if (!pausedSlots.has(idx)) scheduleTileSnap(idx);
      } else if (action === "refresh") {
        if (!camId) return;
        const cam = camById(camId);
        if (isAdmin && cam && (!cam.running || cam.status !== "LIVE")) {
          retryCamera(camId);
        } else {
          lastFetchedSeq.delete(camId);
          scheduleTileSnap(idx);
        }
      } else if (action === "snapshot") {
        if (!camId) return;
        if (CG.demoPlayback.snapshot(tile.querySelector('[data-role="tile-img"]'))) return;
        window.open(`/api/cameras/${encodeURIComponent(camId)}/snapshot.jpg?download=1`, "_blank", "noopener");
      } else if (action === "toggle-ai") {
        if (camId) toggleCameraAi(camId);
      } else if (action === "history") {
        if (camId) CG.drillToViolations("all", camId);
      } else if (action === "expand") {
        if (camId) openExpandModal(camId);
      }
    });

    tile.addEventListener("dragstart", () => {
      dragFromSlot = idx;
    });
    tile.addEventListener("dragover", (e) => {
      e.preventDefault();
      tile.classList.add("is-drag-over");
    });
    tile.addEventListener("dragleave", () => tile.classList.remove("is-drag-over"));
    tile.addEventListener("drop", (e) => {
      e.preventDefault();
      tile.classList.remove("is-drag-over");
      if (dragFromSlot === null || dragFromSlot === idx) return;
      const nextSlots = [...(prefs.slots || ["", "", "", "", "", ""])];
      while (nextSlots.length < 6) nextSlots.push("");
      const tmp = nextSlots[dragFromSlot];
      nextSlots[dragFromSlot] = nextSlots[idx];
      nextSlots[idx] = tmp;
      dragFromSlot = null;
      persistWallPrefs({ slots: nextSlots }).then(() => {
        syncCameraSelectors();
        renderTiles();
        tiles.forEach((_, i) => scheduleTileSnap(i));
      });
    });
  });

  document.querySelectorAll("[data-wall-layout]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lay = btn.dataset.wallLayout || "3x2";
      document.querySelectorAll("[data-wall-layout]").forEach((b) => b.classList.toggle("active", b === btn));
      wallGrid.className = `wall-grid layout-${lay}`;
      persistWallPrefs({ layout: lay });
    });
  });

  const afChk = document.getElementById("wall-autofocus-chk");
  if (afChk) {
    afChk.addEventListener("change", () => {
      persistWallPrefs({ auto_focus: afChk.checked });
    });
  }

  const resetWallBtn = document.getElementById("btn-wall-reset");
  if (resetWallBtn) {
    resetWallBtn.addEventListener("click", async () => {
      if (!confirm("Replace your current wall layout with the six default cameras?")) return;
      resetWallBtn.disabled = true;
      try {
        const res = await CG.csrfFetch("/api/wall/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        const d = await res.json().catch(() => ({ ok: false }));
        if (res.ok && d.ok) {
          if (d.wall_prefs) prefs = d.wall_prefs;
          if (Array.isArray(d.cameras)) cameras = d.cameras;
          if (d.monitored_camera_id) monitoredId = d.monitored_camera_id;
          pausedSlots.clear();
          lastFetchedSeq.clear();
          syncCameraSelectors();
          renderTiles();
          tiles.forEach((_, idx) => scheduleTileSnap(idx));
          showBannerToast("Default 6 live cameras restored to wall.", false);
        } else {
          showBannerToast(d.error || "Could not reset wall layout.", true);
        }
      } catch (_) {
        showBannerToast("Network error resetting wall layout.", true);
      } finally {
        resetWallBtn.disabled = false;
      }
    });
  }

  const wallOpenZonesBtn = document.getElementById("btn-open-zones-from-wall");
  if (wallOpenZonesBtn) {
    wallOpenZonesBtn.addEventListener("click", () => {
      const navZones = document.querySelector('.nav-item[data-section="zones"]');
      if (navZones) navZones.click();
      if (monitoredId && typeof CG.selectZoneCamera === "function") {
        setTimeout(() => CG.selectZoneCamera(monitoredId), 60);
      }
    });
  }

  // ---------- 9. Expanded Lightbox Modal ----------
  const expandModal = document.getElementById("wall-expand-modal");
  const expandImg = document.getElementById("expand-mjpeg-img");
  const expandPh = document.getElementById("expand-placeholder");
  const expandTitle = document.getElementById("expand-modal-title");
  const expandDot = document.getElementById("expand-dot");
  const expandBadge = document.getElementById("expand-mode-badge");
  const expandMeta = document.getElementById("expand-meta-line");
  const expandOpenLive = document.getElementById("expand-open-live");
  const expandSnapBtn = document.getElementById("expand-snapshot-btn");
  const expandMonBtn = document.getElementById("expand-monitor-btn");

  function updateExpandModalMeta() {
    const cam = camById(expandModalCamId);
    const native = CG.demoPlayback.sync(expandImg,cam);
    if (!native && cam && !expandImg.hasAttribute("src"))
      expandImg.src = "/video_feed/"+encodeURIComponent(cam.id);
    if (!cam) return;
    if (expandTitle) expandTitle.textContent = cam.name;
    if (expandDot) expandDot.className = statusDotClass(cam, true);
    if (expandBadge) {
      expandBadge.textContent = cam.is_ai ? monitoringLabel(cam) : "PREVIEW (NO AI)";
      expandBadge.className = "wall-mode-badge " + (cam.ai_state === "active" ? "is-ai" : "is-preview");
    }
    if (expandMeta) {
      const resTxt = cam.width && cam.height ? `${cam.width}×${cam.height}` : "—";
      const fpsTxt = native ? cam.playback.fps.toFixed(2)+" FPS source" : cam.actual_fps ? `${cam.actual_fps} FPS` : "—";
      expandMeta.textContent = `Status: ${cam.status} · Resolution: ${resTxt} · FPS: ${fpsTxt}`;
    }
    if (expandPh) expandPh.classList.toggle("hidden", !!cam.running);
  }

  function openExpandModal(camId) {
    const cam = camById(camId);
    if (!cam || !expandModal) return;
    expandModalCamId = camId;
    if (expandImg) expandImg.removeAttribute("src");
    updateExpandModalMeta();
    expandModal.classList.remove("hidden");
  }

  function closeExpandModal() {
    CG.demoPlayback.dispose(expandImg);
    expandModalCamId = "";
    if (expandImg) expandImg.removeAttribute("src");
    if (expandModal) expandModal.classList.add("hidden");
  }

  if (expandOpenLive) {
    expandOpenLive.addEventListener("click", (e) => {
      e.preventDefault();
      const cid = expandModalCamId;
      closeExpandModal();
      if (cid && typeof CG.openCameraInLive === "function") CG.openCameraInLive(cid);
    });
  }
  if (expandSnapBtn) {
    expandSnapBtn.addEventListener("click", () => {
      if (CG.demoPlayback.snapshot(expandImg)) return;
      if (expandModalCamId) window.open(`/api/cameras/${encodeURIComponent(expandModalCamId)}/snapshot.jpg?download=1`, "_blank", "noopener");
    });
  }
  if (expandMonBtn) {
    expandMonBtn.addEventListener("click", () => {
      if (expandModalCamId) switchMonitoredCamera(expandModalCamId);
    });
  }

  // ---------- 10. Swap Modal & Camera Registry Modal (Admin) ----------
  const swapModal = document.getElementById("ai-swap-modal");
  const swapList = document.getElementById("swap-candidates-list");
  function openSwapModal(targetCamId, activeIds) {
    if (!swapModal || !swapList) return;
    swapList.innerHTML = "";
    activeIds.forEach((aid) => {
      const ac = camById(aid);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-sm";
      btn.style.justifyContent = "space-between";
      btn.textContent = `Swap out "${ac ? ac.name : aid}" -> Preview`;
      btn.addEventListener("click", () => {
        swapModal.classList.add("hidden");
        toggleCameraAi(targetCamId, aid);
      });
      swapList.appendChild(btn);
    });
    swapModal.classList.remove("hidden");
  }

  const regModal = document.getElementById("camera-registry-modal");
  const regOpenBtn = document.getElementById("btn-open-cam-registry");
  const regListEl = document.getElementById("registry-camera-list");
  const regForm = document.getElementById("registry-camera-form");
  const regTypeEl = document.getElementById("reg-type");
  const regPresetRow = document.getElementById("reg-preset-row");
  const regPresetSel = document.getElementById("reg-stream-preset");
  const regUriEl = document.getElementById("reg-uri");
  const regTestBtn = document.getElementById("reg-test-btn");
  const regTestOut = document.getElementById("reg-test-result");

  function renderRegistryList() {
    if (!regListEl) return;
    const cnt = document.getElementById("registry-count");
    if (cnt) cnt.textContent = String(cameras.length);
    regListEl.innerHTML = "";
    cameras.forEach((c) => {
      const row = document.createElement("div");
      row.className = "registry-cam-row";
      row.innerHTML = `
        <div style="min-width:0;flex:1;">
          <strong style="font-size:12.5px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${CG.escape(c.name)}</strong>
          <small class="mono" style="font-size:10.5px;color:var(--text-muted);">${CG.escape(c.id)} · ${CG.escape(c.source_type)} · ${CG.escape(c.status)}</small>
        </div>
      `;
      const actions = document.createElement("div");
      actions.style.display = "flex";
      actions.style.gap = "5px";

      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "btn btn-sm";
      runBtn.textContent = c.running ? "Stop" : "Start";
      runBtn.addEventListener("click", async () => {
        if (c.running) {
          const result = await registryRequest(`/api/cameras/${encodeURIComponent(c.id)}/stop`, { method: "POST" }, runBtn);
          if (!result?.ok) return showBannerToast("Could not stop this camera. Try again.", true);
        }
        else await startCamera(c.id, "preview");
        await refreshWallStatus();
        renderRegistryList();
      });

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "btn btn-sm";
      editBtn.textContent = "Edit";
      editBtn.addEventListener("click", () => {
        document.getElementById("reg-edit-id").value = c.id;
        document.getElementById("registry-form-mode").textContent = "Edit Camera: " + c.id;
        document.getElementById("reg-id").value = c.id;
        document.getElementById("reg-id").disabled = true;
        document.getElementById("reg-name").value = c.name || "";
        document.getElementById("reg-location").value = c.location || "";
        if (regTypeEl) regTypeEl.value = c.source_type || "file";
        document.getElementById("reg-fps").value = String(c.fps_cap || 10);
        if (regUriEl) regUriEl.value = c.source_uri || "";
        if (regPresetRow) regPresetRow.classList.toggle("hidden", c.source_type !== "stream");
        regTestOut.classList.add("hidden");
        document.getElementById("reg-name").focus();
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-sm btn-danger";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        if (!confirm("Remove " + c.name + " from the camera registry?")) return;
        const res = await registryRequest(`/api/cameras/registry/${encodeURIComponent(c.id)}`, { method: "DELETE" }, delBtn);
        if (!res) return;
        const d = await res.json().catch(() => ({}));
        if (!res.ok) showBannerToast(d.error || "Delete failed.", true);
        await refreshWallStatus();
        renderRegistryList();
      });

      actions.append(runBtn, editBtn, delBtn);
      row.appendChild(actions);
      regListEl.appendChild(row);
    });
  }

  if (regOpenBtn && regModal) {
    regOpenBtn.addEventListener("click", async () => {
      renderRegistryList();
      if (regPresetSel && regPresetSel.options.length === 0) {
        try {
          const r = await CG.csrfFetch("/api/cameras");
          const d = await r.json();
          regPresetSel.innerHTML = '<option value="">Custom stream URL...</option>';
          (d.streams || []).forEach((s) => {
            if (s.url) {
              const o = document.createElement("option");
              o.value = s.url;
              o.textContent = s.name;
              regPresetSel.appendChild(o);
            }
          });
        } catch (_) {}
      }
      regModal.classList.remove("hidden");
    });
  }

  if (regTypeEl) {
    regTypeEl.addEventListener("change", () => {
      if (regPresetRow) regPresetRow.classList.toggle("hidden", regTypeEl.value !== "stream");
      if (regTypeEl.value === "webcam" && regUriEl && !regUriEl.value) regUriEl.value = "0";
    });
  }
  if (regPresetSel && regUriEl) {
    regPresetSel.addEventListener("change", () => {
      if (regPresetSel.value) regUriEl.value = regPresetSel.value;
    });
  }

  const regResetBtn = document.getElementById("reg-reset-btn");
  if (regResetBtn && regForm) {
    regResetBtn.addEventListener("click", () => {
      regForm.reset();
      document.getElementById("reg-edit-id").value = "";
      document.getElementById("reg-id").disabled = false;
      document.getElementById("registry-form-mode").textContent = "Add New Camera";
      if (regPresetRow) regPresetRow.classList.add("hidden");
      if (regTestOut) regTestOut.classList.add("hidden");
    });
  }

  async function registryRequest(url, options, button) {
    button.disabled = true;
    try {
      return await CG.csrfFetch(url, options);
    } catch (_) {
      showBannerToast("Camera service unavailable. Your entries are still here. Try again.", true);
      return null;
    } finally {
      button.disabled = false;
    }
  }

  if (regTestBtn) {
    regTestBtn.addEventListener("click", async () => {
      if (regTestOut) {
        regTestOut.className = "callout";
        regTestOut.textContent = "Probing connection...";
        regTestOut.classList.remove("hidden");
      }
      const res = await registryRequest("/api/cameras/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_type: regTypeEl ? regTypeEl.value : "file",
          source_uri: regUriEl ? regUriEl.value.trim() : "",
        }),
      }, regTestBtn);
      if (!res) return;
      const d = await res.json().catch(() => ({ ok: false, error: "Probe failed." }));
      if (regTestOut) {
        regTestOut.className = "callout " + (d.ok ? "callout-success" : "callout-error");
        regTestOut.textContent = d.ok ? (d.detail || "Reachable!") : (d.error || "Connection failed.");
      }
    });
  }

  if (regForm) {
    regForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const editId = document.getElementById("reg-edit-id").value;
      const body = {
        id: document.getElementById("reg-id").value.trim(),
        name: document.getElementById("reg-name").value.trim(),
        location: document.getElementById("reg-location").value.trim(),
        source_type: regTypeEl ? regTypeEl.value : "file",
        fps_cap: Number(document.getElementById("reg-fps").value || 10),
        source_uri: regUriEl ? regUriEl.value.trim() : "",
      };
      const url = editId ? `/api/cameras/registry/${encodeURIComponent(editId)}` : "/api/cameras/registry";
      const method = editId ? "PATCH" : "POST";
      const res = await registryRequest(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }, document.getElementById("reg-save-btn"));
      if (!res) return;
      const d = await res.json().catch(() => ({ ok: false, error: "Save failed." }));
      if (!res.ok || !d.ok) {
        if (regTestOut) {
          regTestOut.className = "callout callout-error";
          regTestOut.textContent = d.error || "Could not save camera.";
          regTestOut.classList.remove("hidden");
        }
        return;
      }
      if (regTestOut) {
        regTestOut.className = "callout callout-success";
        regTestOut.textContent = "Camera saved.";
        regTestOut.classList.remove("hidden");
      }
      await refreshWallStatus();
      renderRegistryList();
    });
  }

  document.addEventListener("click", (e) => {
    const closeTag = e.target.closest("[data-close-modal]");
    if (!closeTag) return;
    const which = closeTag.dataset.closeModal;
    if (which === "expand") closeExpandModal();
    else if (which === "registry" && regModal) regModal.classList.add("hidden");
    else if (which === "swap" && swapModal) swapModal.classList.add("hidden");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (expandModal && !expandModal.classList.contains("hidden")) closeExpandModal();
      if (regModal && !regModal.classList.contains("hidden")) regModal.classList.add("hidden");
      if (swapModal && !swapModal.classList.contains("hidden")) swapModal.classList.add("hidden");
    }
  });

  // Initial hydrate
  syncCameraSelectors();
  renderTiles();
  renderTelemetryStrip(bootWall.telemetry || null);

})();
