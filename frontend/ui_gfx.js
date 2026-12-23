/* SŪTRA v1.6.0 — Biotech Studio UI Shell & Inline-SVG/Canvas GFX Helpers
 * Classic script (zero ES modules, zero external CDNs, zero external assets).
 * Strictly honors prefers-reduced-motion and escapes all dynamic HTML via escHtml().
 */
(function () {
  "use strict";

  const SIDEBAR_STORAGE_KEY = "sutra_sidebar_collapsed";
  const REDUCED_MOTION =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /* ----------------------------------------------------------------------
   * Custom 18x18 Inline-SVG Icons for Sidebar Navigation Modules
   * ---------------------------------------------------------------------- */
  const NAV_ICONS = {
    home:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5L12 3l9 7.5"/><path d="M5.5 9.5V20a1 1 0 0 0 1 1H10v-6h4v6h3.5a1 1 0 0 0 1-1V9.5"/></svg>',
    analysis:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3c0 6 12 6 12 12s-12 6-12 12"/><path d="M18 3c0 6-12 6-12 12s12 6 12 12"/><line x1="7.5" y1="7" x2="16.5" y2="7"/><line x1="7.5" y1="12" x2="16.5" y2="12"/><line x1="7.5" y1="17" x2="16.5" y2="17"/></svg>',
    compare:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="7" height="16" rx="1.5"/><rect x="14" y="4" width="7" height="16" rx="1.5"/><path d="M10 9h4M10 15h4"/></svg>',
    protein:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 17c2-9 6-9 8 0s6 9 8 0"/><circle cx="7" cy="9" r="2"/><circle cx="17" cy="14" r="2"/></svg>',
    biology:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.4"/><circle cx="7.5" cy="8.5" r="1"/><circle cx="16.8" cy="9.2" r="1.1"/><circle cx="16" cy="16.2" r="0.9"/></svg>',
    codons:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.2"/><rect x="14" y="3" width="7" height="7" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.2"/><rect x="14" y="14" width="7" height="7" rx="1.2"/></svg>',
    structure:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.5L20 7v10l-8 4.5L4 17V7l8-4.5z"/><path d="M12 12l8-5M12 12v9.5M12 12L4 7"/></svg>',
    pathways:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="12" r="2.5"/><circle cx="12" cy="5.5" r="2.5"/><circle cx="19" cy="12" r="2.5"/><circle cx="12" cy="18.5" r="2.5"/><path d="M7.2 10.3l2.6-2.8M14.2 7.5l2.6 2.8M16.8 13.7l-2.6 2.8M9.8 16.5l-2.6-2.8"/></svg>',
    rna:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 16c3-8 6-8 8 0s5 8 8 0"/><path d="M7 11V7M12 12V7M17 11V7"/></svg>',
    mutation:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2L4.5 13H11l-1 9 8.5-11H12l1-9z"/></svg>',
    damage:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.8l7 3v5.7c0 4.6-3 8.5-7 9.7-4-1.2-7-5.1-7-9.7V5.8l7-3z"/><path d="M9.5 12l1.8 1.8 3.6-3.8"/></svg>',
    projects:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4.6l2 2.2H19a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
    databases:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6.5c0 1.65 3.58 3 8 3s8-1.35 8-3V5.5"/><path d="M4 12v6.5c0 1.65 3.58 3 8 3s8-1.35 8-3V12"/></svg>',
    history:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>',
    library:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5V5a2 2 0 0 1 2-2h4v18H6a2 2 0 0 1-2-1.5z"/><path d="M10 3h4v18h-4z"/><path d="M14 5l4.2-1 2.2 15.8L16.2 21"/></svg>',
    reports:
      '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z"/><path d="M14 3v5h5M8.5 16v-3M12 16v-5M15.5 16v-2"/></svg>',
  };

  /* ----------------------------------------------------------------------
   * Custom 64x64 Inline-SVG Empty State Illustrations
   * ---------------------------------------------------------------------- */
  const EMPTY_SVGS = {
    dna:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.12)" stroke="rgba(13,148,136,0.3)"/><path d="M18 14c0 12 28 12 28 22S18 46 18 52" stroke="#14b8a6" stroke-width="2.8" stroke-linecap="round"/><path d="M46 14c0 12-28 12-28 22s28 10 28 16" stroke="#818cf8" stroke-width="2.8" stroke-linecap="round"/><line x1="21" y1="20" x2="43" y2="20" stroke="#5eead4" stroke-width="2" stroke-linecap="round"/><line x1="26" y1="28" x2="38" y2="28" stroke="#a5b4fc" stroke-width="2" stroke-linecap="round"/><line x1="26" y1="40" x2="38" y2="40" stroke="#5eead4" stroke-width="2" stroke-linecap="round"/><line x1="21" y1="48" x2="43" y2="48" stroke="#a5b4fc" stroke-width="2" stroke-linecap="round"/></svg>',
    rna:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(79,70,229,0.12)" stroke="rgba(129,140,248,0.32)"/><path d="M12 38c6-18 14-18 20 0s14 18 20 0" stroke="#818cf8" stroke-width="3" stroke-linecap="round"/><path d="M18 28v-8M25 24v-7M39 24v-7M46 28v-8" stroke="#14b8a6" stroke-width="2.4" stroke-linecap="round"/><circle cx="18" cy="18" r="2.2" fill="#2dd4bf"/><circle cx="25" cy="15" r="2.2" fill="#f59e0b"/><circle cx="39" cy="15" r="2.2" fill="#38bdf8"/><circle cx="46" cy="18" r="2.2" fill="#fb7185"/></svg>',
    cell:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(16,185,129,0.12)" stroke="rgba(16,185,129,0.3)"/><circle cx="32" cy="32" r="20" stroke="#10b981" stroke-width="2.6"/><circle cx="30" cy="30" r="8" fill="rgba(99,102,241,0.22)" stroke="#6366f1" stroke-width="2.2"/><ellipse cx="44" cy="38" rx="4.5" ry="2.5" transform="rotate(-35 44 38)" fill="rgba(245,158,11,0.35)" stroke="#f59e0b" stroke-width="1.6"/><circle cx="21" cy="42" r="2.4" fill="#14b8a6"/><circle cx="43" cy="21" r="2" fill="#38bdf8"/></svg>',
    protein:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.12)" stroke="rgba(20,184,166,0.32)"/><path d="M14 40c5-20 12-20 17 0s12 18 19-6" stroke="#14b8a6" stroke-width="3.6" stroke-linecap="round"/><path d="M18 24c6 8 16 14 28 10" stroke="#818cf8" stroke-width="2.2" stroke-dasharray="3 3" stroke-linecap="round"/><circle cx="22" cy="23" r="3.5" fill="#38bdf8"/><circle cx="45" cy="33" r="3.5" fill="#f59e0b"/></svg>',
    structure:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(2,132,199,0.12)" stroke="rgba(56,189,248,0.32)"/><polygon points="32,12 50,22 50,42 32,52 14,42 14,22" fill="rgba(56,189,248,0.1)" stroke="#38bdf8" stroke-width="2.4" stroke-linejoin="round"/><path d="M32 32l18-10M32 32v20M32 32L14 22" stroke="#14b8a6" stroke-width="2"/><circle cx="32" cy="32" r="4" fill="#14b8a6"/></svg>',
    pathway:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(99,102,241,0.12)" stroke="rgba(129,140,248,0.3)"/><path d="M18 32h12m4-12l12 12m-12 12l12-12" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/><circle cx="16" cy="32" r="5" fill="#14b8a6"/><circle cx="32" cy="20" r="5" fill="#818cf8"/><circle cx="32" cy="44" r="5" fill="#f59e0b"/><circle cx="48" cy="32" r="5" fill="#38bdf8"/></svg>',
    chart:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.1)" stroke="rgba(148,163,184,0.32)"/><path d="M14 46h36" stroke="#64748b" stroke-width="2.2" stroke-linecap="round"/><rect x="18" y="32" width="7" height="14" rx="2" fill="#14b8a6"/><rect x="29" y="22" width="7" height="24" rx="2" fill="#818cf8"/><rect x="40" y="16" width="7" height="30" rx="2" fill="#38bdf8"/></svg>',
    search:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(79,70,229,0.1)" stroke="rgba(129,140,248,0.28)"/><circle cx="29" cy="29" r="11" stroke="#818cf8" stroke-width="2.8"/><path d="M37.5 37.5L47 47" stroke="#14b8a6" stroke-width="3.2" stroke-linecap="round"/><circle cx="29" cy="29" r="4" fill="rgba(20,184,166,0.3)"/></svg>',
    folder:
      '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(245,158,11,0.1)" stroke="rgba(245,158,11,0.28)"/><path d="M12 22a4 4 0 0 1 4-4h10l4 5h18a4 4 0 0 1 4 4v17a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4V22z" fill="rgba(245,158,11,0.16)" stroke="#f59e0b" stroke-width="2.4"/></svg>',
  };

  /* Render a crisp inline-SVG empty state element safely */
  function renderEmptyState(type, title, subtitle, actionLabel, onAction) {
    const svg = EMPTY_SVGS[type] || EMPTY_SVGS.chart;
    const box = document.createElement("div");
    box.className = "sutra-empty-state";
    box.innerHTML =
      svg +
      '<div class="sutra-empty-title">' + escHtml(title || "Ready to explore") + "</div>" +
      (subtitle ? '<div class="sutra-empty-sub">' + escHtml(subtitle) + "</div>" : "") +
      (actionLabel ? '<button type="button" class="sutra-empty-btn">' + escHtml(actionLabel) + "</button>" : "");
    if (actionLabel && typeof onAction === "function") {
      const btn = box.querySelector(".sutra-empty-btn");
      if (btn) btn.addEventListener("click", onAction);
    }
    return box;
  }

  /* Helper: switch views cleanly via existing sidebar button click */
  function goView(viewName) {
    const btn = document.querySelector('.sutra-sidebar .nav-btn[data-view="' + viewName + '"]');
    if (btn) {
      btn.click();
    } else {
      window.location.hash = viewName;
    }
  }

  /* ----------------------------------------------------------------------
   * Sidebar Rail: Icons, Collapse Persistence, Mobile Drawer & Active Sync
   * ---------------------------------------------------------------------- */
  const VIEW_LABELS = {
    home: "Home",
    analysis: "Sequence Analysis",
    compare: "Compare",
    protein: "Protein Explorer",
    biology: "Cell & Organism",
    codons: "Codon Explorer",
    structure: "Structure 3D",
    pathways: "Pathways & Graph",
    rna: "Central Dogma / RNA",
    mutation: "Mutation Lab",
    damage: "Damage & Repair",
    projects: "Projects",
    databases: "Databases",
    history: "History",
    library: "Data Library",
    reports: "Reports & Workflows",
  };

  function hydrateSidebarIcons() {
    document.querySelectorAll(".sutra-sidebar .nav-btn").forEach((btn) => {
      const view = btn.getAttribute("data-view") || "";
      if (btn.querySelector(".nav-btn-icon")) return;
      const text = (btn.textContent || "").trim();
      const iconSvg = NAV_ICONS[view] || NAV_ICONS.analysis;
      btn.setAttribute("title", VIEW_LABELS[view] || text);
      btn.innerHTML =
        '<span class="nav-btn-icon">' + iconSvg + "</span>" +
        '<span class="nav-btn-label">' + escHtml(text) + "</span>";
    });
  }

  function applySidebarCollapsed(collapsed, persist) {
    document.body.classList.toggle("sidebar-collapsed", !!collapsed);
    const colBtn = document.getElementById("sidebarCollapseBtn");
    if (colBtn) {
      colBtn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      colBtn.setAttribute("title", collapsed ? "Expand sidebar rail" : "Collapse sidebar rail");
    }
    if (persist) {
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "1" : "0");
      } catch (_) {}
    }
  }

  function setMobileDrawerOpen(open) {
    document.body.classList.toggle("sidebar-mobile-open", !!open);
    const toggleBtn = document.getElementById("sidebarMobileToggleBtn");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function syncActiveChrome(viewName) {
    const activeView = viewName || "analysis";
    const crumb = document.getElementById("topbarActiveSection");
    if (crumb) {
      crumb.textContent = VIEW_LABELS[activeView] || "Workspace";
    }
    document.querySelectorAll(".bio-thread-link").forEach((link) => {
      const target = link.getAttribute("data-thread-nav");
      link.classList.toggle("is-active", target === activeView);
    });
    if (activeView === "home") {
      refreshHeroCanvasState();
      updateHomeKpiStrip();
    } else {
      pauseHeroCanvas();
    }
  }

  function initSidebarShell() {
    hydrateSidebarIcons();

    let savedCollapsed = false;
    try {
      savedCollapsed = window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
    } catch (_) {}
    applySidebarCollapsed(savedCollapsed, false);

    document.getElementById("sidebarCollapseBtn")?.addEventListener("click", () => {
      applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true);
    });

    document.getElementById("sidebarMobileToggleBtn")?.addEventListener("click", () => {
      setMobileDrawerOpen(!document.body.classList.contains("sidebar-mobile-open"));
    });

    document.getElementById("sidebarBackdrop")?.addEventListener("click", () => {
      setMobileDrawerOpen(false);
    });

    document.getElementById("topbarBrandBtn")?.addEventListener("click", () => {
      goView("home");
      setMobileDrawerOpen(false);
    });

    // Sync active breadcrumb/thread on nav clicks and hash changes
    document.querySelectorAll(".sutra-sidebar .nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const view = btn.getAttribute("data-view");
        syncActiveChrome(view);
        if (window.innerWidth < 1024) setMobileDrawerOpen(false);
      });
    });

    // Also observe active class changes made programmatically by app.js switchView()
    const observer = new MutationObserver(() => {
      const activeBtn = document.querySelector(".sutra-sidebar .nav-btn.active");
      if (activeBtn) {
        syncActiveChrome(activeBtn.getAttribute("data-view"));
      }
    });
    const navEl = document.querySelector(".sutra-sidebar .main-nav");
    if (navEl) {
      observer.observe(navEl, { attributes: true, subtree: true, attributeFilter: ["class"] });
    }

    // Close mobile drawer on Escape
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && document.body.classList.contains("sidebar-mobile-open")) {
        setMobileDrawerOpen(false);
      }
    });

    const initialActive = document.querySelector(".sutra-sidebar .nav-btn.active");
    syncActiveChrome(initialActive ? initialActive.getAttribute("data-view") : "analysis");
  }

  /* ----------------------------------------------------------------------
   * Live Server Health Dot (Single gentle check on load + manual retry)
   * ---------------------------------------------------------------------- */
  let healthCache = { ok: null, version: "1.6.0", engines: 16 };

  function renderHealthBadge(state, detail) {
    const pill = document.getElementById("topbarHealthBadge");
    const txt = document.getElementById("topbarHealthText");
    if (!pill) return;
    pill.classList.toggle("is-ok", state === "ok");
    pill.classList.toggle("is-error", state === "error");
    if (txt) {
      txt.textContent = state === "ok" ? "Online" : state === "error" ? "Offline" : "Checking";
    }
    pill.setAttribute("title", detail || "Local SŪTRA server status (click to re-check)");
    const kpiServer = document.getElementById("homeKpiServerVal");
    const kpiServerSub = document.getElementById("homeKpiServerSub");
    if (kpiServer) {
      kpiServer.textContent = state === "ok" ? "Online" : state === "error" ? "Offline" : "Checking";
    }
    if (kpiServerSub && state === "ok") {
      kpiServerSub.textContent = "v" + escHtml(healthCache.version) + " · " + healthCache.engines + " engines";
    }
  }

  async function checkServerHealthOnce() {
    renderHealthBadge("checking", "Checking /api/v1/health…");
    try {
      const resp = await fetch("/api/v1/health", { cache: "no-store" });
      if (resp.ok) {
        const data = await resp.json();
        healthCache = {
          ok: true,
          version: data.version || "1.6.0",
          engines: data.engine_packages || 16,
        };
        renderHealthBadge(
          "ok",
          "Server Online · v" + healthCache.version + " · " + healthCache.engines + " engines"
        );
        if (typeof window.__sutraHideOfflineBanner === "function") {
          window.__sutraHideOfflineBanner();
        }
        return true;
      }
      healthCache.ok = false;
      renderHealthBadge("error", "Health check returned HTTP " + resp.status);
      return false;
    } catch (_) {
      healthCache.ok = false;
      renderHealthBadge("error", "Local server unreachable — run ./scripts/start_sutra.sh");
      return false;
    }
  }

  function initHealthDot() {
    const pill = document.getElementById("topbarHealthBadge");
    if (pill) pill.addEventListener("click", checkServerHealthOnce);
    document.getElementById("sutraOfflineRetryBtn")?.addEventListener("click", () => {
      setTimeout(checkServerHealthOnce, 80);
    });
    window.addEventListener("online", checkServerHealthOnce);
    window.addEventListener("offline", () => {
      renderHealthBadge("error", "Browser offline");
    });
    checkServerHealthOnce();
  }

  /* ----------------------------------------------------------------------
   * Low-CPU Molecular Network Canvas on #viewHome Hero
   * Auto-pauses when #viewHome is hidden, tab inactive, or reduced-motion.
   * ---------------------------------------------------------------------- */
  let heroRafId = null;
  let heroNodes = [];
  let heroPointer = { x: -999, y: -999 };
  let heroCanvasBound = false;

  function buildHeroNodes(w, h) {
    const count = Math.max(18, Math.min(34, Math.floor((w * h) / 14000)));
    const palette = ["rgba(45,212,191,0.72)", "rgba(129,140,248,0.68)", "rgba(56,189,248,0.62)"];
    heroNodes = [];
    for (let i = 0; i < count; i++) {
      heroNodes.push({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.36,
        vy: (Math.random() - 0.5) * 0.36,
        r: 1.8 + Math.random() * 2.4,
        color: palette[i % palette.length],
      });
    }
  }

  function drawHeroFrame(canvas, ctx, animate) {
    const rect = canvas.parentElement.getBoundingClientRect();
    const w = Math.max(300, Math.floor(rect.width));
    const h = Math.max(180, Math.floor(rect.height));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      buildHeroNodes(w, h);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    for (let i = 0; i < heroNodes.length; i++) {
      const n = heroNodes[i];
      if (animate) {
        n.x += n.vx;
        n.y += n.vy;
        if (n.x < 6 || n.x > w - 6) n.vx *= -1;
        if (n.y < 6 || n.y > h - 6) n.vy *= -1;
        // Soft pointer attraction
        const dxp = heroPointer.x - n.x;
        const dyp = heroPointer.y - n.y;
        const distp = Math.hypot(dxp, dyp);
        if (distp > 12 && distp < 130) {
          n.x += (dxp / distp) * 0.25;
          n.y += (dyp / distp) * 0.25;
        }
      }

      for (let j = i + 1; j < heroNodes.length; j++) {
        const m = heroNodes[j];
        const dist = Math.hypot(n.x - m.x, n.y - m.y);
        if (dist < 118) {
          const alpha = (1 - dist / 118) * 0.28;
          ctx.strokeStyle = "rgba(94, 234, 212, " + alpha.toFixed(3) + ")";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(n.x, n.y);
          ctx.lineTo(m.x, m.y);
          ctx.stroke();
        }
      }

      ctx.fillStyle = n.color;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function isHomeVisible() {
    const home = document.getElementById("viewHome");
    return !!(home && home.classList.contains("active") && home.style.display !== "none" && !document.hidden);
  }

  function pauseHeroCanvas() {
    if (heroRafId !== null) {
      cancelAnimationFrame(heroRafId);
      heroRafId = null;
    }
  }

  function refreshHeroCanvasState() {
    const canvas = document.getElementById("sutraHeroCanvas");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");

    if (!heroCanvasBound) {
      heroCanvasBound = true;
      const hero = canvas.parentElement;
      if (hero) {
        hero.addEventListener("pointermove", (ev) => {
          const r = hero.getBoundingClientRect();
          heroPointer.x = ev.clientX - r.left;
          heroPointer.y = ev.clientY - r.top;
        });
        hero.addEventListener("pointerleave", () => {
          heroPointer.x = -999;
          heroPointer.y = -999;
        });
      }
      document.addEventListener("visibilitychange", refreshHeroCanvasState);
      window.addEventListener("resize", () => {
        if (isHomeVisible()) drawHeroFrame(canvas, ctx, false);
      });
    }

    if (!isHomeVisible()) {
      pauseHeroCanvas();
      return;
    }

    if (REDUCED_MOTION) {
      pauseHeroCanvas();
      drawHeroFrame(canvas, ctx, false);
      return;
    }

    if (heroRafId !== null) return;
    function tick() {
      if (!isHomeVisible()) {
        pauseHeroCanvas();
        return;
      }
      drawHeroFrame(canvas, ctx, true);
      heroRafId = requestAnimationFrame(tick);
    }
    tick();
  }

  /* ----------------------------------------------------------------------
   * Home One-Box Smart Start + 3 Starter Cards + KPI Mini-Strip
   * ---------------------------------------------------------------------- */
  function routeSmartStartQuery(raw) {
    const q = String(raw || "").trim();
    if (!q) {
      document.getElementById("openCmdPaletteBtn")?.click();
      return;
    }
    // PDB 4-char code (e.g. 4INS, 1EHZ, 1BNA, 1TUP)
    if (/^[1-9][A-Za-z0-9]{3}$/.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbRcsbInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbRcsbFetchBtn")?.click();
      return;
    }
    // RefSeq / GenBank accession (e.g. NM_000207.3, NP_000198.1)
    if (/^[NX][MRGP]_\d+(\.\d+)?$/i.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbNcbiInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbNcbiFetchBtn")?.click();
      return;
    }
    // UniProt accession (e.g. P01308)
    if (/^[OPQ][0-9][A-Z0-9]{3}[0-9]$/i.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbUniprotInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbUniprotFetchBtn")?.click();
      return;
    }
    // Pasted raw DNA/RNA sequence
    const compact = q.replace(/^>[^\n]*\n?/, "").replace(/\s+/g, "").toUpperCase();
    if (compact.length >= 12 && /^[ACGTUNRYKMSWBDHV]+$/.test(compact)) {
      goView("rna");
      const rnaIn = document.getElementById("rnaDnaInput");
      if (rnaIn) {
        rnaIn.value = compact;
        document.getElementById("rnaRunBtn")?.click();
      }
      return;
    }
    // Pasted raw protein sequence
    if (compact.length >= 12 && /^[ACDEFGHIKLMNPQRSTVWY*]+$/.test(compact)) {
      goView("protein");
      const pIn = document.getElementById("protSeqInput");
      if (pIn) {
        pIn.value = compact;
        document.getElementById("protAnalyzeBtn")?.click();
      }
      return;
    }
    // Fallback: open Quick Jump pre-filled with the query
    document.getElementById("openCmdPaletteBtn")?.click();
    setTimeout(() => {
      const cmdIn = document.getElementById("cmdPaletteInput");
      if (cmdIn) {
        cmdIn.value = q;
        cmdIn.dispatchEvent(new Event("input", { bubbles: true }));
      }
    }, 30);
  }

  let kpiFetchedOnce = false;
  async function updateHomeKpiStrip() {
    // Active sequence stat from Sequence Analysis DOM (if populated)
    const seqVal = document.getElementById("homeKpiSeqVal");
    const seqSub = document.getElementById("homeKpiSeqSub");
    const detailTitle = document.getElementById("detailTitle");
    if (seqVal && detailTitle && detailTitle.textContent.trim()) {
      seqVal.textContent = detailTitle.textContent.trim().slice(0, 18);
      if (seqSub) seqSub.textContent = "Loaded in Analysis";
    }
    // Active PDB code from Structure 3D DOM
    const pdbVal = document.getElementById("homeKpiPdbVal");
    const structTitle = document.getElementById("structInspectorTitle");
    const structMeta = document.getElementById("structSelectedResInfo");
    if (pdbVal) {
      const txt = (structTitle && structTitle.textContent) || "";
      const m = txt.match(/\b([1-9][A-Z0-9]{3})\b/);
      if (m) {
        pdbVal.textContent = m[1];
      } else if (structMeta && structMeta.textContent.trim()) {
        pdbVal.textContent = "Active 3D";
      }
    }
    // Softly fetch project/history counts once when Home is opened
    if (kpiFetchedOnce) return;
    kpiFetchedOnce = true;
    try {
      const [pResp, hResp] = await Promise.allSettled([
        fetch("/api/v1/projects?limit=50", { cache: "no-store" }),
        fetch("/api/v1/history?limit=50", { cache: "no-store" }),
      ]);
      const pCount =
        pResp.status === "fulfilled" && pResp.value.ok
          ? ((await pResp.value.json()).projects || []).length
          : 0;
      const hCount =
        hResp.status === "fulfilled" && hResp.value.ok
          ? ((await hResp.value.json()).items || []).length
          : 0;
      const wsVal = document.getElementById("homeKpiWorkspaceVal");
      const wsSub = document.getElementById("homeKpiWorkspaceSub");
      if (wsVal) wsVal.textContent = pCount + " projects";
      if (wsSub) wsSub.textContent = hCount + " saved fetches";
    } catch (_) {}
  }

  function initHomeEnhancements() {
    document.getElementById("homeHeroStartBtn")?.addEventListener("click", () => goView("analysis"));
    document.getElementById("homeHero3dBtn")?.addEventListener("click", () => goView("structure"));

    const ssInput = document.getElementById("homeSmartStartInput");
    const ssBtn = document.getElementById("homeSmartStartBtn");
    if (ssBtn && ssInput) {
      ssBtn.addEventListener("click", () => routeSmartStartQuery(ssInput.value));
      ssInput.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          routeSmartStartQuery(ssInput.value);
        }
      });
    }

    // 3 Visual Starter Cards
    document.getElementById("starterInsulinBtn")?.addEventListener("click", () => {
      goView("databases");
      const inp = document.getElementById("dbNcbiInput");
      if (inp) inp.value = "NM_000207.3";
      document.getElementById("dbNcbiFetchBtn")?.click();
    });
    document.getElementById("starterTrnaBtn")?.addEventListener("click", () => {
      goView("structure");
      const b = document.querySelector('.struct-live-pdb-btn[data-pdb="1EHZ"]');
      if (b) b.click();
    });
    document.getElementById("starterFastqBtn")?.addEventListener("click", () => {
      goView("reports");
      const sub = document.querySelector('#repSubNavBar [data-rep-sub="formats"]');
      if (sub) sub.click();
    });
  }

  /* ----------------------------------------------------------------------
   * Subtle 3D Viewer Recessed Bezel Corner Badge + Initial SVG Empty States
   * ---------------------------------------------------------------------- */
  function initWorkspacePolish() {
    // Floating corner hint badge inside Structure 3D viewport (never interferes with WebGL)
    const viewerBox = document.getElementById("structViewerBox");
    if (viewerBox && !viewerBox.querySelector(".struct-viewer-badge")) {
      const badge = document.createElement("div");
      badge.className = "struct-viewer-badge";
      badge.innerHTML =
        '<span class="struct-viewer-badge-dot" aria-hidden="true"></span>' +
        "<span>Interactive WebGL &middot; Drag to Rotate &middot; Scroll to Zoom</span>";
      viewerBox.appendChild(badge);
    }

    // Non-destructive inline-SVG empty states on panels that begin empty
    const targets = [
      {
        id: "annotSvgWrap",
        type: "dna",
        title: "No Annotation Track Rendered",
        sub: "Load a sequence in Analysis or click Render / Refresh Track to inspect ORFs and restriction sites.",
      },
      {
        id: "motifResults",
        type: "search",
        title: "Ready to Scan Motifs",
        sub: "Pick a preset chip or enter an IUPAC pattern to highlight motifs, CpG islands, and repeats.",
      },
      {
        id: "omicsPcaSvgWrap",
        type: "chart",
        title: "PCA Scatter Plot",
        sub: "Load the synthetic demo matrix or upload CSV/TSV counts to explore principal components.",
      },
      {
        id: "omicsVolcanoSvgWrap",
        type: "chart",
        title: "Volcano Plot",
        sub: "Exploratory Welch t-test fold-change vs. Benjamini-Hochberg adjusted p-value appears here.",
      },
    ];
    targets.forEach((t) => {
      const el = document.getElementById(t.id);
      if (el && !el.innerHTML.trim()) {
        el.appendChild(renderEmptyState(t.type, t.title, t.sub));
      }
    });
  }

  /* Public API */
  window.SutraGFX = {
    escHtml: escHtml,
    renderEmptyState: renderEmptyState,
    refreshHeroCanvas: refreshHeroCanvasState,
    checkHealth: checkServerHealthOnce,
    toggleSidebar: function () {
      applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true);
    },
    setMobileDrawerOpen: setMobileDrawerOpen,
  };

  function boot() {
    initSidebarShell();
    initHealthDot();
    initHomeEnhancements();
    initWorkspacePolish();
    refreshHeroCanvasState();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
