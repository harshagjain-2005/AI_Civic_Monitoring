// One source-bound editor for the page and wall dialog.
(() => {
  "use strict";
  const CG = window.CivicGuard;
  const admin = CG.bootstrap.isAdmin;
  const by = id => document.getElementById(id);
  const ui = key => by("zone-" + key);
  const editor = ui("editor"), dialog = ui("dialog"), page = by("zones");
  const source = ui("camera-select"), canvas = ui("canvas"), pen = canvas.getContext("2d");
  const image = by("ze-image"), video = by("ze-video"), frame = by("ze-frame"), stage = by("ze-stage");
  const labels = new Map([...ui("type").options].map(o => [o.value, o.text]));
  const copy = value => structuredClone(value);
  let cameras = CG.bootstrap.wall.cameras, direct = null;
  let cid = "", epoch = 0, revision = null, saving = false, live = false, playing = false;
  let width = 0, height = 0, mediaEpoch = 0, timer, pendingFrame, objectUrl;
  let rows = [], base = [], undo = [], redo = [], selected, draft, vertex = -1;
  let cursor, drag, nameEdit = false;
  const current = () => rows.find(z => z.id === selected);
  const shown = () => dialog.open || page.classList.contains("active");
  const dirty = () => !!draft || !!drag || JSON.stringify(rows) !== JSON.stringify(base);
  const mayLeave = () => !saving && (!dirty() || confirm("Discard unsaved zone changes?"));
  const colors = kind => [...ui("type").options].find(o => o.value === kind).dataset.color;
  const editable = () => admin && revision !== null && !saving;

  function status(message, error = false, success = false) {
    ui("editor-status").textContent = message;
    ui("editor-status").dataset.error = error;
    ui("editor-status").dataset.success = success;
  }

  function controls() {
    const z = current(), locked = !editable();
    ui("dirty-badge").hidden = !dirty();
    ui("new").disabled = locked || !!draft || !width;
    ui("undo").disabled = locked || !undo.length;
    ui("redo").disabled = locked || !redo.length;
    ui("finish").hidden = ui("cancel-draw").hidden = !draft;
    ui("finish").disabled = locked || !z || z.points.length < 3;
    ui("remove").hidden = !!draft || vertex < 0;
    ui("remove").disabled = locked || !z || z.points.length <= 3;
    ui("save").disabled = locked || !dirty() || !!draft || !!drag;
    ui("clear").disabled = locked || !rows.length || !!draft;
    ui("delete").disabled = locked || !z || !!draft;
    ui("cancel").disabled = ui("close").disabled = source.disabled = ui("refresh").disabled = saving;
    ui("fields").disabled = locked || !z;
    ui("visible").disabled = !!draft;
    ui("play").disabled = !width && !live;
    ui("play").textContent = playing ? "Pause" : live ? "Resume" : "Play";
    ui("help").textContent = !admin ? "Read only. An administrator can edit these zones." :
      draft ? "Click to place vertices. Select the first point or Finish to close. Escape cancels." :
      "Drag a point or the whole zone. Click an edge to insert a point. Hiding a zone keeps detection enabled.";
  }

  function render() {
    const z = current();
    ui("count").textContent = rows.length;
    ui("list").replaceChildren();
    if (!rows.length) ui("list").textContent = "No zones yet. Draw a boundary on the preview to get started.";
    for (const row of rows) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "ze-row";
      button.setAttribute("aria-pressed", row === z);
      button.disabled = saving || (!!draft && row !== z);
      const dot = document.createElement("i"), title = document.createElement("strong"), sub = document.createElement("small");
      dot.style.background = row.color;
      title.textContent = row.name || "Untitled zone";
      sub.textContent = [labels.get(row.type), row.points.length + " pts", !row.enabled && "Disabled",
        !row.visible && "Hidden"].filter(Boolean).join(" · ");
      button.append(dot, title, sub);
      button.onclick = () => { selected = row.id; vertex = -1; render(); };
      ui("list").append(button);
    }
    ui("repair").hidden = !z || !!draft || !repair(z.points);
    const monitored = z?.type === "monitored_zones";
    ui("full-view").hidden = !monitored || !admin;
    ui("coverage").hidden = !monitored;
    if (monitored) {
      const otherRules = rows.some(r => r !== z && r.enabled &&
        ["monitored_zones","authorized_bin_zones","permitted_collection_zones","exclusion_zones"].includes(r.type));
      ui("coverage").textContent = otherRules ?
        "Other disposal rules remain in effect. Full-view recognition stays off." :
        "Optional action recognition requires one enabled disposal zone covering the exact full frame.";
    }
    ui("dwell-field").hidden = z?.type !== "no_parking";
    ui("dwell").value = z?.dwell_seconds ?? "";
    ui("name").value = z?.name ?? "";
    ui("type").value = z?.type ?? "trespassing";
    ui("enabled").checked = !!z?.enabled;
    ui("visible").checked = !!z?.visible;
    ui("color").value = z?.color ?? "#fb536c";
    controls();
    paint();
  }

  // The media and canvas occupy the identical uncropped rectangle. Bars are outside it.
  function resize() {
    if (!width || !stage.clientWidth || !stage.clientHeight) return;
    const scale = Math.min(stage.clientWidth / width, stage.clientHeight / height);
    frame.style.width = width * scale + "px";
    frame.style.height = height * scale + "px";
    canvas.width = Math.round(width * scale * devicePixelRatio);
    canvas.height = Math.round(height * scale * devicePixelRatio);
    paint();
  }
  new ResizeObserver(resize).observe(stage);
  window.addEventListener("resize", resize);
  function paint() {
    pen.resetTransform();
    pen.clearRect(0, 0, canvas.width, canvas.height);
    if (!width || !canvas.width) return;
    const w = canvas.width/devicePixelRatio, h = canvas.height/devicePixelRatio;
    pen.scale(devicePixelRatio, devicePixelRatio);
    for (const z of [...rows.filter(r => r.id !== selected), current()].filter(Boolean)) {
      if (!z.visible || !z.points.length) continue;
      const active = z.id === selected;
      pen.beginPath();
      z.points.forEach(([x,y]) => pen.lineTo(x*w, y*h));
      if (draft !== z.id) pen.closePath();
      else if (cursor) pen.lineTo(cursor[0]*w,cursor[1]*h);
      pen.strokeStyle = z.color;
      pen.fillStyle = z.color + (active ? "40" : "23");
      pen.setLineDash(z.enabled ? [] : [6,5]);
      pen.lineWidth = active ? 3 : 2;
      pen.fill();
      pen.stroke();
      pen.setLineDash([]);
      if (active) z.points.forEach(([x,y], i) => {
        pen.beginPath();
        pen.arc(x*w, y*h, i === vertex ? 7 : 5, 0, 2*Math.PI);
        pen.fillStyle = i === vertex ? "#15131c" : z.color;
        pen.fill();
        pen.strokeStyle = "white";
        pen.lineWidth = 2;
        pen.stroke();
      });
    }
    if (cursor && draft) {
      pen.fillStyle = "#fff";
      pen.fillRect(cursor[0]*w-3, cursor[1]*h-3, 6, 6);
    }
  }

  function mediaSize(w,h) {
    width = w; height = h;
    frame.hidden = !w;
    by("ze-placeholder").hidden = !!w;
    resize();
    controls();
  }
  function releaseMedia() {
    mediaEpoch++;
    clearTimeout(timer);
    pendingFrame?.abort();
    playing = false;
    video.onloadeddata = video.onerror = null;
    video.pause();
    video.removeAttribute("src");
    video.load();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null;
    image.removeAttribute("src");
    mediaSize(0,0);
  }
  async function snapshot(generation) {
    if (generation !== mediaEpoch || !playing || !shown()) return;
    pendingFrame = new AbortController();
    try {
      const resp = await CG.csrfFetch("/api/snapshot?camera_id=" + encodeURIComponent(cid),
        {cache:"no-store", signal:pendingFrame.signal});
      if (!resp.ok || resp.headers.get("X-Camera-Frame") !== "available") throw Error();
      const blob = await resp.blob();
      if (generation !== mediaEpoch || !playing) return;
      const url = URL.createObjectURL(blob);
      const decoded = new Image();
      decoded.src = url;
      try { await decoded.decode(); } catch (err) { URL.revokeObjectURL(url); throw err; }
      if (generation !== mediaEpoch || !playing) { URL.revokeObjectURL(url); return; }
      image.src = url;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = url;
      if (width !== decoded.naturalWidth || height !== decoded.naturalHeight) mediaSize(decoded.naturalWidth,decoded.naturalHeight);
      ui("time").textContent = "Live preview";
    } catch {
      if (generation !== mediaEpoch || !playing) return;
      by("ze-placeholder").textContent = "Waiting for this camera. Start its preview if it is stopped.";
      ui("time").textContent = "Waiting for frame";
    }
    if (generation === mediaEpoch && playing) timer = setTimeout(() => snapshot(generation), width ? 250 : 1200);
  }
  function pause() {
    if (live) {
      clearTimeout(timer);
      mediaEpoch++;
      pendingFrame?.abort();
      if (width) ui("time").textContent = "Paused";
    } else video.pause();
    playing = false;
    controls();
  }
  function startMedia(file) {
    releaseMedia();
    const generation = mediaEpoch;
    by("ze-placeholder").textContent = "Loading preview…";
    live = !file;
    video.hidden = !file;
    image.hidden = file;
    ui("seek").hidden = !file;
    ui("time").textContent = "";
    if (file) {
      video.onloadeddata = () => {
        if (generation !== mediaEpoch) return;
        ui("seek").max = video.duration;
        mediaSize(video.videoWidth, video.videoHeight);
        video.ontimeupdate();
      };
      video.onerror = () => { if (generation === mediaEpoch) startMedia(false); };
      video.src = "/api/zones/" + encodeURIComponent(cid) + "/video";
      video.preload = "auto";
    } else {
      playing = true;
      snapshot(generation);
    }
    controls();
  }
  video.ontimeupdate = () => {
    if (live || !Number.isFinite(video.duration)) return;
    ui("time").textContent = video.currentTime.toFixed(1) + " / " + video.duration.toFixed(1) + " s";
    ui("seek").value = video.currentTime;
  };
  video.onended = () => { playing = false; controls(); };
  ui("seek").oninput = () => { pause(); video.currentTime = +ui("seek").value; };
  ui("play").onclick = async () => {
    if (playing) return pause();
    playing = true;
    if (live) snapshot(++mediaEpoch);
    else try { await video.play(); } catch { playing = false; }
    controls();
  };

  function valid(points) {
    if (points.length < 3 || points.length > 64) return "Use 3 to 64 vertices.";
    if (points.some(p => !Array.isArray(p) || p.length !== 2) ||
        new Set(points.map(p => JSON.stringify(p))).size !== points.length)
      return "Use distinct coordinate pairs. The last edge closes automatically.";
    const cross = (a,b,c) => (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
    const n = points.length;
    let area = 0;
    for (let i=0; i<n; i++) {
      const a = points[i], b = points[(i+1)%n], prev = points[(i+n-1)%n];
      if (a.some(x => !Number.isFinite(x) || x < 0 || x > 1)) return "Keep all points inside the frame.";
      if (a[0] === b[0] && a[1] === b[1]) return "Use distinct vertices.";
      if (!cross(prev,a,b) && (prev[0]-a[0])*(b[0]-a[0]) + (prev[1]-a[1])*(b[1]-a[1]) > 0)
        return "Edges cannot double back.";
      area += a[0]*b[1] - a[1]*b[0];
      for (let j=i+2; j<n; j++) {
        if (!i && j === n-1) continue;
        const c = points[j], d = points[(j+1)%n];
        if ([0,1].some(k => Math.max(a[k],b[k]) < Math.min(c[k],d[k]) ||
                              Math.max(c[k],d[k]) < Math.min(a[k],b[k]))) continue;
        if (cross(a,b,c)*cross(a,b,d) <= 0 && cross(c,d,a)*cross(c,d,b) <= 0)
          return "Edges cannot cross or touch. Undo or move a vertex.";
      }
    }
    return Math.abs(area) < .000002 ? "Draw a larger, nonzero area." : "";
  }

  // Offer a single edge reversal only for an actual crossing and only
  // when it yields a simple ring. This never saves or changes the live feed.
  function repair(points) {
    if (!valid(points).startsWith("Edges cannot cross")) return null;
    const side = (a,b,c) => (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
    for (let i=0; i<points.length; i++) {
      for (let j=i+2; j<points.length; j++) {
        const a=points[i], b=points[i+1], c=points[j], d=points[(j+1)%points.length];
        if (side(a,b,c)*side(a,b,d)>=0 || side(c,d,a)*side(c,d,b)>=0) continue;
        const fixed = [...points.slice(0,i+1), ...points.slice(i+1,j+1).reverse(), ...points.slice(j+1)];
        if (!valid(fixed)) return fixed;
      }
    }
    return null;
  }
  ui("repair").onclick = () => {
    const fixed = editable() && current() && repair(current().points);
    if (!fixed) return;
    checkpoint();
    current().points = fixed;
    vertex = -1;
    render();
    status("Preview only. Coverage may change. Review the outline, then Save to apply or Undo to restore.");
  };
  ui("full-view").onclick = () => {
    if (!editable() || drag || current()?.type !== "monitored_zones") return;
    checkpoint();
    current().points = [[0,0],[1,0],[1,1],[0,1]];
    draft = cursor = null;
    vertex = -1;
    render();
    status("Preview only. This replaces the selected outline. Save to apply or Undo to restore.");
  };
  ui("dwell").onchange = e => {
    if (!editable() || current()?.type !== "no_parking") return;
    if (!e.target.checkValidity()) {
      render();
      return status("Use 1 to 86400 seconds or leave blank for the default.",true);
    }
    checkpoint();
    if (e.target.value === "") delete current().dwell_seconds;
    else current().dwell_seconds = e.target.valueAsNumber;
    render();
  };

  const snapshotState = () => copy({rows,selected,draft});
  function checkpoint(before = snapshotState()) {
    undo.push(before);
    if (undo.length > 100) undo.shift();
    redo = [];
    status("Unsaved changes");
  }
  function restore(state) {
    ({rows,selected,draft} = state);
    cursor = drag = null;
    vertex = -1;
    render();
  }
  function step(from,to) {
    if (!editable() || !from.length || drag) return;
    to.push(snapshotState());
    restore(from.pop());
    status(dirty() ? "Unsaved changes" : "No pending changes");
  }
  ui("undo").onclick = () => step(undo,redo);
  ui("redo").onclick = () => step(redo,undo);

  function selectRow(id) {
    selected = id;
    vertex = -1;
    cursor = null;
    render();
  }
  function drop() {
    rows = rows.filter(z => z.id !== selected);
    draft = null;
    selectRow(rows[0]?.id);
  }
  ui("new").onclick = () => {
    pause();
    checkpoint();
    const kind = current()?.type ?? "trespassing";
    let number = 1;
    const prefix = labels.get(kind) + " ";
    while (rows.some(z => z.name === prefix + number)) number++;
    draft = crypto.randomUUID ? crypto.randomUUID() :
      Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,"0")).join("");
    rows.push({id:draft,type:kind,name:prefix+number,points:[],color:colors(kind),enabled:true,visible:true});
    selectRow(draft);
    ui("list").lastChild.scrollIntoView({block:"nearest"});
    canvas.focus({preventScroll:true});
    status("Place the first vertex.");
  };
  function finish() {
    if (!draft || !editable()) return;
    const error = valid(current().points);
    if (error) return status(error,true);
    checkpoint();
    draft = cursor = null;
    vertex = -1;
    render();
  }
  ui("finish").onclick = finish;
  ui("cancel-draw").onclick = () => { checkpoint(); drop(); status("Drawing canceled."); };
  ui("delete").onclick = () => {
    if (confirm("Delete " + current().name + "? Save to apply this removal.")) { checkpoint(); drop(); }
  };
  ui("clear").onclick = () => {
    if (confirm("Remove every zone for this source? Save to apply this change.")) {
      checkpoint();
      rows = [];
      selectRow(null);
    }
  };
  ui("remove").onclick = () => {
    if (vertex < 0 || !editable() || draft || current().points.length <= 3) return;
    checkpoint();
    current().points.splice(vertex,1);
    selectRow(selected);
  };
  for (const key of ["enabled","visible","color","type"]) {
    ui(key).onchange = e => {
      if (!editable() || !current()) return;
      checkpoint();
      const z = current();
      if (key === "type") {
        const label = labels.get(z.type) + " ";
        if (z.name.startsWith(label) && /^\d+$/.test(z.name.slice(label.length)))
          z.name = labels.get(e.target.value) + " " + (rows.filter(r => r.type === e.target.value).length + 1);
        delete z.dwell_seconds;
        z.color = colors(e.target.value);
      }
      z[key] = e.target.type === "checkbox" ? e.target.checked : e.target.value;
      render();
    };
  }
  ui("name").oninput = e => {
    if (!editable() || !current()) return;
    if (!nameEdit) checkpoint();
    nameEdit = true;
    current().name = e.target.value;
    ui("list").querySelector('[aria-pressed="true"] strong').textContent = e.target.value || "Untitled zone";
    controls();
  };
  ui("name").onblur = () => { nameEdit = false; };

  const clamp = value => Math.min(1, Math.max(0,value));
  function pointer(e) {
    const r = canvas.getBoundingClientRect();
    return [clamp((e.clientX-r.left)/r.width), clamp((e.clientY-r.top)/r.height)];
  }
  function distance(a,b) {
    return Math.hypot((a[0]-b[0])*canvas.clientWidth,(a[1]-b[1])*canvas.clientHeight);
  }
  function contains(points,[x,y]) {
    let inside = false;
    points.forEach(([a,b],i) => {
      const [c,d] = points[(i+1)%points.length];
      if ((b>y) !== (d>y) && x < a + (y-b)*(c-a)/(d-b)) inside = !inside;
    });
    return inside;
  }
  function nearEdge(points,p) {
    return points.findIndex((a,i) => {
      const b = points[(i+1)%points.length];
      const dx = (b[0]-a[0])*canvas.clientWidth, dy = (b[1]-a[1])*canvas.clientHeight;
      const t = clamp(((p[0]-a[0])*canvas.clientWidth*dx + (p[1]-a[1])*canvas.clientHeight*dy)/(dx*dx+dy*dy));
      return distance(p, [a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])]) < 6;
    });
  }
  function place(p) {
    const pts = current().points;
    if (pts.length >= 3 && distance(p,pts[0]) <= 10) return finish();
    if (pts.length >= 64 || pts.some(a => distance(a,p) < 2)) return status("Choose another point or finish.",true);
    checkpoint();
    pts.push(p);
    render();
  }
  canvas.onpointerdown = e => {
    if (!width || !editable() || drag || e.button !== 0) return;
    pause();
    const p = pointer(e);
    if (draft) return place(p);
    let z = current();
    vertex = z?.visible ? z.points.findIndex(a => distance(p,a) < 10) : -1;
    const edge = vertex < 0 && z?.visible ? nearEdge(z.points,p) : -1;
    if (edge !== -1) {
      if (z.points.length >= 64) return status("Use up to 64 points.",true);
      checkpoint();
      vertex = edge+1;
      z.points.splice(vertex,0,p);
      render();
      return;
    }
    if (vertex < 0) {
      if (!z?.visible || !contains(z.points,p))
        z = [...rows].reverse().find(r => r.visible && contains(r.points,p));
      if (!z) return selectRow(null);
      selected = z.id;
    }
    drag = {p, before:snapshotState(), points:copy(z.points), pointer:e.pointerId};
    canvas.setPointerCapture(e.pointerId);
    render();
  };
  canvas.onpointermove = e => {
    if (!width) return;
    const p = pointer(e);
    if (draft) { cursor = p; paint(); return; }
    if (!drag || e.pointerId !== drag.pointer) return;
    const delta = p.map((v,k) => {
      const axis = drag.points.map(a => a[k]);
      return Math.max(-Math.min(...axis), Math.min(1-Math.max(...axis),v-drag.p[k]));
    });
    if (vertex < 0) current().points = drag.points.map(a => a.map((v,k) => clamp(v+delta[k])));
    else current().points[vertex] = p;
    paint();
  };
  canvas.onpointerup = e => {
    if (!drag || e.pointerId !== drag.pointer) return;
    const {before,points} = drag;
    drag = null;
    if (JSON.stringify(points) !== JSON.stringify(current().points)) {
      const error = valid(current().points);
      if (error) { restore(before); return status(error,true); }
      checkpoint(before);
    }
    controls();
  };
  canvas.onlostpointercapture = canvas.onpointercancel = () => { if (drag) restore(drag.before); };
  canvas.onkeydown = e => {
    if (!editable() || drag) return;
    const arrows = {ArrowUp:[0,-1], ArrowDown:[0,1], ArrowLeft:[-1,0], ArrowRight:[1,0]};
    if (e.key === "Delete") return ui("remove").click();
    if (draft && e.key === "Enter") { e.preventDefault(); return place(cursor || [.5,.5]); }
    if (!arrows[e.key] || (!draft && vertex < 0)) return;
    e.preventDefault();
    const move = p => p.map((v,k) => clamp(v+arrows[e.key][k]*(e.shiftKey?20:1)/(k?height:width)));
    if (draft) cursor = move(cursor || [.5,.5]);
    else { checkpoint(); current().points[vertex] = move(current().points[vertex]); }
    controls();
    paint();
  };
  editor.onkeydown = e => {
    if (draft && e.key === "Escape") { e.preventDefault(); ui("cancel-draw").click(); }
    if ((e.ctrlKey || e.metaKey) && e.target !== ui("name") && ["z","y"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      ui(e.shiftKey || e.key.toLowerCase() === "y" ? "redo" : "undo").click();
    }
  };

  function accept(data) {
    revision = data.revision;
    rows = data.zones;
    base = copy(rows);
    undo = []; redo = []; draft = drag = cursor = null;
    selectRow(rows.some(z => z.id === selected) ? selected : rows[0]?.id);
  }
  function syncOptions() {
    const options = [new Option("Default / webcam", "default")];
    if (direct && direct.id !== "default") options.push(new Option(direct.name, direct.id));
    for (const cam of cameras) options.push(new Option(cam.name, cam.id));
    if (cid && !options.some(o => o.value === cid)) options.push(new Option("Disconnected source",cid));
    source.replaceChildren(...options);
    source.value = cid || "default";
  }

  async function open(id) {
    if (!id || saving || (cid && !mayLeave())) { source.value = cid; return; }
    const token = ++epoch;
    cid = id;
    revision = draft = drag = cursor = selected = null;
    base = []; rows = []; undo = []; redo = [];
    syncOptions();
    render();
    status("Loading saved zones…");
    const cam = cameras.find(c => c.id === cid);
    startMedia(admin && cam?.source_type === "file");
    if (live && cam && !cam.running) CG.requestZonePreview?.(id);
    try {
      const res = await CG.csrfFetch("/api/zones?camera_id="+encodeURIComponent(id), {cache:"no-store"});
      const data = await res.json();
      if (epoch !== token) return;
      if (!res.ok || !data.ok || data.camera_id !== id) throw Error(data.error || "Could not read this source.");
      accept(data);
      const legacy = rows.find(z => valid(z.points));
      if (legacy) status(legacy.name + " has a legacy boundary that needs correction. " + valid(legacy.points),true);
      else status(admin ? "Ready. Changes apply after saving." : "Read-only access");
    } catch (err) {
      if (epoch === token) status("Cannot load zones. " + err.message,true);
    }
  }
  ui("save").onclick = async () => {
    if (!editable() || draft || drag || !dirty()) return;
    for (const z of rows) {
      const error = valid(z.points) || (width && height && valid(z.points.map(([x,y]) =>
        [Math.round(x*width)/width,Math.round(y*height)/height])));
      if (!z.name.trim() || error) {
        selectRow(z.id);
        return status(error || "Enter a zone name.",true);
      }
    }
    const payload = {camera_id:cid,revision,zones:rows};
    if (width) Object.assign(payload,{reference_width:width,reference_height:height});
    saving = true;
    render();
    status("Saving…");
    try {
      const res = await CG.csrfFetch("/api/zones", {
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok || !data.ok || data.camera_id !== cid || data.revision !== revision+1)
        throw Error(data.error || "Could not confirm the save.");
      accept(data);
      status("Changes saved. " + rows.length + " zones configured.",false,true);
      CG.refreshZoneWall?.();
    } catch (err) {
      status("Save failed. " + err.message + " Your edits are still here.",true);
    } finally {
      saving = false;
      render();
    }
  };
  function leave() {
    if (!mayLeave()) return false;
    epoch++;
    exitExpanded();
    releaseMedia();
    revision = draft = drag = null;
    rows = []; base = [];
    return true;
  }
  function close() {
    if (!leave()) return;
    dialog.close();
    page.append(editor);
  }
  dialog.oncancel = e => { e.preventDefault(); close(); };
  ui("close").onclick = close;
  ui("cancel").onclick = () => {
    if (dialog.open) return close();
    if (!mayLeave()) return;
    accept({revision,zones:copy(base)});
    status("Changes discarded.");
  };
  ui("refresh").onclick = () => open(cid);
  source.onchange = () => open(source.value);
  function exitExpanded() {
    editor.classList.remove("ze-expanded");
    if (document.fullscreenElement === editor) document.exitFullscreen();
  }
  ui("expand").onclick = async () => {
    if (document.fullscreenElement || editor.classList.contains("ze-expanded")) return exitExpanded();
    try { await editor.requestFullscreen(); }
    catch { editor.classList.add("ze-expanded"); }
  };
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && editor.classList.contains("ze-expanded") && !e.defaultPrevented) {
      e.preventDefault();
      exitExpanded();
    }
  });
  window.addEventListener("beforeunload", e => {
    if (dirty()) { e.preventDefault(); e.returnValue = true; }
  });
  CG.leaveZoneEditor = () => !page.classList.contains("active") || leave();
  CG.openZoneEditor = id => {
    dialog.append(editor);
    dialog.showModal();
    open(id);
  };
  CG.selectZoneCamera = id => { if (shown() && id !== cid) open(id); };
  CG.resizeZoneCanvas = () => {
    if (!shown()) return;
    if (revision === null) open(direct?.id || cid || CG.bootstrap.wall.monitoredCameraId || cameras[0]?.id || "default");
    else resize();
  };
  CG.syncZoneDirect = data => {
    if (!("direct_source_running" in data)) return;
    const next = data.direct_zone_id ? {id:data.direct_zone_id,name:"Current input · " + data.source_label} : null;
    if (next?.id === direct?.id) return;
    direct = next;
    syncOptions();
    if (direct && shown() && !dialog.open && !dirty() && !saving) open(direct.id);
  };
  CG.syncZoneSources = list => {
    const signature = items => JSON.stringify(items.map(c => [c.id,c.name]));
    const changed = signature(cameras) !== signature(list);
    cameras = list;
    if (changed) syncOptions();
  };
  // Check for edits from another tab without replacing a draft or restarting playback.
  setInterval(async () => {
    if (!shown() || document.hidden || saving || revision === null) return;
    const token = epoch, expected = revision;
    try {
      const res = await CG.csrfFetch("/api/zones?camera_id="+encodeURIComponent(cid), {cache:"no-store"});
      const data = await res.json();
      if (token !== epoch || expected !== revision || saving || !res.ok || data.revision === revision) return;
      if (dirty()) return status("Zones changed elsewhere. Reload to discard edits and get the latest version.",true);
      accept(data);
      status("Zones updated from the server.");
    } catch { /* Keep the current editor intact while offline. */ }
  },4000);
  controls();
})();
