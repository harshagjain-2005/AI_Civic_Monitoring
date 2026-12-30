// ==========================================================================
// CivicGuard AI — Main Operations Console Controller
// ==========================================================================
(function () {
  "use strict";

  const CG = (window.CivicGuard = window.CivicGuard || {});
  const POLL_MS = 2000;

  let lastSeenEventId = (CG.bootstrap && CG.bootstrap.initialEventId) || 0;
  let activeFilter = "all";
  let activeCameraFilter = "all";
  let activeEvidenceFilter = "all";
  let searchQuery = "";
  let serverDate = CG.bootstrap.serverDate;
  let sortState = { key: "id", asc: false };

  const SECTION_META = {
    dashboard: { title: "Overview", crumb: "Camera Wall & Telemetry" },
    live: { title: "Live Surveillance", crumb: "Active Monitor & Dispatch" },
    violations: { title: "Violations", crumb: "Verified Incident Ledger" },
    evidence: { title: "Evidence Dossier", crumb: "Incident archive" },
    analytics: { title: "Analytics & Risk", crumb: "Verified incidents" },
    zones: { title: "Zone Configuration", crumb: "Polygon Calibration Studio" },
    system: { title: "System Status", crumb: "Pipeline Diagnostics" },
  };

  // 1. Section Navigation & Unified Header Sync
  const navItems = Array.from(document.querySelectorAll(".nav-item[data-section]"));
  const headerSectionTitle = document.getElementById("header-section-title");
  const headerSectionName = document.getElementById("header-section-name");
  const sections = new Map();

  navItems.forEach((item) => {
    const id = item.dataset.section;
    const target = id ? document.getElementById(id) : null;
    if (target) {
      const label = item.querySelector(".nav-label") ? item.querySelector(".nav-label").textContent.trim() : id;
      sections.set(id, { item, target, label });
    }
  });

  function showSection(sectionId, pushHash) {
    if (!sections.size) return;
    const key = sections.has(sectionId) ? sectionId : "dashboard";
    if (key !== "zones" && !CG.leaveZoneEditor()) {
      history.replaceState(null, "", "#zones");
      return;
    }
    sections.forEach(({ item, target, label }, id) => {
      const active = id === key;
      item.classList.toggle("active", active);
      item.setAttribute("aria-current", active ? "page" : "false");
      target.classList.toggle("active", active);
      if (active) {
        const meta = SECTION_META[id] || { title: label, crumb: "Operations" };
        if (headerSectionTitle) headerSectionTitle.textContent = meta.title;
        if (headerSectionName) headerSectionName.textContent = meta.crumb;
      }
    });
    if (pushHash && window.location.hash !== "#" + key) {
      history.pushState(null, "", "#" + key);
    }
    document.title = SECTION_META[key].title + " — CivicGuard AI";
    if (pushHash) {
      window.scrollTo(0, 0);
      if (document.activeElement?.id !== "global-search") document.getElementById("main-content")?.focus({preventScroll:true});
    }
    CG.syncLiveFeed?.(key);
    if ((key === "analytics" || key === "dashboard") && typeof CG.resizeCharts === "function") {
      requestAnimationFrame(CG.resizeCharts);
    }
    if (key === "zones" && typeof CG.resizeZoneCanvas === "function") {
      requestAnimationFrame(CG.resizeZoneCanvas);
    }
    if (typeof CG.onSectionChange === "function") {
      CG.onSectionChange(key);
    }
  }

  if (sections.size) {
    const initialHash = window.location.hash.slice(1);
    showSection(sections.has(initialHash) ? initialHash : "dashboard", false);

    document.addEventListener("click", (e) => {
      const link = e.target.closest("[data-section]");
      if (!link) return;
      const id = link.dataset.section;
      if (!sections.has(id)) return;
      e.preventDefault();
      showSection(id, true);
    });

    window.addEventListener("hashchange", () => {
      showSection(window.location.hash.slice(1), false);
    });
  }

  // 2. HUD Clock
  const hudClock = document.getElementById("hud-clock");
  function tickClock() {
    if (!hudClock) return;
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    hudClock.textContent = `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }
  tickClock();
  setInterval(tickClock, 1000);

  // 3. Violations Search, Filtering, Sorting & CSV Export
  function getVisibleIncidentRows() {
    const tbody = document.querySelector("#violations-table tbody");
    if (!tbody) return [];
    return Array.from(tbody.querySelectorAll("tr.table-row-incident")).filter((r) => r.style.display !== "none");
  }

  function applyTableFilters() {
    const tbody = document.querySelector("#violations-table tbody");
    const rows = tbody ? Array.from(tbody.querySelectorAll("tr.table-row-incident")) : [];
    let visible = 0;

    rows.forEach((row) => {
      const cat = (row.dataset.category || "").toLowerCase();
      const cam = (row.dataset.camera || "_unrecorded").toLowerCase();
      const risk = Number(row.dataset.risk || 0);
      const search = (row.dataset.search || "").toLowerCase();

      const catOk =
        activeFilter === "all" ||
        (activeFilter === "today" && row.dataset.timestamp.startsWith(serverDate)) ||
        (activeFilter === "highrisk" ? risk >= 70 : cat === activeFilter);
      const camOk = activeCameraFilter === "all" || cam === activeCameraFilter;
      const searchOk = !searchQuery || search.includes(searchQuery);

      const show = catOk && camOk && searchOk;
      row.style.display = show ? "" : "none";
      if (show) visible++;
    });

    document.getElementById("reset-filters").classList.toggle("hidden",
      !searchQuery && activeFilter === "all" && activeCameraFilter === "all");
    document.getElementById("btn-export-violations-csv").disabled = !visible;
    const notice = document.getElementById("table-empty-notice");
    if (notice) notice.classList.toggle("hidden", !(visible === 0 && rows.length > 0));

    const visCount = document.getElementById("violations-visible-count");
    if (visCount) {
      visCount.textContent = rows.length ? `${visible} of ${rows.length} shown` : "";
    }
  }

  function sortTable(key, direction) {
    const tbody = document.querySelector("#violations-table tbody");
    if (!tbody) return;
    if (direction !== undefined) sortState = { key, asc: direction };
    else if (sortState.key === key) {
      sortState.asc = !sortState.asc;
    } else {
      sortState.key = key;
      sortState.asc = key === "category" || key === "timestamp";
    }

    const rows = Array.from(tbody.querySelectorAll("tr.table-row-incident"));
    const numeric = key === "id" || key === "confidence" || key === "risk" || key === "persistence";
    rows.sort((a, b) => {
      const av = a.dataset[key] || "";
      const bv = b.dataset[key] || "";
      const cmp = numeric ? Number(av) - Number(bv) : String(av).localeCompare(String(bv));
      return sortState.asc ? cmp : -cmp;
    });
    rows.forEach((r) => tbody.appendChild(r));

    document.querySelectorAll(".sort-btn").forEach((b) => {
      b.classList.toggle("is-sorted", b.dataset.sort === key);
      b.closest("th").setAttribute("aria-sort", b.dataset.sort === key ? (sortState.asc ? "ascending" : "descending") : "none");
    });
  }

  function setFilterChip(filter) {
    activeFilter = filter || "all";
    document.querySelectorAll(".filter-chip[data-filter]").forEach((c) => {
      c.classList.toggle("active", c.dataset.filter === activeFilter);
    });
    applyTableFilters();
  }

  CG.drillToViolations = function (filter, cameraId) {
    searchQuery = "";
    globalSearch.value = "";
    activeCameraFilter = vCamFilter.value = "all";
    setFilterChip(filter || "all");
    if (cameraId && vCamFilter) {
      if (!Array.from(vCamFilter.options).some(o => o.value === cameraId)) {
        vCamFilter.add(new Option("Archived · " + cameraId, cameraId));
      }
      vCamFilter.value = cameraId;
      activeCameraFilter = cameraId.toLowerCase();
      applyTableFilters();
    }
    showSection("violations", true);
  };

  document.querySelectorAll("[data-drill-filter]").forEach((btn) => {
    btn.addEventListener("click", () => CG.drillToViolations(btn.dataset.drillFilter));
  });

  const notifViewAll = document.getElementById("notif-view-all-btn");
  if (notifViewAll) {
    notifViewAll.addEventListener("click", () => {
      const pop = document.getElementById("notif-popover");
      const btn = document.getElementById("notif-bell");
      if (pop) pop.classList.remove("open");
      if (btn) btn.setAttribute("aria-expanded", "false");
      CG.drillToViolations("highrisk");
    });
  }

  const vCamFilter = document.getElementById("violations-camera-filter");
  if (vCamFilter) {
    vCamFilter.addEventListener("change", () => {
      activeCameraFilter = (vCamFilter.value || "all").toLowerCase();
      applyTableFilters();
    });
  }

  document.getElementById("mobile-sort").addEventListener("change", e => sortTable(e.target.value, false));
  document.getElementById("reset-filters").addEventListener("click", () => CG.drillToViolations("all"));

  // Export CSV of currently visible rows
  const exportCsvBtn = document.getElementById("btn-export-violations-csv");
  if (exportCsvBtn) {
    exportCsvBtn.addEventListener("click", () => {
      const rows = getVisibleIncidentRows();
      const header = ["ID", "Timestamp", "Camera", "Violation", "Detector_or_action_score", "Heuristic_risk", "Persistence_Frames", "Association"];
      const esc = v => {
        const value = String(v ?? "");
        const safe = /^[\s]*[=+@-]/.test(value) ? "'" + value : value;
        return '"' + safe.replaceAll('"', '""') + '"';
      };
      const lines = [header.join(",")];
      rows.forEach((r) => {
        lines.push([
          esc(r.dataset.id),
          esc(r.dataset.timestamp),
          esc(r.dataset.cameraName || "—"),
          esc(r.dataset.violation),
          esc(r.dataset.actionScore ? "Action score " + r.dataset.actionScore :
            (r.dataset.pixels ? r.dataset.pixels+" " : "") + Math.round(Number(r.dataset.confidence || 0) * 100) + "%"),
          esc(r.dataset.risk || ""),
          esc(r.dataset.persistence),
          esc(r.dataset.association || "—"),
        ].join(","));
      });
      const blob = new Blob([lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `civicguard_incidents_${new Date().toISOString().slice(0, 10).replace(/-/g, "")}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  // 4. Slide-Over Incident Inspector Drawer (460px)
  const drawerEl = document.getElementById("incident-drawer");
  const drawerBackdrop = document.getElementById("drawer-backdrop");
  const drawerClose = document.getElementById("drawer-close");
  const drawerImg = document.getElementById("drawer-img");
  const drawerImgStage = document.getElementById("drawer-img-stage");
  const drawerTitle = document.getElementById("drawer-title");
  const drawerEyebrow = document.getElementById("drawer-eyebrow");
  const drawerBadges = document.getElementById("drawer-badges");
  const drawerMetaGrid = document.getElementById("drawer-meta-grid");
  const drawerPrev = document.getElementById("drawer-prev");
  const drawerNext = document.getElementById("drawer-next");
  const drawerDownload = document.getElementById("drawer-download");
  const drawerZoomOpen = document.getElementById("drawer-zoom-open");
  let drawerRowIndex = -1;
  let reviewRows = [];

  // Keep the selected incident in context without resetting filters or opening another feed.
  const trail = document.getElementById("camera-trail");
  const frames = document.getElementById("trail-frames");
  function renderCameraTrail(row, rows) {
    const camera = row.dataset.camera;
    const related = rows.filter(r => r.dataset.camera === camera)
      .sort((a,b) => b.dataset.timestamp.localeCompare(a.dataset.timestamp));
    trail.hidden = !camera || camera === "_unrecorded" || related.length < 2;
    if (trail.hidden) return;
    const focusTrail = frames.contains(document.activeElement);
    const start = Math.max(0, Math.min(related.indexOf(row) - 2, related.length - 5));
    const items = related.slice(start, start + 5).map(r => {
      const data = r.dataset;
      const button = document.createElement("button");
      button.type = "button";
      button.title = "#" + data.id + " · " + data.violation + " · " + data.timestamp;
      button.setAttribute("aria-label", button.title);
      button.setAttribute("aria-current", String(r === row));
      if (data.inspectorSrc) {
        const thumb = new Image();
        thumb.alt = "";
        thumb.src = data.inspectorSrc;
        button.append(thumb);
      }
      button.append("#" + data.id);
      button.addEventListener("click", () => openInspectorForRow(r, rows));
      return button;
    });
    frames.replaceChildren(...items);
    if (focusTrail) frames.querySelector('[aria-current="true"]').focus({ preventScroll: true });
  }

  drawerImg.addEventListener("error", () => {
    document.getElementById("drawer-unavailable").hidden = false;
    for (const el of [drawerImgStage, drawerZoomOpen, drawerDownload]) el.classList.add("hidden");
  });

  function populateDrawerForRow(row, rows) {
    if (!drawerEl || !row) return;
    rows.forEach((r) => r.classList.toggle("is-selected", r === row));
    const id = row.dataset.id || "";
    const viol = row.dataset.violation || "INCIDENT";
    const cat = row.dataset.category || "trespassing";
    const ts = row.dataset.timestamp || "";
    const camName = row.dataset.cameraName || "—";
    const conf = row.dataset.actionScore || (Math.round(Number(row.dataset.confidence || 0) * 100) + "%");
    const risk = Number(row.dataset.risk || 0);
    const tier = risk >= 70 ? "high" : risk >= 40 ? "medium" : "low";
    const pers = row.dataset.persistence || "0";
    const assoc = row.dataset.association || "—";
    const clarity = row.dataset.clarity || "—";
    const tid = row.dataset.trackId ? "#" + row.dataset.trackId : "—";
    const src = row.dataset.inspectorSrc || "";

    renderCameraTrail(row, rows);
    document.getElementById("drawer-unavailable").hidden = !!src;
    if (drawerEyebrow) drawerEyebrow.textContent = `Incident #${String(id).padStart(4, "0")}`;
    if (drawerTitle) drawerTitle.textContent = `${viol} · ${ts}`;
    if (drawerImg) {
      if (src) drawerImg.src = src;
      else drawerImg.removeAttribute("src");
      drawerImg.classList.toggle("hidden", !src);
    }
    if (drawerImgStage) drawerImgStage.classList.toggle("hidden", !src);
    if (drawerDownload) {
      drawerDownload.href = src || "#";
      drawerDownload.classList.toggle("hidden", !src);
    }
    if (drawerZoomOpen) drawerZoomOpen.classList.toggle("hidden", !src);

    if (drawerBadges) {
      drawerBadges.innerHTML = `
        <span class="badge-category badge-${CG.escape(cat)}">${CG.escape(viol)}</span>
        ${row.dataset.risk ? `<span class="severity-pill pill-${tier}"><span class="pill-dot"></span><span>Heuristic risk ${risk}/100 (${tier.toUpperCase()})</span></span>` : ""}
      `;
    }
    if (drawerMetaGrid) {
      const cells = [
        ["Timestamp", ts],
        ["Camera Source", camName],
        [row.dataset.actionScore ? "Uncalibrated action score" : (row.dataset.pixels || "Detector confidence"), conf],
        ["Persistence", `${pers} frames`],
        ["Association", assoc],
        ["Frame Clarity", clarity],
        ["Track ID", tid],
        ["Index", `${drawerRowIndex + 1} of ${rows.length}`],
      ];
      drawerMetaGrid.innerHTML = cells
        .map(
          ([k, v]) =>
            `<div class="telemetry-item"><span class="telemetry-label">${k}</span><span class="telemetry-val">${CG.escape(v)}</span></div>`
        )
        .join("");
    }
    if (drawerPrev) drawerPrev.disabled = drawerRowIndex <= 0;
    if (drawerNext) drawerNext.disabled = drawerRowIndex >= rows.length - 1;
    drawerEl.classList.add("open");
  }

  function openInspectorForRow(row, rows = getVisibleIncidentRows()) {
    // Freeze adjacent records while polling replaces the ledger underneath.
    reviewRows = rows;
    const idx = rows.indexOf(row);
    if (idx < 0) return;
    drawerRowIndex = idx;
    populateDrawerForRow(row, rows);
  }

  function closeInspector() {
    if (!drawerEl) return;
    drawerEl.classList.remove("open");
    document.querySelectorAll("tr.table-row-incident.is-selected").forEach((r) => r.classList.remove("is-selected"));
  }

  if (drawerClose) drawerClose.addEventListener("click", closeInspector);
  if (drawerBackdrop) drawerBackdrop.addEventListener("click", closeInspector);
  if (drawerPrev) {
    drawerPrev.addEventListener("click", () => {
      const rows = reviewRows;
      if (drawerRowIndex > 0) {
        drawerRowIndex -= 1;
        populateDrawerForRow(rows[drawerRowIndex], rows);
      }
    });
  }
  if (drawerNext) {
    drawerNext.addEventListener("click", () => {
      const rows = reviewRows;
      if (drawerRowIndex < rows.length - 1) {
        drawerRowIndex += 1;
        populateDrawerForRow(rows[drawerRowIndex], rows);
      }
    });
  }
  if (drawerZoomOpen) {
    drawerZoomOpen.addEventListener("click", () => {
      const rows = reviewRows;
      const row = rows[drawerRowIndex];
      if (row && row.dataset.inspectorSrc && typeof CG.openLightbox === "function") {
        const photos = rows.filter(r => r.dataset.inspectorSrc).map(({dataset: d}) => ({
          src: d.inspectorSrc, caption: "#" + d.id + " · " + d.violation + " · " + d.timestamp,
          meta: d.risk ? "Heuristic risk " + d.risk + "/100" : "Risk unscored"
        }));
        CG.openLightbox(row.dataset.inspectorSrc, drawerTitle.textContent, "", photos);
      }
    });
  }
  if (drawerImgStage) {
    drawerImgStage.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        drawerZoomOpen.click();
      }
    });
    drawerImgStage.addEventListener("click", () => {
      if (drawerZoomOpen) drawerZoomOpen.click();
    });
  }

  document.addEventListener("keydown", (e) => {
    if (!drawerEl || !drawerEl.classList.contains("open")) return;
    if (e.key === "Escape") closeInspector();
    else if (e.key === "ArrowLeft" && drawerPrev && !drawerPrev.disabled) drawerPrev.click();
    else if (e.key === "ArrowRight" && drawerNext && !drawerNext.disabled) drawerNext.click();
  });

  // 5. Evidence Dossier Filters & Sorting
  const evCamFilter = document.getElementById("evidence-camera-filter");
  const evSortSelect = document.getElementById("evidence-sort-select");

  function applyEvidenceControls() {
    const camSel = (evCamFilter ? evCamFilter.value : "all").toLowerCase();
    const sortMode = evSortSelect ? evSortSelect.value : "newest";

    document.querySelectorAll("#evidence-gallery .evidence-category-block").forEach((block) => {
      const blockCat = (block.dataset.evidenceCat || "").toLowerCase();
      const catVisible = activeEvidenceFilter === "all" || blockCat === activeEvidenceFilter;
      block.classList.toggle("hidden", !catVisible);

      const grid = block.querySelector(".evidence-cards-grid");
      if (grid) {
        const cards = Array.from(grid.querySelectorAll(".evidence-dossier-card"));
        cards.sort((a, b) => {
          if (sortMode === "risk") {
            return Number(b.dataset.risk || 0) - Number(a.dataset.risk || 0);
          }
          return String(b.dataset.timestamp || "").localeCompare(String(a.dataset.timestamp || ""));
        });
        let count = 0;
        cards.forEach((card) => {
          const cam = (card.dataset.camera || "_unrecorded").toLowerCase();
          const show = camSel === "all" || cam === camSel;
          card.style.display = show ? "" : "none";
          if (show) count++;
          grid.appendChild(card);
        });
        const tag = block.querySelector("[data-cat-count]");
        if (tag) tag.textContent = count + (count === 1 ? " frame" : " frames");
        block.querySelector("[data-no-matches]")?.classList.toggle("hidden", count !== 0);
      }
    });
  }

  if (evCamFilter) evCamFilter.addEventListener("change", applyEvidenceControls);
  if (evSortSelect) evSortSelect.addEventListener("change", applyEvidenceControls);

  // 6. Global Search & Delegated Clicks
  const globalSearch = document.getElementById("global-search");
  if (globalSearch) {
    globalSearch.addEventListener("input", (e) => {
      const value = e.target.value;
      if (!document.querySelector("#violations.active")) {
        activeCameraFilter = vCamFilter.value = "all";
        setFilterChip("all");
        showSection("violations", true);
      }
      searchQuery = value.trim().toLowerCase();

      applyTableFilters();
    });
    document.addEventListener("keydown", (e) => {
      const tag = document.activeElement ? document.activeElement.tagName : "";
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT") {
        e.preventDefault();
        if (!globalSearch.getClientRects().length) showSection("violations", true);
        globalSearch.focus();
      }
    });
  }

  document.addEventListener("click", (e) => {
    const chip = e.target.closest(".filter-chip[data-filter]");
    if (chip) {
      setFilterChip(chip.dataset.filter);
      return;
    }
    const evChip = e.target.closest(".filter-chip[data-evidence-filter]");
    if (evChip) {
      activeEvidenceFilter = evChip.dataset.evidenceFilter || "all";
      document.querySelectorAll(".filter-chip[data-evidence-filter]").forEach((c) => {
        c.classList.toggle("active", c === evChip);
      });
      applyEvidenceControls();
      return;
    }
    const sortBtn = e.target.closest(".sort-btn");
    if (sortBtn) {
      sortTable(sortBtn.dataset.sort);
      return;
    }
    const row = e.target.closest("tr.table-row-incident");
    if (row && (!e.target.closest("button") || e.target.closest("[data-incident-details]"))) {
      openInspectorForRow(row);
    }
  });

  applyTableFilters();
  applyEvidenceControls();

  // 7. Live Status Sync & Heartbeat Polling
  function updateShares(counts) {
    const total = Number(counts.total);
    const byFilter = {...counts, garbage: counts.littering ?? counts.garbage, highrisk: counts.high_risk};
    const share = n => total ? (100 * n / total).toFixed(1) + "%" : "0%";
    const values = [byFilter.garbage, byFilter.trespassing, byFilter.noparking];
    document.querySelectorAll(".total-card .stat-track i").forEach((bar, i) => {
      bar.style.width = share(values[i]);
    });
    document.querySelectorAll(".stats-grid .stat-card:not(.total-card)").forEach(card => {
      const value = byFilter[card.dataset.drillFilter];
      card.querySelector(".stat-share").textContent = total ? share(value) : "—";
      card.querySelector(".stat-track i").style.width = share(value);
    });
  }
  updateShares(CG.bootstrap.counts);

  let operationalCount=Number(CG.bootstrap.counts?.high_risk || 0), recordedCount=0;
  const recorded=document.getElementById("notif-recorded");
  function updateBell(){
    const badge=document.getElementById("notif-badge");
    if(badge)badge.textContent=String(operationalCount+recordedCount);
  }

  function showRecorded(data,announce){
    recordedCount=data.total;
    updateBell();
    document.getElementById("notif-recorded-count").textContent=data.total+" total";
    const labels={garbage:"Littering",trespassing:"Trespassing",noparking:"No parking"};
    const buttons=data.items.map(item=>{
      const label=labels[item.category], name=item.camera_name||item.camera_id;
      const b=document.createElement("button");
      b.type="button";
      b.className="notif-pop-item";
      b.dataset.notifIncident=item.incident_id;
      b.title="Inspect evidence";
      const dot=document.createElement("span"), body=document.createElement("span");
      dot.className="marker-dot marker-"+item.category;
      const title=document.createElement("strong"), detail=document.createElement("small");
      title.textContent=label+" · "+name;
      detail.textContent=item.timestamp+" · Inspect evidence";
      body.append(title,document.createElement("br"),detail);
      b.append(dot,body);
      b.onclick=()=>{
        document.getElementById("notif-popover").classList.remove("open");
        document.getElementById("notif-bell").setAttribute("aria-expanded","false");
        CG.openIncident(item.incident_id);
      };
      if(announce(item)){
        const event={...item,violation:label.toUpperCase(),camera_name:name,recorded:true};
        CG.showToast(event);
        CG.handleWallViolation?.(event);
      }
      return b;
    });
    recorded.replaceChildren(...buttons);
    const ids=new Set(data.items.map(item=>item.incident_id));
    document.querySelectorAll(".toast[data-incident]").forEach(t=>{
      if(!ids.has(t.dataset.incident))t.remove();
    });
  }

  // Seed the bell from committed history without replaying old toasts. A
  // change returns all recent IDs together, even if both cameras just fired.
  let version="", newest=0, watching=false;
  async function watchRecorded(){
    if(!recorded || watching || document.hidden)return;
    watching=true;
    let delay=0;
    try{
      const response=await CG.csrfFetch("/api/incidents/notifications?version="+encodeURIComponent(version));
      if(!response.ok)throw Error("Notification feed unavailable");
      const data=await response.json();
      if(data.items){
        const prior=new Set([...recorded.children].map(b=>b.dataset.notifIncident));
        showRecorded(data,item=>!!version && item.created>=newest && !prior.has(item.incident_id));
        newest=Math.max(newest,...data.items.map(item=>item.created));
        version=data.version;
      }
    }catch{delay=1500;}
    finally{
      watching=false;
      if(!document.hidden)setTimeout(watchRecorded,delay);
    }
  }
  document.addEventListener("visibilitychange",watchRecorded);
  watchRecorded();

  function updateCounts(counts) {
    if (!counts) return;
    operationalCount=Number(counts.high_risk||0);
    updateBell();
    updateShares(counts);
    const map = {
      "kpi-total": counts.total,
      "kpi-today": counts.today !== undefined ? counts.today : 0,
      "kpi-garbage": counts.littering,
      "kpi-trespass": counts.trespassing,
      "kpi-noparking": counts.noparking,
      "kpi-highrisk": counts.high_risk,
      "nav-violations-count": counts.total,
      "notif-pop-total": `${counts.high_risk} total`,
      "live-stat-events": counts.total,
      "live-stat-risk": counts.high_risk,
    };
    Object.entries(map).forEach(([id, val]) => {
      const el = document.getElementById(id);
      if (el && el.textContent !== String(val)) {
        el.textContent = val;
        const card = el.closest(".stat-card");
        if (card) {
          card.classList.remove("just-updated");
          void card.offsetWidth;
          card.classList.add("just-updated");
        }
      }
    });
  }

  function syncRecentIncidentListsFromTable() {
    const tbody = document.querySelector("#violations-table tbody");
    if (!tbody) return;
    const rows = Array.from(tbody.querySelectorAll("tr.table-row-incident"));
    const buildHtml = (subset, pillFull) =>
      subset
        .map((r) => {
          const cat = r.dataset.category || "trespassing";
          const viol = r.dataset.violation || "";
          const cam = r.dataset.cameraName ? ` · ${r.dataset.cameraName}` : "";
          const ts = r.dataset.timestamp || "";
          const idStr = String(r.dataset.id || "").padStart(4, "0");
          const risk = Number(r.dataset.risk || 0);
          const tier = risk >= 70 ? "high" : risk >= 40 ? "medium" : "low";
          return `<a class="overview-incident-row" href="#violations" data-review-id="${Number(r.dataset.id)}">
            <span class="marker-dot marker-${CG.escape(cat)}"></span>
            <div style="flex:1;min-width:0;">
              <strong style="display:block;font-size:12.5px;">${CG.escape(viol)}<small style="font-weight:500;color:var(--text-muted);">${CG.escape(cam)}</small></strong>
              <small class="mono" style="font-size:10.5px;color:var(--text-muted);">${CG.escape(ts)} · #${CG.escape(idStr)}</small>
            </div>
            <span class="severity-pill pill-${tier}">${!r.dataset.risk ? "&mdash;" : pillFull ? risk + "/100" : risk}</span>
          </a>`;
        })
        .join("");

    const top5 = rows.slice(0, 5);
    const ovList = document.getElementById("overview-recent-incidents");
    if (ovList && top5.length) ovList.innerHTML = buildHtml(top5, true);

    const liveFeed = document.getElementById("live-session-feed");
    if (liveFeed && top5.length) liveFeed.innerHTML = buildHtml(top5, false);
    const filmstrip = document.getElementById("live-filmstrip");
    if (filmstrip) {
      filmstrip.querySelectorAll(".filmstrip-thumb,span:not(:first-child)").forEach(node => node.remove());
      rows.filter(r => r.dataset.inspectorSrc).slice(0, 8).forEach(r => {
        const trigger = r.querySelector("[data-fullsrc]");
        if (!trigger) return;
        const frame = document.createElement("button");
        frame.type = "button";
        frame.className = "filmstrip-thumb evidence-dossier-card";
        Object.assign(frame.dataset, trigger.dataset);
        const img = new Image();
        img.loading = "lazy";
        img.alt = trigger.dataset.caption;
        img.src = trigger.dataset.fullsrc;
        frame.append(img);
        filmstrip.append(frame);
      });
    }

    const hrRows = rows.filter((r) => Number(r.dataset.risk || 0) >= 70).slice(0, 5);
    const notifList = document.getElementById("notif-pop-list");
    if (notifList) {
      if (!hrRows.length) {
        notifList.innerHTML = '<div class="notif-pop-empty">No high-risk alerts recorded yet.</div>';
      } else {
        notifList.innerHTML = hrRows
          .map((r) => {
            const cat = r.dataset.category || "trespassing";
            const viol = r.dataset.violation || "";
            const cam = r.dataset.cameraName ? ` · ${r.dataset.cameraName}` : "";
            const ts = r.dataset.timestamp || "";
            const idStr = String(r.dataset.id || "").padStart(4, "0");
            const risk = Number(r.dataset.risk || 0);
            return `<button class="notif-pop-item" type="button" data-notif-event-id="${CG.escape(r.dataset.id)}">
              <span class="marker-dot marker-${CG.escape(cat)}"></span>
              <div style="flex:1;min-width:0;">
                <strong style="display:block;font-size:12.5px;color:var(--text-primary);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${CG.escape(viol)}${CG.escape(cam)}</strong>
                <small class="mono" style="font-size:10.5px;color:var(--text-muted);">${CG.escape(ts)} · #${CG.escape(idStr)}</small>
              </div>
              <span class="severity-pill pill-high">${risk}</span>
            </button>`;
          })
          .join("");
      }
    }
  }

  document.addEventListener("click", (e) => {
    const review = e.target.closest("[data-review-id]");
    if (review) {
      e.preventDefault();
      const rows = Array.from(document.querySelectorAll("tr.table-row-incident")).sort((a,b) => Number(b.dataset.id) - Number(a.dataset.id));
      const selected = rows.find(row => row.dataset.id === review.dataset.reviewId);
      if (selected) openInspectorForRow(selected, rows);
      return;
    }
    const notifItem = e.target.closest("[data-notif-event-id]");
    if (!notifItem) return;
    const targetId = notifItem.getAttribute("data-notif-event-id");
    const pop = document.getElementById("notif-popover");
    if (pop) pop.classList.remove("open");
    document.getElementById("notif-bell").setAttribute("aria-expanded", "false");
    CG.drillToViolations("all");
    const row = document.querySelector(`tr.table-row-incident[data-id="${targetId}"]`);
    if (row) openInspectorForRow(row);
  });

  function updateGlobalLiveChrome(data) {
    const running = !!data.camera_running;
    const streamStatus = data.stream_status || (running ? "LIVE" : "OFFLINE");

    const hdrPill = document.getElementById("header-status-pill");
    const hdrDot = document.getElementById("header-status-dot");
    const hdrText = document.getElementById("header-status-text");
    if (hdrPill && !(CG.wallOnlineCount > 0)) {
      hdrPill.className = "header-status-pill " + (streamStatus === "RECONNECTING" ? "is-reconnecting" : streamStatus === "ERROR" ? "is-error" : running ? "is-live" : "is-offline");
    }
    if (hdrDot && !(CG.wallOnlineCount > 0)) {
      hdrDot.className = "status-dot " + (streamStatus === "RECONNECTING" ? "is-reconnecting" : streamStatus === "ERROR" ? "is-error" : running ? "is-live" : "");
    }
    if (hdrText && !(CG.wallOnlineCount > 0)) {
      hdrText.textContent = running ? (streamStatus === "LIVE" ? "ONLINE" : streamStatus) : "STANDBY";
    }

    const navPill = document.getElementById("nav-live-pill");
    if (navPill) {
      navPill.textContent = running && streamStatus === "LIVE" ? "LIVE" : "IDLE";
      navPill.className = "nav-badge " + (running && streamStatus === "LIVE" ? "is-live" : "");
    }

    const stepper = document.getElementById("pipeline-stepper");
    const banner = document.getElementById("sys-overall-banner");
    const active = !!data.tracking_active && running && streamStatus === "LIVE";
    banner.className = "callout " + (!data.models_loaded ? "callout-error" : active ? "callout-success" : "callout-info");
    banner.querySelector("div").textContent = !data.models_loaded ? "Detection models unavailable. Check the model files." :
      active ? "AI monitoring is active on " + data.source_label + "." :
      running ? data.source_label + " · " + streamStatus + ". AI monitoring is on standby." :
      "Models ready. Start monitoring from the camera wall or Live Surveillance.";
    if (stepper) {
      const lis = stepper.querySelectorAll("li");
      if (lis.length === 7) {
        lis[0].classList.toggle("is-complete", running);
        lis[1].classList.toggle("is-complete", active);
        lis[2].classList.toggle("is-complete", active);
        lis[3].classList.toggle("is-complete", active && data.zones_configured);
        const hasEv = active && !!data.active_event && data.active_event.camera_id === data.monitored_camera_id;
        lis[4].classList.toggle("is-complete", hasEv);
        lis[5].classList.toggle("is-complete", hasEv);
        lis[6].classList.toggle("is-complete", hasEv && !!data.active_event.evidence);
      }
    }

    if (typeof CG.updateSourceTelemetry === "function") CG.updateSourceTelemetry(data);
  }

  async function refreshFragments() {
    try {
      const res = await CG.csrfFetch("/api/events");
      if (!res.ok) return;
      const data = await res.json();

      const incWrap = document.getElementById("incident-body-wrap");
      const ovIncWrap = document.getElementById("overview-active-event-wrap");
      if (incWrap && data.active_event_html) incWrap.innerHTML = data.active_event_html;
      if (ovIncWrap && data.active_event_html) ovIncWrap.innerHTML = data.active_event_html;

      const tableWrap = document.getElementById("violations-table-wrap");
      if (tableWrap && data.violations_table_html) {
        tableWrap.innerHTML = data.violations_table_html;
        CG.updateCameraCounts?.();
        applyTableFilters();
        syncRecentIncidentListsFromTable();
        sortTable(sortState.key, sortState.asc);
      }

      const gallery = document.getElementById("evidence-gallery");
      if (gallery && data.evidence_gallery_html) {
        gallery.innerHTML = data.evidence_gallery_html;
        applyEvidenceControls();
      }

      const sysGrid = document.getElementById("system-status-grid");
      if (sysGrid && data.system_status_html) {
        sysGrid.innerHTML = data.system_status_html;
      }

      if (data.counts && typeof CG.renderAnalytics === "function") {
        CG.renderAnalytics(data.counts, data.risk_distribution, data.analytics);
      }
      return true;
    } catch (err) {
      console.warn("Fragment refresh skipped:", err);
    }
  }

  let polling = false;
  let systemSignature = "";
  async function pollStatus() {
    if (!sections.size || document.hidden || polling) return;
    polling = true;
    const warning = document.getElementById("sync-warning");
    try {
      const res = await CG.csrfFetch("/api/status");
      if (!res.ok) throw new Error("Status unavailable");
      const data = await res.json();
      warning.classList.add("hidden");
      const date = data.timestamp?.slice(0, 10);
      if (date && date !== serverDate) {
        serverDate = date;
        applyTableFilters();
      }
      document.getElementById("footer-updated").textContent = "Updated " + new Date().toLocaleTimeString();
      updateCounts(data.counts);
      updateGlobalLiveChrome(data);

      const signature = JSON.stringify([data.source_label, data.stream_status, data.tracking_active,
        data.models_loaded, data.logging_active, data.evidence_storage_active]);
      if (document.querySelector("#system.active") && systemSignature !== signature) {
        const response = await CG.csrfFetch("/api/events");
        if (!response.ok) throw new Error("Diagnostics unavailable");
        document.getElementById("system-status-grid").innerHTML = (await response.json()).system_status_html;
        systemSignature = signature;
      }
      if (data.last_event_id && data.last_event_id !== lastSeenEventId) {
        if (!await refreshFragments()) throw new Error("Recent incidents unavailable");
        lastSeenEventId = data.last_event_id;
        const evRes = await CG.csrfFetch("/api/latest-event");
        if (evRes.ok) {
          const ev = await evRes.json();
          if (ev && ev.id) {
            CG.showToast(ev);
            if (typeof CG.handleWallViolation === "function") {
              CG.handleWallViolation(ev);
            }
          }
        }
      }
    } catch (err) {
      warning.classList.remove("hidden");
    } finally {
      polling = false;
    }
  }

  if (sections.size) {
    pollStatus();
    document.addEventListener("visibilitychange", pollStatus);
    setInterval(pollStatus, POLL_MS);
  }
})();
