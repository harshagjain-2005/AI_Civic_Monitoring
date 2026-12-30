(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  let rows = [], active, timer, loaded;
  const say = text => { el("notice").textContent = text; };
  async function api(path, method = "GET", data) {
    const res = await fetch("/api/garbage/" + path, {
      method, headers: {"X-CSRFToken": csrf, "Content-Type":"application/json"},
      body: data === undefined ? undefined : JSON.stringify(data)
    });
    const result = await res.json();
    if (!res.ok) throw Error(result.error || "Request failed");
    return result;
  }
  function listen(id, fn, event = "click") {
    el(id).addEventListener(event, async () => {
      try { await fn(); } catch (e) { say(e.message); }
    });
  }
  function stop() {
    clearTimeout(timer);
    timer = null;
    el("play").textContent = "Play";
  }
  function frame(i) {
    el("seek").value = i;
    el("still").src = "/api/garbage/reviews/" + active.id + "/frames/" + i +
      (el("overlay").checked ? "?annotate=1" : "");
    el("stamp").textContent = (active.timestamps[i] - active.release).toFixed(2) + " s";
  }
  function select() {
    stop();
    active = rows[el("queue").selectedIndex];
    el("case").hidden = !active || active.status === "expired";
    if (el("case").hidden) return;
    el("summary").textContent = [active.camera_id, active.action, active.label, active.reason,
      active.actor_id == null ? "No actor assigned" : "Track " + active.actor_type + " " + active.actor_id,
      active.source_file, active.offset_seconds == null ? "" : active.offset_seconds.toFixed(2) + " s into file",
      active.zone_id, active.score_type && active.score_type.replaceAll("_", " ") + " " + active.confidence.toFixed(2),
      active.status==="ai_detected" ? "AI-detected demo" : active.status, active.reviewer].filter(Boolean).join(" · ");
    el("actions").hidden = active.status !== "pending" && !(active.status === "confirmed" && !active.projected);
    el("seek").max = active.timestamps.length - 1;
    frame(active.interaction_frame);
  }
  async function refresh(older = false) {
    stop();
    const health = await api("health");
    const slots = health.registered_ai;
    if (slots) {
      el("coverage").textContent = [
        "Profile " + health.profile,
        "Registered cameras using AI " + slots.active.length + "/" + slots.limit,
        ...slots.active.map(id => {
          const row = health.cameras[id];
          if (health.mode === "disabled" || health.mode === "legacy") return id;
          if (!row || !row.frames) return id + " (no processed disposal frames yet)";
          if (!row.configured) return id + " (no monitored disposal area)";
          if (row.action_error) return id + " (action model failed, using fallback)";
          if (row.action_active) return id + " (" + row.action_windows + " action windows)";
          return id + " (rule checks)";
        })
      ].join(" · ");
    }
    el("health").textContent = JSON.stringify(health, null, 2);
    const suffix = older && rows.length ? "?before=" + rows.at(-1).created : "";
    rows = await api("reviews" + suffix);
    el("older").disabled = rows.length < 50;
    el("queue").replaceChildren(...rows.map(r => new Option([
      r.status==="ai_detected" ? "AI-detected demo" : r.status, r.timestamp, r.camera_id, r.action].join(" · "), r.id)));
    if (!rows.length) el("queue").add(new Option("No reviews available"));
    select();
  }
  listen("reload", () => refresh());
  listen("older", () => refresh(true));
  listen("queue", select, "change");
  listen("play", () => {
    if (timer) return stop();
    el("play").textContent = "Pause";
    let i = Number(el("seek").value);
    if (i >= active.timestamps.length-1) i = 0;
    function tick() {
      frame(i);
      if (++i >= active.timestamps.length) return stop();
      timer = setTimeout(tick, 1000 * (active.timestamps[i]-active.timestamps[i-1]));
    }
    tick();
  });
  listen("seek", () => { stop(); frame(+el("seek").value); }, "input");
  listen("overlay", () => frame(+el("seek").value), "change");
  listen("before", () => { stop(); frame(0); });
  listen("release", () => { stop(); frame(active.interaction_frame); });
  listen("after", () => { stop(); frame(active.timestamps.length-1); });
  el("still").onerror = () => { stop(); say("Evidence unavailable. Refresh before reviewing."); el("actions").hidden = true; };
  for (const btn of document.querySelectorAll("[data-decision]")) {
    btn.onclick = async () => {
      const decision = btn.dataset.decision;
      if (!window.confirm("Record decision as " + decision + "?")) return;
      try {
        await api("reviews/" + active.id + "/decision", "POST", {decision});
        say("Decision recorded.");
        await refresh();
      } catch (e) { say(e.message); }
    };
  }
  listen("cid", () => { el("save").disabled = true; }, "input");
  listen("load", async () => {
    const cid = el("cid").value.trim();
    const p = await api("policies/" + encodeURIComponent(cid));
    loaded = cid;
    el("policy").value = JSON.stringify(p, null, 2);
    el("save").disabled = false;
  });
  listen("save", async () => {
    if (loaded !== el("cid").value.trim()) throw Error("Reload the camera policy.");
    await api("policies/" + encodeURIComponent(loaded), "PUT", JSON.parse(el("policy").value));
    say("Saved policy for " + loaded);
  });
  refresh().catch(e => say(e.message));
})();
