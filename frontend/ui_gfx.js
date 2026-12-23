/* SŪTRA v1.6.0 — Biotech Studio Pro Interactive Shell, 3D Helix Canvas,
 * Live Central Dogma Ribbon, 3-Ring Radial Codon Wheel, Radial Gauges & GFX.
 * Classic script (zero ES modules, zero external CDNs, zero external assets).
 * Strictly honors prefers-reduced-motion and escapes all dynamic HTML via escHtml().
 */
(function () {
  "use strict";

  const SIDEBAR_STORAGE_KEY = "sutra_sidebar_collapsed";
  const THEME_STORAGE_KEY = "sutra_theme";
  const ACCENT_STORAGE_KEY = "sutra_accent";
  const DENSITY_STORAGE_KEY = "sutra_density";
  const SPLASH_SESSION_KEY = "sutra_splash_seen_v160";
  const ACCENTS = ["teal", "indigo", "emerald", "amber"];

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
   * Standard Genetic Code + Chemical Class Helpers (offline-safe fallback)
   * Honestly labeled as NCBI Translation Tables 1, 2, 11.
   * ---------------------------------------------------------------------- */
  const AA_META = {
    A: { name: "Alanine", code3: "Ala", cls: "hydrophobic", label: "Hydrophobic" },
    R: { name: "Arginine", code3: "Arg", cls: "positive", label: "Basic (+)" },
    N: { name: "Asparagine", code3: "Asn", cls: "polar", label: "Polar Uncharged" },
    D: { name: "Aspartate", code3: "Asp", cls: "negative", label: "Acidic (−)" },
    C: { name: "Cysteine", code3: "Cys", cls: "special", label: "Special (Thiol)" },
    E: { name: "Glutamate", code3: "Glu", cls: "negative", label: "Acidic (−)" },
    Q: { name: "Glutamine", code3: "Gln", cls: "polar", label: "Polar Uncharged" },
    G: { name: "Glycine", code3: "Gly", cls: "special", label: "Special (Flexible)" },
    H: { name: "Histidine", code3: "His", cls: "positive", label: "Basic (+)" },
    I: { name: "Isoleucine", code3: "Ile", cls: "hydrophobic", label: "Hydrophobic" },
    L: { name: "Leucine", code3: "Leu", cls: "hydrophobic", label: "Hydrophobic" },
    K: { name: "Lysine", code3: "Lys", cls: "positive", label: "Basic (+)" },
    M: { name: "Methionine", code3: "Met", cls: "hydrophobic", label: "Hydrophobic / Start" },
    F: { name: "Phenylalanine", code3: "Phe", cls: "hydrophobic", label: "Hydrophobic (Aromatic)" },
    P: { name: "Proline", code3: "Pro", cls: "special", label: "Special (Cyclic)" },
    S: { name: "Serine", code3: "Ser", cls: "polar", label: "Polar Uncharged" },
    T: { name: "Threonine", code3: "Thr", cls: "polar", label: "Polar Uncharged" },
    W: { name: "Tryptophan", code3: "Trp", cls: "hydrophobic", label: "Hydrophobic (Aromatic)" },
    Y: { name: "Tyrosine", code3: "Tyr", cls: "polar", label: "Polar (Aromatic)" },
    V: { name: "Valine", code3: "Val", cls: "hydrophobic", label: "Hydrophobic" },
    "*": { name: "Stop", code3: "Ter", cls: "stop", label: "Termination" },
    X: { name: "Ambiguous", code3: "Xaa", cls: "stop", label: "Ambiguous Codon" },
  };

  const STD_RNA_TABLE = {
    UUU: "F", UUC: "F", UUA: "L", UUG: "L",
    CUU: "L", CUC: "L", CUA: "L", CUG: "L",
    AUU: "I", AUC: "I", AUA: "I", AUG: "M",
    GUU: "V", GUC: "V", GUA: "V", GUG: "V",
    UCU: "S", UCC: "S", UCA: "S", UCG: "S",
    CCU: "P", CCC: "P", CCA: "P", CCG: "P",
    ACU: "T", ACC: "T", ACA: "T", ACG: "T",
    GCU: "A", GCC: "A", GCA: "A", GCG: "A",
    UAU: "Y", UAC: "Y", UAA: "*", UAG: "*",
    CAU: "H", CAC: "H", CAA: "Q", CAG: "Q",
    AAU: "N", AAC: "N", AAA: "K", AAG: "K",
    GAU: "D", GAC: "D", GAA: "E", GAG: "E",
    UGU: "C", UGC: "C", UGA: "*", UGG: "W",
    CGU: "R", CGC: "R", CGA: "R", CGG: "R",
    AGU: "S", AGC: "S", AGA: "R", AGG: "R",
    GGU: "G", GGC: "G", GGA: "G", GGG: "G",
  };

  const TABLE_OVERRIDES = {
    "1": {},
    "2": { AGA: "*", AGG: "*", AUA: "M", UGA: "W" },
    "11": {},
  };
  const TABLE_ALT_STARTS = {
    "1": ["AUG"],
    "2": ["AUG", "AUA", "AUU", "AUC", "GUG"],
    "11": ["AUG", "GUG", "UUG", "CUG", "AUU", "AUC", "AUA"],
  };

  function getAaColorVar(cls) {
    if (cls === "hydrophobic") return "var(--aa-hydrophobic)";
    if (cls === "polar") return "var(--aa-polar)";
    if (cls === "positive") return "var(--aa-positive)";
    if (cls === "negative") return "var(--aa-negative)";
    if (cls === "special") return "var(--aa-special)";
    return "var(--aa-stop)";
  }

  function getNtColorVar(base) {
    const b = String(base || "").toUpperCase();
    if (b === "A") return "var(--nt-a)";
    if (b === "T") return "var(--nt-t)";
    if (b === "U") return "var(--nt-u)";
    if (b === "G") return "var(--nt-g)";
    if (b === "C") return "var(--nt-c)";
    return "var(--aa-stop)";
  }

  function getCssColor(varName, fallback) {
    try {
      const v = window.getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
      return v || fallback;
    } catch (_) {
      return fallback;
    }
  }

  function translateCodon(rnaCodon, tableId) {
    const t = String(tableId || "1");
    const c = String(rnaCodon || "").toUpperCase();
    if (TABLE_OVERRIDES[t] && TABLE_OVERRIDES[t][c]) return TABLE_OVERRIDES[t][c];
    if (STD_RNA_TABLE[c]) return STD_RNA_TABLE[c];
    // Handle single-N degeneracy cleanly (e.g. GCN -> A)
    if (c.length === 3 && /^[ACGUN]{3}$/.test(c) && c.includes("N")) {
      const opts = ["A", "C", "G", "U"];
      let expanded = [""];
      for (let i = 0; i < 3; i++) {
        const ch = c[i];
        const next = [];
        const list = ch === "N" ? opts : [ch];
        expanded.forEach((p) => list.forEach((b) => next.push(p + b)));
        expanded = next;
      }
      const aas = Array.from(new Set(expanded.map((k) => (TABLE_OVERRIDES[t] && TABLE_OVERRIDES[t][k]) || STD_RNA_TABLE[k])));
      if (aas.length === 1) return aas[0];
    }
    return "X";
  }

  /* ----------------------------------------------------------------------
   * Custom 18x18 Inline-SVG Icons for Sidebar Navigation Modules
   * ---------------------------------------------------------------------- */
  const NAV_ICONS = {
    home: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5L12 3l9 7.5"/><path d="M5.5 9.5V20a1 1 0 0 0 1 1H10v-6h4v6h3.5a1 1 0 0 0 1-1V9.5"/></svg>',
    analysis: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3c0 6 12 6 12 12s-12 6-12 12"/><path d="M18 3c0 6-12 6-12 12s12 6 12 12"/><line x1="7.5" y1="7" x2="16.5" y2="7"/><line x1="7.5" y1="12" x2="16.5" y2="12"/><line x1="7.5" y1="17" x2="16.5" y2="17"/></svg>',
    compare: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="7" height="16" rx="1.5"/><rect x="14" y="4" width="7" height="16" rx="1.5"/><path d="M10 9h4M10 15h4"/></svg>',
    protein: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 17c2-9 6-9 8 0s6 9 8 0"/><circle cx="7" cy="9" r="2"/><circle cx="17" cy="14" r="2"/></svg>',
    biology: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.4"/><circle cx="7.5" cy="8.5" r="1"/><circle cx="16.8" cy="9.2" r="1.1"/><circle cx="16" cy="16.2" r="0.9"/></svg>',
    codons: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.2"/><rect x="14" y="3" width="7" height="7" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.2"/><rect x="14" y="14" width="7" height="7" rx="1.2"/></svg>',
    structure: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.5L20 7v10l-8 4.5L4 17V7l8-4.5z"/><path d="M12 12l8-5M12 12v9.5M12 12L4 7"/></svg>',
    pathways: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="5" cy="12" r="2.5"/><circle cx="12" cy="5.5" r="2.5"/><circle cx="19" cy="12" r="2.5"/><circle cx="12" cy="18.5" r="2.5"/><path d="M7.2 10.3l2.6-2.8M14.2 7.5l2.6 2.8M16.8 13.7l-2.6 2.8M9.8 16.5l-2.6-2.8"/></svg>',
    rna: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 16c3-8 6-8 8 0s5 8 8 0"/><path d="M7 11V7M12 12V7M17 11V7"/></svg>',
    mutation: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 2L4.5 13H11l-1 9 8.5-11H12l1-9z"/></svg>',
    damage: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.8l7 3v5.7c0 4.6-3 8.5-7 9.7-4-1.2-7-5.1-7-9.7V5.8l7-3z"/><path d="M9.5 12l1.8 1.8 3.6-3.8"/></svg>',
    projects: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4.6l2 2.2H19a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
    databases: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6.5c0 1.65 3.58 3 8 3s8-1.35 8-3V5.5"/><path d="M4 12v6.5c0 1.65 3.58 3 8 3s8-1.35 8-3V12"/></svg>',
    history: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>',
    library: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5V5a2 2 0 0 1 2-2h4v18H6a2 2 0 0 1-2-1.5z"/><path d="M10 3h4v18h-4z"/><path d="M14 5l4.2-1 2.2 15.8L16.2 21"/></svg>',
    reports: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z"/><path d="M14 3v5h5M8.5 16v-3M12 16v-5M15.5 16v-2"/></svg>',
  };

  /* ----------------------------------------------------------------------
   * 10 Custom 64x64 Inline-SVG Empty State Illustrations
   * ---------------------------------------------------------------------- */
  const EMPTY_SVGS = {
    dna: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.12)" stroke="rgba(13,148,136,0.3)"/><path d="M18 14c0 12 28 12 28 22S18 46 18 52" stroke="#14b8a6" stroke-width="2.8" stroke-linecap="round"/><path d="M46 14c0 12-28 12-28 22s28 10 28 16" stroke="#818cf8" stroke-width="2.8" stroke-linecap="round"/><line x1="21" y1="20" x2="43" y2="20" stroke="#5eead4" stroke-width="2" stroke-linecap="round"/><line x1="26" y1="28" x2="38" y2="28" stroke="#a5b4fc" stroke-width="2" stroke-linecap="round"/><line x1="26" y1="40" x2="38" y2="40" stroke="#5eead4" stroke-width="2" stroke-linecap="round"/><line x1="21" y1="48" x2="43" y2="48" stroke="#a5b4fc" stroke-width="2" stroke-linecap="round"/></svg>',
    rna: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(79,70,229,0.12)" stroke="rgba(129,140,248,0.32)"/><path d="M12 38c6-18 14-18 20 0s14 18 20 0" stroke="#818cf8" stroke-width="3" stroke-linecap="round"/><path d="M18 28v-8M25 24v-7M39 24v-7M46 28v-8" stroke="#14b8a6" stroke-width="2.4" stroke-linecap="round"/><circle cx="18" cy="18" r="2.2" fill="#2dd4bf"/><circle cx="25" cy="15" r="2.2" fill="#f59e0b"/><circle cx="39" cy="15" r="2.2" fill="#38bdf8"/><circle cx="46" cy="18" r="2.2" fill="#fb7185"/></svg>',
    cell: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(16,185,129,0.12)" stroke="rgba(16,185,129,0.3)"/><circle cx="32" cy="32" r="20" stroke="#10b981" stroke-width="2.6"/><circle cx="30" cy="30" r="8" fill="rgba(99,102,241,0.22)" stroke="#6366f1" stroke-width="2.2"/><ellipse cx="44" cy="38" rx="4.5" ry="2.5" transform="rotate(-35 44 38)" fill="rgba(245,158,11,0.35)" stroke="#f59e0b" stroke-width="1.6"/><circle cx="21" cy="42" r="2.4" fill="#14b8a6"/><circle cx="43" cy="21" r="2" fill="#38bdf8"/></svg>',
    protein: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.12)" stroke="rgba(20,184,166,0.32)"/><path d="M14 40c5-20 12-20 17 0s12 18 19-6" stroke="#14b8a6" stroke-width="3.6" stroke-linecap="round"/><path d="M18 24c6 8 16 14 28 10" stroke="#818cf8" stroke-width="2.2" stroke-dasharray="3 3" stroke-linecap="round"/><circle cx="22" cy="23" r="3.5" fill="#38bdf8"/><circle cx="45" cy="33" r="3.5" fill="#f59e0b"/></svg>',
    structure: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(2,132,199,0.12)" stroke="rgba(56,189,248,0.32)"/><polygon points="32,12 50,22 50,42 32,52 14,42 14,22" fill="rgba(56,189,248,0.1)" stroke="#38bdf8" stroke-width="2.4" stroke-linejoin="round"/><path d="M32 32l18-10M32 32v20M32 32L14 22" stroke="#14b8a6" stroke-width="2"/><circle cx="32" cy="32" r="4" fill="#14b8a6"/></svg>',
    pathway: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(99,102,241,0.12)" stroke="rgba(129,140,248,0.3)"/><path d="M18 32h12m4-12l12 12m-12 12l12-12" stroke="#94a3b8" stroke-width="2" stroke-linecap="round"/><circle cx="16" cy="32" r="5" fill="#14b8a6"/><circle cx="32" cy="20" r="5" fill="#818cf8"/><circle cx="32" cy="44" r="5" fill="#f59e0b"/><circle cx="48" cy="32" r="5" fill="#38bdf8"/></svg>',
    chart: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(13,148,136,0.1)" stroke="rgba(148,163,184,0.32)"/><path d="M14 46h36" stroke="#64748b" stroke-width="2.2" stroke-linecap="round"/><rect x="18" y="32" width="7" height="14" rx="2" fill="#14b8a6"/><rect x="29" y="22" width="7" height="24" rx="2" fill="#818cf8"/><rect x="40" y="16" width="7" height="30" rx="2" fill="#38bdf8"/></svg>',
    search: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(79,70,229,0.1)" stroke="rgba(129,140,248,0.28)"/><circle cx="29" cy="29" r="11" stroke="#818cf8" stroke-width="2.8"/><path d="M37.5 37.5L47 47" stroke="#14b8a6" stroke-width="3.2" stroke-linecap="round"/><circle cx="29" cy="29" r="4" fill="rgba(20,184,166,0.3)"/></svg>',
    folder: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(245,158,11,0.1)" stroke="rgba(245,158,11,0.28)"/><path d="M12 22a4 4 0 0 1 4-4h10l4 5h18a4 4 0 0 1 4 4v17a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4V22z" fill="rgba(245,158,11,0.16)" stroke="#f59e0b" stroke-width="2.4"/></svg>',
    microscope: '<svg viewBox="0 0 64 64" fill="none" aria-hidden="true"><rect x="4" y="4" width="56" height="56" rx="16" fill="rgba(14,165,233,0.12)" stroke="rgba(56,189,248,0.32)"/><path d="M27 14h8l4 18-8 3-4-21z" fill="rgba(56,189,248,0.24)" stroke="#38bdf8" stroke-width="2.2" stroke-linejoin="round"/><path d="M35 28a11 11 0 0 1 5 18H18" stroke="#14b8a6" stroke-width="2.8" stroke-linecap="round"/><line x1="20" y1="38" x2="36" y2="38" stroke="#818cf8" stroke-width="2.4" stroke-linecap="round"/><line x1="16" y1="49" x2="48" y2="49" stroke="#64748b" stroke-width="2.8" stroke-linecap="round"/></svg>',
  };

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

  /* ----------------------------------------------------------------------
   * Radial KPI Gauge & Stacked Base Micro-Bar Helpers (window.SutraGFX)
   * ---------------------------------------------------------------------- */
  function renderRadialGauge(percent, label, colorVar) {
    const p = Math.max(0, Math.min(100, Number(percent) || 0));
    const r = 18;
    const circ = 2 * Math.PI * r;
    const offset = circ * (1 - p / 100);
    const stroke = colorVar || "var(--accent)";
    return (
      '<div class="sutra-radial-gauge" role="img" aria-label="' + escHtml(label + ": " + p.toFixed(1) + "%") + '">' +
        '<svg viewBox="0 0 46 46" width="46" height="46" aria-hidden="true">' +
          '<circle cx="23" cy="23" r="' + r + '" fill="none" stroke="var(--studio-surface-muted)" stroke-width="4.5"/>' +
          '<circle cx="23" cy="23" r="' + r + '" fill="none" stroke="' + escHtml(stroke) + '" stroke-width="4.5" stroke-linecap="round" ' +
            'stroke-dasharray="' + circ.toFixed(2) + '" stroke-dashoffset="' + offset.toFixed(2) + '" transform="rotate(-90 23 23)"/>' +
          '<text x="23" y="27" text-anchor="middle" font-size="10.5" font-weight="800" fill="var(--studio-text-strong)">' + escHtml(Math.round(p) + "%") + "</text>" +
        "</svg>" +
        (label ? '<span style="font-size:12px;color:var(--studio-text-subtle);font-weight:700;">' + escHtml(label) + "</span>" : "") +
      "</div>"
    );
  }

  function renderBaseBar(counts) {
    const c = counts || {};
    const keys = ["A", "T", "U", "G", "C"].filter((k) => Number(c[k] || 0) > 0);
    const total = keys.reduce((s, k) => s + Number(c[k] || 0), 0);
    if (!total) return "";
    const segs = keys
      .map((k) => {
        const pct = (Number(c[k]) / total) * 100;
        return '<div class="sutra-base-seg" style="width:' + pct.toFixed(2) + "%;background:" + getNtColorVar(k) + ';" title="' + escHtml(k + ": " + c[k] + " (" + pct.toFixed(1) + "%)") + '"></div>';
      })
      .join("");
    const legend = keys
      .map((k) => {
        const pct = (Number(c[k]) / total) * 100;
        return '<span><strong style="color:' + getNtColorVar(k) + ';">' + escHtml(k) + "</strong> " + escHtml(pct.toFixed(1) + "%") + "</span>";
      })
      .join("");
    return '<div class="sutra-base-bar" aria-label="Base composition bar">' + segs + '</div><div class="sutra-base-legend">' + legend + "</div>";
  }

  /* ----------------------------------------------------------------------
   * DNA Barcode Fingerprint SVG Strip & Ease-Out Number Counter
   * ---------------------------------------------------------------------- */
  function renderDnaBarcode(seq, opts) {
    const clean = String(seq || "").toUpperCase().replace(/[^ATUGCN]/g, "");
    if (!clean) return "";
    const cfg = opts || {};
    const maxBars = Math.min(clean.length, Number(cfg.maxBars) || 64);
    const height = Number(cfg.height) || 18;
    const width = Number(cfg.width) || Math.max(48, maxBars * 4);
    const barW = width / maxBars;
    const compact = !!cfg.compact;
    const rects = [];
    for (let i = 0; i < maxBars; i++) {
      const idx = maxBars < clean.length ? Math.floor((i * clean.length) / maxBars) : i;
      const b = clean[idx];
      rects.push(
        '<rect x="' + (i * barW).toFixed(2) + '" y="0" width="' + Math.max(1.2, barW - (compact ? 0 : 0.45)).toFixed(2) +
        '" height="' + height + '" fill="' + getNtColorVar(b) + '"/>'
      );
    }
    const svg =
      '<svg class="' + (compact ? "" : "sutra-dna-barcode-svg") + '" viewBox="0 0 ' + width + " " + height + '" ' +
      (compact ? 'width="' + width + '" height="' + height + '" ' : 'preserveAspectRatio="none" ') +
      'role="img" aria-label="DNA Barcode fingerprint (' + escHtml(clean.length) + ' nt)">' +
      rects.join("") + "</svg>";
    if (compact) return svg;
    return (
      '<div class="sutra-dna-barcode-wrap">' +
        '<span class="sutra-dna-barcode-label">DNA Barcode &middot; ' + escHtml(clean.length) + ' nt</span>' +
        svg +
      "</div>"
    );
  }

  function animateNumber(el, target, opts) {
    if (!el) return;
    const cfg = opts || {};
    const to = Number(target) || 0;
    const from = Number(cfg.from != null ? cfg.from : 0);
    const duration = Math.max(120, Number(cfg.duration) || 520);
    const decimals = Number(cfg.decimals) || 0;
    const suffix = String(cfg.suffix || "");
    const prefix = String(cfg.prefix || "");
    if (REDUCED_MOTION) {
      el.textContent = prefix + to.toFixed(decimals) + suffix;
      return;
    }
    const t0 = performance.now();
    function step(now) {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      const val = from + (to - from) * eased;
      el.textContent = prefix + val.toFixed(decimals) + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  /* ----------------------------------------------------------------------
   * Ultra-Thin Top Loading Progress Shimmer Bar (#sutraTopProgressBar)
   * Tracks in-flight fetch() calls cleanly without altering responses.
   * ---------------------------------------------------------------------- */
  function initTopProgressBar() {
    const bar = document.getElementById("sutraTopProgressBar");
    if (!bar || typeof window.fetch !== "function" || window.__sutraFetchWrapped) return;
    window.__sutraFetchWrapped = true;
    const origFetch = window.fetch.bind(window);
    let activeCount = 0;
    let finishTimer = null;

    function startBar() {
      if (finishTimer) {
        window.clearTimeout(finishTimer);
        finishTimer = null;
      }
      activeCount += 1;
      bar.classList.add("is-active");
      bar.style.width = Math.min(82, 22 + activeCount * 16) + "%";
    }

    function endBar() {
      activeCount = Math.max(0, activeCount - 1);
      if (activeCount > 0) return;
      bar.style.width = "100%";
      finishTimer = window.setTimeout(() => {
        bar.classList.remove("is-active");
        bar.style.width = "0%";
      }, 240);
    }

    window.fetch = function () {
      const arg0 = arguments[0];
      const urlStr = typeof arg0 === "string" ? arg0 : (arg0 && arg0.url) || "";
      const track = urlStr.indexOf("/api/") !== -1 && urlStr.indexOf("/api/v1/health") === -1;
      if (track) startBar();
      return origFetch.apply(window, arguments).then(
        (res) => { if (track) endBar(); return res; },
        (err) => { if (track) endBar(); throw err; }
      );
    };
  }

  /* ----------------------------------------------------------------------
   * Navigation Helper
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

  function goView(viewName) {
    const btn = document.querySelector('.sutra-sidebar .nav-btn[data-view="' + viewName + '"]');
    if (btn) btn.click();
    else window.location.hash = viewName;
  }

  /* ----------------------------------------------------------------------
   * 1-Second Session-Once Brand Splash (#sutraSplash)
   * ---------------------------------------------------------------------- */
  function initSplash() {
    const splash = document.getElementById("sutraSplash");
    if (!splash) return;
    let seen = false;
    try {
      seen = window.sessionStorage.getItem(SPLASH_SESSION_KEY) === "1";
    } catch (_) {}

    function dismiss() {
      splash.classList.add("is-hidden");
      splash.hidden = true;
      try {
        window.sessionStorage.setItem(SPLASH_SESSION_KEY, "1");
      } catch (_) {}
    }

    if (seen || REDUCED_MOTION) {
      splash.classList.add("is-hidden");
      splash.hidden = true;
      return;
    }

    splash.hidden = false;
    splash.classList.remove("is-hidden");
    const timer = window.setTimeout(dismiss, 1050);
    const skipBtn = document.getElementById("sutraSplashSkipBtn");
    if (skipBtn) {
      skipBtn.addEventListener("click", () => {
        window.clearTimeout(timer);
        dismiss();
      });
    }
    splash.addEventListener("click", (ev) => {
      if (ev.target === splash) {
        window.clearTimeout(timer);
        dismiss();
      }
    });
  }

  /* ----------------------------------------------------------------------
   * Theme, 4-Accent Palette & View Density Controls + Studio Look Popover
   * ---------------------------------------------------------------------- */
  function applyAccent(accent, persist) {
    const valid = ACCENTS.includes(accent) ? accent : "teal";
    document.documentElement.setAttribute("data-accent", valid);
    document.querySelectorAll(".studio-swatch-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-set-accent") === valid);
    });
    if (persist) {
      try { window.localStorage.setItem(ACCENT_STORAGE_KEY, valid); } catch (_) {}
    }
    refreshHeroAccentColors();
  }

  function applyDensity(density, persist) {
    const valid = density === "compact" ? "compact" : "comfortable";
    document.documentElement.setAttribute("data-density", valid);
    document.querySelectorAll("[data-set-density]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-set-density") === valid);
    });
    if (persist) {
      try { window.localStorage.setItem(DENSITY_STORAGE_KEY, valid); } catch (_) {}
    }
  }

  function syncThemeButtons() {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    document.querySelectorAll("[data-set-theme]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-set-theme") === (isDark ? "dark" : "light"));
    });
  }

  function cycleAccent() {
    const cur = document.documentElement.getAttribute("data-accent") || "teal";
    const next = ACCENTS[(ACCENTS.indexOf(cur) + 1) % ACCENTS.length];
    applyAccent(next, true);
  }

  function toggleDensity() {
    const cur = document.documentElement.getAttribute("data-density") || "comfortable";
    applyDensity(cur === "compact" ? "comfortable" : "compact", true);
  }

  function initStudioLookControls() {
    let savedAccent = "teal";
    let savedDensity = "comfortable";
    try {
      savedAccent = window.localStorage.getItem(ACCENT_STORAGE_KEY) || "teal";
      savedDensity = window.localStorage.getItem(DENSITY_STORAGE_KEY) || "comfortable";
    } catch (_) {}
    applyAccent(savedAccent, false);
    applyDensity(savedDensity, false);
    syncThemeButtons();

    const lookBtn = document.getElementById("studioLookBtn");
    const pop = document.getElementById("studioLookPopover");
    const toolsBtn = document.getElementById("topbarToolsMenuBtn");
    const toolsMenu = document.getElementById("topbarToolsMenu");
    const aboutBtn = document.getElementById("sidebarAboutBtn");
    const aboutPop = document.getElementById("sidebarAboutPopover");

    function closeToolsMenu() {
      if (toolsMenu && !toolsMenu.hidden) {
        toolsMenu.hidden = true;
        toolsMenu.classList.remove("open");
        toolsBtn?.setAttribute("aria-expanded", "false");
      }
      if (pop && pop.classList.contains("open")) {
        pop.classList.remove("open");
        pop.hidden = true;
        lookBtn?.setAttribute("aria-expanded", "false");
      }
    }

    function closeAboutPopover() {
      if (aboutPop && !aboutPop.hidden) {
        aboutPop.hidden = true;
        aboutBtn?.setAttribute("aria-expanded", "false");
      }
    }

    if (toolsBtn && toolsMenu) {
      toolsBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeAboutPopover();
        const open = toolsMenu.hidden;
        toolsMenu.hidden = !open;
        toolsMenu.classList.toggle("open", open);
        toolsBtn.setAttribute("aria-expanded", open ? "true" : "false");
        if (!open && pop) {
          pop.classList.remove("open");
          pop.hidden = true;
          lookBtn?.setAttribute("aria-expanded", "false");
        }
      });
      ["presentationModeBtn", "openInspectorBtn", "shortcutsModalBtn", "resetWorkspaceBtn", "topbarContextPill"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", () => closeToolsMenu());
      });
    }

    if (aboutBtn && aboutPop) {
      aboutBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeToolsMenu();
        const open = aboutPop.hidden;
        aboutPop.hidden = !open;
        aboutBtn.setAttribute("aria-expanded", open ? "true" : "false");
      });
      document.getElementById("sidebarAboutCapBtn")?.addEventListener("click", () => {
        closeAboutPopover();
        goView("reports");
        window.setTimeout(() => document.querySelector('#repSubNavBar [data-rep-sub="stats"]')?.click(), 60);
      });
    }

    if (lookBtn && pop) {
      lookBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const open = pop.classList.toggle("open");
        pop.hidden = !open;
        lookBtn.setAttribute("aria-expanded", open ? "true" : "false");
        syncThemeButtons();
      });
    }

    document.addEventListener("click", (ev) => {
      if (toolsMenu && !toolsMenu.hidden && !toolsMenu.contains(ev.target) && ev.target !== toolsBtn) {
        closeToolsMenu();
      } else if (pop && pop.classList.contains("open") && !pop.contains(ev.target) && ev.target !== lookBtn && (!toolsMenu || !toolsMenu.contains(ev.target))) {
        pop.classList.remove("open");
        pop.hidden = true;
        lookBtn?.setAttribute("aria-expanded", "false");
      }
      if (aboutPop && !aboutPop.hidden && !aboutPop.contains(ev.target) && ev.target !== aboutBtn) {
        closeAboutPopover();
      }
    });

    document.querySelectorAll("[data-set-accent]").forEach((b) => {
      b.addEventListener("click", () => applyAccent(b.getAttribute("data-set-accent"), true));
    });
    document.querySelectorAll("[data-set-density]").forEach((b) => {
      b.addEventListener("click", () => applyDensity(b.getAttribute("data-set-density"), true));
    });
    document.querySelectorAll("[data-set-theme]").forEach((b) => {
      b.addEventListener("click", () => {
        const want = b.getAttribute("data-set-theme");
        const cur = document.documentElement.getAttribute("data-theme") || "light";
        if (want !== cur) {
          if (typeof window.__sutraToggleTheme === "function") {
            window.__sutraToggleTheme();
          } else {
            document.documentElement.setAttribute("data-theme", want);
            try { window.localStorage.setItem(THEME_STORAGE_KEY, want); } catch (_) {}
          }
        }
        syncThemeButtons();
        refreshHeroAccentColors();
      });
    });

    // Keep swatch/canvas synced when main themeToggleBtn is clicked
    document.getElementById("themeToggleBtn")?.addEventListener("click", () => {
      window.setTimeout(() => {
        syncThemeButtons();
        refreshHeroAccentColors();
      }, 20);
    });
  }

  /* ----------------------------------------------------------------------
   * Presentation Mode & Keyboard Shortcuts Modal (?)
   * ---------------------------------------------------------------------- */
  let lastFocusBeforeShortcuts = null;

  function setPresentationMode(active) {
    const on = !!active;
    document.body.classList.toggle("sutra-presentation-mode", on);
    const bar = document.getElementById("sutraPresentationBar");
    if (bar) bar.hidden = !on;
    const btn = document.getElementById("presentationModeBtn");
    if (btn) {
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    }
    const label = document.getElementById("presentationSectionLabel");
    const activeNav = document.querySelector(".sutra-sidebar .nav-btn.active");
    const viewName = activeNav ? activeNav.getAttribute("data-view") : "home";
    if (label) label.textContent = "SŪTRA — " + (VIEW_LABELS[viewName] || "Workspace");
    if (viewName === "home") refreshHeroCanvasState();
  }

  function openShortcutsModal() {
    const modal = document.getElementById("sutraShortcutsModal");
    if (!modal) return;
    lastFocusBeforeShortcuts = document.activeElement;
    modal.style.display = "flex";
    document.getElementById("shortcutsModalCloseBtn")?.focus();
  }

  function closeShortcutsModal() {
    const modal = document.getElementById("sutraShortcutsModal");
    if (!modal || modal.style.display === "none") return;
    modal.style.display = "none";
    if (lastFocusBeforeShortcuts && typeof lastFocusBeforeShortcuts.focus === "function") {
      try { lastFocusBeforeShortcuts.focus(); } catch (_) {}
      lastFocusBeforeShortcuts = null;
    }
  }

  function isEditableTarget(el) {
    if (!el) return false;
    const tag = (el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  function initPresentationAndShortcuts() {
    document.getElementById("presentationModeBtn")?.addEventListener("click", () => {
      setPresentationMode(!document.body.classList.contains("sutra-presentation-mode"));
    });
    document.getElementById("exitPresentationBtn")?.addEventListener("click", () => setPresentationMode(false));

    document.getElementById("shortcutsModalBtn")?.addEventListener("click", openShortcutsModal);
    document.getElementById("shortcutsModalCloseBtn")?.addEventListener("click", closeShortcutsModal);
    document.getElementById("sutraShortcutsModal")?.addEventListener("click", (ev) => {
      if (ev.target && ev.target.id === "sutraShortcutsModal") closeShortcutsModal();
    });

    // Single-key shortcuts (P, T, S, ?) ignoring editable elements and modifier combos
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        const splash = document.getElementById("sutraSplash");
        if (splash && !splash.classList.contains("is-hidden")) {
          splash.classList.add("is-hidden");
          splash.hidden = true;
          try { window.sessionStorage.setItem(SPLASH_SESSION_KEY, "1"); } catch (_) {}
          return;
        }
        const pop = document.getElementById("studioLookPopover");
        if (pop && pop.classList.contains("open")) {
          pop.classList.remove("open");
          pop.hidden = true;
          document.getElementById("studioLookBtn")?.setAttribute("aria-expanded", "false");
          return;
        }
        const toolsMenu = document.getElementById("topbarToolsMenu");
        if (toolsMenu && !toolsMenu.hidden) {
          toolsMenu.hidden = true;
          toolsMenu.classList.remove("open");
          document.getElementById("topbarToolsMenuBtn")?.setAttribute("aria-expanded", "false");
          return;
        }
        const aboutPop = document.getElementById("sidebarAboutPopover");
        if (aboutPop && !aboutPop.hidden) {
          aboutPop.hidden = true;
          document.getElementById("sidebarAboutBtn")?.setAttribute("aria-expanded", "false");
          return;
        }
        const scModal = document.getElementById("sutraShortcutsModal");
        if (scModal && scModal.style.display !== "none") {
          closeShortcutsModal();
          return;
        }
        if (document.body.classList.contains("sutra-presentation-mode")) {
          setPresentationMode(false);
          return;
        }
        if (document.body.classList.contains("sidebar-mobile-open")) {
          setMobileDrawerOpen(false);
          return;
        }
        return;
      }

      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (isEditableTarget(ev.target)) return;

      const k = ev.key;
      if (k === "p" || k === "P") {
        ev.preventDefault();
        setPresentationMode(!document.body.classList.contains("sutra-presentation-mode"));
      } else if (k === "t" || k === "T") {
        ev.preventDefault();
        if (typeof window.__sutraToggleTheme === "function") window.__sutraToggleTheme();
        else document.getElementById("themeToggleBtn")?.click();
        window.setTimeout(() => { syncThemeButtons(); refreshHeroAccentColors(); }, 20);
      } else if (k === "s" || k === "S") {
        ev.preventDefault();
        applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true);
      } else if (k === "?") {
        ev.preventDefault();
        openShortcutsModal();
      }
    });
  }

  /* ----------------------------------------------------------------------
   * Sidebar Rail: Icons, Collapse Persistence, Mobile Drawer & Active Sync
   * ---------------------------------------------------------------------- */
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
      try { window.localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "1" : "0"); } catch (_) {}
    }
  }

  function setMobileDrawerOpen(open) {
    document.body.classList.toggle("sidebar-mobile-open", !!open);
    const toggleBtn = document.getElementById("sidebarMobileToggleBtn");
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function updateContextPill() {
    const pill = document.getElementById("topbarContextPill");
    const txt = document.getElementById("topbarContextText");
    const bcSlot = document.getElementById("topbarBarcodeSlot");
    if (!pill || !txt) return;
    const detailTitle = document.getElementById("detailTitle");
    const structTitle = document.getElementById("structInspectorTitle");
    const dogmaIn = document.getElementById("dogmaMiniInput");
    const seqText = detailTitle && detailTitle.textContent.trim();
    const structMatch = structTitle && structTitle.textContent.match(/\b([1-9][A-Z0-9]{3})\b/);
    const activeSeq = (heroSeq || (dogmaIn && dogmaIn.value) || "").toUpperCase().replace(/[^ATUGCN]/g, "");
    if (seqText) {
      txt.textContent = "Seq: " + seqText.slice(0, 18);
      pill.setAttribute("data-ctx-target", "analysis");
      pill.setAttribute("title", "Jump to active sequence: " + seqText);
      if (bcSlot) bcSlot.innerHTML = renderDnaBarcode(activeSeq || HELIX_SEQ_DEFAULT, { compact: true, width: 38, height: 10, maxBars: 18 });
    } else if (structMatch) {
      txt.textContent = "3D: " + structMatch[1];
      pill.setAttribute("data-ctx-target", "structure");
      pill.setAttribute("title", "Jump to active 3D structure: " + structMatch[1]);
      if (bcSlot) bcSlot.innerHTML = "";
    } else if (activeSeq.length >= 6) {
      txt.textContent = "Helix: " + activeSeq.slice(0, 9) + (activeSeq.length > 9 ? "…" : "");
      pill.setAttribute("data-ctx-target", "home");
      pill.setAttribute("title", "Active DNA thread (" + activeSeq.length + " nt) — click to inspect");
      if (bcSlot) bcSlot.innerHTML = renderDnaBarcode(activeSeq, { compact: true, width: 38, height: 10, maxBars: 18 });
    } else {
      txt.textContent = "No active record";
      pill.setAttribute("data-ctx-target", "home");
      pill.setAttribute("title", "Click to open Universal Inspector or load a sequence");
      if (bcSlot) bcSlot.innerHTML = "";
    }
  }

  function syncActiveChrome(viewName) {
    const activeView = viewName || "analysis";
    document.body.setAttribute("data-active-view", activeView);
    const crumb = document.getElementById("topbarActiveSection");
    if (crumb) crumb.textContent = VIEW_LABELS[activeView] || "Workspace";
    const pLabel = document.getElementById("presentationSectionLabel");
    if (pLabel) pLabel.textContent = "SŪTRA — " + (VIEW_LABELS[activeView] || "Workspace");
    document.querySelectorAll(".bio-thread-link").forEach((link) => {
      link.classList.toggle("is-active", link.getAttribute("data-thread-nav") === activeView);
    });
    updateContextPill();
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
    try { savedCollapsed = window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1"; } catch (_) {}
    applySidebarCollapsed(savedCollapsed, false);

    document.getElementById("sidebarCollapseBtn")?.addEventListener("click", () => {
      applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true);
    });
    document.getElementById("sidebarMobileToggleBtn")?.addEventListener("click", () => {
      setMobileDrawerOpen(!document.body.classList.contains("sidebar-mobile-open"));
    });
    document.getElementById("sidebarBackdrop")?.addEventListener("click", () => setMobileDrawerOpen(false));
    document.getElementById("topbarBrandBtn")?.addEventListener("click", () => {
      goView("home");
      setMobileDrawerOpen(false);
    });
    document.getElementById("topbarContextPill")?.addEventListener("click", () => {
      const target = document.getElementById("topbarContextPill").getAttribute("data-ctx-target");
      if (target && target !== "home") goView(target);
      else document.getElementById("openInspectorBtn")?.click();
    });

    document.querySelectorAll(".sutra-sidebar .nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        syncActiveChrome(btn.getAttribute("data-view"));
        if (window.innerWidth < 1024) setMobileDrawerOpen(false);
      });
    });

    const navEl = document.querySelector(".sutra-sidebar .main-nav");
    if (navEl) {
      const obs = new MutationObserver(() => {
        const activeBtn = document.querySelector(".sutra-sidebar .nav-btn.active");
        if (activeBtn) syncActiveChrome(activeBtn.getAttribute("data-view"));
      });
      obs.observe(navEl, { attributes: true, subtree: true, attributeFilter: ["class"] });
    }

    const initialActive = document.querySelector(".sutra-sidebar .nav-btn.active");
    syncActiveChrome(initialActive ? initialActive.getAttribute("data-view") : "analysis");
  }

  /* ----------------------------------------------------------------------
   * Live Server Health Dot
   * ---------------------------------------------------------------------- */
  let healthCache = { ok: null, version: "1.8.0", engines: 16 };

  function renderHealthBadge(state, detail) {
    const pill = document.getElementById("topbarHealthBadge");
    const txt = document.getElementById("topbarHealthText");
    if (!pill) return;
    pill.classList.toggle("is-ok", state === "ok");
    pill.classList.toggle("is-error", state === "error");
    if (txt) txt.textContent = state === "ok" ? "Online" : state === "error" ? "Offline" : "Checking";
    pill.setAttribute("title", detail || "Local SŪTRA server status (click to re-check)");
    const kpiServer = document.getElementById("homeKpiServerVal");
    const kpiServerSub = document.getElementById("homeKpiServerSub");
    if (kpiServer) kpiServer.textContent = state === "ok" ? "Online" : state === "error" ? "Offline" : "Checking";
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
        healthCache = { ok: true, version: data.version || "1.8.0", engines: data.engine_packages || 16 };
        renderHealthBadge("ok", "Server Online · v" + healthCache.version + " · " + healthCache.engines + " engines");
        if (typeof window.__sutraHideOfflineBanner === "function") window.__sutraHideOfflineBanner();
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
    document.getElementById("topbarHealthBadge")?.addEventListener("click", checkServerHealthOnce);
    document.getElementById("sutraOfflineRetryBtn")?.addEventListener("click", () => setTimeout(checkServerHealthOnce, 80));
    window.addEventListener("online", checkServerHealthOnce);
    window.addEventListener("offline", () => renderHealthBadge("error", "Browser offline"));
    checkServerHealthOnce();
  }

  /* ----------------------------------------------------------------------
   * Real-Time 3D-Projected Interactive DNA Double Helix (<canvas id="sutraHeroCanvas">)
   * Modes: Double Helix | Wave | Lattice, z-depth sorting, sequence-driven colors,
   * A-T (2 H-bonds) & G-C (3 H-bonds), pointer tilt, drag-to-spin, accent-reactive.
   * Zero external libraries; honors prefers-reduced-motion & visibilitychange.
   * ---------------------------------------------------------------------- */
  const HELIX_SEQ_DEFAULT = "ATGCGATACGTTAGCTAG";
  let heroSeq = HELIX_SEQ_DEFAULT;
  let heroMode = "helix"; // "helix" | "wave" | "lattice"
  let helixRafId = null;
  let helixPaused = false;
  let helixLabels = false;
  let helixAngle = 0;
  let helixTiltX = 0.22;
  let helixTiltY = 0;
  let helixDragging = false;
  let helixLastX = 0;
  let helixBound = false;
  let helixParticles = [];
  let helixColors = { a1: "#14b8a6", a2: "#818cf8" };
  let heroNtPalette = { A: "#34d399", T: "#fbbf24", U: "#f59e0b", G: "#38bdf8", C: "#f472b6", N: "#94a3b8" };

  function setHeroSequence(seq) {
    const clean = String(seq || "").toUpperCase().replace(/[^ATUGCN]/g, "").slice(0, 32);
    heroSeq = clean.length >= 4 ? clean : HELIX_SEQ_DEFAULT;
    updateContextPill();
    if (isHomeVisible()) {
      const c = document.getElementById("sutraHeroCanvas");
      if (c && c.getContext) draw3dHelixFrame(c, c.getContext("2d"));
    }
  }

  function setHeroMode(mode) {
    const allowed = ["helix", "wave", "lattice"];
    heroMode = allowed.includes(mode) ? mode : "helix";
    document.querySelectorAll(".studio-hud-mode-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-hero-mode") === heroMode);
    });
    if (isHomeVisible()) {
      const c = document.getElementById("sutraHeroCanvas");
      if (c && c.getContext) draw3dHelixFrame(c, c.getContext("2d"));
    }
  }

  function refreshHeroAccentColors() {
    helixColors = {
      a1: getCssColor("--accent", "#14b8a6"),
      a2: getCssColor("--accent-2", "#818cf8"),
    };
    heroNtPalette = {
      A: getCssColor("--nt-a", "#34d399"),
      T: getCssColor("--nt-t", "#fbbf24"),
      U: getCssColor("--nt-u", "#f59e0b"),
      G: getCssColor("--nt-g", "#38bdf8"),
      C: getCssColor("--nt-c", "#f472b6"),
      N: getCssColor("--aa-stop", "#94a3b8"),
    };
    if (isHomeVisible()) {
      const c = document.getElementById("sutraHeroCanvas");
      if (c && c.getContext) draw3dHelixFrame(c, c.getContext("2d"));
    }
  }

  function initHelixParticles() {
    helixParticles = [];
    for (let i = 0; i < 28; i++) {
      helixParticles.push({
        x: Math.random(),
        y: Math.random(),
        vx: (Math.random() - 0.5) * 0.0005,
        vy: (Math.random() - 0.5) * 0.0005,
        r: 1 + Math.random() * 2.1,
        a: 0.16 + Math.random() * 0.34,
      });
    }
  }

  function project3d(x, y, z, cx, cy, fov, dist) {
    const scale = fov / (dist + z);
    return { sx: cx + x * scale, sy: cy + y * scale, scale: scale, z: z };
  }

  function draw3dHelixFrame(canvas, ctx) {
    const isStacked = window.matchMedia && window.matchMedia("(max-width: 720px)").matches;
    const rect = isStacked ? canvas.getBoundingClientRect() : canvas.parentElement.getBoundingClientRect();
    const w = Math.max(240, Math.floor(rect.width));
    const h = Math.max(200, Math.floor(rect.height));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    // Subtle ambient drifting particles
    helixParticles.forEach((p) => {
      if (!helixPaused && !REDUCED_MOTION) {
        p.x = (p.x + p.vx + 1) % 1;
        p.y = (p.y + p.vy + 1) % 1;
      }
      ctx.fillStyle = "rgba(148, 163, 184, " + p.a.toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
      ctx.fill();
    });

    // Position the 3D helix cleanly inside .studio-hero-gfx on wide screens,
    // or centered in its dedicated stacked viewport on <=720px screens.
    const wide = !isStacked && w >= 720;
    const gfxEl = canvas.parentElement ? canvas.parentElement.querySelector(".studio-hero-gfx") : null;
    let cx = wide ? w * 0.74 : w * 0.5;
    let cy = h * 0.5;
    let radius = wide ? Math.min(64, h * 0.27) : Math.min(54, w * 0.2, h * 0.27);
    let spanH = wide ? h * 0.8 : h * 0.82;
    if (wide && gfxEl) {
      const gr = gfxEl.getBoundingClientRect();
      if (gr.width > 80 && gr.height > 80) {
        cx = (gr.left - rect.left) + gr.width * 0.5;
        cy = (gr.top - rect.top) + gr.height * 0.5;
        radius = Math.min(58, gr.width * 0.22, gr.height * 0.28);
        spanH = Math.min(h * 0.8, gr.height * 0.82);
      }
    }
    const nPairs = heroSeq.length;
    const fov = 320;
    const camDist = 280;

    const items = [];
    const strandA = [];
    const strandB = [];
    const cosT = Math.cos(helixTiltX);
    const sinT = Math.sin(helixTiltX);

    function xform(x, y, z) {
      const xr = x * Math.cos(helixTiltY) - z * Math.sin(helixTiltY);
      const zr = x * Math.sin(helixTiltY) + z * Math.cos(helixTiltY);
      const yr = y * cosT - zr * sinT;
      const zf = y * sinT + zr * cosT;
      return { x: xr, y: yr, z: zf };
    }

    function compBase(b) {
      if (b === "A") return "T";
      if (b === "T" || b === "U") return "A";
      if (b === "G") return "C";
      if (b === "C") return "G";
      return "N";
    }

    if (heroMode === "lattice") {
      // 3D Molecular Crystal / Bio-Lattice projection using sequence colors
      const cols = 5;
      const rows = 4;
      const stepX = wide ? 36 : 26;
      const stepY = 38;
      const latPts = [];
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const idx = r * cols + c;
          const b = heroSeq[idx % nPairs];
          const lx = (c - (cols - 1) / 2) * stepX;
          const ly = (r - (rows - 1) / 2) * stepY;
          const lz = Math.sin(helixAngle + c * 0.8 + r * 0.9) * 34;
          const rotX = lx * Math.cos(helixAngle * 0.55) - lz * Math.sin(helixAngle * 0.55);
          const rotZ = lx * Math.sin(helixAngle * 0.55) + lz * Math.cos(helixAngle * 0.55);
          const tf = xform(rotX, ly, rotZ);
          const pr = project3d(tf.x, tf.y, tf.z, cx, cy, fov, camDist);
          latPts.push({ p: pr, r: r, c: c, base: b, color: heroNtPalette[b] || helixColors.a1 });
        }
      }
      ctx.save();
      latPts.forEach((a, i) => {
        latPts.forEach((b, j) => {
          if (j <= i) return;
          const distGrid = Math.abs(a.r - b.r) + Math.abs(a.c - b.c);
          if (distGrid === 1) {
            ctx.strokeStyle = helixColors.a1;
            ctx.globalAlpha = Math.max(0.14, 0.45 - ((a.p.z + b.p.z) * 0.5) / 260);
            ctx.lineWidth = 1.4;
            ctx.beginPath();
            ctx.moveTo(a.p.sx, a.p.sy);
            ctx.lineTo(b.p.sx, b.p.sy);
            ctx.stroke();
          }
        });
      });
      ctx.restore();
      latPts.sort((a, b) => b.p.z - a.p.z).forEach((pt) => {
        const alpha = Math.max(0.32, Math.min(1, 0.78 - pt.p.z / 180));
        const rad = 5.4 * pt.p.scale;
        ctx.save();
        ctx.globalAlpha = alpha;
        ctx.shadowBlur = 12 * pt.p.scale;
        ctx.shadowColor = pt.color;
        ctx.fillStyle = pt.color;
        ctx.beginPath();
        ctx.arc(pt.p.sx, pt.p.sy, rad, 0, Math.PI * 2);
        ctx.fill();
        if (helixLabels) {
          ctx.shadowBlur = 0;
          ctx.font = "800 10px ui-monospace, Menlo, monospace";
          ctx.fillStyle = "#060a14";
          ctx.textAlign = "center";
          ctx.fillText(pt.base, pt.p.sx, pt.p.sy + 3.5);
        }
        ctx.restore();
      });
      return;
    }

    for (let i = 0; i < nPairs; i++) {
      const t = i / Math.max(1, nPairs - 1) - 0.5;
      const theta = helixAngle + i * (heroMode === "wave" ? 0.42 : 0.52);
      const base = heroSeq[i];
      const comp = compBase(base);
      const isGC = base === "G" || base === "C";
      let x1, y1, z1, x2, y2, z2;
      if (heroMode === "wave") {
        // Horizontal ribbon wave harmonic
        const spanW = wide ? w * 0.42 : w * 0.76;
        x1 = t * spanW;
        x2 = t * spanW;
        y1 = Math.sin(theta) * (radius * 0.68);
        y2 = Math.sin(theta + Math.PI) * (radius * 0.68);
        z1 = Math.cos(theta) * (radius * 0.48);
        z2 = Math.cos(theta + Math.PI) * (radius * 0.48);
      } else {
        const y = t * spanH;
        x1 = Math.cos(theta) * radius;
        y1 = y;
        z1 = Math.sin(theta) * radius;
        x2 = Math.cos(theta + Math.PI) * radius;
        y2 = y;
        z2 = Math.sin(theta + Math.PI) * radius;
      }

      const p1Raw = xform(x1, y1, z1);
      const p2Raw = xform(x2, y2, z2);
      const p1 = project3d(p1Raw.x, p1Raw.y, p1Raw.z, cx, cy, fov, camDist);
      const p2 = project3d(p2Raw.x, p2Raw.y, p2Raw.z, cx, cy, fov, camDist);
      strandA.push(p1);
      strandB.push(p2);

      // Rung item for z-depth sorting (sequence-driven colors)
      items.push({
        kind: "rung",
        z: (p1.z + p2.z) * 0.5,
        p1: p1,
        p2: p2,
        base: base,
        comp: comp,
        hbonds: isGC ? 3 : 2,
        colorA: heroNtPalette[base] || "#38bdf8",
        colorB: heroNtPalette[comp] || "#f472b6",
      });
      // Phosphate node items
      items.push({ kind: "node", z: p1.z, p: p1, color: helixColors.a1 });
      items.push({ kind: "node", z: p2.z, p: p2, color: helixColors.a2 });
    }

    // Sugar-phosphate backbone spline curves
    function strokeStrand(pts, color) {
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 3.2;
      ctx.globalAlpha = 0.72;
      ctx.beginPath();
      pts.forEach((pt, idx) => {
        if (idx === 0) ctx.moveTo(pt.sx, pt.sy);
        else ctx.lineTo(pt.sx, pt.sy);
      });
      ctx.stroke();
      ctx.restore();
    }
    strokeStrand(strandA, helixColors.a1);
    strokeStrand(strandB, helixColors.a2);

    // Depth sort: back (large z) to front (small z)
    items.sort((a, b) => b.z - a.z);

    items.forEach((it) => {
      const depthAlpha = Math.max(0.28, Math.min(1, 0.72 - it.z / 190));
      if (it.kind === "rung") {
        const mx = (it.p1.sx + it.p2.sx) * 0.5;
        const my = (it.p1.sy + it.p2.sy) * 0.5;
        ctx.save();
        ctx.globalAlpha = depthAlpha * 0.9;
        // Half rung A
        ctx.strokeStyle = it.colorA;
        ctx.lineWidth = 2.4 * it.p1.scale;
        ctx.beginPath();
        ctx.moveTo(it.p1.sx, it.p1.sy);
        ctx.lineTo(mx, my);
        ctx.stroke();
        // Half rung B
        ctx.strokeStyle = it.colorB;
        ctx.lineWidth = 2.4 * it.p2.scale;
        ctx.beginPath();
        ctx.moveTo(mx, my);
        ctx.lineTo(it.p2.sx, it.p2.sy);
        ctx.stroke();
        // Hydrogen bond dots (2 for A-T, 3 for G-C)
        for (let b = 0; b < it.hbonds; b++) {
          const frac = (b + 1) / (it.hbonds + 1);
          const hx = it.p1.sx + (it.p2.sx - it.p1.sx) * (0.36 + frac * 0.28);
          const hy = it.p1.sy + (it.p2.sy - it.p1.sy) * (0.36 + frac * 0.28);
          ctx.fillStyle = "#f8fafc";
          ctx.beginPath();
          ctx.arc(hx, hy, 1.35 * ((it.p1.scale + it.p2.scale) * 0.5), 0, Math.PI * 2);
          ctx.fill();
        }
        if (helixLabels) {
          ctx.font = "700 10.5px ui-monospace, Menlo, monospace";
          ctx.fillStyle = "#f8fafc";
          ctx.textAlign = "center";
          ctx.fillText(it.base, (it.p1.sx + mx) * 0.5, (it.p1.sy + my) * 0.5 - 4);
          ctx.fillText(it.comp, (it.p2.sx + mx) * 0.5, (it.p2.sy + my) * 0.5 - 4);
        }
        ctx.restore();
      } else {
        const rad = 4.6 * it.p.scale;
        ctx.save();
        ctx.globalAlpha = depthAlpha;
        ctx.shadowBlur = 12 * it.p.scale;
        ctx.shadowColor = it.color;
        ctx.fillStyle = it.color;
        ctx.beginPath();
        ctx.arc(it.p.sx, it.p.sy, rad, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.globalAlpha = depthAlpha * 0.65;
        ctx.beginPath();
        ctx.arc(it.p.sx - rad * 0.28, it.p.sy - rad * 0.28, rad * 0.3, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    });
  }

  function isHomeVisible() {
    const home = document.getElementById("viewHome");
    return !!(home && home.classList.contains("active") && home.style.display !== "none" && !document.hidden);
  }

  function pauseHeroCanvas() {
    if (helixRafId !== null) {
      cancelAnimationFrame(helixRafId);
      helixRafId = null;
    }
  }

  function refreshHeroCanvasState() {
    const canvas = document.getElementById("sutraHeroCanvas");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    const svgFallback = document.getElementById("sutraHeroHelixSvg");
    if (svgFallback) svgFallback.style.opacity = REDUCED_MOTION ? "0.95" : "0.14";

    if (!helixBound) {
      helixBound = true;
      initHelixParticles();
      refreshHeroAccentColors();

      canvas.addEventListener("pointerdown", (ev) => {
        helixDragging = true;
        helixLastX = ev.clientX;
      });
      window.addEventListener("pointermove", (ev) => {
        if (helixDragging) {
          const dx = ev.clientX - helixLastX;
          helixLastX = ev.clientX;
          helixAngle += dx * 0.014;
          if (isHomeVisible()) draw3dHelixFrame(canvas, ctx);
        } else if (isHomeVisible()) {
          const r = canvas.getBoundingClientRect();
          const ny = (ev.clientY - r.top) / Math.max(1, r.height) - 0.5;
          const nx = (ev.clientX - r.left) / Math.max(1, r.width) - 0.5;
          helixTiltX = 0.22 + ny * 0.26;
          helixTiltY = nx * 0.16;
        }
      });
      window.addEventListener("pointerup", () => { helixDragging = false; });

      document.getElementById("heroHudToggleBtn")?.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const wrap = ev.currentTarget.closest(".studio-hero-hud-wrap");
        if (!wrap) return;
        const open = wrap.classList.toggle("is-open");
        ev.currentTarget.setAttribute("aria-expanded", open ? "true" : "false");
      });
      document.addEventListener("click", (ev) => {
        const wrap = document.querySelector(".studio-hero-hud-wrap.is-open");
        if (wrap && !wrap.contains(ev.target)) {
          wrap.classList.remove("is-open");
          document.getElementById("heroHudToggleBtn")?.setAttribute("aria-expanded", "false");
        }
      });
      document.getElementById("heroHelixPauseBtn")?.addEventListener("click", (ev) => {
        helixPaused = !helixPaused;
        ev.currentTarget.textContent = helixPaused ? "Play" : "Pause";
        ev.currentTarget.classList.toggle("active", helixPaused);
      });
      document.getElementById("heroHelixLabelsBtn")?.addEventListener("click", (ev) => {
        helixLabels = !helixLabels;
        ev.currentTarget.classList.toggle("active", helixLabels);
        if (isHomeVisible()) draw3dHelixFrame(canvas, ctx);
      });
      document.getElementById("heroHelixResetBtn")?.addEventListener("click", () => {
        helixTiltX = 0.22;
        helixTiltY = 0;
        helixAngle = 0;
        if (isHomeVisible()) draw3dHelixFrame(canvas, ctx);
      });
      document.querySelectorAll(".studio-hud-mode-btn").forEach((b) => {
        b.addEventListener("click", () => setHeroMode(b.getAttribute("data-hero-mode")));
      });

      document.addEventListener("visibilitychange", refreshHeroCanvasState);
      window.addEventListener("resize", () => {
        if (isHomeVisible()) draw3dHelixFrame(canvas, ctx);
      });
    }

    if (!isHomeVisible()) {
      pauseHeroCanvas();
      return;
    }

    draw3dHelixFrame(canvas, ctx);
    if (REDUCED_MOTION) {
      pauseHeroCanvas();
      return;
    }
    if (helixRafId !== null) return;
    function tick() {
      if (!isHomeVisible()) {
        pauseHeroCanvas();
        return;
      }
      if (!helixPaused && !helixDragging) helixAngle += 0.011;
      draw3dHelixFrame(canvas, ctx);
      helixRafId = requestAnimationFrame(tick);
    }
    tick();
  }

  /* ----------------------------------------------------------------------
   * Live Central Dogma Mini-Playground (#sutraLiveDogmaRibbon)
   * ---------------------------------------------------------------------- */
  const DOGMA_PRESETS = {
    insulin: "ATGGCCCTGTGGATGCGCCTCCTGCCCCTG",
    ambiguous: "ATGGCNTACTGAAAGTTCGAG",
    mutation: "ATGGCCCTGTGGATGTAGCTCCTGCCC",
  };

  function initLiveDogmaRibbon() {
    const mount = document.getElementById("sutraLiveDogmaRibbon");
    const input = document.getElementById("dogmaMiniInput");
    const out = document.getElementById("dogmaRibbonOutput");
    const detail = document.getElementById("dogmaCodonDetail");
    if (!mount || !input || !out) return;

    let selectedIdx = 0;

    function render() {
      const raw = String(input.value || "").toUpperCase().replace(/[^ATGCN]/g, "").slice(0, 45);
      if (input.value !== raw) input.value = raw;
      if (raw.length < 3) {
        out.innerHTML = '<div style="font-size:12px;color:var(--studio-text-subtle);">Enter at least 3 DNA bases (A, T, G, C, N) to preview transcription &amp; translation.</div>';
        if (detail) detail.innerHTML = "";
        return;
      }
      const rna = raw.replace(/T/g, "U");
      const codons = [];
      for (let i = 0; i + 3 <= raw.length; i += 3) {
        const dnaC = raw.slice(i, i + 3);
        const rnaC = rna.slice(i, i + 3);
        const aa = translateCodon(rnaC, "1");
        const meta = AA_META[aa] || AA_META.X;
        codons.push({ idx: codons.length, dnaC: dnaC, rnaC: rnaC, aa: aa, meta: meta, isStart: rnaC === "AUG", isStop: aa === "*", isAmb: rnaC.includes("N") });
      }
      if (selectedIdx >= codons.length) selectedIdx = 0;

      const dnaRow = codons
        .map((c) => {
          const letters = c.dnaC.split("").map((b) => '<span class="dogma-nt" style="background:' + getNtColorVar(b) + ';">' + escHtml(b) + "</span>").join("");
          return '<button type="button" class="dogma-codon-group' + (c.idx === selectedIdx ? " is-selected" : "") + '" data-dg-idx="' + c.idx + '" title="Select codon ' + escHtml(c.dnaC) + '">' + letters + "</button>";
        })
        .join("");

      const rnaRow = codons
        .map((c) => {
          const letters = c.rnaC.split("").map((b) => '<span class="dogma-nt" style="background:' + getNtColorVar(b) + ';">' + escHtml(b) + "</span>").join("");
          return '<button type="button" class="dogma-codon-group' + (c.idx === selectedIdx ? " is-selected" : "") + '" data-dg-idx="' + c.idx + '" title="Select mRNA codon ' + escHtml(c.rnaC) + '">' + letters + "</button>";
        })
        .join("");

      const aaRow = codons
        .map((c) => {
          const badge = c.isStart ? "START" : c.isStop ? "STOP" : c.isAmb ? "AMB" : c.meta.code3;
          return '<button type="button" class="dogma-aa-bead' + (c.idx === selectedIdx ? " is-selected" : "") + '" style="background:' + getAaColorVar(c.meta.cls) + ';" data-dg-idx="' + c.idx + '">' +
            "<span>" + escHtml(c.aa) + "</span><small>" + escHtml(badge) + "</small></button>";
        })
        .join("");

      out.innerHTML =
        '<div class="dogma-track"><span class="dogma-track-label">5\' DNA</span>' + dnaRow + "</div>" +
        '<div class="dogma-track"><span class="dogma-track-label">mRNA</span>' + rnaRow + "</div>" +
        '<div class="dogma-track"><span class="dogma-track-label">Protein</span>' + aaRow + "</div>" +
        renderDnaBarcode(raw, { maxBars: 45, height: 18 });

      // Live sequence-driven 3D Hero Helix color sync
      setHeroSequence(raw);

      out.querySelectorAll("[data-dg-idx]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectedIdx = Number(btn.getAttribute("data-dg-idx")) || 0;
          render();
        });
      });

      const cur = codons[selectedIdx];
      if (detail && cur) {
        const role = cur.isStart ? "Start Codon (Initiation)" : cur.isStop ? "Stop Codon (Termination)" : cur.isAmb ? "Degenerate / Ambiguous Codon" : "Sense Codon";
        detail.innerHTML =
          '<div><strong>Codon ' + (cur.idx + 1) + ":</strong> <code>" + escHtml(cur.dnaC) + "</code> &rarr; <code>" + escHtml(cur.rnaC) + "</code> &rarr; <strong>" + escHtml(cur.meta.name) + " (" + escHtml(cur.aa) + " / " + escHtml(cur.meta.code3) + ")</strong> &middot; " + escHtml(cur.meta.label) + " &middot; <em>" + escHtml(role) + "</em></div>" +
          '<button type="button" class="export-btn" id="dogmaInspectCodonBtn" style="font-size:12.5px;padding:3px 9px;">Open RNA Lab &rarr;</button>';
        document.getElementById("dogmaInspectCodonBtn")?.addEventListener("click", () => sendSequenceToRna(raw));
      }
    }

    function sendSequenceToRna(seq) {
      goView("rna");
      const rnaIn = document.getElementById("rnaDnaInput");
      if (rnaIn) {
        rnaIn.value = seq;
        document.getElementById("rnaRunBtn")?.click();
      }
    }

    input.addEventListener("input", render);
    document.querySelectorAll(".dogma-preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".dogma-preset-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const key = btn.getAttribute("data-dogma-preset");
        if (DOGMA_PRESETS[key]) {
          input.value = DOGMA_PRESETS[key];
          selectedIdx = key === "ambiguous" ? 1 : key === "mutation" ? 5 : 0;
          render();
        }
      });
    });
    document.getElementById("dogmaOpenFullBtn")?.addEventListener("click", () => {
      sendSequenceToRna(input.value || DOGMA_PRESETS.insulin);
    });
    document.getElementById("dogmaSyncHelixBtn")?.addEventListener("click", () => {
      setHeroSequence(input.value || DOGMA_PRESETS.insulin);
      document.getElementById("sutraHeroCanvas")?.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    // Clickable Base-Pair H-Bond Schematic cards (purine double ring vs pyrimidine single ring)
    const hbondNotes = {
      at: "A=T (Watson–Crick DNA): Purine Adenine (2 rings) pairs with Pyrimidine Thymine (1 ring) via 2 hydrogen bonds.",
      gc: "G≡C (Watson–Crick DNA): Purine Guanine (2 rings) pairs with Pyrimidine Cytosine (1 ring) via 3 hydrogen bonds — higher thermal stability (Tm).",
      au: "A=U (RNA / transcription): Purine Adenine pairs with Pyrimidine Uracil (lacks 5-methyl group) via 2 hydrogen bonds.",
    };
    const hbondNoteEl = document.getElementById("hbondDetailNote");
    document.querySelectorAll(".hbond-card").forEach((card) => {
      card.addEventListener("click", () => {
        document.querySelectorAll(".hbond-card").forEach((c) => c.classList.remove("is-active"));
        card.classList.add("is-active");
        const k = card.getAttribute("data-hbond-pair") || "at";
        if (hbondNoteEl) hbondNoteEl.textContent = hbondNotes[k] || hbondNotes.at;
      });
    });

    input.value = DOGMA_PRESETS.insulin;
    render();
  }

  /* ----------------------------------------------------------------------
   * Interactive "Scale of Life" Zoom Explorer (#sutraScaleExplorer)
   * 7 biological scale stops spanning 10 orders of magnitude (0.34 nm -> 1.7 m).
   * Conceptual educational vector schematics (not cryo-EM or MD renders).
   * ---------------------------------------------------------------------- */
  const SCALE_LAYERS = [
    {
      dim: "0.34 nm", barLabel: "0.34 nm rise", barW: "64px", short: "Nucleotide",
      title: "Single Nucleotide (Base + Sugar + Phosphate)",
      role: "Individual A, T/U, G, or C monomer stacked 0.34 nm apart along the sugar-phosphate backbone.",
      view: "analysis", cta: "Jump into Sequence Lab →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><circle cx="90" cy="82" r="20" fill="rgba(20,184,166,0.25)" stroke="#14b8a6" stroke-width="2.6"/><text x="90" y="87" text-anchor="middle" fill="#5eead4" font-size="13" font-weight="800">P</text><polygon points="150,60 176,78 166,108 134,108 124,78" fill="rgba(129,140,248,0.24)" stroke="#818cf8" stroke-width="2.4"/><text x="150" y="88" text-anchor="middle" fill="#c7d2fe" font-size="10" font-weight="800">5C</text><polygon points="204,64 234,54 256,72 256,96 234,112 204,100" fill="rgba(56,189,248,0.22)" stroke="#38bdf8" stroke-width="2.4"/><text x="230" y="87" text-anchor="middle" fill="#bae6fd" font-size="12" font-weight="800">G</text><line x1="110" y1="82" x2="124" y2="82" stroke="#cbd5e1" stroke-width="2.4"/><line x1="176" y1="82" x2="204" y2="82" stroke="#cbd5e1" stroke-width="2.4"/></svg>',
    },
    {
      dim: "2 nm", barLabel: "2 nm width", barW: "56px", short: "DNA Helix",
      title: "B-DNA Double Helix (Antiparallel Strands)",
      role: "Two complementary antiparallel strands twisted around a central axis with major/minor grooves (~3.4 nm/turn).",
      view: "rna", cta: "Jump into DNA / RNA Lab →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><path d="M52 54 C 98 20, 142 144, 188 82 C 226 30, 260 130, 286 78" stroke="#14b8a6" stroke-width="4.2" stroke-linecap="round"/><path d="M52 110 C 98 144, 142 20, 188 82 C 226 134, 260 34, 286 86" stroke="#818cf8" stroke-width="4.2" stroke-linecap="round"/><line x1="88" y1="54" x2="88" y2="112" stroke="#34d399" stroke-width="2.4"/><line x1="116" y1="68" x2="116" y2="96" stroke="#fbbf24" stroke-width="2.4"/><line x1="158" y1="62" x2="158" y2="104" stroke="#38bdf8" stroke-width="2.4"/><line x1="216" y1="58" x2="216" y2="108" stroke="#f472b6" stroke-width="2.4"/><line x1="246" y1="64" x2="246" y2="102" stroke="#34d399" stroke-width="2.4"/></svg>',
    },
    {
      dim: "5 nm", barLabel: "5 nm span", barW: "50px", short: "Protein",
      title: "Folded Protein Domain (e.g. Insulin 4INS)",
      role: "Polypeptide chains folded into α-helices, β-sheets, and disulfide-stabilized functional 3D assemblies.",
      view: "structure", cta: "Jump into Structure 3D →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><path d="M68 106 C 90 36, 128 36, 142 98 C 156 142, 198 128, 212 72 C 224 28, 254 58, 264 104" stroke="#38bdf8" stroke-width="6.5" stroke-linecap="round"/><path d="M98 70 C 122 124, 178 44, 232 96" stroke="#14b8a6" stroke-width="4" stroke-dasharray="5 4" stroke-linecap="round"/><circle cx="164" cy="84" r="9" fill="#fbbf24" fill-opacity="0.88"/><text x="164" y="88" text-anchor="middle" fill="#060a14" font-size="8" font-weight="900">Zn</text></svg>',
    },
    {
      dim: "25 nm", barLabel: "25 nm core", barW: "58px", short: "Ribosome",
      title: "Ribosome (Translation Nanomachine)",
      role: "Ribonucleoprotein complex (large + small subunits) decoding mRNA codons into growing polypeptide chains.",
      view: "codons", cta: "Jump into Codon Explorer →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><ellipse cx="160" cy="68" rx="64" ry="34" fill="rgba(129,140,248,0.28)" stroke="#818cf8" stroke-width="2.6"/><ellipse cx="160" cy="112" rx="48" ry="20" fill="rgba(20,184,166,0.28)" stroke="#14b8a6" stroke-width="2.4"/><path d="M56 96 H264" stroke="#fbbf24" stroke-width="2.8" stroke-dasharray="6 4"/><circle cx="160" cy="88" r="7" fill="#f472b6"/><circle cx="176" cy="40" r="5" fill="#34d399"/><circle cx="192" cy="30" r="5" fill="#38bdf8"/><path d="M160 88 C 166 64, 170 50, 192 30" stroke="#cbd5e1" stroke-width="2"/></svg>',
    },
    {
      dim: "1 µm", barLabel: "1 µm length", barW: "68px", short: "Mitochondrion",
      title: "Mitochondrion (ATP & Table 2 Genome)",
      role: "Double-membrane organelle running oxidative phosphorylation and carrying its own circular mtDNA.",
      view: "biology", cta: "Jump into Cell Explorer →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><ellipse cx="160" cy="82" rx="88" ry="44" fill="rgba(245,158,11,0.14)" stroke="#f59e0b" stroke-width="3"/><path d="M90 82 C 102 48, 120 116, 134 82 C 148 48, 166 116, 180 82 C 194 48, 212 116, 228 82" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/><circle cx="118" cy="64" r="6" fill="none" stroke="#14b8a6" stroke-width="2"/><circle cx="204" cy="98" r="5" fill="none" stroke="#38bdf8" stroke-width="2"/></svg>',
    },
    {
      dim: "20 µm", barLabel: "20 µm Ø", barW: "62px", short: "Cell",
      title: "Eukaryotic Cell (Compartmentalized System)",
      role: "Plasma membrane housing nucleus, mitochondria, ER, ribosomes, and coordinated metabolic pathways.",
      view: "biology", cta: "Jump into Cell Maps →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><circle cx="160" cy="82" r="58" fill="rgba(16,185,129,0.14)" stroke="#10b981" stroke-width="2.8"/><circle cx="146" cy="80" r="22" fill="rgba(99,102,241,0.28)" stroke="#818cf8" stroke-width="2.4"/><circle cx="146" cy="80" r="8" fill="#a5b4fc"/><ellipse cx="192" cy="98" rx="14" ry="7" transform="rotate(-24 192 98)" fill="rgba(245,158,11,0.45)" stroke="#fbbf24" stroke-width="1.6"/><circle cx="122" cy="112" r="5" fill="#14b8a6"/><circle cx="188" cy="54" r="4.5" fill="#38bdf8"/></svg>',
    },
    {
      dim: "1.7 m", barLabel: "1.7 m scale", barW: "72px", short: "Organism",
      title: "Whole Organism & Pathway Network",
      role: "Emergent physiology linking genomic variants, cell signaling, endocrine insulin control, and phenotypes.",
      view: "pathways", cta: "Jump into Pathways →",
      svg: '<svg viewBox="0 0 320 164" fill="none" aria-hidden="true"><circle cx="90" cy="82" r="14" fill="rgba(20,184,166,0.28)" stroke="#14b8a6" stroke-width="2.4"/><circle cx="160" cy="40" r="14" fill="rgba(129,140,248,0.28)" stroke="#818cf8" stroke-width="2.4"/><circle cx="160" cy="124" r="14" fill="rgba(245,158,11,0.26)" stroke="#fbbf24" stroke-width="2.4"/><circle cx="230" cy="82" r="14" fill="rgba(56,189,248,0.28)" stroke="#38bdf8" stroke-width="2.4"/><path d="M103 74 L147 48 M173 48 L217 74 M217 90 L173 116 M147 116 L103 90 M104 82 L216 82" stroke="#94a3b8" stroke-width="2" stroke-dasharray="4 3"/></svg>',
    },
  ];

  function initScaleExplorer() {
    const root = document.getElementById("sutraScaleExplorer");
    const slider = document.getElementById("scaleRangeInput");
    const viewport = document.getElementById("scaleViewport");
    const dimBadge = document.getElementById("scaleDimBadge");
    const barLine = document.getElementById("scaleBarLine");
    const barText = document.getElementById("scaleBarText");
    const titleEl = document.getElementById("scaleLayerTitle");
    const roleEl = document.getElementById("scaleLayerRole");
    const jumpBtn = document.getElementById("scaleJumpBtn");
    const stopsWrap = document.getElementById("scaleStopsWrap");
    if (!root || !slider || !viewport || !stopsWrap) return;

    let currentIdx = 1; // default: 2 nm DNA Helix

    stopsWrap.innerHTML = SCALE_LAYERS.map(
      (l, i) =>
        '<button type="button" class="scale-stop-btn" data-scale-idx="' + i + '">' +
          "<strong>" + escHtml(l.dim) + "</strong>" +
          escHtml(l.short) +
        "</button>"
    ).join("");

    function renderScale(idx) {
      currentIdx = Math.max(0, Math.min(SCALE_LAYERS.length - 1, Number(idx) || 0));
      const layer = SCALE_LAYERS[currentIdx];
      slider.value = String(currentIdx);
      viewport.innerHTML =
        layer.svg +
        '<span class="scale-dim-badge" id="scaleDimBadge">' + escHtml(layer.dim) + "</span>" +
        '<div class="scale-bar-gfx"><div class="scale-bar-line" id="scaleBarLine" style="width:' + escHtml(layer.barW) + ';"></div><span id="scaleBarText">' + escHtml(layer.barLabel) + "</span></div>";
      if (titleEl) titleEl.textContent = layer.title;
      if (roleEl) roleEl.textContent = layer.role;
      if (jumpBtn) jumpBtn.textContent = layer.cta;
      stopsWrap.querySelectorAll(".scale-stop-btn").forEach((b) => {
        b.classList.toggle("active", Number(b.getAttribute("data-scale-idx")) === currentIdx);
      });
    }

    slider.addEventListener("input", () => renderScale(slider.value));
    stopsWrap.querySelectorAll(".scale-stop-btn").forEach((b) => {
      b.addEventListener("click", () => renderScale(b.getAttribute("data-scale-idx")));
    });
    if (jumpBtn) {
      jumpBtn.addEventListener("click", () => goView(SCALE_LAYERS[currentIdx].view));
    }
    if (dimBadge || barLine || barText) { /* initial refs overwritten cleanly */ }
    renderScale(currentIdx);
  }

  /* ----------------------------------------------------------------------
   * Featured Bio-Specimens Deck (5 visual cards)
   * ---------------------------------------------------------------------- */
  function initFeaturedSpecimens() {
    document.querySelectorAll("[data-specimen-id]").forEach((card) => {
      card.addEventListener("click", () => {
        const sid = card.getAttribute("data-specimen-id");
        if (sid === "insulin") {
          goView("databases");
          const inp = document.getElementById("dbNcbiInput");
          if (inp) inp.value = "NM_000207.3";
          document.getElementById("dbNcbiFetchBtn")?.click();
        } else if (sid === "trna") {
          goView("structure");
          document.querySelector('.struct-live-pdb-btn[data-pdb="1EHZ"]')?.click();
        } else if (sid === "bdna") {
          goView("structure");
          document.querySelector('.struct-live-pdb-btn[data-pdb="1BNA"]')?.click();
        } else if (sid === "uvdamage") {
          goView("damage");
          document.querySelector('[data-damage-type="uv_cpd"]')?.click();
        } else if (sid === "fastq") {
          goView("reports");
          document.querySelector('#repSubNavBar [data-rep-sub="formats"]')?.click();
          window.setTimeout(() => {
            document.querySelector('.io-sample-btn[data-io-sample="fastq"]')?.click();
          }, 80);
        }
      });
    });
  }

  /* ----------------------------------------------------------------------
   * Interactive 3-Ring Radial Codon Wheel (Sunburst SVG GFX)
   * Pure offline SVG with NCBI Tables 1, 2, 11 selector & live readout.
   * ---------------------------------------------------------------------- */
  function arcPath(cx, cy, rIn, rOut, a0, a1) {
    const x1 = cx + rOut * Math.cos(a0);
    const y1 = cy + rOut * Math.sin(a0);
    const x2 = cx + rOut * Math.cos(a1);
    const y2 = cy + rOut * Math.sin(a1);
    const x3 = cx + rIn * Math.cos(a1);
    const y3 = cy + rIn * Math.sin(a1);
    const x4 = cx + rIn * Math.cos(a0);
    const y4 = cy + rIn * Math.sin(a0);
    const large = a1 - a0 > Math.PI ? 1 : 0;
    return [
      "M", x1.toFixed(2), y1.toFixed(2),
      "A", rOut, rOut, 0, large, 1, x2.toFixed(2), y2.toFixed(2),
      "L", x3.toFixed(2), y3.toFixed(2),
      "A", rIn, rIn, 0, large, 0, x4.toFixed(2), y4.toFixed(2),
      "Z",
    ].join(" ");
  }

  function initCodonWheel() {
    const mount = document.getElementById("sutraCodonWheelMount");
    const tableSel = document.getElementById("codonWheelTableSelect");
    const readout = document.getElementById("codonWheelReadout");
    if (!mount) return;

    const bases = ["A", "U", "G", "C"];
    let tableId = (tableSel && tableSel.value) || "1";
    let activeCodon = "AUG";

    function updateReadout(rnaC) {
      if (!readout) return;
      const dnaC = rnaC.replace(/U/g, "T");
      const aa = translateCodon(rnaC, tableId);
      const meta = AA_META[aa] || AA_META.X;
      const isStart = (TABLE_ALT_STARTS[tableId] || ["AUG"]).includes(rnaC);
      const isStop = aa === "*";
      const role = rnaC === "AUG" ? "Primary Start" : isStart ? "Alt. Start" : isStop ? "Stop" : "Sense";
      readout.innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
          '<div><strong style="font-size:14px;">' + escHtml(rnaC) + '</strong> <span style="color:var(--studio-text-subtle);">(DNA: ' + escHtml(dnaC) + ')</span> &rarr; <strong style="color:' + getAaColorVar(meta.cls) + ';">' + escHtml(meta.name) + " (" + escHtml(aa) + ")</strong></div>" +
          '<span class="prov-badge prov-curated">' + escHtml(role) + "</span>" +
        "</div>" +
        '<div style="margin-top:4px;font-size:12.5px;color:var(--studio-text-subtle);">Class: ' + escHtml(meta.label) + " &middot; Table " + escHtml(tableId) + " (NCBI standard mapping)</div>" +
        '<div style="display:flex;gap:6px;margin-top:7px;">' +
          '<button type="button" class="export-btn" id="wheelInspectBtn" style="font-size:12.5px;padding:3px 9px;">Inspect</button>' +
          '<button type="button" class="export-btn" id="wheelSendRnaBtn" style="font-size:12.5px;padding:3px 9px;">Send to RNA Lab</button>' +
        "</div>";
      document.getElementById("wheelInspectBtn")?.addEventListener("click", () => {
        if (typeof window.__sutraOpenInspector === "function") {
          window.__sutraOpenInspector({
            entity_type: "CODON",
            id: rnaC,
            title: rnaC + " -> " + meta.name + " (" + aa + ")",
            subtitle: "NCBI Translation Table " + tableId + " · " + meta.label,
            values: { "RNA Codon": rnaC, "DNA Codon": dnaC, "Amino Acid": meta.name + " (" + meta.code3 + ")", Class: meta.label, Role: role },
            evidence_type: "curated_reference",
          });
        }
      });
      document.getElementById("wheelSendRnaBtn")?.addEventListener("click", () => {
        goView("rna");
        const rnaIn = document.getElementById("rnaDnaInput");
        if (rnaIn) {
          rnaIn.value = "ATG" + dnaC + "TAA";
          document.getElementById("rnaRunBtn")?.click();
        }
      });
    }

    function renderWheel() {
      const cx = 160;
      const cy = 160;
      const parts = ['<svg class="codon-wheel-svg" viewBox="0 0 320 320" role="img" aria-label="Interactive 3-Ring Radial Codon Wheel">'];
      const qStep = (Math.PI * 2) / 4;
      const sStep = qStep / 4;
      const tStep = sStep / 4;

      bases.forEach((b1, i1) => {
        const a10 = -Math.PI / 2 + i1 * qStep;
        const a11 = a10 + qStep;
        const mid1 = (a10 + a11) * 0.5;
        parts.push('<path class="wheel-wedge" d="' + arcPath(cx, cy, 26, 62, a10, a11) + '" fill="' + getNtColorVar(b1) + '" opacity="0.88" data-wb1="' + b1 + '"><title>1st base: ' + b1 + "</title></path>");
        parts.push('<text x="' + (cx + 44 * Math.cos(mid1)).toFixed(1) + '" y="' + (cy + 44 * Math.sin(mid1) + 4).toFixed(1) + '" text-anchor="middle" font-size="13" font-weight="900" fill="#060a14" pointer-events="none">' + b1 + "</text>");

        bases.forEach((b2, i2) => {
          const a20 = a10 + i2 * sStep;
          const a21 = a20 + sStep;
          const mid2 = (a20 + a21) * 0.5;
          parts.push('<path class="wheel-wedge" d="' + arcPath(cx, cy, 63, 102, a20, a21) + '" fill="' + getNtColorVar(b2) + '" opacity="0.72"><title>Bases 1-2: ' + b1 + b2 + "</title></path>");
          parts.push('<text x="' + (cx + 83 * Math.cos(mid2)).toFixed(1) + '" y="' + (cy + 83 * Math.sin(mid2) + 3.5).toFixed(1) + '" text-anchor="middle" font-size="9.5" font-weight="800" fill="#060a14" pointer-events="none">' + b2 + "</text>");

          bases.forEach((b3, i3) => {
            const a30 = a20 + i3 * tStep;
            const a31 = a30 + tStep;
            const mid3 = (a30 + a31) * 0.5;
            const codon = b1 + b2 + b3;
            const aa = translateCodon(codon, tableId);
            const meta = AA_META[aa] || AA_META.X;
            const isSel = codon === activeCodon;
            parts.push('<path class="wheel-wedge' + (isSel ? " is-active" : "") + '" d="' + arcPath(cx, cy, 103, 148, a30, a31) + '" fill="' + getAaColorVar(meta.cls) + '" data-codon="' + codon + '"><title>' + codon + " -> " + meta.name + " (" + aa + ")</title></path>");
            parts.push('<text x="' + (cx + 126 * Math.cos(mid3)).toFixed(1) + '" y="' + (cy + 126 * Math.sin(mid3) + 3).toFixed(1) + '" text-anchor="middle" font-size="7.2" font-weight="900" fill="#060a14" pointer-events="none">' + aa + "</text>");
          });
        });
      });

      parts.push('<circle cx="160" cy="160" r="24" fill="var(--studio-surface)" stroke="var(--studio-border-strong)"/>');
      parts.push('<text x="160" y="158" text-anchor="middle" font-size="9" font-weight="800" fill="var(--studio-text-strong)">T' + escHtml(tableId) + "</text>");
      parts.push('<text x="160" y="168" text-anchor="middle" font-size="6.8" font-weight="700" fill="var(--studio-text-subtle)">5\'→3\'</text>');
      parts.push("</svg>");
      mount.innerHTML = parts.join("");

      mount.querySelectorAll("[data-codon]").forEach((w) => {
        const c = w.getAttribute("data-codon");
        w.addEventListener("mouseenter", () => updateReadout(c));
        w.addEventListener("click", () => {
          activeCodon = c;
          mount.querySelectorAll(".wheel-wedge.is-active").forEach((x) => x.classList.remove("is-active"));
          w.classList.add("is-active");
          updateReadout(c);
        });
      });
      updateReadout(activeCodon);
    }

    if (tableSel) {
      tableSel.addEventListener("change", () => {
        tableId = tableSel.value || "1";
        renderWheel();
      });
    }

    // Gently hydrate table metadata from backend if reachable (never blocks UI)
    fetch("/api/v1/codons", { cache: "force-cache" }).catch(() => {});
    renderWheel();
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
    if (/^[1-9][A-Za-z0-9]{3}$/.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbRcsbInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbRcsbFetchBtn")?.click();
      return;
    }
    if (/^[NX][MRGP]_\d+(\.\d+)?$/i.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbNcbiInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbNcbiFetchBtn")?.click();
      return;
    }
    if (/^[OPQ][0-9][A-Z0-9]{3}[0-9]$/i.test(q)) {
      goView("databases");
      const inp = document.getElementById("dbUniprotInput");
      if (inp) inp.value = q.toUpperCase();
      document.getElementById("dbUniprotFetchBtn")?.click();
      return;
    }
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
    if (compact.length >= 12 && /^[ACDEFGHIKLMNPQRSTVWY*]+$/.test(compact)) {
      goView("protein");
      const pIn = document.getElementById("protSeqInput");
      if (pIn) {
        pIn.value = compact;
        document.getElementById("protAnalyzeBtn")?.click();
      }
      return;
    }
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
    const seqVal = document.getElementById("homeKpiSeqVal");
    const seqSub = document.getElementById("homeKpiSeqSub");
    const detailTitle = document.getElementById("detailTitle");
    if (seqVal && detailTitle && detailTitle.textContent.trim()) {
      seqVal.textContent = detailTitle.textContent.trim().slice(0, 18);
      if (seqSub) seqSub.textContent = "Loaded in Analysis";
    }
    const pdbVal = document.getElementById("homeKpiPdbVal");
    const structTitle = document.getElementById("structInspectorTitle");
    const structMeta = document.getElementById("structSelectedResInfo");
    if (pdbVal) {
      const txt = (structTitle && structTitle.textContent) || "";
      const m = txt.match(/\b([1-9][A-Z0-9]{3})\b/);
      if (m) pdbVal.textContent = m[1];
      else if (structMeta && structMeta.textContent.trim()) pdbVal.textContent = "Active 3D";
    }
    updateContextPill();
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
      const fetchesVal = document.getElementById("homeKpiFetchesVal");
      if (wsVal) wsVal.textContent = pCount + " projects";
      if (wsSub) wsSub.textContent = "Local SQLite";
      if (fetchesVal) fetchesVal.textContent = hCount + " saved";
    } catch (_) {}
  }

  /* ----------------------------------------------------------------------
   * v1.8.0 Tabbed Home Showcase Controller (#sutraHomeShowcaseTabs)
   * ---------------------------------------------------------------------- */
  const SHOWCASE_STORAGE_KEY = "sutra_home_showcase_tab";
  const SHOWCASE_TAB_ORDER = ["specimens", "dogma", "scale", "tour"];

  function selectShowcaseTab(tabName, persist) {
    const valid = SHOWCASE_TAB_ORDER.includes(tabName) ? tabName : "specimens";
    const tabs = document.querySelectorAll("#sutraHomeShowcaseTabs .studio-showcase-tab");
    const panels = {
      specimens: document.getElementById("showcasePanelSpecimens"),
      dogma: document.getElementById("showcasePanelDogma"),
      scale: document.getElementById("showcasePanelScale"),
      tour: document.getElementById("showcasePanelTour"),
    };
    tabs.forEach((btn) => {
      const active = btn.getAttribute("data-showcase-tab") === valid;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.setAttribute("tabindex", active ? "0" : "-1");
    });
    Object.keys(panels).forEach((key) => {
      const el = panels[key];
      if (!el) return;
      const active = key === valid;
      el.hidden = !active;
      el.classList.toggle("is-active", active);
    });
    if (persist) {
      try { window.localStorage.setItem(SHOWCASE_STORAGE_KEY, valid); } catch (_) {}
    }
  }

  function initHomeShowcaseTabs() {
    const root = document.getElementById("sutraHomeShowcaseTabs");
    if (!root) return;
    const tabs = Array.from(root.querySelectorAll(".studio-showcase-tab"));
    tabs.forEach((btn, idx) => {
      btn.addEventListener("click", () => selectShowcaseTab(btn.getAttribute("data-showcase-tab"), true));
      btn.addEventListener("keydown", (ev) => {
        if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
          ev.preventDefault();
          const dir = ev.key === "ArrowRight" ? 1 : -1;
          const next = tabs[(idx + dir + tabs.length) % tabs.length];
          if (next) {
            selectShowcaseTab(next.getAttribute("data-showcase-tab"), true);
            next.focus();
          }
        }
      });
    });
    let saved = "specimens";
    try { saved = window.localStorage.getItem(SHOWCASE_STORAGE_KEY) || "specimens"; } catch (_) {}
    selectShowcaseTab(saved, false);
  }

  function initHomeEnhancements() {
    document.getElementById("homeHeroStartBtn")?.addEventListener("click", () => goView("analysis"));
    document.getElementById("homeHero3dBtn")?.addEventListener("click", () => goView("biology"));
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
   * Cursor-Tracking Spotlight Glow on Bento Cards (rAF throttled)
   * ---------------------------------------------------------------------- */
  function initSpotlightGlow() {
    if (REDUCED_MOTION) return;
    document.querySelectorAll(".home-action-card, .studio-starter-card, .studio-specimen-card").forEach((card) => {
      let raf = null;
      card.addEventListener("pointermove", (ev) => {
        if (raf) return;
        const cx = ev.clientX;
        const cy = ev.clientY;
        raf = requestAnimationFrame(() => {
          const r = card.getBoundingClientRect();
          card.style.setProperty("--mx", (cx - r.left).toFixed(1) + "px");
          card.style.setProperty("--my", (cy - r.top).toFixed(1) + "px");
          raf = null;
        });
      });
    });
  }

  /* ----------------------------------------------------------------------
   * 3D Observatory Frame Badge & Quick-Load Chips + Initial SVG Empty States
   * ---------------------------------------------------------------------- */
  function initWorkspacePolish() {
    const viewerBox = document.getElementById("structViewerBox");
    if (viewerBox) {
      if (!viewerBox.querySelector(".struct-viewer-badge")) {
        const badge = document.createElement("div");
        badge.className = "struct-viewer-badge";
        badge.innerHTML =
          '<span class="struct-viewer-badge-dot" aria-hidden="true"></span>' +
          "<span>Interactive WebGL &middot; Drag Rotate &middot; Scroll Zoom</span>";
        viewerBox.appendChild(badge);
      }
      if (!viewerBox.querySelector(".struct-viewer-quickchips")) {
        const bar = document.createElement("div");
        bar.className = "struct-viewer-quickchips";
        ["1BNA", "1EHZ", "4INS"].forEach((pdb) => {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "struct-quickchip-btn";
          b.textContent = pdb;
          b.setAttribute("title", "Quick-load PDB " + pdb);
          b.addEventListener("click", (ev) => {
            ev.stopPropagation();
            const target = document.querySelector('.struct-live-pdb-btn[data-pdb="' + pdb + '"]');
            if (target) target.click();
          });
          bar.appendChild(b);
        });
        viewerBox.appendChild(bar);
      }
    }

    const targets = [
      { id: "annotSvgWrap", type: "dna", title: "No Annotation Track Rendered", sub: "Load a sequence in Analysis or click Render / Refresh Track to inspect ORFs and restriction sites." },
      { id: "motifResults", type: "search", title: "Ready to Scan Motifs", sub: "Pick a preset chip or enter an IUPAC pattern to highlight motifs, CpG islands, and repeats." },
      { id: "omicsPcaSvgWrap", type: "chart", title: "PCA Scatter Plot", sub: "Load the synthetic demo matrix or upload CSV/TSV counts to explore principal components." },
      { id: "omicsVolcanoSvgWrap", type: "chart", title: "Volcano Plot", sub: "Exploratory Welch t-test fold-change vs. Benjamini-Hochberg adjusted p-value appears here." },
    ];
    targets.forEach((t) => {
      const el = document.getElementById(t.id);
      if (el && !el.innerHTML.trim()) el.appendChild(renderEmptyState(t.type, t.title, t.sub));
    });
  }

  /* ----------------------------------------------------------------------
   * Register Studio Controls & GFX Actions in Ctrl+K Quick Jump Palette
   * ---------------------------------------------------------------------- */
  function registerQuickJumpExtras() {
    window.__sutraExtraCmdItems = [
      {
        icon: "PRS", group: "Studio Controls & GFX", tag: "Mode",
        label: "Toggle Presentation Mode",
        subtitle: "Spotlight active view in clean widescreen stage (Shortcut: P)",
        keywords: "presentation mode fullscreen stage spotlight focus p",
        run: () => setPresentationMode(!document.body.classList.contains("sutra-presentation-mode")),
      },
      {
        icon: "WHL", group: "Studio Controls & GFX", tag: "GFX",
        label: "Open Interactive Codon Wheel",
        subtitle: "Jump to 3-ring radial sunburst genetic code wheel on Home",
        keywords: "codon wheel sunburst radial genetic code table 1 2 11",
        run: () => {
          goView("home");
          selectShowcaseTab("dogma", true);
          window.setTimeout(() => document.getElementById("sutraCodonWheelCard")?.scrollIntoView({ behavior: "smooth", block: "center" }), 120);
        },
      },
      {
        icon: "SCL", group: "Studio Controls & GFX", tag: "GFX",
        label: "Open Scale of Life Explorer",
        subtitle: "Zoom from 0.34 nm nucleotide to 1.7 m organism",
        keywords: "scale of life zoom explorer nanometer cell ribosome mitochondrion",
        run: () => {
          goView("home");
          selectShowcaseTab("scale", true);
          window.setTimeout(() => document.getElementById("sutraScaleExplorer")?.scrollIntoView({ behavior: "smooth", block: "center" }), 120);
        },
      },
      {
        icon: "DGM", group: "Studio Controls & GFX", tag: "GFX",
        label: "Open Live Dogma & H-Bond Lab",
        subtitle: "Interactive DNA -> mRNA -> Protein beads, DNA Barcode & H-Bond cards",
        keywords: "live dogma ribbon h-bond hbond dna barcode playground translate",
        run: () => {
          goView("home");
          selectShowcaseTab("dogma", true);
          window.setTimeout(() => document.getElementById("sutraLiveDogmaRibbon")?.scrollIntoView({ behavior: "smooth", block: "center" }), 120);
        },
      },
      {
        icon: "DGM", group: "Studio Controls & GFX", tag: "GFX",
        label: "Open Live Dogma Playground",
        subtitle: "Interactive DNA -> mRNA -> Amino Acid beads ribbon on Home",
        keywords: "live dogma ribbon playground dna rna protein translate",
        run: () => {
          goView("home");
          selectShowcaseTab("dogma", true);
          window.setTimeout(() => document.getElementById("sutraLiveDogmaRibbon")?.scrollIntoView({ behavior: "smooth", block: "center" }), 120);
        },
      },
      {
        icon: "ACC", group: "Studio Controls & GFX", tag: "Theme",
        label: "Switch Accent Theme",
        subtitle: "Cycle accent palette: Teal / Indigo / Emerald / Amber",
        keywords: "accent theme color palette teal indigo emerald amber",
        run: cycleAccent,
      },
      {
        icon: "DNS", group: "Studio Controls & GFX", tag: "UI",
        label: "Toggle Compact/Comfortable Density",
        subtitle: "Adjust card padding, row height, and section spacing",
        keywords: "density compact comfortable spacing layout",
        run: toggleDensity,
      },
      {
        icon: "NAV", group: "Studio Controls & GFX", tag: "UI",
        label: "Toggle Sidebar Rail",
        subtitle: "Expand or collapse left navigation rail (Shortcut: S)",
        keywords: "sidebar rail collapse expand navigation s",
        run: () => applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true),
      },
      {
        icon: "KBD", group: "Studio Controls & GFX", tag: "Help",
        label: "Show Keyboard Shortcuts (?)",
        subtitle: "View tactile keycap map for Ctrl+K, P, T, S, ?, Esc",
        keywords: "keyboard shortcuts hotkeys help modal ?",
        run: openShortcutsModal,
      },
    ];
  }

  /* Public API */
  window.SutraGFX = {
    escHtml: escHtml,
    renderEmptyState: renderEmptyState,
    renderRadialGauge: renderRadialGauge,
    renderBaseBar: renderBaseBar,
    renderDnaBarcode: renderDnaBarcode,
    animateNumber: animateNumber,
    setHeroSequence: setHeroSequence,
    setHeroMode: setHeroMode,
    refreshHeroCanvas: refreshHeroCanvasState,
    checkHealth: checkServerHealthOnce,
    setPresentationMode: setPresentationMode,
    setAccent: function (a) { applyAccent(a, true); },
    setDensity: function (d) { applyDensity(d, true); },
    selectShowcaseTab: selectShowcaseTab,
    openShortcuts: openShortcutsModal,
    toggleSidebar: function () {
      applySidebarCollapsed(!document.body.classList.contains("sidebar-collapsed"), true);
    },
    setMobileDrawerOpen: setMobileDrawerOpen,
  };

  function boot() {
    initTopProgressBar();
    registerQuickJumpExtras();
    initSplash();
    initStudioLookControls();
    initPresentationAndShortcuts();
    initSidebarShell();
    initHealthDot();
    initHomeEnhancements();
    initHomeShowcaseTabs();
    initFeaturedSpecimens();
    initScaleExplorer();
    initLiveDogmaRibbon();
    initCodonWheel();
    initSpotlightGlow();
    initWorkspacePolish();
    refreshHeroCanvasState();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
