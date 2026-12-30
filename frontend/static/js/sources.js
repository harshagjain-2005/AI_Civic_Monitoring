// ==========================================================================
// CivicGuard AI — Video Source Selector, Collapsible Drawer & Theater HUD
// ==========================================================================
(function () {
  "use strict";

  const CG = (window.CivicGuard = window.CivicGuard || {});
  const tabs = document.querySelectorAll(".source-tab");
  const panels = document.querySelectorAll(".source-input-panel");
  const drawer = document.getElementById("source-drawer");
  const drawerToggle = document.getElementById("btn-toggle-source-drawer");
  const fullscreenBtn = document.getElementById("btn-live-fullscreen");
  const viewportContainer = document.getElementById("live-viewport-container");

  const btnStart = document.getElementById("btn-source-start");
  const btnStop = document.getElementById("btn-source-stop");
  const presetSelect = document.getElementById("stream-preset-select");
  const streamUrlInp = document.getElementById("stream-url-input");
  const streamFpsInp = document.getElementById("stream-fps-cap");
  const filePathInp = document.getElementById("file-path-input");
  const demoSelect = document.getElementById("demo-video-select");
  if (demoSelect && filePathInp) {
    demoSelect.addEventListener("change", () => {
      filePathInp.value = demoSelect.selectedOptions[0]?.dataset.path || "";
    });
    filePathInp.addEventListener("input", () => { demoSelect.value = ""; });
  }
  const connLabel = document.getElementById("conn-label");
  const connDot = document.getElementById("source-conn-dot");
  const presetNotes = document.getElementById("stream-preset-notes");

  let activeSource = (CG.bootstrap && CG.bootstrap.sourceType) || "webcam";

  function setDrawerOpen(open) {
    if (!drawer || !drawerToggle) return;
    drawer.classList.toggle("hidden", !open);
    drawerToggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  if (drawerToggle && drawer) {
    drawerToggle.addEventListener("click", () => {
      setDrawerOpen(drawer.classList.contains("hidden"));
    });
  }

  if (fullscreenBtn && viewportContainer) {
    fullscreenBtn.addEventListener("click", () => {
      if (document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
      } else if (viewportContainer.requestFullscreen) {
        viewportContainer.requestFullscreen().catch(() => {});
      }
    });
  }

  function showTab(type, openDrawerOnSelect) {
    if (!type) return;
    activeSource = type;
    tabs.forEach((t) => t.classList.toggle("active", t.dataset.source === type));
    panels.forEach((p) => p.classList.toggle("hidden", p.id !== "panel-" + type));
    if (openDrawerOnSelect && (type === "file" || type === "stream")) {
      setDrawerOpen(true);
    }
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => showTab(tab.dataset.source, true)));
  showTab(activeSource, false);

  // Load public stream presets
  if (presetSelect) {
    CG.csrfFetch("/api/cameras")
      .then((r) => r.json())
      .then((data) => {
        presetSelect.innerHTML = "";
        const cameras = data.streams || data.cameras || [];
        cameras.forEach((cam) => {
          const opt = document.createElement("option");
          opt.value = cam.url || "";
          opt.textContent = cam.name || cam.id || "Public Camera";
          opt.dataset.fpsCap = cam.fps_cap || 10;
          opt.dataset.notes = cam.notes || "";
          if (!cam.url) opt.dataset.custom = "true";
          presetSelect.appendChild(opt);
        });
        if (!cameras.some((c) => !c.url)) {
          const customOpt = document.createElement("option");
          customOpt.value = "";
          customOpt.textContent = "Custom Stream URL";
          customOpt.dataset.custom = "true";
          presetSelect.appendChild(customOpt);
        }
        if (presetSelect.options.length > 0 && streamUrlInp && !streamUrlInp.value) {
          const first = presetSelect.options[0];
          if (first.value) {
            streamUrlInp.value = first.value;
            if (streamFpsInp) streamFpsInp.value = first.dataset.fpsCap || 10;
            if (presetNotes && first.dataset.notes) presetNotes.textContent = first.dataset.notes;
          }
        }
      })
      .catch(() => {
        presetSelect.innerHTML = '<option value="">Could not load presets</option>';
      });

    presetSelect.addEventListener("change", () => {
      const opt = presetSelect.options[presetSelect.selectedIndex];
      if (!opt) return;
      if (streamUrlInp) {
        streamUrlInp.value = opt.value || "";
        if (!opt.value) streamUrlInp.focus();
      }
      if (streamFpsInp && opt.dataset.fpsCap) streamFpsInp.value = opt.dataset.fpsCap;
      if (presetNotes) presetNotes.textContent = opt.dataset.notes || "Only intentionally public streams are permitted.";
    });
  }

  function dotStateClass(statusStr, running) {
    const s = String(statusStr || "").toUpperCase();
    if (s === "RECONNECTING" || s === "CONNECTING") return "is-reconnecting";
    if (s === "BLOCKED") return "is-blocked";
    if (s === "ERROR") return "is-error";
    if (running || s === "LIVE") return "is-live";
    return "";
  }

  // Direct video sources are processed by the MJPEG reader. Keep that reader
  // alive while monitoring. CameraManager sources already have their own workers.
  const stream = document.getElementById("cctv-stream-img");
  let lastStatus;
  let sourceBusy = false;
  CG.syncLiveFeed = function (key) {
    if (key !== "live") delete stream.dataset.boundCam;
    const bound = stream.dataset.boundCam;
    const id = bound || (!lastStatus?.direct_source_running && lastStatus?.monitored_camera_id);
    if (CG.demoPlayback.sync(stream,key==="live" && id ? CG.getCamera?.(id) : null)) return;
    const url = bound ? "/video_feed/" + encodeURIComponent(bound) : "/video_feed";
    if (key === "live" || lastStatus?.direct_source_running) {
      if (stream.getAttribute("src") !== url) stream.src = url;
    } else stream.removeAttribute("src");
  };
  CG.updateSourceTelemetry = function (data) {
    if (!data) return;
    lastStatus = data;
    CG.syncZoneDirect(data);
    CG.syncLiveFeed(document.querySelector(".dashboard-section.active")?.id);
    const selected = stream.dataset.boundCam;
    const bound = selected && CG.getCamera?.(selected);
    if (bound) data = {
      ...data, camera_running: bound.running, source_label: bound.name, monitored_camera_id: bound.id,
      source_width: bound.width, source_height: bound.height, source_fps: bound.actual_fps,
      stream_status: bound.status, stream_status_detail: bound.status_detail, tracking_active: bound.is_ai,
      zones_configured: bound.zones_configured, source_fps_cap: bound.fps_cap,
    };
    const running = !!data.camera_running;
    const label = data.source_label || (running ? "Active Source" : "Standby");
    const streamStatus = data.stream_status || (running ? "LIVE" : "OFFLINE");
    const dotCls = dotStateClass(streamStatus, running);

    if (btnStart) btnStart.disabled = sourceBusy || !!lastStatus.direct_source_running || !!data.tracking_active;
    if (quickStartBtn) quickStartBtn.hidden = running || !!bound;
    const aiRunning = running && data.tracking_active && data.models_loaded;
    document.getElementById("pipeline-mode").textContent = aiRunning ? "AI active" : running ? "Preview" : "Standby";
    if (btnStop) btnStop.disabled = sourceBusy || !running;
    if (connDot) connDot.className = "status-dot " + dotCls;
    if (connLabel && !sourceBusy) {
      let msg = running ? `${label} — ${streamStatus}` : "Standby";
      if (data.stream_status_detail && (streamStatus === "RECONNECTING" || streamStatus === "ERROR")) {
        msg += ` (${data.stream_status_detail})`;
      }
      connLabel.textContent = msg;
    }

    const hudDot = document.getElementById("hud-dot");
    const hudCam = document.getElementById("hud-cam-status");
    const hudRes = document.getElementById("hud-res-status");
    const liveBadge = document.getElementById("live-source-badge");
    const stripSource = document.getElementById("live-stat-source");
    const stripInf = document.getElementById("live-stat-inference");
    const liveOverlay = document.getElementById("live-viewport-overlay");
    const livePhTitle = document.getElementById("live-ph-title");
    const livePhSub = document.getElementById("live-ph-sub");


    if (liveOverlay) {
      if (running && streamStatus === "LIVE") {
        liveOverlay.classList.add("hidden");
      } else {
        liveOverlay.classList.remove("hidden");
        liveOverlay.classList.toggle("is-connecting", streamStatus === "CONNECTING" || streamStatus === "RECONNECTING");
        if (livePhTitle) {
          livePhTitle.textContent =
            streamStatus === "CONNECTING" ? "Connecting to stream..." :
            streamStatus === "RECONNECTING" ? "Reconnecting feed..." :
            streamStatus === "BLOCKED" ? "Stream blocked / unauthorized" :
            streamStatus === "VIDEO_MISSING" ? "Video file not found" :
            streamStatus === "ERROR" ? "Source error" : "No active feed";
        }
        if (livePhSub) {
          livePhSub.textContent = data.stream_status_detail || label || "Select a camera from the Wall or click Configure Source";
        }
      }
    }
    if (hudDot) hudDot.className = "status-dot " + dotCls;
    if (hudCam) {
      if (!running) {
        hudCam.textContent = "FEED STANDBY";
      } else {
        let fpsText = "";
        if (CG.demoPlayback.active(stream)) fpsText = " (1× playback)";
        else if (data.source_fps) fpsText = ` (${data.source_fps} FPS)`;
        else if (data.source_fps_cap) fpsText = ` (CAP ${data.source_fps_cap} FPS)`;
        hudCam.textContent = `${label} · ${streamStatus}${fpsText}`;
      }
    }
    if (hudRes) {
      const w = data.source_width;
      const h = data.source_height;
      const format = CG.demoPlayback.active(stream) ? "MP4" : "MJPEG";
      hudRes.textContent = running && w && h ? `RES: ${w}×${h} · ${format}` : "RES: — · MJPEG";
    }
    if (liveBadge) liveBadge.textContent = running ? `${label}` : "STANDBY";
    if (stripSource) stripSource.textContent = streamStatus;
    if (stripInf) stripInf.textContent = aiRunning ? "RUNNING" : "STANDBY";

    const liveZoneWarn = document.getElementById("live-zone-warning");
    if (liveZoneWarn) {
      const uncalibrated = aiRunning && data.zones_configured === false;
      liveZoneWarn.classList.toggle("hidden", !uncalibrated);
      const openZonesBtn = document.getElementById("btn-live-open-zones");
      if (openZonesBtn) openZonesBtn.dataset.camId = selected || data.direct_zone_id || data.monitored_camera_id || "";
    }
  };

  const btnLiveOpenZones = document.getElementById("btn-live-open-zones");
  if (btnLiveOpenZones) {
    btnLiveOpenZones.addEventListener("click", () => {
      const cid = btnLiveOpenZones.dataset.camId;
      if (cid && typeof CG.selectZoneCamera === "function") {
        setTimeout(() => CG.selectZoneCamera(cid), 60);
      }
    });
  }

  function showSourceError(message) {
    const el = document.getElementById("source-error");
    el.hidden = false;
    el.textContent = message;
  }

  if (btnStart) {
    btnStart.addEventListener("click", async () => {
      let sourceType = activeSource;
      let sourceUrl = "";
      let cameraName = "";
      let fpsCap = 10;

      if (sourceType === "file") {
        sourceUrl = filePathInp ? filePathInp.value.trim() : "";
        cameraName = sourceUrl ? sourceUrl.split(/[\\/]/).pop() : "Local Video";
        if (!sourceUrl) {
          setDrawerOpen(true);
          showSourceError("Enter a path inside the videos folder.");
          return;
        }
      } else if (sourceType === "stream") {
        sourceUrl = streamUrlInp ? streamUrlInp.value.trim() : "";
        if (!sourceUrl) {
          setDrawerOpen(true);
          showSourceError("Enter or select a stream URL.");
          return;
        }
        const opt = presetSelect && presetSelect.options[presetSelect.selectedIndex];
        cameraName = opt && opt.textContent && !opt.dataset.custom ? opt.textContent.trim() : "Public CCTV";
        fpsCap = streamFpsInp ? parseInt(streamFpsInp.value, 10) || 10 : 10;
      } else {
        sourceType = "webcam";
        cameraName = "Laptop Camera [0]";
      }

      if (sourceBusy) return;
      sourceBusy = true;
      btnStart.disabled = true;
      document.getElementById("source-error").hidden = true;
      if (connDot) connDot.className = "status-dot is-connecting";
      if (connLabel) connLabel.textContent = "Connecting…";

      try {
        // Use the registered camera so the file keeps its own calibrated zones.
        const demoId = sourceType === "file" && (demoSelect?.value ||
          [...(demoSelect?.options || [])].find(o => o.dataset.path === sourceUrl.replaceAll("\\","/"))?.value);
        const url = demoId ? "/api/cameras/" + encodeURIComponent(demoId) + "/start" : "/start";
        const res = await CG.csrfFetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(demoId ? { mode: "ai_active" } : {
            source_type: sourceType,
            source_url: sourceUrl,
            camera_name: cameraName,
            fps_cap: fpsCap,
          }),
        });
        const data = await res.json().catch(() => ({ ok: false, error: "Unexpected response" }));
        if (res.ok && data.ok) {
          if (demoId) {
            setDrawerOpen(false);
            CG.openCameraInLive(demoId);
            CG.syncLiveFeed("live");
            return;
          }
          delete stream.dataset.boundCam;
          setDrawerOpen(false);
          CG.updateSourceTelemetry({
            camera_running: true,
            source_type: data.source_type,
            source_label: data.source_label,
            stream_status: "CONNECTING",
            direct_source_running: true,
          });
          if (typeof CG.refreshZoneSnapshot === "function") {
            setTimeout(() => CG.refreshZoneSnapshot("Refreshing snapshot for active feed..."), 700);
          }
        } else {
          if (connDot) connDot.className = "status-dot is-error";
          showSourceError(data.error || "Could not start monitoring.");
          btnStart.disabled = false;
        }
      } catch (err) {
        if (connDot) connDot.className = "status-dot is-error";
        showSourceError("Connection error starting source. Try again.");
        btnStart.disabled = false;
      } finally {
        sourceBusy = false;
      }
    });
  }

  const quickStartBtn = document.getElementById("btn-live-quick-start");
  if (quickStartBtn && btnStart) {
    quickStartBtn.addEventListener("click", () => btnStart.click());
  }

  CG.openCameraInLive = function (cameraId) {
    const img = document.getElementById("cctv-stream-img");
    if (img && cameraId) {
      img.dataset.boundCam = cameraId;
    }
    const liveLink = document.querySelector('.nav-item[data-section="live"]');
    if (liveLink) liveLink.click();
    if (lastStatus) CG.updateSourceTelemetry(lastStatus);
  };

  if (btnStop) {
    btnStop.addEventListener("click", async () => {
      if (sourceBusy || !confirm("Stop the active feed? This can affect other viewers.")) return;
      document.getElementById("source-error").hidden = true;
      sourceBusy = true;
      btnStop.disabled = true;
      try {
        const selected = stream.dataset.boundCam;
        const url = selected ? "/api/cameras/" + encodeURIComponent(selected) + "/stop" : "/stop";
        const response = await CG.csrfFetch(url, { method: "POST" });
        if (!response.ok || !(await response.json()).ok) throw new Error("Stop failed");
        delete stream.dataset.boundCam;
      } catch (_) {
        showSourceError("Could not stop this feed. Try again.");
        btnStop.disabled = false;
        return;
      } finally {
        sourceBusy = false;
      }
      CG.updateSourceTelemetry({
        camera_running: false,
        source_label: "",
        stream_status: "OFFLINE",
        models_loaded: true,
      });
    });
  }
})();
