// ==========================================================================
// CivicGuard AI — Core Utilities (CSRF, Theme, Popovers, Lightbox, Toasts, Fallbacks)
// ==========================================================================
(function () {
  "use strict";

  const CG = (window.CivicGuard = window.CivicGuard || {});
  const themeListeners = [];

  CG.escape = (value) => {
    const span = document.createElement("span");
    span.textContent = String(value ?? "");
    return span.innerHTML.replaceAll('"', "&quot;").replaceAll("'", "&#39;");
  };

  // 1. Bootstrap JSON
  CG.bootstrap = {};
  const bootEl = document.getElementById("civicguard-bootstrap");
  if (bootEl) {
    try {
      CG.bootstrap = JSON.parse(bootEl.textContent || "{}") || {};
    } catch (e) {
      console.warn("Bootstrap JSON parse failed:", e);
    }
  }

  // 2. CSRF & Auth-aware fetch helper
  CG.csrfToken = function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  };

  let redirecting = false;
  CG.csrfFetch = async function (url, options) {
    const opts = Object.assign({}, options || {});
    const headers = Object.assign(
      { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" },
      opts.headers || {}
    );
    const method = (opts.method || "GET").toUpperCase();
    if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
      headers["X-CSRFToken"] = CG.csrfToken();
    }
    opts.headers = headers;

    const res = await fetch(url, opts);
    if (res.status === 401 && !window.location.pathname.startsWith("/login")) {
      if (!redirecting) {
        redirecting = true;
        window.location.replace("/login?next=" + encodeURIComponent(window.location.pathname + window.location.hash));
      }
      throw new Error("Session expired");
    }
    return res;
  };

  // 3. CSP-safe Image Error Fallback Handler
  document.addEventListener(
    "error",
    (e) => {
      const img = e.target;
      if (!img || img.tagName !== "IMG" || !img.classList.contains("js-fallback-img")) return;
      img.classList.add("hidden");
      const wrap = img.parentElement;
      if (wrap) {
        const fb = wrap.querySelector("[data-fallback-icon]");
        if (fb) fb.classList.remove("hidden");
      }
    },
    true
  );

  // 4. Theme Management (Dark / Light / System)
  const themeSelect = document.getElementById("theme-select");
  const THEME_KEY = "civicguard-theme";
  const VALID_THEMES = ["dark", "light", "system"];

  CG.onThemeChange = function (fn) {
    if (typeof fn === "function") themeListeners.push(fn);
  };

  function applyTheme(theme, persist) {
    const chosen = VALID_THEMES.includes(theme) ? theme : "dark";
    document.body.classList.remove("theme-dark", "theme-light", "theme-system");
    document.body.classList.add("theme-" + chosen);
    if (themeSelect) themeSelect.value = chosen;
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, chosen);
      } catch (_) {}
    }
    requestAnimationFrame(() => themeListeners.forEach((fn) => fn(chosen)));
  }

  let initialTheme = "dark";
  try {
    initialTheme = localStorage.getItem(THEME_KEY) || "dark";
  } catch (_) {}
  applyTheme(initialTheme, false);

  if (themeSelect) {
    themeSelect.addEventListener("change", () => applyTheme(themeSelect.value, true));
  }
  const sysQuery = window.matchMedia && window.matchMedia("(prefers-color-scheme: light)");
  if (sysQuery && sysQuery.addEventListener) {
    sysQuery.addEventListener("change", () => {
      if (document.body.classList.contains("theme-system")) {
        requestAnimationFrame(() => themeListeners.forEach((fn) => fn("system")));
      }
    });
  }

  // 5. Account Dropdown & Notification Bell Popover
  const accBtn = document.getElementById("account-menu-btn");
  const accDrop = document.getElementById("account-dropdown");
  const notifBtn = document.getElementById("notif-bell");
  const notifPop = document.getElementById("notif-popover");

  function closeHeaderPopovers() {
    if (accDrop && accBtn) {
      accDrop.classList.remove("open");
      accBtn.setAttribute("aria-expanded", "false");
    }
    if (notifPop && notifBtn) {
      notifPop.classList.remove("open");
      notifBtn.setAttribute("aria-expanded", "false");
    }
  }

  if (accBtn && accDrop) {
    accBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !accDrop.classList.contains("open");
      closeHeaderPopovers();
      if (willOpen) {
        accDrop.classList.add("open");
        accBtn.setAttribute("aria-expanded", "true");
      }
    });
  }

  if (notifBtn && notifPop) {
    notifBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !notifPop.classList.contains("open");
      closeHeaderPopovers();
      if (willOpen) {
        notifPop.classList.add("open");
        notifBtn.setAttribute("aria-expanded", "true");
      }
    });
  }

  document.addEventListener("click", (e) => {
    if (accDrop && !accDrop.contains(e.target) && e.target !== accBtn) {
      accDrop.classList.remove("open");
      if (accBtn) accBtn.setAttribute("aria-expanded", "false");
    }
    if (notifPop && !notifPop.contains(e.target) && e.target !== notifBtn) {
      notifPop.classList.remove("open");
      if (notifBtn) notifBtn.setAttribute("aria-expanded", "false");
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (accDrop?.classList.contains("open")) accBtn.focus();
    if (notifPop?.classList.contains("open")) notifBtn.focus();
    closeHeaderPopovers();
  });

  // Keep the same search and theme controls when moving between breakpoints.
  document.querySelector(".skip-link")?.addEventListener("click", e => {
    e.preventDefault();
    document.getElementById("main-content").focus();
  });
  const sidebar = document.getElementById("primary-nav");
  const navToggle = document.getElementById("nav-toggle");
  const mobile = matchMedia("(max-width: 760px)");
  const tablet = matchMedia("(max-width: 1024px)");
  const main = document.querySelector(".main-column");
  const focusables = (root) => Array.from(root.querySelectorAll(
    'button:enabled, a[href], input:enabled, select:enabled, [tabindex="0"], summary'
  )).filter(el => el.getClientRects().length && !el.closest("[inert]"));

  if (sidebar && navToggle) {
    const theme = themeSelect.closest(".theme-switcher");
    const actions = document.querySelector(".header-actions");
    const search = actions.querySelector(".search-box");
    const telemetry = sidebar.querySelector(".wall-telemetry-strip");
    const close = document.createElement("button");
    close.className = "btn btn-sm";
    close.textContent = "Close navigation";
    sidebar.prepend(close);
    const toggleNav = (open) => {
      sidebar.classList.toggle("open", open);
      navToggle.setAttribute("aria-expanded", String(open));
      main.inert = open;
      if (open) close.focus();
      else if (mobile.matches) navToggle.focus();
    };
    const arrange = () => {
      if (sidebar.classList.contains("open")) toggleNav(false);
      close.hidden = !mobile.matches;
      if (mobile.matches) {
        sidebar.append(theme);
        if (search) document.querySelector("#violations").prepend(search);
      } else {
        actions.insertBefore(theme, notifBtn?.parentElement || accBtn.parentElement);
        if (search) actions.prepend(search);
      }
      if (telemetry) {
        if (tablet.matches) document.getElementById("camera-wall-root").after(telemetry);
        else sidebar.append(telemetry);
      }
    };
    arrange();
    mobile.addEventListener("change", arrange);
    tablet.addEventListener("change", arrange);
    navToggle.addEventListener("click", () => toggleNav(true));
    document.addEventListener("click", (e) => {
      if (sidebar.classList.contains("open") && !navToggle.contains(e.target) &&
          (!sidebar.contains(e.target) || e.target.closest("a") || e.target === close)) toggleNav(false);
    });
    document.addEventListener("keydown", (e) => {
      if (sidebar.classList.contains("open") && e.key === "Escape") toggleNav(false);
    });
  }

  // Each overlay owns keyboard focus until dismissed, including a nested viewer.
  const overlays = Array.from(document.querySelectorAll('[role="dialog"]'));
  const stack = [];
  const syncOverlay = (el) => {
    const visible = el.classList.contains("open") ||
      (el.classList.contains("wall-modal") && !el.classList.contains("hidden"));
    const index = stack.findIndex(entry => entry.el === el);
    if (visible && index < 0) {
      stack.push({ el, previous: document.activeElement });
      if (!el.contains(document.activeElement)) focusables(el)[0]?.focus();
    } else if (!visible && index >= 0) {
      const [entry] = stack.splice(index, 1);
      if (index === stack.length) {
        const fallback = stack.at(-1)?.el || document.getElementById("main-content");
        if (entry.previous?.getClientRects().length && entry.previous !== document.body)
          entry.previous.focus({ preventScroll: true });
        else fallback?.focus({ preventScroll: true });
      }
    }
  };
  const observer = new MutationObserver(records => records.forEach(({target}) => syncOverlay(target)));
  overlays.forEach(el => observer.observe(el, { attributes: true, attributeFilter: ["class"] }));
  document.addEventListener("keydown", e => {
    const dialog = stack.at(-1)?.el;
    const root = dialog || (sidebar?.classList.contains("open") ? sidebar : null);
    if (!root) return;
    if (e.key === "Escape" && dialog) {
      e.stopImmediatePropagation();
      dialog.querySelector("button[data-close-modal], #drawer-close, #lightbox-close")?.click();
    } else if (e.key === "Tab") {
      const items = focusables(root);
      const first = items[0], last = items.at(-1);
      if (!items.includes(document.activeElement) || document.activeElement === (e.shiftKey ? first : last)) {
        e.preventDefault();
        (e.shiftKey ? last : first)?.focus();
      }
    } else if (e.key === "/") e.stopImmediatePropagation();
  }, true);

  const pressedObserver = new MutationObserver(records => {
    for (const {target} of records) target.setAttribute("aria-pressed", String(target.classList.contains("active")));
  });
  document.querySelectorAll(".layout-btn,.zone-mode-pill,.source-tab,.filter-chip").forEach(el => {
    el.setAttribute("aria-pressed", String(el.classList.contains("active")));
    pressedObserver.observe(el, { attributes: true, attributeFilter: ["class"] });
  });
  document.addEventListener("submit", e => {
    const form = e.target;
    const row = form.closest("[data-username]");
    if (!row) return;
    const prompt = { change_role: "Change the role of", reset_password: "Reset the password for", toggle_active: "Change account access for" }[form.elements.namedItem("action")?.value];
    if (prompt && !confirm(prompt + " " + row.dataset.username + "?")) e.preventDefault();
  });

  // 6. Password Toggles, Login Lockout Countdown & Admin Create User Modal
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-toggle-pw]");
    if (!btn) return;
    const target = document.getElementById(btn.getAttribute("data-toggle-pw"));
    if (!target) return;
    target.type = target.type === "password" ? "text" : "password";
    btn.setAttribute("aria-label", btn.getAttribute("aria-label").replace(/^(Show|Hide)/, target.type === "text" ? "Hide" : "Show"));
  });

  const loginForm = document.getElementById("login-form");
  const loginSubmit = document.getElementById("login-submit");
  if (loginForm && loginSubmit) {
    loginForm.addEventListener("submit", () => {
      loginSubmit.disabled = true;
      const lbl = loginSubmit.querySelector("[data-submit-label]");
      if (lbl) lbl.textContent = "Signing in...";
    });
  }

  const loginErrBanner = document.getElementById("login-error-banner");
  if (loginErrBanner) {
    const txt = loginErrBanner.textContent || "";
    const m = txt.match(/(\d+)\s*seconds?/i);
    if (m) {
      let rem = parseInt(m[1], 10);
      if (rem > 0) {
        const div = loginErrBanner.querySelector("div");
        const timer = setInterval(() => {
          rem -= 1;
          if (!div) return;
          if (rem <= 0) {
            clearInterval(timer);
            div.textContent = "Lockout expired. You may sign in again.";
          } else {
            div.textContent = txt.trim().replace(/\d+\s*seconds?/i, `${rem} seconds`);
          }
        }, 1000);
      }
    }
  }

  const createUserBtn = document.getElementById("btn-open-create-user");
  const createUserModal = document.getElementById("create-user-modal");
  if (createUserBtn && createUserModal) {
    createUserBtn.addEventListener("click", () => {
      createUserModal.classList.remove("hidden");

    });
    document.addEventListener("click", (e) => {
      if (e.target.closest('[data-close-modal="create-user"]')) {
        createUserModal.classList.add("hidden");
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !createUserModal.classList.contains("hidden")) {
        createUserModal.classList.add("hidden");
      }
    });
  }

  // 7. Forensic Lightbox Modal (Zoom + Prev/Next + Keyboard)
  const lightbox = document.getElementById("lightbox");
  const lbImg = document.getElementById("lightbox-img");
  const lbCap = document.getElementById("lightbox-caption");
  const lbMeta = document.getElementById("lightbox-meta-bar");
  const lbOpen = document.getElementById("lightbox-open");
  const lbDown = document.getElementById("lightbox-download");
  const lbPrev = document.getElementById("lightbox-prev");
  const lbNext = document.getElementById("lightbox-next");
  const lbZoom = document.getElementById("lightbox-zoom");
  const lbClose = document.getElementById("lightbox-close");

  let galleryItems = [];
  let currentIndex = -1;

  function collectGalleryItems() {
    const seen = new Set();
    const list = [];
    document
      .querySelectorAll(
        ".evidence-dossier-card[data-fullsrc], .active-evidence-card[data-fullsrc], .btn-evidence-inspect[data-fullsrc]"
      )
      .forEach((el) => {
        if (el.offsetParent === null) return;
        const src = el.dataset.fullsrc;
        if (!src || seen.has(src)) return;
        seen.add(src);
        list.push({
          src,
          caption: el.dataset.caption || "Forensic Evidence Snapshot",
          meta: el.dataset.meta || "",
        });
      });
    if (!list.length) {
      document
        .querySelectorAll(
          ".evidence-dossier-card[data-fullsrc], .active-evidence-card[data-fullsrc], .btn-evidence-inspect[data-fullsrc]"
        )
        .forEach((el) => {
          const src = el.dataset.fullsrc;
          if (!src || seen.has(src)) return;
          seen.add(src);
          list.push({
            src,
            caption: el.dataset.caption || "Forensic Evidence Snapshot",
            meta: el.dataset.meta || "",
          });
        });
    }
    galleryItems = list;
  }

  function showLightboxAt(idx) {
    if (!lightbox || !lbImg || idx < 0 || idx >= galleryItems.length) return;
    currentIndex = idx;
    const item = galleryItems[idx];
    lbImg.classList.remove("is-zoomed");
    lbImg.src = item.src;
    if (lbCap) lbCap.textContent = item.caption;
    if (lbMeta) lbMeta.textContent = (item.meta ? item.meta + "  |  " : "") + `Item ${idx + 1} of ${galleryItems.length}`;
    if (lbOpen) lbOpen.href = item.src;
    if (lbDown) lbDown.href = item.src;
    if (lbPrev) lbPrev.disabled = idx <= 0;
    if (lbNext) lbNext.disabled = idx >= galleryItems.length - 1;
    lightbox.classList.add("open");
  }

  CG.openLightbox = function (src, caption, meta, items) {
    if (!lightbox || !src) return;
    if (items) galleryItems = items;
    else collectGalleryItems();
    const found = galleryItems.findIndex((x) => x.src === src);
    if (found >= 0) {
      showLightboxAt(found);
      return;
    }
    galleryItems = [{ src, caption: caption || "Forensic Evidence Snapshot", meta: meta || "" }];
    showLightboxAt(0);
  };

  function closeLightbox() {
    if (!lightbox) return;
    lightbox.classList.remove("open");
    if (lbImg) {
      lbImg.classList.remove("is-zoomed");
      lbImg.removeAttribute("src");
    }
  }

  document.addEventListener("click", (e) => {
    if (e.target.classList.contains("lightbox-backdrop")) {
      closeLightbox();
      return;
    }
    const trigger = e.target.closest("[data-fullsrc]");
    if (trigger && trigger.dataset.fullsrc) {
      e.preventDefault();
      e.stopPropagation();
      CG.openLightbox(trigger.dataset.fullsrc, trigger.dataset.caption, trigger.dataset.meta);
    }
  });

  document.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && document.activeElement && document.activeElement.dataset && document.activeElement.dataset.fullsrc) {
      e.preventDefault();
      const el = document.activeElement;
      CG.openLightbox(el.dataset.fullsrc, el.dataset.caption, el.dataset.meta);
      return;
    }
    if (!lightbox || !lightbox.classList.contains("open")) return;
    if (["ArrowLeft", "ArrowRight"].includes(e.key)) e.stopImmediatePropagation();
    if (e.key === "Escape") closeLightbox();
    else if (e.key === "ArrowLeft" && currentIndex > 0) showLightboxAt(currentIndex - 1);
    else if (e.key === "ArrowRight" && currentIndex < galleryItems.length - 1) showLightboxAt(currentIndex + 1);
  });

  if (lbPrev) lbPrev.addEventListener("click", () => showLightboxAt(currentIndex - 1));
  if (lbNext) lbNext.addEventListener("click", () => showLightboxAt(currentIndex + 1));
  if (lbClose) lbClose.addEventListener("click", closeLightbox);
  if (lbZoom && lbImg) {
    lbZoom.addEventListener("click", () => lbImg.classList.toggle("is-zoomed"));
    lbImg.addEventListener("click", () => lbImg.classList.toggle("is-zoomed"));
  }

  // 8. Toast Notification Stack
  CG.showToast = function (event) {
    const stack = document.getElementById("toast-stack");
    if (!stack || !event) return;

    const risk = Number(event.risk || 0);
    const tier = event.recorded || risk >= 70 ? "risk-high" : risk >= 40 ? "risk-medium" : "risk-low";
    const confPct = Math.round(Number(event.confidence || 0) * 100);
    const evUrl = event.evidence_url || "";

    const toast = document.createElement("div");
    toast.className = "toast " + tier;

    const head = document.createElement("div");
    head.className = "toast-head";
    const title = document.createElement("div");
    title.className = "toast-title";
    title.textContent = `${event.violation || "VIOLATION"} ${event.recorded?"DETECTED":"VERIFIED"}`;
    const closeBtn = document.createElement("button");
    closeBtn.className = "btn btn-sm";
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Dismiss alert");
    closeBtn.textContent = "×";
    head.append(title, closeBtn);

    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = event.recorded ? `Recorded · ${event.camera_name} · ${event.timestamp}` :
      `Confidence ${confPct}% · ${event.persistence || 0} frames · Risk ${risk}/100 · ${event.timestamp || ""}`;

    toast.append(head, body);

    if (event.recorded || evUrl) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "toast-link";
      btn.textContent = "Inspect evidence";
      if(event.recorded){
        toast.dataset.incident=event.incident_id;
        btn.addEventListener("click",()=>CG.openIncident(event.incident_id));
      } else btn.addEventListener("click", () => CG.openLightbox(evUrl, `${event.violation} · ${event.timestamp}`, `Risk ${risk}/100`));
      toast.appendChild(btn);
    }

    stack.appendChild(toast);
    closeBtn.addEventListener("click", () => toast.remove());
    setTimeout(() => {
      if (toast.parentElement) toast.remove();
    }, 9000);
  };
})();
