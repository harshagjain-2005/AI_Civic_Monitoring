// ==========================================================================
// CivicGuard AI — Perspective-Aware Zone Calibration Studio
// ==========================================================================
(function () {
  "use strict";

  const CG = (window.CivicGuard = window.CivicGuard || {});
  const snapshotImg = document.getElementById("zone-snapshot");
  const canvas = document.getElementById("zone-canvas");
  if (!snapshotImg || !canvas) return;

  const isAdmin = !!(CG.bootstrap && CG.bootstrap.isAdmin);
  const ctx = canvas.getContext("2d");
  const statusEl = document.getElementById("zone-editor-status");
  const dirtyBadge = document.getElementById("zone-dirty-badge");
  const trespassCountEl = document.getElementById("trespass-vertex-count");
  const noparkCountEl = document.getElementById("nopark-vertex-count");
  const coordsEl = document.getElementById("zone-cursor-coords");

  const initialZones = (CG.bootstrap && CG.bootstrap.zones) || {};
  const zonePoints = {
    trespass_zone: JSON.parse(JSON.stringify(initialZones.trespass_zone || [])),
    no_parking_zone: JSON.parse(JSON.stringify(initialZones.no_parking_zone || [])),
  };

  let activeZone = "trespass_zone";
  let snapshotReady = false;
  const changed = new Set();
  let generation = 0;
  let saving = false;
  let cursor = null;
  const placeholder = document.getElementById("zone-placeholder");

  const zoneColors = {
    trespass_zone: "rgba(239, 68, 68, 0.95)",
    no_parking_zone: "rgba(56, 189, 248, 0.95)",
  };
  const zoneFill = {
    trespass_zone: "rgba(239, 68, 68, 0.20)",
    no_parking_zone: "rgba(56, 189, 248, 0.20)",
  };

  function updateBadges() {
    if (trespassCountEl) trespassCountEl.textContent = `${zonePoints.trespass_zone.length} pts`;
    if (noparkCountEl) noparkCountEl.textContent = `${zonePoints.no_parking_zone.length} pts`;
    if (dirtyBadge) dirtyBadge.classList.toggle("hidden", !changed.size);
    btnSave.disabled = !isAdmin || !snapshotReady || !changed.size || saving;
    btnClear.disabled = btnUndo.disabled = !isAdmin || !snapshotReady || !zonePoints[activeZone].length || saving;
    zoneCamSelect.disabled = btnRefresh.disabled = saving;
  }

  function setStatus(msg, isError) {
    if (!statusEl) return;
    statusEl.textContent = msg;
    statusEl.style.color = isError ? "var(--cat-trespass)" : "var(--status-live)";
  }

  function sizeCanvasToImage() {
    if (!snapshotImg.naturalWidth || !snapshotImg.naturalHeight) return;
    canvas.width = snapshotImg.naturalWidth;
    canvas.height = snapshotImg.naturalHeight;
    canvas.style.width = snapshotImg.clientWidth + "px";
    canvas.style.height = snapshotImg.clientHeight + "px";
    redraw();
  }

  function redraw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ["trespass_zone", "no_parking_zone"].forEach((zoneKey) => {
      const pts = zonePoints[zoneKey];
      if (!pts || pts.length === 0) return;

      ctx.beginPath();
      pts.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)));
      if (pts.length >= 3) ctx.closePath();

      ctx.strokeStyle = zoneColors[zoneKey];
      ctx.lineWidth = Math.max(2, canvas.width / 240);
      ctx.stroke();

      if (pts.length >= 3) {
        ctx.fillStyle = zoneFill[zoneKey];
        ctx.fill();
      }

      pts.forEach(([x, y]) => {
        ctx.beginPath();
        ctx.arc(x, y, Math.max(4, canvas.width / 150), 0, Math.PI * 2);
        ctx.fillStyle = zoneColors[zoneKey];
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = "#ffffff";
        ctx.stroke();
      });
    });
    if (cursor) {
      const [x, y] = cursor;
      ctx.beginPath();
      ctx.moveTo(x-14, y); ctx.lineTo(x+14, y);
      ctx.moveTo(x, y-14); ctx.lineTo(x, y+14);
      ctx.strokeStyle = "#07131e"; ctx.lineWidth = 5; ctx.stroke();
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke();
      coordsEl.textContent = "XY " + x + ", " + y;
    }
    updateBadges();
  }

  window.addEventListener("resize", () => {
    if (snapshotReady) sizeCanvasToImage();
  });

  canvas.addEventListener("mousemove", (e) => {
    if (!coordsEl || !snapshotReady) return;
    const rect = canvas.getBoundingClientRect();
    const x = Math.max(0, Math.min(canvas.width - 1, Math.round((e.clientX - rect.left) * (canvas.width / rect.width))));
    const y = Math.max(0, Math.min(canvas.height - 1, Math.round((e.clientY - rect.top) * (canvas.height / rect.height))));
    coordsEl.textContent = `XY: ${x}, ${y} (${canvas.width}×${canvas.height})`;
  });

  canvas.addEventListener("mouseleave", () => {
    if (coordsEl) coordsEl.textContent = "XY: —, —";
  });

  function addPoint(x, y) {
    if (!isAdmin || !snapshotReady || saving) return;
    zonePoints[activeZone].push([x, y]);
    changed.add(activeZone);
    redraw();
    setStatus(`Point ${zonePoints[activeZone].length} added at (${x}, ${y}).`);
  }

  if (isAdmin) {
    canvas.addEventListener("keydown", e => {
      if (!snapshotReady || saving) return;
      const step = e.shiftKey ? 20 : 1;
      const moves = { ArrowLeft: [-step,0], ArrowRight: [step,0], ArrowUp: [0,-step], ArrowDown: [0,step] };
      if (!moves[e.key] && e.key !== "Enter") return;
      e.preventDefault();
      cursor ??= [Math.floor(canvas.width / 2), Math.floor(canvas.height / 2)];
      if (e.key === "Enter") return addPoint(...cursor);
      cursor = cursor.map((n,i) => Math.max(0, Math.min((i ? canvas.height : canvas.width)-1,n + moves[e.key][i])));
      redraw();
    });
    canvas.addEventListener("blur", () => { cursor = null; redraw(); });
    canvas.addEventListener("click", (e) => {
      if (!snapshotReady) {
        setStatus("Camera snapshot unavailable. Start monitoring and click Refresh Snapshot.", true);
        return;
      }
      const rect = canvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(canvas.width - 1, Math.round((e.clientX - rect.left) * (canvas.width / rect.width))));
      const y = Math.max(0, Math.min(canvas.height - 1, Math.round((e.clientY - rect.top) * (canvas.height / rect.height))));
      cursor = null;
      addPoint(x, y);
    });
  } else {
    canvas.style.cursor = "default";
  }

  const btnTrespass = document.getElementById("zone-toggle-trespass");
  const btnNoParking = document.getElementById("zone-toggle-noparking");
  const btnUndo = document.getElementById("zone-undo");
  const btnClear = document.getElementById("zone-clear");
  const btnRefresh = document.getElementById("zone-refresh");
  const btnSave = document.getElementById("zone-save");

  function selectZone(key) {
    activeZone = key;
    if (btnTrespass) btnTrespass.classList.toggle("active", key === "trespass_zone");
    if (btnNoParking) btnNoParking.classList.toggle("active", key === "no_parking_zone");
    updateBadges();
    setStatus(`Editing ${key === "trespass_zone" ? "Trespassing Zone" : "No-Parking Zone"}.`);
  }

  if (btnTrespass) btnTrespass.addEventListener("click", () => selectZone("trespass_zone"));
  if (btnNoParking) btnNoParking.addEventListener("click", () => selectZone("no_parking_zone"));

  if (btnUndo && isAdmin) {
    btnUndo.addEventListener("click", () => {
      if (zonePoints[activeZone].length > 0) {
        zonePoints[activeZone].pop();
        changed.add(activeZone);
        redraw();
        setStatus(`Removed last point (${zonePoints[activeZone].length} remaining).`);
      }
    });
  }

  if (btnClear && isAdmin) {
    btnClear.addEventListener("click", () => {
      if (!confirm("Clear this boundary? Saved points remain until you save a replacement.")) return;
      zonePoints[activeZone] = [];
      changed.add(activeZone);
      redraw();
      setStatus(`Cleared vertices for ${activeZone === "trespass_zone" ? "Trespassing Zone" : "No-Parking Zone"}.`);
    });
  }

  const zoneCamSelect = document.getElementById("zone-camera-select");
  let activeCameraId = zoneCamSelect ? zoneCamSelect.value || "default" : "default";

  async function loadSnapshot(camId = activeCameraId) {
    if (saving) return;
    if (changed.size && !confirm("Discard unsaved boundaries and load a new snapshot?")) {
      zoneCamSelect.value = activeCameraId;
      return;
    }
    const request = ++generation;
    activeCameraId = zoneCamSelect.value = camId;
    snapshotReady = false;
    changed.clear();
    cursor = null;
    updateBadges();
    const message = placeholder.querySelector("span");
    placeholder.classList.remove("hidden");
    message.textContent = "Loading camera frame…";
    setStatus("Retrieving saved boundaries…");
    const params = new URLSearchParams();
    if (camId !== "default") params.set("camera_id", camId);
    let url;
    try {
      const res = await CG.csrfFetch("/api/snapshot?" + params, { cache: "no-store" });
      if (request !== generation) return;
      if (!res.ok || res.headers.get("X-Camera-Frame") !== "available") {
        throw new Error("No frame available. Start this camera, then refresh the snapshot.");
      }
      url = URL.createObjectURL(await res.blob());
      if (request !== generation) return;
      snapshotImg.src = url;
      await snapshotImg.decode();
      params.set("width", snapshotImg.naturalWidth);
      params.set("height", snapshotImg.naturalHeight);
      const zones = await CG.csrfFetch("/api/zones?" + params);
      if (!zones.ok) throw new Error("Could not load saved boundaries. Refresh to try again.");
      const data = await zones.json();
      if (request !== generation) return;
      for (const name of Object.keys(zonePoints)) zonePoints[name] = data[name] || [];
      snapshotReady = true;
      placeholder.classList.add("hidden");
      sizeCanvasToImage();
      setStatus(isAdmin ? "Snapshot ready. Select a boundary to edit." : "Read-only snapshot.");
    } catch (err) {
      if (request !== generation) return;
      message.textContent = err.message.includes("Refresh") || err.message.includes("No frame") ?
        err.message : "Could not load this camera. Refresh to try again.";
      setStatus("Editing unavailable until the snapshot loads.", true);
    } finally {
      if (url) URL.revokeObjectURL(url);
    }
  }

  zoneCamSelect.addEventListener("change", () => loadSnapshot(zoneCamSelect.value));
  btnRefresh.addEventListener("click", () => loadSnapshot());
  CG.refreshZoneSnapshot = () => { if (!changed.size && snapshotReady) loadSnapshot(); };
  CG.selectZoneCamera = camId => {
    if (Array.from(zoneCamSelect.options).some(o => o.value === camId)) loadSnapshot(camId);
  };
  CG.resizeZoneCanvas = () => {
    if (snapshotReady) sizeCanvasToImage();
    else if (!generation) loadSnapshot();
  };
  window.addEventListener("beforeunload", e => {
    if (changed.size) {
      e.preventDefault();
      e.returnValue = true;
    }
  });

  btnSave.addEventListener("click", async () => {
    if (!isAdmin || !snapshotReady || saving || !changed.size) return;
    const payload = { camera_id: activeCameraId, reference_width: canvas.width, reference_height: canvas.height };
    for (const name of changed) {
      const points = zonePoints[name];
      const area = points.reduce((sum, [x, y], i) => {
        const [nx, ny] = points[(i+1) % points.length];
        return sum + x * ny - y * nx;
      }, 0);
      if (points.length < 3 || !area) {
        setStatus("Draw an area with at least three distinct points for " +
          (name === "trespass_zone" ? "trespassing." : "no parking."), true);
        return;
      }
      payload[name] = points;
    }
    saving = true;
    updateBadges();
    setStatus("Saving boundaries…");
    try {
      const res = await CG.csrfFetch("/api/zones", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        changed.clear();
        setStatus("All edited boundaries saved.");
      } else setStatus(data.errors?.join(". ") || data.error || "Save failed. Try again.", true);
    } catch (_) {
      setStatus("Could not confirm the save. Your edits are still here. Try again.", true);
    } finally {
      saving = false;
      updateBadges();
    }
  });
  updateBadges();
})();
