(() => {
  "use strict";
  const el = id => document.getElementById("inc-" + id);
  const filters = el("filters"), modal = el("detail"), grid = el("grid");
  if (!filters) return;
  const categories = {garbage:"Littering", trespassing:"Trespassing", noparking:"No parking", unknown:"Unclassified"};
  const actions = {pending:"Pending", accepted:"Accepted", rejected:"Rejected", investigate:"Investigate"};
  const roles = {original:"Original", annotated:"Annotated", before:"Before", onset:"Onset",
    decision:"Decision", after:"After", clip:"Play clip", historical:"Historical", overlay:"Overlay"};
  const seconds = t => t == null ? "Unrecorded" : t.toFixed(2)+" s";
  const node = (tag, text, cls) => {
    const item = document.createElement(tag);
    if (cls) item.className = cls;
    if (text != null) item.textContent = text;
    return item;
  };
  const button = (label, fn) => {
    const b = node("button",label,"btn btn-secondary");
    b.type = "button";
    b.onclick = fn;
    return b;
  };
  const image = (url, alt) => {
    const img = node("img");
    img.alt = alt;
    img.src = url;
    img.onerror = () => img.replaceWith(node("span","Asset unavailable"));
    return img;
  };
  let category = "", page = 1, serial = 0, admin = false, openId;
  const manage = el("manage");
  const checks = () => [...grid.querySelectorAll("input[data-demo]")];
  const operational = () => [...grid.querySelectorAll("input[data-operational]")];
  let deleting = false;
  function selection() {
    if (!manage) return;
    const list = checks(), count = list.filter(c=>c.checked).length;
    el("all").disabled = !list.length || deleting;
    el("all").checked = !!count && count === list.length;
    el("all").indeterminate = !!count && count < list.length;
    el("delete").disabled = !count || deleting;
    el("delete").textContent = "Delete selected ("+count+")";
    el("reset").disabled = deleting;
    el("category").hidden = !category;
    el("category").textContent = "Delete all "+categories[category]+" demos";
    el("category").disabled = deleting;
    const ops=operational().filter(c=>c.checked);
    el("operational").hidden = !ops.length;
    el("operational").disabled = deleting;
    el("operational").textContent = "Delete operational selection ("+ops.length+")";
  }
  async function removeDemo(ids, byCategory=false) {
    if (!admin || deleting) return;
    const warning = "This permanently removes demo snapshots, clips and records. Turn off the affected AI first.";
    if (byCategory) {
      if (!category || !confirm("Delete ALL "+categories[category]+" demos across every camera, date and page? "+warning)) return;
      return removeEvidence("demo",{confirm:"DELETE CATEGORY",category});
    }
    if (ids ? !confirm("Delete "+ids.length+" demo incident(s)? "+warning) :
        prompt("Reset ALL demo history across every camera and filter? "+warning+" Type RESET DEMO to confirm.") !== "RESET DEMO") return;
    return removeEvidence("demo",ids ? {ids,confirm:"DELETE DEMO"} : {confirm:"RESET DEMO"});
  }
  function removeOperational(ids) {
    if (!admin || deleting || !ids.length) return;
    const reason=prompt("Record a reason for permanently deleting "+ids.length+" operational incident(s). This action is audited.")?.trim();
    if (!reason || prompt("This removes operational records, snapshots and clips. Type DELETE OPERATIONAL to confirm.")!=="DELETE OPERATIONAL") return;
    return removeEvidence("operational",{ids,reason,confirm:"DELETE OPERATIONAL"});
  }
  async function removeEvidence(scope,body) {
    deleting = true;
    selection();
    const status = modal.open ? el("error") : el("result");
    status.textContent = "Removing evidence…";
    try {
      const data = await api("incidents/"+scope+"/delete",body);
      if (modal.open) modal.close();
      el("result").textContent = "Deleted "+data.deleted+" "+scope+" incident(s)."+
        (scope==="demo"?" Restart AI to analyse again.":"")+
        (data.pending ? " "+data.pending+" files await cleanup. Close open clips and restart CivicGuard." : "");
      page = 1;
      await load();
    } catch (e) {
      (modal.open ? el("error") : el("result")).textContent = e.message;
    } finally { deleting = false; selection(); }
  }
  if (manage) {
    el("all").onchange = e => { checks().forEach(c=>c.checked=e.target.checked); selection(); };
    el("delete").onclick = () => removeDemo(checks().filter(c=>c.checked).map(c=>c.dataset.demo));
    el("reset").onclick = () => removeDemo(null);
    el("category").onclick = () => removeDemo(null,true);
    el("operational").onclick = () => removeOperational(operational().filter(c=>c.checked).map(c=>c.dataset.operational));
  }
  async function api(path, body) {
    const r = await CivicGuard.csrfFetch("/api/" + path, body === undefined ? {} :
      {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const data = await r.json().catch(() => null);
    if (!r.ok || !data) throw Error(data?.error || "Could not load incident data. Refresh to retry.");
    return data;
  }
  function score(row) {
    const m = row.meta;
    if (m.confidence == null || row.lifecycle === "historical") return "";
    if (m.score_type === "persistent_pixel_fraction") return "Persistent pixels "+(100*m.confidence).toFixed(1)+"%";
    if (m.score_type === "changed_pixel_fraction") return "Changed pixels "+(100*m.confidence).toFixed(1)+"%";
    return m.score_type === "uncalibrated_action_score" ? "Action score "+m.confidence.toFixed(3)+" (uncalibrated)" :
      "Detector "+(100*m.confidence).toFixed(1)+"%";
  }
  function tags(row) {
    const result = node("div",null,"inc-tags");
    const status = node("span","Evidence · "+row.state);
    status.dataset.status = row.state;
    result.append(status,node("span",row.review==="ai_detected" ? "AI-detected demo" :
      "Review · "+(actions[row.review] || row.review)));
    return result;
  }
  function card(row) {
    const b = button("",() => open(row.id));
    b.className = "inc-card";
    b.dataset.id = row.id;
    b.dataset.category = row.category;
    const good = row.assets.filter(a=>a.valid);
    const thumb = good.find(a=>a.role==="annotated") || good.find(a=>a.role!=="clip");
    const poster = node("div",null,"inc-poster");
    poster.append(thumb ? image(thumb.url,"Open "+categories[row.category]+" evidence") :
      node("span",["pending","processing"].includes(row.state) ? "Preparing evidence" : "No readable snapshot"),
      node("b",row.scope.toUpperCase()));
    const body = node("div",null,"inc-body"), title = node("div",null,"inc-row");
    title.append(node("strong",categories[row.category]),node("span","#"+row.id.slice(-8),"inc-id"));
    const zone = row.meta.zone_id;
    body.append(title,node("span",row.meta.camera_name || row.source),node("span",
      (row.stamp || "Time unrecorded")+" · "+(zone ? "Zone "+zone.slice(0,8) : "Zone unrecorded"),"inc-sub"),
      node("span",[good.length+" assets",good.some(a=>a.role==="clip")?"Video":"No video",score(row)]
        .filter(Boolean).join(" · "),"inc-sub"),tags(row));
    b.append(poster,body);
    if (admin && manage && (row.scope==="demo" || row.deletion_block===null)) {
      const wrapper=node("div",null,"inc-selectable"), label=node("label"), check=node("input");
      check.type="checkbox";
      const scope=row.scope==="demo"?"demo":"operational";
      check.dataset[scope]=row.id;
      check.onchange=selection;
      label.append(check,"Select "+scope+" #"+row.id.slice(-8));
      wrapper.append(label,b);
      return wrapper;
    }
    return b;
  }
  async function load(quiet=false) {
    const key = ++serial;
    const params = new URLSearchParams(new FormData(filters));
    params.set("category",category);
    params.set("page",page);
    if (!quiet) el("message").textContent = "Loading…";
    try {
      const data = await api("incidents?"+params);
      if (key !== serial) return;
      admin = data.admin;
      if (manage) manage.hidden = !admin;
      const warnings = data.storage?.warnings || [];
      el("capacity").textContent = warnings.join(" ");
      el("capacity").hidden = !warnings.length;
      const select = filters.elements.source, source = select.value;
      select.replaceChildren(new Option("All cameras",""));
      for (const [id,label] of Object.entries(data.sources)) select.add(new Option(label,id));
      select.value=source;
      el("session").hidden = !(admin && data.files.includes(source));
      el("count").textContent = data.total+" incidents · "+data.asset_count+" indexed assets";
      el("message").textContent = !data.total ? "No incidents match these filters. Try another date or source." :
        "Source times are shown in seconds. Demos and tests are excluded from operational totals.";
      grid.replaceChildren(...data.items.map(card));
      selection();
      el("prev").disabled = page<=1;
      el("next").disabled = page*data.limit>=data.total;
      el("page").textContent = "Page "+page+" of "+Math.max(1,Math.ceil(data.total/data.limit));
    } catch(e) {
      if (key===serial) {
        grid.replaceChildren();
        selection();
        el("count").textContent="Archive unavailable";
        el("message").textContent=e.message;
      }
    }
  }
  function viewer(row) {
    const panel = node("div"), screen = node("div"), strip=node("div",null,"inc-strip");
    const caption = node("p",null,"inc-sub");
    screen.id = "inc-screen";
    panel.append(screen,strip,caption);
    let first;
    for (const role of ["annotated","original","historical","overlay","before","onset","decision","after","clip"]) {
      const asset = row.assets.find(a=>a.role===role && a.valid);
      if (!asset) continue;
      const video = role==="clip";
      const b = button(roles[role],()=>{
        strip.querySelectorAll("button").forEach(item=>item.setAttribute("aria-pressed",item===b));
        const item = video ? node("video") : image(asset.url,roles[role]);
        screen.replaceChildren(item);
        if (video) {
          item.controls=true;
          item.playsInline=true;
          item.onerror=()=>{el("error").textContent="Clip unavailable. Reopen to check asset integrity."};
          item.src=asset.url;
          item.play().catch(()=>{});
        }
        caption.textContent = [roles[role],asset.width+" × "+asset.height,
          video ? seconds(asset.duration)+" · "+asset.samples+" samples · "+seconds(asset.timestamps[0])+
          " to "+seconds(asset.timestamps.at(-1)) : seconds(asset.time)].join(" · ");
      });
      b.dataset.role = role;
      b.className = "";
      if (!video) b.prepend(image(asset.url,""));
      strip.append(b);
      first ||= b;
    }
    if (first) first.click();
    else screen.textContent="No viewable evidence yet.";
    if (row.error) panel.append(node("p",row.error));
    return panel;
  }
  async function submit(path, data) {
    const id = openId;
    try {
      await api(path,data);
      if (openId===id) await open(id);
      load(true);
    } catch(e) { el("error").textContent=e.message; }
  }
  function facts(row) {
    const m = row.meta, section = node("div",null,"inc-facts"), dl = node("dl");
    const linked = m.review_id;
    section.append(tags(row),dl);
    const add = (label,value) => {
      if (value != null && value!=="") dl.append(node("dt",label),node("dd",value));
    };
    add("Incident",row.id);
    add("Source",row.scope.toUpperCase()+" · "+(m.camera_name||row.source));
    add("Recorded",row.stamp);
    add("Session",row.session);
    add("Zone",[...new Set([m.zone_id,...(m.zone_ids||[])].filter(Boolean))].join(", ") || "Unrecorded");
    add("Revision",m.revision);
    add("Track",m.track_id);
    if (row.review==="ai_detected") {
      add("Publication","Automatic AI detection · no administrator decision");
      add("Person track",m.actor_id);
      add("Landing",seconds(m.landed));
    }
    add("Stage",row.lifecycle);
    add(m.full_view?"Est. onset":"Start",seconds(row.start));
    add("Decision",seconds(row.confirmed));
    add("Last seen",seconds(row.ended));
    if (row.category==="noparking" && row.start!=null)
      add("Dwell",seconds(row.confirmed-row.start)+" observed · "+seconds(m.required_seconds)+" required");
    add("Rule",m.verification);
    add("Subtype",m.subtype);
    add("Model",m.model);
    add("Ultralytics",m.model_version);
    if (m.stationary?.length) {
      const trace=node("details");
      trace.append(node("summary","Stationary observations · "+m.stationary.length));
      for (const [t,x,y] of m.stationary) trace.append(node("div",seconds(t)+" · ground point ("+x+", "+y+")","inc-sub"));
      section.append(trace);
    }
    add("Profile",m.profile==="academic_demo"?"Recorded video · YOLO26n":m.profile);
    if (m.recording_end!=null) add("Available source", "0 s – "+seconds(m.recording_end));
    add("Score",score(row));
    if (m.action_sha256) add("Model SHA",m.action_sha256.slice(0,16));
    if (row.retry) section.append(button("Retry encoding",()=>submit("incidents/"+row.id+"/retry",{})));
    if (admin && manage && row.scope==="demo") {
      const remove=button("Delete demo incident",()=>removeDemo([row.id]));
      remove.classList.add("inc-delete");
      section.append(remove);
    }
    if (admin && manage && row.deletion_block!==undefined) {
      section.append(row.deletion_block ? node("p",row.deletion_block,"inc-sub") :
        button("Delete operational incident",()=>removeOperational([row.id])));
    }
    if (m.review_blocked) section.append(node("p","Disposal review storage failed · "+m.review_blocked));
    if (admin && row.review!=="ai_detected" && !m.review_blocked && (!linked || row.review==="pending")) {
      section.append(node("h3","Review decision"));
      const decisions = {accepted:"confirmed", rejected:"rejected", investigate:"inconclusive"};
      for (const [key,label] of Object.entries(actions)) {
        if (key===row.review || linked && !decisions[key]) continue;
        const b = button(label,()=>{
          if (linked && !window.confirm("Record this final disposal decision? Acceptance also publishes a reviewed alert.")) return;
          if (linked) submit("garbage/reviews/"+linked+"/decision",{decision:decisions[key]});
          else submit("incidents/"+row.id+"/review",{review:key,version:row.version});
        });
        b.dataset.decision=key;
        section.append(b);
      }
    }
    for (const d of row.decisions) section.append(node("div",
      new Date(d.decided*1000).toLocaleString()+" · "+d.reviewer+" · "+d.decision,"inc-sub"));
    return section;
  }
  let refreshPending;
  async function open(id,refresh=false) {
    clearTimeout(refreshPending);
    openId=id;
    if (!modal.open) modal.showModal();
    el("error").textContent="";
    if(!refresh)el("content").textContent="Loading evidence…";
    try {
      const row = await api("incidents/"+id);
      if (openId!==id) return;
      el("title").textContent=categories[row.category]+" · "+row.stamp;
      el("content").replaceChildren(viewer(row),facts(row));
      if(["pending","processing"].includes(row.state)){
        refreshPending=setTimeout(()=>{
          if(modal.open && openId===id)open(id,true);
        },1000);
      }
    } catch(e) { el("content").replaceChildren(); el("error").textContent=e.message; }
  }
  CivicGuard.openIncident=id=>open(id);
  el("close").onclick=()=>modal.close();
  modal.onclose=()=>{
    // A queued close event can arrive after a fast click has reopened the dialog.
    if (!modal.open) {openId=null;el("content").replaceChildren();}
  };
  el("prev").onclick=()=>{page--;load()};
  el("next").onclick=()=>{page++;load()};
  el("refresh").onclick=()=>load();
  el("session").onclick=async()=>{
    if (!window.confirm("Treat the next run of this stopped file camera as a separate analysis? Existing evidence will be kept.")) return;
    try {
      await api("incidents/sources/"+encodeURIComponent(filters.elements.source.value)+"/new-session",{});
      el("message").textContent="New session saved. Start AI monitoring to run it.";
    } catch(e) { el("message").textContent=e.message; }
  };
  filters.onchange=()=>{page=1;load()};
  filters.onsubmit=e=>e.preventDefault();
  const chips=document.querySelectorAll("[data-incident-category]");
  chips.forEach(b=>b.onclick=()=>{
    category=b.dataset.incidentCategory;
    chips.forEach(x=>{x.classList.toggle("active",x===b);x.setAttribute("aria-pressed",x===b)});
    page=1;load();
  });
  const section=document.getElementById("evidence");
  const update=()=>{if(section.classList.contains("active")&&!modal.open&&!document.hidden&&!filters.contains(document.activeElement)
    && !deleting && !grid.querySelector("input:checked"))load(true)};
  new MutationObserver(update).observe(section,{attributes:true,attributeFilter:["class"]});
  setInterval(update,15000);
  const history = document.getElementById("demo-history");
  if (history) {
    // The same evidence dialog opens from Live view and Violations, where
    // the Evidence Dossier section itself is hidden.
    document.body.append(modal);
    const latest = document.getElementById("demo-latest");
    let busy=false, signature;
    function entry(row) {
      const b=button("",()=>open(row.id));
      b.className="demo-entry";
      b.dataset.incident=row.id;
      const poster=row.assets.find(a=>a.role==="annotated" && a.valid);
      if (poster) b.append(image(poster.url,"Annotated "+categories[row.category]+" evidence"));
      const text=node("span");
      text.append(node("strong",categories[row.category]+(row.category==="garbage"?" · "+row.meta.subtype:"")),
        node("span",row.meta.camera_name || row.source),
        node("small",row.stamp+" · "+score(row)),
        node("small",["pending","processing"].includes(row.state) ? "Saving evidence…" : "Evidence · "+row.state));
      b.append(text);
      return b;
    }
    async function refreshDemo() {
      if (busy || document.hidden || modal.open) return;
      const live=document.querySelector("#live.active");
      if (!live && !document.querySelector("#violations.active")) return;
      busy=true;
      try {
        const data=await api("incidents?scope=demo&review=ai_detected&limit=50");
        const camera=document.getElementById("cctv-stream-img")?.dataset.boundCam;
        const current=data.items.find(r=>!camera || r.source===camera);
        const key=JSON.stringify([camera,data.total,data.items.map(r=>[r.id,r.state,r.assets.length])]);
        if (key===signature) return;
        document.getElementById("demo-total").textContent=data.total+" recorded";
        history.replaceChildren(...data.items.map(entry));
        if (!data.total) history.textContent="No AI-detected demo violations yet.";
        latest.replaceChildren(current ? entry(current) : "Waiting for a verified violation on this camera.");
        signature=key;
      } catch {
        latest.textContent=history.textContent="Demo history unavailable. Retrying…";
        signature=null;
      } finally {busy=false;}
    }
    for (const id of ["live","violations"]) {
      new MutationObserver(refreshDemo).observe(document.getElementById(id),{attributes:true,attributeFilter:["class"]});
    }
    setInterval(refreshDemo,1500);
    refreshDemo();
  }
  load();
})();
