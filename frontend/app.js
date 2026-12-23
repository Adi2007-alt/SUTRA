// SŪTRA - Biotechnology & Sequence Analysis Dashboard
// Client-side Application Controller

(function() {
  "use strict";

  // =========================================================================
  // 1. API URL Resolution & Connectivity
  // =========================================================================

  function getApiBase() {
    if (typeof window !== "undefined" && window.location) {
      const port = window.location.port;
      const protocol = window.location.protocol;
      const hostname = window.location.hostname || "127.0.0.1";
      // If served directly through FastAPI (e.g. port 8000), use relative paths
      if (port === "8000") return "";
      // If served through a local dev server (e.g. port 5500), connect to port 8000
      if (protocol === "http:" || protocol === "https:") {
        return `${protocol}//${hostname}:8000`;
      }
    }
    return "http://127.0.0.1:8000";
  }

  const API_URL = getApiBase();

  function escHtml(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function safeParseJson(response) {
    const text = await response.text();
    if (!text) return {};
    try {
      return JSON.parse(text);
    } catch (_) {
      return {
        detail: `Server returned non-JSON response (HTTP ${response.status} ${response.statusText || "Error"}).`,
      };
    }
  }

  // Session-level in-memory cache + in-flight promise deduplicator for static GETs
  const _apiMemCache = new Map();
  const _apiInflightGets = new Map();
  const _structExplainCache = new Map();
  let _structExplainAbort = null;
  let _univSearchAbort = null;
  let _histFetchAbort = null;
  let _libFetchAbort = null;
  let _kgSearchAbort = null;
  let _codonsBackendSynced = false;

  function formatApiError(err, targetUrl) {
    const raw = (err && (err.message || String(err))) || "Unknown error";
    const isNet =
      (err && err.name === "TypeError") ||
      /failed to fetch|networkerror|load failed|fetch failed|err_connection/i.test(raw);
    if (isNet) {
      const base = targetUrl || API_URL || window.location.origin;
      return `SŪTRA's local server is unreachable (${base}). Start it with ./scripts/start_sutra.sh or uvicorn api.main:app, then retry. (${raw})`;
    }
    return raw;
  }

  async function fetchJsonCached(url) {
    if (_apiMemCache.has(url)) {
      return _apiMemCache.get(url);
    }
    if (_apiInflightGets.has(url)) {
      return _apiInflightGets.get(url);
    }
    const promise = (async () => {
      let resp;
      try {
        resp = await fetch(url);
      } catch (netErr) {
        if (typeof window.__sutraShowOfflineBanner === "function") {
          window.__sutraShowOfflineBanner(`Cannot reach SŪTRA's local server (${API_URL || window.location.origin}). Run ./scripts/start_sutra.sh if it stopped, then retry.`);
        }
        const err = new Error(formatApiError(netErr, API_URL));
        err.isOffline = true;
        throw err;
      }
      if (typeof window.__sutraHideOfflineBanner === "function") {
        window.__sutraHideOfflineBanner();
      }
      if (!resp.ok) {
        const errData = await safeParseJson(resp);
        const err = new Error(errData.detail || `HTTP ${resp.status}`);
        err.status = resp.status;
        throw err;
      }
      const data = await safeParseJson(resp);
      _apiMemCache.set(url, data);
      return data;
    })().finally(() => {
      _apiInflightGets.delete(url);
    });
    _apiInflightGets.set(url, promise);
    return promise;
  }

  function debounce(fn, delayMs = 200) {
    let timer = null;
    return function (...args) {
      if (timer !== null) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fn.apply(this, args);
      }, delayMs);
    };
  }

  function setLoadingStatus(el, label) {
    if (!el) return;
    el.innerHTML = `<span class="sutra-inline-spinner" aria-hidden="true"></span>${escHtml(label)}`;
  }

  function showToast(message, chips = [], durationMs = 7500, isError = false) {
    const container = document.getElementById("sutraToastContainer");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = isError ? "sutra-toast is-error" : "sutra-toast";
    if (isError) toast.setAttribute("role", "alert");
    const row = document.createElement("div");
    row.style.cssText = "display:flex; justify-content:space-between; align-items:flex-start; gap:8px;";
    const msgEl = document.createElement("div");
    msgEl.style.flex = "1";
    msgEl.innerHTML = escHtml(String(message || ""));
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "sutra-toast-close";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => toast.remove());
    row.appendChild(msgEl);
    row.appendChild(closeBtn);
    toast.appendChild(row);

    if (Array.isArray(chips) && chips.length) {
      const chipRow = document.createElement("div");
      chipRow.className = "sutra-toast-chips";
      const lbl = document.createElement("span");
      lbl.style.cssText = "font-size:12px; color:var(--text-muted);";
      lbl.textContent = "Also open in:";
      chipRow.appendChild(lbl);
      chips.forEach((chip) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "sutra-toast-chip";
        b.textContent = chip.label;
        b.addEventListener("click", () => {
          if (typeof chip.onClick === "function") chip.onClick();
          toast.remove();
        });
        chipRow.appendChild(b);
      });
      toast.appendChild(chipRow);
    }
    container.appendChild(toast);
    while (container.children.length > 4) {
      container.firstElementChild.remove();
    }
    if (durationMs > 0) {
      setTimeout(() => {
        if (toast.parentNode) toast.remove();
      }, durationMs);
    }
  }

  // =========================================================================
  // 2. Global State Variables
  // =========================================================================

  let selectedFile = null;
  let lastResults = null;
  let currentSequenceDetail = null;
  let lastCompareResult = null;
  let lastAlignResult = null;
  let traceHistory = [];
  let stashedUniprotFeatures = { accession: null, features: [], sequence: "" };

  function updateStructUniProtBadge() {
    const badge = document.getElementById("structUniProtBadge");
    if (!badge) return;
    if (stashedUniprotFeatures.features && stashedUniprotFeatures.features.length) {
      badge.style.display = "inline-block";
      badge.textContent = `UniProt ${stashedUniprotFeatures.accession || ""} (${stashedUniprotFeatures.features.length} features)`;
      badge.title = "Matching UniProt curated features will automatically appear in the 3D Interactive Part Inspector.";
    } else {
      badge.style.display = "none";
    }
  }

  function exportReproducibleJson(analysisType, data, provenance, parameters, filenameBase) {
    const envelope = {
      sutra_version: "0.8.0",
      export_format_version: "1.0",
      generated_at: new Date().toISOString(),
      analysis_type: analysisType,
      parameters: parameters || {},
      provenance: provenance || { origin_tag: "computed-by-SUTRA" },
      data,
    };
    const safeBase = String(filenameBase || analysisType).replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 80) || "sutra_export";
    downloadBlob(
      new Blob([JSON.stringify(envelope, null, 2)], { type: "application/json" }),
      `${safeBase}.json`
    );
  }

  function recordTraceHistory(entry) {
    if (!entry) return;
    traceHistory.unshift({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      timestamp: new Date().toISOString(),
      label: entry.label || entry.view || "Step",
      view: entry.view || "analysis",
      provenance: entry.provenance || "computed",
      metric: entry.metric || "",
    });
    if (traceHistory.length > 50) traceHistory = traceHistory.slice(0, 50);
    renderTraceHistoryDrawer();
  }

  function renderTraceHistoryDrawer() {
    const toggleBtn = document.getElementById("traceHistoryToggleBtn");
    const listEl = document.getElementById("traceHistoryList");
    if (toggleBtn) toggleBtn.textContent = `History (${traceHistory.length})`;
    if (!listEl) return;
    if (!traceHistory.length) {
      listEl.textContent = "No session analyses recorded yet.";
      return;
    }
    listEl.innerHTML = "";
    traceHistory.forEach((item) => {
      const row = document.createElement("div");
      row.style.cssText = "display:flex; align-items:center; justify-content:space-between; gap:8px; padding:5px 6px; border-bottom:1px solid #e2e8f0;";
      const badgeCls = item.provenance === "database_retrieved"
        ? "prov-retrieved"
        : item.provenance === "parsed_from_file"
          ? "prov-parsed"
          : "prov-computed";
      const left = document.createElement("div");
      left.style.cssText = "display:flex; align-items:center; gap:6px; flex-wrap:wrap;";
      left.innerHTML = `<span class="prov-badge ${badgeCls}">${escHtml(item.provenance)}</span><strong>${escHtml(item.label)}</strong>` +
        (item.metric ? `<span style="color:var(--text-muted);">— ${escHtml(item.metric)}</span>` : "");
      const goBtn = document.createElement("button");
      goBtn.type = "button";
      goBtn.className = "export-btn";
      goBtn.style.cssText = "padding:3px 9px; font-size:12.5px;";
      goBtn.textContent = "Open";
      goBtn.addEventListener("click", () => switchView(item.view));
      row.appendChild(left);
      row.appendChild(goBtn);
      listEl.appendChild(row);
    });
  }

  // Codon Explorer State & Embedded Reference Dataset
  const EMBEDDED_CODON_DATA = {"codons": [{"dna_codon": "AAA", "rna_codon": "AAA", "amino_acid_code": "K", "amino_acid_name": "Lysine", "amino_acid_code3": "Lys", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAA", "AAG"], "degeneracy": 2}, {"dna_codon": "AAC", "rna_codon": "AAC", "amino_acid_code": "N", "amino_acid_name": "Asparagine", "amino_acid_code3": "Asn", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAT", "AAC"], "degeneracy": 2}, {"dna_codon": "AAG", "rna_codon": "AAG", "amino_acid_code": "K", "amino_acid_name": "Lysine", "amino_acid_code3": "Lys", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAA", "AAG"], "degeneracy": 2}, {"dna_codon": "AAT", "rna_codon": "AAU", "amino_acid_code": "N", "amino_acid_name": "Asparagine", "amino_acid_code3": "Asn", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAT", "AAC"], "degeneracy": 2}, {"dna_codon": "ACA", "rna_codon": "ACA", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACC", "rna_codon": "ACC", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACG", "rna_codon": "ACG", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACT", "rna_codon": "ACU", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "AGA", "rna_codon": "AGA", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "AGC", "rna_codon": "AGC", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "AGG", "rna_codon": "AGG", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "AGT", "rna_codon": "AGU", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "ATA", "rna_codon": "AUA", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "ATC", "rna_codon": "AUC", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "ATG", "rna_codon": "AUG", "amino_acid_code": "M", "amino_acid_name": "Methionine", "amino_acid_code3": "Met", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic (Thioether)", "is_start": true, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATG"], "degeneracy": 1}, {"dna_codon": "ATT", "rna_codon": "AUU", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "CAA", "rna_codon": "CAA", "amino_acid_code": "Q", "amino_acid_name": "Glutamine", "amino_acid_code3": "Gln", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAA", "CAG"], "degeneracy": 2}, {"dna_codon": "CAC", "rna_codon": "CAC", "amino_acid_code": "H", "amino_acid_name": "Histidine", "amino_acid_code3": "His", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Aromatic / Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAT", "CAC"], "degeneracy": 2}, {"dna_codon": "CAG", "rna_codon": "CAG", "amino_acid_code": "Q", "amino_acid_name": "Glutamine", "amino_acid_code3": "Gln", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAA", "CAG"], "degeneracy": 2}, {"dna_codon": "CAT", "rna_codon": "CAU", "amino_acid_code": "H", "amino_acid_name": "Histidine", "amino_acid_code3": "His", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Aromatic / Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAT", "CAC"], "degeneracy": 2}, {"dna_codon": "CCA", "rna_codon": "CCA", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCC", "rna_codon": "CCC", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCG", "rna_codon": "CCG", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCT", "rna_codon": "CCU", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CGA", "rna_codon": "CGA", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGC", "rna_codon": "CGC", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGG", "rna_codon": "CGG", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGT", "rna_codon": "CGU", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CTA", "rna_codon": "CUA", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTC", "rna_codon": "CUC", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTG", "rna_codon": "CUG", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTT", "rna_codon": "CUU", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "GAA", "rna_codon": "GAA", "amino_acid_code": "E", "amino_acid_name": "Glutamate", "amino_acid_code3": "Glu", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAA", "GAG"], "degeneracy": 2}, {"dna_codon": "GAC", "rna_codon": "GAC", "amino_acid_code": "D", "amino_acid_name": "Aspartate", "amino_acid_code3": "Asp", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAT", "GAC"], "degeneracy": 2}, {"dna_codon": "GAG", "rna_codon": "GAG", "amino_acid_code": "E", "amino_acid_name": "Glutamate", "amino_acid_code3": "Glu", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAA", "GAG"], "degeneracy": 2}, {"dna_codon": "GAT", "rna_codon": "GAU", "amino_acid_code": "D", "amino_acid_name": "Aspartate", "amino_acid_code3": "Asp", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAT", "GAC"], "degeneracy": 2}, {"dna_codon": "GCA", "rna_codon": "GCA", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCC", "rna_codon": "GCC", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCG", "rna_codon": "GCG", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCT", "rna_codon": "GCU", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GGA", "rna_codon": "GGA", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGC", "rna_codon": "GGC", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGG", "rna_codon": "GGG", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGT", "rna_codon": "GGU", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GTA", "rna_codon": "GUA", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTC", "rna_codon": "GUC", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTG", "rna_codon": "GUG", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTT", "rna_codon": "GUU", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "TAA", "rna_codon": "UAA", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Ochre", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}, {"dna_codon": "TAC", "rna_codon": "UAC", "amino_acid_code": "Y", "amino_acid_name": "Tyrosine", "amino_acid_code3": "Tyr", "chemical_group": "aromatic", "chemical_group_label": "Aromatic (Phenolic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TAT", "TAC"], "degeneracy": 2}, {"dna_codon": "TAG", "rna_codon": "UAG", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Amber", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}, {"dna_codon": "TAT", "rna_codon": "UAU", "amino_acid_code": "Y", "amino_acid_name": "Tyrosine", "amino_acid_code3": "Tyr", "chemical_group": "aromatic", "chemical_group_label": "Aromatic (Phenolic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TAT", "TAC"], "degeneracy": 2}, {"dna_codon": "TCA", "rna_codon": "UCA", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCC", "rna_codon": "UCC", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCG", "rna_codon": "UCG", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCT", "rna_codon": "UCU", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TGA", "rna_codon": "UGA", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Opal", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}, {"dna_codon": "TGC", "rna_codon": "UGC", "amino_acid_code": "C", "amino_acid_name": "Cysteine", "amino_acid_code3": "Cys", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged (Thiol)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGT", "TGC"], "degeneracy": 2}, {"dna_codon": "TGG", "rna_codon": "UGG", "amino_acid_code": "W", "amino_acid_name": "Tryptophan", "amino_acid_code3": "Trp", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGG"], "degeneracy": 1}, {"dna_codon": "TGT", "rna_codon": "UGU", "amino_acid_code": "C", "amino_acid_name": "Cysteine", "amino_acid_code3": "Cys", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged (Thiol)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGT", "TGC"], "degeneracy": 2}, {"dna_codon": "TTA", "rna_codon": "UUA", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "TTC", "rna_codon": "UUC", "amino_acid_code": "F", "amino_acid_name": "Phenylalanine", "amino_acid_code3": "Phe", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTT", "TTC"], "degeneracy": 2}, {"dna_codon": "TTG", "rna_codon": "UUG", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "TTT", "rna_codon": "UUU", "amino_acid_code": "F", "amino_acid_name": "Phenylalanine", "amino_acid_code3": "Phe", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTT", "TTC"], "degeneracy": 2}], "grid": [{"base_1": "T", "base_2": "T", "codons": [{"dna_codon": "TTT", "rna_codon": "UUU", "amino_acid_code": "F", "amino_acid_name": "Phenylalanine", "amino_acid_code3": "Phe", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTT", "TTC"], "degeneracy": 2}, {"dna_codon": "TTC", "rna_codon": "UUC", "amino_acid_code": "F", "amino_acid_name": "Phenylalanine", "amino_acid_code3": "Phe", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTT", "TTC"], "degeneracy": 2}, {"dna_codon": "TTA", "rna_codon": "UUA", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "TTG", "rna_codon": "UUG", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}]}, {"base_1": "T", "base_2": "C", "codons": [{"dna_codon": "TCT", "rna_codon": "UCU", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCC", "rna_codon": "UCC", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCA", "rna_codon": "UCA", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "TCG", "rna_codon": "UCG", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}]}, {"base_1": "T", "base_2": "A", "codons": [{"dna_codon": "TAT", "rna_codon": "UAU", "amino_acid_code": "Y", "amino_acid_name": "Tyrosine", "amino_acid_code3": "Tyr", "chemical_group": "aromatic", "chemical_group_label": "Aromatic (Phenolic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TAT", "TAC"], "degeneracy": 2}, {"dna_codon": "TAC", "rna_codon": "UAC", "amino_acid_code": "Y", "amino_acid_name": "Tyrosine", "amino_acid_code3": "Tyr", "chemical_group": "aromatic", "chemical_group_label": "Aromatic (Phenolic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TAT", "TAC"], "degeneracy": 2}, {"dna_codon": "TAA", "rna_codon": "UAA", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Ochre", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}, {"dna_codon": "TAG", "rna_codon": "UAG", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Amber", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}]}, {"base_1": "T", "base_2": "G", "codons": [{"dna_codon": "TGT", "rna_codon": "UGU", "amino_acid_code": "C", "amino_acid_name": "Cysteine", "amino_acid_code3": "Cys", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged (Thiol)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGT", "TGC"], "degeneracy": 2}, {"dna_codon": "TGC", "rna_codon": "UGC", "amino_acid_code": "C", "amino_acid_name": "Cysteine", "amino_acid_code3": "Cys", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged (Thiol)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGT", "TGC"], "degeneracy": 2}, {"dna_codon": "TGA", "rna_codon": "UGA", "amino_acid_code": "*", "amino_acid_name": "Stop", "amino_acid_code3": "Stop", "chemical_group": "stop", "chemical_group_label": "Termination Signal", "is_start": false, "is_stop": true, "stop_name": "Opal", "synonymous_codons": ["TAA", "TAG", "TGA"], "degeneracy": 3}, {"dna_codon": "TGG", "rna_codon": "UGG", "amino_acid_code": "W", "amino_acid_name": "Tryptophan", "amino_acid_code3": "Trp", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TGG"], "degeneracy": 1}]}, {"base_1": "C", "base_2": "T", "codons": [{"dna_codon": "CTT", "rna_codon": "CUU", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTC", "rna_codon": "CUC", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTA", "rna_codon": "CUA", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}, {"dna_codon": "CTG", "rna_codon": "CUG", "amino_acid_code": "L", "amino_acid_name": "Leucine", "amino_acid_code3": "Leu", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6}]}, {"base_1": "C", "base_2": "C", "codons": [{"dna_codon": "CCT", "rna_codon": "CCU", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCC", "rna_codon": "CCC", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCA", "rna_codon": "CCA", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}, {"dna_codon": "CCG", "rna_codon": "CCG", "amino_acid_code": "P", "amino_acid_name": "Proline", "amino_acid_code3": "Pro", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4}]}, {"base_1": "C", "base_2": "A", "codons": [{"dna_codon": "CAT", "rna_codon": "CAU", "amino_acid_code": "H", "amino_acid_name": "Histidine", "amino_acid_code3": "His", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Aromatic / Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAT", "CAC"], "degeneracy": 2}, {"dna_codon": "CAC", "rna_codon": "CAC", "amino_acid_code": "H", "amino_acid_name": "Histidine", "amino_acid_code3": "His", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Aromatic / Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAT", "CAC"], "degeneracy": 2}, {"dna_codon": "CAA", "rna_codon": "CAA", "amino_acid_code": "Q", "amino_acid_name": "Glutamine", "amino_acid_code3": "Gln", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAA", "CAG"], "degeneracy": 2}, {"dna_codon": "CAG", "rna_codon": "CAG", "amino_acid_code": "Q", "amino_acid_name": "Glutamine", "amino_acid_code3": "Gln", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CAA", "CAG"], "degeneracy": 2}]}, {"base_1": "C", "base_2": "G", "codons": [{"dna_codon": "CGT", "rna_codon": "CGU", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGC", "rna_codon": "CGC", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGA", "rna_codon": "CGA", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "CGG", "rna_codon": "CGG", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}]}, {"base_1": "A", "base_2": "T", "codons": [{"dna_codon": "ATT", "rna_codon": "AUU", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "ATC", "rna_codon": "AUC", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "ATA", "rna_codon": "AUA", "amino_acid_code": "I", "amino_acid_name": "Isoleucine", "amino_acid_code3": "Ile", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATT", "ATC", "ATA"], "degeneracy": 3}, {"dna_codon": "ATG", "rna_codon": "AUG", "amino_acid_code": "M", "amino_acid_name": "Methionine", "amino_acid_code3": "Met", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic (Thioether)", "is_start": true, "is_stop": false, "stop_name": null, "synonymous_codons": ["ATG"], "degeneracy": 1}]}, {"base_1": "A", "base_2": "C", "codons": [{"dna_codon": "ACT", "rna_codon": "ACU", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACC", "rna_codon": "ACC", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACA", "rna_codon": "ACA", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}, {"dna_codon": "ACG", "rna_codon": "ACG", "amino_acid_code": "T", "amino_acid_name": "Threonine", "amino_acid_code3": "Thr", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4}]}, {"base_1": "A", "base_2": "A", "codons": [{"dna_codon": "AAT", "rna_codon": "AAU", "amino_acid_code": "N", "amino_acid_name": "Asparagine", "amino_acid_code3": "Asn", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAT", "AAC"], "degeneracy": 2}, {"dna_codon": "AAC", "rna_codon": "AAC", "amino_acid_code": "N", "amino_acid_name": "Asparagine", "amino_acid_code3": "Asn", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAT", "AAC"], "degeneracy": 2}, {"dna_codon": "AAA", "rna_codon": "AAA", "amino_acid_code": "K", "amino_acid_name": "Lysine", "amino_acid_code3": "Lys", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAA", "AAG"], "degeneracy": 2}, {"dna_codon": "AAG", "rna_codon": "AAG", "amino_acid_code": "K", "amino_acid_name": "Lysine", "amino_acid_code3": "Lys", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["AAA", "AAG"], "degeneracy": 2}]}, {"base_1": "A", "base_2": "G", "codons": [{"dna_codon": "AGT", "rna_codon": "AGU", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "AGC", "rna_codon": "AGC", "amino_acid_code": "S", "amino_acid_name": "Serine", "amino_acid_code3": "Ser", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6}, {"dna_codon": "AGA", "rna_codon": "AGA", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}, {"dna_codon": "AGG", "rna_codon": "AGG", "amino_acid_code": "R", "amino_acid_name": "Arginine", "amino_acid_code3": "Arg", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6}]}, {"base_1": "G", "base_2": "T", "codons": [{"dna_codon": "GTT", "rna_codon": "GUU", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTC", "rna_codon": "GUC", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTA", "rna_codon": "GUA", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}, {"dna_codon": "GTG", "rna_codon": "GUG", "amino_acid_code": "V", "amino_acid_name": "Valine", "amino_acid_code3": "Val", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4}]}, {"base_1": "G", "base_2": "C", "codons": [{"dna_codon": "GCT", "rna_codon": "GCU", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCC", "rna_codon": "GCC", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCA", "rna_codon": "GCA", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}, {"dna_codon": "GCG", "rna_codon": "GCG", "amino_acid_code": "A", "amino_acid_name": "Alanine", "amino_acid_code3": "Ala", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4}]}, {"base_1": "G", "base_2": "A", "codons": [{"dna_codon": "GAT", "rna_codon": "GAU", "amino_acid_code": "D", "amino_acid_name": "Aspartate", "amino_acid_code3": "Asp", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAT", "GAC"], "degeneracy": 2}, {"dna_codon": "GAC", "rna_codon": "GAC", "amino_acid_code": "D", "amino_acid_name": "Aspartate", "amino_acid_code3": "Asp", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAT", "GAC"], "degeneracy": 2}, {"dna_codon": "GAA", "rna_codon": "GAA", "amino_acid_code": "E", "amino_acid_name": "Glutamate", "amino_acid_code3": "Glu", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAA", "GAG"], "degeneracy": 2}, {"dna_codon": "GAG", "rna_codon": "GAG", "amino_acid_code": "E", "amino_acid_name": "Glutamate", "amino_acid_code3": "Glu", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GAA", "GAG"], "degeneracy": 2}]}, {"base_1": "G", "base_2": "G", "codons": [{"dna_codon": "GGT", "rna_codon": "GGU", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGC", "rna_codon": "GGC", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGA", "rna_codon": "GGA", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}, {"dna_codon": "GGG", "rna_codon": "GGG", "amino_acid_code": "G", "amino_acid_name": "Glycine", "amino_acid_code3": "Gly", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "is_start": false, "is_stop": false, "stop_name": null, "synonymous_codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4}]}], "amino_acids": [{"code_1": "A", "code_3": "Ala", "name": "Alanine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "molecular_weight": 89.09, "hydropathy": 1.8, "codons": ["GCT", "GCC", "GCA", "GCG"], "degeneracy": 4, "notes": "Hydrophobic methyl side chain; common in alpha helices."}, {"code_1": "R", "code_3": "Arg", "name": "Arginine", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "molecular_weight": 174.2, "hydropathy": -4.5, "codons": ["CGT", "CGC", "CGA", "CGG", "AGA", "AGG"], "degeneracy": 6, "notes": "Positively charged guanidinium group; highly hydrophilic."}, {"code_1": "N", "code_3": "Asn", "name": "Asparagine", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "molecular_weight": 132.12, "hydropathy": -3.5, "codons": ["AAT", "AAC"], "degeneracy": 2, "notes": "Amide derivative of aspartate; key site for N-linked glycosylation."}, {"code_1": "D", "code_3": "Asp", "name": "Aspartate", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "molecular_weight": 133.1, "hydropathy": -3.5, "codons": ["GAT", "GAC"], "degeneracy": 2, "notes": "Carboxylate side chain; negatively charged at physiological pH."}, {"code_1": "C", "code_3": "Cys", "name": "Cysteine", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged (Thiol)", "molecular_weight": 121.16, "hydropathy": 2.5, "codons": ["TGT", "TGC"], "degeneracy": 2, "notes": "Reactive thiol group (-SH); forms covalent disulfide bridges (cystine)."}, {"code_1": "E", "code_3": "Glu", "name": "Glutamate", "chemical_group": "acidic", "chemical_group_label": "Negatively Charged (Acidic)", "molecular_weight": 147.13, "hydropathy": -3.5, "codons": ["GAA", "GAG"], "degeneracy": 2, "notes": "Carboxylate side chain with extra methylene; major excitatory neurotransmitter precursor."}, {"code_1": "Q", "code_3": "Gln", "name": "Glutamine", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "molecular_weight": 146.15, "hydropathy": -3.5, "codons": ["CAA", "CAG"], "degeneracy": 2, "notes": "Amide derivative of glutamate; primary vehicle for ammonia transport in blood."}, {"code_1": "G", "code_3": "Gly", "name": "Glycine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Small / Flexible (Achiral)", "molecular_weight": 75.07, "hydropathy": -0.4, "codons": ["GGT", "GGC", "GGA", "GGG"], "degeneracy": 4, "notes": "Smallest amino acid (hydrogen atom side chain); confers exceptional conformational flexibility."}, {"code_1": "H", "code_3": "His", "name": "Histidine", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Aromatic / Basic)", "molecular_weight": 155.16, "hydropathy": -3.2, "codons": ["CAT", "CAC"], "degeneracy": 2, "notes": "Imidazole side chain (pKa ~6.0); acts as critical general acid/base catalyst in enzyme active sites."}, {"code_1": "I", "code_3": "Ile", "name": "Isoleucine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "molecular_weight": 131.17, "hydropathy": 4.5, "codons": ["ATT", "ATC", "ATA"], "degeneracy": 3, "notes": "Branched aliphatic side chain; two chiral centers; strongly hydrophobic."}, {"code_1": "L", "code_3": "Leu", "name": "Leucine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "molecular_weight": 131.17, "hydropathy": 3.8, "codons": ["TTA", "TTG", "CTT", "CTC", "CTA", "CTG"], "degeneracy": 6, "notes": "Branched hydrocarbon chain; most abundant amino acid in proteins; essential for leucine zippers."}, {"code_1": "K", "code_3": "Lys", "name": "Lysine", "chemical_group": "basic", "chemical_group_label": "Positively Charged (Basic)", "molecular_weight": 146.19, "hydropathy": -3.9, "codons": ["AAA", "AAG"], "degeneracy": 2, "notes": "Flexible aliphatic chain terminating in protonated epsilon-amino group; target of ubiquitination."}, {"code_1": "M", "code_3": "Met", "name": "Methionine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic (Thioether)", "molecular_weight": 149.21, "hydropathy": 1.9, "codons": ["ATG"], "degeneracy": 1, "notes": "Non-polar thioether side chain; encoded by universal initiation/start codon (ATG)."}, {"code_1": "F", "code_3": "Phe", "name": "Phenylalanine", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "molecular_weight": 165.19, "hydropathy": 2.8, "codons": ["TTT", "TTC"], "degeneracy": 2, "notes": "Bulky hydrophobic benzyl side chain; strongly absorbs UV light at 260 nm."}, {"code_1": "P", "code_3": "Pro", "name": "Proline", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Conformationally Rigid (Imino)", "molecular_weight": 115.13, "hydropathy": -1.6, "codons": ["CCT", "CCC", "CCA", "CCG"], "degeneracy": 4, "notes": "Secondary cyclic amine (imino acid); introduces kinks and terminates alpha helices."}, {"code_1": "S", "code_3": "Ser", "name": "Serine", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "molecular_weight": 105.09, "hydropathy": -0.8, "codons": ["TCT", "TCC", "TCA", "TCG", "AGT", "AGC"], "degeneracy": 6, "notes": "Hydroxyl side chain; nucleophile in serine proteases; frequent phosphorylation target."}, {"code_1": "T", "code_3": "Thr", "name": "Threonine", "chemical_group": "polar_uncharged", "chemical_group_label": "Polar Uncharged", "molecular_weight": 119.12, "hydropathy": -0.7, "codons": ["ACT", "ACC", "ACA", "ACG"], "degeneracy": 4, "notes": "Secondary alcohol with two chiral centers; common phosphorylation and O-glycosylation site."}, {"code_1": "W", "code_3": "Trp", "name": "Tryptophan", "chemical_group": "aromatic", "chemical_group_label": "Aromatic", "molecular_weight": 204.23, "hydropathy": -0.9, "codons": ["TGG"], "degeneracy": 1, "notes": "Largest amino acid; indole ring; major contributor to protein fluorescence at 280 nm."}, {"code_1": "Y", "code_3": "Tyr", "name": "Tyrosine", "chemical_group": "aromatic", "chemical_group_label": "Aromatic (Phenolic)", "molecular_weight": 181.19, "hydropathy": -1.3, "codons": ["TAT", "TAC"], "degeneracy": 2, "notes": "Phenolic hydroxyl group; precursor of catecholamines; key target of tyrosine receptor kinases."}, {"code_1": "V", "code_3": "Val", "name": "Valine", "chemical_group": "nonpolar_aliphatic", "chemical_group_label": "Non-polar Aliphatic", "molecular_weight": 117.15, "hydropathy": 4.2, "codons": ["GTT", "GTC", "GTA", "GTG"], "degeneracy": 4, "notes": "Branched-chain hydrophobic residue; crucial component of hydrophobic protein cores."}]};

  let allCodonsData = EMBEDDED_CODON_DATA.codons || [];
  let geneticGridData = EMBEDDED_CODON_DATA.grid || [];
  let allAminoAcidsData = EMBEDDED_CODON_DATA.amino_acids || [];

  let currentNotation = "DNA"; // "DNA" | "RNA"
  let currentCodonFilter = "all";
  let codonSearchTerm = "";
  let selectedCodonKey = "ATG";

  // Comparison State
  let currentCompareMode = "two-files"; // "two-files" | "multi-fasta"
  let compareFileA = null;
  let compareFileB = null;
  let parsedSeqA = null;
  let parsedSeqB = null;
  let compareMultiFile = null;
  let multiParsedSeqs = [];
  let isComparing = false;

  // =========================================================================
  // 3. Top-Level Navigation & URL Hash Management
  // =========================================================================

  const navHomeBtn = document.getElementById("navHomeBtn");
  const navAnalysisBtn = document.getElementById("navAnalysisBtn");
  const navBiologyBtn = document.getElementById("navBiologyBtn");
  const navCompareBtn = document.getElementById("navCompareBtn");
  const navCodonBtn = document.getElementById("navCodonBtn");
  const navRnaBtn = document.getElementById("navRnaBtn");
  const navMutationBtn = document.getElementById("navMutationBtn");
  const navDamageBtn = document.getElementById("navDamageBtn");
  const navProteinBtn = document.getElementById("navProteinBtn");
  const navStructureBtn = document.getElementById("navStructureBtn");
  const navPathwaysBtn = document.getElementById("navPathwaysBtn");
  const navReportsBtn = document.getElementById("navReportsBtn");
  const navProjectsBtn = document.getElementById("navProjectsBtn");
  const navDatabasesBtn = document.getElementById("navDatabasesBtn");
  const navHistoryBtn = document.getElementById("navHistoryBtn");
  const navLibraryBtn = document.getElementById("navLibraryBtn");

  const viewHome = document.getElementById("viewHome");
  const viewAnalysis = document.getElementById("viewAnalysis");
  const viewBiology = document.getElementById("viewBiology");
  const viewCompare = document.getElementById("viewCompare");
  const viewCodons = document.getElementById("viewCodons");
  const viewRna = document.getElementById("viewRna");
  const viewMutation = document.getElementById("viewMutation");
  const viewDamage = document.getElementById("viewDamage");
  const viewProtein = document.getElementById("viewProtein");
  const viewStructure = document.getElementById("viewStructure");
  const viewPathways = document.getElementById("viewPathways");
  const viewReports = document.getElementById("viewReports");
  const viewProjects = document.getElementById("viewProjects");
  const viewDatabases = document.getElementById("viewDatabases");
  const viewHistory = document.getElementById("viewHistory");
  const viewLibrary = document.getElementById("viewLibrary");

  const navItems = [
    { name: "home", btn: navHomeBtn, panel: viewHome },
    { name: "analysis", btn: navAnalysisBtn, panel: viewAnalysis },
    { name: "biology", btn: navBiologyBtn, panel: viewBiology },
    { name: "compare", btn: navCompareBtn, panel: viewCompare },
    { name: "codons", btn: navCodonBtn, panel: viewCodons },
    { name: "rna", btn: navRnaBtn, panel: viewRna },
    { name: "mutation", btn: navMutationBtn, panel: viewMutation },
    { name: "damage", btn: navDamageBtn, panel: viewDamage },
    { name: "protein", btn: navProteinBtn, panel: viewProtein },
    { name: "structure", btn: navStructureBtn, panel: viewStructure },
    { name: "pathways", btn: navPathwaysBtn, panel: viewPathways },
    { name: "reports", btn: navReportsBtn, panel: viewReports },
    { name: "projects", btn: navProjectsBtn, panel: viewProjects },
    { name: "databases", btn: navDatabasesBtn, panel: viewDatabases },
    { name: "history", btn: navHistoryBtn, panel: viewHistory },
    { name: "library", btn: navLibraryBtn, panel: viewLibrary },
  ];

  function switchView(viewName, updateHash = true) {
    const target = navItems.find((item) => item.name === viewName) || navItems[0];

    navItems.forEach((item) => {
      const isCurrent = item.name === target.name;
      if (item.btn) {
        item.btn.classList.toggle("active", isCurrent);
        item.btn.setAttribute("aria-selected", isCurrent ? "true" : "false");
        item.btn.setAttribute("tabindex", isCurrent ? "0" : "-1");
      }
      if (item.panel) {
        item.panel.classList.toggle("active", isCurrent);
        item.panel.style.display = isCurrent ? "block" : "none";
      }
    });

    if (updateHash && window.location.hash !== "#" + target.name) {
      try {
        window.history.replaceState(null, "", "#" + target.name);
      } catch (e) {
        window.location.hash = target.name;
      }
    }

    if (target.name === "analysis") {
      if (currentSequenceDetail) {
        const activeSubTab = document.querySelector(".tabs .tab-btn.active");
        if (activeSubTab && activeSubTab.dataset.tab === "composition") {
          drawCompositionChart(currentSequenceDetail.base_counts);
        }
      }
    } else if (target.name === "codons") {
      ensureCodonExplorerReady();
    } else if (target.name === "biology") {
      if (typeof window.__sutraEnsureBiologyLoaded === "function") window.__sutraEnsureBiologyLoaded();
    } else if (target.name === "pathways") {
      if (typeof window.__sutraEnsurePathwaysLoaded === "function") window.__sutraEnsurePathwaysLoaded();
    } else if (target.name === "compare") {
      if (typeof window.__sutraRefreshUcLibrary === "function") window.__sutraRefreshUcLibrary();
    } else if (target.name === "databases") {
      refreshDbCacheStats();
      ensureProvidersLoaded();
    } else if (target.name === "history") {
      ensureProvidersLoaded();
      loadFetchHistory();
    } else if (target.name === "library") {
      loadDataLibrary();
    }
  }

  // Attach Top Navigation Click and Keyboard Handlers
  navItems.forEach((item, index) => {
    if (!item.btn) return;

    item.btn.addEventListener("click", () => {
      switchView(item.name);
    });

    item.btn.addEventListener("keydown", (e) => {
      let nextIndex = null;
      if (e.key === "ArrowRight") {
        nextIndex = (index + 1) % navItems.length;
      } else if (e.key === "ArrowLeft") {
        nextIndex = (index - 1 + navItems.length) % navItems.length;
      } else if (e.key === "Home") {
        nextIndex = 0;
      } else if (e.key === "End") {
        nextIndex = navItems.length - 1;
      }

      if (nextIndex !== null) {
        e.preventDefault();
        const nextItem = navItems[nextIndex];
        if (nextItem.btn) {
          nextItem.btn.focus();
          switchView(nextItem.name);
        }
      }
    });
  });

  window.addEventListener("hashchange", () => {
    const hash = (window.location.hash || "").replace("#", "");
    if (["home", "compare", "codons", "analysis", "biology", "rna", "mutation", "damage", "protein", "structure", "pathways", "reports", "projects", "databases", "history", "library"].includes(hash)) {
      switchView(hash, false);
    }
  });

  // =========================================================================
  // 4. Sequence Analysis: File Upload & Overview Table
  // =========================================================================

  const dropZone = document.getElementById("dropZone");
  const fileInput = document.getElementById("fileInput");
  const analyzeBtn = document.getElementById("analyzeBtn");
  const statusDiv = document.getElementById("status");
  const errorDiv = document.getElementById("error");
  const warningsDiv = document.getElementById("warnings");

  const overviewCard = document.getElementById("overviewCard");
  const overviewTable = document.getElementById("overviewTable");
  const chartCard = document.getElementById("chartCard");
  const detailCard = document.getElementById("detailCard");

  function setSelectedFile(file) {
    selectedFile = file;
    if (analyzeBtn) analyzeBtn.disabled = !file;
    if (statusDiv) statusDiv.textContent = file ? `Selected: ${file.name}` : "";
    if (errorDiv) errorDiv.textContent = "";
  }

  if (fileInput) {
    fileInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) {
        setSelectedFile(e.target.files[0]);
      }
    });
  }

  if (dropZone) {
    dropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropZone.classList.add("dragover");
    });
    dropZone.addEventListener("dragleave", () => {
      dropZone.classList.remove("dragover");
    });
    dropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropZone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files.length > 0) {
        setSelectedFile(e.dataTransfer.files[0]);
      }
    });
  }

  if (analyzeBtn) {
    analyzeBtn.addEventListener("click", async () => {
      if (!selectedFile) return;

      if (errorDiv) errorDiv.textContent = "";
      if (warningsDiv) warningsDiv.textContent = "";
      if (overviewCard) overviewCard.style.display = "none";
      if (chartCard) chartCard.style.display = "none";
      if (detailCard) detailCard.style.display = "none";
      if (statusDiv) statusDiv.textContent = "Analyzing sequence data...";
      analyzeBtn.disabled = true;

      const formData = new FormData();
      formData.append("file", selectedFile);

      try {
        const response = await fetch(`${API_URL}/api/v1/analyze`, { method: "POST", body: formData });
        const data = await safeParseJson(response);

        if (!response.ok) {
          if (errorDiv) errorDiv.textContent = `Error: ${data.detail || "Unknown error during analysis."}`;
          if (statusDiv) statusDiv.textContent = "";
          return;
        }

        if (statusDiv) statusDiv.textContent = `Analysis complete: ${data.sequence_count} sequence(s) processed.`;
        if (data.validation_warnings && data.validation_warnings.length > 0 && warningsDiv) {
          warningsDiv.textContent = "Warnings: " + data.validation_warnings.join(" | ");
        }

        lastResults = data.results;
        renderOverviewTable(data.results);
        drawGcChart(data.results);
        if (overviewCard) overviewCard.style.display = "block";
        if (chartCard) chartCard.style.display = "block";

        if (data.results && data.results.length > 0) {
          loadSequenceDetail(data.results[0].sequence_id);
        }
      } catch (err) {
        if (errorDiv) {
          errorDiv.textContent = `SŪTRA backend unreachable at ${API_URL}. Ensure the FastAPI server is running (uvicorn api.main:app). (${err.message})`;
        }
        if (statusDiv) statusDiv.textContent = "";
      } finally {
        analyzeBtn.disabled = false;
      }
    });
  }

  function renderOverviewTable(results) {
    if (!overviewTable) return;
    if (!results || results.length === 0) {
      overviewTable.innerHTML = "<tr><td>No sequence analysis results available.</td></tr>";
      return;
    }

    const columns = Object.keys(results[0]);
    let html = "<thead><tr>";
    for (const col of columns) html += `<th scope=\"col\">${escHtml(col)}</th>`;
    html += "</tr></thead><tbody>";

    for (const row of results) {
      const safeId = escHtml(row.sequence_id);
      html += `<tr class=\"clickable-row\" data-seq-id=\"${safeId}\" tabindex=\"0\" role=\"button\" aria-label=\"View analysis for ${safeId}\">`;
      for (const col of columns) html += `<td>${escHtml(row[col])}</td>`;
      html += "</tr>";
    }
    html += "</tbody>";
    overviewTable.innerHTML = html;

    overviewTable.querySelectorAll("tr.clickable-row").forEach((row) => {
      const seqId = row.dataset.seqId;
      const activate = () => {
        overviewTable.querySelectorAll("tr").forEach((r) => r.classList.remove("selected-row"));
        row.classList.add("selected-row");
        loadSequenceDetail(seqId);
      };

      row.addEventListener("click", activate);
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          activate();
        }
      });
    });
  }

  function drawGcChart(results) {
    const canvas = document.getElementById("gcChart");
    if (!canvas || !results || results.length === 0) return;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const padding = 50;
    const chartWidth = canvas.width - padding * 2;
    const chartHeight = canvas.height - padding * 2;
    const barWidth = (chartWidth / results.length) * 0.5;
    const gap = (chartWidth / results.length) * 0.5;

    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padding, padding);
    ctx.lineTo(padding, padding + chartHeight);
    ctx.lineTo(padding + chartWidth, padding + chartHeight);
    ctx.stroke();

    ctx.fillStyle = "#64748b";
    ctx.font = "11px Arial, sans-serif";
    ctx.textAlign = "right";
    for (let pct = 0; pct <= 100; pct += 25) {
      const y = padding + chartHeight - (pct / 100) * chartHeight;
      ctx.fillText(pct + "%", padding - 8, y + 4);
      ctx.strokeStyle = "#f1f5f9";
      ctx.beginPath();
      ctx.moveTo(padding, y);
      ctx.lineTo(padding + chartWidth, y);
      ctx.stroke();
    }

    results.forEach((row, i) => {
      const barHeight = (row.gc_percent / 100) * chartHeight;
      const x = padding + i * (barWidth + gap) + gap / 2;
      const y = padding + chartHeight - barHeight;
      ctx.fillStyle = "#2980b9";
      ctx.fillRect(x, y, barWidth, barHeight);
      ctx.fillStyle = "#1a2634";
      ctx.textAlign = "center";
      ctx.font = "11px Arial, sans-serif";
      ctx.fillText(row.sequence_id, x + barWidth / 2, padding + chartHeight + 16);
      ctx.fillText(row.gc_percent + "%", x + barWidth / 2, y - 6);
    });
  }

  // =========================================================================
  // 5. Sequence Detail, Sub-Tabs & Biological Visualizations
  // =========================================================================

  async function loadSequenceDetail(sequenceId) {
    if (!detailCard) return;
    detailCard.style.display = "block";
    const detailTitle = document.getElementById("detailTitle");
    const detailDesc = document.getElementById("detailDescription");

    if (detailTitle) detailTitle.textContent = "Loading " + sequenceId + "...";
    if (detailDesc) detailDesc.textContent = "";

    const formData = new FormData();
    if (selectedFile) {
      formData.append("file", selectedFile);
    }
    formData.append("sequence_id", sequenceId);

    try {
      const response = await fetch(`${API_URL}/api/v1/analyze/detail`, { method: "POST", body: formData });
      const data = await safeParseJson(response);

      if (!response.ok) {
        if (detailTitle) detailTitle.textContent = "Error";
        if (detailDesc) detailDesc.textContent = data.detail || "Could not retrieve sequence detail.";
        return;
      }

      renderSequenceDetail(data);
    } catch (err) {
      if (detailTitle) detailTitle.textContent = "Request Failed";
      if (detailDesc) detailDesc.textContent = `Backend connection error: ${err.message}`;
    }
  }

  function renderSequenceDetail(data) {
    currentSequenceDetail = data;

    const detailTitle = document.getElementById("detailTitle");
    const detailDesc = document.getElementById("detailDescription");
    if (detailTitle) detailTitle.textContent = data.sequence_id;
    if (detailDesc) detailDesc.textContent = data.description || "";

    const stats = document.getElementById("detailStats");
    if (stats) {
      stats.innerHTML = `
        <div class="stat-box"><div class="label">Length</div><div class="value">${data.length} bp</div></div>
        <div class="stat-box"><div class="label">GC%</div><div class="value">${data.gc_percent.toFixed(2)}%</div></div>
        <div class="stat-box"><div class="label">AT%</div><div class="value">${data.at_percent.toFixed(2)}%</div></div>
        <div class="stat-box"><div class="label">ORFs found</div><div class="value">${data.orf_count}</div></div>
        <div class="stat-box"><div class="label">Ambiguous bases</div><div class="value">${data.ambiguous_base_count}</div></div>
        <div class="stat-box"><div class="label">Tm estimate</div><div class="value">${data.melting_temp_estimate}</div></div>
      `;
    }

    drawCompositionChart(data.base_counts);
    renderOrfTrack(data);
    renderCodonUsageTable(data.codon_usage);

    const revCompBlock = document.getElementById("revCompBlock");
    if (revCompBlock) revCompBlock.textContent = data.reverse_complement;

    if (data.orfs && data.orfs.length > 0) {
      renderCodonStrip(data.orfs[0]);
    } else {
      const strip = document.getElementById("codonStrip");
      if (strip) strip.innerHTML = "<p style='padding: 10px; color:var(--text-muted);'>No ORFs found for this sequence.</p>";
    }
  }

  function drawCompositionChart(baseCounts) {
    const canvas = document.getElementById("compositionChart");
    if (!canvas || !baseCounts) return;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const bases = Object.keys(baseCounts).sort();
    const counts = bases.map((b) => baseCounts[b]);
    const maxCount = Math.max(...counts, 1);

    const padding = 50;
    const chartWidth = canvas.width - padding * 2;
    const chartHeight = canvas.height - padding * 2;
    const barWidth = (chartWidth / bases.length) * 0.5;
    const gap = (chartWidth / bases.length) * 0.5;

    const colors = { A: "#27ae60", T: "#e74c3c", G: "#2980b9", C: "#f39c12" };

    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath();
    ctx.moveTo(padding, padding);
    ctx.lineTo(padding, padding + chartHeight);
    ctx.lineTo(padding + chartWidth, padding + chartHeight);
    ctx.stroke();

    bases.forEach((base, i) => {
      const count = baseCounts[base];
      const barHeight = (count / maxCount) * chartHeight;
      const x = padding + i * (barWidth + gap) + gap / 2;
      const y = padding + chartHeight - barHeight;
      ctx.fillStyle = colors[base] || "#95a5a6";
      ctx.fillRect(x, y, barWidth, barHeight);
      ctx.fillStyle = "#1a2634";
      ctx.textAlign = "center";
      ctx.font = "13px Arial, sans-serif";
      ctx.fillText(base, x + barWidth / 2, padding + chartHeight + 20);
      ctx.font = "11px Arial, sans-serif";
      ctx.fillText(count, x + barWidth / 2, y - 6);
    });
  }

  function renderOrfTrack(data) {
    const track = document.getElementById("orfTrack");
    if (!track) return;
    track.innerHTML = "";

    if (!data.orfs || data.orfs.length === 0) {
      track.innerHTML = "<p style='padding: 10px; color:var(--text-muted);'>No ORFs found meeting criteria.</p>";
      return;
    }

    const seqLength = data.length;
    const laneHeight = 16;
    const laneGap = 4;

    // Collision-aware greedy interval lane packer (eliminates old 4-lane overlap)
    const sortedOrfs = [...data.orfs].sort((a, b) => Math.min(a.start, a.end) - Math.min(b.start, b.end));
    const laneEnds = [];
    const assignments = sortedOrfs.map((orf) => {
      const s = Math.min(orf.start, orf.end);
      const e = Math.max(orf.start, orf.end);
      let laneIdx = laneEnds.findIndex((endPos) => s >= endPos + Math.max(1, Math.round(seqLength * 0.005)));
      if (laneIdx === -1) {
        laneIdx = laneEnds.length;
        laneEnds.push(e);
      } else {
        laneEnds[laneIdx] = e;
      }
      return { orf, laneIdx };
    });
    const totalLanes = Math.max(1, laneEnds.length);
    track.style.height = (totalLanes * (laneHeight + laneGap) + 34) + "px";

    assignments.forEach(({ orf, laneIdx }) => {
      const bar = document.createElement("div");
      const leftPct = (Math.min(orf.start, orf.end) / seqLength) * 100;
      const widthPct = (orf.length / seqLength) * 100;
      bar.className = "orf-bar " + (orf.strand === "+" ? "forward" : "reverse");
      bar.style.left = leftPct + "%";
      bar.style.width = Math.max(widthPct, 0.5) + "%";
      bar.style.top = (10 + laneIdx * (laneHeight + laneGap)) + "px";
      bar.setAttribute("role", "button");
      bar.setAttribute("tabindex", "0");
      bar.setAttribute("aria-label", `ORF frame ${orf.frame > 0 ? "+" + orf.frame : orf.frame}, ${orf.start}-${orf.end}, length ${orf.length} nt`);
      bar.title = `Frame ${orf.frame > 0 ? "+" + orf.frame : orf.frame}, ${orf.start}-${orf.end}, ${orf.length} nt`;

      const selectOrf = () => {
        renderCodonStrip(orf);
        showOrfSelectedInfo(orf);
        const transTabBtn = document.querySelector('.tab-btn[data-tab="translation"]');
        if (transTabBtn) transTabBtn.click();
      };

      bar.addEventListener("click", selectOrf);
      bar.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectOrf();
        }
      });

      track.appendChild(bar);
    });

    const startLabel = document.createElement("div");
    startLabel.className = "orf-axis-label";
    startLabel.style.left = "2px";
    startLabel.textContent = "1";
    track.appendChild(startLabel);

    const endLabel = document.createElement("div");
    endLabel.className = "orf-axis-label";
    endLabel.style.right = "2px";
    endLabel.textContent = seqLength + " bp";
    track.appendChild(endLabel);
  }

  function showOrfSelectedInfo(orf) {
    const info = document.getElementById("orfSelectedInfo");
    if (!info) return;
    const seqId = (currentSequenceDetail && currentSequenceDetail.sequence_id) || "DNA";
    const strandLabel = orf.strand === "-" ? "reverse" : "forward";
    info.innerHTML = `
      <div class="card" style="padding: 12px; background:var(--studio-surface-alt); border: 1px solid var(--studio-border); margin-top: 10px;">
        <strong>Selected ORF:</strong> Frame ${orf.frame > 0 ? "+" + orf.frame : orf.frame},
        strand ${orf.strand} (${strandLabel}), position ${orf.start}-${orf.end}, length ${orf.length} nt
        <div class="mono" style="margin-top: 8px; font-size: 12px; color:var(--text-secondary); word-break: break-all;">${escHtml(orf.translation || "")}</div>
        <div class="trace-handoff-row">
          <button type="button" class="trace-handoff-btn" id="orfToRnaBtn">Transcribe in RNA Tab</button>
          <button type="button" class="trace-handoff-btn" id="orfToMutBtn">Mutate in Mutation Lab</button>
          <button type="button" class="trace-handoff-btn" id="orfToProtBtn">Inspect Protein</button>
        </div>
      </div>
    `;

    const orfToRnaBtn = document.getElementById("orfToRnaBtn");
    const orfToMutBtn = document.getElementById("orfToMutBtn");
    const orfToProtBtn = document.getElementById("orfToProtBtn");

    if (orfToRnaBtn) {
      orfToRnaBtn.addEventListener("click", () => {
        setRnaInputMode("paste");
        if (rnaDnaInput) rnaDnaInput.value = orf.nt_sequence || "";
        if (rnaPasteSeqId) rnaPasteSeqId.value = `${seqId}_ORF_${orf.start}_${orf.end}`;
        // orf.nt_sequence is already 5'->3' coding; record original genomic strand & coords in trace
        if (rnaStrandSelect) rnaStrandSelect.value = "coding";
        if (rnaRegionStart) rnaRegionStart.value = "1";
        if (rnaRegionEnd) rnaRegionEnd.value = String((orf.nt_sequence || "").length);
        setActiveTrace([
          { label: `${seqId} (DNA)`, view: "analysis" },
          { label: `ORF ${orf.start}..${orf.end} (${orf.strand}, RNA)`, view: "rna" },
        ]);
        switchView("rna");
      });
    }

    if (orfToMutBtn) {
      orfToMutBtn.addEventListener("click", () => {
        setMutSrcMode("paste");
        setMutMode("edit");
        if (mutWtInput) mutWtInput.value = orf.nt_sequence || "";
        if (mutWtSeqId) mutWtSeqId.value = `${seqId}_ORF_${orf.start}_${orf.end}`;
        if (mutStrandSelect) mutStrandSelect.value = "coding";
        if (mutRegionStart) mutRegionStart.value = "";
        if (mutRegionEnd) mutRegionEnd.value = "";
        setActiveTrace([
          { label: `${seqId} (DNA)`, view: "analysis" },
          { label: `ORF ${orf.start}..${orf.end} (${orf.strand})`, view: "analysis" },
          { label: "Mutation Lab", view: "mutation" },
        ]);
        switchView("mutation");
      });
    }

    if (orfToProtBtn) {
      orfToProtBtn.addEventListener("click", () => {
        const prot = (orf.translation || "").replace(/\*+$/, "");
        if (!prot) return;
        setProtSrcMode("paste");
        if (protSeqInput) protSeqInput.value = prot;
        if (protSeqIdInput) protSeqIdInput.value = `${seqId}_ORF_${orf.start}_${orf.end}`;
        setActiveTrace([
          { label: `${seqId} (DNA)`, view: "analysis" },
          { label: `ORF ${orf.start}..${orf.end} (${orf.strand})`, view: "analysis" },
          { label: `${prot.length} aa (Protein)`, view: "protein" },
        ]);
        switchView("protein");
        runProteinAnalysis(true);
      });
    }
  }

  function renderCodonStrip(orf) {
    const strip = document.getElementById("codonStrip");
    if (!strip) return;
    strip.innerHTML = "";

    const nt = orf.nt_sequence;
    if (!nt) {
      strip.innerHTML = "<p style='color:var(--text-muted);'>No nucleotide sequence data available for this ORF.</p>";
      return;
    }

    const translation = orf.translation || "";
    const stopCodons = new Set(["TAA", "TAG", "TGA"]);

    for (let i = 0; i < nt.length - 2; i += 3) {
      const codon = nt.substring(i, i + 3);
      const aaIndex = i / 3;
      const aa = aaIndex < translation.length ? translation[aaIndex] : (stopCodons.has(codon) ? "*" : "?");

      const box = document.createElement("div");
      box.className = "codon-box" + (stopCodons.has(codon) ? " stop" : "");
      box.innerHTML = `<div class="nt">${escHtml(codon)}</div><div class="aa">${escHtml(aa)}</div>`;
      strip.appendChild(box);
    }
  }

  function renderCodonUsageTable(codonUsage) {
    const table = document.getElementById("codonUsageTable");
    if (!table) return;
    if (!codonUsage || codonUsage.length === 0) {
      table.innerHTML = "<tr><td>No codon usage data available.</td></tr>";
      return;
    }

    let html = "<thead><tr><th scope=\"col\">Codon</th><th scope=\"col\">Amino Acid</th><th scope=\"col\">Count</th><th scope=\"col\">Percent</th></tr></thead><tbody>";
    for (const c of codonUsage) {
      html += `<tr><td class="mono"><strong>${escHtml(c.codon)}</strong></td><td>${escHtml(c.amino_acid)}</td><td>${escHtml(c.count)}</td><td>${Number(c.percent).toFixed(2)}%</td></tr>`;
    }
    html += "</tbody>";
    table.innerHTML = html;
  }

  // Sub-tabs navigation and keyboard access
  const subTabBtns = Array.from(document.querySelectorAll(".tabs .tab-btn"));
  subTabBtns.forEach((btn, index) => {
    btn.addEventListener("click", () => {
      subTabBtns.forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
        b.setAttribute("tabindex", "-1");
      });
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));

      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      btn.setAttribute("tabindex", "0");

      const panelId = "panel-" + btn.dataset.tab;
      const panel = document.getElementById(panelId);
      if (panel) panel.classList.add("active");

      if (btn.dataset.tab === "composition" && currentSequenceDetail) {
        drawCompositionChart(currentSequenceDetail.base_counts);
      }
    });

    btn.addEventListener("keydown", (e) => {
      let targetIndex = null;
      if (e.key === "ArrowRight") targetIndex = (index + 1) % subTabBtns.length;
      else if (e.key === "ArrowLeft") targetIndex = (index - 1 + subTabBtns.length) % subTabBtns.length;
      else if (e.key === "Home") targetIndex = 0;
      else if (e.key === "End") targetIndex = subTabBtns.length - 1;

      if (targetIndex !== null) {
        e.preventDefault();
        subTabBtns[targetIndex].focus();
        subTabBtns[targetIndex].click();
      }
    });
  });

  // =========================================================================
  // 6. Sequence Comparison: Mode Toggling, Upload, & Execution
  // =========================================================================

  const subModeTwoFilesBtn = document.getElementById("subModeTwoFilesBtn");
  const subModeMultiFastaBtn = document.getElementById("subModeMultiFastaBtn");
  const subModeRawPairBtn = document.getElementById("subModeRawPairBtn");
  const panelTwoFiles = document.getElementById("panelTwoFiles");
  const panelMultiFasta = document.getElementById("panelMultiFasta");
  const panelRawPair = document.getElementById("panelRawPair");
  const compareBtnRawPair = document.getElementById("compareBtnRawPair");

  // Algorithm mode: "positional" | "global" | "local"
  let currentCompareAlgo = "positional";
  const algoPositionalBtn = document.getElementById("algoPositionalBtn");
  const algoGlobalBtn = document.getElementById("algoGlobalBtn");
  const algoLocalBtn = document.getElementById("algoLocalBtn");
  const alignScoringBar = document.getElementById("alignScoringBar");
  const alignResultsCard = document.getElementById("alignResultsCard");

  function setComparisonAlgo(algo) {
    currentCompareAlgo = algo;
    [
      { key: "positional", btn: algoPositionalBtn },
      { key: "global", btn: algoGlobalBtn },
      { key: "local", btn: algoLocalBtn },
    ].forEach(({ key, btn }) => {
      if (!btn) return;
      const active = key === algo;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    if (alignScoringBar) {
      alignScoringBar.style.display = algo === "positional" ? "none" : "flex";
    }
    const label = algo === "positional"
      ? "Compare Sequences"
      : algo === "global"
        ? "Run Global Alignment"
        : "Run Local Alignment";
    if (compareBtnTwoFiles) compareBtnTwoFiles.textContent = label;
    if (compareBtnMulti) compareBtnMulti.textContent = label;
    if (compareBtnRawPair) compareBtnRawPair.textContent = algo === "positional" ? "Align Pasted Pair (Global)" : label;
  }

  if (algoPositionalBtn) algoPositionalBtn.addEventListener("click", () => setComparisonAlgo("positional"));
  if (algoGlobalBtn) algoGlobalBtn.addEventListener("click", () => setComparisonAlgo("global"));
  if (algoLocalBtn) algoLocalBtn.addEventListener("click", () => setComparisonAlgo("local"));

  function setComparisonMode(mode) {
    currentCompareMode = mode;
    [
      { key: "two-files", btn: subModeTwoFilesBtn, panel: panelTwoFiles },
      { key: "multi-fasta", btn: subModeMultiFastaBtn, panel: panelMultiFasta },
      { key: "raw-pair", btn: subModeRawPairBtn, panel: panelRawPair },
    ].forEach(({ key, btn, panel }) => {
      const active = key === mode;
      if (btn) {
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      }
      if (panel) panel.style.display = active ? "block" : "none";
    });
    clearComparisonErrors();
  }

  if (subModeTwoFilesBtn) subModeTwoFilesBtn.addEventListener("click", () => setComparisonMode("two-files"));
  if (subModeMultiFastaBtn) subModeMultiFastaBtn.addEventListener("click", () => setComparisonMode("multi-fasta"));
  if (subModeRawPairBtn) subModeRawPairBtn.addEventListener("click", () => setComparisonMode("raw-pair"));

  async function parseFastaFile(file) {
    const text = await file.text();
    const lines = text.split(/\r?\n/);
    const sequences = [];
    let currentId = null;
    let currentDesc = "";
    let currentSeq = [];

    for (let rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;
      if (line.startsWith(">")) {
        if (currentId !== null) {
          sequences.push({
            id: currentId,
            description: currentDesc,
            seq: currentSeq.join("").toUpperCase().replace(/\s+/g, ""),
          });
        }
        const header = line.slice(1).trim();
        const firstSpace = header.search(/\s/);
        if (firstSpace === -1) {
          currentId = header;
          currentDesc = "";
        } else {
          currentId = header.slice(0, firstSpace);
          currentDesc = header.slice(firstSpace + 1).trim();
        }
        currentSeq = [];
      } else {
        currentSeq.push(line);
      }
    }

    if (currentId !== null) {
      sequences.push({
        id: currentId,
        description: currentDesc,
        seq: currentSeq.join("").toUpperCase().replace(/\s+/g, ""),
      });
    }

    return sequences;
  }

  // Comparison Dropzones
  const dropZoneA = document.getElementById("dropZoneA");
  const dropZoneB = document.getElementById("dropZoneB");
  const fileInputA = document.getElementById("fileInputA");
  const fileInputB = document.getElementById("fileInputB");
  const fileBadgeA = document.getElementById("fileBadgeA");
  const fileBadgeB = document.getElementById("fileBadgeB");
  const compareBtnTwoFiles = document.getElementById("compareBtnTwoFiles");

  async function handleFileASelected(file) {
    if (!file) return;
    compareFileA = file;
    if (fileBadgeA) fileBadgeA.textContent = `Reading ${file.name}...`;
    try {
      const seqs = await parseFastaFile(file);
      if (seqs.length === 0) {
        if (fileBadgeA) {
          fileBadgeA.className = "file-summary-badge";
          fileBadgeA.textContent = `Error: No sequences found in ${file.name}`;
        }
        parsedSeqA = null;
      } else {
        parsedSeqA = seqs[0];
        if (fileBadgeA) {
          fileBadgeA.className = "file-summary-badge ready";
          fileBadgeA.textContent = `${file.name} (${parsedSeqA.id}, ${parsedSeqA.seq.length} nt)`;
        }
      }
    } catch (err) {
      if (fileBadgeA) {
        fileBadgeA.className = "file-summary-badge";
        fileBadgeA.textContent = `Error reading ${file.name}`;
      }
      parsedSeqA = null;
    }
    updateTwoFilesButtonState();
  }

  async function handleFileBSelected(file) {
    if (!file) return;
    compareFileB = file;
    if (fileBadgeB) fileBadgeB.textContent = `Reading ${file.name}...`;
    try {
      const seqs = await parseFastaFile(file);
      if (seqs.length === 0) {
        if (fileBadgeB) {
          fileBadgeB.className = "file-summary-badge";
          fileBadgeB.textContent = `Error: No sequences found in ${file.name}`;
        }
        parsedSeqB = null;
      } else {
        parsedSeqB = seqs[0];
        if (fileBadgeB) {
          fileBadgeB.className = "file-summary-badge ready";
          fileBadgeB.textContent = `${file.name} (${parsedSeqB.id}, ${parsedSeqB.seq.length} nt)`;
        }
      }
    } catch (err) {
      if (fileBadgeB) {
        fileBadgeB.className = "file-summary-badge";
        fileBadgeB.textContent = `Error reading ${file.name}`;
      }
      parsedSeqB = null;
    }
    updateTwoFilesButtonState();
  }

  function updateTwoFilesButtonState() {
    if (compareBtnTwoFiles) {
      compareBtnTwoFiles.disabled = !(compareFileA && compareFileB && parsedSeqA && parsedSeqB);
    }
  }

  if (dropZoneA && dropZoneB && fileInputA && fileInputB) {
    [
      { zone: dropZoneA, input: fileInputA, handler: handleFileASelected },
      { zone: dropZoneB, input: fileInputB, handler: handleFileBSelected },
    ].forEach(({ zone, input, handler }) => {
      input.addEventListener("change", (e) => {
        if (e.target.files && e.target.files.length > 0) handler(e.target.files[0]);
      });
      zone.addEventListener("dragover", (e) => {
        e.preventDefault();
        zone.classList.add("dragover");
      });
      zone.addEventListener("dragleave", () => {
        zone.classList.remove("dragover");
      });
      zone.addEventListener("drop", (e) => {
        e.preventDefault();
        zone.classList.remove("dragover");
        if (e.dataTransfer && e.dataTransfer.files.length > 0) handler(e.dataTransfer.files[0]);
      });
    });
  }

  // Multi-FASTA controls
  const dropZoneMulti = document.getElementById("dropZoneMulti");
  const fileInputMulti = document.getElementById("fileInputMulti");
  const fileBadgeMulti = document.getElementById("fileBadgeMulti");
  const multiSelectGrid = document.getElementById("multiSelectGrid");
  const seqSelectA = document.getElementById("seqSelectA");
  const seqSelectB = document.getElementById("seqSelectB");
  const compareBtnMulti = document.getElementById("compareBtnMulti");

  async function handleMultiFileSelected(file) {
    if (!file) return;
    compareMultiFile = file;
    if (fileBadgeMulti) fileBadgeMulti.textContent = `Reading ${file.name}...`;
    clearComparisonErrors();
    if (multiSelectGrid) multiSelectGrid.style.display = "none";
    if (compareBtnMulti) compareBtnMulti.disabled = true;

    try {
      const seqs = await parseFastaFile(file);
      if (seqs.length === 0) {
        if (fileBadgeMulti) {
          fileBadgeMulti.className = "file-summary-badge";
          fileBadgeMulti.textContent = `No FASTA sequences found in ${file.name}`;
        }
        multiParsedSeqs = [];
        return;
      }

      multiParsedSeqs = seqs;

      if (seqs.length < 2) {
        if (fileBadgeMulti) {
          fileBadgeMulti.className = "file-summary-badge";
          fileBadgeMulti.textContent = `${file.name} contains only 1 sequence (${seqs[0].id}). Multi-FASTA comparison requires at least 2 sequences.`;
        }
        showComparisonError(`File '${file.name}' contains only 1 sequence ('${seqs[0].id}'). Comparison requires at least 2 distinct sequences.`);
        return;
      }

      if (fileBadgeMulti) {
        fileBadgeMulti.className = "file-summary-badge ready";
        fileBadgeMulti.textContent = `${file.name} — ${seqs.length} sequences detected`;
      }

      if (seqSelectA && seqSelectB) {
        seqSelectA.innerHTML = '<option value=\"\">-- Select Sequence A --</option>';
        seqSelectB.innerHTML = '<option value=\"\">-- Select Sequence B --</option>';

        seqs.forEach((s) => {
          const optA = document.createElement("option");
          optA.value = s.id;
          optA.textContent = `${s.id} (${s.seq.length} nt)${s.description ? " — " + s.description.slice(0, 45) : ""}`;
          seqSelectA.appendChild(optA);

          const optB = document.createElement("option");
          optB.value = s.id;
          optB.textContent = `${s.id} (${s.seq.length} nt)${s.description ? " — " + s.description.slice(0, 45) : ""}`;
          seqSelectB.appendChild(optB);
        });

        seqSelectA.value = seqs[0].id;
        seqSelectB.value = seqs[1].id;

        seqSelectA.disabled = false;
        seqSelectB.disabled = false;
        if (multiSelectGrid) multiSelectGrid.style.display = "grid";

        validateMultiSelection();
      }
    } catch (err) {
      if (fileBadgeMulti) {
        fileBadgeMulti.className = "file-summary-badge";
        fileBadgeMulti.textContent = `Error reading ${file.name}: ${err.message}`;
      }
      showComparisonError(`Could not parse FASTA file: ${err.message}`);
    }
  }

  function validateMultiSelection() {
    if (!seqSelectA || !seqSelectB) return false;
    const valA = seqSelectA.value;
    const valB = seqSelectB.value;
    const warningsComp = document.getElementById("compareWarnings");

    if (!valA || !valB) {
      if (compareBtnMulti) compareBtnMulti.disabled = true;
      if (warningsComp) warningsComp.textContent = "";
      return false;
    }

    if (valA === valB) {
      if (compareBtnMulti) compareBtnMulti.disabled = true;
      if (warningsComp) warningsComp.textContent = "Warning: Sequence A and Sequence B must be different sequences.";
      return false;
    }

    if (warningsComp) warningsComp.textContent = "";
    if (compareBtnMulti) compareBtnMulti.disabled = false;
    return true;
  }

  if (seqSelectA && seqSelectB) {
    seqSelectA.addEventListener("change", validateMultiSelection);
    seqSelectB.addEventListener("change", validateMultiSelection);
  }

  if (fileInputMulti && dropZoneMulti) {
    fileInputMulti.addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) handleMultiFileSelected(e.target.files[0]);
    });
    dropZoneMulti.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropZoneMulti.classList.add("dragover");
    });
    dropZoneMulti.addEventListener("dragleave", () => {
      dropZoneMulti.classList.remove("dragover");
    });
    dropZoneMulti.addEventListener("drop", (e) => {
      e.preventDefault();
      dropZoneMulti.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files.length > 0) handleMultiFileSelected(e.dataTransfer.files[0]);
    });
  }

  // Comparison Execution
  const compareStatusDiv = document.getElementById("compareStatus");
  const compareErrorDiv = document.getElementById("compareError");
  const compareResultsCard = document.getElementById("compareResultsCard");

  function clearComparisonErrors() {
    if (compareStatusDiv) compareStatusDiv.textContent = "";
    if (compareErrorDiv) compareErrorDiv.textContent = "";
    const warningsComp = document.getElementById("compareWarnings");
    if (warningsComp) warningsComp.textContent = "";
  }

  function showComparisonError(msg) {
    if (compareErrorDiv) compareErrorDiv.textContent = msg;
    if (compareStatusDiv) compareStatusDiv.textContent = "";
  }

  async function executeComparison() {
    if (isComparing) return;

    clearComparisonErrors();
    if (compareResultsCard) compareResultsCard.style.display = "none";
    if (alignResultsCard) alignResultsCard.style.display = "none";

    const useAlign = currentCompareAlgo !== "positional" || currentCompareMode === "raw-pair";
    const effectiveAlignMode = currentCompareAlgo === "local" ? "local" : "global";

    const formData = new FormData();
    let seqAString = null;
    let seqBString = null;

    if (currentCompareMode === "two-files") {
      if (!compareFileA || !compareFileB) {
        showComparisonError("Please select both Sequence A and Sequence B FASTA files.");
        return;
      }
      formData.append("file_a", compareFileA);
      formData.append("file_b", compareFileB);
      if (parsedSeqA && parsedSeqB) {
        seqAString = parsedSeqA.seq;
        seqBString = parsedSeqB.seq;
      }
    } else if (currentCompareMode === "multi-fasta") {
      if (!compareMultiFile) {
        showComparisonError("Please select a multi-FASTA file.");
        return;
      }
      const idA = seqSelectA.value;
      const idB = seqSelectB.value;
      if (!idA || !idB || idA === idB) {
        showComparisonError("Please choose two distinct sequences from the file.");
        return;
      }
      formData.append("file_a", compareMultiFile);
      formData.append("sequence_id_a", idA);
      formData.append("sequence_id_b", idB);

      const sA = multiParsedSeqs.find((s) => s.id === idA);
      const sB = multiParsedSeqs.find((s) => s.id === idB);
      if (sA && sB) {
        seqAString = sA.seq;
        seqBString = sB.seq;
      }
    } else {
      const rawA = (document.getElementById("rawSeqAInput") || {}).value || "";
      const rawB = (document.getElementById("rawSeqBInput") || {}).value || "";
      const idA = (document.getElementById("rawSeqAId") || {}).value || "SEQ_A";
      const idB = (document.getElementById("rawSeqBId") || {}).value || "SEQ_B";
      if (!rawA.trim() || !rawB.trim()) {
        showComparisonError("Please enter both Sequence A and Sequence B.");
        return;
      }
      formData.append("sequence_a", rawA.trim());
      formData.append("sequence_b", rawB.trim());
      formData.append("sequence_id_a", idA.trim() || "SEQ_A");
      formData.append("sequence_id_b", idB.trim() || "SEQ_B");
    }

    if (useAlign) {
      formData.append("mode", effectiveAlignMode);
      const matchVal = (document.getElementById("alignMatchInput") || {}).value || "2";
      const mismatchVal = (document.getElementById("alignMismatchInput") || {}).value || "-1";
      const gapOpenVal = (document.getElementById("alignGapOpenInput") || {}).value || "-5";
      const gapExtendVal = (document.getElementById("alignGapExtendInput") || {}).value || "-1";
      formData.append("match_score", matchVal);
      formData.append("mismatch_score", mismatchVal);
      formData.append("gap_open", gapOpenVal);
      formData.append("gap_extend", gapExtendVal);
    }

    isComparing = true;
    if (compareBtnTwoFiles) compareBtnTwoFiles.disabled = true;
    if (compareBtnMulti) compareBtnMulti.disabled = true;
    if (compareBtnRawPair) compareBtnRawPair.disabled = true;
    if (compareStatusDiv) {
      compareStatusDiv.textContent = useAlign
        ? `Running ${effectiveAlignMode} pairwise alignment...`
        : "Running positional sequence comparison...";
    }

    try {
      const endpoint = useAlign ? `${API_URL}/api/v1/align` : `${API_URL}/api/v1/compare`;
      const response = await fetch(endpoint, {
        method: "POST",
        body: formData,
      });

      const data = await safeParseJson(response);

      if (!response.ok) {
        showComparisonError(`Error: ${data.detail || "Comparison failed."}`);
        return;
      }

      if (useAlign) {
        lastAlignResult = data;
        renderAlignmentResults(data);
        recordTraceHistory({
          label: `Align: ${data.sequence_a_id} vs ${data.sequence_b_id}`,
          view: "compare",
          provenance: "computed",
          metric: `${Number(data.percent_identity_aligned).toFixed(1)}% aligned (${data.mode})`,
        });
        if (compareStatusDiv) compareStatusDiv.textContent = `${data.algorithm} complete.`;
        if (alignResultsCard) {
          alignResultsCard.style.display = "block";
          alignResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      } else {
        // ALWAYS record lastCompareResult so export works even when positional detail is omitted (>2000 bp)
        lastCompareResult = data;
        renderComparisonResults(data, seqAString, seqBString);
        if (compareStatusDiv) compareStatusDiv.textContent = "Comparison complete.";
        if (compareResultsCard) {
          compareResultsCard.style.display = "block";
          compareResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    } catch (err) {
      showComparisonError(`Backend unreachable at ${API_URL}. Ensure SŪTRA server is running. (${err.message})`);
    } finally {
      isComparing = false;
      updateTwoFilesButtonState();
      validateMultiSelection();
      if (compareBtnRawPair) compareBtnRawPair.disabled = false;
    }
  }

  if (compareBtnTwoFiles) compareBtnTwoFiles.addEventListener("click", executeComparison);
  if (compareBtnMulti) compareBtnMulti.addEventListener("click", executeComparison);
  if (compareBtnRawPair) compareBtnRawPair.addEventListener("click", executeComparison);

  function renderAlignmentResults(data) {
    const kicker = document.getElementById("alignAlgoKicker");
    const title = document.getElementById("alignResultTitle");
    const badge = document.getElementById("alignResultBadge");
    if (kicker) kicker.textContent = data.algorithm || "Gapped Pairwise Alignment";
    if (title) title.textContent = `${data.sequence_a_id} vs ${data.sequence_b_id}`;
    if (badge) badge.textContent = `${Number(data.percent_identity_aligned).toFixed(2)}%`;

    const statsGrid = document.getElementById("alignStatsGrid");
    if (statsGrid) {
      statsGrid.innerHTML = `
        <div class="stat-box"><div class="label">Alignment Score</div><div class="value">${data.alignment_score}</div></div>
        <div class="stat-box"><div class="label">Identity (aligned)</div><div class="value">${Number(data.percent_identity_aligned).toFixed(2)}%</div><div style="font-size:12.5px;color:var(--text-muted);">matches / ${data.aligned_length}</div></div>
        <div class="stat-box"><div class="label">Identity (ungapped)</div><div class="value">${Number(data.percent_identity_ungapped).toFixed(2)}%</div><div style="font-size:12.5px;color:var(--text-muted);">matches / ${data.matches + data.mismatches}</div></div>
        <div class="stat-box"><div class="label">Aligned Length</div><div class="value">${data.aligned_length}</div></div>
        <div class="stat-box"><div class="label">Matches</div><div class="value" style="color:var(--text-accent-emerald);">${data.matches}</div></div>
        <div class="stat-box"><div class="label">Mismatches</div><div class="value" style="color:var(--text-accent-rose);">${data.mismatches}</div></div>
        <div class="stat-box"><div class="label">Gap Columns</div><div class="value" style="color:var(--text-accent-amber);">${data.gaps}</div></div>
        <div class="stat-box"><div class="label">Gap Opens</div><div class="value">${data.gap_opens}</div></div>
      `;
    }

    const container = document.getElementById("alignBlocksContainer");
    if (container) {
      const a = data.aligned_a || "";
      const b = data.aligned_b || "";
      const mid = data.midline || "";
      const blockSize = 60;
      const labelA = (data.sequence_a_id || "SEQ_A").slice(0, 13);
      const labelB = (data.sequence_b_id || "SEQ_B").slice(0, 13);
      let posA = data.start_a > 0 ? data.start_a : 1;
      let posB = data.start_b > 0 ? data.start_b : 1;

      if (a.length === 0) {
        container.textContent = "No significant local alignment found (score <= 0).";
      } else {
        const htmlBlocks = [];
        for (let i = 0; i < a.length; i += blockSize) {
          const sa = a.slice(i, i + blockSize);
          const sb = b.slice(i, i + blockSize);
          const sm = mid.slice(i, i + blockSize);

          const nonGapA = sa.replace(/-/g, "").length;
          const nonGapB = sb.replace(/-/g, "").length;
          const blockStartA = nonGapA > 0 ? posA : posA;
          const blockEndA = nonGapA > 0 ? posA + nonGapA - 1 : posA;
          const blockStartB = nonGapB > 0 ? posB : posB;
          const blockEndB = nonGapB > 0 ? posB + nonGapB - 1 : posB;
          posA += nonGapA;
          posB += nonGapB;

          let rowAHtml = "";
          let rowMHtml = "";
          let rowBHtml = "";
          for (let k = 0; k < sa.length; k++) {
            const ca = sa[k];
            const cb = sb[k];
            const cm = sm[k] || " ";
            let cls = "al-mismatch";
            let mCls = "al-mid-mismatch";
            if (ca === "-" || cb === "-") {
              cls = "al-gap";
              mCls = "";
            } else if (ca === cb) {
              cls = "al-match";
              mCls = "al-mid-match";
            }
            rowAHtml += `<span class="${cls}">${escHtml(ca)}</span>`;
            rowBHtml += `<span class="${cls}">${escHtml(cb)}</span>`;
            rowMHtml += mCls ? `<span class="${mCls}">${escHtml(cm)}</span>` : escHtml(cm);
          }

          htmlBlocks.push(
            `<div class="align-block">` +
              `<div><span class="align-row-label">${escHtml(labelA)}</span><span class="align-coord">${nonGapA > 0 ? blockStartA : "-"}</span>${rowAHtml}<span class="align-coord-end">${nonGapA > 0 ? blockEndA : "-"}</span></div>` +
              `<div><span class="align-row-label"></span><span class="align-coord"></span>${rowMHtml}</div>` +
              `<div><span class="align-row-label">${escHtml(labelB)}</span><span class="align-coord">${nonGapB > 0 ? blockStartB : "-"}</span>${rowBHtml}<span class="align-coord-end">${nonGapB > 0 ? blockEndB : "-"}</span></div>` +
            `</div>`
          );
        }
        container.innerHTML = htmlBlocks.join("");
      }
    }

    const provMeta = document.getElementById("alignProvenanceMeta");
    if (provMeta && data.provenance) {
      const sp = data.provenance.scoring_parameters || {};
      provMeta.textContent =
        `${data.provenance.computed_by} • Match=${sp.match_score}, Mismatch=${sp.mismatch_score}, GapOpen=${sp.gap_open}, GapExtend=${sp.gap_extend}`;
    }
    const assumpList = document.getElementById("alignAssumptionsList");
    if (assumpList && data.provenance) {
      assumpList.innerHTML = (data.provenance.assumptions || [])
        .map((x) => `<li>${escHtml(x)}</li>`)
        .join("");
    }
  }

  function renderComparisonResults(data, seqAStr, seqBStr) {
    const title = document.getElementById("compareResultTitle");
    const badge = document.getElementById("compareResultBadge");
    if (title) title.textContent = `${data.sequence_a_id} vs ${data.sequence_b_id}`;
    if (badge) badge.textContent = `${data.percent_identity.toFixed(2)}%`;

    const disclaimerComparedLen = document.getElementById("disclaimerComparedLen");
    if (disclaimerComparedLen) disclaimerComparedLen.textContent = `${data.compared_length} nt`;

    const unequalNotice = document.getElementById("disclaimerUnequalLen");
    if (unequalNotice) {
      if (data.length_a !== data.length_b) {
        unequalNotice.style.display = "block";
        unequalNotice.innerHTML = `<em>Notice:</em> Sequences differ in length (${escHtml(data.length_a)} nt vs ${escHtml(data.length_b)} nt). Only the overlapping region (first ${escHtml(data.compared_length)} nt) was compared.`;
      } else {
        unequalNotice.style.display = "none";
      }
    }

    const statSeqA = document.getElementById("statSeqA");
    const statSeqB = document.getElementById("statSeqB");
    const statLenA = document.getElementById("statLenA");
    const statLenB = document.getElementById("statLenB");
    const statComparedLen = document.getElementById("statComparedLen");
    const statMatches = document.getElementById("statMatches");
    const statMismatches = document.getElementById("statMismatches");
    const statPercent = document.getElementById("statPercent");

    if (statSeqA) statSeqA.textContent = data.sequence_a_id;
    if (statSeqB) statSeqB.textContent = data.sequence_b_id;
    if (statLenA) statLenA.textContent = `${data.length_a} nt`;
    if (statLenB) statLenB.textContent = `${data.length_b} nt`;
    if (statComparedLen) statComparedLen.textContent = `${data.compared_length} nt`;
    if (statMatches) statMatches.textContent = data.matches;
    if (statMismatches) statMismatches.textContent = data.mismatches;
    if (statPercent) statPercent.textContent = `${data.percent_identity.toFixed(2)}%`;

    const matchPct = data.compared_length > 0 ? (data.matches / data.compared_length) * 100 : 0;
    const mismatchPct = data.compared_length > 0 ? (data.mismatches / data.compared_length) * 100 : 0;

    const meterValueText = document.getElementById("meterValueText");
    const meterFillMatch = document.getElementById("meterFillMatch");
    const meterFillMismatch = document.getElementById("meterFillMismatch");
    const meterMatchCount = document.getElementById("meterMatchCount");
    const meterMismatchCount = document.getElementById("meterMismatchCount");

    if (meterValueText) meterValueText.textContent = `${data.percent_identity.toFixed(2)}% Identity`;
    if (meterFillMatch) meterFillMatch.style.width = `${matchPct}%`;
    if (meterFillMismatch) meterFillMismatch.style.width = `${mismatchPct}%`;
    if (meterMatchCount) meterMatchCount.textContent = data.matches;
    if (meterMismatchCount) meterMismatchCount.textContent = data.mismatches;

    const tailNote = document.getElementById("meterTailNote");
    if (tailNote) {
      if (data.length_a !== data.length_b) {
        const diff = Math.abs(data.length_a - data.length_b);
        tailNote.textContent = `| Uncompared overhang: ${diff} nt in longer sequence`;
      } else {
        tailNote.textContent = "";
      }
    }

    const fallbackMsg = document.getElementById("positionalFallbackMsg");
    const trackLegend = document.getElementById("trackLegend");
    const inspector = document.getElementById("positionInspector");
    const trackContainer = document.getElementById("positionalTrackContainer");

    if (!data.positional_detail_included || !data.positional_matches) {
      if (fallbackMsg) fallbackMsg.style.display = "block";
      if (trackLegend) trackLegend.style.display = "none";
      if (inspector) inspector.style.display = "none";
      if (trackContainer) trackContainer.innerHTML = "";
      return;
    }

    if (fallbackMsg) fallbackMsg.style.display = "none";
    if (trackLegend) trackLegend.style.display = "flex";
    if (inspector) inspector.style.display = "flex";

    renderPositionalTrack(data.positional_matches, seqAStr, seqBStr, data.sequence_a_id, data.sequence_b_id);
  }

  function renderPositionalTrack(positionalMatches, seqAStr, seqBStr, seqAId, seqBId) {
    const container = document.getElementById("positionalTrackContainer");
    if (!container) return;
    container.innerHTML = "";
    const total = positionalMatches.length;
    const CHUNK_SIZE = 50;

    updateInspector(0, positionalMatches[0], seqAStr, seqBStr, seqAId, seqBId, total);

    for (let start = 0; start < total; start += CHUNK_SIZE) {
      const end = Math.min(start + CHUNK_SIZE, total);
      const row = document.createElement("div");
      row.className = "pos-row";

      const rulerStart = document.createElement("span");
      rulerStart.className = "pos-ruler-start";
      rulerStart.textContent = start + 1;
      row.appendChild(rulerStart);

      const cellsGroup = document.createElement("div");
      cellsGroup.className = "pos-cells-group";

      for (let i = start; i < end; i++) {
        if (i > start && (i - start) % 10 === 0) {
          const sep = document.createElement("div");
          sep.className = "pos-block-separator";
          cellsGroup.appendChild(sep);
        }

        const isMatch = positionalMatches[i];
        const cell = document.createElement("div");
        cell.className = `pos-cell ${isMatch ? "match" : "mismatch"}`;
        cell.textContent = isMatch ? "✓" : "✗";
        cell.title = `Position ${i + 1}: ${isMatch ? "Match" : "Mismatch"}`;
        cell.setAttribute("role", "button");
        cell.setAttribute("tabindex", "0");
        cell.setAttribute("aria-label", `Position ${i + 1}: ${isMatch ? "Match" : "Mismatch"}`);

        const activateCell = () => {
          container.querySelectorAll(".pos-cell.selected").forEach((c) => c.classList.remove("selected"));
          cell.classList.add("selected");
          updateInspector(i, isMatch, seqAStr, seqBStr, seqAId, seqBId, total);
        };

        cell.addEventListener("mouseenter", activateCell);
        cell.addEventListener("click", activateCell);
        cell.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activateCell();
          }
        });

        cellsGroup.appendChild(cell);
      }

      row.appendChild(cellsGroup);

      const rulerEnd = document.createElement("span");
      rulerEnd.className = "pos-ruler-end";
      rulerEnd.textContent = end;
      row.appendChild(rulerEnd);

      container.appendChild(row);
    }
  }

  function updateInspector(index, isMatch, seqAStr, seqBStr, seqAId, seqBId, total) {
    const inspStatus = document.getElementById("inspStatusBadge");
    const inspPos = document.getElementById("inspPosNum");
    const inspTotal = document.getElementById("inspTotalLen");
    const inspNts = document.getElementById("inspNts");

    if (inspStatus) {
      inspStatus.className = `inspector-badge ${isMatch ? "match" : "mismatch"}`;
      inspStatus.textContent = isMatch ? "Match (✓)" : "Mismatch (✗)";
    }
    if (inspPos) inspPos.textContent = index + 1;
    if (inspTotal) inspTotal.textContent = total;

    if (inspNts) {
      const baseA = seqAStr && index < seqAStr.length ? seqAStr[index] : "?";
      const baseB = seqBStr && index < seqBStr.length ? seqBStr[index] : "?";
      inspNts.innerHTML = `<strong>${escHtml(seqAId)}:</strong> <span style=\"color:${isMatch ? "#27ae60" : "#e74c3c"}; font-weight: bold;\">${escHtml(baseA)}</span> &nbsp;&nbsp;|&nbsp;&nbsp; <strong>${escHtml(seqBId)}:</strong> <span style=\"color:${isMatch ? "#27ae60" : "#e74c3c"}; font-weight: bold;\">${escHtml(baseB)}</span>`;
    }
  }

  // =========================================================================
  // 7. Codon Explorer: Reference Platform & Interactive Matrix
  // =========================================================================

  let codonEventsInitialized = false;

  function setupCodonExplorerEvents() {
    if (codonEventsInitialized) return;

    const toggleDnaBtn = document.getElementById("toggleDnaBtn");
    const toggleRnaBtn = document.getElementById("toggleRnaBtn");
    const searchInput = document.getElementById("codonSearchInput");
    const filterPillsContainer = document.getElementById("codonFilterPills");

    if (toggleDnaBtn && toggleRnaBtn) {
      toggleDnaBtn.addEventListener("click", () => {
        currentNotation = "DNA";
        toggleDnaBtn.classList.add("active");
        toggleRnaBtn.classList.remove("active");
        renderGeneticCodeGrid();
        inspectCodon(selectedCodonKey);
      });

      toggleRnaBtn.addEventListener("click", () => {
        currentNotation = "RNA";
        toggleRnaBtn.classList.add("active");
        toggleDnaBtn.classList.remove("active");
        renderGeneticCodeGrid();
        inspectCodon(selectedCodonKey);
      });
    }

    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        codonSearchTerm = (e.target.value || "").trim().toUpperCase();
        applyCodonFilters();
      });

      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          searchInput.value = "";
          codonSearchTerm = "";
          applyCodonFilters();
        }
      });
    }

    if (filterPillsContainer) {
      filterPillsContainer.querySelectorAll(".filter-pill").forEach((pill) => {
        const activateFilter = () => {
          filterPillsContainer.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
          pill.classList.add("active");
          currentCodonFilter = pill.dataset.filter;
          applyCodonFilters();
        };

        pill.addEventListener("click", activateFilter);
        pill.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activateFilter();
          }
        });
      });
    }

    codonEventsInitialized = true;
  }

  function renderGeneticCodeGrid() {
    const gridContainer = document.getElementById("geneticCodeGrid");
    if (!gridContainer || !geneticGridData.length) return;

    gridContainer.innerHTML = "";
    const bases = currentNotation === "RNA" ? ["U", "C", "A", "G"] : ["T", "C", "A", "G"];
    const rawBases = ["T", "C", "A", "G"];

    // Column Header row
    const cornerHeader = document.createElement("div");
    cornerHeader.className = "grid-header-col";
    cornerHeader.textContent = "1st \\ 2nd";
    gridContainer.appendChild(cornerHeader);

    bases.forEach((b) => {
      const colHeader = document.createElement("div");
      colHeader.className = "grid-header-col";
      colHeader.textContent = `2nd: ${b}`;
      gridContainer.appendChild(colHeader);
    });

    const endColHeader = document.createElement("div");
    endColHeader.className = "grid-header-col";
    endColHeader.textContent = "3rd";
    gridContainer.appendChild(endColHeader);

    // Rows for 1st base
    rawBases.forEach((b1, rowIdx) => {
      const rowHeader = document.createElement("div");
      rowHeader.className = "grid-header-row";
      rowHeader.textContent = bases[rowIdx];
      gridContainer.appendChild(rowHeader);

      rawBases.forEach((b2) => {
        const cellData = geneticGridData.find((c) => c.base_1 === b1 && c.base_2 === b2);
        const cellBlock = document.createElement("div");
        cellBlock.className = "grid-cell-block";

        if (cellData && cellData.codons) {
          cellData.codons.forEach((codon) => {
            const card = document.createElement("div");
            card.className = `codon-card chem-${codon.chemical_group}`;
            card.dataset.dna = codon.dna_codon;
            card.dataset.rna = codon.rna_codon;
            card.dataset.aa = codon.amino_acid_code;
            card.dataset.aaName = (codon.amino_acid_name || "").toUpperCase();
            card.dataset.chem = codon.chemical_group;
            card.dataset.isStart = codon.is_start ? "true" : "false";
            card.dataset.isStop = codon.is_stop ? "true" : "false";
            card.setAttribute("role", "button");
            card.setAttribute("tabindex", "0");

            if (codon.dna_codon === selectedCodonKey) {
              card.classList.add("selected");
            }

            const tripletText = currentNotation === "RNA" ? codon.rna_codon : codon.dna_codon;
            let badgeHtml = "";
            if (codon.is_start) badgeHtml = '<span class="codon-badge-start">START</span>';
            if (codon.is_stop) badgeHtml = '<span class="codon-badge-stop">STOP</span>';

            card.setAttribute("aria-label", `${tripletText} codes for ${codon.amino_acid_name}`);

            card.innerHTML = `
              <span class="codon-card-triplet">${tripletText}${badgeHtml}</span>
              <span class="codon-card-aa">${codon.amino_acid_code3}</span>
            `;

            const onSelect = () => selectCodon(codon.dna_codon);
            card.addEventListener("click", onSelect);
            card.addEventListener("keydown", (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect();
              }
            });

            cellBlock.appendChild(card);
          });
        }

        gridContainer.appendChild(cellBlock);
      });

      const endRowLabel = document.createElement("div");
      endRowLabel.className = "grid-header-row mono";
      endRowLabel.style.fontSize = "11px";
      endRowLabel.style.flexDirection = "column";
      endRowLabel.style.gap = "8px";
      bases.forEach((b) => {
        const span = document.createElement("span");
        span.textContent = b;
        endRowLabel.appendChild(span);
      });
      gridContainer.appendChild(endRowLabel);
    });

    applyCodonFilters();
  }

  function applyCodonFilters() {
    const cards = document.querySelectorAll("#geneticCodeGrid .codon-card");
    if (!cards.length) return;

    cards.forEach((card) => {
      let matchesFilter = true;
      let matchesSearch = true;

      if (currentCodonFilter === "start") {
        matchesFilter = card.dataset.isStart === "true";
      } else if (currentCodonFilter === "stop") {
        matchesFilter = card.dataset.isStop === "true";
      } else if (currentCodonFilter !== "all") {
        matchesFilter = card.dataset.chem === currentCodonFilter;
      }

      if (codonSearchTerm) {
        const dna = card.dataset.dna || "";
        const rna = card.dataset.rna || "";
        const aaCode = card.dataset.aa || "";
        const aaName = card.dataset.aaName || "";

        matchesSearch = (
          dna.includes(codonSearchTerm) ||
          rna.includes(codonSearchTerm) ||
          aaCode === codonSearchTerm ||
          aaName.includes(codonSearchTerm)
        );
      }

      if (matchesFilter && matchesSearch) {
        card.classList.remove("dimmed");
      } else {
        card.classList.add("dimmed");
      }
    });
  }

  function selectCodon(dnaCodon) {
    selectedCodonKey = dnaCodon;
    document.querySelectorAll("#geneticCodeGrid .codon-card").forEach((c) => {
      c.classList.toggle("selected", c.dataset.dna === dnaCodon);
    });
    inspectCodon(dnaCodon);
  }

  function inspectCodon(dnaCodon) {
    const codon = allCodonsData.find((c) => c.dna_codon === dnaCodon);
    if (!codon) return;

    const aa = allAminoAcidsData.find((a) => a.code_1 === codon.amino_acid_code);

    const heroTriplet = document.getElementById("heroTriplet");
    const heroAaName = document.getElementById("heroAaName");
    const heroRoleBadge = document.getElementById("heroRoleBadge");
    const heroChemPill = document.getElementById("heroChemPill");
    const heroCode1 = document.getElementById("heroCode1");
    const heroCode3 = document.getElementById("heroCode3");
    const heroRna = document.getElementById("heroRna");
    const heroDegeneracy = document.getElementById("heroDegeneracy");
    const heroWeight = document.getElementById("heroWeight");
    const heroHydropathy = document.getElementById("heroHydropathy");
    const heroSynonymousList = document.getElementById("heroSynonymousList");
    const heroNotes = document.getElementById("heroNotes");

    const displayTriplet = currentNotation === "RNA" ? codon.rna_codon : codon.dna_codon;
    if (heroTriplet) heroTriplet.textContent = displayTriplet;
    if (heroAaName) heroAaName.textContent = codon.amino_acid_name;

    if (heroRoleBadge) {
      if (codon.is_start) {
        heroRoleBadge.style.display = "inline-block";
        heroRoleBadge.className = "codon-badge-start";
        heroRoleBadge.textContent = "INITIATION / START";
      } else if (codon.is_stop) {
        heroRoleBadge.style.display = "inline-block";
        heroRoleBadge.className = "codon-badge-stop";
        heroRoleBadge.textContent = `STOP (${codon.stop_name || "Termination"})`;
      } else {
        heroRoleBadge.style.display = "none";
      }
    }

    if (heroChemPill) {
      heroChemPill.textContent = codon.chemical_group_label;
      heroChemPill.className = `filter-pill active chem-${codon.chemical_group}`;
    }

    if (heroCode1) heroCode1.textContent = codon.amino_acid_code;
    if (heroCode3) heroCode3.textContent = codon.amino_acid_code3;
    if (heroRna) heroRna.textContent = codon.rna_codon;
    if (heroDegeneracy) heroDegeneracy.textContent = `${codon.degeneracy}-fold (${codon.synonymous_codons.length} synonymous)`;

    if (heroWeight) {
      heroWeight.textContent = aa ? `${aa.molecular_weight.toFixed(2)} g/mol` : "N/A";
    }
    if (heroHydropathy) {
      heroHydropathy.textContent = aa ? `${aa.hydropathy > 0 ? "+" : ""}${aa.hydropathy.toFixed(1)}` : "N/A";
    }

    if (heroSynonymousList) {
      heroSynonymousList.innerHTML = "";
      codon.synonymous_codons.forEach((syn) => {
        const pill = document.createElement("span");
        pill.className = "synonymous-pill";
        pill.setAttribute("role", "button");
        pill.setAttribute("tabindex", "0");
        const synDisplay = currentNotation === "RNA" ? syn.replace("T", "U") : syn;
        pill.textContent = synDisplay;

        if (syn === dnaCodon) {
          pill.style.background = "#2980b9";
          pill.style.color = "white";
          pill.style.borderColor = "#2980b9";
        }

        const pickSyn = () => selectCodon(syn);
        pill.addEventListener("click", pickSyn);
        pill.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            pickSyn();
          }
        });

        heroSynonymousList.appendChild(pill);
      });
    }

    if (heroNotes) {
      if (codon.is_stop) {
        heroNotes.innerHTML = `<strong>Stop Signal (${escHtml(codon.stop_name)}):</strong> Nonsense codon causing release-factor binding and termination of peptide synthesis.`;
      } else if (aa) {
        heroNotes.innerHTML = `<strong>Biochemical Notes:</strong> ${escHtml(aa.notes)}`;
      }
    }
  }

  function renderAminoAcidsTable() {
    const tbody = document.getElementById("aminoAcidsTableBody");
    if (!tbody || !allAminoAcidsData.length) return;

    tbody.innerHTML = "";
    allAminoAcidsData.forEach((aa) => {
      const tr = document.createElement("tr");
      tr.className = "clickable-row";
      tr.setAttribute("role", "button");
      tr.setAttribute("tabindex", "0");
      tr.setAttribute("aria-label", `Inspect amino acid ${aa.name}`);

      const codonPills = aa.codons
        .map((c) => `<span class="mono" style="background:var(--studio-surface-muted); padding:1px 5px; border-radius:3px; margin-right:3px; border:1px solid var(--studio-border);">${c}</span>`)
        .join("");

      tr.innerHTML = `
        <td><strong>${aa.name}</strong></td>
        <td class="mono"><strong>${aa.code_1}</strong></td>
        <td class="mono">${aa.code_3}</td>
        <td><span class="filter-pill chem-${aa.chemical_group}" style="font-size:12.5px; padding:2px 8px; pointer-events:none;">${aa.chemical_group_label}</span></td>
        <td>${aa.molecular_weight.toFixed(2)}</td>
        <td>${aa.hydropathy > 0 ? "+" : ""}${aa.hydropathy.toFixed(1)}</td>
        <td>${codonPills}</td>
        <td>${aa.degeneracy}-fold</td>
      `;

      const selectAa = () => {
        if (aa.codons.length > 0) {
          selectCodon(aa.codons[0]);
          const inspPanel = document.getElementById("codonInspectorPanel");
          if (inspPanel) inspPanel.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      };

      tr.addEventListener("click", selectAa);
      tr.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectAa();
        }
      });

      tbody.appendChild(tr);
    });
  }

  function ensureCodonExplorerReady() {
    setupCodonExplorerEvents();
    if (!document.getElementById("geneticCodeGrid").children.length) {
      renderGeneticCodeGrid();
      renderAminoAcidsTable();
      inspectCodon(selectedCodonKey);
    }
    if (!_codonsBackendSynced) {
      syncCodonReferenceDataFromBackend();
    }
  }

  // Lazy-loaded, deduplicated, session-cached sync with backend when Codons tab opens
  async function syncCodonReferenceDataFromBackend() {
    if (_codonsBackendSynced) return;
    try {
      const [codonsData, aasData] = await Promise.all([
        fetchJsonCached(`${API_URL}/api/v1/codons`),
        fetchJsonCached(`${API_URL}/api/v1/amino-acids`),
      ]);
      if (codonsData && codonsData.codons && aasData && aasData.amino_acids) {
        _codonsBackendSynced = true;
        allCodonsData = codonsData.codons;
        geneticGridData = codonsData.grid;
        allAminoAcidsData = aasData.amino_acids;
        renderGeneticCodeGrid();
        renderAminoAcidsTable();
        inspectCodon(selectedCodonKey);
      }
    } catch (e) {
      // Offline fallback already loaded via EMBEDDED_CODON_DATA
    }
  }

  // =========================================================================
  // 8. M-EXPORT: File Download Helpers & Event Listeners
  // =========================================================================

  function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  async function downloadExportFile(endpoint, payload, fallbackFilename) {
    try {
      const response = await fetch(`${API_URL}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        alert(`Export failed: ${errData.detail || response.statusText}`);
        return;
      }

      const blob = await response.blob();
      let filename = fallbackFilename;
      const disposition = response.headers.get("Content-Disposition");
      if (disposition && disposition.includes("filename=")) {
        const match = disposition.match(/filename="?([^";]+)"?/);
        if (match && match[1]) filename = match[1];
      }
      downloadBlob(blob, filename);
    } catch (err) {
      alert(`Export request failed: ${err.message}`);
    }
  }

  function downloadCanvasImage(canvasId, fallbackFilename) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) {
      alert("Canvas element not found.");
      return;
    }

    // If composition chart was hidden, re-render it before export
    if (canvasId === "compositionChart" && currentSequenceDetail) {
      drawCompositionChart(currentSequenceDetail.base_counts);
    } else if (canvasId === "gcChart" && lastResults) {
      drawGcChart(lastResults);
    }

    canvas.toBlob((blob) => {
      if (blob) {
        downloadBlob(blob, fallbackFilename);
      } else {
        alert("Could not render chart image for download.");
      }
    }, "image/png");
  }

  function getCanvasDataUrlSafe(canvasId) {
    try {
      const canvas = document.getElementById(canvasId);
      if (canvas && canvas.width > 0 && canvas.height > 0) {
        return canvas.toDataURL("image/png");
      }
    } catch (e) {
      // Ignore security or render errors
    }
    return null;
  }

  async function downloadCompleteZipBundle(customPayload = {}, fallbackName = "sutra_complete_export.zip") {
    const images = {};
    const gcImg = getCanvasDataUrlSafe("gcChart");
    if (gcImg) images["gc_content.png"] = gcImg;

    const compImg = getCanvasDataUrlSafe("compositionChart");
    if (compImg) images["nucleotide_composition.png"] = compImg;

    const payload = {
      images: images,
      ...customPayload,
    };

    await downloadExportFile("/api/v1/export/analysis/zip", payload, fallbackName);
  }

  // Wire Export Event Listeners
  const exportBatchCsvBtn = document.getElementById("exportBatchCsvBtn");
  if (exportBatchCsvBtn) {
    exportBatchCsvBtn.addEventListener("click", () => {
      if (!lastResults || !lastResults.length) {
        alert("No batch analysis results to export.");
        return;
      }
      downloadExportFile("/api/v1/export/batch/csv", lastResults, "sutra_batch_summary.csv");
    });
  }

  const exportBatchZipBtn = document.getElementById("exportBatchZipBtn");
  if (exportBatchZipBtn) {
    exportBatchZipBtn.addEventListener("click", () => {
      if (!lastResults || !lastResults.length) {
        alert("No batch analysis results to export.");
        return;
      }
      downloadCompleteZipBundle({ batch_results: lastResults }, "sutra_batch_bundle.zip");
    });
  }

  const exportGcChartPngBtn = document.getElementById("exportGcChartPngBtn");
  if (exportGcChartPngBtn) {
    exportGcChartPngBtn.addEventListener("click", () => {
      if (!lastResults || !lastResults.length) {
        alert("No GC content chart to export.");
        return;
      }
      downloadCanvasImage("gcChart", "sutra_gc_content.png");
    });
  }

  const exportCompChartPngBtn = document.getElementById("exportCompChartPngBtn");
  if (exportCompChartPngBtn) {
    exportCompChartPngBtn.addEventListener("click", () => {
      if (!currentSequenceDetail) {
        alert("No nucleotide composition chart to export.");
        return;
      }
      const seqId = currentSequenceDetail.sequence_id || "sequence";
      downloadCanvasImage("compositionChart", `sutra_${seqId}_composition.png`);
    });
  }

  const exportDetailJsonBtn = document.getElementById("exportDetailJsonBtn");
  if (exportDetailJsonBtn) {
    exportDetailJsonBtn.addEventListener("click", () => {
      if (!currentSequenceDetail) {
        alert("No sequence analysis detail to export.");
        return;
      }
      const seqId = currentSequenceDetail.sequence_id || "sequence";
      downloadExportFile("/api/v1/export/analysis/json", currentSequenceDetail, `sutra_${seqId}_analysis.json`);
    });
  }

  const exportDetailTxtBtn = document.getElementById("exportDetailTxtBtn");
  if (exportDetailTxtBtn) {
    exportDetailTxtBtn.addEventListener("click", () => {
      if (!currentSequenceDetail) {
        alert("No sequence analysis detail to export.");
        return;
      }
      const seqId = currentSequenceDetail.sequence_id || "sequence";
      downloadExportFile("/api/v1/export/analysis/text", currentSequenceDetail, `sutra_${seqId}_report.txt`);
    });
  }

  const exportDetailZipBtn = document.getElementById("exportDetailZipBtn");
  if (exportDetailZipBtn) {
    exportDetailZipBtn.addEventListener("click", () => {
      if (!currentSequenceDetail) {
        alert("No sequence analysis detail to export.");
        return;
      }
      const seqId = currentSequenceDetail.sequence_id || "sequence";
      downloadCompleteZipBundle(
        {
          detail: currentSequenceDetail,
          batch_results: lastResults,
          comparison: lastCompareResult,
        },
        `sutra_${seqId}_bundle.zip`
      );
    });
  }

  const exportCompareJsonBtn = document.getElementById("exportCompareJsonBtn");
  if (exportCompareJsonBtn) {
    exportCompareJsonBtn.addEventListener("click", () => {
      if (!lastCompareResult) {
        alert("No comparison results to export.");
        return;
      }
      const seqA = lastCompareResult.sequence_a_id || "A";
      const seqB = lastCompareResult.sequence_b_id || "B";
      downloadExportFile("/api/v1/export/compare/json", lastCompareResult, `sutra_compare_${seqA}_vs_${seqB}.json`);
    });
  }

  const exportCompareTxtBtn = document.getElementById("exportCompareTxtBtn");
  if (exportCompareTxtBtn) {
    exportCompareTxtBtn.addEventListener("click", () => {
      if (!lastCompareResult) {
        alert("No comparison results to export.");
        return;
      }
      const seqA = lastCompareResult.sequence_a_id || "A";
      const seqB = lastCompareResult.sequence_b_id || "B";
      downloadExportFile("/api/v1/export/compare/text", lastCompareResult, `sutra_compare_${seqA}_vs_${seqB}.txt`);
    });
  }

  const exportCompareZipBtn = document.getElementById("exportCompareZipBtn");
  if (exportCompareZipBtn) {
    exportCompareZipBtn.addEventListener("click", () => {
      if (!lastCompareResult) {
        alert("No comparison results to export.");
        return;
      }
      const seqA = lastCompareResult.sequence_a_id || "A";
      const seqB = lastCompareResult.sequence_b_id || "B";
      downloadCompleteZipBundle(
        { comparison: lastCompareResult },
        `sutra_compare_${seqA}_vs_${seqB}_bundle.zip`
      );
    });
  }

  // =========================================================================
  // 8b. M-RNA: Central Dogma / RNA Controller
  // =========================================================================

  let rnaInputMode = "paste"; // "paste" | "fasta"
  let rnaSelectedFile = null;
  let rnaParsedSeqs = [];
  let lastRnaResult = null;
  let selectedRnaCodon = null;

  const rnaModePasteBtn = document.getElementById("rnaModePasteBtn");
  const rnaModeFastaBtn = document.getElementById("rnaModeFastaBtn");
  const rnaPanelPaste = document.getElementById("rnaPanelPaste");
  const rnaPanelFasta = document.getElementById("rnaPanelFasta");
  const rnaDropZone = document.getElementById("rnaDropZone");
  const rnaFileInput = document.getElementById("rnaFileInput");
  const rnaFileBadge = document.getElementById("rnaFileBadge");
  const rnaFastaSeqSelectGroup = document.getElementById("rnaFastaSeqSelectGroup");
  const rnaFastaSeqSelect = document.getElementById("rnaFastaSeqSelect");
  const rnaDnaInput = document.getElementById("rnaDnaInput");
  const rnaPasteSeqId = document.getElementById("rnaPasteSeqId");
  const rnaStrandSelect = document.getElementById("rnaStrandSelect");
  const rnaFrameSelect = document.getElementById("rnaFrameSelect");
  const rnaRegionStart = document.getElementById("rnaRegionStart");
  const rnaRegionEnd = document.getElementById("rnaRegionEnd");
  const rnaStopAtFirstStop = document.getElementById("rnaStopAtFirstStop");
  const rnaIncludeStop = document.getElementById("rnaIncludeStop");
  const rnaLoadSampleBtn = document.getElementById("rnaLoadSampleBtn");
  const rnaRunBtn = document.getElementById("rnaRunBtn");
  const rnaStatus = document.getElementById("rnaStatus");
  const rnaError = document.getElementById("rnaError");
  const rnaWarnings = document.getElementById("rnaWarnings");
  const rnaResultsCard = document.getElementById("rnaResultsCard");
  const rnaOpenInExplorerBtn = document.getElementById("rnaOpenInExplorerBtn");
  const exportRnaJsonBtn = document.getElementById("exportRnaJsonBtn");
  const exportRnaTxtBtn = document.getElementById("exportRnaTxtBtn");

  function setRnaInputMode(mode) {
    rnaInputMode = mode;
    const isFasta = mode === "fasta";
    if (rnaModePasteBtn) {
      rnaModePasteBtn.classList.toggle("active", !isFasta);
      rnaModePasteBtn.setAttribute("aria-selected", !isFasta ? "true" : "false");
    }
    if (rnaModeFastaBtn) {
      rnaModeFastaBtn.classList.toggle("active", isFasta);
      rnaModeFastaBtn.setAttribute("aria-selected", isFasta ? "true" : "false");
    }
    if (rnaPanelPaste) rnaPanelPaste.style.display = isFasta ? "none" : "block";
    if (rnaPanelFasta) rnaPanelFasta.style.display = isFasta ? "block" : "none";
    if (rnaError) rnaError.textContent = "";
  }

  if (rnaModePasteBtn && rnaModeFastaBtn) {
    rnaModePasteBtn.addEventListener("click", () => setRnaInputMode("paste"));
    rnaModeFastaBtn.addEventListener("click", () => setRnaInputMode("fasta"));
  }

  async function handleRnaFileSelected(file) {
    if (!file) return;
    rnaSelectedFile = file;
    if (rnaFileBadge) {
      rnaFileBadge.className = "file-summary-badge";
      rnaFileBadge.textContent = `Reading ${file.name}...`;
    }
    try {
      const seqs = await parseFastaFile(file);
      rnaParsedSeqs = seqs;
      if (!seqs.length) {
        if (rnaFileBadge) rnaFileBadge.textContent = `No FASTA sequences found in ${file.name}`;
        if (rnaFastaSeqSelectGroup) rnaFastaSeqSelectGroup.style.display = "none";
        return;
      }
      if (rnaFileBadge) {
        rnaFileBadge.className = "file-summary-badge ready";
        rnaFileBadge.textContent = `${file.name} — ${seqs.length} sequence(s) detected`;
      }
      if (rnaFastaSeqSelect && rnaFastaSeqSelectGroup) {
        rnaFastaSeqSelect.innerHTML = "";
        seqs.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.id;
          opt.textContent = `${s.id} (${s.seq.length} nt)${s.description ? " — " + s.description.slice(0, 45) : ""}`;
          rnaFastaSeqSelect.appendChild(opt);
        });
        rnaFastaSeqSelectGroup.style.display = seqs.length > 0 ? "flex" : "none";
      }
    } catch (err) {
      if (rnaFileBadge) rnaFileBadge.textContent = `Error reading ${file.name}: ${err.message}`;
    }
  }

  if (rnaFileInput && rnaDropZone) {
    rnaFileInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) handleRnaFileSelected(e.target.files[0]);
    });
    rnaDropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      rnaDropZone.classList.add("dragover");
    });
    rnaDropZone.addEventListener("dragleave", () => rnaDropZone.classList.remove("dragover"));
    rnaDropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      rnaDropZone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files.length > 0) handleRnaFileSelected(e.dataTransfer.files[0]);
    });
  }

  if (rnaLoadSampleBtn) {
    rnaLoadSampleBtn.addEventListener("click", () => {
      setRnaInputMode("paste");
      if (rnaDnaInput) rnaDnaInput.value = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGTAG";
      if (rnaPasteSeqId) rnaPasteSeqId.value = "INS_SIGNAL_DEMO";
      if (rnaStrandSelect) rnaStrandSelect.value = "coding";
      if (rnaFrameSelect) rnaFrameSelect.value = "1";
      if (rnaRegionStart) rnaRegionStart.value = "";
      if (rnaRegionEnd) rnaRegionEnd.value = "";
    });
  }

  if (rnaRunBtn) {
    rnaRunBtn.addEventListener("click", async () => {
      if (rnaError) rnaError.textContent = "";
      if (rnaWarnings) rnaWarnings.textContent = "";
      if (rnaResultsCard) rnaResultsCard.style.display = "none";

      const formData = new FormData();
      if (rnaInputMode === "fasta") {
        if (!rnaSelectedFile) {
          if (rnaError) rnaError.textContent = "Please select a DNA FASTA file.";
          return;
        }
        formData.append("file", rnaSelectedFile);
        if (rnaFastaSeqSelect && rnaFastaSeqSelect.value) {
          formData.append("sequence_id", rnaFastaSeqSelect.value);
        }
      } else {
        const rawSeq = rnaDnaInput ? rnaDnaInput.value.trim() : "";
        if (!rawSeq) {
          if (rnaError) rnaError.textContent = "Please enter a DNA sequence.";
          return;
        }
        formData.append("sequence", rawSeq);
        if (rnaPasteSeqId && rnaPasteSeqId.value.trim()) {
          formData.append("sequence_id", rnaPasteSeqId.value.trim());
        }
      }

      formData.append("strand", rnaStrandSelect ? rnaStrandSelect.value : "coding");
      formData.append("reading_frame", rnaFrameSelect ? rnaFrameSelect.value : "1");
      if (rnaRegionStart && rnaRegionStart.value.trim() !== "") {
        formData.append("region_start", rnaRegionStart.value.trim());
      }
      if (rnaRegionEnd && rnaRegionEnd.value.trim() !== "") {
        formData.append("region_end", rnaRegionEnd.value.trim());
      }
      formData.append("stop_at_first_stop", rnaStopAtFirstStop && rnaStopAtFirstStop.checked ? "true" : "false");
      formData.append("include_stop", rnaIncludeStop && rnaIncludeStop.checked ? "true" : "false");
      const rnaGcSel = document.getElementById("rnaGeneticCodeSelect");
      formData.append("genetic_code", (rnaGcSel && rnaGcSel.value) || "1");

      if (rnaStatus) rnaStatus.textContent = "Running Central Dogma pipeline...";
      rnaRunBtn.disabled = true;

      try {
        const response = await fetch(`${API_URL}/api/v1/rna/transcribe`, {
          method: "POST",
          body: formData,
        });
        const data = await safeParseJson(response);

        if (!response.ok) {
          if (rnaError) rnaError.textContent = `Error: ${data.detail || "Transcription failed."}`;
          if (rnaStatus) rnaStatus.textContent = "";
          return;
        }

        lastRnaResult = data;
        renderRnaResults(data);
        if (rnaStatus) rnaStatus.textContent = `Central Dogma analysis complete for ${data.sequence_id}.`;
        if (rnaResultsCard) {
          rnaResultsCard.style.display = "block";
          rnaResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      } catch (err) {
        if (rnaError) {
          rnaError.textContent = `SŪTRA backend unreachable at ${API_URL}. Ensure the FastAPI server is running (uvicorn api.main:app). (${err.message})`;
        }
        if (rnaStatus) rnaStatus.textContent = "";
      } finally {
        rnaRunBtn.disabled = false;
      }
    });
  }

  function renderRnaResults(data) {
    const title = document.getElementById("rnaResultTitle");
    const subtitle = document.getElementById("rnaResultSubtitle");
    const provBadge = document.getElementById("rnaProvenanceBadge");
    if (title) title.textContent = data.sequence_id;
    if (subtitle) {
      const reg = data.region || {};
      subtitle.textContent = `${data.strand_description} | Frame ${data.reading_frame} | Region ${reg.start}-${reg.end} of ${data.full_input_length} bp (1-based inclusive)`;
    }
    if (provBadge && data.provenance) {
      provBadge.textContent = `${data.provenance.origin_tag} • v${data.provenance.sutra_version}`;
    }

    if (rnaWarnings) {
      const warns = (data.rna_validation && data.rna_validation.warnings) || [];
      rnaWarnings.textContent = warns.length ? "Warnings: " + warns.join(" | ") : "";
    }

    const stats = data.rna_stats || {};
    const trans = data.translation || {};
    const statsGrid = document.getElementById("rnaStatsGrid");
    if (statsGrid) {
      const partialLabel = trans.partial_codon ? `${trans.partial_codon} (${trans.partial_codon_length} nt)` : "None";
      statsGrid.innerHTML = `
        <div class="stat-box"><div class="label">mRNA Length</div><div class="value">${stats.length || 0} nt</div></div>
        <div class="stat-box"><div class="label">GC%</div><div class="value">${(stats.gc_percent || 0).toFixed(2)}%</div></div>
        <div class="stat-box"><div class="label">AU%</div><div class="value">${(stats.au_percent || 0).toFixed(2)}%</div></div>
        <div class="stat-box"><div class="label">Ambiguous</div><div class="value">${stats.ambiguous_base_count || 0}</div></div>
        <div class="stat-box"><div class="label">Complete Codons</div><div class="value">${trans.total_complete_codons || 0}</div></div>
        <div class="stat-box"><div class="label">Partial Codon</div><div class="value mono" style="font-size:15px;">${partialLabel}</div></div>
        <div class="stat-box"><div class="label">Protein Length</div><div class="value">${trans.amino_acid_length || 0} aa</div></div>
      `;
    }

    const ambAlert = document.getElementById("rnaAmbiguousAlert");
    const ambList = Array.isArray(trans.ambiguous_codons) ? trans.ambiguous_codons : [];
    const ambCodonCount = trans.ambiguous_codon_count || ambList.length || 0;
    if (ambAlert) {
      if (ambCodonCount > 0) {
        const preview = ambList.slice(0, 6).map((ac) => {
          const names = Array.isArray(ac.possible_amino_acid_names) ? ac.possible_amino_acid_names : [];
          const aas = Array.isArray(ac.possible_amino_acids) ? ac.possible_amino_acids : [];
          const poss = aas.map((code, i) => `${code}${names[i] ? ` (${names[i]})` : ""}`).join(", ");
          return `<strong>${escHtml(ac.rna_codon || "")}</strong> (codon #${escHtml(ac.codon_index)}, nt ${escHtml(ac.nt_start)}–${escHtml(ac.nt_end)}) → possible ${escHtml(poss || "X")}`;
        }).join(" &middot; ");
        const extra = ambList.length > 6 ? ` &middot; +${escHtml(ambList.length - 6)} more` : "";
        ambAlert.style.display = "flex";
        ambAlert.innerHTML = `<span class="ambiguous-codon-badge">Ambiguous codon detected</span><div><strong>${escHtml(ambCodonCount)}</strong> codon(s) contain IUPAC ambiguity codes and translate conservatively as <code>X</code>.${preview ? `<div style="margin-top:3px;">${preview}${extra}</div>` : ""}</div>`;
      } else {
        ambAlert.style.display = "none";
        ambAlert.innerHTML = "";
      }
    }

    // RNA Base Composition Bar
    const std = stats.standard_base_counts || { A: 0, U: 0, G: 0, C: 0 };
    const totalLen = stats.length || 0;
    const ambCount = stats.ambiguous_base_count || 0;
    const compSummary = document.getElementById("rnaCompSummaryText");
    if (compSummary) {
      compSummary.textContent = `A:${std.A}  U:${std.U}  G:${std.G}  C:${std.C}${ambCount ? `  Ambig:${ambCount}` : ""}`;
    }
    const bar = document.getElementById("rnaBaseBar");
    if (bar && totalLen > 0) {
      bar.innerHTML = `
        <div class="rna-base-seg-A" style="width:${(std.A / totalLen) * 100}%;" title="A: ${std.A}"></div>
        <div class="rna-base-seg-U" style="width:${(std.U / totalLen) * 100}%;" title="U: ${std.U}"></div>
        <div class="rna-base-seg-G" style="width:${(std.G / totalLen) * 100}%;" title="G: ${std.G}"></div>
        <div class="rna-base-seg-C" style="width:${(std.C / totalLen) * 100}%;" title="C: ${std.C}"></div>
        <div class="rna-base-seg-AMB" style="width:${(ambCount / totalLen) * 100}%;" title="Ambiguous: ${ambCount}"></div>
      `;
    } else if (bar) {
      bar.innerHTML = "";
    }
    const legend = document.getElementById("rnaBaseLegend");
    if (legend) {
      legend.innerHTML = `
        <span><span class="legend-swatch" style="background:#27ae60;"></span> A: <strong>${std.A}</strong></span>
        <span><span class="legend-swatch" style="background:#8e44ad;"></span> U: <strong>${std.U}</strong></span>
        <span><span class="legend-swatch" style="background:#2980b9;"></span> G: <strong>${std.G}</strong></span>
        <span><span class="legend-swatch" style="background:#f39c12;"></span> C: <strong>${std.C}</strong></span>
        ${ambCount ? `<span><span class="legend-swatch" style="background:#94a3b8;"></span> Ambiguous: <strong>${ambCount}</strong></span>` : ""}
      `;
    }

    // Track Note
    const trackNote = document.getElementById("rnaTrackNote");
    if (trackNote) {
      const strandNote = data.strand === "template"
        ? "Template input was reverse-complemented (IUPAC-aware) to derive the 5'→3' coding DNA track shown below. "
        : "";
      const coordNote = "Codon coordinates (nt_start–nt_end) are 1-based inclusive relative to the transcribed 5'→3' mRNA sequence.";
      trackNote.textContent = strandNote + coordNote;
    }

    const fallback = document.getElementById("rnaTrackFallbackMsg");
    const inspector = document.getElementById("rnaCodonInspector");
    const trackContainer = document.getElementById("rnaAlignedTrack");

    if (!data.codon_track_included) {
      if (fallback) {
        fallback.style.display = "block";
        fallback.textContent = `Aligned codon track is omitted because the sequence exceeds ${data.codon_track_limit} codons (${trans.total_complete_codons} codons). Summary statistics and full sequences remain available below.`;
      }
      if (inspector) inspector.style.display = "none";
      if (trackContainer) trackContainer.innerHTML = "";
    } else if (!data.codon_track || data.codon_track.length === 0) {
      if (fallback) {
        fallback.style.display = "block";
        fallback.textContent = "No complete 3-base codons available in the selected reading frame.";
      }
      if (inspector) inspector.style.display = "none";
      if (trackContainer) trackContainer.innerHTML = "";
    } else {
      if (fallback) fallback.style.display = "none";
      renderRnaAlignedTrack(data.codon_track);
    }

    // Full sequences
    const codingBlock = document.getElementById("rnaCodingDnaBlock");
    const mrnaBlock = document.getElementById("rnaMrnaBlock");
    const proteinBlock = document.getElementById("rnaProteinBlock");
    if (codingBlock) codingBlock.textContent = data.coding_dna_sequence || "";
    if (mrnaBlock) mrnaBlock.textContent = data.mrna_sequence || "";
    if (proteinBlock) proteinBlock.textContent = data.protein_sequence || "(empty — stop codon at start or no complete codons)";

    // Provenance & assumptions
    const prov = data.provenance || {};
    const provMeta = document.getElementById("rnaProvenanceMeta");
    if (provMeta) {
      provMeta.innerHTML = `<strong>Source:</strong> ${escHtml(prov.source || "unknown")} &nbsp;|&nbsp; <strong>Origin:</strong> <code>${escHtml(prov.origin_tag || "computed-by-SUTRA")}</code> &nbsp;|&nbsp; <strong>Genetic Code:</strong> ${escHtml(prov.genetic_code || "")} &nbsp;|&nbsp; <strong>Strand Policy:</strong> ${escHtml(prov.strand_policy || "")}`;
    }
    const assumptionsList = document.getElementById("rnaAssumptionsList");
    if (assumptionsList) {
      assumptionsList.innerHTML = "";
      (prov.assumptions || []).forEach((a) => {
        const li = document.createElement("li");
        li.textContent = a;
        assumptionsList.appendChild(li);
      });
    }
    const limText = document.getElementById("rnaLimitationsText");
    if (limText) limText.textContent = `Limitations: ${prov.limitations || ""}`;
  }

  function renderRnaAlignedTrack(codons) {
    const container = document.getElementById("rnaAlignedTrack");
    if (!container) return;
    container.innerHTML = "";

    const CODONS_PER_ROW = 12;
    let firstSelectedEl = null;

    for (let start = 0; start < codons.length; start += CODONS_PER_ROW) {
      const slice = codons.slice(start, start + CODONS_PER_ROW);
      const chunk = document.createElement("div");
      chunk.className = "rna-track-chunk";

      const labels = document.createElement("div");
      labels.className = "rna-track-labels";
      labels.innerHTML = `
        <span style="height:14px; font-size:12px; color:var(--text-muted);">Codon #</span>
        <span>DNA (5'→3')</span>
        <span style="color:var(--text-accent-sky);">mRNA (5'→3')</span>
        <span style="color:var(--text-accent-emerald);">Protein</span>
      `;
      chunk.appendChild(labels);

      const row = document.createElement("div");
      row.className = "rna-codon-row";

      slice.forEach((c) => {
        const col = document.createElement("div");
        col.className = "rna-codon-col";
        if (c.is_start) col.classList.add("is-start");
        if (c.is_stop) col.classList.add("is-stop");
        if (c.is_ambiguous) col.classList.add("is-ambiguous");
        if (c.beyond_stop) col.classList.add("beyond-stop");

        col.setAttribute("role", "button");
        col.setAttribute("tabindex", "0");
        col.setAttribute(
          "aria-label",
          `Codon ${c.codon_index} (${c.nt_start}-${c.nt_end}): DNA ${c.dna_codon}, mRNA ${c.rna_codon}, ${c.amino_acid_name}`
        );

        col.innerHTML = `
          <span class="rc-idx">${escHtml(c.codon_index)}</span>
          <span class="rc-dna">${escHtml(c.dna_codon)}</span>
          <span class="rc-rna">${escHtml(c.rna_codon)}</span>
          <span class="rc-aa">${escHtml(c.amino_acid_code3)}</span>
        `;

        const activate = () => {
          container.querySelectorAll(".rna-codon-col.selected").forEach((el) => el.classList.remove("selected"));
          col.classList.add("selected");
          inspectRnaCodon(c);
        };

        col.addEventListener("click", activate);
        col.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activate();
          }
        });

        if (!firstSelectedEl) firstSelectedEl = { el: col, codon: c };
        row.appendChild(col);
      });

      chunk.appendChild(row);
      container.appendChild(chunk);
    }

    if (firstSelectedEl) {
      firstSelectedEl.el.classList.add("selected");
      inspectRnaCodon(firstSelectedEl.codon);
    }
  }

  function inspectRnaCodon(c) {
    selectedRnaCodon = c;
    const panel = document.getElementById("rnaCodonInspector");
    if (panel) panel.style.display = "block";

    const inspDna = document.getElementById("rnaInspDna");
    const inspRna = document.getElementById("rnaInspRna");
    const inspAa = document.getElementById("rnaInspAa");
    const inspBadge = document.getElementById("rnaInspBadge");
    const inspMeta = document.getElementById("rnaInspMeta");

    if (inspDna) inspDna.textContent = c.dna_codon;
    if (inspRna) inspRna.textContent = c.rna_codon;
    if (inspAa) inspAa.textContent = `${c.amino_acid_name} (${c.amino_acid_code3} / ${c.amino_acid_code})`;

    if (inspBadge) {
      if (c.is_start) {
        inspBadge.style.display = "inline-block";
        inspBadge.className = "codon-badge-start";
        inspBadge.textContent = "START";
      } else if (c.is_stop) {
        inspBadge.style.display = "inline-block";
        inspBadge.className = "codon-badge-stop";
        inspBadge.textContent = `STOP (${c.stop_name || "Termination"})`;
      } else if (c.is_ambiguous) {
        inspBadge.style.display = "inline-block";
        inspBadge.className = "codon-badge-stop";
        inspBadge.style.background = "#d97706";
        inspBadge.textContent = "AMBIGUOUS";
      } else {
        inspBadge.style.display = "none";
      }
    }

    if (inspMeta) {
      const beyondNote = c.beyond_stop ? " • <em>After first stop codon (not translated under stop-at-first-stop policy)</em>" : "";
      let ambDetail = "";
      if (c.is_ambiguous && Array.isArray(c.possible_amino_acids) && c.possible_amino_acids.length) {
        const names = Array.isArray(c.possible_amino_acid_names) ? c.possible_amino_acid_names : [];
        const aaList = c.possible_amino_acids.map((code, i) => `${code}${names[i] ? ` / ${names[i]}` : ""}`).join(", ");
        const codonList = Array.isArray(c.possible_codons) ? c.possible_codons.slice(0, 8).join(", ") : "";
        const moreC = Array.isArray(c.possible_codons) && c.possible_codons.length > 8 ? ` (+${c.possible_codons.length - 8})` : "";
        ambDetail = ` &nbsp;|&nbsp; <strong>Ambiguous codon detected:</strong> possible ${escHtml(aaList)}${codonList ? ` from [${escHtml(codonList + moreC)}]` : ""}`;
      }
      inspMeta.innerHTML = `<strong>Codon #${escHtml(c.codon_index)}</strong> &nbsp;|&nbsp; mRNA positions <strong>${escHtml(c.nt_start)}–${escHtml(c.nt_end)}</strong> (1-based inclusive) &nbsp;|&nbsp; Group: ${escHtml(c.chemical_group_label)} &nbsp;|&nbsp; Degeneracy: ${c.degeneracy ? `${escHtml(c.degeneracy)}-fold` : "N/A"}${ambDetail}${beyondNote}`;
    }

    if (rnaOpenInExplorerBtn) {
      rnaOpenInExplorerBtn.disabled = !!c.is_ambiguous;
    }
  }

  if (rnaOpenInExplorerBtn) {
    rnaOpenInExplorerBtn.addEventListener("click", () => {
      if (!selectedRnaCodon || selectedRnaCodon.is_ambiguous) return;
      switchView("codons");
      selectCodon(selectedRnaCodon.dna_codon);
    });
  }

  function formatRnaReportText(data) {
    const prov = data.provenance || {};
    const stats = data.rna_stats || {};
    const trans = data.translation || {};
    const reg = data.region || {};
    const lines = [
      "======================================================================",
      "SUTRA RNA & CENTRAL DOGMA REPORT",
      "======================================================================",
      `Generated: ${prov.generated_at || new Date().toISOString()}`,
      `SUTRA version: ${prov.sutra_version || ""}`,
      `Origin tag: ${prov.origin_tag || "computed-by-SUTRA"}`,
      `Source: ${prov.source || "unknown"}`,
      `Sequence ID: ${data.sequence_id}`,
      `Strand policy: ${data.strand_description}`,
      `Region (1-based inclusive, input DNA): ${reg.start}-${reg.end} (${reg.length} bp of ${data.full_input_length} bp)`,
      `Reading frame: ${data.reading_frame}`,
      `Genetic code: ${prov.genetic_code || ""}`,
      "",
      "-- RNA COMPOSITION (unambiguous denominator) --",
      `Length: ${stats.length} nt`,
      `Base counts: ${JSON.stringify(stats.base_counts || {})}`,
      `GC%: ${(stats.gc_percent || 0).toFixed(4)}%`,
      `AU%: ${(stats.au_percent || 0).toFixed(4)}%`,
      `Ambiguous bases: ${stats.ambiguous_base_count || 0}`,
      "",
      "-- TRANSLATION SUMMARY --",
      `Complete codons: ${trans.total_complete_codons}`,
      `Partial codon excluded: ${trans.partial_codon || "None"}`,
      `Terminated at stop: ${trans.terminated_at_stop} (${trans.stop_codon || "N/A"})`,
      `Protein length: ${trans.amino_acid_length} aa`,
      "",
      "-- SEQUENCES --",
      `Coding DNA (5'->3'): ${data.coding_dna_sequence}`,
      `mRNA (5'->3'): ${data.mrna_sequence}`,
      `Protein: ${data.protein_sequence}`,
      "",
      "-- ASSUMPTIONS --",
      ...(prov.assumptions || []).map((a) => `  - ${a}`),
      "",
      "-- LIMITATIONS --",
      `  ${prov.limitations || ""}`,
      "======================================================================",
    ];
    return lines.join("\n");
  }

  if (exportRnaJsonBtn) {
    exportRnaJsonBtn.addEventListener("click", () => {
      if (!lastRnaResult) return;
      const safeId = (lastRnaResult.sequence_id || "rna").replace(/[^a-zA-Z0-9_.-]/g, "_");
      const blob = new Blob([JSON.stringify(lastRnaResult, null, 2)], { type: "application/json" });
      downloadBlob(blob, `sutra_${safeId}_central_dogma.json`);
    });
  }

  if (exportRnaTxtBtn) {
    exportRnaTxtBtn.addEventListener("click", () => {
      if (!lastRnaResult) return;
      const safeId = (lastRnaResult.sequence_id || "rna").replace(/[^a-zA-Z0-9_.-]/g, "_");
      const blob = new Blob([formatRnaReportText(lastRnaResult)], { type: "text/plain;charset=utf-8" });
      downloadBlob(blob, `sutra_${safeId}_central_dogma.txt`);
    });
  }

  // =========================================================================
  // 8c. M-MUTATION-LAB: Mutation Lab Controller
  // =========================================================================

  let mutMode = "edit"; // "edit" | "pair"
  let mutSrcMode = "paste"; // "paste" | "fasta"
  let mutWtFile = null;
  let mutMutFile = null;
  let lastMutResult = null;

  const mutModeEditBtn = document.getElementById("mutModeEditBtn");
  const mutModePairBtn = document.getElementById("mutModePairBtn");
  const mutSrcPasteBtn = document.getElementById("mutSrcPasteBtn");
  const mutSrcFastaBtn = document.getElementById("mutSrcFastaBtn");
  const mutWtPastePanel = document.getElementById("mutWtPastePanel");
  const mutWtFastaPanel = document.getElementById("mutWtFastaPanel");
  const mutEditControlsPanel = document.getElementById("mutEditControlsPanel");
  const mutPairControlsPanel = document.getElementById("mutPairControlsPanel");
  const mutWtDropZone = document.getElementById("mutWtDropZone");
  const mutWtFileInput = document.getElementById("mutWtFileInput");
  const mutWtFileBadge = document.getElementById("mutWtFileBadge");
  const mutWtSeqSelectGroup = document.getElementById("mutWtSeqSelectGroup");
  const mutWtSeqSelect = document.getElementById("mutWtSeqSelect");
  const mutMutFileInput = document.getElementById("mutMutFileInput");
  const mutMutFileBadge = document.getElementById("mutMutFileBadge");
  const mutWtInput = document.getElementById("mutWtInput");
  const mutWtSeqId = document.getElementById("mutWtSeqId");
  const mutMutInput = document.getElementById("mutMutInput");
  const mutStrandSelect = document.getElementById("mutStrandSelect");
  const mutFrameSelect = document.getElementById("mutFrameSelect");
  const mutRegionStart = document.getElementById("mutRegionStart");
  const mutRegionEnd = document.getElementById("mutRegionEnd");
  const mutEditType = document.getElementById("mutEditType");
  const mutEditPosition = document.getElementById("mutEditPosition");
  const mutAltBases = document.getElementById("mutAltBases");
  const mutRefBases = document.getElementById("mutRefBases");
  const mutDeleteLength = document.getElementById("mutDeleteLength");
  const mutAltBasesGroup = document.getElementById("mutAltBasesGroup");
  const mutRefBasesGroup = document.getElementById("mutRefBasesGroup");
  const mutDelLenGroup = document.getElementById("mutDelLenGroup");
  const mutLoadSampleBtn = document.getElementById("mutLoadSampleBtn");
  const mutRunBtn = document.getElementById("mutRunBtn");
  const mutStatus = document.getElementById("mutStatus");
  const mutError = document.getElementById("mutError");
  const mutWarnings = document.getElementById("mutWarnings");
  const mutResultsCard = document.getElementById("mutResultsCard");
  const exportMutJsonBtn = document.getElementById("exportMutJsonBtn");
  const exportMutTxtBtn = document.getElementById("exportMutTxtBtn");

  function setMutMode(mode) {
    mutMode = mode;
    const isPair = mode === "pair";
    if (mutModeEditBtn) {
      mutModeEditBtn.classList.toggle("active", !isPair);
      mutModeEditBtn.setAttribute("aria-selected", !isPair ? "true" : "false");
    }
    if (mutModePairBtn) {
      mutModePairBtn.classList.toggle("active", isPair);
      mutModePairBtn.setAttribute("aria-selected", isPair ? "true" : "false");
    }
    if (mutEditControlsPanel) mutEditControlsPanel.style.display = isPair ? "none" : "block";
    if (mutPairControlsPanel) mutPairControlsPanel.style.display = isPair ? "block" : "none";
    if (mutError) mutError.textContent = "";
  }

  function setMutSrcMode(mode) {
    mutSrcMode = mode;
    const isFasta = mode === "fasta";
    if (mutSrcPasteBtn) {
      mutSrcPasteBtn.classList.toggle("active", !isFasta);
      mutSrcPasteBtn.setAttribute("aria-selected", !isFasta ? "true" : "false");
    }
    if (mutSrcFastaBtn) {
      mutSrcFastaBtn.classList.toggle("active", isFasta);
      mutSrcFastaBtn.setAttribute("aria-selected", isFasta ? "true" : "false");
    }
    if (mutWtPastePanel) mutWtPastePanel.style.display = isFasta ? "none" : "block";
    if (mutWtFastaPanel) mutWtFastaPanel.style.display = isFasta ? "block" : "none";
  }

  function syncMutEditFields() {
    if (!mutEditType) return;
    const et = mutEditType.value;
    if (mutAltBasesGroup) mutAltBasesGroup.style.display = et === "deletion" ? "none" : "flex";
    if (mutRefBasesGroup) mutRefBasesGroup.style.display = et === "insertion" ? "none" : "flex";
    if (mutDelLenGroup) mutDelLenGroup.style.display = et === "deletion" ? "flex" : "none";
  }

  if (mutModeEditBtn && mutModePairBtn) {
    mutModeEditBtn.addEventListener("click", () => setMutMode("edit"));
    mutModePairBtn.addEventListener("click", () => setMutMode("pair"));
  }
  if (mutSrcPasteBtn && mutSrcFastaBtn) {
    mutSrcPasteBtn.addEventListener("click", () => setMutSrcMode("paste"));
    mutSrcFastaBtn.addEventListener("click", () => setMutSrcMode("fasta"));
  }
  if (mutEditType) {
    mutEditType.addEventListener("change", syncMutEditFields);
    syncMutEditFields();
  }

  async function handleMutWtFile(file) {
    if (!file) return;
    mutWtFile = file;
    if (mutWtFileBadge) {
      mutWtFileBadge.className = "file-summary-badge";
      mutWtFileBadge.textContent = `Reading ${file.name}...`;
    }
    try {
      const seqs = await parseFastaFile(file);
      if (!seqs.length) {
        if (mutWtFileBadge) mutWtFileBadge.textContent = `No FASTA sequences found in ${file.name}`;
        if (mutWtSeqSelectGroup) mutWtSeqSelectGroup.style.display = "none";
        return;
      }
      if (mutWtFileBadge) {
        mutWtFileBadge.className = "file-summary-badge ready";
        mutWtFileBadge.textContent = `${file.name} — ${seqs.length} sequence(s) detected`;
      }
      if (mutWtSeqSelect && mutWtSeqSelectGroup) {
        mutWtSeqSelect.innerHTML = "";
        seqs.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.id;
          opt.textContent = `${s.id} (${s.seq.length} nt)`;
          mutWtSeqSelect.appendChild(opt);
        });
        mutWtSeqSelectGroup.style.display = "flex";
      }
    } catch (err) {
      if (mutWtFileBadge) mutWtFileBadge.textContent = `Error reading ${file.name}: ${err.message}`;
    }
  }

  if (mutWtFileInput && mutWtDropZone) {
    mutWtFileInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) handleMutWtFile(e.target.files[0]);
    });
    mutWtDropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      mutWtDropZone.classList.add("dragover");
    });
    mutWtDropZone.addEventListener("dragleave", () => mutWtDropZone.classList.remove("dragover"));
    mutWtDropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      mutWtDropZone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files.length > 0) handleMutWtFile(e.dataTransfer.files[0]);
    });
  }

  if (mutMutFileInput) {
    mutMutFileInput.addEventListener("change", (e) => {
      if (e.target.files && e.target.files.length > 0) {
        mutMutFile = e.target.files[0];
        if (mutMutFileBadge) {
          mutMutFileBadge.className = "file-summary-badge ready";
          mutMutFileBadge.textContent = mutMutFile.name;
        }
      }
    });
  }

  if (mutLoadSampleBtn) {
    mutLoadSampleBtn.addEventListener("click", () => {
      setMutSrcMode("paste");
      setMutMode("edit");
      if (mutWtInput) mutWtInput.value = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGTAG";
      if (mutWtSeqId) mutWtSeqId.value = "INS_SHORT_DEMO";
      if (mutStrandSelect) mutStrandSelect.value = "coding";
      if (mutFrameSelect) mutFrameSelect.value = "1";
      if (mutRegionStart) mutRegionStart.value = "";
      if (mutRegionEnd) mutRegionEnd.value = "";
      if (mutEditType) mutEditType.value = "substitution";
      syncMutEditFields();
      if (mutEditPosition) mutEditPosition.value = "5";
      if (mutRefBases) mutRefBases.value = "C";
      if (mutAltBases) mutAltBases.value = "A";
    });
  }

  if (mutRunBtn) {
    mutRunBtn.addEventListener("click", async () => {
      if (mutError) mutError.textContent = "";
      if (mutWarnings) mutWarnings.textContent = "";
      if (mutResultsCard) mutResultsCard.style.display = "none";

      const formData = new FormData();
      formData.append("mode", mutMode);
      formData.append("strand", mutStrandSelect ? mutStrandSelect.value : "coding");
      formData.append("reading_frame", mutFrameSelect ? mutFrameSelect.value : "1");
      if (mutRegionStart && mutRegionStart.value.trim() !== "") formData.append("region_start", mutRegionStart.value.trim());
      if (mutRegionEnd && mutRegionEnd.value.trim() !== "") formData.append("region_end", mutRegionEnd.value.trim());

      if (mutSrcMode === "fasta") {
        if (!mutWtFile) {
          if (mutError) mutError.textContent = "Please select a wildtype FASTA file.";
          return;
        }
        formData.append("wt_file", mutWtFile);
        if (mutWtSeqSelect && mutWtSeqSelect.value) formData.append("wt_sequence_id", mutWtSeqSelect.value);
      } else {
        const wtRaw = mutWtInput ? mutWtInput.value.trim() : "";
        if (!wtRaw) {
          if (mutError) mutError.textContent = "Please enter a wildtype DNA sequence.";
          return;
        }
        formData.append("wt_sequence", wtRaw);
        if (mutWtSeqId && mutWtSeqId.value.trim()) formData.append("wt_sequence_id", mutWtSeqId.value.trim());
      }

      const mutGcSel = document.getElementById("mutGeneticCodeSelect");
      formData.append("genetic_code", (mutGcSel && mutGcSel.value) || "1");
      if (mutMode === "edit") {
        formData.append("edit_type", mutEditType ? mutEditType.value : "substitution");
        formData.append("edit_position", mutEditPosition ? mutEditPosition.value.trim() : "");
        if (mutAltBases && mutAltBases.value.trim()) formData.append("alt_bases", mutAltBases.value.trim());
        if (mutRefBases && mutRefBases.value.trim()) formData.append("ref_bases", mutRefBases.value.trim());
        if (mutDeleteLength && mutDeleteLength.value.trim()) formData.append("delete_length", mutDeleteLength.value.trim());
      } else {
        if (mutMutFile) {
          formData.append("mut_file", mutMutFile);
        } else {
          const mutRaw = mutMutInput ? mutMutInput.value.trim() : "";
          if (!mutRaw) {
            if (mutError) mutError.textContent = "Please enter a mutant DNA sequence or upload a mutant FASTA file.";
            return;
          }
          formData.append("mut_sequence", mutRaw);
        }
      }

      if (mutStatus) mutStatus.textContent = "Analyzing mutation consequence...";
      mutRunBtn.disabled = true;

      try {
        const response = await fetch(`${API_URL}/api/v1/mutation/analyze`, {
          method: "POST",
          body: formData,
        });
        const data = await safeParseJson(response);
        if (!response.ok) {
          if (mutError) mutError.textContent = `Error: ${data.detail || "Mutation analysis failed."}`;
          if (mutStatus) mutStatus.textContent = "";
          return;
        }

        lastMutResult = data;
        renderMutationResults(data);
        if (mutStatus) mutStatus.textContent = `Mutation analysis complete (${data.consequence_label}).`;
        if (mutResultsCard) {
          mutResultsCard.style.display = "block";
          mutResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      } catch (err) {
        if (mutError) {
          mutError.textContent = `SŪTRA backend unreachable at ${API_URL}. Ensure the FastAPI server is running (uvicorn api.main:app). (${err.message})`;
        }
        if (mutStatus) mutStatus.textContent = "";
      } finally {
        mutRunBtn.disabled = false;
      }
    });
  }

  function renderMutationResults(data) {
    const badge = document.getElementById("mutConsequenceBadge");
    if (badge) {
      badge.className = `mut-badge mut-badge-${data.consequence}`;
      badge.textContent = data.consequence_label || data.consequence;
    }
    const title = document.getElementById("mutResultTitle");
    if (title) title.textContent = `${data.wildtype.id} → ${data.mutant.id}`;
    const desc = document.getElementById("mutDescriptionText");
    if (desc) desc.textContent = data.description || "";
    const provBadge = document.getElementById("mutProvenanceBadge");
    if (provBadge && data.provenance) {
      provBadge.textContent = `${data.provenance.origin_tag} • v${data.provenance.sutra_version}`;
    }

    const dnaNot = document.getElementById("mutDnaNotation");
    const protNot = document.getElementById("mutProtNotation");
    const deltaChip = document.getElementById("mutDeltaChip");
    const rangeChip = document.getElementById("mutCodonRangeChip");
    if (dnaNot) dnaNot.textContent = `DNA: ${data.dna_notation}`;
    if (protNot) protNot.textContent = `Protein: ${data.protein_notation}`;
    const dNt = data.length_delta_nt >= 0 ? `+${data.length_delta_nt}` : `${data.length_delta_nt}`;
    const dAa = data.length_delta_aa >= 0 ? `+${data.length_delta_aa}` : `${data.length_delta_aa}`;
    if (deltaChip) deltaChip.textContent = `Length Delta: ${dNt} nt / ${dAa} aa`;
    if (rangeChip) {
      if (data.affected_codon_range) {
        const r = data.affected_codon_range;
        rangeChip.style.display = "inline-block";
        rangeChip.textContent = r.start_codon === r.end_codon
          ? `Codon #${r.start_codon}`
          : `Codons #${r.start_codon}–${r.end_codon}`;
      } else {
        rangeChip.style.display = "none";
      }
    }

    if (mutWarnings) {
      const warns = data.warnings || [];
      mutWarnings.textContent = warns.length ? "Warnings: " + warns.join(" | ") : "";
    }

    const statsGrid = document.getElementById("mutStatsGrid");
    if (statsGrid) {
      statsGrid.innerHTML = `
        <div class="stat-box"><div class="label">WT Length</div><div class="value">${data.wildtype.length_nt} nt</div></div>
        <div class="stat-box"><div class="label">MUT Length</div><div class="value">${data.mutant.length_nt} nt</div></div>
        <div class="stat-box"><div class="label">WT Protein</div><div class="value">${data.wildtype.protein_length_aa} aa</div></div>
        <div class="stat-box"><div class="label">MUT Protein</div><div class="value">${data.mutant.protein_length_aa} aa</div></div>
        <div class="stat-box"><div class="label">Changed Codons</div><div class="value">${data.diff_summary.changed_codon_count}</div></div>
        <div class="stat-box"><div class="label">Changed AAs</div><div class="value">${data.diff_summary.changed_aa_count}</div></div>
      `;
    }

    const extra = document.getElementById("mutExtraInfoBox");
    if (extra) {
      const notes = [];
      if (data.property_change) {
        notes.push(`<strong>Amino acid property change:</strong> ${escHtml(data.property_change.summary)}`);
      }
      if (data.frameshift_info) {
        const fi = data.frameshift_info;
        notes.push(
          `<strong>Frameshift details:</strong> Premature stop detected: <strong>${fi.premature_stop_detected ? "Yes" : "No"}</strong>` +
          (fi.mut_stop_codon ? ` (MUT stop ${escHtml(fi.mut_stop_codon)} at codon #${escHtml(fi.mut_stop_codon_index)})` : " (no downstream stop in input)")
        );
      }
      if (notes.length) {
        extra.style.display = "block";
        extra.innerHTML = notes.join("<br>");
      } else {
        extra.style.display = "none";
      }
    }

    // Aligned comparison track
    const fallback = document.getElementById("mutTrackFallbackMsg");
    const track = document.getElementById("mutAlignedTrack");
    if (!data.codon_comparison_included) {
      if (fallback) {
        fallback.style.display = "block";
        fallback.textContent = `Aligned codon comparison omitted (> ${data.codon_comparison_limit} codons). Full protein outputs remain below.`;
      }
      if (track) track.innerHTML = "";
    } else {
      if (fallback) fallback.style.display = "none";
      renderMutationTrack(data.codon_comparison || []);
    }

    const wtProt = document.getElementById("mutWtProteinBlock");
    const mutProt = document.getElementById("mutMutProteinBlock");
    if (wtProt) wtProt.textContent = data.wildtype.protein || "(empty)";
    if (mutProt) mutProt.textContent = data.mutant.protein || "(empty)";

    const prov = data.provenance || {};
    const provMeta = document.getElementById("mutProvenanceMeta");
    if (provMeta) {
      provMeta.innerHTML = `<strong>Source:</strong> ${escHtml(prov.source || "unknown")} &nbsp;|&nbsp; <strong>Origin:</strong> <code>${escHtml(prov.origin_tag || "computed-by-SUTRA")}</code> &nbsp;|&nbsp; <strong>Genetic Code:</strong> ${escHtml(prov.genetic_code || "")} &nbsp;|&nbsp; <strong>Strand:</strong> ${escHtml(prov.strand_policy || "")}`;
    }
    const list = document.getElementById("mutAssumptionsList");
    if (list) {
      list.innerHTML = "";
      (prov.assumptions || []).forEach((a) => {
        const li = document.createElement("li");
        li.textContent = a;
        list.appendChild(li);
      });
    }
  }

  function renderMutationTrack(codons) {
    const container = document.getElementById("mutAlignedTrack");
    if (!container) return;
    container.innerHTML = "";
    const PER_ROW = 10;

    for (let start = 0; start < codons.length; start += PER_ROW) {
      const slice = codons.slice(start, start + PER_ROW);
      const chunk = document.createElement("div");
      chunk.className = "rna-track-chunk";

      const labels = document.createElement("div");
      labels.className = "rna-track-labels";
      labels.style.width = "124px";
      labels.innerHTML = `
        <span style="height:14px; font-size:12px; color:var(--text-muted);">Codon #</span>
        <span style="height:17px;">WT DNA / mRNA</span>
        <span style="height:17px;">WT Protein</span>
        <span style="height:17px; color:var(--text-accent-sky);">MUT DNA / mRNA</span>
        <span style="height:17px; color:var(--text-accent-rose);">MUT Protein</span>
      `;
      chunk.appendChild(labels);

      const row = document.createElement("div");
      row.className = "rna-codon-row";
      slice.forEach((c) => {
        const col = document.createElement("div");
        col.className = "mut-codon-col";
        if (c.is_ambiguous) col.classList.add("is-ambiguous");
        else if (c.aa_changed) col.classList.add("aa-changed");
        else if (c.dna_changed) col.classList.add("dna-changed");
        col.title = `Codon ${c.codon_index}: WT ${c.wt_dna_codon}/${c.wt_rna_codon} (${c.wt_aa_code3}) vs MUT ${c.mut_dna_codon}/${c.mut_rna_codon} (${c.mut_aa_code3})`;
        col.innerHTML = `
          <span class="mc-row mc-idx">${escHtml(c.codon_index)}</span>
          <span class="mc-row mc-wt">${escHtml(c.wt_dna_codon)}/${escHtml(c.wt_rna_codon)}</span>
          <span class="mc-row mc-wt">${escHtml(c.wt_aa_code3)}</span>
          <span class="mc-row mc-mut">${escHtml(c.mut_dna_codon)}/${escHtml(c.mut_rna_codon)}</span>
          <span class="mc-row mc-mut-aa">${escHtml(c.mut_aa_code3)}</span>
        `;
        row.appendChild(col);
      });
      chunk.appendChild(row);
      container.appendChild(chunk);
    }
  }

  function formatMutationReportText(data) {
    const prov = data.provenance || {};
    const lines = [
      "======================================================================",
      "SUTRA MUTATION LAB REPORT",
      "======================================================================",
      `Generated: ${prov.generated_at || new Date().toISOString()}`,
      `SUTRA version: ${prov.sutra_version || ""}`,
      `Origin tag: ${prov.origin_tag || "computed-by-SUTRA"}`,
      `Source: ${prov.source || "unknown"}`,
      `Mode: ${data.mode} | Strand: ${data.strand} | Frame: ${data.reading_frame}`,
      "",
      `Consequence: ${data.consequence_label} (${data.consequence})`,
      `DNA notation: ${data.dna_notation}`,
      `Protein notation: ${data.protein_notation}`,
      `Length delta: ${data.length_delta_nt} nt / ${data.length_delta_aa} aa`,
      `Summary: ${data.description}`,
      "",
      "-- SEQUENCES --",
      `WT Coding DNA: ${data.wildtype.coding_dna}`,
      `WT mRNA:       ${data.wildtype.mrna}`,
      `WT Protein:    ${data.wildtype.protein}`,
      `MUT Coding DNA: ${data.mutant.coding_dna}`,
      `MUT mRNA:       ${data.mutant.mrna}`,
      `MUT Protein:    ${data.mutant.protein}`,
      "",
      "-- DISCLAIMER --",
      `  ${prov.disclaimer || ""}`,
      "",
      "-- ASSUMPTIONS --",
      ...(prov.assumptions || []).map((a) => `  - ${a}`),
      "======================================================================",
    ];
    return lines.join("\n");
  }

  if (exportMutJsonBtn) {
    exportMutJsonBtn.addEventListener("click", () => {
      if (!lastMutResult) return;
      const safeId = (lastMutResult.wildtype.id || "mut").replace(/[^a-zA-Z0-9_.-]/g, "_");
      const blob = new Blob([JSON.stringify(lastMutResult, null, 2)], { type: "application/json" });
      downloadBlob(blob, `sutra_${safeId}_mutation.json`);
    });
  }

  if (exportMutTxtBtn) {
    exportMutTxtBtn.addEventListener("click", () => {
      if (!lastMutResult) return;
      const safeId = (lastMutResult.wildtype.id || "mut").replace(/[^a-zA-Z0-9_.-]/g, "_");
      const blob = new Blob([formatMutationReportText(lastMutResult)], { type: "text/plain;charset=utf-8" });
      downloadBlob(blob, `sutra_${safeId}_mutation.txt`);
    });
  }

  // =========================================================================
  // 8b. Protein Explorer (M-PROTEIN-CHEMISTRY)
  // =========================================================================

  let protSrcMode = "paste";
  let lastProtResult = null;

  const protSrcPasteBtn = document.getElementById("protSrcPasteBtn");
  const protSrcFastaBtn = document.getElementById("protSrcFastaBtn");
  const protSrcDnaBtn = document.getElementById("protSrcDnaBtn");
  const protPastePanel = document.getElementById("protPastePanel");
  const protFastaPanel = document.getElementById("protFastaPanel");
  const protDnaPanel = document.getElementById("protDnaPanel");
  const protSeqInput = document.getElementById("protSeqInput");
  const protFastaInput = document.getElementById("protFastaInput");
  const protFastaTranslateCheck = document.getElementById("protFastaTranslateCheck");
  const protDnaInput = document.getElementById("protDnaInput");
  const protSeqIdInput = document.getElementById("protSeqIdInput");
  const protWindowInput = document.getElementById("protWindowInput");
  const protPhInput = document.getElementById("protPhInput");
  const protAnalyzeBtn = document.getElementById("protAnalyzeBtn");
  const protLoadSampleBtn = document.getElementById("protLoadSampleBtn");
  const protStatus = document.getElementById("protStatus");
  const protError = document.getElementById("protError");
  const protResultsCard = document.getElementById("protResultsCard");

  function setProtSrcMode(mode) {
    protSrcMode = mode;
    if (protSrcPasteBtn) protSrcPasteBtn.classList.toggle("active", mode === "paste");
    if (protSrcFastaBtn) protSrcFastaBtn.classList.toggle("active", mode === "fasta");
    if (protSrcDnaBtn) protSrcDnaBtn.classList.toggle("active", mode === "dna");
    if (protPastePanel) protPastePanel.style.display = mode === "paste" ? "block" : "none";
    if (protFastaPanel) protFastaPanel.style.display = mode === "fasta" ? "block" : "none";
    if (protDnaPanel) protDnaPanel.style.display = mode === "dna" ? "block" : "none";
  }

  if (protSrcPasteBtn) protSrcPasteBtn.addEventListener("click", () => setProtSrcMode("paste"));
  if (protSrcFastaBtn) protSrcFastaBtn.addEventListener("click", () => setProtSrcMode("fasta"));
  if (protSrcDnaBtn) protSrcDnaBtn.addEventListener("click", () => setProtSrcMode("dna"));

  if (protLoadSampleBtn) {
    protLoadSampleBtn.addEventListener("click", () => {
      setProtSrcMode("paste");
      if (protSeqInput) {
        protSeqInput.value = "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN";
      }
      if (protSeqIdInput) protSeqIdInput.value = "NP_000198.1";
      if (protWindowInput) protWindowInput.value = "9";
      if (protPhInput) protPhInput.value = "7.4";
    });
  }

  async function runProteinAnalysis(scrollToResults = true) {
    if (protError) protError.textContent = "";
    if (protResultsCard) protResultsCard.style.display = "none";

    const formData = new FormData();
    formData.append("window_size", protWindowInput ? protWindowInput.value.trim() || "9" : "9");
    formData.append("ph", protPhInput ? protPhInput.value.trim() || "7.4" : "7.4");
    if (protSeqIdInput && protSeqIdInput.value.trim()) {
      formData.append("sequence_id", protSeqIdInput.value.trim());
    }

    const protGcSel = document.getElementById("protGeneticCodeSelect");
    formData.append("genetic_code", (protGcSel && protGcSel.value) || "1");
    if (protSrcMode === "fasta") {
      const file = protFastaInput && protFastaInput.files ? protFastaInput.files[0] : null;
      if (!file) {
        if (protError) protError.textContent = "Please select a protein FASTA file.";
        return;
      }
      formData.append("file", file);
      if (protFastaTranslateCheck && protFastaTranslateCheck.checked) {
        formData.append("translate_dna", "true");
      }
    } else if (protSrcMode === "dna") {
      const dnaRaw = protDnaInput ? protDnaInput.value.trim() : "";
      if (!dnaRaw) {
        if (protError) protError.textContent = "Please enter a coding DNA sequence to translate.";
        return;
      }
      formData.append("dna_sequence", dnaRaw);
    } else {
      const seqRaw = protSeqInput ? protSeqInput.value.trim() : "";
      if (!seqRaw) {
        if (protError) protError.textContent = "Please enter a protein sequence.";
        return;
      }
      formData.append("sequence", seqRaw);
    }

    if (protStatus) protStatus.textContent = "Computing protein properties...";
    if (protAnalyzeBtn) protAnalyzeBtn.disabled = true;

    try {
      const response = await fetch(`${API_URL}/api/v1/protein/analyze`, {
        method: "POST",
        body: formData,
      });
      const data = await safeParseJson(response);
      if (!response.ok) {
        if (protError) protError.textContent = `Error: ${data.detail || "Protein analysis failed."}`;
        if (protStatus) protStatus.textContent = "";
        return;
      }
      lastProtResult = data;
      renderProteinResults(data);
      if (protStatus) protStatus.textContent = `Analyzed ${data.sequence_id} (${data.length} aa, ${data.molecular_weight.average_kda.toFixed(2)} kDa).`;
      if (protResultsCard) {
        protResultsCard.style.display = "block";
        if (scrollToResults) protResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (err) {
      if (protError) {
        protError.textContent = `SŪTRA backend unreachable at ${API_URL}. Ensure the FastAPI server is running. (${err.message})`;
      }
      if (protStatus) protStatus.textContent = "";
    } finally {
      if (protAnalyzeBtn) protAnalyzeBtn.disabled = false;
    }
  }

  if (protAnalyzeBtn) {
    protAnalyzeBtn.addEventListener("click", () => runProteinAnalysis(true));
  }

  let _lastProtHydroData = null;

  function drawHydropathyChart(hydro) {
    _lastProtHydroData = hydro || null;
    const canvas = document.getElementById("protHydroCanvas");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const gridColor = isDark ? "rgba(148, 163, 184, 0.22)" : "#e2e8f0";
    const axisColor = isDark ? "#94a3b8" : "#64748b";
    const tickColor = isDark ? "#cbd5e1" : "#475569";
    const lineColor = isDark ? "#5eead4" : "#0f172a";
    const posFill = isDark ? "rgba(251, 191, 36, 0.34)" : "rgba(217, 119, 6, 0.25)";
    const negFill = isDark ? "rgba(45, 212, 191, 0.34)" : "rgba(13, 148, 136, 0.25)";

    const profile = (hydro && hydro.profile) || [];
    if (!profile.length) {
      ctx.fillStyle = tickColor;
      ctx.font = "13px sans-serif";
      ctx.fillText("No hydropathy profile points available.", 20, h / 2);
      return;
    }

    const padL = 48;
    const padR = 20;
    const padT = 18;
    const padB = 34;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const yMin = -4.5;
    const yMax = 4.5;
    const toY = (val) => padT + ((yMax - val) / (yMax - yMin)) * plotH;
    const zeroY = toY(0);

    // Background grid
    ctx.strokeStyle = gridColor;
    ctx.lineWidth = 1;
    ctx.fillStyle = tickColor;
    ctx.font = "11px sans-serif";
    [-4, -2, 0, 2, 4].forEach((tick) => {
      const y = toY(tick);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(w - padR, y);
      ctx.stroke();
      ctx.fillText(String(tick), 14, y + 4);
    });

    // Zero baseline
    ctx.strokeStyle = axisColor;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(padL, zeroY);
    ctx.lineTo(w - padR, zeroY);
    ctx.stroke();

    // Draw profile area + line
    const n = profile.length;
    const toX = (i) => (n === 1 ? padL + plotW / 2 : padL + (i / (n - 1)) * plotW);

    // Subtle colored bars for small/medium sequences
    const barW = Math.max(2, Math.min(12, plotW / n - 1));
    profile.forEach((pt, i) => {
      if (pt.score == null) return;
      const x = toX(i);
      const y = toY(pt.score);
      ctx.fillStyle = pt.score >= 0 ? posFill : negFill;
      const top = Math.min(y, zeroY);
      const bh = Math.abs(zeroY - y);
      ctx.fillRect(x - barW / 2, top, barW, bh);
    });

    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2;
    ctx.beginPath();
    let started = false;
    profile.forEach((pt, i) => {
      if (pt.score == null) { started = false; return; }
      const x = toX(i);
      const y = toY(pt.score);
      if (!started) { ctx.moveTo(x, y); started = true; }
      else { ctx.lineTo(x, y); }
    });
    ctx.stroke();

    // X-axis ticks
    ctx.fillStyle = tickColor;
    ctx.font = "11px sans-serif";
    const step = Math.max(1, Math.ceil(n / 10));
    for (let i = 0; i < n; i += step) {
      ctx.fillText(String(profile[i].position), toX(i) - 6, h - 10);
    }
    if (n > 1) {
      ctx.fillText(String(profile[n - 1].position), toX(n - 1) - 10, h - 10);
    }
    ctx.fillText("Residue position (window center)", padL + plotW / 2 - 80, h - 1);
  }

  function renderProteinResults(data) {
    const title = document.getElementById("protResultTitle");
    if (title) title.textContent = `${data.sequence_id} — Physicochemical Summary`;
    const sub = document.getElementById("protResultSub");
    if (sub) sub.textContent = data.description || `${data.length} amino acid residues`;
    const provBadge = document.getElementById("protProvenanceBadge");
    if (provBadge && data.provenance) {
      provBadge.textContent = `Source: ${data.provenance.source}`;
    }

    const statsGrid = document.getElementById("protStatsGrid");
    if (statsGrid) {
      const ext = data.extinction_coefficient;
      statsGrid.innerHTML = `
        <div class="stat-box"><div class="label">Length</div><div class="value">${data.length} aa</div></div>
        <div class="stat-box"><div class="label">MW (average)</div><div class="value">${data.molecular_weight.average_kda.toFixed(2)} kDa</div><div style="font-size:12.5px;color:var(--text-muted);">${data.molecular_weight.average_da.toLocaleString()} Da</div></div>
        <div class="stat-box"><div class="label">Theoretical pI</div><div class="value">${data.isoelectric_point.toFixed(2)}</div><div style="font-size:12.5px;color:var(--text-muted);">EMBOSS pKa</div></div>
        <div class="stat-box"><div class="label">Net Charge @ pH 7.4</div><div class="value">${data.net_charge_at_7_4 >= 0 ? "+" : ""}${data.net_charge_at_7_4.toFixed(2)}</div><div style="font-size:12.5px;color:var(--text-muted);">@ pH ${data.ph}: ${data.net_charge_at_ph >= 0 ? "+" : ""}${data.net_charge_at_ph.toFixed(2)}</div></div>
        <div class="stat-box"><div class="label">GRAVY</div><div class="value">${data.gravy.toFixed(3)}</div><div style="font-size:12.5px;color:var(--text-muted);">Aromaticity: ${(data.aromaticity * 100).toFixed(1)}%</div></div>
        <div class="stat-box"><div class="label">Ext. Coeff (280 nm)</div><div class="value">${ext.oxidized_m_inv_cm_inv.toLocaleString()}</div><div style="font-size:12.5px;color:var(--text-muted);">Red: ${ext.reduced_m_inv_cm_inv.toLocaleString()} M⁻¹cm⁻¹</div></div>
      `;
    }

    const classPills = document.getElementById("protClassPills");
    if (classPills) {
      classPills.innerHTML = (data.class_breakdown || []).map((c) => {
        const cls = `prot-class-${escHtml(c.side_chain_class)}`;
        const label = c.side_chain_class.charAt(0).toUpperCase() + c.side_chain_class.slice(1);
        return `<span class="prot-class-pill ${cls}">${escHtml(label)}: ${c.count} (${c.percent}%)</span>`;
      }).join("");
    }

    const compGrid = document.getElementById("protCompGrid");
    if (compGrid) {
      const maxPct = Math.max(1, ...(data.composition || []).map((c) => c.percent));
      compGrid.innerHTML = (data.composition || []).map((c) => {
        const widthPct = (c.percent / maxPct) * 100;
        const cls = `prot-class-${escHtml(c.side_chain_class)}`;
        return `
          <div class="prot-comp-row">
            <span class="prot-comp-code ${cls}" title="${escHtml(c.name)}">${escHtml(c.code_1)}</span>
            <span style="min-width:28px; color:var(--text-secondary);">${escHtml(c.code_3)}</span>
            <div class="prot-comp-bar-wrap"><div class="prot-comp-bar" style="width:${widthPct.toFixed(1)}%;"></div></div>
            <span style="min-width:54px; text-align:right; color:var(--text-muted); font-variant-numeric:tabular-nums;">${c.count} (${c.percent}%)</span>
          </div>
        `;
      }).join("");
    }

    const hydroSub = document.getElementById("protHydroSubtitle");
    if (hydroSub && data.hydropathy) {
      hydroSub.textContent = `Window: ${data.hydropathy.window_effective} aa • GRAVY: ${data.hydropathy.gravy.toFixed(3)}`;
    }
    drawHydropathyChart(data.hydropathy);

    const strip = document.getElementById("protResidueStrip");
    const inspector = document.getElementById("protResidueInspector");
    if (strip) {
      strip.innerHTML = "";
      const refMap = data.residue_reference || {};
      const seqStr = data.sequence || "";
      const maxButtons = Math.min(seqStr.length, 1500);
      for (let i = 0; i < maxButtons; i++) {
        const ch = seqStr[i];
        const ref = refMap[ch] || { side_chain_class: "ambiguous", name: ch, code_3: ch };
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `prot-residue-btn prot-class-${ref.side_chain_class}`;
        btn.setAttribute("data-res-pos", String(i + 1));
        btn.textContent = ch;
        btn.title = `${i + 1}: ${ref.name || ch} (${ref.code_3 || ch})`;
        btn.addEventListener("click", () => {
          strip.querySelectorAll(".prot-residue-btn.selected").forEach((el) => el.classList.remove("selected"));
          btn.classList.add("selected");
          showResidueInspector(ch, i + 1, ref);
          if (typeof window.__sutraFocus3dResidue === "function") {
            window.__sutraFocus3dResidue(i + 1, ch, ref);
          }
          if (typeof window.__sutraOpenInspector === "function") {
            window.__sutraOpenInspector({
              type: "amino_acid",
              identity: `${ref.code_3 || ch}${i + 1} (${ref.name || ch})`,
              values: { Position: i + 1, Letter: ch, Class: ref.side_chain_class || "—", Sequence: data.sequence_id || "active" },
              provenance: "computed",
              actions: [{ label: "Focus in Structure 3D", view: "structure" }],
            });
          }
        });
        strip.appendChild(btn);
      }
      if (seqStr.length > maxButtons) {
        const note = document.createElement("span");
        note.style.cssText = "font-size:12.5px; color:var(--text-muted); padding:6px;";
        note.textContent = `Showing first ${maxButtons} of ${seqStr.length} residues.`;
        strip.appendChild(note);
      }
      if (inspector) inspector.style.display = "none";
      if (seqStr.length > 0 && strip.firstChild && strip.firstChild.click) {
        strip.firstChild.click();
      }
    }

    const provMeta = document.getElementById("protProvenanceMeta");
    if (provMeta && data.provenance) {
      provMeta.textContent = `${data.provenance.computed_by} • ${data.provenance.timestamp_utc} • Window=${data.provenance.parameters.window_size}, pH=${data.provenance.parameters.ph}`;
    }
    const assumpList = document.getElementById("protAssumptionsList");
    if (assumpList && data.provenance) {
      assumpList.innerHTML = (data.provenance.assumptions || [])
        .map((a) => `<li>${escHtml(a)}</li>`)
        .join("");
    }
  }

  function showResidueInspector(code, pos, ref) {
    const inspector = document.getElementById("protResidueInspector");
    if (!inspector) return;
    inspector.style.display = "block";
    const title = document.getElementById("protInspTitle");
    if (title) title.textContent = `${code} / ${ref.code_3 || code} — ${ref.name || "Unknown"}`;
    const posEl = document.getElementById("protInspPos");
    if (posEl) posEl.textContent = `Position ${pos}`;
    const badge = document.getElementById("protInspClassBadge");
    if (badge) {
      const cls = ref.side_chain_class || "ambiguous";
      badge.className = `prot-class-pill prot-class-${cls}`;
      badge.textContent = cls.charAt(0).toUpperCase() + cls.slice(1);
    }
    const grid = document.getElementById("protInspGrid");
    if (grid) {
      const avgMass = ref.avg_residue_mass != null ? `${ref.avg_residue_mass.toFixed(4)} Da` : "N/A";
      const monoMass = ref.monoisotopic_residue_mass != null ? `${ref.monoisotopic_residue_mass.toFixed(5)} Da` : "N/A";
      const hydro = ref.hydropathy != null ? String(ref.hydropathy) : "N/A";
      const pkaSide = ref.pka_side_chain != null ? String(ref.pka_side_chain) : "None";
      grid.innerHTML = `
        <div class="prot-inspector-item"><div class="prot-inspector-label">Residue Formula</div><div class="prot-inspector-val mono">${escHtml(ref.formula_residue || "N/A")}</div></div>
        <div class="prot-inspector-item"><div class="prot-inspector-label">Free AA Formula</div><div class="prot-inspector-val mono">${escHtml(ref.formula_free || "N/A")}</div></div>
        <div class="prot-inspector-item"><div class="prot-inspector-label">Avg Residue Mass</div><div class="prot-inspector-val">${escHtml(avgMass)}</div></div>
        <div class="prot-inspector-item"><div class="prot-inspector-label">Monoisotopic Mass</div><div class="prot-inspector-val">${escHtml(monoMass)}</div></div>
        <div class="prot-inspector-item"><div class="prot-inspector-label">Kyte-Doolittle Hydropathy</div><div class="prot-inspector-val">${escHtml(hydro)}</div></div>
        <div class="prot-inspector-item"><div class="prot-inspector-label">Side-Chain pKa</div><div class="prot-inspector-val">${escHtml(pkaSide)}</div></div>
      `;
    }
  }

  // =========================================================================
  // 8c. M-TRACE: Active Trace Breadcrumb & Cross-Module Handoffs
  // =========================================================================

  let activeTraceChain = [];
  const activeTraceBar = document.getElementById("activeTraceBar");
  const activeTraceSteps = document.getElementById("activeTraceSteps");
  const activeTraceClearBtn = document.getElementById("activeTraceClearBtn");

  function setActiveTrace(steps) {
    activeTraceChain = Array.isArray(steps) ? steps.slice() : [];
    renderActiveTrace();
  }

  function renderActiveTrace() {
    if (!activeTraceBar || !activeTraceSteps) return;
    if (!activeTraceChain.length) {
      activeTraceBar.style.display = "none";
      activeTraceSteps.innerHTML = "";
      return;
    }
    activeTraceBar.style.display = "flex";
    activeTraceSteps.innerHTML = "";
    activeTraceChain.forEach((step, idx) => {
      if (idx > 0) {
        const arrow = document.createElement("span");
        arrow.className = "trace-arrow";
        arrow.textContent = "→";
        activeTraceSteps.appendChild(arrow);
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "trace-step-btn";
      btn.textContent = step.label;
      btn.addEventListener("click", () => {
        if (step.view) switchView(step.view);
      });
      activeTraceSteps.appendChild(btn);
    });
  }

  if (activeTraceClearBtn) {
    activeTraceClearBtn.addEventListener("click", () => setActiveTrace([]));
  }

  // RNA Tab -> Mutation Lab & Protein Explorer handoffs
  const rnaToMutationBtn = document.getElementById("rnaToMutationBtn");
  const rnaToProteinBtn = document.getElementById("rnaToProteinBtn");

  if (rnaToMutationBtn) {
    rnaToMutationBtn.addEventListener("click", () => {
      if (!lastRnaResult) return;
      const codingDna = lastRnaResult.coding_dna_sequence || "";
      if (!codingDna) return;
      const sid = lastRnaResult.sequence_id || "RNA_SRC";
      const reg = lastRnaResult.region || {};
      const regLabel = reg.start && reg.end ? `CDS ${reg.start}..${reg.end}` : sid;
      setMutSrcMode("paste");
      setMutMode("edit");
      if (mutWtInput) mutWtInput.value = codingDna;
      if (mutWtSeqId) mutWtSeqId.value = sid;
      if (mutStrandSelect) mutStrandSelect.value = "coding";
      if (mutRegionStart) mutRegionStart.value = "";
      if (mutRegionEnd) mutRegionEnd.value = "";
      setActiveTrace([
        { label: `${sid} (DNA)`, view: "analysis" },
        { label: `${regLabel} (RNA)`, view: "rna" },
        { label: "Mutation Lab", view: "mutation" },
      ]);
      switchView("mutation");
    });
  }

  if (rnaToProteinBtn) {
    rnaToProteinBtn.addEventListener("click", () => {
      if (!lastRnaResult) return;
      const prot = (lastRnaResult.protein_sequence || "").replace(/\*+$/, "");
      if (!prot) return;
      const sid = lastRnaResult.sequence_id || "RNA_SRC";
      const reg = lastRnaResult.region || {};
      const regLabel = reg.start && reg.end ? `CDS ${reg.start}..${reg.end}` : sid;
      setProtSrcMode("paste");
      if (protSeqInput) protSeqInput.value = prot;
      if (protSeqIdInput) protSeqIdInput.value = `${sid}_PROT`;
      setActiveTrace([
        { label: `${sid} (DNA)`, view: "analysis" },
        { label: `${regLabel} (RNA)`, view: "rna" },
        { label: `${sid}_PROT (${prot.length} aa)`, view: "protein" },
      ]);
      switchView("protein");
      runProteinAnalysis(true);
    });
  }

  // Mutation Lab -> Compare WT vs. Mutant Protein & Protein Explorer handoffs
  const mutCompareProtBtn = document.getElementById("mutCompareProtBtn");
  const mutToProteinBtn = document.getElementById("mutToProteinBtn");

  if (mutCompareProtBtn) {
    mutCompareProtBtn.addEventListener("click", () => {
      if (!lastMutResult) return;
      const wtProt = ((lastMutResult.wildtype && lastMutResult.wildtype.protein) || "").replace(/\*+$/, "");
      const mutProt = ((lastMutResult.mutant && lastMutResult.mutant.protein) || "").replace(/\*+$/, "");
      if (!wtProt || !mutProt) return;
      const wtId = (lastMutResult.wildtype && lastMutResult.wildtype.id) || "WT";
      const mutId = (lastMutResult.mutant && lastMutResult.mutant.id) || "MUT";

      setComparisonAlgo("global");
      setComparisonMode("raw-pair");
      const rawA = document.getElementById("rawSeqAInput");
      const rawB = document.getElementById("rawSeqBInput");
      const idA = document.getElementById("rawSeqAId");
      const idB = document.getElementById("rawSeqBId");
      if (rawA) rawA.value = wtProt;
      if (rawB) rawB.value = mutProt;
      if (idA) idA.value = `${wtId}_WT_PROT`;
      if (idB) idB.value = `${mutId}_MUT_PROT`;

      setActiveTrace([
        { label: `${wtId} (Mutation Lab)`, view: "mutation" },
        { label: `${lastMutResult.protein_notation || "WT vs MUT"} (Global Align)`, view: "compare" },
      ]);
      switchView("compare");
      executeComparison();
    });
  }

  if (mutToProteinBtn) {
    mutToProteinBtn.addEventListener("click", () => {
      if (!lastMutResult) return;
      const mutProt = ((lastMutResult.mutant && lastMutResult.mutant.protein) || "").replace(/\*+$/, "");
      if (!mutProt) return;
      const wtId = (lastMutResult.wildtype && lastMutResult.wildtype.id) || "WT";
      const mutId = (lastMutResult.mutant && lastMutResult.mutant.id) || "MUT";
      setProtSrcMode("paste");
      if (protSeqInput) protSeqInput.value = mutProt;
      if (protSeqIdInput) protSeqIdInput.value = `${mutId}_${lastMutResult.protein_notation || "PROT"}`;
      setActiveTrace([
        { label: `${wtId} (Mutation Lab)`, view: "mutation" },
        { label: `${mutId} (${lastMutResult.protein_notation || mutProt.length + " aa"})`, view: "protein" },
      ]);
      switchView("protein");
      runProteinAnalysis(true);
    });
  }

  // =========================================================================
  // 8d. Structure 3D Controller (M-STRUCTURE-3D)
  // =========================================================================

  let lastStructData = null;
  let lastStructText = "";
  let lastStructFormat = "pdb";
  let lastStructMap = null;
  let structViewer = null;
  let struct3dmolPromise = null;
  let structStyleUserForced = false;
  let currentStructStyle = "auto";
  let structActiveSelection = null; // { chain, resseq, resname, molecule_type, record_type, x, y, z, bonds }
  let structActiveBaseFilter = null; // "A" | "T" | "G" | "C" | "U" | null

  const structFileInput = document.getElementById("structFileInput");
  const structFileStatus = document.getElementById("structFileStatus");
  const structLoadSampleBtn = document.getElementById("structLoadSampleBtn");
  const structFormatSelect = document.getElementById("structFormatSelect");
  const structInferDisulfidesChk = document.getElementById("structInferDisulfidesChk");
  const structRawInput = document.getElementById("structRawInput");
  const structParseBtn = document.getElementById("structParseBtn");
  const structStatus = document.getElementById("structStatus");
  const structError = document.getElementById("structError");
  const structResultsCard = document.getElementById("structResultsCard");
  const structStyleSelect = document.getElementById("structStyleSelect");
  const structSurfaceChk = document.getElementById("structSurfaceChk");
  const structOverrideSphereChk = document.getElementById("structOverrideSphereChk");
  const structBasePicker = document.getElementById("structBasePicker");
  const structBaseFilterInfo = document.getElementById("structBaseFilterInfo");
  const structBaseFilterClearBtn = document.getElementById("structBaseFilterClearBtn");
  const structResetViewBtn = document.getElementById("structResetViewBtn");
  const structChainSelect = document.getElementById("structChainSelect");
  const structViewerBox = document.getElementById("structViewerBox");
  const structViewerNotice = document.getElementById("structViewerNotice");
  const structMapSeqInput = document.getElementById("structMapSeqInput");
  const structMapSeqIdInput = document.getElementById("structMapSeqIdInput");
  const structMapBtn = document.getElementById("structMapBtn");
  const structMapSummary = document.getElementById("structMapSummary");
  const structToProtBtn = document.getElementById("structToProtBtn");
  const structExportJsonBtn = document.getElementById("structExportJsonBtn");
  const structDownloadRawBtn = document.getElementById("structDownloadRawBtn");
  const structExportPngBtn = document.getElementById("structExportPngBtn");
  const structSpinToggleBtn = document.getElementById("structSpinToggleBtn");
  const structTourToggleBtn = document.getElementById("structTourToggleBtn");
  const structMotionSpeedSelect = document.getElementById("structMotionSpeedSelect");
  const structExportWebmBtn = document.getElementById("structExportWebmBtn");
  const structExportGifBtn = document.getElementById("structExportGifBtn");
  const structMotionCaption = document.getElementById("structMotionCaption");
  const protToStructBtn = document.getElementById("protToStructBtn");

  let structSpinActive = false;
  let structSpinRafId = null;
  let structSpinLastTs = 0;
  let structTourActive = false;
  let structTourTimerId = null;
  let structTourIdx = 0;
  let structExportBusy = false;

  const THREEDMOL_CDN_URL = "https://cdnjs.cloudflare.com/ajax/libs/3Dmol/2.5.5/3Dmol-min.js";

  function load3DmolScript() {
    if (typeof window.$3Dmol !== "undefined") return Promise.resolve(window.$3Dmol);
    if (struct3dmolPromise) return struct3dmolPromise;
    struct3dmolPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = THREEDMOL_CDN_URL;
      script.async = true;
      script.onload = () => {
        if (typeof window.$3Dmol !== "undefined") resolve(window.$3Dmol);
        else reject(new Error("3Dmol global unavailable after load."));
      };
      script.onerror = () => reject(new Error("Could not load 3Dmol.js v2.5.5 from CDN (offline or blocked)."));
      document.head.appendChild(script);
    });
    return struct3dmolPromise;
  }

  const structColorSelect = document.getElementById("structColorSelect");
  const structMeasureToggleBtn = document.getElementById("structMeasureToggleBtn");
  const structAtomInspectorBar = document.getElementById("structAtomInspectorBar");
  const structEditedBadge = document.getElementById("structEditedBadge");
  const structToRnaBtn = document.getElementById("structToRnaBtn");
  const structApplyEditBtn = document.getElementById("structApplyEditBtn");
  const structUndoEditBtn = document.getElementById("structUndoEditBtn");
  const structEditStatus = document.getElementById("structEditStatus");
  const structChainVisContainer = document.getElementById("structChainVisContainer");
  let structOriginalText = "";
  let structOriginalFormat = "pdb";
  let structMeasureMode = false;
  let structMeasurePicked = [];
  let structHiddenChains = new Set();

  const CHAIN_COLORS = ["#38bdf8", "#4ade80", "#f59e0b", "#c084fc", "#f87171", "#2dd4bf", "#facc15"];
  const BASE_COLORS = { A: "#22c55e", DA: "#22c55e", ADE: "#22c55e", T: "#ef4444", DT: "#ef4444", THY: "#ef4444", U: "#f97316", DU: "#f97316", URA: "#f97316", PSU: "#f97316", G: "#eab308", DG: "#eab308", GUA: "#eab308", C: "#3b82f6", DC: "#3b82f6", CYT: "#3b82f6" };
  const BASE_METADATA = {
    A: { name: "Adenine", color: "#22c55e", resns: ["A", "DA", "ADE"], pairDna: "T", pairRna: "U", hbonds: 2, cls: "Purine" },
    T: { name: "Thymine", color: "#ef4444", resns: ["T", "DT", "THY"], pairDna: "A", pairRna: "A", hbonds: 2, cls: "Pyrimidine" },
    G: { name: "Guanine", color: "#eab308", resns: ["G", "DG", "GUA"], pairDna: "C", pairRna: "C", hbonds: 3, cls: "Purine" },
    C: { name: "Cytosine", color: "#3b82f6", resns: ["C", "DC", "CYT"], pairDna: "G", pairRna: "G", hbonds: 3, cls: "Pyrimidine" },
    U: { name: "Uracil", color: "#f97316", resns: ["U", "DU", "URA", "PSU"], pairDna: "A", pairRna: "A", hbonds: 2, cls: "Pyrimidine" },
  };
  const ION_RESNS = ["ZN", "MG", "CA", "NA", "CL", "K", "FE", "MN", "CU"];
  const WATER_RESNS = ["HOH", "WAT", "DOD", "H2O"];

  function normalizeBaseLetter(resname) {
    const rn = String(resname || "").toUpperCase().trim();
    if (rn === "A" || rn === "DA" || rn === "ADE") return "A";
    if (rn === "T" || rn === "DT" || rn === "THY") return "T";
    if (rn === "G" || rn === "DG" || rn === "GUA") return "G";
    if (rn === "C" || rn === "DC" || rn === "CYT") return "C";
    if (rn === "U" || rn === "DU" || rn === "URA" || rn === "PSU") return "U";
    return null;
  }

  function isOverrideSphereEnabled() {
    return Boolean(structOverrideSphereChk && structOverrideSphereChk.checked);
  }

  function buildShapePreservingSpec(style, colorOpt, opts = {}) {
    const isNA = Boolean(opts.isNucleicAcid);
    const hasBackbone = opts.hasFullBackbone !== false;
    const isHighlight = Boolean(opts.isHighlight);
    const isIon = Boolean(opts.isIon);
    const isWater = Boolean(opts.isWater);
    const isLigand = Boolean(opts.isLigand);
    const overrideSphere = Boolean(opts.overrideSphere);

    // Explicit user opt-in sphere override only.
    if (overrideSphere) {
      const spColor = colorOpt && colorOpt.color ? { color: colorOpt.color } : (colorOpt || { color: "#facc15" });
      return { sphere: { ...spColor, scale: isHighlight ? 0.52 : 0.45 } };
    }

    // Preserve natural shape of ions and waters (they have no backbone or bonds).
    if (isIon) return { sphere: { ...colorOpt, scale: isHighlight ? 0.58 : 0.5 } };
    if (isWater) return { sphere: { ...colorOpt, scale: isHighlight ? 0.3 : 0.22 } };
    if (isLigand && style !== "sphere" && style !== "stick") {
      return {
        stick: { ...colorOpt, radius: isHighlight ? 0.24 : 0.18 },
        sphere: { ...colorOpt, scale: isHighlight ? 0.36 : 0.3 },
      };
    }

    if (style === "sphere") {
      return { sphere: { ...colorOpt, scale: isHighlight ? 0.48 : 0.45 } };
    }
    if (style === "stick") {
      return { stick: { ...colorOpt, radius: isHighlight ? 0.24 : (isNA ? 0.18 : 0.16) } };
    }
    if (style === "ball_and_stick") {
      return {
        stick: { ...colorOpt, radius: isHighlight ? 0.19 : 0.14 },
        sphere: { ...colorOpt, scale: isHighlight ? 0.32 : 0.26 },
      };
    }
    if (style === "cylinder_tube") {
      if (isNA) {
        return hasBackbone
          ? {
              cartoon: { ...colorOpt, style: "trace", thickness: isHighlight ? 0.58 : 0.5 },
              stick: { ...colorOpt, radius: isHighlight ? 0.22 : 0.16 },
            }
          : { stick: { ...colorOpt, radius: isHighlight ? 0.24 : 0.18 } };
      }
      return hasBackbone
        ? { cartoon: { ...colorOpt, tubes: true, arrows: true, thickness: isHighlight ? 0.52 : 0.45 } }
        : { stick: { ...colorOpt, radius: isHighlight ? 0.24 : 0.18 } };
    }
    // Default: cartoon (or stick if backbone is missing)
    if (isNA) {
      return hasBackbone
        ? {
            cartoon: { ...colorOpt, thickness: isHighlight ? 0.54 : 0.45 },
            stick: { ...colorOpt, radius: isHighlight ? 0.22 : 0.15 },
          }
        : { stick: { ...colorOpt, radius: isHighlight ? 0.24 : 0.18 } };
    }
    return hasBackbone
      ? { cartoon: { ...colorOpt, ...(isHighlight ? { thickness: 0.5 } : {}) } }
      : { stick: { ...colorOpt, radius: isHighlight ? 0.24 : 0.16 } };
  }

  function partBadgeMeta(category) {
    const c = String(category || "").toUpperCase();
    if (c === "AMINO ACID") return "part-amino";
    if (c === "DNA BASE") return "part-dna";
    if (c === "RNA BASE") return "part-rna";
    if (c === "ION / COFACTOR") return "part-ion";
    if (c === "WATER") return "part-water";
    if (c === "DISULFIDE") return "part-disulfide";
    return "part-ligand";
  }

  function evidenceBadgeMeta(evType) {
    const e = String(evType || "general_biochemistry").toLowerCase();
    if (e === "curated_annotation") return { label: "CURATED ANNOTATION", cls: "prov-curated" };
    if (e === "structure_derived") return { label: "STRUCTURE-DERIVED", cls: "prov-inferred" };
    return { label: "GENERAL BIOCHEMISTRY", cls: "prov-computed" };
  }

  function findNearbyAtoms(chain, resname, resseq, x, y, z, maxDist = 3.5) {
    if (!lastStructData || !Array.isArray(lastStructData.atoms) || x == null || y == null || z == null) return [];
    const tx = Number(x), ty = Number(y), tz = Number(z);
    if (!Number.isFinite(tx) || !Number.isFinite(ty) || !Number.isFinite(tz)) return [];
    const rUpper = String(resname || "").toUpperCase();
    const out = [];
    for (const a of lastStructData.atoms) {
      if (String(a.chain || "") === String(chain || "") && String(a.resname || "").toUpperCase() === rUpper && String(a.resseq) === String(resseq)) {
        continue;
      }
      const dx = Number(a.x) - tx, dy = Number(a.y) - ty, dz = Number(a.z) - tz;
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz);
      if (d <= maxDist) {
        out.push({
          chain: a.chain,
          resname: a.resname,
          resseq: a.resseq,
          icode: a.icode || "",
          name: a.name,
          element: a.element,
          x: a.x,
          y: a.y,
          z: a.z,
          distance_angstrom: Number(d.toFixed(2)),
        });
      }
    }
    out.sort((u, v) => u.distance_angstrom - v.distance_angstrom);
    return out.slice(0, 24);
  }

  function findNeighborGap(chainId, resseq) {
    if (!lastStructData || resseq == null) return null;
    const ch = (lastStructData.chains || []).find((c) => c.chain_id === chainId);
    if (!ch || !Array.isArray(ch.gaps)) return null;
    const rNum = Number(resseq);
    for (const g of ch.gaps) {
      const aNum = parseInt(String(g.after_res_label || ""), 10);
      const bNum = parseInt(String(g.before_res_label || ""), 10);
      if ((Number.isFinite(aNum) && Math.abs(rNum - aNum) <= 1) || (Number.isFinite(bNum) && Math.abs(rNum - bNum) <= 1)) {
        return g;
      }
    }
    return null;
  }

  function highlightExplanationIn3D(selection, coordination) {
    if (!structViewer || !selection) return;
    structActiveSelection = {
      chain: selection.chain,
      resseq: selection.resseq,
      resname: selection.resname || "",
      molecule_type: selection.molecule_type || null,
      record_type: selection.record_type || "ATOM",
      atom_name: selection.atom_name || "",
      bonds: Array.isArray(coordination) ? coordination : [],
    };
    try {
      applyStructStyle(selection.chain, selection.resseq, structActiveSelection.bonds);
    } catch (_) {}
  }

  function updateBasePickerUI() {
    if (!structBasePicker || !lastStructData) return;
    const chains = lastStructData.chains || [];
    const naChains = chains.filter((c) => c.molecule_type === "dna" || c.molecule_type === "rna");
    if (!naChains.length) {
      structBasePicker.style.display = "none";
      structActiveBaseFilter = null;
      return;
    }
    structBasePicker.style.display = "flex";
    const hasDna = naChains.some((c) => c.molecule_type === "dna");
    const hasRna = naChains.some((c) => c.molecule_type === "rna");
    const counts = { A: 0, T: 0, G: 0, C: 0, U: 0 };
    naChains.forEach((ch) => {
      (ch.residues || []).forEach((r) => {
        const b = normalizeBaseLetter(r.resname);
        if (b && counts[b] != null) counts[b] += 1;
      });
    });
    structBasePicker.querySelectorAll(".base-pill").forEach((btn) => {
      const b = btn.dataset.base;
      const meta = BASE_METADATA[b];
      if (!meta) return;
      const cnt = counts[b] || 0;
      const relevant = cnt > 0 || (b === "T" && hasDna) || (b === "U" && hasRna) || (b === "A" || b === "G" || b === "C");
      btn.style.display = relevant ? "inline-flex" : "none";
      btn.classList.toggle("active", structActiveBaseFilter === b);
      btn.innerHTML = `<span class="base-dot"></span>All ${escHtml(b)} (${escHtml(meta.name)} · ${escHtml(cnt)})`;
    });
    if (structBaseFilterInfo) {
      if (structActiveBaseFilter && BASE_METADATA[structActiveBaseFilter]) {
        const b = structActiveBaseFilter;
        const m = BASE_METADATA[b];
        const partner = hasRna && !hasDna ? m.pairRna : (b === "T" ? "A" : (b === "U" ? "A" : (hasRna ? m.pairRna : m.pairDna)));
        const partnerMeta = BASE_METADATA[partner];
        structBaseFilterInfo.innerHTML =
          `Highlighting <strong>${escHtml(counts[b] || 0)} ${escHtml(m.name)} (${escHtml(b)})</strong> base(s) in place (${escHtml(m.cls)}) — ` +
          `Watson&ndash;Crick pair: <strong>${escHtml(b)} &harr; ${escHtml(partner)} (${escHtml(partnerMeta ? partnerMeta.name : partner)})</strong>, ` +
          `<strong>${escHtml(m.hbonds)} H-bonds</strong>.`;
      } else {
        structBaseFilterInfo.textContent = "Click a base button above to highlight all matching bases in place (preserves active 3D geometry).";
      }
    }
    const strip = document.getElementById("structResidueStrip");
    if (strip) {
      strip.querySelectorAll(".struct-res-btn").forEach((el) => {
        const b = el.dataset.baseLetter || "";
        el.classList.toggle("base-filtered", Boolean(structActiveBaseFilter && b === structActiveBaseFilter));
      });
    }
  }

  async function applyQuickRemoveEdit(editPayload, description) {
    if (!lastStructText) return;
    const noteEl = document.getElementById("structInspectorEditNote");
    if (noteEl) {
      noteEl.style.display = "block";
      noteEl.textContent = `Applying local preview edit (${description})...`;
    }
    try {
      const resp = await fetch(`${API_URL}/api/v1/structure/edit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content: lastStructText,
          format: lastStructFormat,
          ...editPayload,
        }),
      });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (noteEl) noteEl.textContent = `Edit error: ${data.detail || "Failed."}`;
        return;
      }
      lastStructText = data.edited_text;
      lastStructFormat = data.format;
      renderStructureData(data.parsed_structure);
      const undoBtn = document.getElementById("structInspectorUndoBtn");
      if (undoBtn) undoBtn.style.display = "inline-flex";
      if (noteEl) noteEl.textContent = `LOCALLY EDITED: ${description} (${data.removed_atoms} atom(s) removed; original preserved).`;
      showToast(`Preview updated: ${description} (original preserved).`, [], 5000);
      await render3DStructure(lastStructText, lastStructFormat);
    } catch (err) {
      if (noteEl) noteEl.textContent = `Edit failed: ${err.message}`;
    }
  }

  function renderPartInspector(explain, rawAtom) {
    const emptyEl = document.getElementById("structInspectorEmpty");
    const contentEl = document.getElementById("structInspectorContent");
    const badgesEl = document.getElementById("structInspectorBadges");
    const titleEl = document.getElementById("structInspectorTitle");
    const coordsEl = document.getElementById("structInspectorCoords");
    const roleEl = document.getElementById("structInspectorRole");
    const whatIfEl = document.getElementById("structInspectorWhatIf");
    const bondsBox = document.getElementById("structInspectorBondsBox");
    const bondsList = document.getElementById("structInspectorBondsList");
    const actionsEl = document.getElementById("structInspectorActions");
    const discEl = document.getElementById("structInspectorDisclaimer");
    const undoBtn = document.getElementById("structInspectorUndoBtn");

    if (!contentEl || !explain) return;
    if (emptyEl) emptyEl.style.display = "none";
    contentEl.style.display = "flex";
    if (undoBtn) {
      const isEdited = lastStructData && lastStructData.provenance && lastStructData.provenance.source_type === "locally_edited";
      undoBtn.style.display = isEdited ? "inline-flex" : "none";
    }

    const ev = evidenceBadgeMeta(explain.evidence_type);
    const partCls = partBadgeMeta(explain.category);
    if (badgesEl) {
      badgesEl.innerHTML =
        `<span class="part-badge ${partCls}">${escHtml(explain.category || "PART")}</span>` +
        `<span class="prov-badge ${ev.cls}">${escHtml(ev.label)}</span>`;
    }
    if (titleEl) titleEl.textContent = explain.title || "Selected Part";
    if (coordsEl) {
      const sel = explain.selection || {};
      const parts = [];
      if (sel.atom_name) parts.push(`Atom ${sel.atom_name} (${sel.element || "?"})`);
      if (rawAtom && rawAtom.x != null) parts.push(`XYZ (${Number(rawAtom.x).toFixed(2)}, ${Number(rawAtom.y).toFixed(2)}, ${Number(rawAtom.z).toFixed(2)})`);
      if (rawAtom && rawAtom.b != null) parts.push(`B/pLDDT ${Number(rawAtom.b).toFixed(1)}`);
      coordsEl.textContent = parts.join(" • ");
    }
    if (roleEl) roleEl.textContent = explain.role || "—";
    if (whatIfEl) whatIfEl.textContent = explain.what_if_removed || "—";

    const bonds = explain.coordination_or_bonds || [];
    if (bondsBox && bondsList) {
      if (bonds.length) {
        bondsBox.style.display = "block";
        bondsList.innerHTML = bonds.map((b) => `<li>${escHtml(b.summary || "")}</li>`).join("");
      } else {
        bondsBox.style.display = "none";
        bondsList.innerHTML = "";
      }
    }

    if (actionsEl) {
      actionsEl.innerHTML = "";
      const sel = explain.selection || {};
      const rn = String(sel.resname || "").toUpperCase();
      const chId = sel.chain || "A";

      // Primary non-destructive remove preview button when ligand/ion/water
      const actions = Array.isArray(explain.suggested_actions) ? explain.suggested_actions : [];
      actions.forEach((act) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "export-btn";
        btn.style.cssText = "font-size:12.5px; padding:4px 10px;";
        if (act.action_type === "remove_waters") {
          btn.textContent = "Remove Waters from 3D Preview";
          btn.addEventListener("click", () => applyQuickRemoveEdit({ remove_waters: true }, "removed waters (HOH)"));
        } else if (act.action_type === "remove_ligand") {
          btn.textContent = `Remove ${rn} from 3D Preview`;
          btn.addEventListener("click", () => applyQuickRemoveEdit({ remove_ligands: [rn] }, `removed ${rn}`));
        } else if (act.action_type === "send_to_mutation_lab") {
          btn.textContent = "Send to Mutation Lab";
          btn.addEventListener("click", () => {
            const chain = (lastStructData?.chains || []).find((c) => c.chain_id === chId) || (lastStructData?.chains || [])[0];
            if (!chain) return;
            setMutSrcMode("paste");
            setMutMode("edit");
            if (mutWtInput && chain.sequence) mutWtInput.value = chain.sequence;
            if (mutWtSeqId) mutWtSeqId.value = `${lastStructData?.pdb_id || "STRUCT"}_${chain.chain_id}`;
            switchView("mutation");
            showToast(`Loaded chain ${chain.chain_id} (${chain.length} ${chain.molecule_type === "protein" ? "aa" : "nt"}) in Mutation Lab.`, [], 5000);
          });
        } else if (act.action_type === "inspect_protein") {
          btn.textContent = "Inspect in Protein Explorer";
          btn.addEventListener("click", () => {
            const chain = (lastStructData?.chains || []).find((c) => c.chain_id === chId && c.molecule_type === "protein") || (lastStructData?.chains || []).find((c) => c.molecule_type === "protein");
            if (!chain) return;
            setProtSrcMode("paste");
            if (protSeqInput) protSeqInput.value = chain.sequence;
            if (protSeqIdInput) protSeqIdInput.value = `${lastStructData?.pdb_id || "STRUCT"}_${chain.chain_id}`;
            switchView("protein");
            runProteinAnalysis(true);
          });
        } else if (act.action_type === "open_nucleic_sequence") {
          btn.textContent = "Open DNA/RNA Sequence";
          btn.addEventListener("click", () => {
            const chain = (lastStructData?.chains || []).find((c) => c.chain_id === chId && (c.molecule_type === "dna" || c.molecule_type === "rna"))
              || (lastStructData?.chains || []).find((c) => c.molecule_type === "dna" || c.molecule_type === "rna");
            if (!chain) return;
            setRnaInputMode("paste");
            if (rnaDnaInput) rnaDnaInput.value = chain.sequence;
            if (rnaPasteSeqId) rnaPasteSeqId.value = `${lastStructData?.pdb_id || "STRUCT"}_${chain.chain_id}`;
            switchView("rna");
          });
        } else {
          return;
        }
        actionsEl.appendChild(btn);
      });

      // Always offer a direct "Remove This Chain/Part from 3D Preview" button for amino/nucleic residues
      if (["AMINO ACID", "DNA BASE", "RNA BASE", "DISULFIDE"].includes(explain.category) && lastStructData && (lastStructData.chains || []).length > 1) {
        const rmChBtn = document.createElement("button");
        rmChBtn.type = "button";
        rmChBtn.className = "export-btn";
        rmChBtn.style.cssText = "font-size:12.5px; padding:4px 10px;";
        rmChBtn.textContent = `Hide Chain ${chId} in Preview`;
        rmChBtn.addEventListener("click", () => {
          const keep = (lastStructData.chains || []).map((c) => c.chain_id).filter((id) => id !== chId);
          applyQuickRemoveEdit({ keep_chains: keep }, `removed chain ${chId}`);
        });
        actionsEl.appendChild(rmChBtn);
      }
    }

    if (discEl) discEl.textContent = explain.disclaimer || "";
    highlightExplanationIn3D(explain.selection, bonds);
    const selInfo = explain.selection || {};
    const processKey = explain.category === "DISULFIDE"
      ? "DISULFIDE"
      : (selInfo.resname || "LIGAND");
    const procMolType = explain.category === "RNA BASE" ? "rna" : (explain.category === "DNA BASE" ? "dna" : "");
    loadProcessAnimationForEntity(processKey, procMolType);
  }

  // =========================================================================
  // Conceptual "How It Works" Process Animation Player (M-BIO-PROCESS-ANIM)
  // =========================================================================

  let structProcData = null;
  let structProcStepIdx = 0;
  let structProcTimerId = null;

  function _procReducedMotion() {
    try {
      return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch (_) {
      return false;
    }
  }

  function _procSpeed() {
    const el = document.getElementById("structProcSpeedSelect");
    const v = Number((el && el.value) || 1);
    return Number.isFinite(v) && v > 0 ? v : 1;
  }

  function stopProcessAnimation() {
    if (structProcTimerId != null) {
      clearTimeout(structProcTimerId);
      structProcTimerId = null;
    }
    const st = document.getElementById("structProcessStatus");
    if (st && structProcData) st.textContent = `Step ${structProcStepIdx + 1}/${structProcData.steps.length} (paused)`;
  }

  function buildProcessSvg(data, step) {
    const dt = data.diagram_type || "ligand";
    const vs = (step && step.visual_state) || "";
    const meta = data.metadata || {};
    const stepNo = (step && step.step_number) || 1;
    const pulseCls = _procReducedMotion() ? "" : "proc-pulse";

    const header = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 380 180" width="380" height="180" font-family="system-ui, -apple-system, sans-serif">
      <rect width="380" height="180" fill="#0b1120"/>
      <text x="12" y="18" fill="#64748b" font-size="10" font-weight="600">STEP ${escHtml(stepNo)}: ${escHtml(String((step && step.phase) || "").toUpperCase())}</text>`;

    if (dt === "dna_pair") {
      const b = escHtml(meta.base || "C");
      const bColor = escHtml(meta.color || "#3b82f6");
      const pDna = escHtml(meta.pair_dna || "G");
      const pRna = escHtml(meta.pair_rna || "G");
      const pColor = escHtml((BASE_METADATA[meta.pair_dna] && BASE_METADATA[meta.pair_dna].color) || "#eab308");
      const rColor = escHtml((BASE_METADATA[meta.pair_rna] && BASE_METADATA[meta.pair_rna].color) || pColor);
      const hb = Number(meta.h_bonds || 3);
      const showRna = vs === "transcription";
      const showRep = vs === "replication";
      const rightBase = showRna ? pRna : pDna;
      const rightCol = showRna ? rColor : pColor;
      const sep = (showRep || showRna) ? 28 : 0;
      const hbYs = hb === 2 ? [80, 108] : [74, 94, 114];
      const hbLines = hbYs.map((y) =>
        `<line x1="158" y1="${y}" x2="${222 + (sep > 0 ? -12 : 0)}" y2="${y}" stroke="${vs === "hbond_form" || showRep || showRna ? "#fef08a" : "#475569"}" stroke-width="2.5" stroke-dasharray="5 4" class="${pulseCls}"/>`
      ).join("");
      const enzLabel = showRna ? "RNA Pol" : (showRep ? "DNA Pol" : "");
      const enzBadge = enzLabel
        ? `<rect x="148" y="136" width="84" height="24" rx="12" fill="${showRna ? "#7c3aed" : "#0284c7"}" opacity="0.92"/>
           <text x="190" y="152" text-anchor="middle" fill="#fff" font-size="11" font-weight="700">${enzLabel}</text>`
        : "";
      const strandLabelR = showRna ? "mRNA (5'→3')" : (showRep ? "New DNA (5'→3')" : "Strand 2 (3'→5')");
      return `${header}
        <line x1="56" y1="36" x2="56" y2="158" stroke="#38bdf8" stroke-width="6" stroke-linecap="round"/>
        <text x="56" y="30" text-anchor="middle" fill="#7dd3fc" font-size="10" font-weight="700">Template (5'→3')</text>
        <line x1="${324 - 0}" y1="36" x2="${324 - 0}" y2="158" stroke="${showRna ? "#c084fc" : "#4ade80"}" stroke-width="6" stroke-linecap="round"/>
        <text x="324" y="30" text-anchor="middle" fill="${showRna ? "#d8b4fe" : "#86efac"}" font-size="10" font-weight="700">${strandLabelR}</text>
        <rect x="64" y="64" width="94" height="60" rx="10" fill="${bColor}" opacity="0.92"/>
        <text x="111" y="102" text-anchor="middle" fill="#0f172a" font-size="24" font-weight="800">${b}</text>
        ${hbLines}
        <text x="190" y="56" text-anchor="middle" fill="#fde047" font-size="10" font-weight="700">${escHtml(hb)} H-bonds</text>
        <rect x="${222}" y="64" width="94" height="60" rx="10" fill="${rightCol}" opacity="${stepNo === 1 ? 0.6 : 0.95}"/>
        <text x="269" y="102" text-anchor="middle" fill="#0f172a" font-size="24" font-weight="800">${rightBase}</text>
        ${enzBadge}
      </svg>`;
    }

    if (dt === "rna_translation") {
      const codon = escHtml(meta.example_codon || "AUG");
      const anti = escHtml(meta.example_anticodon || "UAC");
      const aa = escHtml(meta.example_aa || "Met");
      const bColor = escHtml(meta.color || "#f97316");
      const riboOp = stepNo >= 2 ? 0.9 : 0.25;
      const trnaY = stepNo >= 3 ? 64 : 30;
      const showChain = stepNo >= 4;
      return `${header}
        ${stepNo >= 2 ? `<rect x="112" y="36" width="156" height="122" rx="22" fill="#1e293b" stroke="#64748b" stroke-width="2" opacity="${riboOp}"/>` : ""}
        <line x1="28" y1="138" x2="352" y2="138" stroke="#f97316" stroke-width="5" stroke-linecap="round"/>
        <text x="34" y="158" fill="#fdba74" font-size="10" font-weight="700">mRNA 5' → 3'</text>
        <rect x="136" y="114" width="108" height="32" rx="6" fill="${bColor}"/>
        <text x="190" y="135" text-anchor="middle" fill="#0f172a" font-size="15" font-weight="800" letter-spacing="4">${codon}</text>
        ${stepNo >= 3 ? `
          <rect x="150" y="${trnaY}" width="80" height="30" rx="6" fill="#38bdf8"/>
          <text x="190" y="${trnaY + 20}" text-anchor="middle" fill="#0f172a" font-size="14" font-weight="800" letter-spacing="3">${anti}</text>
          <line x1="168" y1="${trnaY + 30}" x2="168" y2="114" stroke="#fef08a" stroke-width="2" stroke-dasharray="4 3" class="${pulseCls}"/>
          <line x1="190" y1="${trnaY + 30}" x2="190" y2="114" stroke="#fef08a" stroke-width="2" stroke-dasharray="4 3" class="${pulseCls}"/>
          <line x1="212" y1="${trnaY + 30}" x2="212" y2="114" stroke="#fef08a" stroke-width="2" stroke-dasharray="4 3" class="${pulseCls}"/>
          <circle cx="190" cy="46" r="14" fill="#4ade80"/>
          <text x="190" y="50" text-anchor="middle" fill="#0f172a" font-size="9" font-weight="800">${aa.slice(0, 3)}</text>
        ` : ""}
        ${showChain ? `
          <circle cx="152" cy="46" r="11" fill="#a78bfa"/><line x1="163" y1="46" x2="176" y2="46" stroke="#e2e8f0" stroke-width="2"/>
          <circle cx="122" cy="46" r="11" fill="#38bdf8"/><line x1="133" y1="46" x2="141" y2="46" stroke="#e2e8f0" stroke-width="2"/>
          <text x="275" y="48" fill="#86efac" font-size="10" font-weight="700">+ ${aa} added</text>
        ` : ""}
      </svg>`;
    }

    if (dt === "disulfide") {
      const gap = stepNo === 1 ? 66 : (stepNo === 2 ? 42 : 24);
      const bonded = stepNo >= 3;
      return `${header}
        <path d="M 32 135 Q 80 35 ${190 - gap} 92" fill="none" stroke="#38bdf8" stroke-width="5" stroke-linecap="round"/>
        <path d="M 348 135 Q 300 35 ${190 + gap} 92" fill="none" stroke="#4ade80" stroke-width="5" stroke-linecap="round"/>
        <circle cx="${190 - gap}" cy="92" r="17" fill="#f97316"/>
        <text x="${190 - gap}" y="96" text-anchor="middle" fill="#0f172a" font-size="11" font-weight="800">${bonded ? "S" : "SH"}</text>
        <circle cx="${190 + gap}" cy="92" r="17" fill="#f97316"/>
        <text x="${190 + gap}" y="96" text-anchor="middle" fill="#0f172a" font-size="11" font-weight="800">${bonded ? "S" : "SH"}</text>
        ${bonded
          ? `<line x1="${190 - gap + 16}" y1="92" x2="${190 + gap - 16}" y2="92" stroke="#fef08a" stroke-width="6" class="${pulseCls}"/>
             <text x="190" y="64" text-anchor="middle" fill="#fde047" font-size="11" font-weight="700">Covalent S–S (~2.05 Å)</text>`
          : `<line x1="${190 - gap + 18}" y1="92" x2="${190 + gap - 18}" y2="92" stroke="#94a3b8" stroke-width="2" stroke-dasharray="4 4" class="${pulseCls}"/>
             <text x="190" y="64" text-anchor="middle" fill="#cbd5e1" font-size="10">${stepNo === 2 ? "Oxidation (−2H)" : "CYS thiols approaching"}</text>`}
        <text x="190" y="156" text-anchor="middle" fill="#94a3b8" font-size="10">${stepNo === 4 ? "Locks folded loops against unfolding" : "Chain A / Loop 1  ↔  Chain B / Loop 2"}</text>
      </svg>`;
    }

    if (dt === "metal_ion") {
      const sym = escHtml(meta.ion_symbol || "ZN");
      const col = escHtml(meta.color || "#64748b");
      const showBonds = stepNo >= 2 && vs !== "removed";
      const coords = [[86, 54, "HIS"], [294, 54, "HIS"], [86, 134, "CYS"], [294, 134, "CYS"]];
      const ionOp = vs === "removed" ? 0.25 : 1;
      return `${header}
        ${coords.map(([x, y, lbl]) => `
          ${showBonds ? `<line x1="${x}" y1="${y}" x2="190" y2="94" stroke="#38bdf8" stroke-width="2.5" stroke-dasharray="5 4" class="${pulseCls}"/>` : ""}
          <circle cx="${x}" cy="${y}" r="18" fill="#1e293b" stroke="#94a3b8" stroke-width="2"/>
          <text x="${x}" y="${y + 4}" text-anchor="middle" fill="#e2e8f0" font-size="10" font-weight="700">${lbl}</text>
        `).join("")}
        <circle cx="190" cy="94" r="24" fill="${col}" opacity="${ionOp}" stroke="${vs === "removed" ? "#ef4444" : "#fef08a"}" stroke-width="3"/>
        <text x="190" y="99" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">${sym}</text>
        <text x="190" y="164" text-anchor="middle" fill="#cbd5e1" font-size="10">${escHtml(meta.geometry || "Coordination")} shell${vs === "removed" ? " (ion stripped)" : ""}</text>
      </svg>`;
    }

    if (dt === "water") {
      return `${header}
        ${stepNo >= 2 ? `
          <line x1="115" y1="86" x2="164" y2="92" stroke="#7dd3fc" stroke-width="2.5" stroke-dasharray="4 4" class="${pulseCls}"/>
          <line x1="216" y1="92" x2="265" y2="86" stroke="#7dd3fc" stroke-width="2.5" stroke-dasharray="4 4" class="${pulseCls}"/>
          <rect x="44" y="66" width="72" height="40" rx="8" fill="#1e293b" stroke="#94a3b8" stroke-width="1.5"/>
          <text x="80" y="90" text-anchor="middle" fill="#e2e8f0" font-size="10" font-weight="700">Polar C=O</text>
          <rect x="264" y="66" width="72" height="40" rx="8" fill="#1e293b" stroke="#94a3b8" stroke-width="1.5"/>
          <text x="300" y="90" text-anchor="middle" fill="#e2e8f0" font-size="10" font-weight="700">Polar N–H</text>
        ` : ""}
        <circle cx="190" cy="92" r="22" fill="#2563eb"/>
        <text x="190" y="96" text-anchor="middle" fill="#fff" font-size="12" font-weight="800">O δ−</text>
        <circle cx="164" cy="122" r="11" fill="#93c5fd"/><text x="164" y="126" text-anchor="middle" fill="#0f172a" font-size="9" font-weight="800">H+</text>
        <circle cx="216" cy="122" r="11" fill="#93c5fd"/><text x="216" y="126" text-anchor="middle" fill="#0f172a" font-size="9" font-weight="800">H+</text>
        <text x="190" y="160" text-anchor="middle" fill="#bae6fd" font-size="10">${stepNo === 4 ? "Hydrophobic residues pack inward away from H₂O" : "Dynamic H-bond solvation & bridging"}</text>
      </svg>`;
    }

    if (dt === "amino_acid") {
      const code = escHtml(meta.resname || "ALA");
      const col = escHtml(meta.color || "#f59e0b");
      const lbl = escHtml(meta.label || "Side chain");
      const pep = stepNo >= 2;
      return `${header}
        <line x1="48" y1="112" x2="332" y2="112" stroke="${pep ? "#38bdf8" : "#475569"}" stroke-width="5" stroke-linecap="round"/>
        <circle cx="190" cy="112" r="16" fill="#0ea5e9"/>
        <text x="190" y="116" text-anchor="middle" fill="#0f172a" font-size="10" font-weight="800">Cα</text>
        <line x1="190" y1="96" x2="190" y2="68" stroke="#e2e8f0" stroke-width="4"/>
        <circle cx="190" cy="56" r="22" fill="${col}"/>
        <text x="190" y="60" text-anchor="middle" fill="#0f172a" font-size="12" font-weight="800">${code}</text>
        ${pep ? `
          <rect x="64" y="96" width="54" height="32" rx="6" fill="#1e293b" stroke="#38bdf8" stroke-width="1.5"/>
          <text x="91" y="116" text-anchor="middle" fill="#7dd3fc" font-size="10" font-weight="700">N–H</text>
          <rect x="262" y="96" width="54" height="32" rx="6" fill="#1e293b" stroke="#38bdf8" stroke-width="1.5"/>
          <text x="289" y="116" text-anchor="middle" fill="#7dd3fc" font-size="10" font-weight="700">C=O</text>
          <line x1="118" y1="112" x2="174" y2="112" stroke="#fef08a" stroke-width="2" stroke-dasharray="4 3" class="${pulseCls}"/>
          <line x1="206" y1="112" x2="262" y2="112" stroke="#fef08a" stroke-width="2" stroke-dasharray="4 3" class="${pulseCls}"/>
        ` : ""}
        <text x="190" y="156" text-anchor="middle" fill="#e2e8f0" font-size="10.5" font-weight="600">${lbl}${stepNo >= 3 ? " — contributes to local fold" : ""}</text>
      </svg>`;
    }

    // Default: ligand binding pocket
    const ligName = escHtml(meta.ligand_key || data.canonical_key || "LIG");
    const lx = stepNo === 1 ? 112 : 190;
    return `${header}
      <path d="M 122 50 Q 122 146 190 146 Q 258 146 258 50" fill="none" stroke="#64748b" stroke-width="10" stroke-linecap="round"/>
      <rect x="${lx - 30}" y="76" width="60" height="36" rx="10" fill="#14b8a6"/>
      <text x="${lx}" y="98" text-anchor="middle" fill="#0f172a" font-size="11" font-weight="800">${ligName.slice(0, 6)}</text>
      ${stepNo >= 3 ? `
        <line x1="142" y1="94" x2="160" y2="94" stroke="#fef08a" stroke-width="2.5" stroke-dasharray="4 3" class="${pulseCls}"/>
        <line x1="220" y1="94" x2="238" y2="94" stroke="#fef08a" stroke-width="2.5" stroke-dasharray="4 3" class="${pulseCls}"/>
        <line x1="190" y1="112" x2="190" y2="138" stroke="#fef08a" stroke-width="2.5" stroke-dasharray="4 3" class="${pulseCls}"/>
      ` : ""}
      <text x="190" y="166" text-anchor="middle" fill="#cbd5e1" font-size="10">Non-covalent pocket recognition (conceptual)</text>
    </svg>`;
  }

  function renderProcessStep(idx) {
    if (!structProcData || !Array.isArray(structProcData.steps) || !structProcData.steps.length) return;
    const total = structProcData.steps.length;
    structProcStepIdx = ((idx % total) + total) % total;
    const step = structProcData.steps[structProcStepIdx];
    const svgWrap = document.getElementById("structProcessSvgWrap");
    const stepTitle = document.getElementById("structProcessStepTitle");
    const stepCaption = document.getElementById("structProcessStepCaption");
    const dotsWrap = document.getElementById("structProcessDots");
    const st = document.getElementById("structProcessStatus");

    if (svgWrap) svgWrap.innerHTML = buildProcessSvg(structProcData, step);
    if (stepTitle) stepTitle.textContent = step.title || "";
    if (stepCaption) stepCaption.textContent = step.caption || "";
    if (st) st.textContent = `Step ${structProcStepIdx + 1}/${total}`;
    if (dotsWrap) {
      dotsWrap.innerHTML = "";
      structProcData.steps.forEach((s, i) => {
        const dot = document.createElement("button");
        dot.type = "button";
        dot.className = "process-dot" + (i === structProcStepIdx ? " active" : "");
        dot.title = `${s.step_number}. ${s.phase}`;
        dot.setAttribute("aria-label", `Go to step ${i + 1}: ${s.phase}`);
        dot.addEventListener("click", () => {
          stopProcessAnimation();
          renderProcessStep(i);
        });
        dotsWrap.appendChild(dot);
      });
    }
  }

  function playProcessAnimation() {
    if (!structProcData || !Array.isArray(structProcData.steps) || !structProcData.steps.length) return;
    stopProcessAnimation();
    const advance = () => {
      if (!structProcData) return;
      renderProcessStep(structProcStepIdx);
      const step = structProcData.steps[structProcStepIdx];
      const baseMs = Number((step && step.duration_ms) || 1800);
      const waitMs = Math.max(350, Math.round(baseMs / _procSpeed()));
      const st = document.getElementById("structProcessStatus");
      if (st) st.textContent = `Playing ${structProcStepIdx + 1}/${structProcData.steps.length} (${_procSpeed()}×)`;
      structProcTimerId = setTimeout(() => {
        structProcStepIdx = (structProcStepIdx + 1) % structProcData.steps.length;
        advance();
      }, waitMs);
    };
    advance();
  }

  async function loadProcessAnimationForEntity(entityKey, moleculeType = "") {
    const panel = document.getElementById("structProcessPanel");
    if (!panel) return;
    stopProcessAnimation();
    try {
      const qs = moleculeType ? `?molecule_type=${encodeURIComponent(moleculeType)}` : "";
      const data = await fetchJsonCached(`${API_URL}/api/v1/structure/process/${encodeURIComponent(entityKey)}${qs}`);
      structProcData = data;
      structProcStepIdx = 0;
      panel.style.display = "flex";
      const t = document.getElementById("structProcessTitle");
      const d = document.getElementById("structProcessDisclaimer");
      if (t) t.textContent = data.title || "Biological Process";
      if (d) d.textContent = data.disclaimer || "";
      renderProcessStep(0);
      // Honor prefers-reduced-motion: do not auto-play when reduced motion is requested
      if (_procReducedMotion()) {
        const st = document.getElementById("structProcessStatus");
        if (st) st.textContent = `Step 1/${(data.steps || []).length} (reduced motion)`;
      }
    } catch (_) {
      panel.style.display = "none";
    }
  }

  function rasterizeSvgToPngDataUrl(svgString, width = 480, height = 228) {
    return new Promise((resolve, reject) => {
      const blob = new Blob([svgString], { type: "image/svg+xml;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = () => {
        const cv = document.createElement("canvas");
        cv.width = width;
        cv.height = height;
        const ctx = cv.getContext("2d");
        ctx.fillStyle = "#0b1120";
        ctx.fillRect(0, 0, width, height);
        ctx.drawImage(img, 0, 0, width, height);
        URL.revokeObjectURL(url);
        resolve(cv.toDataURL("image/png"));
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        reject(new Error("Could not rasterize process SVG frame."));
      };
      img.src = url;
    });
  }

  (function bindProcessAnimationControls() {
    const playBtn = document.getElementById("structProcPlayBtn");
    const pauseBtn = document.getElementById("structProcPauseBtn");
    const prevBtn = document.getElementById("structProcPrevBtn");
    const nextBtn = document.getElementById("structProcNextBtn");
    const resetBtn = document.getElementById("structProcResetBtn");
    const speedSel = document.getElementById("structProcSpeedSelect");
    const gifBtn = document.getElementById("structProcExportGifBtn");

    if (playBtn) playBtn.addEventListener("click", playProcessAnimation);
    if (pauseBtn) pauseBtn.addEventListener("click", stopProcessAnimation);
    if (prevBtn) prevBtn.addEventListener("click", () => { stopProcessAnimation(); renderProcessStep(structProcStepIdx - 1); });
    if (nextBtn) nextBtn.addEventListener("click", () => { stopProcessAnimation(); renderProcessStep(structProcStepIdx + 1); });
    if (resetBtn) resetBtn.addEventListener("click", () => { stopProcessAnimation(); renderProcessStep(0); });
    if (speedSel) speedSel.addEventListener("change", () => { if (structProcTimerId != null) playProcessAnimation(); });
    if (gifBtn) {
      gifBtn.addEventListener("click", async () => {
        if (!structProcData || !Array.isArray(structProcData.steps) || !structProcData.steps.length) return;
        const st = document.getElementById("structProcessStatus");
        gifBtn.disabled = true;
        try {
          const frames = [];
          for (const step of structProcData.steps) {
            const svg = buildProcessSvg(structProcData, step);
            const png = await rasterizeSvgToPngDataUrl(svg, 480, 228);
            frames.push(png);
          }
          const durationMs = Math.max(200, Math.round(1400 / _procSpeed()));
          const safe = String(structProcData.canonical_key || "process").replace(/[^a-zA-Z0-9_-]/g, "_");
          await postFramesForGif(frames, `sutra_process_${safe}.gif`, durationMs);
          if (st) st.textContent = `Exported ${frames.length}-step GIF`;
        } catch (err) {
          if (st) st.textContent = `GIF error: ${err.message}`;
        } finally {
          gifBtn.disabled = false;
        }
      });
    }
  })();

  async function requestExplainForPart(params) {
    const chain = String(params.chain || "A");
    const resname = String(params.resname || "UNK").toUpperCase();
    const resseq = params.resseq != null && Number.isFinite(Number(params.resseq)) ? Number(params.resseq) : null;
    const chObj = lastStructData ? (lastStructData.chains || []).find((c) => c.chain_id === chain) : null;
    const nearby = findNearbyAtoms(chain, resname, resseq, params.x, params.y, params.z, 3.5);
    const gap = findNeighborGap(chain, resseq);
    const seqOffset = (lastStructMap && lastStructMap.chain_id === chain && Number.isFinite(lastStructMap.n_terminal_offset))
      ? Number(lastStructMap.n_terminal_offset)
      : 0;
    const payload = {
      chain,
      resname,
      resseq,
      icode: params.icode || "",
      element: params.element || "",
      atom_name: params.atom_name || "",
      record_type: params.record_type || "ATOM",
      molecule_type: params.molecule_type || (chObj ? chObj.molecule_type : null),
      x: params.x != null ? Number(params.x) : null,
      y: params.y != null ? Number(params.y) : null,
      z: params.z != null ? Number(params.z) : null,
      partner_disulfides: (lastStructData && lastStructData.disulfide_bonds) || [],
      nearby_atoms: nearby,
      neighbor_gap: gap,
      uniprot_features: (stashedUniprotFeatures.features && stashedUniprotFeatures.features.length) ? stashedUniprotFeatures.features : null,
      uniprot_accession: stashedUniprotFeatures.accession || null,
      sequence_offset: seqOffset,
    };

    const explainCacheKey = [
      resname,
      payload.molecule_type || "",
      chain,
      resseq != null ? resseq : "",
      payload.icode || "",
      payload.atom_name || "",
      payload.element || "",
      payload.record_type || "",
      payload.uniprot_accession || "",
    ].join("|");

    if (_structExplainCache.has(explainCacheKey)) {
      renderPartInspector(_structExplainCache.get(explainCacheKey), params);
      return;
    }

    if (_structExplainAbort) {
      try { _structExplainAbort.abort(); } catch (_) {}
    }
    _structExplainAbort = new AbortController();
    const myAbort = _structExplainAbort;

    try {
      const resp = await fetch(`${API_URL}/api/v1/structure/explain`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: myAbort.signal,
      });
      const data = await safeParseJson(resp);
      if (!resp.ok) throw new Error(data.detail || "Explain request failed.");
      _structExplainCache.set(explainCacheKey, data);
      renderPartInspector(data, params);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      const emptyEl = document.getElementById("structInspectorEmpty");
      if (emptyEl) {
        emptyEl.style.display = "block";
        emptyEl.textContent = `Could not fetch explanation: ${err.message}`;
      }
    }
  }

  function handleAtomPick(atom) {
    if (!atom) return;
    const resname = atom.resn || atom.resname || "";
    const resseq = atom.resi ?? atom.resseq ?? null;
    const atomName = atom.atom || atom.name || "";
    const elem = atom.elem || atom.element || "?";
    const chain = atom.chain || "A";
    const label = `${chain}:${resname}${resseq ?? ""} ${atomName} (${elem})`;
    const coordStr = `(${Number(atom.x).toFixed(2)}, ${Number(atom.y).toFixed(2)}, ${Number(atom.z).toFixed(2)})`;
    const bf = atom.b != null ? atom.b : (atom.b_factor != null ? atom.b_factor : null);
    if (structMeasureMode) {
      structMeasurePicked.push({ label, x: Number(atom.x), y: Number(atom.y), z: Number(atom.z) });
      if (structMeasurePicked.length === 1) {
        if (structAtomInspectorBar) {
          structAtomInspectorBar.style.display = "block";
          structAtomInspectorBar.textContent = `Ruler A: ${label} ${coordStr} — click a 2nd atom to measure Å distance.`;
        }
      } else if (structMeasurePicked.length >= 2) {
        const a = structMeasurePicked[0];
        const b = structMeasurePicked[1];
        const dx = b.x - a.x, dy = b.y - a.y, dz = b.z - a.z;
        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz).toFixed(3);
        if (structAtomInspectorBar) {
          structAtomInspectorBar.style.display = "block";
          structAtomInspectorBar.innerHTML = `<strong>Distance:</strong> ${escHtml(dist)} &Aring; &nbsp;|&nbsp; ${escHtml(a.label)} &harr; ${escHtml(b.label)}`;
        }
        if (structViewer) {
          try {
            structViewer.removeAllShapes();
            structViewer.removeAllLabels();
            structViewer.addLine({ start: { x: a.x, y: a.y, z: a.z }, end: { x: b.x, y: b.y, z: b.z }, dashed: true, color: "#facc15", linewidth: 3 });
            structViewer.addLabel(`${dist} Å`, { position: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, z: (a.z + b.z) / 2 }, backgroundColor: "#0f172a", fontColor: "#facc15", fontSize: 12 });
            structViewer.render();
          } catch (_) {}
        }
        structMeasurePicked = [];
      }
      return;
    }
    if (structAtomInspectorBar) {
      structAtomInspectorBar.style.display = "block";
      structAtomInspectorBar.innerHTML = `<strong>Atom:</strong> ${escHtml(label)} &nbsp;|&nbsp; <strong>XYZ:</strong> ${escHtml(coordStr)}${bf != null ? ` &nbsp;|&nbsp; <strong>B-factor/pLDDT:</strong> ${escHtml(Number(bf).toFixed(2))}` : ""}`;
    }
    structActiveSelection = {
      chain,
      resseq,
      resname,
      molecule_type: null,
      record_type: atom.hetflag ? "HETATM" : "ATOM",
      atom_name: atomName,
      bonds: [],
    };
    if (structViewer) {
      applyStructStyle(chain, resseq);
    }
    if (typeof window.__sutraOn3dResiduePick === "function") {
      window.__sutraOn3dResiduePick(chain, resseq, resname, atomName, elem);
    }
    requestExplainForPart({
      chain,
      resname,
      resseq,
      icode: atom.icode || "",
      element: elem,
      atom_name: atomName,
      record_type: atom.hetflag ? "HETATM" : "ATOM",
      x: atom.x,
      y: atom.y,
      z: atom.z,
      b: bf,
    });
  }

  function resolveEffectiveStyle() {
    const raw = (structStyleSelect && structStyleSelect.value) || currentStructStyle || "auto";
    currentStructStyle = raw;
    if (raw !== "auto") return raw;
    if (!lastStructData) return "cartoon";
    if (lastStructData.has_small_molecule && !(lastStructData.chains || []).length) return "ball_and_stick";
    if (lastStructData.render_hint === "sphere") return "sphere";
    if (lastStructData.render_hint === "stick") return "stick";
    return "cartoon";
  }

  function _visChecked(id) {
    const el = document.getElementById(id);
    return el ? el.checked : true;
  }

  function _chainMetaForSelection(chainId, resname) {
    const rn = String(resname || "").toUpperCase();
    const isIon = ION_RESNS.includes(rn);
    const isWater = WATER_RESNS.includes(rn);
    const ch = lastStructData ? (lastStructData.chains || []).find((c) => c.chain_id === chainId) : null;
    const isNA = Boolean(ch && (ch.molecule_type === "dna" || ch.molecule_type === "rna")) || Boolean(normalizeBaseLetter(rn));
    const isLigand = Boolean(!ch && !isIon && !isWater);
    const hasFullBackbone = ch ? ch.has_full_backbone !== false : (lastStructData ? lastStructData.has_full_backbone !== false : true);
    return { ch, isIon, isWater, isNA, isLigand, hasFullBackbone };
  }

  function applyStructStyle(highlightChain, highlightResseq, coordinationBonds) {
    if (!structViewer || !lastStructData) return;
    const style = resolveEffectiveStyle();
    const colorMode = (structColorSelect && structColorSelect.value) || "chain";
    const overrideSphere = isOverrideSphereEnabled();

    // If called with no explicit highlight, keep current active selection
    const effChain = highlightChain !== undefined ? highlightChain : (structActiveSelection ? structActiveSelection.chain : null);
    const effResseq = highlightResseq !== undefined ? highlightResseq : (structActiveSelection ? structActiveSelection.resseq : null);
    const effBonds = Array.isArray(coordinationBonds)
      ? coordinationBonds
      : (structActiveSelection && Array.isArray(structActiveSelection.bonds) ? structActiveSelection.bonds : []);

    structViewer.removeAllSurfaces();
    structViewer.removeAllShapes();
    structViewer.removeAllLabels();
    structViewer.setStyle({}, {});

    const showProt = _visChecked("structVisProtein");
    const showDna = _visChecked("structVisDna");
    const showRna = _visChecked("structVisRna");
    const showLig = _visChecked("structVisLigands");
    const showIon = _visChecked("structVisIons");
    const showWat = _visChecked("structVisWaters");

    const chains = lastStructData.chains || [];
    if (!chains.length && lastStructData.has_small_molecule) {
      if (showLig) {
        const smSpec = buildShapePreservingSpec(style, { colorscheme: "Jmol" }, { isLigand: true, hasFullBackbone: false });
        structViewer.setStyle({}, smSpec);
      }
    } else {
      chains.forEach((ch, idx) => {
        if (structHiddenChains.has(ch.chain_id)) return;
        const mtype = ch.molecule_type;
        if (mtype === "protein" && !showProt) return;
        if (mtype === "dna" && !showDna) return;
        if (mtype === "rna" && !showRna) return;
        const chainColor = CHAIN_COLORS[idx % CHAIN_COLORS.length];

        if (mtype === "dna" || mtype === "rna") {
          const naColorOpt = colorMode === "element"
            ? { colorscheme: "Jmol" }
            : (colorMode === "ss" ? { colorscheme: "ssJmol" } : { color: chainColor });
          const naSpec = buildShapePreservingSpec(style, naColorOpt, {
            isNucleicAcid: true,
            hasFullBackbone: ch.has_full_backbone !== false,
          });
          structViewer.setStyle({ chain: ch.chain_id }, naSpec);
          if (colorMode === "base" || colorMode === "chain") {
            Object.entries(BASE_COLORS).forEach(([rn, hex]) => {
              const baseSpec = buildShapePreservingSpec(style, { color: hex }, {
                isNucleicAcid: true,
                hasFullBackbone: ch.has_full_backbone !== false,
              });
              structViewer.addStyle({ chain: ch.chain_id, resn: rn }, baseSpec);
            });
          }
        } else {
          let styleObj;
          if (colorMode === "element") styleObj = { colorscheme: "Jmol" };
          else if (colorMode === "ss") styleObj = { colorscheme: "ssJmol" };
          else if (colorMode === "bfactor") styleObj = { colorscheme: { prop: "b", gradient: "roygb", min: 0, max: 100 } };
          else styleObj = { color: chainColor };
          const protSpec = buildShapePreservingSpec(style, styleObj, {
            isNucleicAcid: false,
            hasFullBackbone: ch.has_full_backbone !== false,
          });
          structViewer.setStyle({ chain: ch.chain_id }, protSpec);
        }
      });

      if (showLig) {
        structViewer.setStyle(
          { hetflag: true, not: { resn: WATER_RESNS.concat(ION_RESNS) } },
          buildShapePreservingSpec(style, { colorscheme: "Jmol" }, { isLigand: true })
        );
      }
      if (showIon) {
        structViewer.setStyle({ resn: ION_RESNS }, buildShapePreservingSpec(style, { colorscheme: "Jmol" }, { isIon: true }));
      }
      if (showWat) {
        structViewer.setStyle({ resn: WATER_RESNS }, buildShapePreservingSpec(style, { color: "#60a5fa" }, { isWater: true }));
      }
    }

    // Highlight all matching nucleotide bases when a base filter (A/T/G/C/U) is active
    if (structActiveBaseFilter && BASE_METADATA[structActiveBaseFilter]) {
      const bm = BASE_METADATA[structActiveBaseFilter];
      const baseSel = { resn: bm.resns };
      const hiSpec = buildShapePreservingSpec(style, { color: bm.color }, {
        isNucleicAcid: true,
        hasFullBackbone: true,
        isHighlight: true,
        overrideSphere,
      });
      // Soften non-matching nucleic acids slightly so filtered bases stand out sharply
      chains.forEach((ch) => {
        if ((ch.molecule_type === "dna" || ch.molecule_type === "rna") && !structHiddenChains.has(ch.chain_id)) {
          structViewer.setStyle(
            { chain: ch.chain_id, not: baseSel },
            buildShapePreservingSpec(style, { color: "#475569", opacity: 0.45 }, {
              isNucleicAcid: true,
              hasFullBackbone: ch.has_full_backbone !== false,
            })
          );
          structViewer.setStyle({ chain: ch.chain_id, resn: bm.resns }, hiSpec);
        }
      });
    }

    // Highlight coordination / disulfide partner residues in place (preserving shape!)
    if (Array.isArray(effBonds) && effBonds.length) {
      effBonds.forEach((b) => {
        if ((b.type === "disulfide_bond" || b.type === "coordination_or_contact") && b.partner_chain && b.partner_res_label) {
          const pRes = parseInt(String(b.partner_res_label), 10);
          if (Number.isFinite(pRes)) {
            const partnerMeta = _chainMetaForSelection(b.partner_chain, b.partner_resname || "");
            const pColor = b.type === "disulfide_bond" ? "#f97316" : "#38bdf8";
            structViewer.addStyle(
              { chain: b.partner_chain, resi: pRes },
              buildShapePreservingSpec(style, { color: pColor }, {
                isNucleicAcid: partnerMeta.isNA,
                hasFullBackbone: partnerMeta.hasFullBackbone,
                isIon: partnerMeta.isIon,
                isWater: partnerMeta.isWater,
                isLigand: partnerMeta.isLigand,
                isHighlight: true,
                overrideSphere,
              })
            );
          }
        }
      });
    }

    // Highlight primary selected residue/base/atom WITHOUT forcing sphere unless opted in
    if (effChain && effResseq != null) {
      const selResn = (structActiveSelection && structActiveSelection.resname) || "";
      const selMeta = _chainMetaForSelection(effChain, selResn);
      const selFilter = { chain: effChain, resi: effResseq };
      const hiColor = "#facc15";
      const hiSpec = buildShapePreservingSpec(style, { color: hiColor }, {
        isNucleicAcid: selMeta.isNA,
        hasFullBackbone: selMeta.hasFullBackbone,
        isIon: selMeta.isIon,
        isWater: selMeta.isWater,
        isLigand: selMeta.isLigand,
        isHighlight: true,
        overrideSphere,
      });
      structViewer.addStyle(selFilter, hiSpec);
      try {
        structViewer.addSurface(window.$3Dmol.SurfaceType.VDW, { opacity: 0.25, color: "#38bdf8" }, selFilter);
      } catch (_) {}
      try {
        const lblText = `${effChain}:${selResn || "RES"} ${effResseq}`;
        structViewer.addLabel(lblText, {
          sel: selFilter,
          backgroundColor: "#0f172a",
          backgroundOpacity: 0.85,
          fontColor: "#fef08a",
          fontSize: 12,
          borderColor: "#facc15",
          borderThickness: 1,
        });
      } catch (_) {}
    }

    if (structSurfaceChk && structSurfaceChk.checked) {
      try {
        structViewer.addSurface(window.$3Dmol.SurfaceType.VDW, { opacity: 0.4, color: "#94a3b8" }, { hetflag: false });
      } catch (_) {}
    }
    try {
      structViewer.setClickable({}, true, (atom) => handleAtomPick(atom));
    } catch (_) {}
    structViewer.render();
  }

  function updateBackboneNotice() {
    if (!structViewerNotice || !lastStructData) return;
    if (lastStructData.has_small_molecule && !(lastStructData.chains || []).length) {
      structViewerNotice.style.display = "block";
      structViewerNotice.textContent = `Small molecule (${(lastStructData.format || "").toUpperCase()}, formula ${lastStructData.molecular_formula || "N/A"}) — rendered in Ball-and-Stick / CPK element colors.`;
      return;
    }
    if (lastStructData.has_full_backbone === false) {
      const hint = lastStructData.render_hint === "sphere" ? "Sphere" : "Stick";
      const curStyle = (structStyleSelect && structStyleSelect.value) || "auto";
      structViewerNotice.style.display = "block";
      if (curStyle === "cartoon") {
        structViewerNotice.textContent =
          `Cartoon ribbon is unavailable for skeleton / CA-only structures missing full backbone atoms. Switch Style to ${hint} or Smart Auto.`;
      } else {
        structViewerNotice.textContent =
          `Incomplete backbone detected — auto-selected ${hint} style so atoms remain clearly visible.`;
      }
    } else if (structViewer) {
      structViewerNotice.style.display = "none";
      structViewerNotice.textContent = "";
    }
  }

  async function render3DStructure(rawText, fmt) {
    if (!structViewerBox) return;
    stopStructMotion();
    if (structViewerNotice && lastStructData && lastStructData.has_full_backbone !== false) {
      structViewerNotice.style.display = "none";
    }
    try {
      const $3Dmol = await load3DmolScript();
      structViewerBox.innerHTML = "";
      structViewer = $3Dmol.createViewer(structViewerBox, { backgroundColor: "#0f172a" });
      const rawFmt = (fmt || "pdb").toLowerCase();
      const molFmt = rawFmt === "mmcif" ? "cif" : (["sdf", "mol", "mol2", "xyz"].includes(rawFmt) ? rawFmt : "pdb");
      structViewer.addModel(rawText, molFmt);
      applyStructStyle(null, null);
      structViewer.zoomTo();
      structViewer.render();
      updateBackboneNotice();
    } catch (err) {
      structViewer = null;
      if (structViewerNotice) {
        structViewerNotice.style.display = "block";
        structViewerNotice.textContent = "3D WebGL viewer unavailable offline — showing parsed structure data & clickable atom table below.";
      }
      structViewerBox.innerHTML = `<div class="struct-viewer-fallback">3D WebGL viewer unavailable offline (${escHtml(err.message)}).<br>All parsed chains, residues, DNA/RNA sequences, small-molecule formulas, atom coordinates, and editing remain available below.</div>`;
    }
  }

  function renderStructResidues(chainId) {
    const strip = document.getElementById("structResidueStrip");
    const infoEl = document.getElementById("structSelectedResInfo");
    if (!strip || !lastStructData) return;
    strip.innerHTML = "";
    const chain = (lastStructData.chains || []).find((c) => c.chain_id === chainId) || (lastStructData.chains || [])[0];
    if (!chain) return;

    const mapByLabel = {};
    if (lastStructMap && lastStructMap.chain_id === chain.chain_id) {
      (lastStructMap.mapping || []).forEach((m) => {
        if (m.pdb_res_label) mapByLabel[m.pdb_res_label] = m;
      });
    }

    const maxRes = Math.min(chain.residues.length, 600);
    for (let i = 0; i < maxRes; i++) {
      const r = chain.residues[i];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "struct-res-btn";
      const bLetter = normalizeBaseLetter(r.resname);
      if (bLetter) {
        btn.dataset.baseLetter = bLetter;
        btn.classList.add(`base-chip-${bLetter}`);
        if (structActiveBaseFilter === bLetter) btn.classList.add("base-filtered");
      }
      const mapped = mapByLabel[r.res_label];
      if (mapped) {
        if (mapped.match_status === "exact") btn.classList.add("mapped-exact");
        else if (mapped.match_status === "mismatch") btn.classList.add("mapped-mismatch");
      }
      btn.textContent = `${r.code_1}${r.res_label}`;
      btn.title = `${chain.chain_id}:${r.resname} ${r.res_label} (seq #${r.seq_index}, atoms: ${r.atom_count})`;
      btn.addEventListener("click", () => {
        strip.querySelectorAll(".struct-res-btn.selected").forEach((el) => el.classList.remove("selected"));
        btn.classList.add("selected");
        const mapTxt = mapped && mapped.query_index
          ? ` • Query pos #${mapped.query_index} (${mapped.query_aa}, ${mapped.match_status})`
          : "";
        if (infoEl) {
          infoEl.textContent = `Chain ${chain.chain_id}: ${r.resname} ${r.res_label} (${r.code_1}) • ${r.atom_count} atom(s)${mapTxt}`;
        }
        structActiveSelection = {
          chain: chain.chain_id,
          resseq: r.pdb_resseq,
          resname: r.resname,
          molecule_type: r.molecule_type || chain.molecule_type,
          record_type: "ATOM",
          bonds: [],
        };
        if (structViewer) {
          applyStructStyle(chain.chain_id, r.pdb_resseq);
          structViewer.zoomTo({ chain: chain.chain_id, resi: r.pdb_resseq });
          structViewer.render();
        }
        requestExplainForPart({
          chain: chain.chain_id,
          resname: r.resname,
          resseq: r.pdb_resseq,
          icode: r.icode || "",
          molecule_type: r.molecule_type || chain.molecule_type,
          record_type: "ATOM",
          x: r.ca_coords ? r.ca_coords[0] : null,
          y: r.ca_coords ? r.ca_coords[1] : null,
          z: r.ca_coords ? r.ca_coords[2] : null,
        });
      });
      strip.appendChild(btn);
    }
    if (chain.residues.length > maxRes) {
      const note = document.createElement("span");
      note.style.cssText = "font-size:12.5px; color:var(--text-muted); padding:4px;";
      note.textContent = `Showing first ${maxRes} of ${chain.residues.length} residues.`;
      strip.appendChild(note);
    }
  }

  function renderStructureData(data) {
    lastStructData = data;
    if (structResultsCard) structResultsCard.style.display = "block";
    const kicker = document.getElementById("structResultKicker");
    const title = document.getElementById("structResultTitle");
    if (kicker) kicker.textContent = `${(data.format || "PDB").toUpperCase()}${data.pdb_id ? " • " + data.pdb_id : ""}${data.experimental_method ? " • " + data.experimental_method : ""}`;
    if (title) title.textContent = data.title || data.pdb_id || data.provenance?.source || "Parsed Structure";

    const warns = document.getElementById("structWarnings");
    if (warns) warns.textContent = (data.warnings || []).length ? "Warnings: " + data.warnings.join(" | ") : "";

    const stats = document.getElementById("structStatsGrid");
    if (stats) {
      const totalRes = (data.chains || []).reduce((acc, c) => acc + c.length, 0);
      const isSmallMol = data.has_small_molecule && !(data.chains || []).length;
      if (isSmallMol) {
        stats.innerHTML = `
          <div class="stat-box"><div class="label">Format</div><div class="value">${escHtml((data.format || "").toUpperCase())}</div></div>
          <div class="stat-box"><div class="label">Formula</div><div class="value mono">${escHtml(data.molecular_formula || "—")}</div></div>
          <div class="stat-box"><div class="label">Atoms</div><div class="value">${escHtml(data.atom_count)}</div></div>
          <div class="stat-box"><div class="label">Bonds</div><div class="value">${escHtml(data.bond_count || 0)}</div></div>
          <div class="stat-box"><div class="label">Records</div><div class="value">${escHtml(data.record_count || 1)}</div></div>
          <div class="stat-box"><div class="label">Style Hint</div><div class="value">Ball &amp; Stick</div></div>
        `;
      } else {
        const typesLabel = (data.molecule_types || []).join(", ") || "—";
        stats.innerHTML = `
          <div class="stat-box"><div class="label">Chains</div><div class="value">${(data.chains || []).length}</div></div>
          <div class="stat-box"><div class="label">Residues / Bases</div><div class="value">${totalRes}</div></div>
          <div class="stat-box"><div class="label">ATOMs</div><div class="value">${escHtml(data.atom_count)}</div></div>
          <div class="stat-box"><div class="label">Types</div><div class="value" style="font-size:13px;">${escHtml(typesLabel)}</div></div>
          <div class="stat-box"><div class="label">Resolution</div><div class="value">${data.resolution_angstrom != null ? data.resolution_angstrom.toFixed(2) + " Å" : "N/A"}</div></div>
          <div class="stat-box"><div class="label">Ligands / Waters</div><div class="value">${(data.ligands || []).length} / ${escHtml(data.water_count)}</div></div>
        `;
      }
    }

    const isEdited = data.provenance && data.provenance.source_type === "locally_edited";
    if (structEditedBadge) structEditedBadge.style.display = isEdited ? "inline-flex" : "none";
    if (structToRnaBtn) {
      const hasNA = (data.chains || []).some((c) => c.molecule_type === "dna" || c.molecule_type === "rna");
      structToRnaBtn.style.display = hasNA ? "inline-flex" : "none";
    }
    if (structChainVisContainer) {
      structChainVisContainer.innerHTML = "";
      (data.chains || []).forEach((ch) => {
        const lbl = document.createElement("label");
        lbl.style.cssText = "display:inline-flex; align-items:center; gap:3px; background:#e2e8f0; padding:1px 6px; border-radius:999px;";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !structHiddenChains.has(ch.chain_id);
        cb.addEventListener("change", () => {
          if (cb.checked) structHiddenChains.delete(ch.chain_id);
          else structHiddenChains.add(ch.chain_id);
          applyStructStyle();
        });
        lbl.appendChild(cb);
        lbl.appendChild(document.createTextNode(`${ch.chain_id} (${ch.molecule_type})`));
        structChainVisContainer.appendChild(lbl);
      });
    }

    const atomTable = document.getElementById("structAtomTable");
    if (atomTable) {
      const atoms = (data.atoms || []).slice(0, 200);
      if (!atoms.length) {
        atomTable.innerHTML = "<tbody><tr><td>No atom records available.</td></tr></tbody>";
      } else {
        atomTable.innerHTML =
          "<thead><tr><th>#</th><th>Atom</th><th>El</th><th>Chain</th><th>Res</th><th>X</th><th>Y</th><th>Z</th><th>B</th></tr></thead><tbody>" +
          atoms.map((a, idx) => `<tr class="struct-atom-row" data-aidx="${idx}" style="cursor:pointer;"><td>${escHtml(a.serial)}</td><td class="mono">${escHtml(a.name)}</td><td>${escHtml(a.element)}</td><td>${escHtml(a.chain)}</td><td class="mono">${escHtml(a.resname)} ${escHtml(a.resseq)}${escHtml(a.icode || "")}</td><td>${escHtml(a.x)}</td><td>${escHtml(a.y)}</td><td>${escHtml(a.z)}</td><td>${escHtml(a.b_factor)}</td></tr>`).join("") +
          "</tbody>";
        atomTable.querySelectorAll(".struct-atom-row").forEach((tr) => {
          tr.addEventListener("click", () => {
            const a = atoms[Number(tr.dataset.aidx)];
            handleAtomPick(a);
          });
        });
      }
    }

    if (structChainSelect) {
      structChainSelect.innerHTML = "";
      (data.chains || []).forEach((ch) => {
        const opt = document.createElement("option");
        opt.value = ch.chain_id;
        opt.textContent = `Chain ${ch.chain_id} (${ch.molecule_type}, ${ch.length} res)`;
        structChainSelect.appendChild(opt);
      });
      if ((data.chains || []).length) renderStructResidues(data.chains[0].chain_id);
    }
    updateBasePickerUI();

    const dsTable = document.getElementById("structDisulfideTable");
    if (dsTable) {
      const bonds = data.disulfide_bonds || [];
      if (!bonds.length) {
        dsTable.innerHTML = "<tbody><tr><td>No disulfide bonds detected.</td></tr></tbody>";
      } else {
        dsTable.innerHTML =
          "<thead><tr><th>Pair</th><th>SG–SG Dist</th><th>Source</th></tr></thead><tbody>" +
          bonds.map((b) => {
            const cls = b.source === "SSBOND_record" ? "prov-parsed" : "prov-inferred";
            return `<tr><td class="mono">CYS ${escHtml(b.chain_1)}:${escHtml(b.res_1_label)} – CYS ${escHtml(b.chain_2)}:${escHtml(b.res_2_label)}</td><td>${b.distance_angstrom != null ? escHtml(b.distance_angstrom) + " Å" : "N/A"}</td><td><span class="prov-badge ${cls}">${escHtml(b.source)}</span></td></tr>`;
          }).join("") +
          "</tbody>";
      }
    }

    const waterSpan = document.getElementById("structWaterSummary");
    if (waterSpan) waterSpan.textContent = `${data.water_count || 0} water(s)`;
    const ligTable = document.getElementById("structLigandTable");
    if (ligTable) {
      const ligs = data.ligands || [];
      if (!ligs.length) {
        ligTable.innerHTML = "<tbody><tr><td>No non-water HETATM ligands or ions.</td></tr></tbody>";
      } else {
        ligTable.innerHTML =
          "<thead><tr><th>Name</th><th>Chain:Res</th><th>Type</th><th>Atoms</th></tr></thead><tbody>" +
          ligs.map((l) => `<tr><td class="mono"><strong>${escHtml(l.name)}</strong></td><td class="mono">${escHtml(l.chain_id)}:${escHtml(l.resseq)}${escHtml(l.icode || "")}</td><td>${l.is_ion ? "Ion" : "Ligand"}</td><td>${escHtml(l.atom_count)}</td></tr>`).join("") +
          "</tbody>";
      }
    }

    const gapsBox = document.getElementById("structGapsBox");
    if (gapsBox) {
      const allGaps = [];
      (data.chains || []).forEach((ch) => {
        (ch.gaps || []).forEach((g) => allGaps.push(`Chain ${escHtml(ch.chain_id)}: ${escHtml(g.after_res_label)} → ${escHtml(g.before_res_label)} (~${escHtml(g.missing_estimate)} missing residue(s))`));
      });
      gapsBox.innerHTML = allGaps.length ? allGaps.join("<br>") : "No author residue numbering gaps detected.";
    }

    const provMeta = document.getElementById("structProvenanceMeta");
    if (provMeta && data.provenance) {
      provMeta.innerHTML = `<strong>Source:</strong> ${escHtml(data.provenance.source || "unknown")} &nbsp;|&nbsp; <span class="prov-badge prov-parsed">${escHtml(data.provenance.origin_tag || "parsed_from_file")}</span> &nbsp;|&nbsp; <strong>Parser:</strong> ${escHtml(data.provenance.parser || "")}`;
    }
    const assumpList = document.getElementById("structAssumptionsList");
    if (assumpList && data.provenance) {
      assumpList.innerHTML = (data.provenance.assumptions || []).map((a) => `<li>${escHtml(a)}</li>`).join("");
    }
    if (typeof window.__sutraPopulateContactTargets === "function") {
      window.__sutraPopulateContactTargets(data);
    }
  }

  async function runStructureParse() {
    if (structError) structError.textContent = "";
    if (structStatus) structStatus.textContent = "Parsing structure...";
    if (structParseBtn) structParseBtn.disabled = true;

    const formData = new FormData();
    const file = structFileInput && structFileInput.files && structFileInput.files[0];
    const rawText = (structRawInput && structRawInput.value) || "";
    formData.append("format", (structFormatSelect && structFormatSelect.value) || "auto");
    formData.append("infer_disulfides", structInferDisulfidesChk && structInferDisulfidesChk.checked ? "true" : "false");

    try {
      if (file) {
        formData.append("file", file);
        lastStructText = await file.text();
      } else if (rawText.trim()) {
        formData.append("content", rawText);
        lastStructText = rawText;
      } else {
        if (structError) structError.textContent = "Upload a PDB/mmCIF file, paste text, or click Load Sample Fixture.";
        if (structStatus) structStatus.textContent = "";
        return;
      }

      const resp = await fetch(`${API_URL}/api/v1/structure/parse`, { method: "POST", body: formData });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (structError) structError.textContent = `Error: ${data.detail || "Structure parse failed."}`;
        if (structStatus) structStatus.textContent = "";
        return;
      }
      lastStructFormat = data.format || "pdb";
      structOriginalText = lastStructText;
      structOriginalFormat = lastStructFormat;
      structHiddenChains = new Set();
      structMeasurePicked = [];
      lastStructMap = null;
      structStyleUserForced = false;
      currentStructStyle = "auto";
      structActiveSelection = null;
      structActiveBaseFilter = null;
      if (structStyleSelect) structStyleSelect.value = "auto";
      if (structEditStatus) structEditStatus.textContent = "";
      if (structMapSummary) structMapSummary.textContent = "";
      renderStructureData(data);
      updateBackboneNotice();
      recordTraceHistory({
        label: `Structure: ${data.pdb_id || data.provenance?.source || "PDB"}`,
        view: "structure",
        provenance: "parsed_from_file",
        metric: `${(data.chains || []).length} chain(s), ${data.atom_count} atoms`,
      });
      if (structStatus) structStatus.textContent = `Parsed ${data.format.toUpperCase()} (${data.atom_count} ATOM records, ${(data.chains || []).length} chain(s)).`;
      await render3DStructure(lastStructText, lastStructFormat);
    } catch (err) {
      if (structError) structError.textContent = `Structure request failed: ${err.message}`;
      if (structStatus) structStatus.textContent = "";
    } finally {
      if (structParseBtn) structParseBtn.disabled = false;
    }
  }

  if (structFileInput) {
    structFileInput.addEventListener("change", () => {
      const f = structFileInput.files && structFileInput.files[0];
      if (structFileStatus) {
        structFileStatus.textContent = f ? `Selected: ${f.name} (${(f.size / 1024).toFixed(1)} KB)` : "No structure file loaded.";
        structFileStatus.classList.toggle("ready", !!f);
      }
    });
  }
  if (structLoadSampleBtn) {
    structLoadSampleBtn.addEventListener("click", async () => {
      if (structError) structError.textContent = "";
      try {
        const resp = await fetch(`${API_URL}/api/v1/structure/sample`);
        const data = await safeParseJson(resp);
        if (!resp.ok) {
          if (structError) structError.textContent = `Error: ${data.detail || "Could not load sample."}`;
          return;
        }
        if (structFileInput) structFileInput.value = "";
        if (structRawInput) structRawInput.value = data.content || "";
        if (structFormatSelect) structFormatSelect.value = "pdb";
        if (structFileStatus) {
          structFileStatus.textContent = `Loaded synthetic fixture: ${data.filename} (non-experimental)`;
          structFileStatus.classList.add("ready");
        }
        await runStructureParse();
      } catch (err) {
        if (structError) structError.textContent = `Backend unreachable: ${err.message}`;
      }
    });
  }
  if (structParseBtn) structParseBtn.addEventListener("click", runStructureParse);
  if (structStyleSelect) {
    structStyleSelect.addEventListener("change", () => {
      structStyleUserForced = true;
      currentStructStyle = structStyleSelect.value || "auto";
      applyStructStyle();
      updateBackboneNotice();
    });
  }
  if (structSurfaceChk) structSurfaceChk.addEventListener("change", () => applyStructStyle());
  if (structOverrideSphereChk) structOverrideSphereChk.addEventListener("change", () => applyStructStyle());
  if (structColorSelect) structColorSelect.addEventListener("change", () => applyStructStyle());
  ["structVisProtein", "structVisDna", "structVisRna", "structVisLigands", "structVisIons", "structVisWaters"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", () => applyStructStyle());
  });
  if (structBasePicker) {
    structBasePicker.querySelectorAll(".base-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        const b = btn.dataset.base;
        if (!b || !BASE_METADATA[b]) return;
        structActiveBaseFilter = structActiveBaseFilter === b ? null : b;
        updateBasePickerUI();
        applyStructStyle();
        if (structActiveBaseFilter) {
          const meta = BASE_METADATA[structActiveBaseFilter];
          requestExplainForPart({
            chain: (structChainSelect && structChainSelect.value) || "A",
            resname: meta.resns[0],
            resseq: null,
            molecule_type: structActiveBaseFilter === "U" ? "rna" : "dna",
            record_type: "ATOM",
          });
        }
      });
    });
  }
  if (structBaseFilterClearBtn) {
    structBaseFilterClearBtn.addEventListener("click", () => {
      structActiveBaseFilter = null;
      updateBasePickerUI();
      applyStructStyle();
    });
  }
  if (structMeasureToggleBtn) {
    structMeasureToggleBtn.addEventListener("click", () => {
      structMeasureMode = !structMeasureMode;
      structMeasurePicked = [];
      structMeasureToggleBtn.textContent = structMeasureMode ? "Ruler ON (click 2 atoms)" : "Measure Distance (2 clicks)";
      structMeasureToggleBtn.style.background = structMeasureMode ? "#fef08a" : "";
      if (structAtomInspectorBar) {
        structAtomInspectorBar.style.display = structMeasureMode ? "block" : "none";
        structAtomInspectorBar.textContent = structMeasureMode ? "Ruler active: click any 2 atoms in 3D or the Atom Coordinate Table." : "";
      }
    });
  }
  document.querySelectorAll(".struct-sample-chip").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sampleId = btn.dataset.sampleId;
      try {
        const resp = await fetch(`${API_URL}/api/v1/structure/samples`);
        const data = await safeParseJson(resp);
        if (!resp.ok) return;
        const found = (data.samples || []).find((s) => s.id === sampleId);
        if (!found) return;
        if (structFileInput) structFileInput.value = "";
        if (structRawInput) structRawInput.value = found.content || "";
        if (structFormatSelect) structFormatSelect.value = found.format || "auto";
        if (structFileStatus) {
          structFileStatus.textContent = `Loaded synthetic fixture: ${found.label}`;
          structFileStatus.classList.add("ready");
        }
        await runStructureParse();
      } catch (err) {
        if (structError) structError.textContent = `Backend unreachable: ${err.message}`;
      }
    });
  });
  async function fetchAndRenderLivePdb(pdbId) {
    const cleanId = String(pdbId || "").trim().toUpperCase();
    if (!cleanId) return;
    if (structError) structError.textContent = "";
    if (structStatus) structStatus.textContent = `Fetching live RCSB PDB ${cleanId}...`;
    try {
      const resp = await fetch(`${API_URL}/api/v1/db/pdb/${encodeURIComponent(cleanId)}?include_structure=true&format=pdb`);
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (structError) structError.textContent = `Could not fetch PDB ${cleanId}: ${data.detail || resp.status}`;
        if (structStatus) structStatus.textContent = "";
        return;
      }
      const structObj = (data.normalized && data.normalized.structure) || data.structure;
      const content = (structObj && structObj.content) || "";
      const fmt = (structObj && structObj.format) || "pdb";
      if (!content) {
        if (structError) structError.textContent = `PDB ${cleanId} returned no coordinate text.`;
        if (structStatus) structStatus.textContent = "";
        return;
      }
      if (structFileInput) structFileInput.value = "";
      if (structRawInput) structRawInput.value = content;
      if (structFormatSelect) structFormatSelect.value = fmt;
      if (structFileStatus) {
        structFileStatus.textContent = `Loaded live RCSB PDB: ${cleanId}${data.title ? " — " + data.title : ""}`;
        structFileStatus.classList.add("ready");
      }
      setActiveTrace([
        { label: `RCSB PDB ${cleanId}`, view: "databases" },
        { label: `${cleanId} (Structure 3D)`, view: "structure" },
      ]);
      await runStructureParse();
      showToast(`Loaded ${cleanId} in Structure 3D${data.title ? " — " + data.title : ""}`);
    } catch (err) {
      if (structError) structError.textContent = `Live PDB fetch failed: ${err.message}`;
      if (structStatus) structStatus.textContent = "";
    }
  }

  document.querySelectorAll(".struct-live-pdb-btn").forEach((btn) => {
    btn.addEventListener("click", () => fetchAndRenderLivePdb(btn.dataset.pdb));
  });

  const structInspectorUndoBtn = document.getElementById("structInspectorUndoBtn");
  if (structInspectorUndoBtn) {
    structInspectorUndoBtn.addEventListener("click", async () => {
      if (!structOriginalText) return;
      lastStructText = structOriginalText;
      lastStructFormat = structOriginalFormat;
      if (structRawInput) structRawInput.value = structOriginalText;
      const noteEl = document.getElementById("structInspectorEditNote");
      if (noteEl) noteEl.textContent = "Reset to original coordinates.";
      structInspectorUndoBtn.style.display = "none";
      await runStructureParse();
    });
  }
  if (structApplyEditBtn) {
    structApplyEditBtn.addEventListener("click", async () => {
      if (!lastStructText) return;
      const rmWaters = Boolean(document.getElementById("structEditRemoveWaters")?.checked);
      const rmLigStr = (document.getElementById("structEditRemoveLigand")?.value || "").trim();
      const rmLigs = rmLigStr ? rmLigStr.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean) : [];
      const keepStr = (document.getElementById("structEditKeepChains")?.value || "").trim();
      const keepChains = keepStr ? keepStr.split(",").map((s) => s.trim()).filter(Boolean) : null;
      const noteText = (document.getElementById("structEditNote")?.value || "").trim();
      const annotations = noteText ? [{ label: noteText }] : [];
      try {
        const resp = await fetch(`${API_URL}/api/v1/structure/edit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            content: lastStructText,
            format: lastStructFormat,
            remove_waters: rmWaters,
            remove_ligands: rmLigs,
            keep_chains: keepChains,
            annotations,
          }),
        });
        const data = await safeParseJson(resp);
        if (!resp.ok) {
          if (structEditStatus) structEditStatus.textContent = `Edit error: ${data.detail || "Failed."}`;
          return;
        }
        lastStructText = data.edited_text;
        lastStructFormat = data.format;
        renderStructureData(data.parsed_structure);
        if (structEditStatus) structEditStatus.textContent = `Applied locally (${data.removed_atoms} atom(s) removed, ${data.kept_atoms} kept). Original preserved.`;
        await render3DStructure(lastStructText, lastStructFormat);
      } catch (err) {
        if (structEditStatus) structEditStatus.textContent = `Edit failed: ${err.message}`;
      }
    });
  }
  if (structUndoEditBtn) {
    structUndoEditBtn.addEventListener("click", async () => {
      if (!structOriginalText) return;
      lastStructText = structOriginalText;
      lastStructFormat = structOriginalFormat;
      if (structRawInput) structRawInput.value = structOriginalText;
      if (structEditStatus) structEditStatus.textContent = "Reset to original coordinates.";
      const undoBtn = document.getElementById("structInspectorUndoBtn");
      if (undoBtn) undoBtn.style.display = "none";
      const noteEl = document.getElementById("structInspectorEditNote");
      if (noteEl) noteEl.style.display = "none";
      await runStructureParse();
    });
  }
  if (structToRnaBtn) {
    structToRnaBtn.addEventListener("click", () => {
      if (!lastStructData) return;
      const naChain = (lastStructData.chains || []).find((c) => c.molecule_type === "dna" || c.molecule_type === "rna");
      if (!naChain) return;
      setRnaInputMode("paste");
      if (rnaDnaInput) rnaDnaInput.value = naChain.sequence;
      if (rnaPasteSeqId) rnaPasteSeqId.value = `${lastStructData.pdb_id || "STRUCT"}_${naChain.chain_id}`;
      setActiveTrace([
        { label: `Structure:${naChain.chain_id} (${naChain.molecule_type.toUpperCase()})`, view: "structure" },
        { label: `Central Dogma / RNA (${naChain.length} nt)`, view: "rna" },
      ]);
      switchView("rna");
    });
  }
  if (structResetViewBtn) structResetViewBtn.addEventListener("click", () => {
    structActiveSelection = null;
    structActiveBaseFilter = null;
    updateBasePickerUI();
    if (structViewer) {
      applyStructStyle(null, null, []);
      structViewer.zoomTo();
      structViewer.render();
    }
  });
  if (structChainSelect) structChainSelect.addEventListener("change", () => renderStructResidues(structChainSelect.value));

  if (structMapBtn) {
    structMapBtn.addEventListener("click", async () => {
      if (!lastStructText) {
        if (structMapSummary) structMapSummary.textContent = "Parse a structure first.";
        return;
      }
      const qSeq = (structMapSeqInput && structMapSeqInput.value || "").trim();
      if (!qSeq) {
        if (structMapSummary) structMapSummary.textContent = "Enter a protein sequence to map.";
        return;
      }
      const formData = new FormData();
      formData.append("protein_sequence", qSeq);
      formData.append("sequence_id", (structMapSeqIdInput && structMapSeqIdInput.value) || "QUERY");
      formData.append("chain_id", (structChainSelect && structChainSelect.value) || "");
      formData.append("content", lastStructText);
      formData.append("format", lastStructFormat);

      try {
        const resp = await fetch(`${API_URL}/api/v1/structure/map-sequence`, { method: "POST", body: formData });
        const data = await safeParseJson(resp);
        if (!resp.ok) {
          if (structMapSummary) structMapSummary.textContent = `Mapping error: ${data.detail || "Failed."}`;
          return;
        }
        lastStructMap = data;
        if (structMapSummary) {
          structMapSummary.innerHTML =
            `<strong>Mapped to Chain ${escHtml(data.chain_id)}:</strong> ` +
            `Identity ${escHtml(data.percent_identity_aligned)}% aligned (${escHtml(data.percent_identity_ungapped)}% ungapped) • ` +
            `Query coverage ${escHtml(data.query_coverage_percent)}% • ` +
            `N-terminal offset: <strong>${escHtml(data.n_terminal_offset)} aa</strong>` +
            (data.first_mapped_pdb_res_label ? ` (first aligned PDB residue: ${escHtml(data.first_mapped_pdb_res_label)})` : "");
        }
        renderStructResidues(data.chain_id);
      } catch (err) {
        if (structMapSummary) structMapSummary.textContent = `Mapping request failed: ${err.message}`;
      }
    });
  }

  if (protToStructBtn) {
    protToStructBtn.addEventListener("click", () => {
      if (!lastProtResult || !lastProtResult.sequence) {
        alert("Analyze a protein sequence first.");
        return;
      }
      if (structMapSeqInput) structMapSeqInput.value = lastProtResult.sequence;
      if (structMapSeqIdInput) structMapSeqIdInput.value = lastProtResult.sequence_id || "PROTEIN";
      setActiveTrace([
        { label: `${lastProtResult.sequence_id || "PROTEIN"} (Protein)`, view: "protein" },
        { label: "Structure 3D Mapping", view: "structure" },
      ]);
      switchView("structure");
    });
  }

  if (structToProtBtn) {
    structToProtBtn.addEventListener("click", () => {
      if (!lastStructData || !(lastStructData.chains || []).length) return;
      const cid = (structChainSelect && structChainSelect.value) || lastStructData.chains[0].chain_id;
      const chain = lastStructData.chains.find((c) => c.chain_id === cid) || lastStructData.chains[0];
      if (!chain || chain.molecule_type !== "protein") {
        alert("Selected chain is not a protein chain.");
        return;
      }
      setProtSrcMode("paste");
      if (protSeqInput) protSeqInput.value = chain.sequence;
      if (protSeqIdInput) protSeqIdInput.value = `${lastStructData.pdb_id || "STRUCT"}_Chain_${chain.chain_id}`;
      setActiveTrace([
        { label: `${lastStructData.pdb_id || "Structure"}:${chain.chain_id} (3D)`, view: "structure" },
        { label: `Chain ${chain.chain_id} (${chain.length} aa, Protein)`, view: "protein" },
      ]);
      switchView("protein");
      runProteinAnalysis(true);
    });
  }

  if (structExportJsonBtn) {
    structExportJsonBtn.addEventListener("click", () => {
      if (!lastStructData) return;
      const payload = {
        sutra_export_type: "structure_parse",
        exported_at_utc: new Date().toISOString(),
        provenance: lastStructData.provenance || { origin_tag: "parsed_from_file" },
        data: lastStructData,
        sequence_mapping: lastStructMap,
      };
      downloadBlob(
        new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }),
        `sutra_structure_${(lastStructData.pdb_id || "parsed").replace(/[^a-zA-Z0-9_-]/g, "_")}.json`
      );
    });
  }

  if (structDownloadRawBtn) {
    structDownloadRawBtn.addEventListener("click", () => {
      if (!lastStructText) {
        alert("Parse or load a structure first.");
        return;
      }
      const ext = (lastStructFormat || "pdb").toLowerCase() === "mmcif" ? "cif" : "pdb";
      const mime = ext === "cif" ? "chemical/x-cif" : "chemical/x-pdb";
      const base = (lastStructData && lastStructData.pdb_id ? lastStructData.pdb_id : "structure").replace(/[^a-zA-Z0-9_-]/g, "_");
      downloadBlob(new Blob([lastStructText], { type: mime }), `${base}.${ext}`);
    });
  }

  if (structExportPngBtn) {
    structExportPngBtn.addEventListener("click", () => {
      if (!structViewer) {
        if (structViewerNotice) {
          structViewerNotice.style.display = "block";
          structViewerNotice.textContent = "3D snapshot unavailable because the WebGL 3D viewer is not active (offline or no structure rendered).";
        }
        return;
      }
      try {
        const uri = typeof structViewer.pngURI === "function"
          ? structViewer.pngURI()
          : (structViewerBox && structViewerBox.querySelector("canvas")
              ? structViewerBox.querySelector("canvas").toDataURL("image/png")
              : null);
        if (!uri) throw new Error("Canvas PNG URI unavailable.");
        const a = document.createElement("a");
        const base = (lastStructData && lastStructData.pdb_id ? lastStructData.pdb_id : "structure").replace(/[^a-zA-Z0-9_-]/g, "_");
        a.href = uri;
        a.download = `sutra_structure_${base}_3d.png`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
      } catch (err) {
        if (structViewerNotice) {
          structViewerNotice.style.display = "block";
          structViewerNotice.textContent = `Could not capture 3D PNG snapshot: ${err.message}`;
        }
      }
    });
  }

  function _setMotionCaption(text, visible = true) {
    if (!structMotionCaption) return;
    structMotionCaption.style.display = visible && text ? "block" : "none";
    structMotionCaption.textContent = text || "";
  }

  function _getMotionSpeed() {
    const val = Number((structMotionSpeedSelect && structMotionSpeedSelect.value) || 1);
    return Number.isFinite(val) && val > 0 ? val : 1;
  }

  function stopStructSpin() {
    structSpinActive = false;
    if (structSpinRafId != null) {
      cancelAnimationFrame(structSpinRafId);
      structSpinRafId = null;
    }
    structSpinLastTs = 0;
    if (structSpinToggleBtn) structSpinToggleBtn.textContent = "Play Rotation";
  }

  function stopStructTour() {
    structTourActive = false;
    if (structTourTimerId != null) {
      clearInterval(structTourTimerId);
      structTourTimerId = null;
    }
    if (structTourToggleBtn) structTourToggleBtn.textContent = "Focus Tour";
  }

  function stopStructMotion() {
    stopStructSpin();
    stopStructTour();
    _setMotionCaption("", false);
  }

  function startStructSpin() {
    if (!structViewer) {
      _setMotionCaption("Load a 3D structure first to play turntable rotation.");
      return;
    }
    stopStructTour();
    structSpinActive = true;
    structSpinLastTs = 0;
    if (structSpinToggleBtn) structSpinToggleBtn.textContent = "Pause Rotation";
    _setMotionCaption("Turntable rotation active (static coordinates — not an MD simulation).");

    const tick = (ts) => {
      if (!structSpinActive || !structViewer) return;
      if (!structSpinLastTs) structSpinLastTs = ts;
      const dt = Math.min((ts - structSpinLastTs) / 1000, 0.1);
      structSpinLastTs = ts;
      const deg = dt * 28 * _getMotionSpeed();
      try {
        structViewer.rotate(deg, "y");
        structViewer.render();
      } catch (_) {
        stopStructSpin();
        return;
      }
      structSpinRafId = requestAnimationFrame(tick);
    };
    structSpinRafId = requestAnimationFrame(tick);
  }

  function buildStructTourStops() {
    if (!lastStructData) return [];
    const stops = [];
    // 1. Disulfide bonds
    (lastStructData.disulfide_bonds || []).slice(0, 4).forEach((b) => {
      const r1 = parseInt(String(b.res_1_label || ""), 10);
      if (Number.isFinite(r1)) {
        stops.push({
          chain: b.chain_1,
          resseq: r1,
          resname: "CYS",
          caption: `Disulfide bond: CYS ${b.chain_1}:${b.res_1_label} – CYS ${b.chain_2}:${b.res_2_label}${b.distance_angstrom != null ? ` (${b.distance_angstrom} Å)` : ""}`,
        });
      }
    });
    // 2. Ions / ligands
    (lastStructData.ligands || []).slice(0, 4).forEach((l) => {
      stops.push({
        chain: l.chain_id,
        resseq: l.resseq,
        resname: l.name,
        caption: `${l.is_ion ? "Ion / cofactor" : "Ligand"}: ${l.name} at ${l.chain_id}:${l.resseq} (${l.atom_count} atom(s))`,
      });
    });
    // 3. Matching base filter residues (if any)
    if (structActiveBaseFilter && BASE_METADATA[structActiveBaseFilter]) {
      const bm = BASE_METADATA[structActiveBaseFilter];
      (lastStructData.chains || []).forEach((ch) => {
        if (ch.molecule_type !== "dna" && ch.molecule_type !== "rna") return;
        (ch.residues || []).filter((r) => normalizeBaseLetter(r.resname) === structActiveBaseFilter).slice(0, 3).forEach((r) => {
          stops.push({
            chain: ch.chain_id,
            resseq: r.pdb_resseq,
            resname: r.resname,
            caption: `${bm.name} (${structActiveBaseFilter}) at ${ch.chain_id}:${r.res_label} — pairs with ${ch.molecule_type === "rna" ? bm.pairRna : bm.pairDna} (${bm.hbonds} H-bonds)`,
          });
        });
      });
    }
    // 4. Fallback: evenly spaced residues along the first chain
    if (!stops.length) {
      const ch = (lastStructData.chains || [])[0];
      if (ch && Array.isArray(ch.residues) && ch.residues.length) {
        const count = Math.min(5, ch.residues.length);
        for (let i = 0; i < count; i++) {
          const idx = Math.floor((i * (ch.residues.length - 1)) / Math.max(1, count - 1));
          const r = ch.residues[idx];
          stops.push({
            chain: ch.chain_id,
            resseq: r.pdb_resseq,
            resname: r.resname,
            caption: `Chain ${ch.chain_id} (${ch.molecule_type.toUpperCase()}): ${r.resname} ${r.res_label} (position ${i + 1}/${count})`,
          });
        }
      }
    }
    return stops;
  }

  function startStructTour() {
    if (!structViewer || !lastStructData) {
      _setMotionCaption("Load a 3D structure first to start Focus Tour.");
      return;
    }
    const stops = buildStructTourStops();
    if (!stops.length) {
      _setMotionCaption("No polymer residues, ligands, or ions found for Focus Tour.");
      return;
    }
    stopStructSpin();
    structTourActive = true;
    structTourIdx = 0;
    if (structTourToggleBtn) structTourToggleBtn.textContent = "Stop Tour";

    const visitStop = () => {
      if (!structTourActive || !structViewer) return;
      const stop = stops[structTourIdx % stops.length];
      structActiveSelection = {
        chain: stop.chain,
        resseq: stop.resseq,
        resname: stop.resname,
        molecule_type: null,
        record_type: "ATOM",
        bonds: [],
      };
      try {
        applyStructStyle(stop.chain, stop.resseq);
        structViewer.zoomTo({ chain: stop.chain, resi: stop.resseq }, 500);
        structViewer.render();
      } catch (_) {}
      _setMotionCaption(`Tour ${(structTourIdx % stops.length) + 1}/${stops.length}: ${stop.caption} (static coordinates)`);
      structTourIdx += 1;
    };

    visitStop();
    const intervalMs = Math.max(900, Math.round(2800 / _getMotionSpeed()));
    structTourTimerId = setInterval(visitStop, intervalMs);
  }

  function captureStructFrameDataUrl(maxDim = 560) {
    return new Promise((resolve, reject) => {
      if (!structViewer) return reject(new Error("3D viewer is not active."));
      let rawUri = null;
      try {
        if (typeof structViewer.pngURI === "function") {
          rawUri = structViewer.pngURI();
        } else {
          const cv = structViewerBox && structViewerBox.querySelector("canvas");
          if (cv) rawUri = cv.toDataURL("image/png");
        }
      } catch (err) {
        return reject(err);
      }
      if (!rawUri || !rawUri.startsWith("data:image/png;base64,")) {
        return reject(new Error("Could not capture PNG frame from 3D canvas."));
      }
      const img = new Image();
      img.onload = () => {
        const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
        const w = Math.max(1, Math.round((img.width || maxDim) * scale));
        const h = Math.max(1, Math.round((img.height || maxDim) * scale));
        const off = document.createElement("canvas");
        off.width = w;
        off.height = h;
        const ctx = off.getContext("2d");
        ctx.fillStyle = "#0f172a";
        ctx.fillRect(0, 0, w, h);
        ctx.drawImage(img, 0, 0, w, h);
        resolve(off.toDataURL("image/png"));
      };
      img.onerror = () => reject(new Error("Captured PNG frame could not be decoded."));
      img.src = rawUri;
    });
  }

  async function postFramesForGif(frames, filename, durationMs = 120) {
    const resp = await fetch(`${API_URL}/api/v1/structure/export-gif`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        frames,
        duration_ms: durationMs,
        loop: 0,
        filename,
      }),
    });
    if (!resp.ok) {
      const errData = await safeParseJson(resp);
      throw new Error(errData.detail || `GIF export failed (HTTP ${resp.status}).`);
    }
    const blob = await resp.blob();
    downloadBlob(blob, filename);
  }

  if (structSpinToggleBtn) {
    structSpinToggleBtn.addEventListener("click", () => {
      if (structSpinActive) stopStructSpin();
      else startStructSpin();
    });
  }
  if (structTourToggleBtn) {
    structTourToggleBtn.addEventListener("click", () => {
      if (structTourActive) {
        stopStructTour();
        _setMotionCaption("", false);
      } else {
        startStructTour();
      }
    });
  }
  if (structMotionSpeedSelect) {
    structMotionSpeedSelect.addEventListener("change", () => {
      if (structTourActive) {
        stopStructTour();
        startStructTour();
      }
    });
  }

  if (structExportWebmBtn) {
    structExportWebmBtn.addEventListener("click", async () => {
      if (structExportBusy) return;
      if (!structViewer) {
        _setMotionCaption("Load a 3D structure first before exporting WebM video.");
        return;
      }
      const canvas = structViewerBox && structViewerBox.querySelector("canvas");
      if (!canvas || typeof canvas.captureStream !== "function" || typeof window.MediaRecorder === "undefined") {
        _setMotionCaption("WebM video recording is not supported in this browser (requires canvas.captureStream + MediaRecorder). Use Export GIF or Save PNG instead.");
        return;
      }
      const candidates = ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"];
      const mimeType = candidates.find((m) => {
        try { return MediaRecorder.isTypeSupported(m); } catch (_) { return false; }
      });
      if (!mimeType) {
        _setMotionCaption("This browser does not advertise WebM MediaRecorder codec support. Use Export GIF or Save PNG instead.");
        return;
      }
      structExportBusy = true;
      structExportWebmBtn.disabled = true;
      stopStructMotion();
      _setMotionCaption("Recording 4-second 3D turntable WebM loop...");

      try {
        const stream = canvas.captureStream(24);
        const recorder = new MediaRecorder(stream, { mimeType });
        const chunks = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) chunks.push(ev.data);
        };
        const finished = new Promise((resolve) => { recorder.onstop = resolve; });
        recorder.start();

        const durationMs = 4000;
        const startTs = performance.now();
        let prevTs = startTs;
        await new Promise((resolve) => {
          const step = (ts) => {
            const elapsed = ts - startTs;
            const dt = Math.min((ts - prevTs) / 1000, 0.1);
            prevTs = ts;
            try {
              structViewer.rotate((360 / (durationMs / 1000)) * dt, "y");
              structViewer.render();
            } catch (_) {}
            if (elapsed < durationMs) requestAnimationFrame(step);
            else resolve();
          };
          requestAnimationFrame(step);
        });
        recorder.stop();
        await finished;
        const base = (lastStructData && lastStructData.pdb_id ? lastStructData.pdb_id : "structure").replace(/[^a-zA-Z0-9_-]/g, "_");
        downloadBlob(new Blob(chunks, { type: mimeType }), `sutra_${base}_turntable.webm`);
        _setMotionCaption("WebM video exported (static experimental/fixture coordinates).");
      } catch (err) {
        _setMotionCaption(`WebM export failed: ${err.message}. Try Export GIF instead.`);
      } finally {
        structExportBusy = false;
        structExportWebmBtn.disabled = false;
      }
    });
  }

  if (structExportGifBtn) {
    structExportGifBtn.addEventListener("click", async () => {
      if (structExportBusy) return;
      if (!structViewer) {
        _setMotionCaption("Load a 3D structure first before exporting GIF.");
        return;
      }
      structExportBusy = true;
      structExportGifBtn.disabled = true;
      stopStructMotion();

      const totalFrames = 20;
      const degStep = 360 / totalFrames;
      const frames = [];
      try {
        for (let i = 0; i < totalFrames; i++) {
          _setMotionCaption(`Capturing GIF frame ${i + 1}/${totalFrames}...`);
          structViewer.render();
          const pngUrl = await captureStructFrameDataUrl(520);
          frames.push(pngUrl);
          structViewer.rotate(degStep, "y");
        }
        structViewer.render();
        _setMotionCaption("Encoding animated GIF on backend...");
        const base = (lastStructData && lastStructData.pdb_id ? lastStructData.pdb_id : "structure").replace(/[^a-zA-Z0-9_-]/g, "_");
        const speed = _getMotionSpeed();
        const durationMs = Math.max(50, Math.round(140 / speed));
        await postFramesForGif(frames, `sutra_${base}_turntable.gif`, durationMs);
        _setMotionCaption(`Animated GIF exported (${totalFrames} frames, static coordinates).`);
      } catch (err) {
        _setMotionCaption(`GIF export failed: ${err.message}`);
      } finally {
        structExportBusy = false;
        structExportGifBtn.disabled = false;
      }
    });
  }

  // =========================================================================
  // 8e. Databases 4-Box Hub & Auto-Routing Controller (M-UX-RESET-V11)
  // =========================================================================

  let lastDbResult = null;
  let dbProvidersCatalog = [];
  let dbProvidersLoaded = false;

  const dbCacheStatsLabel = document.getElementById("dbCacheStatsLabel");
  const dbClearCacheBtn = document.getElementById("dbClearCacheBtn");
  const dbForceRefreshChk = document.getElementById("dbForceRefreshChk");
  const dbStatus = document.getElementById("dbStatus");
  const dbError = document.getElementById("dbError");

  const dbNcbiInput = document.getElementById("dbNcbiInput");
  const dbNcbiFetchBtn = document.getElementById("dbNcbiFetchBtn");
  const dbUniprotInput = document.getElementById("dbUniprotInput");
  const dbUniprotFetchBtn = document.getElementById("dbUniprotFetchBtn");
  const dbRcsbInput = document.getElementById("dbRcsbInput");
  const dbRcsbFetchBtn = document.getElementById("dbRcsbFetchBtn");

  function sourceTypeBadgeMeta(sourceType) {
    const st = String(sourceType || "database_retrieved").toLowerCase();
    if (st === "experimental") return { label: "Experimental", cls: "prov-experimental" };
    if (st === "predicted") return { label: "Predicted", cls: "prov-predicted" };
    if (st === "curated") return { label: "Curated", cls: "prov-curated" };
    return { label: "Database Retrieved", cls: "prov-retrieved" };
  }

  function applyProvBadge(el, sourceType) {
    if (!el) return;
    const meta = sourceTypeBadgeMeta(sourceType);
    el.className = `prov-badge ${meta.cls}`;
    el.textContent = meta.label;
  }

  async function refreshDbCacheStats() {
    if (!dbCacheStatsLabel) return;
    try {
      const resp = await fetch(`${API_URL}/api/v1/db/cache/stats`);
      if (!resp.ok) return;
      const stats = await safeParseJson(resp);
      dbCacheStatsLabel.textContent = `Cache: ${stats.active_entries || 0} active`;
    } catch (_) {
      dbCacheStatsLabel.textContent = "Cache: unavailable";
    }
  }

  function populateHistoryProviderDropdown() {
    const sel = document.getElementById("histProviderFilter");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">All providers</option>`;
    dbProvidersCatalog.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.provider_id;
      opt.textContent = p.display_name;
      sel.appendChild(opt);
    });
    sel.value = prev;
  }

  async function ensureProvidersLoaded() {
    if (dbProvidersLoaded && dbProvidersCatalog.length) return;
    try {
      const data = await fetchJsonCached(`${API_URL}/api/v1/db/providers`);
      dbProvidersCatalog = data.providers || [];
      dbProvidersLoaded = true;
      populateHistoryProviderDropdown();
    } catch (_) {
      // Quietly fail; the 4 core boxes remain directly usable.
    }
  }

  function getBoxFacets(containerId, fallback) {
    const el = document.getElementById(containerId);
    if (!el) return fallback;
    const checked = Array.from(el.querySelectorAll('input[type="checkbox"]:checked')).map((c) => c.value);
    return checked.length ? checked : fallback;
  }

  function inferNcbiRoute(accession) {
    const a = String(accession || "").trim().toUpperCase();
    if (/^(NP_|XP_|YP_|WP_|AP_)/.test(a)) {
      return { dest: "protein", label: "Fetch & Open in Protein Explorer" };
    }
    if (/^(NM_|NR_|XM_|XR_)/.test(a)) {
      return { dest: "rna", label: "Fetch & Open in RNA Tab" };
    }
    if (/^(NC_|NG_|NT_|NW_|AC_)/.test(a)) {
      return { dest: "analysis", label: "Fetch & Open" };
    }
    return { dest: "analysis", label: "Fetch & Open" };
  }

  function inferProviderFetchLabel(providerId, accession, dataTypeHint) {
    const p = String(providerId || "").toLowerCase();
    const dt = String(dataTypeHint || "").toLowerCase();
    if (p === "rcsb" || p === "alphafold" || dt === "structure") return "Fetch & Open in Structure 3D";
    if (p === "uniprot" || dt === "protein") return "Fetch & Open in Protein Explorer";
    if (p === "ncbi") return inferNcbiRoute(accession).label;
    if (dt === "rna") return "Fetch & Open in RNA Tab";
    if (dt === "dna") return "Fetch & Open";
    return "Fetch & Open";
  }

  function updateNcbiButtonLabel() {
    if (!dbNcbiFetchBtn || !dbNcbiInput) return;
    dbNcbiFetchBtn.textContent = inferNcbiRoute(dbNcbiInput.value).label;
  }

  function formatFastaText(id, seq) {
    const cleanId = String(id || "SEQ").replace(/[\r\n]/g, " ").trim();
    const cleanSeq = String(seq || "").replace(/\s+/g, "").toUpperCase();
    return `>${cleanId}\n${cleanSeq}\n`;
  }

  function openSequenceInAnalysis(seq, id, provenanceLabel) {
    const fasta = formatFastaText(id || "SEQ", seq);
    const f = new File([fasta], `${String(id || "sequence").replace(/[^a-zA-Z0-9._-]/g, "_")}.fasta`, { type: "text/plain" });
    setSelectedFile(f);
    setActiveTrace([
      { label: provenanceLabel || id || "Sequence", view: "databases" },
      { label: `${id || "SEQ"} (Sequence Analysis)`, view: "analysis" },
    ]);
    switchView("analysis");
    if (analyzeBtn && !analyzeBtn.disabled) analyzeBtn.click();
  }

  function openSequenceInRna(seq, id, provenanceLabel) {
    setRnaInputMode("paste");
    if (rnaDnaInput) rnaDnaInput.value = seq;
    if (rnaPasteSeqId) rnaPasteSeqId.value = id || "SEQ";
    setActiveTrace([
      { label: provenanceLabel || id || "Sequence", view: "databases" },
      { label: `${id || "SEQ"} (RNA / Central Dogma)`, view: "rna" },
    ]);
    switchView("rna");
  }

  function openSequenceInMutation(seq, id, provenanceLabel) {
    setMutSrcMode("paste");
    setMutMode("edit");
    if (mutWtInput) mutWtInput.value = seq;
    if (mutWtSeqId) mutWtSeqId.value = id || "SEQ";
    setActiveTrace([
      { label: provenanceLabel || id || "Sequence", view: "databases" },
      { label: `${id || "SEQ"} (Mutation Lab)`, view: "mutation" },
    ]);
    switchView("mutation");
  }

  function openSequenceInCompare(seq, id, provenanceLabel) {
    setComparisonMode("raw-pair");
    const rawA = document.getElementById("rawSeqAInput");
    const idA = document.getElementById("rawSeqAId");
    if (rawA) rawA.value = seq;
    if (idA) idA.value = id || "SEQ_A";
    setActiveTrace([
      { label: provenanceLabel || id || "Sequence", view: "databases" },
      { label: `${id || "SEQ"} (Sequence Comparison)`, view: "compare" },
    ]);
    switchView("compare");
  }

  function showMetadataDetailModal(title, metaText, bodyText) {
    if (typeof showLibPreviewModal === "function") {
      showLibPreviewModal({
        id: "db-detail",
        label: title,
        data_type: "metadata",
        source: "database_retrieved",
        provider: "",
        size_bytes: bodyText.length,
        sha256: "",
        content_text: bodyText,
      });
      if (libModalMeta && metaText) libModalMeta.textContent = metaText;
    }
  }

  function stashUniprotIfPresent(data) {
    const prov = String(data.provider || "").toLowerCase();
    const norm = data.normalized || {};
    const feats = norm.features || data.features || [];
    if (prov === "uniprot" && Array.isArray(feats) && feats.length) {
      stashedUniprotFeatures = {
        accession: data.accession || norm.accession || "UNIPROT",
        features: feats,
        sequence: norm.sequence || data.sequence || "",
      };
      updateStructUniProtBadge();
    }
  }

  async function routeDbPayload(data, preferredDest = null) {
    stashUniprotIfPresent(data);
    const norm = data.normalized || {};
    const prov = String(data.provider || "").toLowerCase();
    const acc = String(data.accession || data.pdb_id || data.query_or_accession || "RECORD");
    const title = String(data.title || norm.protein_name || acc);
    const dt = String(data.data_type || norm.molecule_type || "").toLowerCase();
    const structObj = (norm.structure && norm.structure.content) ? norm.structure : ((data.structure && data.structure.content) ? data.structure : null);
    const seq = String(norm.sequence || data.sequence || (norm.fasta_text ? stripFastaHeader(norm.fasta_text) : "")).trim();

    // 1. Structure 3D (RCSB, AlphaFold, PDB/mmCIF/SDF/MOL/MOL2/XYZ)
    if (preferredDest === "structure" || (!preferredDest && structObj)) {
      if (structObj && structObj.content) {
        if (structFileInput) structFileInput.value = "";
        if (structRawInput) structRawInput.value = structObj.content;
        if (structFormatSelect) structFormatSelect.value = structObj.format || "pdb";
        if (structFileStatus) {
          structFileStatus.textContent = `Loaded from ${data.display_name || prov.toUpperCase()}: ${acc}${title !== acc ? " — " + title : ""}`;
          structFileStatus.classList.add("ready");
        }
        setActiveTrace([
          { label: `${acc} (${data.display_name || prov.toUpperCase()})`, view: "databases" },
          { label: `${acc} (Structure 3D)`, view: "structure" },
        ]);
        switchView("structure");
        await runStructureParse();
        showToast(`Loaded ${acc} in Structure 3D${title && title !== acc ? " — " + title : ""}`);
        return;
      }
      if (preferredDest === "structure") {
        showToast(`No 3D coordinates found in ${acc}. Opening details instead.`);
      }
    }

    // 2. Protein Explorer (UniProt, NCBI protein, or explicit request)
    if (preferredDest === "protein" || (!preferredDest && (prov === "uniprot" || dt === "protein" || /^(NP_|XP_|YP_|WP_|AP_)/i.test(acc)))) {
      if (seq) {
        setProtSrcMode("paste");
        if (protSeqInput) protSeqInput.value = seq;
        if (protSeqIdInput) protSeqIdInput.value = acc;
        setActiveTrace([
          { label: `${acc} (${data.display_name || prov.toUpperCase()})`, view: "databases" },
          { label: `${acc} (Protein Explorer)`, view: "protein" },
        ]);
        switchView("protein");
        runProteinAnalysis(true);
        const featMsg = (stashedUniprotFeatures.accession === acc && stashedUniprotFeatures.features.length)
          ? ` • ${stashedUniprotFeatures.features.length} UniProt feature(s) stashed for Structure 3D`
          : "";
        showToast(`Loaded ${acc} in Protein Explorer${featMsg}`);
        return;
      }
      if (preferredDest === "protein") {
        showToast(`No protein sequence found in ${acc}. Opening details instead.`);
      }
    }

    // 3. Explicit nucleotide routing or auto-routing
    if (seq && ["analysis", "rna", "mutation", "compare"].includes(preferredDest || "")) {
      if (preferredDest === "rna") openSequenceInRna(seq, acc, `${acc} (${prov.toUpperCase()})`);
      else if (preferredDest === "mutation") openSequenceInMutation(seq, acc, `${acc} (${prov.toUpperCase()})`);
      else if (preferredDest === "compare") openSequenceInCompare(seq, acc, `${acc} (${prov.toUpperCase()})`);
      else openSequenceInAnalysis(seq, acc, `${acc} (${prov.toUpperCase()})`);
      const chips = [
        { label: "RNA Tab", onClick: () => openSequenceInRna(seq, acc, `${acc} (${prov.toUpperCase()})`) },
        { label: "Mutation Lab", onClick: () => openSequenceInMutation(seq, acc, `${acc} (${prov.toUpperCase()})`) },
        { label: "Sequence Comparison", onClick: () => openSequenceInCompare(seq, acc, `${acc} (${prov.toUpperCase()})`) },
      ];
      showToast(`Loaded ${acc} in ${preferredDest === "rna" ? "Central Dogma / RNA" : (preferredDest === "mutation" ? "Mutation Lab" : (preferredDest === "compare" ? "Sequence Comparison" : "Sequence Analysis"))}`, chips, 9000);
      return;
    }

    if (!preferredDest && seq && (dt === "dna" || dt === "rna" || dt === "nucleotide" || prov === "ncbi" || prov === "ena" || prov === "ensembl")) {
      const isRna = dt === "rna" || /^(NM_|NR_|XM_|XR_)/i.test(acc);
      if (isRna) {
        openSequenceInRna(seq, acc, `${acc} (${prov.toUpperCase()})`);
        showToast(`Loaded ${acc} in Central Dogma / RNA`, [
          { label: "Sequence Analysis", onClick: () => openSequenceInAnalysis(seq, acc, `${acc} (${prov.toUpperCase()})`) },
          { label: "Mutation Lab", onClick: () => openSequenceInMutation(seq, acc, `${acc} (${prov.toUpperCase()})`) },
          { label: "Sequence Comparison", onClick: () => openSequenceInCompare(seq, acc, `${acc} (${prov.toUpperCase()})`) },
        ], 9000);
      } else {
        openSequenceInAnalysis(seq, acc, `${acc} (${prov.toUpperCase()})`);
        showToast(`Loaded ${acc} in Sequence Analysis`, [
          { label: "RNA Tab", onClick: () => openSequenceInRna(seq, acc, `${acc} (${prov.toUpperCase()})`) },
          { label: "Mutation Lab", onClick: () => openSequenceInMutation(seq, acc, `${acc} (${prov.toUpperCase()})`) },
          { label: "Sequence Comparison", onClick: () => openSequenceInCompare(seq, acc, `${acc} (${prov.toUpperCase()})`) },
        ], 9000);
      }
      return;
    }

    // 4. Pathway / Reaction / Chemical metadata without 3D coords -> detail modal
    const prettyBody = JSON.stringify(norm && Object.keys(norm).length ? norm : data, null, 2);
    const meta = `Provider: ${prov.toUpperCase()} • Accession: ${acc} • Type: ${dt || "metadata"}`;
    showMetadataDetailModal(`${acc} — ${title}`, meta, prettyBody);
    showToast(`Opened ${acc} details (${prov.toUpperCase()})`, [], 5000);
  }

  async function runDbHubFetch(opts = {}) {
    const providerId = String(opts.provider || "").trim().toLowerCase();
    const query = String(opts.query || "").trim();
    const facets = Array.isArray(opts.facets) && opts.facets.length ? opts.facets : null;
    const forceRefresh = opts.forceRefresh !== undefined ? opts.forceRefresh : !!(dbForceRefreshChk && dbForceRefreshChk.checked);
    const saveToLib = opts.saveToLibrary !== undefined ? opts.saveToLibrary : true;
    const autoRoute = opts.autoRoute !== undefined ? opts.autoRoute : true;
    const triggerBtn = opts.triggerBtn || null;

    if (!providerId || !query) {
      if (dbError) dbError.textContent = "Enter an accession or ID to fetch.";
      return null;
    }
    if (dbError) dbError.textContent = "";
    if (dbStatus) dbStatus.textContent = `Fetching ${query} from ${providerId.toUpperCase()}...`;
    if (triggerBtn) triggerBtn.disabled = true;

    try {
      const resp = await fetch(`${API_URL}/api/v1/db/fetch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: providerId,
          query_or_accession: query,
          facets,
          force_refresh: forceRefresh,
          save_to_library: saveToLib,
        }),
      });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (dbError) {
          dbError.innerHTML = "";
          const msgSpan = document.createElement("span");
          msgSpan.textContent = `Error (${resp.status}): ${data.detail || "Lookup failed."}`;
          dbError.appendChild(msgSpan);
          if (resp.status === 400 && data.suggestion) {
            const sugDiv = document.createElement("div");
            sugDiv.style.cssText = "margin-top:6px; font-weight:normal; font-size:12px; color:#0c4a6e; background:#e0f2fe; padding:8px 10px; border-radius:6px; display:flex; gap:10px; align-items:center; flex-wrap:wrap;";
            const stxt = document.createElement("span");
            stxt.textContent = `Suggestion: ${data.suggestion}`;
            const sbtn = document.createElement("button");
            sbtn.type = "button";
            sbtn.className = "export-btn";
            sbtn.textContent = "Try Universal Search";
            sbtn.addEventListener("click", () => {
              if (univSearchInput) univSearchInput.value = query;
              if (univTargetSelect) univTargetSelect.value = "all";
              runUniversalSearch();
            });
            sugDiv.appendChild(stxt);
            sugDiv.appendChild(sbtn);
            dbError.appendChild(sugDiv);
          }
        }
        if (dbStatus) dbStatus.textContent = "";
        return null;
      }

      lastDbResult = data;
      stashUniprotIfPresent(data);
      recordTraceHistory({
        label: `DB ${providerId.toUpperCase()}: ${data.accession || query}`,
        view: "databases",
        provenance: (data.provenance && data.provenance.source_type) || "database_retrieved",
        metric: data.provenance && data.provenance.cache_hit ? "cache hit" : "live fetch",
      });
      if (dbStatus) {
        dbStatus.textContent =
          `Saved ${providerId.toUpperCase()} record ${data.accession || query}` +
          (data.provenance && data.provenance.cache_hit ? " (cache hit)" : "") +
          (data.dataset_id ? " to History & Data Library." : " to History.");
      }
      refreshDbCacheStats();
      if (autoRoute) {
        await routeDbPayload(data, opts.preferredDest || null);
      } else {
        showToast(`Saved ${data.accession || query} to History & Data Library.`, [
          { label: "Open Data Library", onClick: () => switchView("library") },
        ], 6000);
      }
      return data;
    } catch (err) {
      if (dbError) dbError.textContent = `Request failed (backend or network unreachable): ${err.message}`;
      if (dbStatus) dbStatus.textContent = "";
      return null;
    } finally {
      if (triggerBtn) triggerBtn.disabled = false;
    }
  }

  // Wire up the 3 direct database boxes (NCBI, UniProt, RCSB PDB)
  if (dbNcbiInput) {
    dbNcbiInput.addEventListener("input", updateNcbiButtonLabel);
    dbNcbiInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runDbHubFetch({ provider: "ncbi", query: dbNcbiInput.value, facets: getBoxFacets("dbNcbiFacets", ["sequence"]), triggerBtn: dbNcbiFetchBtn });
      }
    });
  }
  if (dbNcbiFetchBtn) {
    dbNcbiFetchBtn.addEventListener("click", () => {
      runDbHubFetch({ provider: "ncbi", query: dbNcbiInput ? dbNcbiInput.value : "", facets: getBoxFacets("dbNcbiFacets", ["sequence"]), triggerBtn: dbNcbiFetchBtn });
    });
  }
  if (dbUniprotInput) {
    dbUniprotInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runDbHubFetch({ provider: "uniprot", query: dbUniprotInput.value, facets: getBoxFacets("dbUniprotFacets", ["metadata", "sequence", "features", "xrefs"]), triggerBtn: dbUniprotFetchBtn });
      }
    });
  }
  if (dbUniprotFetchBtn) {
    dbUniprotFetchBtn.addEventListener("click", () => {
      runDbHubFetch({ provider: "uniprot", query: dbUniprotInput ? dbUniprotInput.value : "", facets: getBoxFacets("dbUniprotFacets", ["metadata", "sequence", "features", "xrefs"]), triggerBtn: dbUniprotFetchBtn });
    });
  }
  if (dbRcsbInput) {
    dbRcsbInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runDbHubFetch({ provider: "rcsb", query: dbRcsbInput.value, facets: getBoxFacets("dbRcsbFacets", ["metadata", "structure_pdb"]), triggerBtn: dbRcsbFetchBtn });
      }
    });
  }
  if (dbRcsbFetchBtn) {
    dbRcsbFetchBtn.addEventListener("click", () => {
      runDbHubFetch({ provider: "rcsb", query: dbRcsbInput ? dbRcsbInput.value : "", facets: getBoxFacets("dbRcsbFacets", ["metadata", "structure_pdb"]), triggerBtn: dbRcsbFetchBtn });
    });
  }

  document.querySelectorAll(".db-quick-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const targetEl = document.getElementById(chip.dataset.targetInput || "");
      if (targetEl) {
        targetEl.value = chip.dataset.val || "";
        targetEl.dispatchEvent(new Event("input"));
        targetEl.focus();
      }
    });
  });

  if (dbClearCacheBtn) {
    dbClearCacheBtn.addEventListener("click", async () => {
      if (!confirm("Clear the local SQLite database lookup cache? Saved Data Library records and Fetch History will NOT be deleted.")) return;
      try {
        const resp = await fetch(`${API_URL}/api/v1/db/cache`, { method: "DELETE" });
        const data = await safeParseJson(resp);
        if (dbStatus) dbStatus.textContent = `Cleared ${data.deleted_entries || 0} cached entry(s).`;
        refreshDbCacheStats();
      } catch (err) {
        if (dbError) dbError.textContent = `Cache clear failed: ${err.message}`;
      }
    });
  }

  // =========================================================================
  // 8f. Universal Search (4th Box: Parallel ID + Name Search Across Providers)
  // =========================================================================

  const univSearchInput = document.getElementById("univSearchInput");
  const univTargetSelect = document.getElementById("univTargetSelect");
  const univSearchBtn = document.getElementById("univSearchBtn");
  const univSearchStatus = document.getElementById("univSearchStatus");
  const univSearchError = document.getElementById("univSearchError");
  const univResultsContainer = document.getElementById("univResultsContainer");
  const univResultsList = document.getElementById("univResultsList");
  const univProviderStatusSummary = document.getElementById("univProviderStatusSummary");
  const univProviderStatusList = document.getElementById("univProviderStatusList");

  function provBadgeClass(st) {
    const s = (st || "").toLowerCase();
    if (s === "experimental") return "prov-experimental";
    if (s === "predicted") return "prov-predicted";
    if (s === "curated") return "prov-curated";
    return "prov-retrieved";
  }

  function statusPillColor(state) {
    if (state === "ok") return "#dcfce7;color:#166534";
    if (state === "no_match") return "var(--studio-surface-muted);color:var(--text-muted)";
    if (state === "skipped_incompatible_id") return "#fef9c3;color:#854d0e";
    if (state === "timeout") return "#ffedd5;color:#9a3412";
    return "#fee2e2;color:#991b1b";
  }

  async function runUniversalSearch() {
    const query = (univSearchInput && univSearchInput.value || "").trim();
    const target = (univTargetSelect && univTargetSelect.value) || "all";
    if (!query) {
      if (univSearchError) univSearchError.textContent = "Enter an ID or keyword (e.g. insulin, P01308, 4INS, aspirin).";
      if (univResultsContainer) univResultsContainer.style.display = "block";
      return;
    }
    if (univSearchError) univSearchError.textContent = "";
    setLoadingStatus(univSearchStatus, `Searching ${target === "all" ? "all websites in parallel" : target.toUpperCase()} for "${query}"...`);
    if (univSearchBtn) univSearchBtn.disabled = true;

    if (_univSearchAbort) {
      try { _univSearchAbort.abort(); } catch (_) {}
    }
    _univSearchAbort = new AbortController();
    const myAbort = _univSearchAbort;

    try {
      const resp = await fetch(`${API_URL}/api/v1/db/universal-search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, target, max_results_per_provider: 5, timeout_seconds: 6.0 }),
        signal: myAbort.signal,
      });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (univSearchError) univSearchError.textContent = `Error (${resp.status}): ${data.detail || "Search failed."}`;
        if (univSearchStatus) univSearchStatus.textContent = "";
        return;
      }

      const hits = data.results || [];
      const statuses = data.provider_statuses || [];
      const sum = data.summary || {};
      if (univSearchStatus) {
        univSearchStatus.textContent =
          `${data.total_results} result(s) from ${sum.providers_ok || 0}/${sum.providers_queried || 0} provider(s) in ${sum.total_latency_ms || 0} ms`;
      }
      if (univResultsContainer) univResultsContainer.style.display = "block";
      if (univResultsList) {
        univResultsList.innerHTML = "";
        if (!hits.length) {
          univResultsList.innerHTML = `<div style="padding:12px; background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:6px; font-size:12px; color:var(--text-muted);">No matches found. Check Provider Status Breakdown below.</div>`;
        } else {
          hits.forEach((h) => {
            const card = document.createElement("div");
            card.style.cssText = "padding:10px 12px; background:#ffffff; border:1px solid #cbd5e1; border-radius:8px; display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap;";
            const badgeCls = provBadgeClass(h.source_type);
            card.innerHTML = `
              <div style="flex:1; min-width:220px;">
                <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-bottom:3px;">
                  <span style="font-size:12.5px; font-weight:700; color:var(--text-primary); background:var(--studio-surface-muted); padding:1px 6px; border-radius:4px;">${escHtml(h.provider_name || h.provider)}</span>
                  <span class="prov-badge ${badgeCls}">${escHtml(h.source_type || "database_retrieved")}</span>
                  <span class="mono" style="font-size:12px; font-weight:700; color:var(--text-accent-sky);">${escHtml(h.accession)}</span>
                </div>
                <div style="font-size:13px; font-weight:600; color:var(--text-primary);">${escHtml(h.title)}</div>
                ${h.subtitle ? `<div style="font-size:12.5px; color:var(--text-muted); margin-top:2px;">${escHtml(h.subtitle)}</div>` : ""}
              </div>
              <div class="univ-card-actions" style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;"></div>
            `;
            const act = card.querySelector(".univ-card-actions");
            const recFacets = (h.recommended_facets && h.recommended_facets.length) ? h.recommended_facets : undefined;

            const fetchBtn = document.createElement("button");
            fetchBtn.type = "button";
            fetchBtn.style.cssText = "padding:6px 12px; font-size:12px;";
            fetchBtn.textContent = inferProviderFetchLabel(h.provider, h.accession, h.data_type);
            fetchBtn.addEventListener("click", () => {
              runDbHubFetch({
                provider: h.provider,
                query: h.accession,
                facets: recFacets,
                autoRoute: true,
                triggerBtn: fetchBtn,
              });
            });
            act.appendChild(fetchBtn);

            const saveOnlyBtn = document.createElement("button");
            saveOnlyBtn.type = "button";
            saveOnlyBtn.className = "export-btn";
            saveOnlyBtn.style.cssText = "padding:5px 10px; font-size:12.5px;";
            saveOnlyBtn.textContent = "Save only";
            saveOnlyBtn.addEventListener("click", () => {
              runDbHubFetch({
                provider: h.provider,
                query: h.accession,
                facets: recFacets,
                autoRoute: false,
                triggerBtn: saveOnlyBtn,
              });
            });
            act.appendChild(saveOnlyBtn);

            if (h.provider === "uniprot" && h.extra && h.extra.can_jump_alphafold) {
              const afBtn = document.createElement("button");
              afBtn.type = "button";
              afBtn.className = "export-btn";
              afBtn.style.cssText = "padding:5px 10px; font-size:12.5px;";
              afBtn.textContent = "AlphaFold 3D";
              afBtn.addEventListener("click", () => {
                runDbHubFetch({
                  provider: "alphafold",
                  query: h.accession,
                  facets: ["metadata", "structure_pdb"],
                  autoRoute: true,
                  triggerBtn: afBtn,
                });
              });
              act.appendChild(afBtn);
            }
            univResultsList.appendChild(card);
          });
        }
      }

      if (univProviderStatusSummary) {
        univProviderStatusSummary.textContent = `Provider Status Breakdown (${sum.providers_ok || 0} ok, ${sum.providers_timeout || 0} timeout, ${sum.providers_error || 0} error)`;
      }
      if (univProviderStatusList) {
        univProviderStatusList.innerHTML = statuses.map((s) => `
          <div style="display:flex; justify-content:space-between; gap:8px; padding:3px 6px; border-bottom:1px solid var(--studio-border); align-items:center; flex-wrap:wrap;">
            <span><strong>${escHtml(s.provider.toUpperCase())}</strong> <span style="padding:1px 6px; border-radius:999px; font-size:12px; font-weight:600; background:${statusPillColor(s.status)};">${escHtml(s.status)}</span></span>
            <span style="color:var(--text-muted); flex:1; text-align:right;">${escHtml(s.message)} (${escHtml(s.latency_ms)} ms)</span>
          </div>
        `).join("");
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (univSearchError) univSearchError.textContent = `Universal search failed: ${formatApiError(err, API_URL)}`;
      if (univSearchStatus) univSearchStatus.textContent = "";
    } finally {
      if (_univSearchAbort === myAbort && univSearchBtn) univSearchBtn.disabled = false;
    }
  }

  if (univSearchBtn) univSearchBtn.addEventListener("click", runUniversalSearch);
  if (univSearchInput) {
    univSearchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runUniversalSearch();
      }
    });
  }
  document.querySelectorAll(".univ-example-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      if (univSearchInput) univSearchInput.value = chip.dataset.q || "";
      if (univTargetSelect) univTargetSelect.value = "all";
      runUniversalSearch();
    });
  });

  // =========================================================================
  // 8g. Fetch History Controller with Destination Picker (M-UX-RESET-V11)
  // =========================================================================

  const histSearchInput = document.getElementById("histSearchInput");
  const histProviderFilter = document.getElementById("histProviderFilter");
  const histStatusFilter = document.getElementById("histStatusFilter");
  const histApplyFilterBtn = document.getElementById("histApplyFilterBtn");
  const histRefreshBtn = document.getElementById("histRefreshBtn");
  const histClearAllBtn = document.getElementById("histClearAllBtn");
  const histStatus = document.getElementById("histStatus");
  const histTableBody = document.getElementById("histTableBody");

  const HIST_DEST_OPTIONS = [
    { value: "analysis", label: "Sequence Analysis (DNA)" },
    { value: "rna", label: "Central Dogma / RNA" },
    { value: "mutation", label: "Mutation Lab" },
    { value: "compare", label: "Sequence Comparison" },
    { value: "protein", label: "Protein Explorer" },
    { value: "structure", label: "Structure 3D" },
    { value: "library", label: "Data Library (Details / Export)" },
  ];

  function inferHistoryCategory(row) {
    const prov = String(row.provider || "").toLowerCase();
    const acc = String(row.accession_or_query || "").toUpperCase();
    const facets = (row.facets || []).map((f) => String(f).toLowerCase());
    if (prov.startsWith("universal:")) return "metadata";
    if (prov === "rcsb" || prov === "alphafold" || facets.includes("structure_pdb") || facets.includes("structure_mmcif")) {
      return "structure";
    }
    if (prov === "uniprot" || /^(NP_|XP_|YP_|WP_|AP_)/.test(acc)) return "protein";
    if (/^(NM_|NR_|XM_|XR_)/.test(acc)) return "rna";
    if (prov === "ncbi" || prov === "ena" || prov === "ensembl") return "dna";
    return "metadata";
  }

  function defaultHistoryDestination(row) {
    const cat = inferHistoryCategory(row);
    if (cat === "structure") return "structure";
    if (cat === "protein") return "protein";
    if (cat === "rna") return "rna";
    if (cat === "dna") return "analysis";
    return "library";
  }

  function isDestinationMismatched(cat, dest) {
    if (dest === "library") return false;
    if (cat === "structure") return dest !== "structure";
    if (cat === "protein") return !["protein", "compare"].includes(dest);
    if (cat === "dna" || cat === "rna") return !["analysis", "rna", "mutation", "compare"].includes(dest);
    return true;
  }

  async function openHistoryRowInDestination(row, dest) {
    const prov = String(row.provider || "").toLowerCase();
    if (prov.startsWith("universal:")) {
      const target = prov.split(":")[1] || "all";
      if (univSearchInput) univSearchInput.value = row.accession_or_query || "";
      if (univTargetSelect) univTargetSelect.value = target;
      switchView("databases");
      runUniversalSearch();
      return;
    }

    if (dest === "library") {
      switchView("library");
      if (row.dataset_id) openLibraryDataset(row.dataset_id);
      return;
    }

    // Try loading saved payload from Data Library first for instant offline-friendly open
    if (row.dataset_id) {
      try {
        const resp = await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(row.dataset_id)}`);
        if (resp.ok) {
          const ds = await safeParseJson(resp);
          const content = ds.content_text || "";
          const fmt = String((ds.metadata && ds.metadata.format) || "").toLowerCase();
          if (dest === "structure" && (ds.data_type === "structure" || ["pdb", "mmcif", "sdf", "mol", "mol2", "xyz"].includes(fmt))) {
            if (structFileInput) structFileInput.value = "";
            if (structRawInput) structRawInput.value = content;
            if (structFormatSelect) structFormatSelect.value = ["pdb", "mmcif", "sdf", "mol", "mol2", "xyz"].includes(fmt) ? fmt : "auto";
            if (structFileStatus) {
              structFileStatus.textContent = `Loaded from History: ${ds.label}`;
              structFileStatus.classList.add("ready");
            }
            setActiveTrace([
              { label: `History: ${row.accession_or_query}`, view: "history" },
              { label: `${row.accession_or_query} (Structure 3D)`, view: "structure" },
            ]);
            switchView("structure");
            await runStructureParse();
            showToast(`Opened ${row.accession_or_query} in Structure 3D`);
            return;
          }
          const seq = stripFastaHeader(content);
          if (dest === "protein" && seq && ds.data_type === "protein") {
            setProtSrcMode("paste");
            if (protSeqInput) protSeqInput.value = seq;
            if (protSeqIdInput) protSeqIdInput.value = ds.accession || row.accession_or_query;
            setActiveTrace([
              { label: `History: ${row.accession_or_query}`, view: "history" },
              { label: `${row.accession_or_query} (Protein Explorer)`, view: "protein" },
            ]);
            switchView("protein");
            runProteinAnalysis(true);
            showToast(`Opened ${row.accession_or_query} in Protein Explorer`);
            return;
          }
          if (["analysis", "rna", "mutation", "compare"].includes(dest) && seq && ["dna", "rna"].includes(ds.data_type)) {
            if (dest === "rna") openSequenceInRna(seq, row.accession_or_query, `History: ${row.accession_or_query}`);
            else if (dest === "mutation") openSequenceInMutation(seq, row.accession_or_query, `History: ${row.accession_or_query}`);
            else if (dest === "compare") openSequenceInCompare(seq, row.accession_or_query, `History: ${row.accession_or_query}`);
            else openSequenceInAnalysis(seq, row.accession_or_query, `History: ${row.accession_or_query}`);
            showToast(`Opened ${row.accession_or_query} in ${HIST_DEST_OPTIONS.find((o) => o.value === dest)?.label || dest}`);
            return;
          }
        }
      } catch (_) {
        // Fallback to live/cached fetch below
      }
    }

    // Re-fetch cleanly if no saved dataset payload matches
    await runDbHubFetch({
      provider: row.provider,
      query: row.accession_or_query,
      facets: row.facets,
      forceRefresh: false,
      autoRoute: true,
      preferredDest: dest,
    });
  }

  async function loadFetchHistory() {
    if (!histTableBody) return;
    const params = new URLSearchParams({ limit: "100", offset: "0" });
    if (histProviderFilter && histProviderFilter.value) params.set("provider", histProviderFilter.value);
    if (histStatusFilter && histStatusFilter.value) params.set("status", histStatusFilter.value);
    if (histSearchInput && histSearchInput.value.trim()) params.set("search", histSearchInput.value.trim());

    if (_histFetchAbort) {
      try { _histFetchAbort.abort(); } catch (_) {}
    }
    _histFetchAbort = new AbortController();
    setLoadingStatus(histStatus, "Loading history...");
    try {
      const resp = await fetch(`${API_URL}/api/v1/history?${params.toString()}`, { signal: _histFetchAbort.signal });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (histStatus) histStatus.textContent = `Error loading history: ${data.detail || resp.status}`;
        return;
      }
      const items = data.items || [];
      if (histStatus) histStatus.textContent = `Showing ${items.length} of ${data.total || 0} recorded lookup(s).`;
      if (!items.length) {
        histTableBody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--text-muted); padding:16px;">No matching history entries.</td></tr>`;
        return;
      }
      histTableBody.innerHTML = "";
      items.forEach((row) => {
        const tr = document.createElement("tr");
        const stBadge = row.status === "ok"
          ? `<span class="prov-badge prov-parsed">OK</span>`
          : `<span class="prov-badge prov-error" title="${escHtml(row.error_message || "")}">ERROR</span>`;
        const provMeta = sourceTypeBadgeMeta(row.source_type);
        const cacheTag = row.cache_hit ? ` <span class="prov-badge prov-computed">Cache</span>` : "";
        const timeStr = (row.created_at_utc || "").replace("T", " ").slice(0, 19);
        tr.innerHTML = `
          <td class="mono" style="white-space:nowrap;">${escHtml(timeStr)}</td>
          <td><strong>${escHtml((row.provider || "").toUpperCase())}</strong></td>
          <td class="mono"><div>${escHtml(row.accession_or_query)}</div><div style="font-size:12px; color:var(--text-muted); font-family:inherit;">${escHtml(row.record_title || row.error_message || "")}</div></td>
          <td style="font-size:12.5px; color:var(--text-muted);">${escHtml((row.facets || []).join(", "))}</td>
          <td>${stBadge}</td>
          <td><span class="prov-badge ${provMeta.cls}">${escHtml(provMeta.label)}</span>${cacheTag}</td>
          <td style="white-space:nowrap;"></td>
        `;
        const actionsCell = tr.lastElementChild;
        const wrap = document.createElement("div");
        wrap.style.cssText = "display:flex; gap:5px; align-items:center; flex-wrap:wrap;";

        if (row.status === "ok") {
          const cat = inferHistoryCategory(row);
          const defDest = defaultHistoryDestination(row);
          const sel = document.createElement("select");
          sel.className = "hist-dest-select";
          sel.setAttribute("aria-label", `Choose section to open ${row.accession_or_query}`);
          HIST_DEST_OPTIONS.forEach((opt) => {
            const o = document.createElement("option");
            o.value = opt.value;
            const mismatch = isDestinationMismatched(cat, opt.value);
            o.textContent = mismatch ? `${opt.label} (type mismatch)` : opt.label;
            if (mismatch) o.style.color = "#94a3b8";
            if (opt.value === defDest) o.selected = true;
            sel.appendChild(o);
          });
          wrap.appendChild(sel);

          const openBtn = document.createElement("button");
          openBtn.type = "button";
          openBtn.style.cssText = "padding:4px 10px; font-size:12.5px;";
          openBtn.textContent = "Open ->";
          openBtn.addEventListener("click", () => {
            const chosen = sel.value;
            if (isDestinationMismatched(cat, chosen)) {
              showToast(`Note: "${row.accession_or_query}" looks like ${cat}, which may not match ${chosen}. Attempting to open...`, [], 5500);
            }
            openHistoryRowInDestination(row, chosen);
          });
          wrap.appendChild(openBtn);
        }

        if (!String(row.provider || "").startsWith("universal:")) {
          const refetchBtn = document.createElement("button");
          refetchBtn.type = "button";
          refetchBtn.className = "export-btn";
          refetchBtn.style.cssText = "padding:3px 8px; font-size:12px;";
          refetchBtn.textContent = "Re-fetch";
          refetchBtn.title = "Bypass local cache and fetch fresh upstream data";
          refetchBtn.addEventListener("click", async () => {
            await runDbHubFetch({
              provider: row.provider,
              query: row.accession_or_query,
              facets: row.facets,
              forceRefresh: true,
              autoRoute: true,
            });
            loadFetchHistory();
          });
          wrap.appendChild(refetchBtn);
        }

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "export-btn";
        delBtn.style.cssText = "padding:3px 8px; font-size:12px; color:var(--text-accent-rose); border-color:rgba(190,18,60,0.45);";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await fetch(`${API_URL}/api/v1/history/${encodeURIComponent(row.id)}`, { method: "DELETE" });
          loadFetchHistory();
        });
        wrap.appendChild(delBtn);

        actionsCell.appendChild(wrap);
        histTableBody.appendChild(tr);
      });
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (histStatus) histStatus.textContent = `History unreachable: ${err.message}`;
    }
  }

  if (histApplyFilterBtn) histApplyFilterBtn.addEventListener("click", loadFetchHistory);
  if (histRefreshBtn) histRefreshBtn.addEventListener("click", loadFetchHistory);
  if (histSearchInput) {
    const debouncedHistorySearch = debounce(loadFetchHistory, 200);
    histSearchInput.addEventListener("input", debouncedHistorySearch);
    histSearchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadFetchHistory();
    });
  }
  if (histClearAllBtn) {
    histClearAllBtn.addEventListener("click", async () => {
      if (!confirm("Clear all persistent fetch history entries?")) return;
      await fetch(`${API_URL}/api/v1/history`, { method: "DELETE" });
      loadFetchHistory();
    });
  }

  // =========================================================================
  // 8h. Unified Data Library Controller (M-DATAHUB-UI)
  // =========================================================================

  let libActiveType = "";
  const libSelectedIds = new Set();
  let libLastModalItem = null;

  const libDropzone = document.getElementById("libDropzone");
  const libFileInput = document.getElementById("libFileInput");
  const libChooseFilesBtn = document.getElementById("libChooseFilesBtn");
  const libImportTagsInput = document.getElementById("libImportTagsInput");
  const libImportStatus = document.getElementById("libImportStatus");
  const libTypeChips = document.getElementById("libTypeChips");
  const libSearchInput = document.getElementById("libSearchInput");
  const libTagFilterInput = document.getElementById("libTagFilterInput");
  const libApplyFilterBtn = document.getElementById("libApplyFilterBtn");
  const libRefreshBtn = document.getElementById("libRefreshBtn");
  const libExportZipBtn = document.getElementById("libExportZipBtn");
  const libSelectAllChk = document.getElementById("libSelectAllChk");
  const libStatus = document.getElementById("libStatus");
  const libTableBody = document.getElementById("libTableBody");
  const libPreviewModal = document.getElementById("libPreviewModal");
  const libModalTitle = document.getElementById("libModalTitle");
  const libModalMeta = document.getElementById("libModalMeta");
  const libModalBody = document.getElementById("libModalBody");
  const libModalDownloadBtn = document.getElementById("libModalDownloadBtn");
  const libModalCloseBtn = document.getElementById("libModalCloseBtn");

  function updateLibExportCount() {
    if (libExportZipBtn) {
      libExportZipBtn.textContent = `Bulk Export ZIP (${libSelectedIds.size})`;
    }
    const delSelBtn = document.getElementById("libDeleteSelectedBtn");
    if (delSelBtn) {
      delSelBtn.textContent = `Delete Selected (${libSelectedIds.size})`;
    }
  }

  function showLibPreviewModal(ds) {
    libLastModalItem = ds;
    if (!libPreviewModal) return;
    if (libModalTitle) libModalTitle.textContent = ds.label || ds.id;
    if (libModalMeta) {
      libModalMeta.textContent =
        `Type: ${ds.data_type} • Source: ${ds.source}${ds.provider ? " (" + ds.provider + ")" : ""} • ${ds.size_bytes} bytes • SHA-256: ${(ds.sha256 || "").slice(0, 12)}...`;
    }
    if (libModalBody) libModalBody.textContent = ds.content_text || "";
    libPreviewModal.style.display = "flex";
  }

  function routeDatasetLabel(dataType, metadata) {
    const dt = (dataType || "").toLowerCase();
    const fmt = ((metadata && metadata.format) || "").toLowerCase();
    if (dt === "chemical" && ["sdf", "mol", "mol2", "xyz"].includes(fmt)) return "Open in 3D Viewer";
    switch (dt) {
      case "dna": return "Open in RNA / Seq";
      case "rna": return "Open in RNA Lab";
      case "protein": return "Open in Protein Explorer";
      case "structure": return "Open in Structure 3D";
      case "pathway": return "Inspect Pathway";
      case "reaction": return "Inspect Reaction";
      case "chemical": return "Inspect Chemical";
      case "variant": return "Inspect Variants";
      case "literature": return "Inspect Literature";
      default: return "Preview JSON/Text";
    }
  }

  function stripFastaHeader(text) {
    const lines = String(text || "").split(/\r?\n/).filter((l) => l.trim() && !l.trim().startsWith(">"));
    return lines.join("").toUpperCase().replace(/[^A-Z*-]/g, "");
  }

  async function openLibraryDataset(datasetId) {
    try {
      const resp = await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(datasetId)}`);
      const ds = await safeParseJson(resp);
      if (!resp.ok) {
        alert(`Could not load dataset: ${ds.detail || resp.status}`);
        return;
      }
      const dt = (ds.data_type || "other").toLowerCase();
      const dsFmt = ((ds.metadata && ds.metadata.format) || "").toLowerCase();
      if (dt === "structure" || (dt === "chemical" && ["sdf", "mol", "mol2", "xyz"].includes(dsFmt))) {
        if (structFileInput) structFileInput.value = "";
        if (structRawInput) structRawInput.value = ds.content_text || "";
        if (structFormatSelect) {
          structFormatSelect.value = ["mmcif", "pdb", "sdf", "mol", "mol2", "xyz"].includes(dsFmt) ? dsFmt : "auto";
        }
        if (structFileStatus) {
          structFileStatus.textContent = `Loaded from Data Library: ${ds.label}`;
          structFileStatus.classList.add("ready");
        }
        switchView("structure");
        await runStructureParse();
      } else if (dt === "protein") {
        const seq = stripFastaHeader(ds.content_text || "");
        if (seq && seq.length >= 2) {
          setProtSrcMode("paste");
          if (protSeqInput) protSeqInput.value = seq;
          if (protSeqIdInput) protSeqIdInput.value = ds.accession || ds.label || "PROTEIN";
          switchView("protein");
          runProteinAnalysis(true);
        } else {
          showLibPreviewModal(ds);
        }
      } else if (dt === "dna" || dt === "rna") {
        const seq = stripFastaHeader(ds.content_text || "");
        if (seq && seq.length >= 3) {
          setRnaInputMode("paste");
          if (rnaDnaInput) rnaDnaInput.value = seq;
          if (rnaPasteSeqId) rnaPasteSeqId.value = ds.accession || ds.label || "SEQ";
          switchView("rna");
        } else {
          showLibPreviewModal(ds);
        }
      } else if (dt === "variant") {
        showLibPreviewModal(ds);
      } else {
        showLibPreviewModal(ds);
      }
    } catch (err) {
      alert(`Failed to open dataset: ${err.message}`);
    }
  }

  async function importLibraryFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const fd = new FormData();
    Array.from(fileList).forEach((f) => fd.append("files", f));
    if (libImportTagsInput && libImportTagsInput.value.trim()) {
      fd.append("tags", libImportTagsInput.value.trim());
    }
    setLoadingStatus(libImportStatus, `Importing ${fileList.length} file(s)...`);
    try {
      const resp = await fetch(`${API_URL}/api/v1/library/import`, { method: "POST", body: fd });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (libImportStatus) libImportStatus.textContent = `Import error (${resp.status}): ${data.detail || "Failed."}`;
        return;
      }
      if (libImportStatus) {
        libImportStatus.textContent = `Imported ${data.imported_count || 0} dataset(s) · ${data.warned_count || 0} warning(s) · ${data.skipped_count || 0} skipped.`;
      }
      const banner = document.getElementById("libImportReportBanner");
      if (banner && Array.isArray(data.report) && data.report.length) {
        banner.style.display = "block";
        const rowsHtml = data.report.map((r) => {
          const clr = r.status === "imported" ? "#166534" : (r.status === "warning" ? "#92400e" : "#991b1b");
          return `<div style="padding:3px 0; border-bottom:1px solid var(--studio-border);">
            <strong style="color:${clr};">[${escHtml(r.status.toUpperCase())}]</strong>
            <span class="mono">${escHtml(r.filename)}</span>
            <span style="color:var(--text-muted);">(${escHtml(r.detected_format)} &rarr; ${escHtml(r.data_type)}) — ${escHtml(r.summary || "")}</span>
          </div>`;
        }).join("");
        const zipNote = (data.zip_security || []).map((z) =>
          `ZIP <code>${escHtml(z.archive)}</code>: ${escHtml(z.blocked_entries)} blocked, ${escHtml(z.skipped_junk)} junk skipped.`
        ).join(" ");
        banner.innerHTML = `<div style="font-weight:700; margin-bottom:4px;">Import Report (${escHtml(data.imported_count || 0)} imported, ${escHtml(data.warned_count || 0)} warned, ${escHtml(data.skipped_count || 0)} skipped)</div>${zipNote ? `<div style="font-size:12.5px; color:var(--text-accent-sky); margin-bottom:4px;">${zipNote}</div>` : ""}<details ${data.skipped_count > 0 ? "open" : ""}><summary style="cursor:pointer; font-size:12.5px; color:var(--text-secondary);">Per-file details (${data.report.length})</summary>${rowsHtml}</details>`;
      }
      loadDataLibrary();
    } catch (err) {
      if (libImportStatus) libImportStatus.textContent = `Import failed: ${err.message}`;
    }
  }

  async function loadDataLibrary() {
    if (!libTableBody) return;
    const params = new URLSearchParams({ limit: "100", offset: "0" });
    if (libActiveType) params.set("data_type", libActiveType);
    if (libSearchInput && libSearchInput.value.trim()) params.set("search", libSearchInput.value.trim());
    if (libTagFilterInput && libTagFilterInput.value.trim()) params.set("tag", libTagFilterInput.value.trim());

    if (_libFetchAbort) {
      try { _libFetchAbort.abort(); } catch (_) {}
    }
    _libFetchAbort = new AbortController();
    setLoadingStatus(libStatus, "Loading library...");
    try {
      const resp = await fetch(`${API_URL}/api/v1/library?${params.toString()}`, { signal: _libFetchAbort.signal });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (libStatus) libStatus.textContent = `Error loading library: ${data.detail || resp.status}`;
        return;
      }
      const items = data.items || [];
      if (libStatus) libStatus.textContent = `Showing ${items.length} of ${data.total || 0} stored dataset(s).`;
      if (!items.length) {
        libTableBody.innerHTML = `<tr><td colspan="8" style="text-align:center; color:var(--text-muted); padding:16px;">No datasets found. Upload files above or fetch from the Databases tab.</td></tr>`;
        return;
      }
      libTableBody.innerHTML = "";
      items.forEach((ds) => {
        const tr = document.createElement("tr");
        const dtCls = `data-type-${(ds.data_type || "other").replace(/[^a-z]/g, "")}`;
        const sizeStr = ds.size_bytes >= 1024 ? `${(ds.size_bytes / 1024).toFixed(1)} KB` : `${ds.size_bytes} B`;
        const timeStr = (ds.created_at_utc || "").replace("T", " ").slice(0, 19);
        const srcText = ds.provider ? `${ds.source} (${ds.provider})` : ds.source;

        tr.innerHTML = `
          <td><input type="checkbox" class="lib-row-chk" data-id="${escHtml(ds.id)}" ${libSelectedIds.has(ds.id) ? "checked" : ""}></td>
          <td><strong style="color:var(--text-primary);">${escHtml(ds.label)}</strong><div style="font-size:12px; color:var(--text-muted);">${escHtml((ds.tags || []).join(", "))}</div></td>
          <td><span class="data-type-badge ${dtCls}">${escHtml(ds.data_type)}</span></td>
          <td style="font-size:12.5px; color:var(--text-secondary);">${escHtml(srcText)}</td>
          <td class="mono">${escHtml(sizeStr)}</td>
          <td class="mono" style="font-size:12px; color:var(--text-muted);" title="${escHtml(ds.sha256 || "")}">${escHtml((ds.sha256 || "").slice(0, 10))}…</td>
          <td class="mono" style="white-space:nowrap; font-size:12.5px;">${escHtml(timeStr)}</td>
          <td style="white-space:nowrap;"></td>
        `;
        const chk = tr.querySelector(".lib-row-chk");
        chk.addEventListener("change", () => {
          if (chk.checked) libSelectedIds.add(ds.id);
          else libSelectedIds.delete(ds.id);
          updateLibExportCount();
        });

        const actions = tr.lastElementChild;
        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "export-btn";
        openBtn.style.cssText = "padding:3px 8px; font-size:12px; margin-right:4px;";
        openBtn.textContent = routeDatasetLabel(ds.data_type, ds.metadata);
        openBtn.addEventListener("click", () => openLibraryDataset(ds.id));
        actions.appendChild(openBtn);

        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "export-btn";
        viewBtn.style.cssText = "padding:3px 8px; font-size:12px; margin-right:4px;";
        viewBtn.textContent = "Raw";
        viewBtn.addEventListener("click", async () => {
          const r = await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(ds.id)}`);
          if (r.ok) showLibPreviewModal(await safeParseJson(r));
        });
        actions.appendChild(viewBtn);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "export-btn";
        delBtn.style.cssText = "padding:3px 8px; font-size:12px; color:var(--text-accent-rose); border-color:rgba(190,18,60,0.45);";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(ds.id)}`, { method: "DELETE" });
          libSelectedIds.delete(ds.id);
          updateLibExportCount();
          loadDataLibrary();
        });
        actions.appendChild(delBtn);

        libTableBody.appendChild(tr);
      });
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (libStatus) libStatus.textContent = `Library unreachable: ${err.message}`;
    }
  }

  if (libDropzone && libFileInput) {
    libDropzone.addEventListener("click", () => libFileInput.click());
    libDropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        libFileInput.click();
      }
    });
    libDropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      libDropzone.classList.add("dragover");
    });
    libDropzone.addEventListener("dragleave", () => libDropzone.classList.remove("dragover"));
    libDropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      libDropzone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files) importLibraryFiles(e.dataTransfer.files);
    });
    libFileInput.addEventListener("change", () => {
      importLibraryFiles(libFileInput.files);
      libFileInput.value = "";
    });
  }
  if (libChooseFilesBtn && libFileInput) libChooseFilesBtn.addEventListener("click", () => libFileInput.click());
  if (libTypeChips) {
    libTypeChips.querySelectorAll(".lib-type-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        libActiveType = btn.dataset.type || "";
        libTypeChips.querySelectorAll(".lib-type-chip").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.style.background = active ? "#0284c7" : "";
          b.style.color = active ? "#fff" : "";
          b.style.borderColor = active ? "#0284c7" : "";
        });
        loadDataLibrary();
      });
    });
  }
  if (libApplyFilterBtn) libApplyFilterBtn.addEventListener("click", loadDataLibrary);
  if (libRefreshBtn) libRefreshBtn.addEventListener("click", loadDataLibrary);
  if (libSearchInput) {
    const debouncedLibSearch = debounce(loadDataLibrary, 200);
    libSearchInput.addEventListener("input", debouncedLibSearch);
    libSearchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadDataLibrary();
    });
  }
  if (libTagFilterInput) {
    const debouncedLibTagSearch = debounce(loadDataLibrary, 200);
    libTagFilterInput.addEventListener("input", debouncedLibTagSearch);
  }
  if (libSelectAllChk && libTableBody) {
    libSelectAllChk.addEventListener("change", () => {
      libTableBody.querySelectorAll(".lib-row-chk").forEach((chk) => {
        chk.checked = libSelectAllChk.checked;
        if (chk.checked) libSelectedIds.add(chk.dataset.id);
        else libSelectedIds.delete(chk.dataset.id);
      });
      updateLibExportCount();
    });
  }
  if (libExportZipBtn) {
    libExportZipBtn.addEventListener("click", async () => {
      if (!libSelectedIds.size) {
        alert("Select one or more datasets using row checkboxes first.");
        return;
      }
      try {
        const resp = await fetch(`${API_URL}/api/v1/library/export-zip`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dataset_ids: Array.from(libSelectedIds) }),
        });
        if (!resp.ok) {
          const errData = await safeParseJson(resp);
          alert(`ZIP export failed: ${errData.detail || resp.status}`);
          return;
        }
        const blob = await resp.blob();
        downloadBlob(blob, "sutra_library_bundle.zip");
      } catch (err) {
        alert(`ZIP export error: ${err.message}`);
      }
    });
  }
  if (libModalCloseBtn && libPreviewModal) {
    libModalCloseBtn.addEventListener("click", () => { libPreviewModal.style.display = "none"; });
    libPreviewModal.addEventListener("click", (e) => {
      if (e.target === libPreviewModal) libPreviewModal.style.display = "none";
    });
  }
  if (libModalDownloadBtn) {
    libModalDownloadBtn.addEventListener("click", () => {
      if (!libLastModalItem) return;
      const name = (libLastModalItem.label || libLastModalItem.id).replace(/[^a-zA-Z0-9._-]/g, "_");
      downloadBlob(new Blob([libLastModalItem.content_text || ""], { type: "text/plain" }), name);
    });
  }

  // =========================================================================
  // 8f. Genetic Code Notices, Universal Exports & Trace History Drawer
  // =========================================================================

  const GENETIC_CODE_NOTES = {
    "2": "Active: NCBI Table 2 (Vertebrate Mitochondrial) — TGA→W, ATA→M, AGA/AGG→Stop. Alt starts: ATT/ATC/ATA/GTG.",
    "11": "Active: NCBI Table 11 (Bacterial, Archaeal & Plant Plastid) — same codon table as Standard, alt starts GTG/TTG/ATT/ATC/ATA/CTG.",
  };

  function bindGeneticCodeNotice(selectId, noticeId) {
    const sel = document.getElementById(selectId);
    const notice = document.getElementById(noticeId);
    if (!sel || !notice) return;
    const sync = () => {
      const msg = GENETIC_CODE_NOTES[sel.value];
      if (msg) {
        notice.textContent = msg;
        notice.style.display = "block";
      } else {
        notice.style.display = "none";
      }
    };
    sel.addEventListener("change", sync);
    sync();
  }
  bindGeneticCodeNotice("rnaGeneticCodeSelect", "rnaGeneticCodeNotice");
  bindGeneticCodeNotice("mutGeneticCodeSelect", "mutGeneticCodeNotice");

  const exportAlignJsonBtn = document.getElementById("exportAlignJsonBtn");
  if (exportAlignJsonBtn) {
    exportAlignJsonBtn.addEventListener("click", () => {
      if (!lastAlignResult) return;
      exportReproducibleJson(
        "pairwise_alignment",
        lastAlignResult,
        lastAlignResult.provenance,
        lastAlignResult.scoring,
        `sutra_align_${lastAlignResult.sequence_a_id}_vs_${lastAlignResult.sequence_b_id}`
      );
    });
  }

  const exportProtJsonBtn = document.getElementById("exportProtJsonBtn");
  if (exportProtJsonBtn) {
    exportProtJsonBtn.addEventListener("click", () => {
      if (!lastProtResult) return;
      exportReproducibleJson(
        "protein_properties",
        lastProtResult,
        lastProtResult.provenance,
        lastProtResult.provenance && lastProtResult.provenance.parameters,
        `sutra_protein_${lastProtResult.sequence_id || "analysis"}`
      );
    });
  }

  const traceHistoryToggleBtn = document.getElementById("traceHistoryToggleBtn");
  const traceHistoryDrawer = document.getElementById("traceHistoryDrawer");
  const traceHistoryClearBtn = document.getElementById("traceHistoryClearBtn");
  const traceHistoryExportBtn = document.getElementById("traceHistoryExportBtn");

  if (traceHistoryToggleBtn && traceHistoryDrawer) {
    traceHistoryToggleBtn.addEventListener("click", () => {
      const open = traceHistoryDrawer.style.display !== "none";
      traceHistoryDrawer.style.display = open ? "none" : "block";
    });
  }
  if (traceHistoryClearBtn) {
    traceHistoryClearBtn.addEventListener("click", () => {
      traceHistory = [];
      renderTraceHistoryDrawer();
    });
  }
  if (traceHistoryExportBtn) {
    traceHistoryExportBtn.addEventListener("click", () => {
      exportReproducibleJson(
        "session_trace_history",
        traceHistory,
        { origin_tag: "session_audit_log" },
        { entry_count: traceHistory.length },
        "sutra_trace_history"
      );
    });
  }

  // =========================================================================
  // 8i. Consistent Clear / Reset Controls Across All Tabs (M-CLEAR-ALL-TABS)
  // =========================================================================

  function _clearCanvas(canvasId) {
    const c = document.getElementById(canvasId);
    if (c && c.getContext) {
      const ctx = c.getContext("2d");
      ctx.clearRect(0, 0, c.width, c.height);
    }
  }

  function _setText(id, val) {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  function _setHtml(id, val) {
    const el = document.getElementById(id);
    if (el) el.innerHTML = val;
  }

  function _hide(id) {
    const el = document.getElementById(id);
    if (el) el.style.display = "none";
  }

  function _setVal(id, val) {
    const el = document.getElementById(id);
    if (el) el.value = val;
  }

  function clearAnalysisView() {
    selectedFile = null;
    lastResults = null;
    currentSequenceDetail = null;
    _setVal("fileInput", "");
    const btn = document.getElementById("analyzeBtn");
    if (btn) btn.disabled = true;
    _setText("status", "");
    _setText("error", "");
    _setHtml("warnings", "");
    _hide("overviewCard");
    _hide("chartCard");
    _hide("detailCard");
    _setHtml("overviewTable", "");
    _setHtml("detailStats", "");
    _setHtml("orfTrack", "");
    _setHtml("orfSelectedInfo", "");
    _setHtml("codonStrip", "");
    _setHtml("codonUsageTable", "");
    _setText("revCompBlock", "");
    _clearCanvas("gcChart");
    _clearCanvas("compositionChart");
  }

  function clearCompareView() {
    compareFileA = null;
    compareFileB = null;
    parsedSeqA = null;
    parsedSeqB = null;
    compareMultiFile = null;
    multiParsedSeqs = [];
    lastCompareResult = null;
    lastAlignResult = null;
    isComparing = false;
    ["fileInputA", "fileInputB", "fileInputMulti", "rawSeqAId", "rawSeqAInput", "rawSeqBId", "rawSeqBInput"].forEach((id) => _setVal(id, ""));
    _setText("fileBadgeA", "No file selected");
    _setText("fileBadgeB", "No file selected");
    _setText("fileBadgeMulti", "No file selected");
    ["fileBadgeA", "fileBadgeB", "fileBadgeMulti"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.classList.remove("ready");
    });
    _hide("multiSelectGrid");
    _setHtml("seqSelectA", "");
    _setHtml("seqSelectB", "");
    _setText("compareStatus", "");
    _setText("compareError", "");
    _setHtml("compareWarnings", "");
    _hide("compareResultsCard");
    _hide("alignResultsCard");
    _setHtml("positionalTrackContainer", "");
    _setHtml("alignBlocksContainer", "");
    _setHtml("alignStatsGrid", "");
    if (typeof window.__sutraClearUniversalCompare === "function") {
      window.__sutraClearUniversalCompare();
    }
    if (typeof updateCompareButtons === "function") updateCompareButtons();
  }

  function clearCodonsView() {
    currentCodonFilter = "all";
    codonSearchTerm = "";
    selectedCodonKey = "ATG";
    _setVal("codonSearchInput", "");
    const pillsWrap = document.getElementById("codonFilterPills");
    if (pillsWrap) {
      pillsWrap.querySelectorAll(".filter-pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.filter === "all");
      });
    }
    renderGeneticCodeGrid();
    inspectCodon("ATG");
  }

  function clearRnaView() {
    lastRnaResult = null;
    ["rnaDnaInput", "rnaPasteSeqId", "rnaFileInput", "rnaRegionStart", "rnaRegionEnd"].forEach((id) => _setVal(id, ""));
    _setVal("rnaStrandSelect", "coding");
    _setVal("rnaFrameSelect", "1");
    _setVal("rnaGeneticCodeSelect", "1");
    const stopFirst = document.getElementById("rnaStopAtFirstStop");
    if (stopFirst) stopFirst.checked = true;
    const incStop = document.getElementById("rnaIncludeStop");
    if (incStop) incStop.checked = false;
    const badge = document.getElementById("rnaFileBadge");
    if (badge) { badge.textContent = "No file selected"; badge.classList.remove("ready"); }
    _hide("rnaFastaSeqSelectGroup");
    _setHtml("rnaFastaSeqSelect", "");
    _hide("rnaGeneticCodeNotice");
    _setText("rnaStatus", "");
    _setText("rnaError", "");
    _setHtml("rnaWarnings", "");
    _hide("rnaResultsCard");
    _hide("rnaCodonInspector");
    _setHtml("rnaStatsGrid", "");
    _setHtml("rnaBaseBar", "");
    _setHtml("rnaBaseLegend", "");
    _setHtml("rnaAlignedTrack", "");
    _setText("rnaCodingDnaBlock", "");
    _setText("rnaMrnaBlock", "");
    _setText("rnaProteinBlock", "");
  }

  function clearMutationView() {
    lastMutResult = null;
    ["mutWtInput", "mutWtSeqId", "mutWtFileInput", "mutRegionStart", "mutRegionEnd", "mutEditPosition", "mutAltBases", "mutRefBases", "mutMutInput", "mutMutFileInput"].forEach((id) => _setVal(id, ""));
    _setVal("mutDeleteLength", "1");
    _setVal("mutStrandSelect", "coding");
    _setVal("mutFrameSelect", "1");
    _setVal("mutGeneticCodeSelect", "1");
    const wtBadge = document.getElementById("mutWtFileBadge");
    if (wtBadge) { wtBadge.textContent = "No file selected"; wtBadge.classList.remove("ready"); }
    const mutBadge = document.getElementById("mutMutFileBadge");
    if (mutBadge) { mutBadge.textContent = "No file selected"; mutBadge.classList.remove("ready"); }
    _hide("mutWtSeqSelectGroup");
    _setHtml("mutWtSeqSelect", "");
    _hide("mutGeneticCodeNotice");
    _setText("mutStatus", "");
    _setText("mutError", "");
    _setHtml("mutWarnings", "");
    _hide("mutResultsCard");
    _setHtml("mutStatsGrid", "");
    _setHtml("mutAlignedTrack", "");
    _setText("mutWtProteinBlock", "");
    _setText("mutMutProteinBlock", "");
  }

  function clearProteinView() {
    lastProtResult = null;
    ["protSeqInput", "protFastaInput", "protDnaInput", "protSeqIdInput"].forEach((id) => _setVal(id, ""));
    _setVal("protWindowInput", "9");
    _setVal("protPhInput", "7.4");
    _setVal("protGeneticCodeSelect", "1");
    _setText("protStatus", "");
    _setText("protError", "");
    _hide("protResultsCard");
    _hide("protResidueInspector");
    _setHtml("protStatsGrid", "");
    _setHtml("protClassPills", "");
    _setHtml("protCompGrid", "");
    _setHtml("protResidueStrip", "");
    _clearCanvas("protHydroCanvas");
  }

  function clearStructureView() {
    stopStructMotion();
    if (typeof stopProcessAnimation === "function") stopProcessAnimation();
    structProcData = null;
    _hide("structProcessPanel");
    lastStructData = null;
    lastStructText = "";
    lastStructFormat = "pdb";
    lastStructMap = null;
    structOriginalText = "";
    structOriginalFormat = "pdb";
    structMeasureMode = false;
    structMeasurePicked = [];
    structHiddenChains = new Set();
    currentStructStyle = "auto";
    structActiveSelection = null;
    structActiveBaseFilter = null;
    if (structStyleSelect) structStyleSelect.value = "auto";
    if (structOverrideSphereChk) structOverrideSphereChk.checked = false;
    if (structBasePicker) structBasePicker.style.display = "none";
    if (structBaseFilterInfo) structBaseFilterInfo.textContent = "";
    if (structViewer) {
      try { structViewer.clear(); } catch (_) {}
      structViewer = null;
    }
    if (structViewerBox) {
      structViewerBox.innerHTML = `<div id="structViewerFallback" class="struct-viewer-fallback">Click any live PDB example above (<strong>4INS</strong>, <strong>1BNA</strong>, <strong>1EHZ</strong>, <strong>1TUP</strong>), load an offline sample, or upload a file to explore in 3D.</div>`;
    }
    ["structFileInput", "structRawInput", "structEditRemoveLigand", "structEditKeepChains", "structEditNote", "structMapSeqInput"].forEach((id) => _setVal(id, ""));
    _setVal("structMapSeqIdInput", "QUERY");
    _setVal("structFormatSelect", "auto");
    const rmW = document.getElementById("structEditRemoveWaters");
    if (rmW) rmW.checked = false;
    const badge = document.getElementById("structFileStatus");
    if (badge) { badge.textContent = "No structure file loaded yet — click a live PDB example or offline sample above."; badge.classList.remove("ready"); }
    _setText("structStatus", "");
    _setText("structError", "");
    _setText("structEditStatus", "");
    _setText("structMapSummary", "");
    _setText("structSelectedResInfo", "");
    _setText("structWaterSummary", "0 waters");
    _hide("structEditedBadge");
    _hide("structViewerNotice");
    _hide("structAtomInspectorBar");
    _hide("structResultsCard");
    _hide("structInspectorContent");
    _hide("structInspectorUndoBtn");
    _hide("structInspectorEditNote");
    const emptyInsp = document.getElementById("structInspectorEmpty");
    if (emptyInsp) emptyInsp.style.display = "block";
    _setHtml("structStatsGrid", "");
    _setHtml("structResidueStrip", "");
    _setHtml("structAtomTable", "");
    _setHtml("structDisulfideTable", "");
    _setHtml("structLigandTable", "");
    _setHtml("structGapsBox", "");
    _setHtml("structChainVisContainer", "");
    _setText("structProvenanceMeta", "");
    _setHtml("structAssumptionsList", "");
    if (structMeasureToggleBtn) {
      structMeasureToggleBtn.textContent = "Measure Distance";
      structMeasureToggleBtn.classList.remove("active");
    }
  }

  function clearDatabasesView() {
    ["dbNcbiInput", "dbUniprotInput", "dbRcsbInput", "univSearchInput"].forEach((id) => _setVal(id, ""));
    _setVal("univTargetSelect", "all");
    _setText("dbStatus", "");
    _setText("dbError", "");
    _setText("univSearchStatus", "");
    _setText("univSearchError", "");
    _setHtml("univResultsList", "");
    _setHtml("univProviderStatusList", "");
    _setText("univProviderStatusSummary", "Provider Status Breakdown");
    _hide("univResultsContainer");
  }

  function clearHistoryFilters() {
    _setVal("histSearchInput", "");
    _setVal("histProviderFilter", "");
    _setVal("histStatusFilter", "");
    loadFetchHistory();
  }

  function clearLibraryFiltersAndSelection() {
    libActiveType = "";
    libSelectedIds.clear();
    _setVal("libSearchInput", "");
    _setVal("libTagFilterInput", "");
    const selAll = document.getElementById("libSelectAllChk");
    if (selAll) selAll.checked = false;
    if (libTypeChips) {
      libTypeChips.querySelectorAll(".lib-type-chip").forEach((b) => {
        const active = (b.dataset.type || "") === "";
        b.classList.toggle("active", active);
        b.style.background = active ? "#0284c7" : "";
        b.style.color = active ? "#fff" : "";
        b.style.borderColor = active ? "#0284c7" : "";
      });
    }
    updateLibExportCount();
    loadDataLibrary();
  }

  const clearBindings = [
    ["clearAnalysisBtn", clearAnalysisView],
    ["clearCompareBtn", clearCompareView],
    ["clearCodonsBtn", clearCodonsView],
    ["clearRnaBtn", clearRnaView],
    ["clearMutationBtn", clearMutationView],
    ["clearProteinBtn", clearProteinView],
    ["clearStructureBtn", clearStructureView],
    ["clearDatabasesBtn", clearDatabasesView],
    ["histClearFiltersBtn", clearHistoryFilters],
    ["libClearFiltersBtn", clearLibraryFiltersAndSelection],
  ];
  clearBindings.forEach(([id, fn]) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", fn);
  });

  const libDeleteSelectedBtn = document.getElementById("libDeleteSelectedBtn");
  if (libDeleteSelectedBtn) {
    libDeleteSelectedBtn.addEventListener("click", async () => {
      if (!libSelectedIds.size) {
        alert("Select one or more datasets using row checkboxes first.");
        return;
      }
      if (!confirm(`Permanently delete ${libSelectedIds.size} selected dataset(s) from the Data Library?`)) return;
      for (const id of Array.from(libSelectedIds)) {
        try {
          await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(id)}`, { method: "DELETE" });
        } catch (_) {}
      }
      libSelectedIds.clear();
      const selAll = document.getElementById("libSelectAllChk");
      if (selAll) selAll.checked = false;
      updateLibExportCount();
      loadDataLibrary();
    });
  }

  const resetWorkspaceBtn = document.getElementById("resetWorkspaceBtn");
  if (resetWorkspaceBtn) {
    resetWorkspaceBtn.addEventListener("click", () => {
      if (!confirm("Reset the active workspace (clears Active Trace, in-memory Trace History, and active tab outputs/errors)?\n\nPersistent SQLite History and Data Library records will NOT be deleted.")) return;
      setActiveTrace([]);
      traceHistory = [];
      renderTraceHistoryDrawer();
      clearAnalysisView();
      clearCompareView();
      clearCodonsView();
      clearRnaView();
      clearMutationView();
      clearProteinView();
      clearStructureView();
      clearDatabasesView();
      showToast("Workspace reset (persistent SQLite History & Data Library preserved).", [], 4500);
    });
  }

  // =========================================================================
  // 8j. Universal Compare Controller (M-UNIVERSAL-COMPARE)
  // =========================================================================

  let ucEntityType = "dna";
  let ucLastResult = null;
  let ucLastRawA = "";
  let ucLastRawB = "";
  let ucLastFmtA = "pdb";
  let ucLastFmtB = "pdb";
  let ucViewerA = null;
  let ucViewerB = null;
  let ucLibItemsCache = [];

  const ucEntityPills = document.getElementById("ucEntityPills");
  const ucLoadSampleBtn = document.getElementById("ucLoadSampleBtn");
  const ucRefreshLibBtn = document.getElementById("ucRefreshLibBtn");
  const ucSampleNote = document.getElementById("ucSampleNote");
  const ucLibShowAllChk = document.getElementById("ucLibShowAllChk");
  const ucModeOptsSeq = document.getElementById("ucModeOptsSeq");
  const ucModeOptsRna = document.getElementById("ucModeOptsRna");
  const ucModeOptsProtein = document.getElementById("ucModeOptsProtein");
  const ucModeOptsStructure = document.getElementById("ucModeOptsStructure");
  const ucSeqModeSelect = document.getElementById("ucSeqModeSelect");
  const ucAllowTtoUChk = document.getElementById("ucAllowTtoUChk");
  const ucProteinPhInput = document.getElementById("ucProteinPhInput");
  const ucChainAInput = document.getElementById("ucChainAInput");
  const ucChainBInput = document.getElementById("ucChainBInput");
  const ucIdAInput = document.getElementById("ucIdAInput");
  const ucIdBInput = document.getElementById("ucIdBInput");
  const ucLibSelectA = document.getElementById("ucLibSelectA");
  const ucLibSelectB = document.getElementById("ucLibSelectB");
  const ucFileAInput = document.getElementById("ucFileAInput");
  const ucFileBInput = document.getElementById("ucFileBInput");
  const ucTextAInput = document.getElementById("ucTextAInput");
  const ucTextBInput = document.getElementById("ucTextBInput");
  const ucRunBtn = document.getElementById("ucRunBtn");
  const ucStatus = document.getElementById("ucStatus");
  const ucError = document.getElementById("ucError");
  const ucResultsCard = document.getElementById("ucResultsCard");
  const ucResultTitle = document.getElementById("ucResultTitle");
  const ucResultMeta = document.getElementById("ucResultMeta");
  const ucExportJsonBtn = document.getElementById("ucExportJsonBtn");
  const ucDeltaCards = document.getElementById("ucDeltaCards");
  const ucNotesBox = document.getElementById("ucNotesBox");
  const ucDual3dWrap = document.getElementById("ucDual3dWrap");
  const uc3dStyleSelect = document.getElementById("uc3dStyleSelect");
  const uc3dResetBtn = document.getElementById("uc3dResetBtn");
  const uc3dLabelA = document.getElementById("uc3dLabelA");
  const uc3dLabelB = document.getElementById("uc3dLabelB");
  const uc3dBoxA = document.getElementById("uc3dBoxA");
  const uc3dBoxB = document.getElementById("uc3dBoxB");
  const ucDiffTableWrap = document.getElementById("ucDiffTableWrap");
  const ucAlignmentWrap = document.getElementById("ucAlignmentWrap");
  const ucProvenanceBox = document.getElementById("ucProvenanceBox");

  function ucSyncModeUI() {
    if (ucEntityPills) {
      ucEntityPills.querySelectorAll(".uc-pill").forEach((btn) => {
        const active = btn.dataset.entity === ucEntityType;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-selected", active ? "true" : "false");
      });
    }
    if (ucModeOptsSeq) ucModeOptsSeq.style.display = ["dna", "rna", "protein"].includes(ucEntityType) ? "inline-flex" : "none";
    if (ucModeOptsRna) ucModeOptsRna.style.display = ucEntityType === "rna" ? "inline-flex" : "none";
    if (ucModeOptsProtein) ucModeOptsProtein.style.display = ucEntityType === "protein" ? "inline-flex" : "none";
    if (ucModeOptsStructure) ucModeOptsStructure.style.display = ucEntityType === "structure" ? "inline-flex" : "none";
    if (ucSeqModeSelect) {
      const posOpt = ucSeqModeSelect.querySelector('option[value="positional"]');
      if (posOpt) posOpt.disabled = ucEntityType === "protein";
      if (ucEntityType === "protein" && ucSeqModeSelect.value === "positional") ucSeqModeSelect.value = "global";
    }
    ucPopulateLibDropdowns();
  }

  function ucMatchesEntity(ds) {
    const dt = String(ds.data_type || "").toLowerCase();
    const fmt = String((ds.metadata && ds.metadata.format) || "").toLowerCase();
    if (ucEntityType === "dna") return ["dna", "rna"].includes(dt);
    if (ucEntityType === "rna") return ["rna", "dna"].includes(dt);
    if (ucEntityType === "protein") return dt === "protein";
    if (ucEntityType === "molecule") return dt === "chemical" || ["sdf", "mol", "mol2", "xyz"].includes(fmt);
    if (ucEntityType === "structure") return dt === "structure" || ["pdb", "mmcif"].includes(fmt);
    return true;
  }

  function ucPopulateLibDropdowns() {
    const showAll = ucLibShowAllChk && ucLibShowAllChk.checked;
    const filtered = showAll ? ucLibItemsCache : ucLibItemsCache.filter(ucMatchesEntity);
    [ucLibSelectA, ucLibSelectB].forEach((sel) => {
      if (!sel) return;
      const prev = sel.value;
      sel.innerHTML = `<option value="">-- Pick from Data Library (${filtered.length} compatible) --</option>`;
      filtered.forEach((ds) => {
        const opt = document.createElement("option");
        opt.value = ds.id;
        opt.textContent = `[${(ds.data_type || "other").toUpperCase()}] ${ds.label}`;
        sel.appendChild(opt);
      });
      if (prev && Array.from(sel.options).some((o) => o.value === prev)) sel.value = prev;
    });
  }

  async function ucRefreshLibrary() {
    try {
      const resp = await fetch(`${API_URL}/api/v1/library?limit=200&offset=0`);
      if (!resp.ok) return;
      const data = await safeParseJson(resp);
      ucLibItemsCache = Array.isArray(data.items) ? data.items : [];
      ucPopulateLibDropdowns();
    } catch (_) {}
  }
  window.__sutraRefreshUcLibrary = ucRefreshLibrary;

  function ucClear3dViewers() {
    if (ucViewerA) { try { ucViewerA.clear(); } catch (_) {} ucViewerA = null; }
    if (ucViewerB) { try { ucViewerB.clear(); } catch (_) {} ucViewerB = null; }
    if (uc3dBoxA) uc3dBoxA.innerHTML = `<div class="struct-viewer-fallback">3D viewer loads here.</div>`;
    if (uc3dBoxB) uc3dBoxB.innerHTML = `<div class="struct-viewer-fallback">3D viewer loads here.</div>`;
  }

  function ucClearAll() {
    ucLastResult = null;
    ucLastRawA = "";
    ucLastRawB = "";
    ucClear3dViewers();
    [ucIdAInput, ucIdBInput, ucFileAInput, ucFileBInput, ucTextAInput, ucTextBInput, ucChainAInput, ucChainBInput].forEach((el) => {
      if (el) el.value = "";
    });
    if (ucLibSelectA) ucLibSelectA.value = "";
    if (ucLibSelectB) ucLibSelectB.value = "";
    if (ucSampleNote) { ucSampleNote.style.display = "none"; ucSampleNote.textContent = ""; }
    if (ucStatus) ucStatus.textContent = "";
    if (ucError) ucError.textContent = "";
    if (ucResultsCard) ucResultsCard.style.display = "none";
    if (ucDeltaCards) ucDeltaCards.innerHTML = "";
    if (ucNotesBox) { ucNotesBox.style.display = "none"; ucNotesBox.innerHTML = ""; }
    if (ucDual3dWrap) ucDual3dWrap.style.display = "none";
    if (ucDiffTableWrap) ucDiffTableWrap.innerHTML = "";
    if (ucAlignmentWrap) { ucAlignmentWrap.style.display = "none"; ucAlignmentWrap.innerHTML = ""; }
    if (ucProvenanceBox) ucProvenanceBox.innerHTML = "";
  }
  window.__sutraClearUniversalCompare = ucClearAll;

  function ucDeltaCardHtml(label, value, sub = "") {
    return `<div class="uc-delta-card"><div class="label">${escHtml(label)}</div><div class="value">${escHtml(value)}</div>${sub ? `<div class="sub">${escHtml(sub)}</div>` : ""}</div>`;
  }

  function ucFmtSigned(val, unit = "") {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
    const n = Number(val);
    return `${n > 0 ? "+" : ""}${n}${unit}`;
  }

  async function ucRenderDual3D(rawA, fmtA, rawB, fmtB, labelA, labelB) {
    if (!ucDual3dWrap || !uc3dBoxA || !uc3dBoxB) return;
    ucDual3dWrap.style.display = "block";
    if (uc3dLabelA) uc3dLabelA.textContent = labelA || "Side A";
    if (uc3dLabelB) uc3dLabelB.textContent = labelB || "Side B";

    try {
      const $3Dmol = await load3DmolScript();
      const chosenStyle = (uc3dStyleSelect && uc3dStyleSelect.value) || "auto";
      const renderOne = (box, text, fmt) => {
        box.innerHTML = "";
        const viewer = $3Dmol.createViewer(box, { backgroundColor: "white" });
        const molFmt = fmt === "mmcif" ? "cif" : (["sdf", "mol", "mol2", "xyz"].includes(fmt) ? (fmt === "mol" ? "sdf" : fmt) : "pdb");
        viewer.addModel(text, molFmt);
        if (chosenStyle === "cartoon" || (chosenStyle === "auto" && ["pdb", "cif", "mmcif"].includes(molFmt))) {
          viewer.setStyle({}, { cartoon: { color: "spectrum" }, stick: { radius: 0.14 } });
          viewer.setStyle({ hetflag: true }, { stick: { radius: 0.22 }, sphere: { radius: 0.35 } });
        } else if (chosenStyle === "cylinder_tube") {
          viewer.setStyle({}, { cartoon: { color: "spectrum", tubes: true, arrows: true, thickness: 0.45 } });
          viewer.setStyle({ hetflag: true }, { stick: { radius: 0.22 }, sphere: { radius: 0.35 } });
        } else if (chosenStyle === "sphere") {
          viewer.setStyle({}, { sphere: { scale: 0.38 } });
        } else if (chosenStyle === "line") {
          viewer.setStyle({}, { line: {} });
        } else {
          viewer.setStyle({}, { stick: { radius: 0.18 }, sphere: { scale: 0.28 } });
        }
        viewer.zoomTo();
        viewer.render();
        return viewer;
      };
      ucViewerA = renderOne(uc3dBoxA, rawA, fmtA);
      ucViewerB = renderOne(uc3dBoxB, rawB, fmtB);
    } catch (err) {
      uc3dBoxA.innerHTML = `<div class="struct-viewer-fallback">3D viewer unavailable (${escHtml(err.message)}). Tabular comparison remains valid below.</div>`;
      uc3dBoxB.innerHTML = `<div class="struct-viewer-fallback">3D viewer unavailable (${escHtml(err.message)}). Tabular comparison remains valid below.</div>`;
    }
  }

  function ucRenderAlignmentText(aln) {
    if (!aln || !aln.aligned_a || !aln.aligned_b) return "";
    const a = String(aln.aligned_a);
    const b = String(aln.aligned_b);
    const mid = String(aln.midline || "");
    const width = 60;
    const blocks = [];
    for (let i = 0; i < a.length; i += width) {
      const ca = a.slice(i, i + width);
      const cm = mid.slice(i, i + width);
      const cb = b.slice(i, i + width);
      blocks.push(
        `<div style="margin-bottom:8px; font-size:12.5px; line-height:1.35;">` +
        `<div><span style="color:var(--text-muted); display:inline-block; width:46px;">A:${i + 1}</span><span>${escHtml(ca)}</span></div>` +
        `<div><span style="display:inline-block; width:46px;"></span><span style="color:var(--text-accent-sky);">${escHtml(cm)}</span></div>` +
        `<div><span style="color:var(--text-muted); display:inline-block; width:46px;">B:${i + 1}</span><span>${escHtml(cb)}</span></div>` +
        `</div>`
      );
    }
    return `<div class="mono" style="background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:8px; padding:10px; max-height:300px; overflow:auto;">${blocks.join("")}</div>`;
  }

  function ucRenderResult(data) {
    ucLastResult = data;
    if (!ucResultsCard) return;
    ucResultsCard.style.display = "block";
    const sd = data.summary_deltas || {};
    const idA = (data.inputs && data.inputs.a && data.inputs.a.id) || "A";
    const idB = (data.inputs && data.inputs.b && data.inputs.b.id) || "B";

    if (ucResultTitle) ucResultTitle.textContent = `${data.entity_type.toUpperCase()} Compare: ${idA} vs ${idB}`;
    if (ucResultMeta) ucResultMeta.textContent = `Method: ${data.method} • Schema v${data.schema_version} • Computed ${data.provenance ? data.provenance.computed_at_utc.slice(0, 19).replace("T", " ") : ""} UTC`;

    if (ucDual3dWrap) ucDual3dWrap.style.display = "none";
    if (ucNotesBox) { ucNotesBox.style.display = "none"; ucNotesBox.innerHTML = ""; }
    if (ucAlignmentWrap) { ucAlignmentWrap.style.display = "none"; ucAlignmentWrap.innerHTML = ""; }

    if (data.entity_type === "dna") {
      if (ucDeltaCards) {
        ucDeltaCards.innerHTML =
          ucDeltaCardHtml("Identity", `${sd.percent_identity}%`, `${data.shared.matches} matches`) +
          ucDeltaCardHtml("Length Δ", ucFmtSigned(sd.length_delta, " nt"), `${sd.length_a} vs ${sd.length_b} nt`) +
          ucDeltaCardHtml("GC% Δ", ucFmtSigned(sd.gc_percent_delta, "%"), `${sd.gc_percent_a}% vs ${sd.gc_percent_b}%`) +
          ucDeltaCardHtml("AT% Δ", ucFmtSigned(sd.at_percent_delta, "%"), `${sd.at_percent_a}% vs ${sd.at_percent_b}%`) +
          ucDeltaCardHtml("Tm (Wallace) Δ", ucFmtSigned(sd.tm_wallace_delta_c, " °C"), `${sd.tm_wallace_a_c} vs ${sd.tm_wallace_b_c} °C`) +
          ucDeltaCardHtml("Ambiguous Δ", ucFmtSigned(sd.ambiguous_delta), `${sd.ambiguous_a} vs ${sd.ambiguous_b}`);
      }
      if (ucDiffTableWrap) {
        ucDiffTableWrap.innerHTML = `<table><thead><tr><th>Metric</th><th>${escHtml(idA)}</th><th>${escHtml(idB)}</th><th>Delta (B − A)</th></tr></thead><tbody>` +
          `<tr><td>Length (nt)</td><td>${escHtml(sd.length_a)}</td><td>${escHtml(sd.length_b)}</td><td>${escHtml(ucFmtSigned(sd.length_delta))}</td></tr>` +
          `<tr><td>GC Content (%)</td><td>${escHtml(sd.gc_percent_a)}%</td><td>${escHtml(sd.gc_percent_b)}%</td><td>${escHtml(ucFmtSigned(sd.gc_percent_delta, "%"))}</td></tr>` +
          `<tr><td>AT Content (%)</td><td>${escHtml(sd.at_percent_a)}%</td><td>${escHtml(sd.at_percent_b)}%</td><td>${escHtml(ucFmtSigned(sd.at_percent_delta, "%"))}</td></tr>` +
          `<tr><td>Wallace Tm (°C)</td><td>${escHtml(sd.tm_wallace_a_c)}</td><td>${escHtml(sd.tm_wallace_b_c)}</td><td>${escHtml(ucFmtSigned(sd.tm_wallace_delta_c))}</td></tr>` +
          `</tbody></table>`;
      }
      if (ucAlignmentWrap && data.alignment_or_mapping && data.alignment_or_mapping.aligned_a) {
        ucAlignmentWrap.style.display = "block";
        ucAlignmentWrap.innerHTML = `<h4 style="margin:0 0 6px; font-size:13px;">Pairwise Alignment</h4>` + ucRenderAlignmentText(data.alignment_or_mapping);
      }
    } else if (data.entity_type === "rna") {
      if (ucDeltaCards) {
        ucDeltaCards.innerHTML =
          ucDeltaCardHtml("Identity", `${sd.percent_identity}%`, `${data.shared.matches} matches`) +
          ucDeltaCardHtml("Length Δ", ucFmtSigned(sd.length_delta, " nt"), `${sd.length_a} vs ${sd.length_b} nt`) +
          ucDeltaCardHtml("GC% Δ", ucFmtSigned(sd.gc_percent_delta, "%"), `${sd.gc_percent_a}% vs ${sd.gc_percent_b}%`) +
          ucDeltaCardHtml("AU% Δ", ucFmtSigned(sd.au_percent_delta, "%"), `${sd.au_percent_a}% vs ${sd.au_percent_b}%`) +
          ucDeltaCardHtml("Ambiguous Δ", ucFmtSigned(sd.ambiguous_delta), `${sd.ambiguous_a} vs ${sd.ambiguous_b}`);
      }
      if (ucNotesBox && Array.isArray(sd.t_to_u_conversions) && sd.t_to_u_conversions.length) {
        ucNotesBox.style.display = "block";
        ucNotesBox.innerHTML = `<strong>DNA→RNA Conversion Logged:</strong> ${escHtml(sd.t_to_u_conversions.join(" "))}`;
      }
      if (ucDiffTableWrap) {
        ucDiffTableWrap.innerHTML = `<table><thead><tr><th>Metric</th><th>${escHtml(idA)}</th><th>${escHtml(idB)}</th><th>Delta (B − A)</th></tr></thead><tbody>` +
          `<tr><td>Length (nt)</td><td>${escHtml(sd.length_a)}</td><td>${escHtml(sd.length_b)}</td><td>${escHtml(ucFmtSigned(sd.length_delta))}</td></tr>` +
          `<tr><td>GC%</td><td>${escHtml(sd.gc_percent_a)}%</td><td>${escHtml(sd.gc_percent_b)}%</td><td>${escHtml(ucFmtSigned(sd.gc_percent_delta, "%"))}</td></tr>` +
          `<tr><td>AU%</td><td>${escHtml(sd.au_percent_a)}%</td><td>${escHtml(sd.au_percent_b)}%</td><td>${escHtml(ucFmtSigned(sd.au_percent_delta, "%"))}</td></tr>` +
          `</tbody></table>`;
      }
      if (ucAlignmentWrap && data.alignment_or_mapping && data.alignment_or_mapping.aligned_a) {
        ucAlignmentWrap.style.display = "block";
        ucAlignmentWrap.innerHTML = `<h4 style="margin:0 0 6px; font-size:13px;">Pairwise RNA Alignment</h4>` + ucRenderAlignmentText(data.alignment_or_mapping);
      }
    } else if (data.entity_type === "protein") {
      if (ucDeltaCards) {
        ucDeltaCards.innerHTML =
          ucDeltaCardHtml("Identity", `${sd.percent_identity}%`, `ungapped ${sd.percent_identity_ungapped}%`) +
          ucDeltaCardHtml("MW Δ", ucFmtSigned(sd.mw_kda_delta, " kDa"), `${sd.mw_da_a} vs ${sd.mw_da_b} Da`) +
          ucDeltaCardHtml("pI Δ", ucFmtSigned(sd.pi_delta), `${sd.pi_a} vs ${sd.pi_b}`) +
          ucDeltaCardHtml("Net Charge Δ", ucFmtSigned(sd.net_charge_ph_delta), `${sd.net_charge_ph_a} vs ${sd.net_charge_ph_b}`) +
          ucDeltaCardHtml("GRAVY Δ", ucFmtSigned(sd.gravy_delta), `${sd.gravy_a} vs ${sd.gravy_b}`) +
          ucDeltaCardHtml("Cys Δ", ucFmtSigned(sd.cys_count_delta), `${sd.cys_count_a} vs ${sd.cys_count_b}`);
      }
      const clsRows = ((data.differences && data.differences.class_deltas) || []).map((c) =>
        `<tr><td>${escHtml(c.side_chain_class)}</td><td>${escHtml(c.count_a)}</td><td>${escHtml(c.count_b)}</td><td>${escHtml(ucFmtSigned(c.delta))}</td></tr>`
      ).join("");
      const subRows = ((data.differences && data.differences.substitutions) || []).slice(0, 50).map((s) =>
        `<tr><td class="mono">${escHtml(s.pos_a)}→${escHtml(s.pos_b)}</td><td class="mono"><strong>${escHtml(s.from_aa)}→${escHtml(s.to_aa)}</strong></td><td>${escHtml(s.from_class)} → ${escHtml(s.to_class)} ${s.class_changed ? '<span class="uc-sub-changed">Class changed</span>' : ""}</td></tr>`
      ).join("");
      if (ucDiffTableWrap) {
        ucDiffTableWrap.innerHTML =
          `<h4 style="margin:0 0 6px; font-size:13px;">Amino Acid Class Deltas</h4>` +
          `<table><thead><tr><th>Class</th><th>${escHtml(idA)}</th><th>${escHtml(idB)}</th><th>Delta</th></tr></thead><tbody>${clsRows}</tbody></table>` +
          (subRows ? `<h4 style="margin:12px 0 6px; font-size:13px;">Substitutions (${escHtml(data.differences.total_substitutions)} total, ${escHtml(data.differences.class_changed_substitutions)} class-changing)</h4><table><thead><tr><th>Pos (A→B)</th><th>Change</th><th>Property Class</th></tr></thead><tbody>${subRows}</tbody></table>` : "");
      }
      if (ucAlignmentWrap && data.alignment_or_mapping && data.alignment_or_mapping.aligned_a) {
        ucAlignmentWrap.style.display = "block";
        ucAlignmentWrap.innerHTML = `<h4 style="margin:0 0 6px; font-size:13px;">Pairwise Protein Alignment</h4>` + ucRenderAlignmentText(data.alignment_or_mapping);
      }
    } else if (data.entity_type === "molecule") {
      if (ucDeltaCards) {
        ucDeltaCards.innerHTML =
          ucDeltaCardHtml("Formula A vs B", sd.formulas_equal ? "Match" : "Differ", `${sd.formula_a || "—"} vs ${sd.formula_b || "—"}`) +
          ucDeltaCardHtml("Atoms Δ", ucFmtSigned(sd.atom_count_delta), `${sd.atom_count_a ?? "—"} vs ${sd.atom_count_b ?? "—"}`) +
          ucDeltaCardHtml("Bonds Δ", ucFmtSigned(sd.bond_count_delta), `${sd.bond_count_a ?? "—"} vs ${sd.bond_count_b ?? "—"}`) +
          ucDeltaCardHtml("Approx MW Δ", ucFmtSigned(sd.approx_mw_delta, " g/mol"), `${sd.approx_mw_a ?? "—"} vs ${sd.approx_mw_b ?? "—"}`) +
          ucDeltaCardHtml("Tanimoto", "Not computed", "No fingerprint library");
      }
      if (ucNotesBox) {
        ucNotesBox.style.display = "block";
        ucNotesBox.innerHTML = `<strong>Honesty Note:</strong> ${escHtml(sd.tanimoto_note || "Fingerprint Tanimoto similarity is not computed.")}`;
      }
      const elRows = ((data.differences && data.differences.element_table) || []).map((e) =>
        `<tr><td class="mono"><strong>${escHtml(e.element)}</strong></td><td>${escHtml(e.count_a)}</td><td>${escHtml(e.count_b)}</td><td>${escHtml(ucFmtSigned(e.delta))}</td></tr>`
      ).join("");
      const spanA = sd.span_xyz_a ? sd.span_xyz_a.join(" × ") + " Å" : "—";
      const spanB = sd.span_xyz_b ? sd.span_xyz_b.join(" × ") + " Å" : "—";
      if (ucDiffTableWrap) {
        ucDiffTableWrap.innerHTML =
          `<div style="font-size:12px; color:var(--text-muted); margin-bottom:6px;">Bounding-box span: <strong>${escHtml(spanA)}</strong> vs <strong>${escHtml(spanB)}</strong></div>` +
          `<table><thead><tr><th>Element</th><th>${escHtml(idA)}</th><th>${escHtml(idB)}</th><th>Delta (B − A)</th></tr></thead><tbody>${elRows}</tbody></table>`;
      }
      const mapA = data.alignment_or_mapping && data.alignment_or_mapping.a;
      const mapB = data.alignment_or_mapping && data.alignment_or_mapping.b;
      if (mapA && mapB && mapA.has_coordinates && mapB.has_coordinates && ucLastRawA && ucLastRawB) {
        ucRenderDual3D(ucLastRawA, mapA.format, ucLastRawB, mapB.format, idA, idB);
      }
    } else if (data.entity_type === "structure") {
      const rmsdTxt = sd.ca_rmsd_angstrom !== null && sd.ca_rmsd_angstrom !== undefined
        ? `${sd.ca_rmsd_angstrom} Å`
        : "Unavailable";
      const rmsdSub = sd.superposed_atom_count
        ? `${sd.superposed_atom_count} ${sd.superposed_atom_type} pairs`
        : (sd.rmsd_note || "");
      if (ucDeltaCards) {
        ucDeltaCards.innerHTML =
          ucDeltaCardHtml(`${sd.superposed_atom_type || "CA"} RMSD`, rmsdTxt, rmsdSub) +
          ucDeltaCardHtml("Chain Identity", sd.chain_sequence_identity != null ? `${sd.chain_sequence_identity}%` : "—", `Chain ${data.parameters.chain_a || "—"} vs ${data.parameters.chain_b || "—"}`) +
          ucDeltaCardHtml("Resolution Δ", sd.resolution_delta_angstrom != null ? ucFmtSigned(sd.resolution_delta_angstrom, " Å") : "—", `${sd.resolution_a_angstrom ?? "—"} vs ${sd.resolution_b_angstrom ?? "—"} Å`) +
          ucDeltaCardHtml("Residues Δ", ucFmtSigned(sd.total_residues_delta), `${sd.total_residues_a} vs ${sd.total_residues_b}`) +
          ucDeltaCardHtml("Disulfides Δ", ucFmtSigned(sd.disulfide_count_delta), `${sd.disulfide_count_a} vs ${sd.disulfide_count_b}`) +
          ucDeltaCardHtml("Waters Δ", ucFmtSigned(sd.water_count_delta), `${sd.water_count_a} vs ${sd.water_count_b}`);
      }
      if (ucNotesBox) {
        ucNotesBox.style.display = "block";
        ucNotesBox.innerHTML = `<strong>RMSD Note:</strong> ${escHtml(sd.rmsd_note || "—")}`;
      }
      const shLigs = ((data.shared && data.shared.ligands_and_ions) || []).join(", ") || "None";
      const unA = ((data.differences && data.differences.unique_ligands_a) || []).join(", ") || "None";
      const unB = ((data.differences && data.differences.unique_ligands_b) || []).join(", ") || "None";
      if (ucDiffTableWrap) {
        ucDiffTableWrap.innerHTML =
          `<table><thead><tr><th>Property</th><th>${escHtml(idA)}</th><th>${escHtml(idB)}</th><th>Delta</th></tr></thead><tbody>` +
          `<tr><td>Method</td><td>${escHtml(sd.method_a)}</td><td>${escHtml(sd.method_b)}</td><td>—</td></tr>` +
          `<tr><td>Chains</td><td>${escHtml(sd.chain_count_a)} (${escHtml((sd.chain_types_a || []).join(", "))})</td><td>${escHtml(sd.chain_count_b)} (${escHtml((sd.chain_types_b || []).join(", "))})</td><td>${escHtml(ucFmtSigned(sd.chain_count_delta))}</td></tr>` +
          `<tr><td>Total Atoms</td><td>${escHtml(sd.total_atoms_a)}</td><td>${escHtml(sd.total_atoms_b)}</td><td>${escHtml(ucFmtSigned(sd.total_atoms_delta))}</td></tr>` +
          `<tr><td>Disulfide Bonds</td><td>${escHtml(sd.disulfide_count_a)}</td><td>${escHtml(sd.disulfide_count_b)}</td><td>${escHtml(ucFmtSigned(sd.disulfide_count_delta))}</td></tr>` +
          `<tr><td>Numbering Gaps</td><td>${escHtml(sd.gap_count_a)}</td><td>${escHtml(sd.gap_count_b)}</td><td>${escHtml(ucFmtSigned(sd.gap_count_delta))}</td></tr>` +
          `<tr><td>Shared Ligands/Ions</td><td colspan="3">${escHtml(shLigs)}</td></tr>` +
          `<tr><td>Unique to ${escHtml(idA)}</td><td colspan="3">${escHtml(unA)}</td></tr>` +
          `<tr><td>Unique to ${escHtml(idB)}</td><td colspan="3">${escHtml(unB)}</td></tr>` +
          `</tbody></table>`;
      }
      if (ucAlignmentWrap && data.alignment_or_mapping && data.alignment_or_mapping.aligned_a) {
        ucAlignmentWrap.style.display = "block";
        ucAlignmentWrap.innerHTML = `<h4 style="margin:0 0 6px; font-size:13px;">Chain Sequence Alignment</h4>` + ucRenderAlignmentText(data.alignment_or_mapping);
      }
      if (ucLastRawA && ucLastRawB) {
        ucRenderDual3D(ucLastRawA, sd.format_a || "pdb", ucLastRawB, sd.format_b || "pdb", idA, idB);
      }
    }

    if (ucProvenanceBox) {
      const assumHtml = (data.assumptions || []).map((a) => `<li>${escHtml(a)}</li>`).join("");
      ucProvenanceBox.innerHTML =
        `<div class="mono" style="font-size:12.5px; margin-bottom:6px;">` +
        `Side A SHA-256: ${escHtml((data.inputs && data.inputs.a && data.inputs.a.sha256) || "—")}<br>` +
        `Side B SHA-256: ${escHtml((data.inputs && data.inputs.b && data.inputs.b.sha256) || "—")}` +
        `</div>` +
        `<strong>Assumptions:</strong><ul style="margin:4px 0 8px; padding-left:18px;">${assumHtml}</ul>` +
        `<strong>Limitations:</strong> ${escHtml(data.limitations || "—")}`;
    }
  }

  async function ucLoadSamplePair() {
    if (ucError) ucError.textContent = "";
    if (ucStatus) ucStatus.textContent = "Loading sample pair...";
    try {
      const resp = await fetch(`${API_URL}/api/v1/compare/samples/${encodeURIComponent(ucEntityType)}`);
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (ucError) ucError.textContent = data.detail || "Could not load sample pair.";
        if (ucStatus) ucStatus.textContent = "";
        return;
      }
      if (ucTextAInput) ucTextAInput.value = (data.a && data.a.content) || "";
      if (ucTextBInput) ucTextBInput.value = (data.b && data.b.content) || "";
      if (ucIdAInput) ucIdAInput.value = (data.a && data.a.id) || "A";
      if (ucIdBInput) ucIdBInput.value = (data.b && data.b.id) || "B";
      if (ucLibSelectA) ucLibSelectA.value = "";
      if (ucLibSelectB) ucLibSelectB.value = "";
      if (ucFileAInput) ucFileAInput.value = "";
      if (ucFileBInput) ucFileBInput.value = "";
      if (ucSampleNote) {
        ucSampleNote.style.display = "block";
        ucSampleNote.innerHTML = `${data.is_synthetic_fixture ? "<strong>Synthetic Fixture:</strong> " : "<strong>Bundled Sample:</strong> "}${escHtml(data.note || "")}`;
      }
      if (ucStatus) ucStatus.textContent = "Sample pair loaded. Click Run Universal Compare.";
    } catch (err) {
      if (ucError) ucError.textContent = `Sample load failed: ${err.message}`;
      if (ucStatus) ucStatus.textContent = "";
    }
  }

  async function ucRunCompare() {
    if (ucError) ucError.textContent = "";
    if (ucStatus) ucStatus.textContent = "Comparing...";
    try {
      const fd = new FormData();
      fd.append("entity_type", ucEntityType);
      if (ucIdAInput && ucIdAInput.value.trim()) fd.append("id_a", ucIdAInput.value.trim());
      if (ucIdBInput && ucIdBInput.value.trim()) fd.append("id_b", ucIdBInput.value.trim());

      const fileA = ucFileAInput && ucFileAInput.files && ucFileAInput.files[0];
      const fileB = ucFileBInput && ucFileBInput.files && ucFileBInput.files[0];
      const libA = ucLibSelectA && ucLibSelectA.value;
      const libB = ucLibSelectB && ucLibSelectB.value;
      const txtA = ucTextAInput ? ucTextAInput.value : "";
      const txtB = ucTextBInput ? ucTextBInput.value : "";

      ucLastRawA = txtA;
      ucLastRawB = txtB;
      if (fileA) {
        fd.append("file_a", fileA);
        ucLastRawA = await fileA.text();
      } else if (libA) {
        fd.append("library_id_a", libA);
        const r = await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(libA)}`);
        if (r.ok) ucLastRawA = (await safeParseJson(r)).content_text || "";
      } else if (txtA.trim()) {
        fd.append("input_a", txtA);
      }

      if (fileB) {
        fd.append("file_b", fileB);
        ucLastRawB = await fileB.text();
      } else if (libB) {
        fd.append("library_id_b", libB);
        const r = await fetch(`${API_URL}/api/v1/library/${encodeURIComponent(libB)}`);
        if (r.ok) ucLastRawB = (await safeParseJson(r)).content_text || "";
      } else if (txtB.trim()) {
        fd.append("input_b", txtB);
      }

      if (ucSeqModeSelect) fd.append("mode", ucSeqModeSelect.value);
      if (ucAllowTtoUChk) fd.append("allow_dna_to_rna", ucAllowTtoUChk.checked ? "true" : "false");
      if (ucProteinPhInput && ucEntityType === "protein") fd.append("ph", ucProteinPhInput.value || "7.4");
      if (ucChainAInput && ucChainAInput.value.trim()) fd.append("chain_a", ucChainAInput.value.trim());
      if (ucChainBInput && ucChainBInput.value.trim()) fd.append("chain_b", ucChainBInput.value.trim());

      const resp = await fetch(`${API_URL}/api/v1/compare/universal`, { method: "POST", body: fd });
      const data = await safeParseJson(resp);
      if (!resp.ok) {
        if (ucError) ucError.textContent = data.detail || `Comparison failed (${resp.status}).`;
        if (ucStatus) ucStatus.textContent = "";
        return;
      }
      if (ucStatus) ucStatus.textContent = "Comparison complete.";
      ucRenderResult(data);
    } catch (err) {
      if (ucError) ucError.textContent = `Comparison error: ${err.message}`;
      if (ucStatus) ucStatus.textContent = "";
    }
  }

  if (ucEntityPills) {
    ucEntityPills.querySelectorAll(".uc-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        ucEntityType = btn.dataset.entity || "dna";
        ucSyncModeUI();
        if (ucSampleNote) { ucSampleNote.style.display = "none"; ucSampleNote.textContent = ""; }
        if (ucError) ucError.textContent = "";
      });
    });
  }
  if (ucLibShowAllChk) ucLibShowAllChk.addEventListener("change", ucPopulateLibDropdowns);
  if (ucRefreshLibBtn) ucRefreshLibBtn.addEventListener("click", ucRefreshLibrary);
  if (ucLoadSampleBtn) ucLoadSampleBtn.addEventListener("click", ucLoadSamplePair);
  if (ucRunBtn) ucRunBtn.addEventListener("click", ucRunCompare);
  if (uc3dStyleSelect) {
    uc3dStyleSelect.addEventListener("change", () => {
      if (ucLastResult && ["molecule", "structure"].includes(ucLastResult.entity_type) && ucLastRawA && ucLastRawB) {
        const sd = ucLastResult.summary_deltas || {};
        ucRenderDual3D(ucLastRawA, sd.format_a || "pdb", ucLastRawB, sd.format_b || "pdb", ucLastResult.inputs.a.id, ucLastResult.inputs.b.id);
      }
    });
  }
  if (uc3dResetBtn) {
    uc3dResetBtn.addEventListener("click", () => {
      if (ucViewerA) { ucViewerA.zoomTo(); ucViewerA.render(); }
      if (ucViewerB) { ucViewerB.zoomTo(); ucViewerB.render(); }
    });
  }
  if (ucExportJsonBtn) {
    ucExportJsonBtn.addEventListener("click", () => {
      if (!ucLastResult) return;
      const a = (ucLastResult.inputs && ucLastResult.inputs.a && ucLastResult.inputs.a.id) || "A";
      const b = (ucLastResult.inputs && ucLastResult.inputs.b && ucLastResult.inputs.b.id) || "B";
      const safe = `sutra_compare_${ucLastResult.entity_type}_${a}_vs_${b}.json`.replace(/[^a-zA-Z0-9._-]/g, "_");
      downloadBlob(new Blob([JSON.stringify(ucLastResult, null, 2)], { type: "application/json" }), safe);
    });
  }
  ucSyncModeUI();

  // =========================================================================
  // 8k. Learning / Research Mode & Workflow Quick Strip (M-UX-LEARN-POLISH-V12)
  // =========================================================================

  const MODE_STORAGE_KEY = "sutra_ui_mode";
  const modeLearningBtn = document.getElementById("modeLearningBtn");
  const modeResearchBtn = document.getElementById("modeResearchBtn");

  function applyUiMode(mode) {
    const chosen = mode === "research" ? "research" : "learning";
    document.body.classList.toggle("research-mode", chosen === "research");
    if (modeLearningBtn) modeLearningBtn.classList.toggle("active", chosen === "learning");
    if (modeResearchBtn) modeResearchBtn.classList.toggle("active", chosen === "research");
    try {
      window.localStorage.setItem(MODE_STORAGE_KEY, chosen);
    } catch (_) {}
  }

  let initialMode = "learning";
  try {
    const saved = window.localStorage.getItem(MODE_STORAGE_KEY);
    if (saved === "research" || saved === "learning") initialMode = saved;
  } catch (_) {}
  applyUiMode(initialMode);

  if (modeLearningBtn) modeLearningBtn.addEventListener("click", () => applyUiMode("learning"));
  if (modeResearchBtn) modeResearchBtn.addEventListener("click", () => applyUiMode("research"));

  document.querySelectorAll("[data-quick-nav]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-quick-nav");
      if (target) switchView(target);
    });
  });
  document.querySelectorAll("[data-quick-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const action = btn.getAttribute("data-quick-action");
      if (action === "uc-sample" && ucLoadSampleBtn) ucLoadSampleBtn.click();
      else if (action === "struct-sample" && structLoadSampleBtn) structLoadSampleBtn.click();
    });
  });

  // =========================================================================
  // 8b. DNA Damage & Repair Lab (v0.14.0 M-DAMAGE-REPAIR)
  // =========================================================================

  const INSULIN_CDS_STARTER =
    "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGACCTGCAGGTGGGGCAGGTGGAGCTGGGCGGGGGCCCTGGTGCAGGCAGCCTGCAGCCCTTGGCCCTGGAGGGGTCCCTGCAGAAGCGTGGCATTGTGGAACAATGCTGTACCAGCATCTGCTCCCTCTACCAGCTGGAGAACTACTGCAACTAG";

  const REPAIR_PATHWAYS_UI = [
    { id: "BER", title: "BER", sub: "Base Excision (oxidation, deamination, alkylation, SSB)" },
    { id: "NER", title: "NER", sub: "Nucleotide Excision (UV dimers, crosslinks)" },
    { id: "MMR", title: "MMR", sub: "Mismatch Repair (replication errors, indels)" },
    { id: "HR", title: "HR", sub: "Homologous Recombination (DSB, high-fidelity)" },
    { id: "NHEJ", title: "NHEJ", sub: "Non-Homologous End Joining (DSB, error-prone)" },
  ];

  let dmgLastResult = null;
  let dmgSelectedPathway = "NER";
  let dmgAnimSteps = [];
  let dmgAnimIdx = 0;
  let dmgAnimTimer = null;

  function dmgReducedMotion() {
    try {
      return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch (e) {
      return false;
    }
  }

  function dmgStopAnim() {
    if (dmgAnimTimer) {
      clearInterval(dmgAnimTimer);
      dmgAnimTimer = null;
    }
    const playBtn = document.getElementById("dmgAnimPlayBtn");
    if (playBtn) playBtn.textContent = "Play";
  }

  function dmgBuildStepSvg(pathway, stepIdx, status) {
    const colorMap = {
      restored: "#16a34a",
      error_introduced: "#d97706",
      unresolved: "#dc2626",
      completed: "#2563eb",
      warning: "#d97706",
      skipped: "#94a3b8",
    };
    const accent = colorMap[status] || "#2563eb";
    const isBreak = pathway === "HR" || pathway === "NHEJ";
    const topBreak = isBreak && stepIdx < 4;
    const gapColor = stepIdx === 0 ? "#dc2626" : stepIdx === 1 ? "#f59e0b" : stepIdx === 2 ? "#2563eb" : accent;
    const patchOpacity = stepIdx >= 2 ? "1" : "0.15";
    const nickLabel = stepIdx === 0 ? "Lesion Detected" : stepIdx === 1 ? "Excision / End Processing" : stepIdx === 2 ? "Template Synthesis" : stepIdx === 3 ? "Ligase Sealing" : ("Outcome: " + String(status || "").replace(/_/g, " ").toUpperCase());

    return `
      <svg viewBox="0 0 560 120" width="100%" style="max-width:560px; height:auto; background:var(--studio-surface); border:1px solid var(--studio-border); border-radius:6px;" role="img" aria-label="Conceptual ${escHtml(pathway)} repair step">
        <text x="16" y="22" font-size="12" font-weight="700" fill="#1e293b">${escHtml(pathway)} — Step ${stepIdx + 1}: ${escHtml(nickLabel)}</text>
        <line x1="20" y1="52" x2="${topBreak ? 245 : 540}" y2="52" stroke="#334155" stroke-width="5" stroke-linecap="round"/>
        ${topBreak ? `<line x1="315" y1="52" x2="540" y2="52" stroke="#334155" stroke-width="5" stroke-linecap="round"/>` : ""}
        <line x1="20" y1="84" x2="${topBreak ? 245 : 540}" y2="84" stroke="#64748b" stroke-width="5" stroke-linecap="round"/>
        ${topBreak ? `<line x1="315" y1="84" x2="540" y2="84" stroke="#64748b" stroke-width="5" stroke-linecap="round"/>` : ""}
        ${[60, 110, 160, 210, 350, 400, 450, 500].map((x) => `<line x1="${x}" y1="55" x2="${x}" y2="81" stroke="#cbd5e1" stroke-width="2"/>`).join("")}
        ${stepIdx === 0 ? `<circle cx="280" cy="52" r="11" fill="#fee2e2" stroke="#dc2626" stroke-width="2.5"/><text x="280" y="56" font-size="11" text-anchor="middle" fill="#991b1b" font-weight="700">!</text>` : ""}
        ${stepIdx === 1 ? `<rect x="245" y="42" width="70" height="20" rx="4" fill="#fef3c7" stroke="#d97706" stroke-dasharray="4,2" stroke-width="2"/><text x="280" y="56" font-size="10" text-anchor="middle" fill="#92400e">Excise</text>` : ""}
        ${stepIdx >= 2 ? `<rect x="246" y="46" width="68" height="12" rx="3" fill="${gapColor}" opacity="${patchOpacity}"/>` : ""}
        ${stepIdx === 4 && status === "error_introduced" ? `<text x="280" y="108" font-size="11" text-anchor="middle" fill="#b45309" font-weight="700">Small indel scar introduced (NHEJ error-prone concept)</text>` : ""}
        ${stepIdx === 4 && status === "restored" ? `<text x="280" y="108" font-size="11" text-anchor="middle" fill="#15803d" font-weight="700">Original sequence conceptually restored</text>` : ""}
        ${stepIdx === 4 && status === "unresolved" ? `<text x="280" y="108" font-size="11" text-anchor="middle" fill="#b91c1c" font-weight="700">Lesion left unresolved (pathway mismatch)</text>` : ""}
      </svg>`;
  }

  function dmgRenderAnimFrame() {
    const stage = document.getElementById("dmgAnimStage");
    const cap = document.getElementById("dmgAnimCaption");
    const dots = document.getElementById("dmgAnimDots");
    if (!stage || !cap || !dots) return;
    if (!dmgAnimSteps.length) {
      stage.innerHTML = `<div style="padding:18px; color:var(--text-muted); font-size:12px;">Simulate damage and apply a repair pathway to animate its conceptual steps.</div>`;
      cap.textContent = "";
      dots.innerHTML = "";
      return;
    }
    const clamped = Math.max(0, Math.min(dmgAnimIdx, dmgAnimSteps.length - 1));
    dmgAnimIdx = clamped;
    const step = dmgAnimSteps[clamped];
    stage.innerHTML = dmgBuildStepSvg(dmgSelectedPathway, clamped, step.status);
    cap.innerHTML = `<strong>${escHtml(step.stage)}:</strong> ${escHtml(step.detail)}`;
    dots.innerHTML = dmgAnimSteps.map((_, i) => `<button type="button" class="svg-step-dot ${i === clamped ? "active" : ""}" data-dmg-step="${i}" aria-label="Step ${i + 1}"></button>`).join("");
    dots.querySelectorAll("[data-dmg-step]").forEach((btn) => {
      btn.addEventListener("click", () => {
        dmgStopAnim();
        dmgAnimIdx = Number(btn.getAttribute("data-dmg-step")) || 0;
        dmgRenderAnimFrame();
      });
    });
  }

  function dmgRenderRepairCards(recommended) {
    const container = document.getElementById("dmgRepairCards");
    if (!container) return;
    container.innerHTML = REPAIR_PATHWAYS_UI.map((pw) => {
      const isRec = recommended === pw.id;
      const isAct = dmgSelectedPathway === pw.id;
      return `<button type="button" class="damage-pw-card ${isAct ? "active" : ""}" data-dmg-pw="${escHtml(pw.id)}">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong style="font-size:13px; color:var(--text-primary);">${escHtml(pw.title)}</strong>
          ${isRec ? `<span class="prov-badge prov-computed" style="font-size:12px;">RECOMMENDED</span>` : ""}
        </div>
        <div style="font-size:12.5px; color:var(--text-muted); margin-top:4px;">${escHtml(pw.sub)}</div>
      </button>`;
    }).join("");
    container.querySelectorAll("[data-dmg-pw]").forEach((card) => {
      card.addEventListener("click", () => {
        dmgSelectedPathway = card.getAttribute("data-dmg-pw") || "BER";
        dmgRenderRepairCards(recommended);
      });
    });
  }

  function dmgRenderConsequence(beforeCons, afterCons, repairObj, contextNote) {
    const diffEl = document.getElementById("dmgDiffCards");
    const consEl = document.getElementById("dmgConsequenceBox");
    const ctxEl = document.getElementById("dmgContextBox");
    if (!diffEl || !consEl || !ctxEl) return;
    const shown = afterCons || beforeCons;
    const wtMrna = (shown.wt_mrna || "").slice(0, 90);
    const resMrna = (shown.result_mrna || "").slice(0, 90);
    const wtProt = (shown.wt_protein || "").slice(0, 60);
    const resProt = (shown.result_protein || "").slice(0, 60);

    diffEl.innerHTML = `
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:8px;">
        <div style="background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:6px; padding:8px 10px;">
          <div style="font-size:12.5px; font-weight:700; color:var(--text-muted);">mRNA (5'→3' preview)</div>
          <div class="mono" style="font-size:12.5px; word-break:break-all; margin-top:4px;"><strong>WT:</strong> ${escHtml(wtMrna)}${(shown.wt_mrna || "").length > 90 ? "…" : ""}</div>
          <div class="mono" style="font-size:12.5px; word-break:break-all; color:${shown.changed ? "#b91c1c" : "#15803d"};"><strong>Out:</strong> ${escHtml(resMrna)}${(shown.result_mrna || "").length > 90 ? "…" : ""}</div>
        </div>
        <div style="background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:6px; padding:8px 10px;">
          <div style="font-size:12.5px; font-weight:700; color:var(--text-muted);">Protein (preview)</div>
          <div class="mono" style="font-size:12.5px; word-break:break-all; margin-top:4px;"><strong>WT:</strong> ${escHtml(wtProt)}${(shown.wt_protein || "").length > 60 ? "…" : ""}</div>
          <div class="mono" style="font-size:12.5px; word-break:break-all; color:${shown.changed ? "#b91c1c" : "#15803d"};"><strong>Out:</strong> ${escHtml(resProt)}${(shown.result_protein || "").length > 60 ? "…" : ""}</div>
        </div>
      </div>`;

    const d = shown.amino_acid_delta && shown.amino_acid_delta.deltas;
    const deltaHtml = d
      ? `<div style="display:flex; flex-wrap:wrap; gap:8px; margin-top:6px; font-size:12.5px;">
          <span class="prov-badge prov-computed">ΔLen: ${escHtml(d.length)} aa</span>
          <span class="prov-badge prov-computed">ΔMW: ${escHtml(d.molecular_weight_da)} Da</span>
          <span class="prov-badge prov-computed">ΔpI: ${escHtml(d.isoelectric_point)}</span>
          <span class="prov-badge prov-computed">ΔCharge(7.4): ${escHtml(d.net_charge_ph74)}</span>
          <span class="prov-badge prov-computed">ΔGRAVY: ${escHtml(d.gravy)}</span>
        </div>`
      : "";
    consEl.innerHTML = `<div style="font-size:12.5px;">
      <strong>Consequence (${repairObj ? "After " + escHtml(repairObj.pathway) : "Unrepaired"}):</strong>
      <span class="prov-badge ${shown.changed ? "prov-inferred" : "prov-parsed"}" style="margin-left:6px;">${escHtml(shown.consequence_label || shown.consequence_class)}</span>
      <div style="color:var(--text-secondary); margin-top:4px;">${escHtml(shown.consequence_summary || "")}</div>
      ${deltaHtml}
    </div>`;
    ctxEl.textContent = contextNote || "";
  }

  function dmgRenderSimulation(data) {
    dmgLastResult = data;
    const resultsArea = document.getElementById("dmgResultsArea");
    const track = document.getElementById("dmgLesionTrack");
    const tableDiv = document.getElementById("dmgLesionTable");
    const meta = document.getElementById("dmgMetaBadge");
    const exportBtn = document.getElementById("dmgExportJsonBtn");
    if (!resultsArea || !track || !tableDiv) return;

    resultsArea.style.display = "block";
    if (exportBtn) exportBtn.disabled = false;
    const d = data.damage;
    if (meta) {
      meta.innerHTML = `${escHtml(`Len: ${d.original_length} nt · Lesions: ${d.lesion_count} · Seed: ${d.parameters.seed} · SHA-256: ${(d.input_sha256 || "").slice(0, 12)}…`)} <button type="button" class="export-btn dmg-trace-btn" style="font-size:12px;padding:2px 7px;margin-left:6px;">Trace in SŪTRA</button>`;
      meta.querySelector(".dmg-trace-btn")?.addEventListener("click", () => {
        const q = (d.damage_info && (d.damage_info.typical_repair || d.damage_info.name)) || "DNA repair";
        if (typeof window.__sutraTraceInGraph === "function") window.__sutraTraceInGraph(q);
      });
    }

    // Visual lesion track along DNA
    const hitMap = new Map();
    (d.lesions || []).forEach((les) => {
      for (let p = les.position; p <= (les.end_position || les.position); p++) {
        hitMap.set(p, les);
      }
    });
    const seq = d.original_sequence || "";
    let trackHtml = "";
    for (let i = 0; i < seq.length; i++) {
      const pos = i + 1;
      const ch = escHtml(seq[i]);
      const les = hitMap.get(pos);
      if (les) {
        const cls = les.edit_kind === "break_marker" || les.edit_kind === "marker" ? "lesion-hit-break" : "lesion-hit";
        trackHtml += `<span class="${cls}" title="Pos ${pos}: ${escHtml(les.description)}">${ch}</span>`;
      } else {
        trackHtml += ch;
      }
      if (pos % 10 === 0 && pos < seq.length) trackHtml += " ";
    }
    track.innerHTML = trackHtml;

    if (!d.lesions || !d.lesions.length) {
      tableDiv.innerHTML = `<div style="font-size:12px; color:var(--text-muted);">No eligible motif sites found in this sequence for ${escHtml(d.damage_info.name)}.</div>`;
    } else {
      tableDiv.innerHTML = `<table style="width:100%; border-collapse:collapse; font-size:12px;">
        <thead><tr style="background:var(--studio-surface-muted);"><th>ID</th><th>Pos</th><th>Motif</th><th>Kind</th><th>Change</th><th>Description</th></tr></thead>
        <tbody>${d.lesions.map((l) => `<tr>
          <td><strong>${escHtml(l.lesion_id)}</strong></td>
          <td class="mono">${escHtml(l.position)}${l.end_position && l.end_position !== l.position ? "-" + escHtml(l.end_position) : ""}</td>
          <td class="mono">${escHtml(l.motif)}</td>
          <td>${escHtml(l.edit_kind)}</td>
          <td class="mono">${escHtml(l.ref_base)} &rarr; ${escHtml(l.alt_base || "∅")}</td>
          <td>${escHtml(l.description)}</td>
        </tr>`).join("")}</tbody>
      </table>`;
    }

    const recPw = (d.damage_info && d.damage_info.typical_repair) || "BER";
    dmgSelectedPathway = recPw;
    dmgRenderRepairCards(recPw);
    dmgRenderConsequence(data.unrepaired_consequence, data.repair ? data.final_consequence : null, data.repair, data.context_note);

    const outBadge = document.getElementById("dmgRepairOutcomeBadge");
    if (outBadge) outBadge.style.display = "none";
    dmgStopAnim();
    dmgAnimSteps = data.repair && Array.isArray(data.repair.timeline) ? data.repair.timeline : [];
    dmgAnimIdx = 0;
    dmgRenderAnimFrame();
  }

  function initDamageRepairLab() {
    const seqInput = document.getElementById("dmgSeqInput");
    const runBtn = document.getElementById("dmgRunBtn");
    const repairBtn = document.getElementById("dmgRunRepairBtn");
    const clearBtn = document.getElementById("clearDamageBtn");
    const loadInsBtn = document.getElementById("dmgLoadInsulinBtn");
    const loadHomoBtn = document.getElementById("dmgLoadHomopolymerBtn");
    const exportBtn = document.getElementById("dmgExportJsonBtn");
    const errEl = document.getElementById("dmgError");
    const statusEl = document.getElementById("dmgStatus");

    if (!runBtn || !seqInput) return;

    if (loadInsBtn) {
      loadInsBtn.addEventListener("click", () => {
        seqInput.value = INSULIN_CDS_STARTER;
        if (statusEl) statusEl.textContent = "Loaded Human INS coding sequence (333 nt).";
      });
    }
    if (loadHomoBtn) {
      loadHomoBtn.addEventListener("click", () => {
        seqInput.value = "ATGGCCAAAAAATTTTTTGGGGGGCCCCCCAAGCTAG";
        const tSel = document.getElementById("dmgTypeSelect");
        if (tSel) tSel.value = "replication_slippage_indel";
        if (statusEl) statusEl.textContent = "Loaded synthetic homopolymer motif for slippage test.";
      });
    }
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        dmgStopAnim();
        dmgLastResult = null;
        dmgAnimSteps = [];
        seqInput.value = "";
        const posEl = document.getElementById("dmgPositionsInput");
        if (posEl) posEl.value = "";
        if (errEl) { errEl.style.display = "none"; errEl.textContent = ""; }
        if (statusEl) statusEl.textContent = "";
        const resArea = document.getElementById("dmgResultsArea");
        if (resArea) resArea.style.display = "none";
        if (exportBtn) exportBtn.disabled = true;
      });
    }

    runBtn.addEventListener("click", async () => {
      if (errEl) { errEl.style.display = "none"; errEl.textContent = ""; }
      const rawSeq = seqInput.value.trim();
      if (!rawSeq) {
        if (errEl) { errEl.style.display = "block"; errEl.textContent = "Please enter a DNA sequence or load the starter insulin CDS."; }
        return;
      }
      const posRaw = (document.getElementById("dmgPositionsInput")?.value || "").trim();
      let positions = null;
      if (posRaw) {
        positions = posRaw.split(/[,\s]+/).filter(Boolean).map((x) => Number(x));
        if (positions.some((n) => !Number.isInteger(n) || n < 1)) {
          if (errEl) { errEl.style.display = "block"; errEl.textContent = "Positions must be comma-separated positive integers."; }
          return;
        }
      }
      const seedRaw = document.getElementById("dmgSeedInput")?.value;
      const body = {
        sequence: rawSeq,
        damage_type: document.getElementById("dmgTypeSelect")?.value || "uv_pyrimidine_dimer",
        intensity: document.getElementById("dmgIntensitySelect")?.value || "medium",
        seed: seedRaw === "" ? 42 : Number(seedRaw),
        genetic_code: Number(document.getElementById("dmgGeneticCode")?.value || 1),
        positions,
      };
      if (statusEl) statusEl.textContent = "Simulating…";
      try {
        const res = await fetch("/api/v1/damage/simulate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        dmgRenderSimulation(data);
        if (statusEl) statusEl.textContent = `Simulated ${data.damage.lesion_count} lesion(s).`;
      } catch (e) {
        if (errEl) { errEl.style.display = "block"; errEl.textContent = e.message || String(e); }
        if (statusEl) statusEl.textContent = "";
      }
    });

    if (repairBtn) {
      repairBtn.addEventListener("click", async () => {
        if (!dmgLastResult) return;
        if (errEl) { errEl.style.display = "none"; errEl.textContent = ""; }
        try {
          const res = await fetch("/api/v1/damage/repair", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              original_sequence: dmgLastResult.damage.original_sequence,
              damaged_sequence: dmgLastResult.damage.damaged_sequence,
              lesions: dmgLastResult.damage.lesions,
              pathway: dmgSelectedPathway,
              seed: dmgLastResult.damage.parameters.seed,
              genetic_code: dmgLastResult.genetic_code || 1,
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          dmgLastResult.repair = data.repair;
          dmgLastResult.final_consequence = data.after_consequence;
          dmgLastResult.final_sequence = data.repair.repaired_sequence;
          dmgLastResult.context_note = data.context_note;
          const outBadge = document.getElementById("dmgRepairOutcomeBadge");
          if (outBadge) {
            outBadge.style.display = "inline-block";
            outBadge.className = "prov-badge " + (data.repair.fidelity_status === "restored" ? "prov-parsed" : data.repair.fidelity_status === "error_introduced" ? "prov-inferred" : "prov-error");
            outBadge.textContent = `${data.repair.pathway}: ${data.repair.fidelity_status.replace(/_/g, " ").toUpperCase()}`;
          }
          dmgRenderConsequence(data.before_consequence, data.after_consequence, data.repair, data.context_note);
          dmgStopAnim();
          dmgAnimSteps = data.repair.timeline || [];
          dmgAnimIdx = 0;
          dmgRenderAnimFrame();
        } catch (e) {
          if (errEl) { errEl.style.display = "block"; errEl.textContent = e.message || String(e); }
        }
      });
    }

    document.getElementById("dmgAnimPrevBtn")?.addEventListener("click", () => {
      dmgStopAnim();
      dmgAnimIdx = Math.max(0, dmgAnimIdx - 1);
      dmgRenderAnimFrame();
    });
    document.getElementById("dmgAnimNextBtn")?.addEventListener("click", () => {
      dmgStopAnim();
      dmgAnimIdx = Math.min(Math.max(0, dmgAnimSteps.length - 1), dmgAnimIdx + 1);
      dmgRenderAnimFrame();
    });
    document.getElementById("dmgAnimResetBtn")?.addEventListener("click", () => {
      dmgStopAnim();
      dmgAnimIdx = 0;
      dmgRenderAnimFrame();
    });
    document.getElementById("dmgAnimPlayBtn")?.addEventListener("click", () => {
      if (!dmgAnimSteps.length) return;
      if (dmgAnimTimer) { dmgStopAnim(); return; }
      if (dmgReducedMotion()) {
        dmgAnimIdx = dmgAnimSteps.length - 1;
        dmgRenderAnimFrame();
        return;
      }
      const speed = Number(document.getElementById("dmgAnimSpeed")?.value || 1) || 1;
      const playBtn = document.getElementById("dmgAnimPlayBtn");
      if (playBtn) playBtn.textContent = "Pause";
      dmgAnimTimer = setInterval(() => {
        if (dmgAnimIdx >= dmgAnimSteps.length - 1) {
          dmgStopAnim();
          return;
        }
        dmgAnimIdx += 1;
        dmgRenderAnimFrame();
      }, Math.max(300, Math.round(1400 / speed)));
    });

    if (exportBtn) {
      exportBtn.addEventListener("click", () => {
        if (!dmgLastResult) return;
        const blob = new Blob([JSON.stringify(dmgLastResult, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "sutra_damage_repair_simulation.json";
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      });
    }

    document.getElementById("dmgSendMutationBtn")?.addEventListener("click", () => {
      if (!dmgLastResult) return;
      const wtEl = document.getElementById("mutWtInput");
      const mutEl = document.getElementById("mutMutInput");
      if (wtEl) wtEl.value = dmgLastResult.damage.original_sequence;
      if (mutEl) mutEl.value = dmgLastResult.final_sequence || dmgLastResult.damage.damaged_sequence;
      switchView("mutation");
    });
    document.getElementById("dmgSendProteinBtn")?.addEventListener("click", () => {
      if (!dmgLastResult) return;
      const protEl = document.getElementById("protSeqInput");
      const cons = dmgLastResult.final_consequence || dmgLastResult.unrepaired_consequence;
      if (protEl && cons) protEl.value = (cons.result_protein || "").replace(/\*/g, "");
      switchView("protein");
    });
    document.getElementById("dmgSendCompareBtn")?.addEventListener("click", () => {
      if (!dmgLastResult) return;
      const aEl = document.getElementById("ucTextAInput");
      const bEl = document.getElementById("ucTextBInput");
      if (aEl) aEl.value = dmgLastResult.damage.original_sequence;
      if (bEl) bEl.value = dmgLastResult.final_sequence || dmgLastResult.damage.damaged_sequence;
      switchView("compare");
    });
  }

  // =========================================================================
  // 8c. Replication Fork, Splicing & ncRNA Explorer (v0.15.0 M-DOGMASIM-NCRNA)
  // =========================================================================

  function initDogmaSimNcrna() {
    // Inner sub-tab switcher inside Central Dogma / RNA
    const subBtns = document.querySelectorAll("[data-rna-sub]");
    const subPanels = {
      transcription: document.getElementById("rnaSubTranscription"),
      replication: document.getElementById("rnaSubReplication"),
      splicing: document.getElementById("rnaSubSplicing"),
      ncrna: document.getElementById("rnaSubNcrna"),
    };
    subBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-rna-sub");
        subBtns.forEach((b) => b.classList.toggle("active", b === btn));
        Object.keys(subPanels).forEach((k) => {
          if (subPanels[k]) subPanels[k].style.display = k === key ? "block" : "none";
        });
        if (key === "ncrna") loadNcrnaCatalogOnce();
      });
    });

    // --- Replication Fork ---
    let replData = null;
    let replIdx = 0;
    let replTimer = null;
    const stopRepl = () => {
      if (replTimer) { clearInterval(replTimer); replTimer = null; }
      const pb = document.getElementById("replPlayBtn");
      if (pb) pb.textContent = "Play";
    };
    const renderReplFrame = () => {
      const stage = document.getElementById("replAnimStage");
      const cap = document.getElementById("replAnimCaption");
      if (!stage || !cap || !replData || !replData.timeline.length) return;
      replIdx = Math.max(0, Math.min(replIdx, replData.timeline.length - 1));
      const s = replData.timeline[replIdx];
      const openW = Math.min(440, 120 + replIdx * 80);
      stage.innerHTML = `<svg viewBox="0 0 560 130" width="100%" style="max-width:560px; background:var(--studio-surface); border:1px solid var(--studio-border); border-radius:6px;">
        <text x="16" y="20" font-size="12" font-weight="700" fill="#1e293b">Step ${s.step}/5: ${escHtml(s.stage)} (${escHtml(s.enzyme)})</text>
        <path d="M 20 45 L ${60 + openW * 0.4} 45 Q ${60 + openW * 0.7} 45 ${60 + openW} 65 L 540 65" stroke="#1e293b" stroke-width="4" fill="none"/>
        <path d="M 20 95 L ${60 + openW * 0.4} 95 Q ${60 + openW * 0.7} 95 ${60 + openW} 75 L 540 75" stroke="#475569" stroke-width="4" fill="none"/>
        ${replIdx >= 2 ? `<line x1="25" y1="53" x2="${60 + openW * 0.55}" y2="53" stroke="#2563eb" stroke-width="4" stroke-linecap="round"/>` : ""}
        ${replIdx >= 3 ? [0, 1, 2].map((k) => `<line x1="${30 + k * 75}" y1="87" x2="${85 + k * 75}" y2="87" stroke="#d97706" stroke-width="4" stroke-linecap="round"/>`).join("") : ""}
        <text x="24" y="118" font-size="10.5" fill="#2563eb">Leading (continuous 5'→3')</text>
        <text x="220" y="118" font-size="10.5" fill="#b45309">Lagging (Okazaki fragments: ${replData.okazaki_fragment_count})</text>
      </svg>`;
      cap.innerHTML = `<strong>${escHtml(s.stage)}:</strong> ${escHtml(s.detail)}`;
    };

    document.getElementById("replLoadSampleBtn")?.addEventListener("click", () => {
      const el = document.getElementById("replSeqInput");
      if (el) el.value = INSULIN_CDS_STARTER.slice(0, 120);
    });
    document.getElementById("clearReplBtn")?.addEventListener("click", () => {
      stopRepl(); replData = null;
      const el = document.getElementById("replSeqInput"); if (el) el.value = "";
      const res = document.getElementById("replResults"); if (res) res.style.display = "none";
      const err = document.getElementById("replError"); if (err) err.style.display = "none";
      const mmrBtn = document.getElementById("replSendMmrBtn"); if (mmrBtn) mmrBtn.disabled = true;
    });
    document.getElementById("replRunBtn")?.addEventListener("click", async () => {
      const err = document.getElementById("replError"); if (err) err.style.display = "none";
      try {
        const res = await fetch("/api/v1/dna/replicate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sequence: document.getElementById("replSeqInput")?.value || "",
            error_rate: Number(document.getElementById("replErrorRate")?.value || 0),
            okazaki_size: Number(document.getElementById("replOkazakiSize")?.value || 30),
            seed: Number(document.getElementById("replSeed")?.value || 42),
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        replData = data; replIdx = 0; stopRepl();
        const box = document.getElementById("replResults"); if (box) box.style.display = "block";
        renderReplFrame();
        const mmrBtn = document.getElementById("replSendMmrBtn"); if (mmrBtn) mmrBtn.disabled = data.error_count === 0;
        const sum = document.getElementById("replSummary");
        if (sum) {
          sum.innerHTML = `<div class="mono" style="background:var(--studio-surface-alt); padding:8px; border:1px solid var(--studio-border); border-radius:6px; word-break:break-all;">
            <div><strong>Top 5'→3':</strong> ${escHtml(data.parent_top_5to3.slice(0, 90))}${data.length_nt > 90 ? "…" : ""}</div>
            <div><strong>Lead 5'→3':</strong> ${escHtml(data.leading_daughter_5to3.slice(0, 90))}${data.length_nt > 90 ? "…" : ""}</div>
            <div><strong>Bot 3'→5':</strong> ${escHtml(data.parent_bottom_3to5.slice(0, 90))}${data.length_nt > 90 ? "…" : ""}</div>
            <div style="margin-top:4px;"><strong>Okazaki Fragments:</strong> ${data.okazaki_fragment_count} &middot; <strong>Replication Errors:</strong> ${data.error_count}</div>
          </div>`;
        }
      } catch (e) {
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    });
    document.getElementById("replPrevBtn")?.addEventListener("click", () => { stopRepl(); replIdx -= 1; renderReplFrame(); });
    document.getElementById("replNextBtn")?.addEventListener("click", () => { stopRepl(); replIdx += 1; renderReplFrame(); });
    document.getElementById("replResetBtn")?.addEventListener("click", () => { stopRepl(); replIdx = 0; renderReplFrame(); });
    document.getElementById("replPlayBtn")?.addEventListener("click", () => {
      if (!replData) return;
      if (replTimer) { stopRepl(); return; }
      const speed = Number(document.getElementById("replSpeed")?.value || 1) || 1;
      document.getElementById("replPlayBtn").textContent = "Pause";
      replTimer = setInterval(() => {
        if (replIdx >= replData.timeline.length - 1) { stopRepl(); return; }
        replIdx += 1; renderReplFrame();
      }, Math.max(300, Math.round(1300 / speed)));
    });
    document.getElementById("replSendMmrBtn")?.addEventListener("click", () => {
      if (!replData) return;
      const dmgIn = document.getElementById("dmgSeqInput");
      const dmgT = document.getElementById("dmgTypeSelect");
      if (dmgIn) dmgIn.value = replData.parent_top_5to3;
      if (dmgT) dmgT.value = "replication_mismatch";
      switchView("damage");
    });

    // --- Splicing & Isoforms ---
    let spliceData = null;
    document.getElementById("spliceLoadSampleBtn")?.addEventListener("click", () => {
      const seqEl = document.getElementById("spliceSeqInput");
      const exEl = document.getElementById("spliceExonsInput");
      const vpEl = document.getElementById("spliceVarPos");
      if (seqEl) seqEl.value = "ATGGCCCTGTGG" + "GTAAGTCCAAACTGGCCAG" + "GCCCCTGCTGGC" + "GTGAGTAAATCCCAG" + "GCTGCTGGCCCTTAG" + "AATAAA";
      if (exEl) exEl.value = "1-12,32-43,59-79";
      if (vpEl) vpEl.value = "13";
    });
    document.getElementById("clearSpliceBtn")?.addEventListener("click", () => {
      spliceData = null;
      ["spliceSeqInput", "spliceExonsInput", "spliceVarPos"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
      const res = document.getElementById("spliceResults"); if (res) res.style.display = "none";
      const err = document.getElementById("spliceError"); if (err) err.style.display = "none";
      document.getElementById("spliceSendCompareBtn").disabled = true;
      document.getElementById("spliceSendProteinBtn").disabled = true;
    });
    document.getElementById("spliceRunBtn")?.addEventListener("click", async () => {
      const err = document.getElementById("spliceError"); if (err) err.style.display = "none";
      try {
        const rawEx = (document.getElementById("spliceExonsInput")?.value || "").trim();
        let exons = null;
        if (rawEx) {
          exons = rawEx.split(",").map((part) => {
            const [s, e] = part.trim().split("-").map(Number);
            if (!Number.isInteger(s) || !Number.isInteger(e)) throw new Error("Exon ranges must look like 1-12,32-43,59-79");
            return [s, e];
          });
        }
        const vp = document.getElementById("spliceVarPos")?.value;
        const res = await fetch("/api/v1/rna/splice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sequence: document.getElementById("spliceSeqInput")?.value || "",
            exons,
            skip_exon_index: Number(document.getElementById("spliceSkipExon")?.value || 2),
            variant_position: vp ? Number(vp) : null,
            genetic_code: Number(document.getElementById("spliceGeneticCode")?.value || 1),
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        spliceData = data;
        document.getElementById("spliceSendCompareBtn").disabled = !data.isoform_b;
        document.getElementById("spliceSendProteinBtn").disabled = false;
        const box = document.getElementById("spliceResults");
        if (box) {
          box.style.display = "block";
          const exonSvg = data.exons.map((ex, i) => {
            const x = 16 + i * 165;
            return `<rect x="${x}" y="22" width="120" height="28" rx="5" fill="#2563eb"/><text x="${x + 60}" y="40" text-anchor="middle" fill="#fff" font-size="11" font-weight="700">${escHtml(ex.name)} (${ex.length}nt)</text>` +
              (i < data.introns.length ? `<line x1="${x + 120}" y1="36" x2="${x + 165}" y2="36" stroke="#d97706" stroke-width="2" stroke-dasharray="4,3"/><text x="${x + 142}" y="20" text-anchor="middle" fill="#92400e" font-size="9">${escHtml(data.introns[i].donor_dinucleotide)}..${escHtml(data.introns[i].acceptor_dinucleotide)}</text>` : "");
          }).join("");
          const isoBHtml = data.isoform_b ? `<div style="padding:8px; background:var(--studio-amber-soft); border:1px solid #fde68a; border-radius:6px;">
            <strong>${escHtml(data.isoform_b.label)}</strong>: ${data.isoform_b.mature_length_nt} nt &rarr; ${data.isoform_b.protein_length_aa} aa
            <div class="mono" style="font-size:12.5px; margin-top:3px;">${escHtml(data.isoform_b.protein)}</div>
          </div>` : "";
          const warnHtml = data.splice_variant_warning ? `<div style="margin-top:8px; padding:8px; background:var(--studio-rose-soft); border:1px solid #fecaca; border-radius:6px; font-size:12px; color:var(--text-accent-rose);"><strong>Splice-Site Warning:</strong> ${escHtml(data.splice_variant_warning)}</div>` : "";
          box.innerHTML = `<svg viewBox="0 0 ${Math.max(520, data.exons.length * 170)}" width="100%" style="max-width:680px; background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:6px;">${exonSvg}</svg>
            <div style="font-size:12.5px; color:var(--text-muted); margin:6px 0;">5' Cap: ${escHtml(data.five_prime_cap.annotation)} &middot; Poly-A signals: ${data.poly_a_signals.length ? data.poly_a_signals.map((p) => escHtml(p.motif + "@" + p.position_1based)).join(", ") : "none found"} &middot; Source: ${escHtml(data.exon_source)}</div>
            <div style="display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:8px;">
              <div style="padding:8px; background:var(--studio-sky-soft); border:1px solid #bfdbfe; border-radius:6px;">
                <strong>${escHtml(data.isoform_a.label)}</strong>: ${data.isoform_a.mature_length_nt} nt &rarr; ${data.isoform_a.protein_length_aa} aa
                <div class="mono" style="font-size:12.5px; margin-top:3px;">${escHtml(data.isoform_a.protein)}</div>
              </div>
              ${isoBHtml}
            </div>
            ${data.isoform_diff ? `<div style="margin-top:6px; font-size:12px;"><strong>Isoform Delta:</strong> ΔmRNA ${data.isoform_diff.mrna_length_delta_nt} nt &middot; ΔProtein ${data.isoform_diff.protein_length_delta_aa} aa &middot; ΔMW ${data.isoform_diff.mw_delta_da} Da</div>` : ""}
            ${warnHtml}`;
        }
      } catch (e) {
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    });
    document.getElementById("spliceSendCompareBtn")?.addEventListener("click", () => {
      if (!spliceData || !spliceData.isoform_b) return;
      const aEl = document.getElementById("ucTextAInput");
      const bEl = document.getElementById("ucTextBInput");
      if (aEl) aEl.value = spliceData.isoform_a.protein;
      if (bEl) bEl.value = spliceData.isoform_b.protein;
      switchView("compare");
    });
    document.getElementById("spliceSendProteinBtn")?.addEventListener("click", () => {
      if (!spliceData) return;
      const pEl = document.getElementById("protSeqInput");
      if (pEl) pEl.value = spliceData.isoform_a.protein;
      switchView("protein");
    });

    // --- ncRNA Explorer ---
    let ncrnaCatLoaded = false;
    async function loadNcrnaCatalogOnce() {
      if (ncrnaCatLoaded) return;
      const grid = document.getElementById("ncrnaCatalogGrid");
      if (!grid) return;
      try {
        const data = await fetchJsonCached("/api/v1/rna/ncrna/catalog");
        ncrnaCatLoaded = true;
        grid.innerHTML = (data.items || []).map((c) => `<div style="padding:10px; background:var(--studio-surface-alt); border:1px solid var(--studio-border-strong); border-radius:8px;">
          <strong style="font-size:12.5px; color:var(--text-primary);">${escHtml(c.name)}</strong>
          <div style="font-size:12.5px; color:var(--text-muted);">${escHtml(c.category)} &middot; ${escHtml(c.typical_length)}</div>
          <div style="font-size:12.5px; color:var(--text-secondary); margin-top:4px;">${escHtml(c.role)}</div>
        </div>`).join("");
      } catch (e) {
        grid.textContent = "Could not load ncRNA catalog.";
      }
    }
    document.getElementById("ncrnaLoadSampleBtn")?.addEventListener("click", () => {
      const sEl = document.getElementById("ncrnaSequenceInput");
      const aEl = document.getElementById("ncrnaAnticodon");
      if (sEl) sEl.value = "GGGGCCAAAUUUUGGCCCCGGGUAACCCUUGGGCGGUUAGCUCA";
      if (aEl) aEl.value = "CAU";
    });
    document.getElementById("clearNcrnaBtn")?.addEventListener("click", () => {
      const sEl = document.getElementById("ncrnaSequenceInput"); if (sEl) sEl.value = "";
      const aEl = document.getElementById("ncrnaAnticodon"); if (aEl) aEl.value = "";
      const res = document.getElementById("ncrnaResults"); if (res) res.style.display = "none";
      const err = document.getElementById("ncrnaError"); if (err) err.style.display = "none";
    });
    document.getElementById("ncrnaRunBtn")?.addEventListener("click", async () => {
      const err = document.getElementById("ncrnaError"); if (err) err.style.display = "none";
      try {
        const res = await fetch("/api/v1/rna/ncrna/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            sequence: document.getElementById("ncrnaSequenceInput")?.value || "",
            anticodon: document.getElementById("ncrnaAnticodon")?.value || null,
            min_stem: Number(document.getElementById("ncrnaMinStem")?.value || 4),
            genetic_code: Number(document.getElementById("ncrnaGeneticCode")?.value || 1),
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        const box = document.getElementById("ncrnaResults");
        if (box) {
          box.style.display = "block";
          const acHtml = data.trna_anticodon_lookup
            ? `<div style="margin-bottom:8px; padding:8px; background:var(--studio-emerald-soft); border:1px solid #a7f3d0; border-radius:6px; font-size:12px;">
                <strong>tRNA Anticodon Lookup (5'→3'):</strong> <code>${escHtml(data.trna_anticodon_lookup.anticodon_5to3)}</code> &harr; mRNA Codon <code>${escHtml(data.trna_anticodon_lookup.matched_mrna_codon_5to3)}</code> &rarr; <strong>${escHtml(data.trna_anticodon_lookup.amino_acid)}</strong> (${escHtml(data.trna_anticodon_lookup.genetic_code_label)})
              </div>` : "";
          const hpRows = (data.hairpin_candidates || []).slice(0, 8).map((h) => `<tr>
            <td class="mono">${h.start_1based}-${h.end_1based}</td>
            <td>${h.stem_length} bp (${h.wobble_gu_pairs} G-U)</td>
            <td>${h.loop_length} nt</td>
            <td class="mono">${escHtml(h.dot_bracket)}</td>
            <td class="mono">${escHtml(h.stem_left_5to3)} [${escHtml(h.loop_seq)}] ${escHtml(h.stem_right_5to3)}</td>
          </tr>`).join("");
          box.innerHTML = `${acHtml}
            <div style="font-size:12px; margin-bottom:8px;"><strong>Len:</strong> ${data.length_nt} nt &middot; <strong>GC%:</strong> ${data.gc_percent}% &middot; <strong>Candidates:</strong> ${data.hairpin_count} <span class="prov-badge prov-inferred" style="margin-left:6px;">NOT MFE FOLDING</span></div>
            ${hpRows ? `<div style="overflow-x:auto;"><table style="width:100%; border-collapse:collapse; font-size:12.5px;"><thead><tr style="background:var(--studio-surface-muted);"><th>Span</th><th>Stem</th><th>Loop</th><th>Dot-Bracket</th><th>Sequence</th></tr></thead><tbody>${hpRows}</tbody></table></div>` : `<div style="font-size:12px; color:var(--text-muted);">No hairpin candidates met minimum stem length.</div>`}`;
        }
      } catch (e) {
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    });
  }

  // =========================================================================
  // 8d. Cell & Organism Explorer (v0.16.0 M-CELL-ORGANISM)
  // =========================================================================

  function initCellOrganismExplorer() {
    document.querySelectorAll("[data-thread-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const dest = btn.getAttribute("data-thread-nav");
        if (dest) switchView(dest);
      });
    });

    const subBtns = document.querySelectorAll("[data-bio-sub]");
    const cellWs = document.getElementById("bioCellWorkspace");
    const orgWs = document.getElementById("bioOrganismsWorkspace");
    const svgWrap = document.getElementById("bioSvgWrap");
    const summaryEl = document.getElementById("bioCellSummary");
    const inspector = document.getElementById("bioOrganelleInspector");
    const pills = document.getElementById("bioOrganellePills");
    if (!svgWrap || !inspector) return;

    let currentCellData = null;
    let selectedOrgId = null;

    function renderInspector(org) {
      if (!org) {
        inspector.textContent = "Select an organelle on the map to inspect details.";
        return;
      }
      selectedOrgId = org.id;
      const launchBtns = (org.linked_modules || []).map((m) =>
        `<button type="button" class="export-btn" data-bio-launch="${escHtml(m)}" style="padding:4px 8px; font-size:12.5px;">Open ${escHtml(m)}</button>`
      ).join(" ");
      inspector.innerHTML = `<div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
          <strong style="font-size:15px; color:var(--text-primary);">${escHtml(org.name)}</strong>
          <span class="prov-badge prov-curated" style="font-size:12px;">CURATED</span>
        </div>
        <p style="margin:6px 0; color:var(--text-secondary);">${escHtml(org.role)}</p>
        <div style="font-size:12.5px; margin-bottom:4px;"><strong>Key processes:</strong> ${escHtml((org.processes || []).join(", "))}</div>
        <div style="font-size:12.5px; margin-bottom:4px;"><strong>Genetic code context:</strong> ${escHtml(org.genetic_code_note || "N/A")}</div>
        <div style="font-size:12.5px; margin-bottom:8px; color:var(--text-accent-amber); background:var(--studio-amber-soft); border:1px solid #fde68a; border-radius:4px; padding:6px 8px;"><strong>If disrupted:</strong> ${escHtml(org.disruption_note)}</div>
        <div style="display:flex; flex-wrap:wrap; gap:6px;">${launchBtns}</div>`;
      inspector.querySelectorAll("[data-bio-launch]").forEach((b) => {
        b.addEventListener("click", () => {
          const target = b.getAttribute("data-bio-launch");
          if (target === "rna" && org.genetic_code_table) {
            const gcSel = document.getElementById("rnaGeneticCodeSelect");
            if (gcSel) gcSel.value = String(org.genetic_code_table);
          }
          if (target) switchView(target);
        });
      });
    }

    function renderCellSvg(cell) {
      currentCellData = cell;
      if (summaryEl) {
        summaryEl.innerHTML = `<strong>${escHtml(cell.name)}</strong> — ${escHtml(cell.summary)} <br><span style="color:var(--text-muted);">Default code: <strong>${escHtml(cell.default_genetic_code_label)}</strong></span>`;
      }
      const shapes = (cell.organelles || []).map((o) => {
        const p = o.svg_pos || { cx: 280, cy: 150, rx: 30, ry: 20, color: "#e2e8f0" };
        const isSel = o.id === selectedOrgId;
        return `<g class="bio-org-node" data-org-id="${escHtml(o.id)}" style="cursor:pointer;">
          <ellipse cx="${p.cx}" cy="${p.cy}" rx="${p.rx}" ry="${p.ry}" fill="${escHtml(p.color)}" stroke="${isSel ? "#1d4ed8" : "#475569"}" stroke-width="${isSel ? 3 : 1.5}" fill-opacity="0.88"/>
          <text x="${p.cx}" y="${p.cy + 4}" text-anchor="middle" font-size="${p.rx > 120 ? 10 : 9.5}" font-weight="600" fill="#0f172a" pointer-events="none">${escHtml(p.rx > 120 ? "" : o.name.split(" ")[0])}</text>
        </g>`;
      }).join("");
      svgWrap.innerHTML = `<svg viewBox="0 0 560 300" width="100%" style="max-width:560px;" role="img" aria-label="${escHtml(cell.name)} interactive map">${shapes}</svg>`;
      svgWrap.querySelectorAll("[data-org-id]").forEach((g) => {
        g.addEventListener("click", () => {
          const oid = g.getAttribute("data-org-id");
          const org = (cell.organelles || []).find((x) => x.id === oid);
          selectedOrgId = oid;
          renderInspector(org);
          renderCellSvg(cell);
        });
      });
      if (pills) {
        pills.innerHTML = (cell.organelles || []).map((o) =>
          `<button type="button" class="sub-nav-btn ${o.id === selectedOrgId ? "active" : ""}" data-org-pill="${escHtml(o.id)}" style="font-size:12.5px; padding:3px 9px;">${escHtml(o.name)}</button>`
        ).join("");
        pills.querySelectorAll("[data-org-pill]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const oid = btn.getAttribute("data-org-pill");
            const org = (cell.organelles || []).find((x) => x.id === oid);
            selectedOrgId = oid;
            renderInspector(org);
            renderCellSvg(cell);
          });
        });
      }
    }

    async function loadCell(cellType) {
      if (cellWs) cellWs.style.display = "grid";
      if (orgWs) orgWs.style.display = "none";
      try {
        const cell = await fetchJsonCached(`/api/v1/biology/cells/${encodeURIComponent(cellType)}`);
        selectedOrgId = cell.organelles && cell.organelles[0] ? cell.organelles[0].id : null;
        renderCellSvg(cell);
        renderInspector(cell.organelles && cell.organelles[0]);
      } catch (e) {
        inspector.textContent = "Failed to load cell map: " + (e.message || e);
      }
    }

    async function loadOrganisms() {
      if (cellWs) cellWs.style.display = "none";
      if (!orgWs) return;
      orgWs.style.display = "block";
      try {
        const data = await fetchJsonCached("/api/v1/biology/organisms");
        orgWs.innerHTML = `<div class="damage-pathway-grid">${(data.items || []).map((o) => `
          <div style="padding:12px; background:var(--studio-surface-alt); border:1px solid var(--studio-border-strong); border-radius:8px;">
            <div style="font-weight:700; font-size:14px; color:var(--text-primary);"><em>${escHtml(o.scientific_name)}</em></div>
            <div style="font-size:12.5px; color:var(--text-muted);">${escHtml(o.common_name)} &middot; ${escHtml(o.taxonomy)}</div>
            <div style="font-size:12.5px; color:var(--text-secondary); margin:6px 0;">${escHtml(o.genome_note)}</div>
            <div style="font-size:12.5px; margin-bottom:6px;"><strong>Default Code:</strong> ${escHtml(o.genetic_code_label)}</div>
            <div style="display:flex; flex-wrap:wrap; gap:5px;">
              <button type="button" class="export-btn" data-org-cell="${escHtml(o.cell_type)}" style="padding:3px 7px; font-size:12.5px;">View ${escHtml(o.cell_type)} Cell</button>
              ${(o.sample_links || []).map((lk) => `<button type="button" class="export-btn" data-org-tab="${escHtml(lk.target_tab)}" style="padding:3px 7px; font-size:12.5px;">${escHtml(lk.label)}</button>`).join("")}
            </div>
          </div>`).join("")}</div>`;
        orgWs.querySelectorAll("[data-org-cell]").forEach((b) => {
          b.addEventListener("click", () => {
            const ct = b.getAttribute("data-org-cell");
            subBtns.forEach((sb) => sb.classList.toggle("active", sb.getAttribute("data-bio-sub") === ct));
            loadCell(ct);
          });
        });
        orgWs.querySelectorAll("[data-org-tab]").forEach((b) => {
          b.addEventListener("click", () => {
            const tab = b.getAttribute("data-org-tab");
            if (tab) switchView(tab);
          });
        });
      } catch (e) {
        orgWs.textContent = "Failed to load model organisms.";
      }
    }

    subBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-bio-sub");
        subBtns.forEach((b) => b.classList.toggle("active", b === btn));
        if (key === "organisms") loadOrganisms();
        else loadCell(key);
      });
    });

    document.getElementById("clearBiologyBtn")?.addEventListener("click", () => {
      subBtns.forEach((b) => b.classList.toggle("active", b.getAttribute("data-bio-sub") === "prokaryote"));
      loadCell("prokaryote");
    });

    let bioInitialLoaded = false;
    window.__sutraEnsureBiologyLoaded = () => {
      if (bioInitialLoaded) return;
      bioInitialLoaded = true;
      loadCell("prokaryote");
    };
  }

  // =========================================================================
  // 8e. Pathways, Knowledge Graph & Biological Story (v0.17.0 M-PATHWAYS-KG)
  // =========================================================================

  function initPathwaysKnowledgeGraph() {
    const subBtns = document.querySelectorAll("[data-kg-sub]");
    const panels = {
      pathways: document.getElementById("kgSubPathways"),
      graph: document.getElementById("kgSubGraph"),
      story: document.getElementById("kgSubStory"),
      search: document.getElementById("kgSubSearch"),
    };
    const pwCards = document.getElementById("kgPathwayCards");
    const pwDetail = document.getElementById("kgPathwayDetail");
    const svgVp = document.getElementById("kgSvgViewport");
    const nodeInsp = document.getElementById("kgNodeInspector");
    if (!pwCards || !svgVp) return;

    let graphCache = null;
    let kgZoom = 1.0;
    let highlightIds = new Set();

    const typeColors = {
      organism: "#dbeafe", cell: "#e0f2fe", organelle: "#cffafe", gene: "#ede9fe",
      dna: "#dbeafe", rna: "#fce7f3", codon: "#fef3c7", amino_acid: "#fef9c3",
      protein: "#dcfce7", structure: "#bbf7d0", ligand: "#fed7aa", reaction: "#f1f5f9",
      pathway: "#d1fae5", damage: "#fee2e2", repair: "#e0e7ff",
    };

    async function loadPathwayList() {
      try {
        const data = await fetchJsonCached("/api/v1/knowledge/pathways");
        pwCards.innerHTML = (data.items || []).map((p) => `<button type="button" class="damage-pw-card" data-kg-pw="${escHtml(p.id)}">
          <strong style="font-size:13px; color:var(--text-primary);">${escHtml(p.name)}</strong>
          <div style="font-size:12.5px; color:var(--text-muted); margin-top:2px;">${escHtml(p.compartment)} &middot; ${p.reaction_count} step(s)</div>
          <div style="font-size:12.5px; color:var(--text-secondary); margin-top:4px;">${escHtml(p.summary)}</div>
        </button>`).join("");
        pwCards.querySelectorAll("[data-kg-pw]").forEach((btn) => {
          btn.addEventListener("click", () => loadPathwayDetail(btn.getAttribute("data-kg-pw")));
        });
        if (data.items && data.items[0]) loadPathwayDetail(data.items[0].id);
      } catch (e) {
        pwCards.textContent = "Failed to load pathways.";
      }
    }

    async function loadPathwayDetail(pid) {
      try {
        const p = await fetchJsonCached(`/api/v1/knowledge/pathways/${encodeURIComponent(pid)}`);
        const flowSvg = (p.reactions || []).map((r, i) => {
          const x = 16 + i * 200;
          return `<g><rect x="${x}" y="18" width="170" height="72" rx="8" fill="#ffffff" stroke="#2563eb" stroke-width="1.5"/>
            <text x="${x + 85}" y="38" text-anchor="middle" font-size="10.5" font-weight="700" fill="#1e293b">${escHtml(r.name.slice(0, 26))}</text>
            <text x="${x + 85}" y="56" text-anchor="middle" font-size="9.5" fill="#475569">${escHtml(r.enzyme.slice(0, 28))}</text>
            <text x="${x + 85}" y="74" text-anchor="middle" font-size="9" fill="#0369a1">${escHtml(r.compartment)}</text></g>` +
            (i < p.reactions.length - 1 ? `<line x1="${x + 170}" y1="54" x2="${x + 200}" y2="54" stroke="#64748b" stroke-width="2" marker-end="url(#kgArr)"/>` : "");
        }).join("");
        const rxnRows = (p.reactions || []).map((r) => `<tr>
          <td><strong>${escHtml(r.name)}</strong></td>
          <td>${escHtml(r.enzyme)}</td>
          <td>${escHtml((r.substrates || []).join(", "))}</td>
          <td>${escHtml((r.products || []).join(", "))}</td>
          <td>${escHtml((r.cofactors || []).join(", ") || "—")}</td>
          <td class="mono" style="font-size:12px;">${escHtml((r.external_refs || []).join(", "))}</td>
        </tr>`).join("");
        pwDetail.innerHTML = `<div style="font-size:12px; color:var(--text-secondary); margin-bottom:8px;"><strong>${escHtml(p.name)}</strong> — ${escHtml(p.stoichiometry_note || "")} <span class="prov-badge prov-curated" style="margin-left:6px;">CURATED EDUCATIONAL</span></div>
          <div style="overflow-x:auto; margin-bottom:8px;"><svg viewBox="0 0 ${Math.max(420, p.reactions.length * 205)}" width="100%" style="max-width:860px; background:var(--studio-surface-alt); border:1px solid var(--studio-border); border-radius:6px;"><defs><marker id="kgArr" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="#64748b"/></marker></defs>${flowSvg}</svg></div>
          <div style="overflow-x:auto;"><table style="width:100%; border-collapse:collapse; font-size:12.5px;"><thead><tr style="background:var(--studio-surface-muted);"><th>Step</th><th>Enzyme / Complex</th><th>Substrates</th><th>Products</th><th>Cofactors</th><th>Refs</th></tr></thead><tbody>${rxnRows}</tbody></table></div>`;
      } catch (e) {
        pwDetail.textContent = "Failed to load pathway details.";
      }
    }

    function renderGraphSvg() {
      if (!graphCache) return;
      const nodes = graphCache.nodes || [];
      const edges = graphCache.edges || [];
      const cols = 7;
      const pos = {};
      nodes.forEach((n, i) => {
        pos[n.id] = { x: 95 + (i % cols) * 145, y: 55 + Math.floor(i / cols) * 86 };
      });
      const w = Math.max(980, cols * 150 + 60);
      const h = Math.max(360, Math.ceil(nodes.length / cols) * 90 + 60);
      const edgeSvg = edges.map((e) => {
        const a = pos[e.source], b = pos[e.target];
        if (!a || !b) return "";
        const hi = highlightIds.has(e.source) && highlightIds.has(e.target);
        return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${hi ? "#dc2626" : "#cbd5e1"}" stroke-width="${hi ? 3 : 1.2}"/>`;
      }).join("");
      const nodeSvg = nodes.map((n) => {
        const p = pos[n.id];
        const hi = highlightIds.has(n.id);
        const fill = typeColors[n.node_type] || "#f1f5f9";
        return `<g class="kg-node" data-kg-nid="${escHtml(n.id)}" style="cursor:pointer;">
          <rect x="${p.x - 62}" y="${p.y - 20}" width="124" height="40" rx="8" fill="${fill}" stroke="${hi ? "#dc2626" : "#475569"}" stroke-width="${hi ? 3 : 1.2}"/>
          <text x="${p.x}" y="${p.y - 3}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0f172a">${escHtml(n.label.slice(0, 19))}</text>
          <text x="${p.x}" y="${p.y + 11}" text-anchor="middle" font-size="8.5" fill="#475569">${escHtml(n.node_type)}</text>
        </g>`;
      }).join("");
      svgVp.innerHTML = `<svg viewBox="0 0 ${w} ${h}" style="width:${Math.round(w * kgZoom)}px; height:auto; display:block;">${edgeSvg}${nodeSvg}</svg>`;
      svgVp.querySelectorAll("[data-kg-nid]").forEach((g) => {
        g.addEventListener("click", () => {
          const nid = g.getAttribute("data-kg-nid");
          const node = nodes.find((x) => x.id === nid);
          if (node && nodeInsp) {
            nodeInsp.innerHTML = `<strong>${escHtml(node.label)}</strong> (<code>${escHtml(node.id)}</code>) &middot; type: <strong>${escHtml(node.node_type)}</strong> &middot; <span class="prov-badge prov-curated" style="font-size:12px;">${escHtml(node.evidence_type)}</span><div style="margin-top:4px; color:var(--text-secondary);">${escHtml(node.summary)}</div>`;
          }
        });
      });
    }

    async function ensureGraphLoaded() {
      if (graphCache) { renderGraphSvg(); return; }
      const res = await fetch("/api/v1/knowledge/graph/query", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "summary" }),
      });
      graphCache = await res.json();
      renderGraphSvg();
    }

    document.getElementById("kgTraceBtn")?.addEventListener("click", async () => {
      const src = document.getElementById("kgTraceSrc")?.value.trim() || "organism:human";
      const tgt = document.getElementById("kgTraceTgt")?.value.trim() || "ligand:ZN";
      const out = document.getElementById("kgTraceOutput");
      const res = await fetch("/api/v1/knowledge/graph/query", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: "trace", source_id: src, target_id: tgt }),
      });
      const data = await res.json();
      highlightIds = new Set((data.path || []).map((n) => n.id));
      renderGraphSvg();
      if (out) {
        out.innerHTML = data.found
          ? `<strong>Trace (${data.path.length} nodes):</strong> ${data.path.map((n) => `<span class="prov-badge prov-computed">${escHtml(n.label)}</span>`).join(" &rarr; ")}`
          : `<span style="color:var(--text-accent-rose);">${escHtml(data.reason || "No path found.")}</span>`;
      }
    });
    document.getElementById("kgZoomInBtn")?.addEventListener("click", () => { kgZoom = Math.min(2.2, kgZoom + 0.2); renderGraphSvg(); });
    document.getElementById("kgZoomOutBtn")?.addEventListener("click", () => { kgZoom = Math.max(0.5, kgZoom - 0.2); renderGraphSvg(); });
    document.getElementById("kgResetViewBtn")?.addEventListener("click", () => { kgZoom = 1.0; highlightIds.clear(); renderGraphSvg(); });

    document.getElementById("kgStoryRunBtn")?.addEventListener("click", async () => {
      const q = document.getElementById("kgStoryQuery")?.value.trim() || "";
      const out = document.getElementById("kgStoryOutput");
      if (!out) return;
      const res = await fetch("/api/v1/knowledge/story", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query: q }),
      });
      const data = await res.json();
      if (!res.ok) { out.textContent = data.detail || "Error building story."; return; }
      const cards = (data.stages || []).map((st) => `<div style="padding:8px 10px; border-radius:6px; border:1px solid ${st.status === "linked" ? "#93c5fd" : "#e2e8f0"}; background:${st.status === "linked" ? "#eff6ff" : "#f8fafc"};">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong style="font-size:12px;">${escHtml(st.stage_label)}</strong>
          <span class="prov-badge ${st.status === "linked" ? "prov-curated" : "prov-inferred"}" style="font-size:12px;">${st.status === "linked" ? escHtml(st.evidence_type) : "MISSING LINK"}</span>
        </div>
        <div style="font-size:12.5px; color:var(--text-secondary); margin-top:3px;">${st.node ? `<strong>${escHtml(st.node.label)}:</strong> ` : ""}${escHtml(st.note)}</div>
      </div>`).join("");
      out.innerHTML = `<div style="font-size:12px; color:var(--text-muted); margin-bottom:8px;">${escHtml(data.disclaimer)}</div><div class="damage-pathway-grid">${cards}</div>`;
    });

    async function runKgSmartSearch() {
      const q = document.getElementById("kgSearchInput")?.value.trim() || "";
      const out = document.getElementById("kgSearchResults");
      if (!out) return;
      if (_kgSearchAbort) {
        try { _kgSearchAbort.abort(); } catch (_) {}
      }
      _kgSearchAbort = new AbortController();
      setLoadingStatus(out, "Searching knowledge graph...");
      try {
        const res = await fetch("/api/v1/knowledge/graph/query", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "search", query: q }),
          signal: _kgSearchAbort.signal,
        });
        const data = await res.json();
        out.innerHTML = (data.results || []).length
          ? `<div class="damage-pathway-grid">${data.results.map((n) => `<div style="padding:8px; background:var(--studio-surface-alt); border:1px solid var(--studio-border-strong); border-radius:6px;"><strong>${escHtml(n.label)}</strong> <span class="prov-badge prov-curated" style="font-size:12px;">${escHtml(n.node_type)}</span><div style="font-size:12.5px; color:var(--text-muted); margin-top:3px;">${escHtml(n.summary)}</div><div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-top:4px;"><span class="mono" style="font-size:12px; color:var(--text-muted);">${escHtml(n.id)}</span><button type="button" class="export-btn kg-node-trace-btn" data-trace-q="${escHtml(n.label || n.id)}" style="font-size:12px;padding:2px 6px;">Trace in SŪTRA</button></div></div>`).join("")}</div>`
          : "No matching graph nodes found (deterministic search never fabricates entities).";
        out.querySelectorAll(".kg-node-trace-btn").forEach((b) => {
          b.addEventListener("click", () => {
            const tq = b.getAttribute("data-trace-q") || "";
            if (typeof window.__sutraTraceInGraph === "function") window.__sutraTraceInGraph(tq);
          });
        });
      } catch (err) {
        if (err && err.name === "AbortError") return;
        out.textContent = "Search failed: " + formatApiError(err, API_URL);
      }
    }
    document.getElementById("kgSearchBtn")?.addEventListener("click", runKgSmartSearch);
    document.getElementById("kgSearchInput")?.addEventListener("input", debounce(() => {
      const val = (document.getElementById("kgSearchInput")?.value || "").trim();
      if (val.length >= 2) runKgSmartSearch();
    }, 200));

    subBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-kg-sub");
        subBtns.forEach((b) => b.classList.toggle("active", b === btn));
        Object.keys(panels).forEach((k) => { if (panels[k]) panels[k].style.display = k === key ? "block" : "none"; });
        if (key === "graph") ensureGraphLoaded();
      });
    });

    document.getElementById("clearPathwaysBtn")?.addEventListener("click", () => {
      highlightIds.clear();
      ["kgTraceSrc", "kgTraceTgt", "kgSearchInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
      ["kgTraceOutput", "kgStoryOutput", "kgSearchResults"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
      if (graphCache) renderGraphSvg();
    });

    let pathwaysInitialLoaded = false;
    window.__sutraEnsurePathwaysLoaded = () => {
      if (pathwaysInitialLoaded) return;
      pathwaysInitialLoaded = true;
      loadPathwayList();
    };
  }

  // =========================================================================
  // 8f. Reports, Workflows, Jobs/ETA & MSA Conservation (v0.18.0)
  // =========================================================================

  function initReportsWorkflows() {
    const subBtns = document.querySelectorAll("[data-rep-sub]");
    const panels = {
      center: document.getElementById("repSubCenter"),
      formats: document.getElementById("repSubFormats"),
      workflows: document.getElementById("repSubWorkflows"),
      jobs: document.getElementById("repSubJobs"),
      msa: document.getElementById("repSubMsa"),
      assistant: document.getElementById("repSubAssistant"),
      benchmark: document.getElementById("repSubBenchmark"),
      stats: document.getElementById("repSubStats"),
    };
    const bundleEl = document.getElementById("repBundleJson");
    const statusEl = document.getElementById("repStatus");
    const prevBox = document.getElementById("repPreviewBox");
    if (!bundleEl) return;

    function parseBundle() {
      const txt = bundleEl.value.trim();
      if (!txt) throw new Error("Bundle JSON is empty. Click 'Build Starter Insulin Bundle' or paste a result object.");
      return JSON.parse(txt);
    }

    document.getElementById("repLoadBundleBtn")?.addEventListener("click", async () => {
      if (statusEl) statusEl.textContent = "Running starter insulin workflow…";
      try {
        const res = await fetch("/api/v1/workflows/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ template_id: "insulin_full_thread" }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        bundleEl.value = JSON.stringify(data.outputs, null, 2);
        if (statusEl) statusEl.textContent = "Loaded real insulin workflow bundle.";
      } catch (e) {
        if (statusEl) statusEl.textContent = "Error: " + (e.message || e);
      }
    });

    document.getElementById("repPreviewBtn")?.addEventListener("click", async () => {
      try {
        const bundle = parseBundle();
        const title = document.getElementById("repTitleInput")?.value || "SŪTRA Analysis Report";
        const res = await fetch("/api/v1/reports/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ format: "md", title, bundle }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const md = await res.text();
        if (prevBox) { prevBox.style.display = "block"; prevBox.textContent = md; }
      } catch (e) {
        if (statusEl) statusEl.textContent = "Error: " + (e.message || e);
      }
    });

    document.getElementById("repDownloadBtn")?.addEventListener("click", async () => {
      try {
        const bundle = parseBundle();
        const fmt = document.getElementById("repFormatSelect")?.value || "md";
        const title = document.getElementById("repTitleInput")?.value || "SŪTRA Analysis Report";
        if (statusEl) statusEl.textContent = `Generating ${fmt}…`;
        const res = await fetch("/api/v1/reports/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ format: fmt, title, bundle }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.message || err.detail || `HTTP ${res.status}`);
        }
        const blob = await res.blob();
        const cd = res.headers.get("Content-Disposition") || "";
        const m = cd.match(/filename="([^"]+)"/);
        const filename = m ? m[1] : `sutra_report.${fmt === "sutra_zip" ? "sutra.zip" : fmt === "r_script" ? "R" : fmt}`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url; a.download = filename; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        if (statusEl) statusEl.textContent = `Downloaded ${filename} (${blob.size} bytes).`;
      } catch (e) {
        if (statusEl) statusEl.textContent = "Error: " + (e.message || e);
      }
    });

    // Workflows
    async function loadWorkflowTemplates() {
      const grid = document.getElementById("wfTemplateGrid");
      const out = document.getElementById("wfRunOutput");
      if (!grid) return;
      const res = await fetch("/api/v1/workflows/templates");
      const data = await res.json();
      grid.innerHTML = (data.templates || []).map((t) => `<div style="padding:10px; background:var(--studio-surface-alt); border:1px solid var(--studio-border-strong); border-radius:8px;">
        <strong style="font-size:13px;">${escHtml(t.name)}</strong>
        <div style="font-size:12.5px; color:var(--text-muted); margin:4px 0 8px;">${escHtml(t.description)}</div>
        <button type="button" class="btn-primary" data-wf-run="${escHtml(t.id)}" style="font-size:12.5px; padding:4px 10px;">Run Workflow</button>
      </div>`).join("");
      grid.querySelectorAll("[data-wf-run]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const tid = btn.getAttribute("data-wf-run");
          if (out) out.textContent = `Running ${tid}…`;
          const r = await fetch("/api/v1/workflows/run", {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ template_id: tid }),
          });
          const d = await r.json();
          if (out) {
            out.innerHTML = r.ok
              ? `<div class="prov-badge prov-parsed" style="margin-bottom:6px;">${escHtml(d.workflow_name)} — ${escHtml(d.status.toUpperCase())} (${d.completed_steps}/${d.total_steps})</div>
                 <pre class="mono" style="background:var(--studio-surface-alt); border:1px solid var(--studio-border); padding:8px; border-radius:6px; max-height:260px; overflow:auto; font-size:12.5px;">${escHtml(JSON.stringify(d.outputs, null, 2))}</pre>`
              : `<span style="color:var(--text-accent-rose);">${escHtml(d.detail || "Workflow failed")}</span>`;
          }
          if (r.ok && bundleEl) bundleEl.value = JSON.stringify(d.outputs, null, 2);
        });
      });
    }

    // Jobs & ETA
    async function refreshJobs() {
      const box = document.getElementById("jobListBox");
      if (!box) return;
      const res = await fetch("/api/v1/jobs");
      const data = await res.json();
      const jobs = data.jobs || [];
      if (!jobs.length) { box.textContent = "No background jobs queued yet."; return; }
      box.innerHTML = `<table style="width:100%; border-collapse:collapse; font-size:12.5px;"><thead><tr style="background:var(--studio-surface-muted);"><th>ID</th><th>Name</th><th>Status</th><th>Progress</th><th>ETA</th><th>Action</th></tr></thead><tbody>${jobs.map((j) => `<tr>
        <td class="mono">${escHtml(j.job_id)}</td>
        <td>${escHtml(j.name)}</td>
        <td><span class="prov-badge ${j.status === "completed" ? "prov-parsed" : j.status === "failed" ? "prov-error" : "prov-computed"}">${escHtml(j.status)}</span></td>
        <td>${j.completed_steps}/${j.total_steps} (${j.progress_percent}%)</td>
        <td>${escHtml(j.eta_display)}</td>
        <td>${j.status === "queued" || j.status === "running" ? `<button type="button" class="export-btn" data-job-cancel="${escHtml(j.job_id)}" style="padding:2px 6px; font-size:12px;">Cancel</button>` : "—"}</td>
      </tr>`).join("")}</tbody></table>`;
      box.querySelectorAll("[data-job-cancel]").forEach((b) => {
        b.addEventListener("click", async () => {
          await fetch(`/api/v1/jobs/${encodeURIComponent(b.getAttribute("data-job-cancel"))}/cancel`, { method: "POST" });
          refreshJobs();
        });
      });
    }

    document.getElementById("jobQueueInsBtn")?.addEventListener("click", async () => {
      await fetch("/api/v1/jobs", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ template_id: "insulin_full_thread" }),
      });
      setTimeout(refreshJobs, 250);
    });
    document.getElementById("jobRefreshBtn")?.addEventListener("click", refreshJobs);

    // =========================================================================
    // M-FORMATS-QC-PLUGINS (v0.19.0): Read QC, Universal Formats & Plugins
    // =========================================================================
    const IO_SYNTHETIC_SAMPLES = {
      fastq: {
        filename: "synthetic_demo.fastq",
        text: "@SYNTH_READ_1 synthetic_insulin_fragment\nATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGG\n+\nIIIIIIIIIIIIIIIIIIIIIIHHHHHFFFFDDDDCCCCBBBBAAAA@@@@\n@SYNTH_READ_2 synthetic_insulin_fragment\nATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGG\n+\nIIIIIIIIIIIIIIIIIIIIIIIIIIHHHHHHHGGGGFFFFEEEEEDDDDD\n@SYNTH_READ_3 synthetic_variant_read\nATGGCACTGTGGATGCGCNTCCTGCCCCTGCTGGCGCTGCTAGCCCTCT\n+\nIIIIIIIHHHGGFFFEE?2DDDDCCCCBBB@@@AAA8889997776665\n@SYNTH_READ_4 synthetic_short_read\nGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTG\n+\nIIIIIIIIIIIIIIIIIIIIIIIHHHHHHHHGGGGG",
      },
      vcf: {
        filename: "synthetic_variants.vcf",
        text: "##fileformat=VCFv4.2\n##INFO=<ID=NOTE,Number=1,Type=String,Description=\"Synthetic demo record\">\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nsynth_chr1\t7\trs_synth_1\tC\tA\t99\tPASS\tNOTE=synthetic_missense_demo\nsynth_chr1\t15\trs_synth_2\tG\tGA\t85\tPASS\tNOTE=synthetic_ins_demo\nsynth_chr1\t22\trs_synth_3\tCT\tC\t72\tPASS\tNOTE=synthetic_del_demo",
      },
      gff3: {
        filename: "synthetic_annotations.gff3",
        text: "##gff-version 3\n##sequence-region SYNTH_SEQ 1 120\nSYNTH_SEQ\tSUTRA_SYNTH\tgene\t1\t120\t.\t+\t.\tID=gene1;Name=SYNTH_DEMO\nSYNTH_SEQ\tSUTRA_SYNTH\texon\t1\t42\t.\t+\t.\tID=exon1;Parent=gene1\nSYNTH_SEQ\tSUTRA_SYNTH\tCDS\t4\t42\t.\t+\t0\tID=cds1;Parent=gene1\nSYNTH_SEQ\tSUTRA_SYNTH\texon\t70\t117\t.\t+\t.\tID=exon2;Parent=gene1",
      },
      bed: {
        filename: "synthetic_regions.bed",
        text: "SYNTH_SEQ\t0\t42\texon_1_synth\t100\t+\nSYNTH_SEQ\t69\t117\texon_2_synth\t95\t+\nSYNTH_SEQ\t18\t30\tmotif_box_synth\t80\t-",
      },
      sam: {
        filename: "synthetic_align.sam",
        text: "@HD\tVN:1.6\tSO:unsorted\n@SQ\tSN:SYNTH_REF\tLN:200\nread1\t0\tSYNTH_REF\t10\t60\t30M\t*\t0\t0\tATGGCCCTGTGGATGCGCCTCCTGCCCCTG\t*\nread2\t16\tSYNTH_REF\t45\t42\t25M2I5M\t*\t0\t0\tGCTGGCGCTGCTGGCCCTCTGGGGACCTGA\t*\nread3\t4\t*\t0\t0\t*\t*\t0\t0\tNNNNNNNNNNNNNNN\t*",
      },
      genbank: {
        filename: "synthetic_demo.gbk",
        text: "LOCUS       SYNTH_DEMO       60 bp    DNA     linear   SYN 22-DEC-2026\nDEFINITION  Synthetic SŪTRA demonstration sequence.\nACCESSION   SYNTH0001\nORGANISM    Synthetic construct\nFEATURES             Location/Qualifiers\n     CDS             1..60\n                     /gene=\"SYNTH_DEMO\"\n                     /product=\"demo peptide\"\nORIGIN\n        1 atggccctgt ggatgcgcct cctgcccctg ctggcgctgc tggccctctg gggacctgac\n//",
      },
    };

    function renderMiniBarSvg(title, items, color) {
      const w = 440, h = 150, padL = 38, padB = 26, padT = 26;
      const maxVal = Math.max(1, ...items.map((x) => x.value));
      const bw = Math.max(4, Math.floor((w - padL - 16) / Math.max(1, items.length)) - 2);
      const bars = items.map((it, idx) => {
        const bh = Math.round((it.value / maxVal) * (h - padB - padT));
        const x = padL + idx * (bw + 2);
        const y = h - padB - bh;
        return `<rect x="${x}" y="${y}" width="${bw}" height="${bh}" rx="2" fill="${color}"><title>${escHtml(it.label)}: ${escHtml(String(it.value))}</title></rect>` +
          (items.length <= 12 ? `<text x="${x + bw / 2}" y="${h - 10}" font-size="8.5" text-anchor="middle" fill="#475569">${escHtml(String(it.label).slice(0, 7))}</text>` : "");
      }).join("");
      return `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px;background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;">
        <text x="12" y="16" font-size="11" font-weight="700" fill="#0f172a">${escHtml(title)}</text>${bars}</svg>`;
    }

    function renderFastqQcDashboard(data) {
      const s = data.summary || {};
      const chk = data.checks || {};
      const badge = (st) => `<span class="prov-badge ${st === "pass" ? "prov-computed" : (st === "warn" ? "prov-inferred" : "prov-edited")}">${escHtml(String(st).toUpperCase())}</span>`;
      const qSvg = renderMiniBarSvg("Per-Base Mean Phred Quality", (data.per_base_quality || []).slice(0, 60).map((p) => ({ label: p.position, value: p.mean_q })), "#16a34a");
      const lSvg = renderMiniBarSvg("Read Length Histogram", (data.length_histogram || []).map((b) => ({ label: b.label, value: b.count })), "#2563eb");
      const gSvg = renderMiniBarSvg("GC% Distribution Across Reads", (data.gc_distribution || []).map((b) => ({ label: b.label, value: b.count })), "#7c3aed");
      const overRows = (data.overrepresented_prefixes || []).map((o) => `<tr><td class="mono">${escHtml(o.prefix)}</td><td>${o.count}</td><td>${o.percent}%</td></tr>`).join("") || "<tr><td colspan='3' style='color:var(--text-muted);'>No overrepresented 20-bp prefixes.</td></tr>";
      return `<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px;">
          <span class="prov-badge prov-computed">FASTQ READ QC</span>
          <span style="font-size:12px;"><strong>Encoding:</strong> ${escHtml(data.phred_encoding || "")}</span>
          ${badge("Q:" + (chk.base_quality || "pass"))} ${badge("Q30:" + (chk.q30_fraction || "pass"))} ${badge("N:" + (chk.n_content || "pass"))} ${badge("DUP:" + (chk.duplication || "pass"))}
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px;margin-bottom:10px;">
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">READS</div><div style="font-size:18px;font-weight:700;">${s.read_count}</div></div>
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">TOTAL BASES</div><div style="font-size:18px;font-weight:700;">${s.total_bases}</div></div>
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">LEN (MIN/MED/MAX)</div><div style="font-size:14px;font-weight:700;">${s.min_length}/${s.median_length}/${s.max_length}</div></div>
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">MEAN Q / Q20 / Q30</div><div style="font-size:14px;font-weight:700;">${s.mean_q} / ${s.q20_percent}% / ${s.q30_percent}%</div></div>
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">GC% / N%</div><div style="font-size:14px;font-weight:700;">${s.gc_percent}% / ${s.n_percent}%</div></div>
          <div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:8px;"><div style="font-size:12px;color:var(--text-muted);">EXACT DUP RATE</div><div style="font-size:18px;font-weight:700;">${s.duplicate_rate_percent}%</div></div>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-bottom:10px;">${qSvg}${lSvg}${gSvg}</div>
        <table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Overrepresented Prefix</th><th>Count</th><th>%</th></tr></thead><tbody>${overRows}</tbody></table>
        <div style="font-size:12.5px;color:var(--text-muted);margin-top:6px;">${escHtml(data.method_note || "")}</div>`;
    }

    function renderParsedIoResult(data) {
      const out = document.getElementById("ioOutput");
      if (!out) return;
      if (data.format === "fastq") {
        out.innerHTML = renderFastqQcDashboard(data);
        return;
      }
      if (data.format === "vcf") {
        const rows = (data.variants || []).slice(0, 50).map((v, i) => {
          const btn = v.mutation_lab_handoff ? `<button type="button" class="export-btn io-vcf-send-btn" data-vcf-idx="${i}" style="font-size:12px;padding:2px 6px;">Send → Mutation Lab</button>` : "";
          return `<tr><td>${escHtml(v.chrom)}</td><td>${v.pos}</td><td>${escHtml(v.id)}</td><td class="mono">${escHtml(v.ref)}→${escHtml(v.alt)}</td><td>${escHtml(v.variant_type)}</td><td>${v.qual ?? "—"}</td><td>${btn}</td></tr>`;
        }).join("");
        out.innerHTML = `<div style="font-size:12px;margin-bottom:6px;"><span class="prov-badge prov-computed">VCF</span> <strong>${escHtml(data.file_format)}</strong> &middot; ${data.variant_count} variants (SNP: ${data.type_counts?.snp || 0}, INS: ${data.type_counts?.insertion || 0}, DEL: ${data.type_counts?.deletion || 0})</div>
          <table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Chrom</th><th>Pos</th><th>ID</th><th>Ref→Alt</th><th>Type</th><th>Qual</th><th>Handoff</th></tr></thead><tbody>${rows}</tbody></table>
          <div style="font-size:12.5px;color:var(--text-muted);margin-top:6px;">${escHtml(data.note || "")}</div>`;
        out.querySelectorAll(".io-vcf-send-btn").forEach((b) => {
          b.addEventListener("click", () => {
            const v = (data.variants || [])[Number(b.getAttribute("data-vcf-idx"))];
            const h = v && v.mutation_lab_handoff;
            if (!h) return;
            const typeEl = document.getElementById("mutEditType");
            const posEl = document.getElementById("mutEditPosition");
            const altEl = document.getElementById("mutAltBases");
            const refEl = document.getElementById("mutRefBases");
            const delEl = document.getElementById("mutDeleteLength");
            if (typeEl) { typeEl.value = h.mutation_type; typeEl.dispatchEvent(new Event("change")); }
            if (posEl) posEl.value = String(h.position);
            if (altEl) altEl.value = h.alt || "";
            if (refEl) refEl.value = h.ref || "";
            if (delEl && h.mutation_type === "deletion") delEl.value = String(Math.max(1, (h.ref || "").length));
            switchView("mutation");
            if (typeof showToast === "function") showToast(`Loaded VCF ${h.chrom}:${h.position} ${h.ref}→${h.alt} into Mutation Lab.`);
          });
        });
        return;
      }
      if (data.format === "gff3" || data.format === "gff2" || data.format === "gtf" || data.format === "bed") {
        const feats = data.features || [];
        window.__sutraLoadedAnnotations = feats;
        const rows = feats.slice(0, 50).map((f) => `<tr><td>${escHtml(f.seqid)}</td><td>${escHtml(f.type)}</td><td>${f.start_1based}–${f.end_1based}</td><td>${escHtml(f.strand)}</td><td>${escHtml(f.id)}</td></tr>`).join("");
        out.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;font-size:12px;">
            <div><span class="prov-badge prov-computed">${escHtml(data.format.toUpperCase())}</span> ${data.feature_count} features &middot; ${escHtml(data.coordinate_note || "")}</div>
            <button type="button" class="export-btn" id="ioSendAnnotBtn">Load into Annotation Track</button>
          </div>
          <table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>SeqID</th><th>Type</th><th>1-based Range</th><th>Strand</th><th>ID</th></tr></thead><tbody>${rows}</tbody></table>`;
        document.getElementById("ioSendAnnotBtn")?.addEventListener("click", () => {
          window.__sutraLoadedAnnotations = feats;
          if (typeof window.__sutraRefreshAnnotTrack === "function") window.__sutraRefreshAnnotTrack();
          if (typeof showToast === "function") showToast(`Loaded ${feats.length} annotations into Genome / Annotation Track.`);
          switchView("analysis");
        });
        return;
      }
      if (data.format === "sam") {
        const cs = data.cigar_summary || {};
        out.innerHTML = `<div style="font-size:12px;margin-bottom:6px;"><span class="prov-badge prov-computed">SAM SUMMARY</span> ${data.alignment_count} alignments &middot; Mapped: ${data.mapped_count} (${data.mapped_percent}%) &middot; Unmapped: ${data.unmapped_count} &middot; Refs: ${data.reference_count}</div>
          <div style="font-size:12.5px;margin-bottom:6px;"><strong>CIGAR Ops:</strong> M/=/X=${cs.match_M_eq_X || 0}, I=${cs.insertions_I || 0}, D=${cs.deletions_D || 0}, S=${cs.soft_clip_S || 0}, H=${cs.hard_clip_H || 0}</div>
          ${renderMiniBarSvg("MAPQ Distribution", Object.entries(data.mapq_distribution || {}).map(([k, v]) => ({ label: k, value: v })), "#0284c7")}
          <div style="font-size:12.5px;color:var(--text-muted);margin-top:6px;">${escHtml(data.note || "")}</div>`;
        return;
      }
      out.innerHTML = `<div style="font-size:12px;margin-bottom:6px;"><span class="prov-badge prov-computed">${escHtml((data.format || "PARSED").toUpperCase())}</span> Plugin: <code>${escHtml(data.plugin || data.format || "")}</code></div>
        <pre class="mono" style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:6px;padding:10px;max-height:300px;overflow:auto;font-size:12.5px;">${escHtml(JSON.stringify(data, null, 2).slice(0, 18000))}</pre>`;
    }

    document.querySelectorAll(".io-sample-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sample = IO_SYNTHETIC_SAMPLES[btn.getAttribute("data-io-sample")];
        if (!sample) return;
        const rawEl = document.getElementById("ioRawInput");
        const fnEl = document.getElementById("ioFilenameInput");
        if (rawEl) rawEl.value = sample.text;
        if (fnEl) fnEl.value = sample.filename;
      });
    });

    async function runIoParseFromText() {
      const err = document.getElementById("ioError"); if (err) err.style.display = "none";
      const st = document.getElementById("ioStatus");
      const text = document.getElementById("ioRawInput")?.value || "";
      const filename = document.getElementById("ioFilenameInput")?.value || "input.txt";
      const format_hint = document.getElementById("ioFormatHint")?.value || undefined;
      if (st) st.textContent = "Parsing…";
      try {
        const res = await fetch("/api/v1/io/parse", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, filename, format_hint }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        renderParsedIoResult(data);
        if (st) st.textContent = `Parsed as ${data.format}.`;
      } catch (e) {
        if (st) st.textContent = "";
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    }

    async function runIoParseFile(file) {
      if (!file) return;
      const err = document.getElementById("ioError"); if (err) err.style.display = "none";
      const st = document.getElementById("ioStatus");
      const fd = new FormData();
      fd.append("file", file);
      const hint = document.getElementById("ioFormatHint")?.value || "";
      if (hint) fd.append("format_hint", hint);
      if (st) st.textContent = `Uploading & parsing ${file.name}…`;
      try {
        const res = await fetch("/api/v1/io/parse", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        renderParsedIoResult(data);
        if (st) st.textContent = `Parsed ${file.name} as ${data.format}.`;
      } catch (e) {
        if (st) st.textContent = "";
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    }

    document.getElementById("ioParseBtn")?.addEventListener("click", runIoParseFromText);
    document.getElementById("ioFileInput")?.addEventListener("change", (ev) => runIoParseFile(ev.target.files?.[0]));
    const dropZone = document.getElementById("ioDropZone");
    if (dropZone) {
      dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.style.borderColor = "#2563eb"; });
      dropZone.addEventListener("dragleave", () => { dropZone.style.borderColor = "#94a3b8"; });
      dropZone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropZone.style.borderColor = "#94a3b8";
        runIoParseFile(e.dataTransfer?.files?.[0]);
      });
    }

    document.getElementById("ioLoadPluginsBtn")?.addEventListener("click", async () => {
      const box = document.getElementById("ioPluginsBox");
      if (!box) return;
      try {
        const res = await fetch("/api/v1/plugins");
        const data = await res.json();
        const rows = (data.format_plugins || []).map((p) => `<tr><td><code>${escHtml(p.name)}</code></td><td>${escHtml(p.display_name)}</td><td>${escHtml((p.extensions || []).join(", "))}</td><td>${p.priority}</td><td>${escHtml(p.description)}</td></tr>`).join("");
        box.style.display = "block";
        box.innerHTML = `<div style="font-size:12px;font-weight:700;margin-bottom:4px;">Registered Plugins (${data.format_count} format, ${data.analysis_count} analysis)</div>
          <table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Name</th><th>Display</th><th>Extensions</th><th>Priority</th><th>Description</th></tr></thead><tbody>${rows}</tbody></table>`;
      } catch (e) {
        box.style.display = "block";
        box.textContent = "Failed to load plugins: " + (e.message || e);
      }
    });

    document.getElementById("clearFormatsQcBtn")?.addEventListener("click", () => {
      const raw = document.getElementById("ioRawInput"); if (raw) raw.value = "";
      const fn = document.getElementById("ioFilenameInput"); if (fn) fn.value = "";
      const out = document.getElementById("ioOutput"); if (out) out.innerHTML = "";
      const err = document.getElementById("ioError"); if (err) { err.style.display = "none"; err.textContent = ""; }
      const st = document.getElementById("ioStatus"); if (st) st.textContent = "";
      const pb = document.getElementById("ioPluginsBox"); if (pb) { pb.style.display = "none"; pb.innerHTML = ""; }
    });

    // Lightweight Star MSA
    document.getElementById("msaLoadSampleBtn")?.addEventListener("click", () => {
      const el = document.getElementById("msaFastaInput");
      if (el) el.value = ">SEQ_A\nATGGCCCTGTGGATGCGCCTCCTG\n>SEQ_B\nATGGCCCTATGGATGCGCCTCCTG\n>SEQ_C\nATGGCGCTGTGGATGCGCCTACTG";
    });
    document.getElementById("msaRunBtn")?.addEventListener("click", async () => {
      const err = document.getElementById("msaError"); if (err) err.style.display = "none";
      const out = document.getElementById("msaOutput");
      const raw = (document.getElementById("msaFastaInput")?.value || "").trim();
      const seqs = [];
      let curId = null, curBuf = [];
      raw.split(/\r?\n/).forEach((ln) => {
        const t = ln.trim();
        if (!t) return;
        if (t.startsWith(">")) {
          if (curId !== null) seqs.push({ id: curId, sequence: curBuf.join("") });
          curId = t.slice(1).trim().split(/\s+/)[0] || `SEQ_${seqs.length + 1}`;
          curBuf = [];
        } else {
          curBuf.push(t);
        }
      });
      if (curId !== null) seqs.push({ id: curId, sequence: curBuf.join("") });
      try {
        const res = await fetch("/api/v1/compare/msa", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sequences: seqs }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        if (out) {
          const rows = (data.aligned_sequences || []).map((a) => `<div><strong>${escHtml(a.id.padEnd(10))}</strong> ${escHtml(a.aligned)}</div>`).join("");
          out.innerHTML = `<div style="font-size:12px; margin-bottom:6px;"><strong>Method:</strong> <span class="prov-badge prov-inferred">${escHtml(data.method)}</span> &middot; <strong>Mean Conservation:</strong> ${(data.mean_conservation * 100).toFixed(1)}% &middot; <strong>Conserved Regions:</strong> ${(data.conserved_regions || []).length}</div>
            <pre class="mono" style="background:var(--studio-surface-alt); border:1px solid var(--studio-border-strong); border-radius:6px; padding:10px; overflow-x:auto; font-size:12.5px;">${rows}\n<strong>CONSENSUS </strong> ${escHtml(data.consensus)}</pre>
            <div style="font-size:12.5px; color:var(--text-muted);">${escHtml(data.disclaimer)}</div>`;
        }
      } catch (e) {
        if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
      }
    });

    subBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-rep-sub");
        subBtns.forEach((b) => b.classList.toggle("active", b === btn));
        Object.keys(panels).forEach((k) => { if (panels[k]) panels[k].style.display = k === key ? "block" : "none"; });
        if (key === "workflows") loadWorkflowTemplates();
        if (key === "jobs") refreshJobs();
      });
    });

    document.getElementById("clearReportsBtn")?.addEventListener("click", () => {
      bundleEl.value = "";
      if (prevBox) { prevBox.style.display = "none"; prevBox.textContent = ""; }
      if (statusEl) statusEl.textContent = "";
      const wfOut = document.getElementById("wfRunOutput"); if (wfOut) wfOut.innerHTML = "";
      const msaOut = document.getElementById("msaOutput"); if (msaOut) msaOut.innerHTML = "";
      const msaIn = document.getElementById("msaFastaInput"); if (msaIn) msaIn.value = "";
      const ioOut = document.getElementById("ioOutput"); if (ioOut) ioOut.innerHTML = "";
      const ioRaw = document.getElementById("ioRawInput"); if (ioRaw) ioRaw.value = "";
      const asOut = document.getElementById("asstOutput"); if (asOut) asOut.innerHTML = "";
      const bOut = document.getElementById("benchOutput"); if (bOut) bOut.innerHTML = "";
    });

    // =========================================================================
    // M-ASSISTANT-R-CLI-SCALE (v0.22.0): Grounded Assistant, R Bridge & Bench
    // =========================================================================
    async function runAskSutra() {
      const qEl = document.getElementById("asstQuestionInput");
      const out = document.getElementById("asstOutput");
      const question = (qEl?.value || "").trim();
      if (!question || !out) return;
      const ctx = currentSequenceDetail ? { active_sequence: currentSequenceDetail.sequence, sequence_id: currentSequenceDetail.sequence_id } : {};
      try {
        const res = await fetch("/api/v1/assistant/ask", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question, session_context: ctx }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        const factHtml = (data.facts || []).map((f) => `<li style="margin-bottom:4px;">${escHtml(f.statement)} <span class="prov-badge prov-computed">${escHtml(f.provenance_tag)}</span> <code style="font-size:12px;color:var(--text-muted);">${escHtml(f.source)}</code></li>`).join("");
        const jumpHtml = (data.suggested_tabs || []).map((t) => `<button type="button" class="export-btn asst-jump-btn" data-jump="${escHtml(t)}" style="margin-right:6px;margin-top:4px;">Open ${escHtml(t)}</button>`).join("");
        out.innerHTML = `<div style="border:1px solid var(--studio-border-strong);border-radius:8px;padding:10px;background:var(--studio-surface-alt);">
          <div style="margin-bottom:6px;"><span class="prov-badge ${data.grounded ? "prov-computed" : "prov-inferred"}">${data.grounded ? "GROUNDED" : "NOT FOUND IN DATA"}</span> <span style="font-size:12.5px;color:var(--text-muted);">mode: <code>${escHtml(data.mode)}</code></span></div>
          ${factHtml ? `<ul style="margin:4px 0 6px 18px;padding:0;">${factHtml}</ul>` : `<p style="margin:4px 0;">${escHtml(data.answer)}</p>`}
          <div>${jumpHtml}</div>
          <div style="font-size:12px;color:var(--text-muted);margin-top:6px;">${escHtml(data.honesty_note || "")}</div>
        </div>`;
        out.querySelectorAll(".asst-jump-btn").forEach((b) => b.addEventListener("click", () => switchView(b.getAttribute("data-jump"))));
      } catch (e) {
        out.innerHTML = `<div class="error-msg">${escHtml(formatApiError(e, API_URL))}</div>`;
      }
    }
    document.getElementById("asstAskBtn")?.addEventListener("click", runAskSutra);
    document.getElementById("asstQuestionInput")?.addEventListener("keydown", (e) => { if (e.key === "Enter") runAskSutra(); });
    document.querySelectorAll(".asst-sample-btn").forEach((b) => {
      b.addEventListener("click", () => {
        const qEl = document.getElementById("asstQuestionInput");
        if (qEl) qEl.value = b.getAttribute("data-q") || "";
        runAskSutra();
      });
    });
    document.getElementById("clearAssistantBtn")?.addEventListener("click", () => {
      const qEl = document.getElementById("asstQuestionInput"); if (qEl) qEl.value = "";
      const out = document.getElementById("asstOutput"); if (out) out.innerHTML = "";
    });

    document.getElementById("benchRunBtn")?.addEventListener("click", async () => {
      const out = document.getElementById("benchOutput");
      const preset = document.getElementById("benchPresetSelect")?.value || "small";
      if (out) out.textContent = "Running benchmark…";
      try {
        const res = await fetch("/api/v1/system/benchmark", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ preset }),
        });
        const data = await res.json();
        const rows = (data.results || []).map((r) => `<tr><td>${r.length_bp} bp</td><td>×${r.batch_size}</td><td>${r.elapsed_ms} ms</td><td>${r.peak_memory_kb} KB</td></tr>`).join("");
        if (out) out.innerHTML = `<table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Length</th><th>Batch</th><th>Time</th><th>Peak Heap</th></tr></thead><tbody>${rows}</tbody></table><div style="font-size:12px;color:var(--text-muted);margin-top:4px;">Python ${escHtml(data.python_version)} &middot; ${escHtml(data.caveat || "")}</div>`;
      } catch (e) {
        if (out) out.textContent = "Benchmark error: " + (e.message || e);
      }
    });

    document.getElementById("rCheckBtn")?.addEventListener("click", async () => {
      const box = document.getElementById("rStatusBox");
      try {
        const res = await fetch("/api/v1/r/status");
        const data = await res.json();
        if (box) box.innerHTML = `<strong>Rscript:</strong> ${data.available ? "Detected" : "NOT installed"} &middot; ${escHtml(data.note || "")}`;
      } catch (e) {
        if (box) box.textContent = "Error: " + (e.message || e);
      }
    });
    document.getElementById("rGenScriptBtn")?.addEventListener("click", async () => {
      const pre = document.getElementById("rScriptOutput");
      const template_id = document.getElementById("rTemplateSelect")?.value || "sequence_stats";
      try {
        const res = await fetch("/api/v1/r/script", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ template_id }),
        });
        const data = await res.json();
        if (pre) { pre.style.display = "block"; pre.textContent = data.script || ""; }
      } catch (e) {
        if (pre) { pre.style.display = "block"; pre.textContent = "Error: " + (e.message || e); }
      }
    });
    document.getElementById("clearBenchBtn")?.addEventListener("click", () => {
      const b = document.getElementById("benchOutput"); if (b) b.innerHTML = "Cleared.";
      const p = document.getElementById("rScriptOutput"); if (p) { p.style.display = "none"; p.textContent = ""; }
      const rs = document.getElementById("rStatusBox"); if (rs) rs.textContent = "Status not checked yet.";
    });
  }

  // =========================================================================
  // 9. Application Initialization
  // =========================================================================

  function initApp() {
    // 1. Immediately setup Codon Explorer events and render matrix from embedded dataset
    setupCodonExplorerEvents();
    renderGeneticCodeGrid();
    renderAminoAcidsTable();
    inspectCodon(selectedCodonKey);
    initDamageRepairLab();
    initDogmaSimNcrna();
    initCellOrganismExplorer();
    initPathwaysKnowledgeGraph();
    initReportsWorkflows();

    // =========================================================================
    // M-SEQ-LAB-PHYLO (v0.20.0): Restriction, Primers, Track & Phylogeny
    // =========================================================================
    function initMolecularBenchPhylo() {
      let lastRestrictionCuts = [];
      let annotCircular = false;
      let lastNewick = "";

      function getActiveOrInputSeq(elId) {
        const raw = (document.getElementById(elId)?.value || "").trim();
        if (raw) return raw.replace(/^>[^\n]*\n?/, "").replace(/\s+/g, "");
        if (currentSequenceDetail && currentSequenceDetail.sequence) return currentSequenceDetail.sequence;
        return "";
      }

      function renderVirtualGelSvg(vg) {
        const w = 360, h = 220;
        const ladder = vg.ladder || [];
        const bands = vg.bands || [];
        const drawLane = (x, items, color, label) => {
          const rects = items.map((b) => {
            const y = Math.round(28 + b.gel_migration * (h - 46));
            return `<rect x="${x - 24}" y="${y}" width="48" height="3.5" rx="1.5" fill="${color}"><title>${b.length_bp} bp</title></rect>` +
              `<text x="${x + 30}" y="${y + 3}" font-size="8.5" fill="#e2e8f0">${b.length_bp}</text>`;
          }).join("");
          return `<text x="${x}" y="18" font-size="10" font-weight="700" text-anchor="middle" fill="#cbd5e1">${escHtml(label)}</text>${rects}`;
        };
        return `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px;background:#0f172a;border-radius:8px;border:1px solid #334155;">
          ${drawLane(85, ladder, "#38bdf8", "Ladder (bp)")}
          ${drawLane(245, bands, "#4ade80", "Digest")}
        </svg>`;
      }

      document.getElementById("resLoadSampleBtn")?.addEventListener("click", () => {
        const el = document.getElementById("resSeqInput");
        if (el) el.value = "ATGCCGAATTCGGATCCAAGCTTAGCTCCCGGGGGCCCAGATGGCCAATTGGATATCGCGGCCGCTTAAGTAC";
      });
      document.getElementById("resRunBtn")?.addEventListener("click", async () => {
        const err = document.getElementById("resError"); if (err) err.style.display = "none";
        const out = document.getElementById("resOutput");
        const seq = getActiveOrInputSeq("resSeqInput");
        const enzRaw = (document.getElementById("resEnzymesInput")?.value || "").trim();
        const enzymes = enzRaw ? enzRaw.split(/[\s,;]+/).filter(Boolean) : undefined;
        const circular = Boolean(document.getElementById("resCircularChk")?.checked);
        const gel_percent = Number(document.getElementById("resGelPct")?.value || 1.2);
        try {
          const res = await fetch("/api/v1/dna/restriction/digest", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sequence: seq, enzymes, circular, gel_percent }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          lastRestrictionCuts = data.cut_sites || [];
          const cutRows = lastRestrictionCuts.map((c) => `<tr><td><strong>${escHtml(c.enzyme)}</strong></td><td class="mono">${escHtml(c.recognition_site)}</td><td>${c.cut_position_1based}</td><td>${escHtml(c.overhang)}</td><td style="font-size:12px;">${escHtml(c.methylation_note)}</td></tr>`).join("") || "<tr><td colspan='5'>No cut sites found.</td></tr>";
          if (out) {
            const traceLabel = (lastRestrictionCuts[0] && lastRestrictionCuts[0].enzyme) || "restriction";
            out.innerHTML = `<div style="font-size:12px;margin-bottom:8px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;"><span class="prov-badge prov-computed">${escHtml(data.topology.toUpperCase())}</span> <span>${data.total_cuts} cuts &middot; ${data.fragment_count} fragments: <strong>${escHtml((data.fragment_sizes_bp_desc || []).join(", "))} bp</strong></span> <button type="button" class="export-btn res-trace-btn" data-trace-q="${escHtml(traceLabel)}" style="font-size:12px;padding:2px 7px;">Trace in SŪTRA</button></div>
              <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;align-items:start;">
                <div>${renderVirtualGelSvg(data.virtual_gel || {})}<div style="font-size:12px;color:var(--text-muted);margin-top:4px;">${escHtml(data.virtual_gel?.note || "")}</div></div>
                <table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Enzyme</th><th>Site</th><th>Cut</th><th>End</th><th>Methylation</th></tr></thead><tbody>${cutRows}</tbody></table>
              </div>`;
            out.querySelector(".res-trace-btn")?.addEventListener("click", (ev) => {
              const tq = ev.currentTarget.getAttribute("data-trace-q") || "DNA";
              if (typeof window.__sutraTraceInGraph === "function") window.__sutraTraceInGraph(tq);
            });
          }
        } catch (e) {
          if (err) { err.style.display = "block"; err.textContent = formatApiError(e, API_URL); }
        }
      });
      document.getElementById("clearRestrictionBtn")?.addEventListener("click", () => {
        const el = document.getElementById("resSeqInput"); if (el) el.value = "";
        const out = document.getElementById("resOutput"); if (out) out.innerHTML = "";
        const err = document.getElementById("resError"); if (err) err.style.display = "none";
        lastRestrictionCuts = [];
      });

      document.getElementById("prmLoadSampleBtn")?.addEventListener("click", () => {
        const tpl = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGAC";
        const tEl = document.getElementById("prmTemplateInput"); if (tEl) tEl.value = tpl;
        const fEl = document.getElementById("prmFwdInput"); if (fEl) fEl.value = "ATGGCCCTGTGGATGCGCCT";
        const rEl = document.getElementById("prmRevInput"); if (rEl) rEl.value = "GTCCTCTGCCTCCCGGCGGG";
      });
      function renderPrimerCard(p) {
        const flags = (p.flags || []).map((f) => `<li>${escHtml(f)}</li>`).join("") || "<li>No heuristic warnings.</li>";
        return `<div style="border:1px solid var(--studio-border-strong);border-radius:8px;padding:10px;background:var(--studio-surface-alt);font-size:12.5px;">
          <div style="font-weight:700;margin-bottom:4px;">${escHtml(p.label)} (${p.length_nt} nt) — <span class="mono">${escHtml(p.sequence)}</span></div>
          <div>GC: <strong>${p.gc_percent}%</strong> &middot; Salt-adj Tm: <strong>${p.tm_salt_adjusted_c}°C</strong> (Wallace: ${p.tm_wallace_c}°C) &middot; 3′ GC clamp: ${p.gc_clamp_3prime_5nt}/5</div>
          <div>Self-dimer run: ${p.self_dimer_max_run_bp} bp &middot; Hairpin stem: ${p.hairpin_max_stem_bp} bp</div>
          <ul style="margin:4px 0 0 16px;padding:0;color:var(--text-muted);">${flags}</ul>
        </div>`;
      }
      document.getElementById("prmAnalyzeBtn")?.addEventListener("click", async () => {
        const err = document.getElementById("prmError"); if (err) err.style.display = "none";
        const out = document.getElementById("prmOutput");
        try {
          const res = await fetch("/api/v1/dna/primers/analyze", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              forward: document.getElementById("prmFwdInput")?.value || "",
              reverse: document.getElementById("prmRevInput")?.value || "",
              template: getActiveOrInputSeq("prmTemplateInput") || null,
              na_mm: Number(document.getElementById("prmNaInput")?.value || 50),
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const cards = [renderPrimerCard(data.forward), data.reverse ? renderPrimerCard(data.reverse) : ""].join("");
          const pairHtml = data.pair_metrics ? `<div style="margin-top:8px;font-size:12px;"><strong>Pair ΔTm:</strong> ${data.pair_metrics.tm_difference_c}°C (${data.pair_metrics.tm_balanced ? "balanced" : "unbalanced >5°C"}) &middot; <strong>Heterodimer run:</strong> ${data.pair_metrics.heterodimer_max_run_bp} bp</div>` : "";
          const ampHtml = data.template_binding?.amplicons ? `<div style="margin-top:4px;font-size:12px;"><strong>Amplicons found:</strong> ${data.template_binding.amplicon_count} ${(data.template_binding.amplicons || []).map((a) => `(${a.start_1based}–${a.end_1based}, ${a.size_bp} bp)`).join(" ")}</div>` : "";
          if (out) out.innerHTML = `<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px;">${cards}</div>${pairHtml}${ampHtml}<div style="font-size:12px;color:var(--text-muted);margin-top:6px;">${escHtml(data.tm_method_note || "")}</div>`;
        } catch (e) {
          if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
        }
      });
      document.getElementById("prmDesignBtn")?.addEventListener("click", async () => {
        const err = document.getElementById("prmError"); if (err) err.style.display = "none";
        const out = document.getElementById("prmOutput");
        try {
          const res = await fetch("/api/v1/dna/primers/design", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ template: getActiveOrInputSeq("prmTemplateInput"), na_mm: Number(document.getElementById("prmNaInput")?.value || 50) }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const rows = (data.candidates || []).map((c) => `<tr><td>#${c.rank}</td><td>${c.amplicon_size_bp} bp (${c.amplicon_start_1based}–${c.amplicon_end_1based})</td><td class="mono">${escHtml(c.forward.sequence)}</td><td class="mono">${escHtml(c.reverse.sequence)}</td><td>${c.forward.tm_salt_adjusted_c}/${c.reverse.tm_salt_adjusted_c}°C</td></tr>`).join("") || "<tr><td colspan='5'>No candidate pairs met constraints.</td></tr>";
          if (out) out.innerHTML = `<table class="data-table" style="width:100%;font-size:12.5px;"><thead><tr><th>Rank</th><th>Amplicon</th><th>Forward</th><th>Reverse</th><th>Tm (F/R)</th></tr></thead><tbody>${rows}</tbody></table><div style="font-size:12px;color:var(--text-muted);margin-top:6px;">${escHtml(data.note || "")}</div>`;
        } catch (e) {
          if (err) { err.style.display = "block"; err.textContent = e.message || String(e); }
        }
      });
      document.getElementById("clearPrimersBtn")?.addEventListener("click", () => {
        ["prmFwdInput", "prmRevInput", "prmTemplateInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
        const out = document.getElementById("prmOutput"); if (out) out.innerHTML = "";
        const err = document.getElementById("prmError"); if (err) err.style.display = "none";
      });

      function renderAnnotationTrack() {
        const wrap = document.getElementById("annotSvgWrap");
        if (!wrap) return;
        const zoom = Number(document.getElementById("annotZoomRange")?.value || 1);
        const feats = [];
        if (currentSequenceDetail && Array.isArray(currentSequenceDetail.orfs)) {
          currentSequenceDetail.orfs.forEach((o, i) => feats.push({ id: `ORF_${i + 1}`, type: "ORF", start: Math.min(o.start, o.end), end: Math.max(o.start, o.end), strand: o.strand, color: o.strand === "+" ? "#2563eb" : "#ea580c" }));
        }
        lastRestrictionCuts.forEach((c) => feats.push({ id: c.enzyme, type: "Cut", start: c.cut_position_1based, end: c.cut_position_1based, strand: ".", color: "#dc2626" }));
        (window.__sutraLoadedAnnotations || []).forEach((a) => feats.push({ id: a.id || a.type, type: a.type || "annot", start: a.start_1based || 1, end: a.end_1based || 1, strand: a.strand || ".", color: "#7c3aed" }));
        const maxLen = Math.max(
          currentSequenceDetail?.length || 0,
          ...feats.map((f) => f.end),
          120
        );
        if (annotCircular) {
          const cx = 180, cy = 140, r = 95;
          const arcs = feats.slice(0, 40).map((f, idx) => {
            const a1 = ((f.start / maxLen) * Math.PI * 2) - Math.PI / 2;
            const a2 = ((Math.max(f.end, f.start + maxLen * 0.01) / maxLen) * Math.PI * 2) - Math.PI / 2;
            const rr = r + (idx % 3) * 10 - 10;
            const x1 = cx + rr * Math.cos(a1), y1 = cy + rr * Math.sin(a1);
            const x2 = cx + rr * Math.cos(a2), y2 = cy + rr * Math.sin(a2);
            const large = (a2 - a1) > Math.PI ? 1 : 0;
            return `<path class="annot-feat" data-fidx="${idx}" d="M ${x1.toFixed(1)} ${y1.toFixed(1)} A ${rr} ${rr} 0 ${large} 1 ${x2.toFixed(1)} ${y2.toFixed(1)}" stroke="${f.color}" stroke-width="6" fill="none" style="cursor:pointer;"><title>${escHtml(f.type)}: ${escHtml(f.id)} (${f.start}–${f.end})</title></path>`;
          }).join("");
          wrap.innerHTML = `<svg viewBox="0 0 360 280" width="360" style="display:block;margin:0 auto;">
            <circle cx="${cx}" cy="${cy}" r="${r}" stroke="#94a3b8" stroke-width="2" fill="none"/>
            <text x="${cx}" y="${cy}" text-anchor="middle" font-size="11" font-weight="700" fill="#0f172a">${maxLen} bp</text>
            <text x="${cx}" y="${cy + 14}" text-anchor="middle" font-size="9" fill="#64748b">Circular Map (${feats.length} features)</text>${arcs}</svg>`;
        } else {
          const w = Math.round(760 * zoom);
          const sorted = [...feats].sort((a, b) => a.start - b.start);
          const ends = [];
          const placed = sorted.map((f) => {
            let l = ends.findIndex((ep) => f.start > ep + Math.max(1, maxLen * 0.006));
            if (l === -1) { l = ends.length; ends.push(f.end); } else { ends[l] = f.end; }
            return { f, l };
          });
          const h = Math.max(120, 48 + ends.length * 22);
          const rects = placed.map(({ f, l }, idx) => {
            const x = 30 + (f.start / maxLen) * (w - 60);
            const fw = Math.max(4, ((f.end - f.start + 1) / maxLen) * (w - 60));
            const y = 34 + l * 22;
            return `<rect class="annot-feat" data-fidx="${idx}" x="${x.toFixed(1)}" y="${y}" width="${fw.toFixed(1)}" height="14" rx="3" fill="${f.color}" style="cursor:pointer;"><title>${escHtml(f.type)}: ${escHtml(f.id)} (${f.start}–${f.end})</title></rect>`;
          }).join("");
          wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
            <line x1="30" y1="20" x2="${w - 30}" y2="20" stroke="#334155" stroke-width="2"/>
            <text x="30" y="13" font-size="9" fill="#475569">1 bp</text>
            <text x="${w - 30}" y="13" font-size="9" text-anchor="end" fill="#475569">${maxLen} bp (${feats.length} features)</text>${rects}</svg>`;
        }
        wrap.querySelectorAll(".annot-feat").forEach((el) => {
          el.addEventListener("click", () => {
            const f = feats[Number(el.getAttribute("data-fidx"))];
            const insp = document.getElementById("annotFeatureInspector");
            if (f && insp) insp.textContent = `${f.type}: ${f.id} (${f.start}–${f.end}, strand ${f.strand})`;
          });
        });
      }
      window.__sutraRefreshAnnotTrack = renderAnnotationTrack;
      document.getElementById("annotRenderBtn")?.addEventListener("click", renderAnnotationTrack);
      document.getElementById("annotToggleCircularBtn")?.addEventListener("click", () => { annotCircular = !annotCircular; renderAnnotationTrack(); });
      document.getElementById("annotZoomRange")?.addEventListener("input", renderAnnotationTrack);
      document.getElementById("clearAnnotBtn")?.addEventListener("click", () => {
        window.__sutraLoadedAnnotations = [];
        lastRestrictionCuts = [];
        const wrap = document.getElementById("annotSvgWrap"); if (wrap) wrap.innerHTML = "";
        const insp = document.getElementById("annotFeatureInspector"); if (insp) insp.textContent = "Cleared.";
      });

      // Phylogenetic Tree (UPGMA / NJ dendrogram inside Reports -> MSA)
      let phyloTreeRoot = null;
      let phyloZoom = 1.0;
      const phyloCollapsed = new Set();

      function renderTreeSvg(root) {
        if (!root) return "";
        const leaves = [];
        const nodeIds = new WeakMap();
        let nextId = 1;
        function assignIds(n) { nodeIds.set(n, nextId++); (n.children || []).forEach(assignIds); }
        assignIds(root);
        function countLeaves(n) {
          if (!n.children || !n.children.length || phyloCollapsed.has(nodeIds.get(n))) return 1;
          return n.children.reduce((s, c) => s + countLeaves(c), 0);
        }
        (function walk(n, d) {
          const nid = nodeIds.get(n);
          if (!n.children || !n.children.length || phyloCollapsed.has(nid)) {
            leaves.push({ n, d, collapsed: phyloCollapsed.has(nid), count: countLeaves(n), nid });
            return;
          }
          n.children.forEach((c) => walk(c, d + (c.branch_length || 0.05)));
        })(root, 0);
        const maxD = Math.max(0.01, ...leaves.map((l) => l.d));
        const baseW = 540, rowH = 26, h = Math.max(120, leaves.length * rowH + 34);
        const leafY = new Map();
        leaves.forEach((l, i) => leafY.set(l.n, 24 + i * rowH));
        const lines = [];
        const texts = [];
        const nodes = [];
        function draw(n, xParent, distHere, brLen) {
          const nid = nodeIds.get(n);
          const x = 28 + (distHere / maxD) * 320;
          const isLeaf = !n.children || !n.children.length;
          const isCol = phyloCollapsed.has(nid);
          if (isLeaf || isCol) {
            const y = leafY.get(n);
            if (xParent !== null) {
              lines.push(`<line x1="${xParent.toFixed(1)}" y1="${y}" x2="${x.toFixed(1)}" y2="${y}" stroke="${isCol ? "#7c3aed" : "#2563eb"}" stroke-width="2"/>`);
              if (brLen > 0) texts.push(`<text x="${((xParent + x) / 2).toFixed(1)}" y="${(y - 3).toFixed(1)}" font-size="8.5" text-anchor="middle" fill="#64748b">${brLen.toFixed(3)}</text>`);
            }
            if (isCol) {
              nodes.push(`<polygon class="phylo-node" data-nid="${nid}" points="${x.toFixed(1)},${y} ${(x + 12).toFixed(1)},${y - 7} ${(x + 12).toFixed(1)},${y + 7}" fill="#7c3aed" style="cursor:pointer;"><title>Click to expand clade</title></polygon>`);
              texts.push(`<text x="${(x + 18).toFixed(1)}" y="${y + 4}" font-size="11" fill="#5b21b6" font-weight="600">Collapsed clade (${distHere.toFixed(3)})</text>`);
            } else {
              texts.push(`<text x="${(x + 6).toFixed(1)}" y="${y + 4}" font-size="11" fill="#0f172a">${escHtml(n.name)} (${distHere.toFixed(3)})</text>`);
            }
            return y;
          }
          const ys = n.children.map((c) => draw(c, x, distHere + (c.branch_length || 0.01), Number(c.branch_length || 0.01)));
          const yMin = Math.min(...ys), yMax = Math.max(...ys), yMid = (yMin + yMax) / 2;
          lines.push(`<line x1="${x.toFixed(1)}" y1="${yMin}" x2="${x.toFixed(1)}" y2="${yMax}" stroke="#2563eb" stroke-width="2"/>`);
          if (xParent !== null) {
            lines.push(`<line x1="${xParent.toFixed(1)}" y1="${yMid}" x2="${x.toFixed(1)}" y2="${yMid}" stroke="#2563eb" stroke-width="2"/>`);
            if (brLen > 0) texts.push(`<text x="${((xParent + x) / 2).toFixed(1)}" y="${(yMid - 3).toFixed(1)}" font-size="8.5" text-anchor="middle" fill="#64748b">${brLen.toFixed(3)}</text>`);
          }
          nodes.push(`<circle class="phylo-node" data-nid="${nid}" cx="${x.toFixed(1)}" cy="${yMid.toFixed(1)}" r="4.5" fill="#1d4ed8" stroke="#fff" stroke-width="1.2" style="cursor:pointer;"><title>Click to collapse/expand clade</title></circle>`);
          return yMid;
        }
        draw(root, null, 0, 0);
        const dispW = Math.round(baseW * phyloZoom);
        return `<svg viewBox="0 0 ${baseW} ${h}" width="${dispW}" style="max-width:none;background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;">${lines.join("")}${nodes.join("")}${texts.join("")}</svg>`;
      }
      function rerenderPhyloBox(disclaimer) {
        const out = document.getElementById("phyloOutput");
        if (!out || !phyloTreeRoot) return;
        out.innerHTML = `${renderTreeSvg(phyloTreeRoot)}<div class="mono" style="margin-top:6px;font-size:12.5px;background:var(--studio-surface-alt);padding:6px 8px;border:1px solid var(--studio-border-strong);border-radius:6px;overflow-x:auto;">${escHtml(lastNewick)}</div><div style="font-size:12px;color:var(--text-muted);margin-top:4px;">Click internal blue nodes to collapse/expand clades. Zoom: ${Math.round(phyloZoom * 100)}%. ${escHtml(disclaimer || "")}</div>`;
        out.querySelectorAll(".phylo-node").forEach((el) => {
          el.addEventListener("click", () => {
            const nid = Number(el.getAttribute("data-nid"));
            if (phyloCollapsed.has(nid)) phyloCollapsed.delete(nid);
            else phyloCollapsed.add(nid);
            rerenderPhyloBox(disclaimer);
          });
        });
      }
      let lastPhyloDisclaimer = "";
      document.getElementById("phyloZoomInBtn")?.addEventListener("click", () => { phyloZoom = Math.min(2.5, phyloZoom + 0.25); rerenderPhyloBox(lastPhyloDisclaimer); });
      document.getElementById("phyloZoomOutBtn")?.addEventListener("click", () => { phyloZoom = Math.max(0.5, phyloZoom - 0.25); rerenderPhyloBox(lastPhyloDisclaimer); });
      document.getElementById("phyloZoomResetBtn")?.addEventListener("click", () => { phyloZoom = 1.0; phyloCollapsed.clear(); rerenderPhyloBox(lastPhyloDisclaimer); });
      document.getElementById("phyloBuildBtn")?.addEventListener("click", async () => {
        const out = document.getElementById("phyloOutput");
        const dlBtn = document.getElementById("phyloDownloadBtn");
        const raw = (document.getElementById("msaFastaInput")?.value || "").trim();
        const seqs = [];
        let curId = null, curBuf = [];
        raw.split(/\r?\n/).forEach((ln) => {
          const t = ln.trim();
          if (!t) return;
          if (t.startsWith(">")) {
            if (curId !== null) seqs.push({ id: curId, sequence: curBuf.join("") });
            curId = t.slice(1).trim().split(/\s+/)[0] || `SEQ_${seqs.length + 1}`;
            curBuf = [];
          } else { curBuf.push(t); }
        });
        if (curId !== null) seqs.push({ id: curId, sequence: curBuf.join("") });
        try {
          const res = await fetch("/api/v1/compare/phylo", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              sequences: seqs,
              method: document.getElementById("phyloMethodSelect")?.value || "upgma",
              distance_model: document.getElementById("phyloModelSelect")?.value || "p_distance",
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          lastNewick = data.newick || "";
          phyloTreeRoot = data.tree;
          lastPhyloDisclaimer = data.disclaimer || "";
          phyloCollapsed.clear();
          phyloZoom = 1.0;
          if (dlBtn) dlBtn.style.display = "inline-block";
          rerenderPhyloBox(lastPhyloDisclaimer);
        } catch (e) {
          if (out) out.innerHTML = `<div class="error-msg">${escHtml(e.message || String(e))}</div>`;
        }
      });
      document.getElementById("phyloDownloadBtn")?.addEventListener("click", () => {
        if (!lastNewick) return;
        const blob = new Blob([lastNewick + "\n"], { type: "text/plain" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "sutra_tree.nwk";
        a.click();
      });
    }

    initMolecularBenchPhylo();

    // =========================================================================
    // M-UNIFIED-UX-SYNC (v0.21.0): Home, Projects, Inspector, Ctrl+K & 3D Sync
    // =========================================================================
    function initUnifiedUxSync() {
      // 1. Grouped navigation filter chips
      document.querySelectorAll(".nav-group-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
          const grp = chip.getAttribute("data-nav-group");
          document.querySelectorAll(".nav-group-chip").forEach((c) => c.classList.toggle("active", c === chip));
          document.querySelectorAll(".main-nav .nav-btn").forEach((b) => {
            b.style.display = (grp === "all" || b.getAttribute("data-group") === grp) ? "" : "none";
          });
        });
      });

      // 2. Home dashboard quick-action cards & summary loaders
      document.querySelectorAll("[data-home-go]").forEach((btn) => {
        btn.addEventListener("click", () => switchView(btn.getAttribute("data-home-go")));
      });
      async function refreshHomeDashboard() {
        const pBox = document.getElementById("homeRecentProjects");
        const hBox = document.getElementById("homeRecentHistory");
        try {
          const rp = await fetch("/api/v1/projects?limit=5");
          if (rp.ok && pBox) {
            const d = await rp.json();
            const list = d.projects || [];
            pBox.innerHTML = list.length
              ? list.map((p) => `<div style="padding:4px 0;border-bottom:1px solid #f1f5f9;"><strong>${escHtml(p.name)}</strong> <span style="color:var(--text-muted);">(${(p.snapshots || []).length} snapshots)</span></div>`).join("")
              : "No saved projects yet — open <strong>Projects</strong> to create one.";
          }
        } catch (_) {}
        try {
          const rh = await fetch("/api/v1/history?limit=5");
          if (rh.ok && hBox) {
            const d = await rh.json();
            const list = d.entries || d.items || [];
            hBox.innerHTML = list.length
              ? list.slice(0, 5).map((h) => `<div style="padding:4px 0;border-bottom:1px solid #f1f5f9;"><code>${escHtml(h.provider || "")}</code> ${escHtml(h.query || h.accession || "")}</div>`).join("")
              : "No fetch history yet.";
          }
        } catch (_) {}
      }
      document.getElementById("clearHomeBtn")?.addEventListener("click", refreshHomeDashboard);
      document.getElementById("homeOpenCmdBtn")?.addEventListener("click", () => openCmdPalette());

      // 3. Universal Inspector Slide-Over Drawer + Trace helper
      function traceInSutra(query) {
        const q = String(query || "").trim() || "insulin";
        switchView("pathways");
        const storyTab = document.querySelector('#kgSubNavBar [data-kg-sub="story"]');
        if (storyTab) storyTab.click();
        const storyIn = document.getElementById("kgStoryQuery");
        if (storyIn) storyIn.value = q;
        const storyBtn = document.getElementById("kgStoryRunBtn");
        if (storyBtn) storyBtn.click();
      }
      window.__sutraTraceInGraph = traceInSutra;

      const drawer = document.getElementById("sutraInspectorDrawer");
      const inspType = document.getElementById("inspectorEntityType");
      const inspBody = document.getElementById("inspectorBody");
      function openInspector(obj) {
        if (!drawer) return;
        drawer.classList.add("open");
        if (!obj) return;
        if (inspType) inspType.textContent = String(obj.type || "object").replace(/_/g, " ");
        if (inspBody) {
          const valRows = Object.entries(obj.values || {}).map(([k, v]) => `<tr><th style="text-align:left;padding:4px;color:var(--text-muted);">${escHtml(k)}</th><td style="padding:4px;" class="mono">${escHtml(String(v))}</td></tr>`).join("");
          const actions = Array.isArray(obj.actions) ? obj.actions.slice() : [];
          const hasTraceAction = actions.some((a) => a && (a.traceQuery || /trace in/i.test(a.label || "")));
          if (!hasTraceAction && (obj.traceQuery || obj.identity)) {
            actions.push({ label: "Trace in SŪTRA", traceQuery: obj.traceQuery || obj.identity });
          }
          const actBtns = actions.map((a, idx) => `<button type="button" class="export-btn insp-act-btn" data-act-idx="${idx}" style="margin-right:6px;margin-top:6px;">${escHtml(a.label)}</button>`).join("");
          inspBody.innerHTML = `<div style="font-size:15px;font-weight:700;color:var(--text-primary);margin-bottom:6px;">${escHtml(obj.identity || "")}</div>
            <div style="margin-bottom:8px;"><span class="prov-badge prov-computed">${escHtml(obj.provenance || "computed")}</span></div>
            <table style="width:100%;border-collapse:collapse;font-size:12.5px;margin-bottom:10px;">${valRows}</table>
            <div>${actBtns}</div>`;
          inspBody.querySelectorAll(".insp-act-btn").forEach((b) => {
            b.addEventListener("click", () => {
              const a = actions[Number(b.getAttribute("data-act-idx"))];
              if (!a) return;
              if (a.traceQuery) {
                drawer.classList.remove("open");
                traceInSutra(a.traceQuery);
              } else if (a.view) {
                switchView(a.view);
              }
            });
          });
        }
      }
      window.__sutraOpenInspector = openInspector;
      document.getElementById("openInspectorBtn")?.addEventListener("click", () => drawer?.classList.toggle("open"));
      document.getElementById("closeInspectorBtn")?.addEventListener("click", () => drawer?.classList.remove("open"));

      // 4. True Bidirectional Sequence <-> Structure 3D Residue Sync
      window.__sutraFocus3dResidue = (resPos, aaLetter, ref) => {
        if (!structViewer) return;
        try {
          // Preserve active representation style — never override cartoon/stick/cylinder to sphere!
          const chain = (structActiveSelection && structActiveSelection.chain) || "A";
          applyStructStyle(chain, resPos);
          structViewer.zoomTo({ chain, resi: resPos }, 250);
          structViewer.render();
        } catch (_) {}
      };
      window.__sutraOn3dResiduePick = (chain, resseq, resname, atomName, elem) => {
        if (resseq != null) {
          const strip = document.getElementById("protResidueStrip");
          if (strip) {
            strip.querySelectorAll(".prot-residue-btn.selected").forEach((el) => el.classList.remove("selected"));
            const match = strip.querySelector(`[data-res-pos="${resseq}"]`);
            if (match) match.classList.add("selected");
          }
        }
        openInspector({
          type: "structure_residue",
          identity: `${chain}:${resname}${resseq ?? ""} (${atomName || elem})`,
          values: { Chain: chain, Residue: `${resname} ${resseq ?? "—"}`, Atom: atomName || "—", Element: elem || "—", Sync: "2-way Sequence ↔ 3D (active style preserved)" },
          provenance: "database_retrieved / experimental",
          actions: [{ label: "Inspect in Protein Explorer", view: "protein" }],
        });
      };

      // 5. Ctrl+K / Cmd+K Quick Jump Command & Suggestion Palette (v1.4.1)
      const palette = document.getElementById("sutraCmdPalette");
      const cmdIn = document.getElementById("cmdPaletteInput");
      const cmdRes = document.getElementById("cmdPaletteResults");
      const cmdSpinner = document.getElementById("cmdPaletteSpinner");
      const cmdCount = document.getElementById("cmdPaletteCount");
      const cmdNote = document.getElementById("cmdPaletteHydrateNote");
      let lastFocusBeforeOverlay = null;
      let cmdHydrated = false;
      let cmdHydrating = false;
      let cmdActiveIdx = 0;
      let cmdCurrentItems = [];
      let cmdIndexedItems = [];
      let cmdRecentItems = [];

      function clickSubTab(selector) {
        const el = document.querySelector(selector);
        if (el) el.click();
      }
      function runAskFromPalette(question) {
        switchView("reports");
        clickSubTab('#repSubNavBar [data-rep-sub="assistant"]');
        const qEl = document.getElementById("asstQuestionInput");
        if (qEl) qEl.value = question;
        document.getElementById("asstAskBtn")?.click();
      }
      function runDbSearchFromPalette(query) {
        switchView("databases");
        const uIn = document.getElementById("univSearchInput");
        if (uIn) uIn.value = query;
        document.getElementById("univSearchBtn")?.click();
      }
      function runKgSearchFromPalette(query) {
        switchView("pathways");
        clickSubTab('#kgSubNavBar [data-kg-sub="search"]');
        const kIn = document.getElementById("kgSearchInput");
        if (kIn) kIn.value = query;
        document.getElementById("kgSearchBtn")?.click();
      }

      const cmdQuickActions = [
        {
          id: "qa-insulin-ncbi", icon: "INS", group: "Start Here / Quick Actions", tag: "Action",
          label: "Load Human Insulin (NM_000207.3)",
          subtitle: "Fetch human INS mRNA from NCBI into Sequence Analysis",
          keywords: "insulin nm_000207 mrna ncbi fetch starter demo",
          run: () => {
            switchView("databases");
            const el = document.getElementById("dbNcbiInput");
            if (el) el.value = "NM_000207.3";
            document.getElementById("dbNcbiFetchBtn")?.click();
          },
        },
        {
          id: "qa-ins-compare", icon: "CMP", group: "Start Here / Quick Actions", tag: "Action",
          label: "Human vs Mouse Insulin Compare",
          subtitle: "Load preproinsulin pair with dot-plot & 4INS context",
          keywords: "compare human mouse insulin dotplot 4ins preset",
          run: () => {
            switchView("compare");
            document.getElementById("ucInsulinPresetBtn")?.click();
          },
        },
        {
          id: "qa-uv-damage", icon: "UV", group: "Start Here / Quick Actions", tag: "Action",
          label: "Simulate UV Damage & Repair",
          subtitle: "Introduce pyrimidine dimers on INS CDS and preview NER",
          keywords: "uv damage repair dimer ner simulation insulin",
          run: () => {
            switchView("damage");
            document.getElementById("dmgLoadInsulinBtn")?.click();
            const tSel = document.getElementById("dmgTypeSelect");
            if (tSel) tSel.value = "uv_pyrimidine_dimer";
            document.getElementById("dmgRunBtn")?.click();
          },
        },
        {
          id: "qa-1ehz", icon: "3D", group: "Start Here / Quick Actions", tag: "3D PDB",
          label: "Open 1EHZ tRNA in 3D",
          subtitle: "Fetch yeast phenylalanine tRNA crystal structure from RCSB",
          keywords: "1ehz trna rna 3d structure pdb",
          run: () => {
            switchView("structure");
            const b = document.querySelector('.struct-live-pdb-btn[data-pdb="1EHZ"]');
            if (b) b.click();
          },
        },
        {
          id: "qa-4ins", icon: "3D", group: "Start Here / Quick Actions", tag: "3D PDB",
          label: "Open 4INS Insulin in 3D",
          subtitle: "Fetch porcine/insulin hexamer structure with zinc ions",
          keywords: "4ins insulin zinc protein 3d structure pdb",
          run: () => {
            switchView("structure");
            const b = document.querySelector('.struct-live-pdb-btn[data-pdb="4INS"]');
            if (b) b.click();
          },
        },
        {
          id: "qa-sample-report", icon: "RPT", group: "Start Here / Quick Actions", tag: "Report",
          label: "Generate Sample Report Bundle",
          subtitle: "Build starter insulin report workflow in Report Center",
          keywords: "report bundle export markdown html pdf insulin sample",
          run: () => {
            switchView("reports");
            clickSubTab('#repSubNavBar [data-rep-sub="center"]');
            document.getElementById("repLoadBundleBtn")?.click();
          },
        },
        {
          id: "qa-omics-demo", icon: "STA", group: "Start Here / Quick Actions", tag: "Demo",
          label: "Open Stats & Omics Demo",
          subtitle: "Load synthetic expression matrix for PCA, volcano & heatmap",
          keywords: "stats omics pca volcano heatmap fdr demo synthetic",
          run: () => {
            switchView("reports");
            clickSubTab('#repSubNavBar [data-rep-sub="stats"]');
            document.getElementById("omicsLoadDemoBtn")?.click();
          },
        },
        {
          id: "qa-toggle-theme", icon: "THM", group: "Start Here / Quick Actions", tag: "UI",
          label: "Toggle Light/Dark Theme",
          subtitle: "Switch between Light and Dark contrast themes (saved locally)",
          keywords: "theme dark light mode contrast appearance toggle",
          run: () => {
            if (typeof window.__sutraToggleTheme === "function") {
              window.__sutraToggleTheme();
            }
          },
        },
        {
          id: "qa-insulin-tour", icon: "TUR", group: "Start Here / Quick Actions", tag: "Tour",
          label: "Start Guided Insulin Tour",
          subtitle: "Open the 60-second 6-step Insulin Biological Thread tour on Home",
          keywords: "guided tour walkthrough onboarding insulin start tutorial",
          run: () => {
            if (typeof window.__sutraStartInsulinTour === "function") {
              window.__sutraStartInsulinTour();
            }
          },
        },
      ];

      const cmdQueryChips = [
        "DNA repair pathways",
        "charged to nonpolar mutation",
        "mitochondrial genetic code",
        "trace insulin",
        "glycolysis ATP",
      ];

      const cmdModules = [
        // Explore
        { icon: "HM", group: "Explore", tag: "View", label: "Home Dashboard", subtitle: "Workspace overview, 3D drop zone & recent activity", keywords: "home dashboard start overview", run: () => switchView("home") },
        { icon: "CL", group: "Explore", tag: "View", label: "Cell & Organism Explorer", subtitle: "Interactive prokaryote, animal & plant cells + organisms", keywords: "cell organism organelle biology eukaryote prokaryote", run: () => switchView("biology") },
        { icon: "CD", group: "Explore", tag: "View", label: "Codon Explorer", subtitle: "64-codon table, genetic codes & amino acid properties", keywords: "codon table genetic code amino acid translation", run: () => switchView("codons") },
        { icon: "3D", group: "Explore", tag: "View", label: "Structure 3D", subtitle: "PDB/mmCIF/SDF viewer, binding contacts & sequence sync", keywords: "structure 3d pdb mmcif sdf mol 3dmol ligand contacts", run: () => switchView("structure") },
        { icon: "PW", group: "Explore", tag: "View", label: "Pathways & Knowledge Graph", subtitle: "Curated reactions, graph trace & Biological Story", keywords: "pathway graph trace story search knowledge", run: () => switchView("pathways") },
        { icon: "ST", group: "Explore", tag: "Sub-tab", label: "Biological Story Tracer", subtitle: "Trace organism -> gene -> protein -> pathway links", keywords: "story trace insulin path biology", run: () => { switchView("pathways"); clickSubTab('#kgSubNavBar [data-kg-sub="story"]'); } },
        // Analyze
        { icon: "SA", group: "Analyze", tag: "View", label: "Sequence Analysis", subtitle: "DNA/RNA composition, ORFs, codons & reverse complement", keywords: "sequence dna rna composition gc tm analyze", run: () => switchView("analysis") },
        { icon: "OF", group: "Analyze", tag: "Sub-tab", label: "ORF Explorer", subtitle: "Six-frame ATG->stop open reading frame scanner", keywords: "orf open reading frame six frame start stop", run: () => { switchView("analysis"); clickSubTab("#tabBtnOrfs"); } },
        { icon: "RE", group: "Analyze", tag: "Sub-tab", label: "Restriction & Virtual Gel", subtitle: "Enzyme digest, overhangs & agarose gel simulation", keywords: "restriction enzyme digest gel cut site ecori bamhi hindiii", run: () => { switchView("analysis"); clickSubTab("#tabBtnRestriction"); } },
        { icon: "PR", group: "Analyze", tag: "Sub-tab", label: "Primer Lab", subtitle: "Primer GC%, salt-adjusted/Wallace Tm, dimer & hairpin checks", keywords: "primer pcr tm wallace salt hairpin dimer", run: () => { switchView("analysis"); clickSubTab("#tabBtnPrimers"); } },
        { icon: "MF", group: "Analyze", tag: "Sub-tab", label: "Motif Lab", subtitle: "IUPAC/regex DNA motifs, CpG islands & tandem repeats", keywords: "motif tata kozak cpg repeat iupac regex", run: () => { switchView("analysis"); clickSubTab("#tabBtnMotifs"); } },
        { icon: "CP", group: "Analyze", tag: "View", label: "Universal Compare", subtitle: "Pairwise alignment, dot-plot SVG, phylogeny & file diff", keywords: "compare alignment dotplot phylogeny upgma nj tree", run: () => switchView("compare") },
        { icon: "PT", group: "Analyze", tag: "View", label: "Protein Explorer", subtitle: "Residue chemistry, PROSITE motifs & Kyte-Doolittle hydropathy", keywords: "protein amino acid hydropathy tm motif isoelectric", run: () => switchView("protein") },
        // Simulate
        { icon: "RN", group: "Simulate", tag: "View", label: "Central Dogma / RNA", subtitle: "Transcription, replication fork, splicing & ncRNA", keywords: "rna transcription central dogma replication splicing ncrna", run: () => switchView("rna") },
        { icon: "RP", group: "Simulate", tag: "Sub-tab", label: "Replication Fork", subtitle: "Leading/lagging strand & Okazaki fragment simulator", keywords: "replication fork helicase okazaki leading lagging", run: () => { switchView("rna"); clickSubTab('#rnaSubNavBar [data-rna-sub="replication"]'); } },
        { icon: "SP", group: "Simulate", tag: "Sub-tab", label: "Splicing & Isoforms", subtitle: "GT-AG intron removal & alternative exon assembly", keywords: "splicing intron exon isoform mrna", run: () => { switchView("rna"); clickSubTab('#rnaSubNavBar [data-rna-sub="splicing"]'); } },
        { icon: "NC", group: "Simulate", tag: "Sub-tab", label: "ncRNA Explorer", subtitle: "Catalog of tRNA, rRNA, miRNA, snRNA & lncRNA classes", keywords: "ncrna trna rrna mirna snrna lncrna", run: () => { switchView("rna"); clickSubTab('#rnaSubNavBar [data-rna-sub="ncrna"]'); } },
        { icon: "MU", group: "Simulate", tag: "View", label: "Mutation Lab", subtitle: "Point, indel & frameshift impact with chemistry deltas", keywords: "mutation snp missense nonsense silent frameshift indel", run: () => switchView("mutation") },
        { icon: "DM", group: "Simulate", tag: "View", label: "Damage & Repair Lab", subtitle: "UV dimers, deamination, oxidation & BER/NER/MMR/DSB repair", keywords: "damage repair uv dimer ber ner mmr dsb lesion", run: () => switchView("damage") },
        // Data & Projects
        { icon: "DB", group: "Data & Projects", tag: "View", label: "Databases", subtitle: "NCBI, UniProt, RCSB PDB & Universal Search", keywords: "database ncbi uniprot rcsb pdb alphafold ensembl pubchem search", run: () => switchView("databases") },
        { icon: "PJ", group: "Data & Projects", tag: "View", label: "Projects Manager", subtitle: "Save study snapshots, tags & .sutra.zip/.tar.gz archives", keywords: "project workspace archive snapshot zip tar export import", run: () => switchView("projects") },
        { icon: "HS", group: "Data & Projects", tag: "View", label: "Fetch History & Run Versions", subtitle: "Audit fetched accessions & diff v1->v2->v3 analysis runs", keywords: "history versions diff lineage runs audit", run: () => switchView("history") },
        { icon: "LB", group: "Data & Projects", tag: "View", label: "Data Library", subtitle: "Local SQLite library of imported & fetched datasets", keywords: "library dataset fasta json import export", run: () => switchView("library") },
        // Reports
        { icon: "RP", group: "Reports", tag: "View", label: "Report Center", subtitle: "Export reproducible MD, HTML, PDF, JSON, CSV, TSV & R", keywords: "report export markdown html pdf csv json reproducibility", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="center"]'); } },
        { icon: "QC", group: "Reports", tag: "Sub-tab", label: "Read QC & Formats", subtitle: "FASTQ Phred QC, GenBank/EMBL/GFF3/BED/VCF conversion", keywords: "fastq qc read format genbank embl gff3 bed vcf phred", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="formats"]'); } },
        { icon: "WF", group: "Reports", tag: "Sub-tab", label: "Workflow Builder", subtitle: "Save, duplicate, rerun & import/export multi-step pipelines", keywords: "workflow pipeline crud save rerun import export", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="workflows"]'); } },
        { icon: "AS", group: "Reports", tag: "Sub-tab", label: "Ask SŪTRA Assistant", subtitle: "Deterministic grounded Q&A linked to active sequence & KG", keywords: "assistant ask sutra question qa grounded help", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="assistant"]'); } },
        { icon: "MS", group: "Reports", tag: "Sub-tab", label: "Multi-Seq Conservation", subtitle: "Consensus, Shannon entropy & conserved regions across FASTA", keywords: "msa conservation consensus entropy multiseq", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="msa"]'); } },
        { icon: "BM", group: "Reports", tag: "Sub-tab", label: "Benchmark & R Bridge", subtitle: "Runtime/memory benchmark & runnable external .R templates", keywords: "benchmark r rscript template performance", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="benchmark"]'); } },
        { icon: "OM", group: "Reports", tag: "Sub-tab", label: "Stats & Omics", subtitle: "Welch t-test, OLS, PCA, k-means, BH-FDR volcano & heatmap", keywords: "stats omics pca volcano heatmap fdr regression ttest", run: () => { switchView("reports"); clickSubTab('#repSubNavBar [data-rep-sub="stats"]'); } },
      ];

      function buildContinueItems() {
        const items = [];
        if (currentSequenceDetail && (currentSequenceDetail.sequence_id || currentSequenceDetail.sequence)) {
          const sid = currentSequenceDetail.sequence_id || "Active sequence";
          const len = currentSequenceDetail.length || (currentSequenceDetail.sequence || "").length;
          items.push({
            icon: "SEQ", group: "Continue / Recent", tag: "Active",
            label: `Active Sequence: ${sid}`,
            subtitle: `${len} nt loaded — jump back to Sequence Analysis`,
            keywords: `active sequence ${sid}`,
            run: () => switchView("analysis"),
          });
        }
        if (typeof lastStructData !== "undefined" && lastStructData) {
          const stName = lastStructData.pdb_id || lastStructData.source_name || lastStructData.title || lastStructData.filename || "Loaded Structure";
          items.push({
            icon: "3D", group: "Continue / Recent", tag: "Active",
            label: `Active 3D Structure: ${stName}`,
            subtitle: "Return to interactive Structure 3D viewport",
            keywords: `active structure 3d ${stName}`,
            run: () => switchView("structure"),
          });
        }
        cmdRecentItems.forEach((r) => items.push(r));
        return items;
      }

      async function hydrateCmdIndexOnce() {
        if (cmdHydrated || cmdHydrating) return;
        cmdHydrating = true;
        if (cmdSpinner) cmdSpinner.style.display = "inline-block";
        if (cmdNote) { cmdNote.style.display = "none"; cmdNote.textContent = ""; }
        const endpoints = [
          { key: "organisms", url: `${API_URL}/api/v1/biology/organisms` },
          { key: "cell_animal", url: `${API_URL}/api/v1/biology/cells/animal` },
          { key: "cell_plant", url: `${API_URL}/api/v1/biology/cells/plant` },
          { key: "cell_prok", url: `${API_URL}/api/v1/biology/cells/prokaryote` },
          { key: "pathways", url: `${API_URL}/api/v1/knowledge/pathways` },
          { key: "enzymes", url: `${API_URL}/api/v1/dna/restriction/enzymes` },
          { key: "motifs", url: `${API_URL}/api/v1/dna/motifs/presets` },
          { key: "samples", url: `${API_URL}/api/v1/structure/samples` },
          { key: "projects", url: `${API_URL}/api/v1/projects?limit=15` },
          { key: "library", url: `${API_URL}/api/v1/library?limit=15` },
          { key: "history", url: `${API_URL}/api/v1/history?limit=6` },
        ];
        try {
          const settled = await Promise.allSettled(endpoints.map((ep) => fetchJsonCached(ep.url)));
          const byKey = {};
          let okCount = 0;
          settled.forEach((res, i) => {
            if (res.status === "fulfilled") {
              byKey[endpoints[i].key] = res.value;
              okCount += 1;
            }
          });
          const idx = [];
          const recents = [];
          const seenOrg = new Set();

          (byKey.organisms?.items || []).forEach((o) => {
            idx.push({
              icon: "ORG", group: "Indexed Reference Items", tag: "Organism",
              label: `${o.common_name || o.scientific_name} (${o.scientific_name})`,
              subtitle: o.genome_note || o.taxonomy || "Model organism profile",
              keywords: `organism ${o.id} ${o.common_name} ${o.scientific_name} ${o.taxonomy || ""}`,
              run: () => { switchView("biology"); clickSubTab('#bioSubNavBar [data-bio-sub="organisms"]'); },
            });
          });
          [["cell_animal", "animal"], ["cell_plant", "plant"], ["cell_prok", "prokaryote"]].forEach(([k, ct]) => {
            (byKey[k]?.organelles || []).forEach((og) => {
              const dedupKey = `${ct}:${og.id}`;
              if (seenOrg.has(dedupKey)) return;
              seenOrg.add(dedupKey);
              idx.push({
                icon: "OG", group: "Indexed Reference Items", tag: `Organelle (${ct})`,
                label: og.name,
                subtitle: og.role || "Cell compartment details",
                keywords: `organelle ${og.id} ${og.name} ${ct} ${(og.processes || []).join(" ")}`,
                run: () => { switchView("biology"); clickSubTab(`#bioSubNavBar [data-bio-sub="${ct}"]`); },
              });
            });
          });
          (byKey.pathways?.items || []).forEach((pw) => {
            idx.push({
              icon: "PW", group: "Indexed Reference Items", tag: "Pathway",
              label: pw.name,
              subtitle: pw.summary || `${pw.reaction_count || 0} reactions (${pw.compartment || ""})`,
              keywords: `pathway ${pw.id} ${pw.name} ${pw.category || ""} ${pw.compartment || ""}`,
              run: () => { switchView("pathways"); clickSubTab('#kgSubNavBar [data-kg-sub="pathways"]'); },
            });
          });
          (byKey.enzymes?.enzymes || []).forEach((ez) => {
            idx.push({
              icon: "RE", group: "Indexed Reference Items", tag: "Enzyme",
              label: `${ez.name} (${ez.recognition_site})`,
              subtitle: `${ez.overhang || "cut"} overhang · ${ez.site_length}-bp cutter`,
              keywords: `restriction enzyme ${ez.name} ${ez.recognition_site} ${ez.overhang || ""} digest`,
              run: () => {
                switchView("analysis");
                clickSubTab("#tabBtnRestriction");
                const rIn = document.getElementById("resEnzymesInput");
                if (rIn) rIn.value = ez.name;
              },
            });
          });
          (byKey.motifs?.presets || []).forEach((mp) => {
            idx.push({
              icon: "MF", group: "Indexed Reference Items", tag: "Motif",
              label: `${mp.name} (${mp.pattern})`,
              subtitle: mp.description || "Curated DNA motif preset",
              keywords: `motif preset ${mp.id} ${mp.name} ${mp.pattern} ${mp.category || ""}`,
              run: () => {
                switchView("analysis");
                clickSubTab("#tabBtnMotifs");
                const mIn = document.getElementById("motifPatternInput");
                if (mIn) mIn.value = mp.pattern;
              },
            });
          });
          (byKey.samples?.samples || []).forEach((sp) => {
            idx.push({
              icon: "3D", group: "Indexed Reference Items", tag: "Sample 3D",
              label: sp.label || sp.filename,
              subtitle: sp.note || `${sp.molecule_type || ""} (${sp.format || "pdb"}) offline sample`,
              keywords: `sample dataset structure 3d ${sp.id} ${sp.label} ${sp.molecule_type || ""}`,
              run: () => switchView("structure"),
            });
          });
          (byKey.projects?.projects || []).forEach((p, i) => {
            const pItem = {
              icon: "PJ", group: i < 3 ? "Continue / Recent" : "Indexed Reference Items", tag: "Project",
              label: p.name,
              subtitle: `${(p.snapshots || []).length} snapshot(s) · ${(p.tags || []).join(", ") || "saved project"}`,
              keywords: `project ${p.name} ${(p.tags || []).join(" ")} ${p.notes || ""}`,
              run: () => switchView("projects"),
            };
            if (i < 3) recents.push(pItem);
            idx.push(pItem);
          });
          (byKey.library?.items || []).forEach((li) => {
            idx.push({
              icon: "LB", group: "Indexed Reference Items", tag: "Library",
              label: li.label || li.accession || li.id,
              subtitle: `${li.data_type || "dataset"} · ${li.provider || li.source || "local"}`,
              keywords: `library dataset ${li.label || ""} ${li.accession || ""} ${li.provider || ""} ${(li.tags || []).join(" ")}`,
              run: () => switchView("library"),
            });
          });
          (byKey.history?.items || []).slice(0, 3).forEach((hi) => {
            recents.push({
              icon: "HS", group: "Continue / Recent", tag: "Recent",
              label: `${hi.provider || "fetch"}: ${hi.accession_or_query || hi.record_title || ""}`,
              subtitle: hi.record_title || hi.status || "Recent fetch history entry",
              keywords: `history ${hi.provider || ""} ${hi.accession_or_query || ""} ${hi.record_title || ""}`,
              run: () => switchView("history"),
            });
          });

          cmdIndexedItems = idx;
          cmdRecentItems = recents;
          cmdHydrated = okCount > 0;
          if (okCount === 0 && cmdNote) {
            cmdNote.textContent = "SŪTRA's local server is unreachable — showing offline navigation & quick actions.";
            cmdNote.style.display = "block";
          } else if (okCount < endpoints.length && cmdNote) {
            cmdNote.textContent = `Some catalogs could not be loaded (${okCount}/${endpoints.length} ready). Static actions remain available.`;
            cmdNote.style.display = "block";
          }
          if (palette?.classList.contains("open")) {
            renderCmdItems(cmdIn ? cmdIn.value : "");
          }
        } catch (err) {
          if (cmdNote) {
            cmdNote.textContent = formatApiError(err, API_URL);
            cmdNote.style.display = "block";
          }
        } finally {
          cmdHydrating = false;
          if (cmdSpinner) cmdSpinner.style.display = "none";
        }
      }

      function setActiveCmdIndex(nextIdx) {
        if (!cmdRes) return;
        const buttons = Array.from(cmdRes.querySelectorAll(".sutra-cmd-item"));
        if (!buttons.length) { cmdActiveIdx = -1; cmdIn?.removeAttribute("aria-activedescendant"); return; }
        const wrapped = ((nextIdx % buttons.length) + buttons.length) % buttons.length;
        cmdActiveIdx = wrapped;
        buttons.forEach((b, i) => {
          const isAct = i === wrapped;
          b.classList.toggle("active", isAct);
          b.setAttribute("aria-selected", isAct ? "true" : "false");
        });
        const actEl = buttons[wrapped];
        if (actEl) {
          cmdIn?.setAttribute("aria-activedescendant", actEl.id);
          actEl.scrollIntoView({ block: "nearest" });
        }
      }

      function renderCmdItemRow(item, idx) {
        const isAct = idx === cmdActiveIdx;
        return `<button type="button" id="cmdOpt_${idx}" role="option" aria-selected="${isAct ? "true" : "false"}" class="sutra-cmd-item${isAct ? " active" : ""}" data-cmd-idx="${idx}">
          <span class="sutra-cmd-item-main">
            <span class="sutra-cmd-icon" aria-hidden="true">${escHtml(item.icon || "•")}</span>
            <span class="sutra-cmd-item-text">
              <div class="sutra-cmd-title">${escHtml(item.label)}</div>
              ${item.subtitle ? `<div class="sutra-cmd-sub">${escHtml(item.subtitle)}</div>` : ""}
            </span>
          </span>
          <span class="sutra-cmd-tag">${escHtml(item.tag || item.group || "Jump")}</span>
        </button>`;
      }

      function scoreCmdMatch(item, tokens) {
        const title = (item.label || "").toLowerCase();
        const sub = (item.subtitle || "").toLowerCase();
        const kw = (item.keywords || "").toLowerCase();
        const grp = (item.group || "").toLowerCase();
        let score = 0;
        for (const tk of tokens) {
          if (title.startsWith(tk)) score += 10;
          else if (title.includes(tk)) score += 6;
          else if (kw.includes(tk)) score += 4;
          else if (sub.includes(tk) || grp.includes(tk)) score += 2;
          else return -1;
        }
        return score;
      }

      function renderCmdItems(rawQuery) {
        if (!cmdRes) return;
        const q = (rawQuery || "").trim();
        const ql = q.toLowerCase();
        const flat = [];
        let html = "";

        if (!ql) {
          // Empty state: crisp grouped sections
          const addSection = (title, list) => {
            if (!list.length) return;
            html += `<div class="sutra-cmd-group">${escHtml(title)}</div>`;
            list.forEach((it) => {
              html += renderCmdItemRow(it, flat.length);
              flat.push(it);
            });
          };
          addSection("Start Here / Quick Actions", cmdQuickActions);
          if (Array.isArray(window.__sutraExtraCmdItems) && window.__sutraExtraCmdItems.length) {
            addSection("Studio Controls & GFX", window.__sutraExtraCmdItems);
          }
          addSection("Continue / Recent", buildContinueItems());

          html += `<div class="sutra-cmd-group">Try Searching / Ask SŪTRA</div>`;
          html += `<div class="sutra-cmd-chips">${cmdQueryChips.map((chip) => `<button type="button" class="sutra-cmd-chip" data-cmd-chip="${escHtml(chip)}">${escHtml(chip)}</button>`).join("")}</div>`;

          const modGroups = ["Explore", "Analyze", "Simulate", "Data & Projects", "Reports"];
          modGroups.forEach((mg) => {
            addSection(`Jump to Module · ${mg}`, cmdModules.filter((m) => m.group === mg));
          });

          const refPreview = cmdIndexedItems.slice(0, 24);
          if (refPreview.length) {
            addSection(`Indexed Reference Items (${cmdIndexedItems.length} ready — type to filter all)`, refPreview);
          } else if (cmdHydrating) {
            html += `<div class="sutra-cmd-group">Indexed Reference Items</div><div style="padding:10px 14px;font-size:12.5px;color:var(--text-muted);">Indexing organisms, organelles, pathways, enzymes &amp; projects…</div>`;
          }
        } else {
          const tokens = ql.split(/\s+/).filter(Boolean);
          const extraCmd = Array.isArray(window.__sutraExtraCmdItems) ? window.__sutraExtraCmdItems : [];
          const pool = [...cmdQuickActions, ...extraCmd, ...buildContinueItems(), ...cmdModules, ...cmdIndexedItems];
          const scored = [];
          const seen = new Set();
          pool.forEach((it) => {
            const key = `${it.tag}|${it.label}`;
            if (seen.has(key)) return;
            const sc = scoreCmdMatch(it, tokens);
            if (sc >= 0) {
              seen.add(key);
              scored.push({ it, sc });
            }
          });
          scored.sort((a, b) => b.sc - a.sc);
          const topHits = scored.slice(0, 40).map((s) => s.it);

          if (topHits.length) {
            html += `<div class="sutra-cmd-group">Matches (${scored.length})</div>`;
            topHits.forEach((it) => {
              html += renderCmdItemRow(it, flat.length);
              flat.push(it);
            });
          }

          // Explicit smart fallbacks — never a dead-end blank box
          const fallbacks = [
            {
              icon: "AI", group: "Smart Fallbacks", tag: "Ask SŪTRA",
              label: `Ask SŪTRA about "${q}"`,
              subtitle: "Run grounded biology assistant with active workspace context",
              run: () => runAskFromPalette(q),
            },
            {
              icon: "DB", group: "Smart Fallbacks", tag: "Databases",
              label: `Search Databases for "${q}"`,
              subtitle: "Query NCBI, UniProt, RCSB PDB & connected websites",
              run: () => runDbSearchFromPalette(q),
            },
            {
              icon: "KG", group: "Smart Fallbacks", tag: "Graph",
              label: `Search Knowledge Graph for "${q}"`,
              subtitle: "Find curated pathways, molecules, genes & processes",
              run: () => runKgSearchFromPalette(q),
            },
          ];
          html += `<div class="sutra-cmd-group">${topHits.length ? "More Actions" : `No exact jump item — try instead`}</div>`;
          fallbacks.forEach((it) => {
            html += renderCmdItemRow(it, flat.length);
            flat.push(it);
          });
        }

        cmdCurrentItems = flat;
        cmdRes.innerHTML = html;
        if (cmdCount) cmdCount.textContent = `${flat.length} item${flat.length === 1 ? "" : "s"}`;
        cmdActiveIdx = flat.length ? 0 : -1;
        setActiveCmdIndex(cmdActiveIdx);

        cmdRes.querySelectorAll(".sutra-cmd-item").forEach((b) => {
          b.addEventListener("click", () => {
            const it = cmdCurrentItems[Number(b.getAttribute("data-cmd-idx"))];
            closeCmdPalette(false);
            if (it && typeof it.run === "function") it.run();
          });
        });
        cmdRes.querySelectorAll(".sutra-cmd-chip").forEach((chip) => {
          chip.addEventListener("click", () => {
            const cq = chip.getAttribute("data-cmd-chip") || "";
            closeCmdPalette(false);
            if (cq.toLowerCase().startsWith("trace ")) {
              traceInSutra(cq.slice(6));
            } else {
              runAskFromPalette(cq);
            }
          });
        });
      }

      function closeCmdPalette(restoreFocus = true) {
        if (!palette || !palette.classList.contains("open")) return;
        palette.classList.remove("open");
        if (restoreFocus && lastFocusBeforeOverlay && typeof lastFocusBeforeOverlay.focus === "function") {
          try { lastFocusBeforeOverlay.focus(); } catch (_) {}
        }
        lastFocusBeforeOverlay = null;
      }

      function openCmdPalette() {
        if (!palette) return;
        if (!palette.classList.contains("open")) {
          lastFocusBeforeOverlay = document.activeElement;
        }
        palette.classList.add("open");
        if (cmdIn) {
          cmdIn.value = "";
          renderCmdItems("");
          setTimeout(() => cmdIn.focus(), 20);
        }
        hydrateCmdIndexOnce();
      }

      document.getElementById("openCmdPaletteBtn")?.addEventListener("click", openCmdPalette);
      document.getElementById("closeCmdPaletteBtn")?.addEventListener("click", () => closeCmdPalette(true));
      cmdIn?.addEventListener("input", () => renderCmdItems(cmdIn.value));
      cmdIn?.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          setActiveCmdIndex(cmdActiveIdx + 1);
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          setActiveCmdIndex(cmdActiveIdx - 1);
        } else if (e.key === "Enter") {
          e.preventDefault();
          const chosen = cmdCurrentItems[cmdActiveIdx] || cmdCurrentItems[0];
          const typed = (cmdIn.value || "").trim();
          closeCmdPalette(false);
          if (chosen && typeof chosen.run === "function") {
            chosen.run();
          } else if (typed) {
            runAskFromPalette(typed);
          }
        }
      });
      palette?.addEventListener("click", (e) => { if (e.target === palette) closeCmdPalette(true); });
      document.addEventListener("keydown", (ev) => {
        if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
          ev.preventDefault();
          openCmdPalette();
        } else if (ev.key === "Escape") {
          if (palette && palette.classList.contains("open")) {
            closeCmdPalette(true);
          } else if (drawer && drawer.classList.contains("open")) {
            drawer.classList.remove("open");
            if (lastFocusBeforeOverlay && typeof lastFocusBeforeOverlay.focus === "function") {
              try { lastFocusBeforeOverlay.focus(); } catch (_) {}
              lastFocusBeforeOverlay = null;
            }
          }
        }
      });

      // 6. Projects Workspace CRUD & Archive Export/Import
      async function refreshProjects() {
        const box = document.getElementById("projListBox");
        if (!box) return;
        try {
          const res = await fetch("/api/v1/projects");
          const data = await res.json();
          const list = data.projects || [];
          if (!list.length) { box.innerHTML = "<span style='color:var(--text-muted);'>No saved projects yet.</span>"; return; }
          box.innerHTML = list.map((p) => `<div style="border:1px solid var(--studio-border-strong);border-radius:8px;padding:10px;margin-bottom:8px;background:var(--studio-surface-alt);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
            <div><strong>${escHtml(p.name)}</strong> <span style="color:var(--text-muted);font-size:12.5px;">(${(p.snapshots || []).length} snapshots &middot; ${escHtml((p.tags || []).join(", "))})</span><div style="font-size:12.5px;color:var(--text-muted);">${escHtml(p.notes || p.description || "")}</div></div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button type="button" class="export-btn proj-attach-btn" data-pid="${escHtml(p.project_id)}">Attach Active Seq</button>
              <a class="export-btn" style="text-decoration:none;" href="/api/v1/projects/${encodeURIComponent(p.project_id)}/export?format=sutra_zip">.sutra.zip</a>
              <a class="export-btn" style="text-decoration:none;" href="/api/v1/projects/${encodeURIComponent(p.project_id)}/export?format=tar_gz">.tar.gz</a>
              <button type="button" class="btn-clear-soft proj-del-btn" data-pid="${escHtml(p.project_id)}">Delete</button>
            </div>
          </div>`).join("");
          box.querySelectorAll(".proj-del-btn").forEach((b) => {
            b.addEventListener("click", async () => {
              await fetch(`/api/v1/projects/${encodeURIComponent(b.getAttribute("data-pid"))}`, { method: "DELETE" });
              refreshProjects();
            });
          });
          box.querySelectorAll(".proj-attach-btn").forEach((b) => {
            b.addEventListener("click", async () => {
              const pid = b.getAttribute("data-pid");
              const seqSnap = currentSequenceDetail ? { type: "dna_analysis", sequence_id: currentSequenceDetail.sequence_id, length: currentSequenceDetail.length } : { type: "note", text: "No active sequence loaded." };
              const rawInputs = currentSequenceDetail?.sequence ? { [`${currentSequenceDetail.sequence_id || "seq"}.fasta`]: `>${currentSequenceDetail.sequence_id || "seq"}\n${currentSequenceDetail.sequence}\n` } : {};
              await fetch(`/api/v1/projects/${encodeURIComponent(pid)}`, {
                method: "PATCH", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ append_snapshot: seqSnap, raw_inputs: rawInputs }),
              });
              const st = document.getElementById("projStatus"); if (st) st.textContent = "Attached snapshot.";
              refreshProjects();
            });
          });
        } catch (e) {
          box.textContent = "Error loading projects: " + formatApiError(e, API_URL);
        }
      }
      document.getElementById("projCreateBtn")?.addEventListener("click", async () => {
        const st = document.getElementById("projStatus");
        const name = (document.getElementById("projNameInput")?.value || "").trim();
        const tags = (document.getElementById("projTagsInput")?.value || "").split(",").map((s) => s.trim()).filter(Boolean);
        const notes = document.getElementById("projNotesInput")?.value || "";
        try {
          const res = await fetch("/api/v1/projects", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, tags, notes }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          if (st) st.textContent = `Created '${data.name}'.`;
          refreshProjects();
          refreshHomeDashboard();
        } catch (e) {
          if (st) st.textContent = "Error: " + (e.message || e);
        }
      });
      document.getElementById("projRefreshBtn")?.addEventListener("click", refreshProjects);
      document.getElementById("projImportFile")?.addEventListener("change", async (ev) => {
        const file = ev.target.files?.[0];
        if (!file) return;
        const st = document.getElementById("projStatus");
        const fd = new FormData();
        fd.append("file", file);
        try {
          const res = await fetch("/api/v1/projects/import", { method: "POST", body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          if (st) st.textContent = `Imported '${data.project?.name}' (${data.verified_file_count} verified files).`;
          refreshProjects();
        } catch (e) {
          if (st) st.textContent = "Import failed: " + (e.message || e);
        }
      });
      document.getElementById("clearProjectsBtn")?.addEventListener("click", () => {
        ["projNameInput", "projTagsInput", "projNotesInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
        const st = document.getElementById("projStatus"); if (st) st.textContent = "";
      });
      navHomeBtn?.addEventListener("click", refreshHomeDashboard);
      navProjectsBtn?.addEventListener("click", refreshProjects);
    }

    initUnifiedUxSync();

    // =====================================================================
    // v1.1.0: Motif Lab, Protein Motifs/TM, 3D Contacts, Home 3D Drop Zone
    // =====================================================================
    function initV110Features() {
      // --- 1. DNA Motif Lab ---
      let dnaPresetsLoaded = false;
      let lastMotifHits = [];
      const selectedDnaPresetIds = new Set();

      async function loadDnaMotifPresets() {
        if (dnaPresetsLoaded) return;
        const bar = document.getElementById("motifPresetChips");
        if (!bar) return;
        try {
          const data = await fetchJsonCached(`${API_URL}/api/v1/dna/motifs/presets`);
          dnaPresetsLoaded = true;
          bar.innerHTML = (data.presets || []).map((p) =>
            `<button type="button" class="export-btn motif-preset-chip" data-preset-id="${escHtml(p.id)}" title="${escHtml(p.description || "")}" style="font-size:12.5px;padding:4px 8px;">${escHtml(p.name)} <code style="opacity:.8;">${escHtml(p.pattern)}</code></button>`
          ).join("");
          bar.querySelectorAll(".motif-preset-chip").forEach((btn) => {
            btn.addEventListener("click", () => {
              const pid = btn.getAttribute("data-preset-id");
              if (!pid) return;
              if (selectedDnaPresetIds.has(pid)) {
                selectedDnaPresetIds.delete(pid);
                btn.style.background = "";
                btn.style.color = "";
              } else {
                selectedDnaPresetIds.add(pid);
                btn.style.background = "#1d4ed8";
                btn.style.color = "#ffffff";
              }
            });
          });
        } catch (e) {
          bar.innerHTML = `<span style="font-size:12.5px;color:var(--text-accent-rose);">Could not load presets: ${escHtml(e.message || e)}</span>`;
        }
      }
      document.getElementById("tabBtnMotifs")?.addEventListener("click", loadDnaMotifPresets);

      function renderMotifSvg(data) {
        const wrap = document.getElementById("motifSvgWrap");
        if (!wrap) return;
        const total = Math.max(1, data.sequence_length || 1);
        const w = 780;
        const hits = (data.hits || []).slice(0, 120);
        const cpgs = (data.cpg_islands || []).slice(0, 20);
        const reps = (data.tandem_repeats || []).slice(0, 40);
        const h = 116;
        const cpgSvg = cpgs.map((c) => {
          const x = 24 + ((c.start - 1) / total) * (w - 48);
          const cw = Math.max(4, (c.length / total) * (w - 48));
          return `<rect x="${x.toFixed(1)}" y="24" width="${cw.toFixed(1)}" height="12" rx="2" fill="#0d9488" opacity="0.7"><title>CpG island ${c.start}-${c.end} (GC ${c.gc_percent}%, O/E ${c.obs_exp_cpg})</title></rect>`;
        }).join("");
        const repSvg = reps.map((r) => {
          const x = 24 + ((r.start - 1) / total) * (w - 48);
          const rw = Math.max(3, (r.length / total) * (w - 48));
          return `<rect x="${x.toFixed(1)}" y="84" width="${rw.toFixed(1)}" height="10" rx="2" fill="#7c3aed" opacity="0.75"><title>${escHtml(r.type)} ${escHtml(r.unit)}x${r.copies} (${r.start}-${r.end})</title></rect>`;
        }).join("");
        const hitSvg = hits.map((ht) => {
          const x = 24 + ((ht.start - 1) / total) * (w - 48);
          const hw = Math.max(3, (ht.length / total) * (w - 48));
          const y = ht.strand === "+" ? 46 : 64;
          const fill = ht.strand === "+" ? "#2563eb" : "#ea580c";
          return `<rect x="${x.toFixed(1)}" y="${y}" width="${hw.toFixed(1)}" height="12" rx="2" fill="${fill}"><title>${escHtml(ht.label)} (${ht.strand}) ${ht.start}-${ht.end}: ${escHtml(ht.matched_sequence)}</title></rect>`;
        }).join("");
        wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:780px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface-alt);">
          <text x="24" y="16" font-size="10" fill="#334155">1 bp</text>
          <text x="${w - 24}" y="16" font-size="10" text-anchor="end" fill="#334155">${total} bp • Blue (+), Orange (−), Teal (CpG), Violet (Repeat)</text>
          <line x1="24" y1="60" x2="${w - 24}" y2="60" stroke="#94a3b8" stroke-width="1.5"/>
          ${cpgSvg}${hitSvg}${repSvg}
          <text x="24" y="108" font-size="9" fill="#64748b">Showing up to 120 motif hits, 20 CpG islands, 40 repeats (curated_educational / gardiner_garden_style_heuristic).</text>
        </svg>`;
      }

      document.getElementById("motifLoadSampleBtn")?.addEventListener("click", () => {
        const inp = document.getElementById("motifSeqInput");
        if (inp) {
          inp.value =
            "GCGCCCGGGCTATAAAAGGGGCCAATCGCCGGCGCCGGCGCCGGCGCCGGCGCCGGCGCCGGC" +
            "AGGAGGAACCATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGG" +
            "ACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCT" +
            "CTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGA" +
            "CCCGCCCGCGCGCGCGCGCGCCGCGGGCGCGCGCGGGGAAAAAACCCCCCGAATAAAGTGTGC";
        }
        loadDnaMotifPresets();
      });

      document.getElementById("motifScanBtn")?.addEventListener("click", async () => {
        const errEl = document.getElementById("motifError");
        const stEl = document.getElementById("motifStatus");
        const outEl = document.getElementById("motifResults");
        if (errEl) { errEl.style.display = "none"; errEl.textContent = ""; }
        const seq = (document.getElementById("motifSeqInput")?.value || "").trim()
          || (currentSequenceDetail && currentSequenceDetail.sequence)
          || "";
        if (!seq) {
          if (errEl) { errEl.textContent = "Paste a DNA sequence or run Sequence Analysis first."; errEl.style.display = "block"; }
          return;
        }
        const pattern = (document.getElementById("motifPatternInput")?.value || "").trim() || null;
        const mode = document.getElementById("motifModeSelect")?.value || "iupac";
        const preset_ids = Array.from(selectedDnaPresetIds);
        const include_reverse_strand = Boolean(document.getElementById("motifIncludeRevChk")?.checked);
        const include_cpg = Boolean(document.getElementById("motifIncludeCpgChk")?.checked);
        const include_repeats = Boolean(document.getElementById("motifIncludeRepChk")?.checked);
        if (stEl) stEl.innerHTML = `<span class="sutra-inline-spinner"></span> Scanning motifs...`;
        try {
          const res = await fetch(`${API_URL}/api/v1/dna/motifs/scan`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sequence: seq, pattern, mode, preset_ids, include_reverse_strand, include_cpg, include_repeats }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          lastMotifHits = data.hits || [];
          const sendBtn = document.getElementById("motifSendToAnnotBtn");
          if (sendBtn) sendBtn.disabled = lastMotifHits.length === 0;
          if (stEl) stEl.textContent = `${data.hit_count} motif hit(s), ${data.cpg_island_count} CpG island(s), ${data.repeat_count} repeat(s).`;
          renderMotifSvg(data);
          if (outEl) {
            const rows = (data.hits || []).slice(0, 100).map((h) =>
              `<tr><td>${escHtml(h.label)}</td><td>${escHtml(h.strand)}</td><td class="mono">${h.start}–${h.end}</td><td class="mono">${escHtml(h.matched_sequence)}</td></tr>`
            ).join("");
            const cpgHtml = (data.cpg_islands || []).length
              ? `<div style="margin-top:8px;font-size:12px;"><strong>CpG Islands (${escHtml(data.cpg_method)}):</strong> ` +
                data.cpg_islands.map((c) => `${c.start}–${c.end} (GC ${c.gc_percent}%, O/E ${c.obs_exp_cpg})`).join(" • ") + `</div>`
              : "";
            const repHtml = (data.tandem_repeats || []).length
              ? `<div style="margin-top:6px;font-size:12px;"><strong>Repeats/Homopolymers:</strong> ` +
                data.tandem_repeats.slice(0, 20).map((r) => `${escHtml(r.unit)}×${r.copies} @${r.start}`).join(", ") + `</div>`
              : "";
            const traceLabel = (data.hits && data.hits[0] && data.hits[0].label) || "promoter";
            outEl.innerHTML = (rows
              ? `<table style="width:100%;font-size:12px;border-collapse:collapse;"><thead><tr><th>Motif</th><th>Strand</th><th>Coords (1-based)</th><th>Match</th></tr></thead><tbody>${rows}</tbody></table>`
              : `<div style="font-size:12px;color:var(--text-muted);">No motif hits found for the selected pattern/presets.</div>`) + cpgHtml + repHtml +
              `<div style="margin-top:8px;"><button type="button" class="export-btn motif-trace-btn" data-trace-q="${escHtml(traceLabel)}" style="font-size:12px;padding:2px 7px;">Trace in SŪTRA</button></div>`;
            outEl.querySelector(".motif-trace-btn")?.addEventListener("click", (ev) => {
              const tq = ev.currentTarget.getAttribute("data-trace-q") || "DNA";
              if (typeof window.__sutraTraceInGraph === "function") window.__sutraTraceInGraph(tq);
            });
          }
        } catch (e) {
          if (stEl) stEl.textContent = "";
          if (errEl) { errEl.textContent = formatApiError(e, API_URL); errEl.style.display = "block"; }
        }
      });

      document.getElementById("motifSendToAnnotBtn")?.addEventListener("click", () => {
        if (!lastMotifHits.length) return;
        const existing = Array.isArray(window.__sutraLoadedAnnotations) ? window.__sutraLoadedAnnotations : [];
        const added = lastMotifHits.slice(0, 100).map((h) => ({
          id: h.label,
          type: "motif",
          start_1based: h.start,
          end_1based: h.end,
          strand: h.strand,
        }));
        window.__sutraLoadedAnnotations = existing.concat(added);
        document.getElementById("tabBtnAnnot")?.click();
        if (typeof window.__sutraRefreshAnnotTrack === "function") window.__sutraRefreshAnnotTrack();
      });

      document.getElementById("clearMotifsBtn")?.addEventListener("click", () => {
        lastMotifHits = [];
        selectedDnaPresetIds.clear();
        document.querySelectorAll(".motif-preset-chip").forEach((b) => { b.style.background = ""; b.style.color = ""; });
        ["motifPatternInput", "motifSeqInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
        const sendBtn = document.getElementById("motifSendToAnnotBtn"); if (sendBtn) sendBtn.disabled = true;
        ["motifSvgWrap", "motifResults", "motifStatus"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
        const errEl = document.getElementById("motifError"); if (errEl) { errEl.style.display = "none"; errEl.textContent = ""; }
      });

      // --- 2. Protein Motifs & Hydropathy (SVG + Structure 3D sync) ---
      let protPresetsLoaded = false;
      async function loadProtMotifPresets() {
        if (protPresetsLoaded) return;
        const bar = document.getElementById("protMotifPresetsBar");
        if (!bar) return;
        try {
          const data = await fetchJsonCached(`${API_URL}/api/v1/protein/motifs/presets`);
          protPresetsLoaded = true;
          bar.innerHTML = (data.presets || []).map((p) =>
            `<span class="mut-notation-chip" title="${escHtml(p.description || "")}">${escHtml(p.name)} <code>${escHtml(p.prosite)}</code></span>`
          ).join("");
        } catch (_) {}
      }
      navProteinBtn?.addEventListener("click", loadProtMotifPresets);

      function renderProtMotifsSvg(data) {
        const wrap = document.getElementById("protMotifsSvgWrap");
        if (!wrap) return;
        const prof = data.hydropathy_profile || [];
        const len = Math.max(1, data.sequence_length || 1);
        const w = 780, h = 150, padL = 38, padR = 16, padT = 16, padB = 26;
        const pw = w - padL - padR, ph = h - padT - padB;
        const xOf = (pos) => padL + ((pos - 1) / Math.max(1, len - 1)) * pw;
        const yOf = (val) => padT + ((4.5 - Math.max(-4.5, Math.min(4.5, val))) / 9.0) * ph;
        const pts = prof.map((p) => `${xOf(p.position).toFixed(1)},${yOf(p.score).toFixed(1)}`).join(" ");
        const tmBands = (data.putative_tm_windows || []).map((t) =>
          `<rect x="${xOf(t.start).toFixed(1)}" y="${padT}" width="${Math.max(4, xOf(t.end) - xOf(t.start)).toFixed(1)}" height="${ph}" fill="#f59e0b" opacity="0.22"><title>Putative TM window ${t.start}-${t.end} (mean KD ${t.mean_region_kd})</title></rect>`
        ).join("");
        const yZero = yOf(0), yTm = yOf(data.tm_threshold || 1.6);
        wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:780px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);">
          ${tmBands}
          <line x1="${padL}" y1="${yZero.toFixed(1)}" x2="${w - padR}" y2="${yZero.toFixed(1)}" stroke="#94a3b8" stroke-dasharray="3,3"/>
          <line x1="${padL}" y1="${yTm.toFixed(1)}" x2="${w - padR}" y2="${yTm.toFixed(1)}" stroke="#dc2626" stroke-dasharray="4,3"/>
          <text x="${w - padR - 2}" y="${(yTm - 4).toFixed(1)}" font-size="9" text-anchor="end" fill="#dc2626">TM heuristic ≥ ${escHtml(data.tm_threshold || 1.6)}</text>
          <polyline points="${pts}" fill="none" stroke="#0284c7" stroke-width="2"/>
          <text x="6" y="${padT + 8}" font-size="9" fill="#475569">+4.5</text>
          <text x="12" y="${yZero + 3}" font-size="9" fill="#475569">0</text>
          <text x="6" y="${h - padB}" font-size="9" fill="#475569">−4.5</text>
          <text x="${padL}" y="${h - 8}" font-size="9" fill="#64748b">Residue 1</text>
          <text x="${w - padR}" y="${h - 8}" font-size="9" text-anchor="end" fill="#64748b">${len} aa</text>
        </svg>`;
      }

      document.getElementById("protMotifsScanBtn")?.addEventListener("click", async () => {
        loadProtMotifPresets();
        const stEl = document.getElementById("protMotifsStatus");
        const outEl = document.getElementById("protMotifsResults");
        const seq = (lastProtResult && lastProtResult.sequence)
          || (document.getElementById("protSeqInput")?.value || "").trim();
        if (!seq) {
          if (stEl) stEl.textContent = "Paste or analyze a protein sequence first.";
          return;
        }
        const win = Number(document.getElementById("protWindowInput")?.value || 9);
        if (stEl) stEl.innerHTML = `<span class="sutra-inline-spinner"></span> Scanning protein motifs &amp; hydropathy...`;
        try {
          const res = await fetch(`${API_URL}/api/v1/protein/motifs/scan`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sequence: seq, hydropathy_window: win }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const sig = data.signal_region_hint || {};
          if (stEl) {
            stEl.textContent = `${data.hit_count} heuristic motif hit(s) • ${(data.putative_tm_windows || []).length} putative TM window(s) • ` +
              `Low-complexity: ${(data.low_complexity_regions || []).length} • N-term signal hint: ${sig.detected ? `YES (${sig.best_window_start}-${sig.best_window_end}, KD ${sig.best_window_mean_kd})` : "No"}`;
          }
          renderProtMotifsSvg(data);
          if (outEl) {
            const rows = (data.hits || []).map((h) =>
              `<tr class="prot-motif-row" data-pos="${h.start}" style="cursor:pointer;" title="Click to highlight residue ${h.start} in Protein & 3D"><td>${escHtml(h.name)}</td><td class="mono">${h.start}–${h.end}</td><td class="mono">${escHtml(h.matched_sequence)}</td><td><span class="prov-badge prov-inferred">heuristic</span></td></tr>`
            ).join("");
            outEl.innerHTML = rows
              ? `<table style="width:100%;font-size:12px;border-collapse:collapse;"><thead><tr><th>Motif</th><th>Residues</th><th>Match</th><th>Evidence</th></tr></thead><tbody>${rows}</tbody></table>`
              : `<div style="font-size:12px;color:var(--text-muted);">No PROSITE-style preset motif hits found.</div>`;
            outEl.querySelectorAll(".prot-motif-row").forEach((tr) => {
              tr.addEventListener("click", () => {
                const pos = Number(tr.getAttribute("data-pos"));
                if (typeof window.__sutraFocus3dResidue === "function") {
                  window.__sutraFocus3dResidue(pos, seq[pos - 1] || "A", {});
                }
                const btn = document.querySelector(`.prot-residue-btn[data-res-pos="${pos}"]`);
                if (btn) btn.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
              });
            });
          }
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      });

      document.getElementById("clearProtMotifsBtn")?.addEventListener("click", () => {
        ["protMotifsStatus", "protMotifsSvgWrap", "protMotifsResults"].forEach((id) => {
          const el = document.getElementById(id);
          if (el) el.innerHTML = "";
        });
      });

      // --- 3. Structure 3D Binding Contacts ---
      window.__sutraPopulateContactTargets = (data) => {
        const sel = document.getElementById("structContactTargetSelect");
        if (!sel) return;
        const opts = [`<option value="">Auto-pick first ligand</option>`];
        (data.ligands || []).forEach((l) => {
          const val = JSON.stringify({ resname: l.name, chain: l.chain_id, resseq: l.resseq });
          opts.push(`<option value="${escHtml(val)}">Ligand ${escHtml(l.name)} (${escHtml(l.chain_id)}:${escHtml(l.resseq)})</option>`);
        });
        (data.chains || []).forEach((c) => {
          const val = JSON.stringify({ chain: c.chain_id });
          opts.push(`<option value="${escHtml(val)}">Chain ${escHtml(c.chain_id)} (${escHtml(c.molecule_type)})</option>`);
        });
        sel.innerHTML = opts.join("");
      };

      const cutSlider = document.getElementById("structContactCutoffInput");
      const cutVal = document.getElementById("structContactCutoffVal");
      if (cutSlider && cutVal) {
        cutSlider.addEventListener("input", () => { cutVal.textContent = Number(cutSlider.value).toFixed(1); });
      }

      document.getElementById("structContactRunBtn")?.addEventListener("click", async () => {
        const stEl = document.getElementById("structContactStatus");
        const outEl = document.getElementById("structContactResults");
        if (!lastStructText) {
          if (stEl) stEl.textContent = "Load a PDB/mmCIF structure first.";
          return;
        }
        const rawSel = document.getElementById("structContactTargetSelect")?.value || "";
        let target = {};
        if (rawSel) {
          try { target = JSON.parse(rawSel); } catch (_) {}
        }
        const cutoff = Number(document.getElementById("structContactCutoffInput")?.value || 4.5);
        if (stEl) stEl.innerHTML = `<span class="sutra-inline-spinner"></span> Computing heavy-atom distances...`;
        try {
          const res = await fetch(`${API_URL}/api/v1/structure/contacts`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              structure_text: lastStructText,
              format: lastStructFormat || "auto",
              target_resname: target.resname || null,
              target_chain: target.chain || null,
              target_resseq: target.resseq != null ? target.resseq : null,
              cutoff_angstrom: cutoff,
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const stats = data.distance_stats;
          if (stEl) {
            stEl.textContent = `${data.contacting_residue_count} contacting residue(s), ${data.total_contact_pairs} heavy-atom pair(s) ≤ ${data.cutoff_angstrom} Å` +
              (stats ? ` • min ${stats.min} Å, median ${stats.median} Å, mean ${stats.mean} Å` : "");
          }
          if (outEl) {
            const rows = (data.contacting_residues || []).slice(0, 120).map((r) =>
              `<tr class="contact-res-row" data-chain="${escHtml(r.chain)}" data-resseq="${r.resseq}" data-resname="${escHtml(r.resname)}" style="cursor:pointer;" title="Focus ${escHtml(r.chain)}:${escHtml(r.resname)} ${r.resseq} in 3D"><td>${escHtml(r.chain)}:${escHtml(r.resname)} ${escHtml(r.res_label)}</td><td>${r.min_distance_angstrom.toFixed(3)} Å</td><td>${escHtml(r.closest_target_atom)} ↔ ${escHtml(r.closest_env_atom)}</td><td>${r.contact_atom_pair_count}</td></tr>`
            ).join("");
            outEl.innerHTML = rows
              ? `<table style="width:100%;font-size:12px;border-collapse:collapse;"><thead><tr><th>Residue</th><th>Min Dist</th><th>Closest Atoms</th><th>Pairs</th></tr></thead><tbody>${rows}</tbody></table>`
              : `<div style="font-size:12px;color:var(--text-muted);">No contacting residues within ${escHtml(cutoff)} Å.</div>`;
            outEl.querySelectorAll(".contact-res-row").forEach((tr) => {
              tr.addEventListener("click", () => {
                const ch = tr.getAttribute("data-chain");
                const rs = Number(tr.getAttribute("data-resseq"));
                const rn = tr.getAttribute("data-resname");
                structActiveSelection = { chain: ch, resseq: rs, resname: rn, record_type: "ATOM", bonds: [] };
                if (structViewer) {
                  applyStructStyle(ch, rs);
                  structViewer.zoomTo({ chain: ch, resi: rs });
                  structViewer.render();
                }
              });
            });
          }
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      });

      document.getElementById("clearStructContactsBtn")?.addEventListener("click", () => {
        ["structContactStatus", "structContactResults"].forEach((id) => {
          const el = document.getElementById(id);
          if (el) el.innerHTML = "";
        });
      });

      // --- 4. Home Dashboard 3D Drag & Drop Zone ---
      const dropZone = document.getElementById("homeDrop3dZone");
      const dropInput = document.getElementById("homeDrop3dInput");
      const dropStatus = document.getElementById("homeDrop3dStatus");
      function openDropped3dFile(file) {
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
          const raw = String(reader.result || "");
          if (structRawInput) structRawInput.value = raw;
          if (structFileInput) structFileInput.value = "";
          if (dropStatus) dropStatus.textContent = `Opening ${file.name} in Structure 3D...`;
          switchView("structure");
          runStructureParse();
        };
        reader.readAsText(file);
      }
      if (dropZone) {
        dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.style.background = "#dbeafe"; });
        dropZone.addEventListener("dragleave", () => { dropZone.style.background = "#eff6ff"; });
        dropZone.addEventListener("drop", (e) => {
          e.preventDefault();
          dropZone.style.background = "#eff6ff";
          const f = e.dataTransfer?.files?.[0];
          if (f) openDropped3dFile(f);
        });
      }
      dropInput?.addEventListener("change", (e) => {
        const f = e.target.files?.[0];
        if (f) openDropped3dFile(f);
      });
      document.getElementById("homeComparePdbBtn")?.addEventListener("click", () => {
        switchView("compare");
        const structBtn = document.querySelector('[data-cmp-entity="structure"], [data-entity="structure"]');
        if (structBtn) structBtn.click();
      });
    }
    initV110Features();

    // =====================================================================
    // v1.2.0: Run Versions & Diff, Pairwise Dot-Plot SVG, Insulin Preset
    // =====================================================================
    function initV120Features() {
      // --- 1. Run Versions & Diff ---
      async function refreshRuns() {
        const chipsEl = document.getElementById("runLineageChips");
        const selA = document.getElementById("runDiffASelect");
        const selB = document.getElementById("runDiffBSelect");
        const stEl = document.getElementById("runStatus");
        try {
          const res = await fetch(`${API_URL}/api/v1/runs?limit=100`);
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const runs = data.runs || [];
          if (chipsEl) {
            chipsEl.innerHTML = runs.length
              ? runs.slice(0, 30).map((r) =>
                `<button type="button" class="export-btn run-chip-btn" data-run-id="${escHtml(r.run_id)}" title="Click to set as parent_run_id for next version" style="font-size:12.5px;padding:3px 8px;"><strong>${escHtml(r.version_tag)}</strong> ${escHtml(r.label)} <span style="opacity:.7;">(${escHtml(r.module)})</span></button>`
              ).join("")
              : `<span style="font-size:12px;color:var(--text-muted);">No saved run versions yet.</span>`;
            chipsEl.querySelectorAll(".run-chip-btn").forEach((btn) => {
              btn.addEventListener("click", () => {
                const parentInp = document.getElementById("runParentSelect");
                if (parentInp) parentInp.value = btn.getAttribute("data-run-id") || "";
              });
            });
          }
          const opts = `<option value="">Pick run...</option>` + runs.map((r) =>
            `<option value="${escHtml(r.run_id)}">${escHtml(r.version_tag)} — ${escHtml(r.label)} (${escHtml(r.run_id.slice(0, 6))})</option>`
          ).join("");
          if (selA) selA.innerHTML = opts;
          if (selB) selB.innerHTML = opts;
          if (stEl) stEl.textContent = `${runs.length} snapshot(s) loaded.`;
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      }
      document.getElementById("runsRefreshBtn")?.addEventListener("click", refreshRuns);
      navHistoryBtn?.addEventListener("click", refreshRuns);

      document.getElementById("runSaveBtn")?.addEventListener("click", async () => {
        const stEl = document.getElementById("runStatus");
        const label = (document.getElementById("runLabelInput")?.value || "").trim()
          || (currentSequenceDetail ? `Analysis ${currentSequenceDetail.sequence_id || "seq"}` : "");
        if (!label) {
          if (stEl) stEl.textContent = "Enter a label for the snapshot.";
          return;
        }
        const module = (document.getElementById("runModuleInput")?.value || "analysis").trim();
        const parent_run_id = (document.getElementById("runParentSelect")?.value || "").trim() || null;
        const notes = (document.getElementById("runNotesInput")?.value || "").trim();
        const metrics = currentSequenceDetail
          ? {
              length: currentSequenceDetail.length || 0,
              gc_percent: Number(currentSequenceDetail.gc_content || 0),
              tm_c: Number(currentSequenceDetail.melting_temp || 0),
            }
          : {};
        const parameters = { active_view: currentView || "history" };
        try {
          const res = await fetch(`${API_URL}/api/v1/runs`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ label, module, parent_run_id, notes, parameters, metrics }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          if (stEl) stEl.textContent = `Saved ${data.version_tag} (${data.run_id.slice(0, 8)}).`;
          refreshRuns();
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      });

      document.getElementById("runDiffBtn")?.addEventListener("click", async () => {
        const idA = document.getElementById("runDiffASelect")?.value || "";
        const idB = document.getElementById("runDiffBSelect")?.value || "";
        const outEl = document.getElementById("runDiffOutput");
        if (!idA || !idB) {
          if (outEl) outEl.innerHTML = `<div style="font-size:12px;color:var(--text-accent-rose);">Pick both Run A and Run B to diff.</div>`;
          return;
        }
        try {
          const res = await fetch(`${API_URL}/api/v1/runs/diff`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ run_id_a: idA, run_id_b: idB }),
          });
          const d = await res.json();
          if (!res.ok) throw new Error(d.detail || `HTTP ${res.status}`);
          const pRows = (d.parameter_diff || []).map((p) =>
            `<tr><td class="mono">${escHtml(p.key)}</td><td>${escHtml(p.status)}</td><td class="mono">${escHtml(String(p.a ?? "—"))}</td><td class="mono">${escHtml(String(p.b ?? "—"))}</td></tr>`
          ).join("");
          const mRows = (d.metric_deltas || []).map((m) =>
            `<tr><td class="mono">${escHtml(m.metric)}</td><td>${escHtml(String(m.a ?? "—"))}</td><td>${escHtml(String(m.b ?? "—"))}</td><td>${m.delta != null ? (m.delta >= 0 ? "+" : "") + m.delta : "—"}</td><td>${m.pct_change != null ? m.pct_change + "%" : "—"}</td></tr>`
          ).join("");
          if (outEl) {
            outEl.innerHTML = `<div style="font-size:12px;margin-bottom:6px;"><strong>${escHtml(d.run_a.version_tag)} ${escHtml(d.run_a.label)}</strong> vs <strong>${escHtml(d.run_b.version_tag)} ${escHtml(d.run_b.label)}</strong> &middot; Same lineage: ${d.same_lineage ? "Yes" : "No"} &middot; Input changed: ${d.input_changed ? "Yes" : "No"}</div>` +
              (mRows ? `<table style="width:100%;font-size:12px;margin-bottom:8px;"><thead><tr><th>Metric</th><th>A</th><th>B</th><th>Delta</th><th>% Change</th></tr></thead><tbody>${mRows}</tbody></table>` : "") +
              (pRows ? `<table style="width:100%;font-size:12px;"><thead><tr><th>Parameter</th><th>Status</th><th>A</th><th>B</th></tr></thead><tbody>${pRows}</tbody></table>` : `<div style="font-size:12px;color:var(--text-muted);">No parameter differences.</div>`);
          }
        } catch (e) {
          if (outEl) outEl.innerHTML = `<div class="error-msg">${escHtml(e.message || e)}</div>`;
        }
      });

      document.getElementById("clearRunDiffBtn")?.addEventListener("click", () => {
        ["runLabelInput", "runParentSelect", "runNotesInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
        ["runDiffOutput", "runStatus"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
      });

      // --- 2. Pairwise Dot-Plot Viewer (inline SVG) ---
      let lastDotplotData = null;
      let lastDotplotSvg = "";

      function renderDotplotSvg(data) {
        const wrap = document.getElementById("dpSvgWrap");
        const expBtn = document.getElementById("dpExportSvgBtn");
        if (!wrap || !data) return;
        const showFwd = Boolean(document.getElementById("dpShowFwdChk")?.checked);
        const showRev = Boolean(document.getElementById("dpShowRevChk")?.checked);
        const size = 420, padL = 44, padT = 20, padR = 20, padB = 40;
        const pw = size - padL - padR, ph = size - padT - padB;
        const lenA = Math.max(1, data.length_a || 1);
        const lenB = Math.max(1, data.length_b || 1);
        const xOf = (pos) => padL + ((pos - 1) / Math.max(1, lenA - 1)) * pw;
        const yOf = (pos) => padT + ph - ((pos - 1) / Math.max(1, lenB - 1)) * ph;
        const fwdDots = showFwd ? (data.forward_points || []).map(([x, y]) =>
          `<circle cx="${xOf(x).toFixed(1)}" cy="${yOf(y).toFixed(1)}" r="1.6" fill="#2563eb"/>`
        ).join("") : "";
        const revDots = showRev ? (data.reverse_points || []).map(([x, y]) =>
          `<circle cx="${xOf(x).toFixed(1)}" cy="${yOf(y).toFixed(1)}" r="1.6" fill="#ea580c"/>`
        ).join("") : "";
        const svg = `<svg id="dotplotMainSvg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" width="420" height="420" style="border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);cursor:crosshair;">
          <rect x="${padL}" y="${padT}" width="${pw}" height="${ph}" fill="#f8fafc" stroke="#94a3b8"/>
          ${fwdDots}${revDots}
          <text x="${padL + pw / 2}" y="${size - 10}" font-size="11" text-anchor="middle" fill="#334155">Side A (1–${lenA})</text>
          <text x="14" y="${padT + ph / 2}" font-size="11" text-anchor="middle" fill="#334155" transform="rotate(-90 14 ${padT + ph / 2})">Side B (1–${lenB})</text>
          <text x="${padL}" y="14" font-size="9.5" fill="#475569">win=${data.window_size}, stringency=${data.stringency} • Blue (+), Orange (−)</text>
        </svg>`;
        lastDotplotSvg = svg;
        wrap.innerHTML = svg;
        if (expBtn) expBtn.disabled = false;
        const svgEl = document.getElementById("dotplotMainSvg");
        const hoverEl = document.getElementById("dpHoverCoords");
        svgEl?.addEventListener("mousemove", (ev) => {
          if (!hoverEl) return;
          const rect = svgEl.getBoundingClientRect();
          const mx = ev.clientX - rect.left;
          const my = ev.clientY - rect.top;
          const posA = Math.round(1 + ((mx - padL) / pw) * (lenA - 1));
          const posB = Math.round(1 + ((padT + ph - my) / ph) * (lenB - 1));
          if (posA >= 1 && posA <= lenA && posB >= 1 && posB <= lenB) {
            hoverEl.textContent = `A: ${posA}, B: ${posB}`;
          }
        });
      }

      document.getElementById("dpShowFwdChk")?.addEventListener("change", () => { if (lastDotplotData) renderDotplotSvg(lastDotplotData); });
      document.getElementById("dpShowRevChk")?.addEventListener("change", () => { if (lastDotplotData) renderDotplotSvg(lastDotplotData); });

      async function runDotplot() {
        const stEl = document.getElementById("dpStatus");
        const seqA = (document.getElementById("ucTextAInput")?.value || "").trim();
        const seqB = (document.getElementById("ucTextBInput")?.value || "").trim();
        if (!seqA || !seqB) {
          if (stEl) stEl.textContent = "Provide sequences in Side A and Side B above first.";
          return;
        }
        const activePill = document.querySelector(".uc-pill.active");
        const ent = activePill?.getAttribute("data-entity") || "dna";
        const seqType = ent === "protein" ? "protein" : ent === "rna" ? "rna" : "dna";
        const windowSize = Number(document.getElementById("dpWindowInput")?.value || 5);
        const stringency = Number(document.getElementById("dpStringencyInput")?.value || 4);
        if (stEl) stEl.innerHTML = `<span class="sutra-inline-spinner"></span> Computing dot-plot...`;
        try {
          const res = await fetch(`${API_URL}/api/v1/compare/dotplot`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ seq_a: seqA, seq_b: seqB, seq_type: seqType, window_size: windowSize, stringency, include_reverse_complement: seqType === "dna" }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          lastDotplotData = data;
          renderDotplotSvg(data);
          if (stEl) {
            stEl.textContent = `Forward: ${data.forward_count} pts • RevComp: ${data.reverse_count} pts` +
              (data.downsample_note ? ` • ${data.downsample_note}` : "") +
              (data.truncated ? " (capped)" : "");
          }
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      }
      document.getElementById("dpRunBtn")?.addEventListener("click", runDotplot);

      document.getElementById("dpExportSvgBtn")?.addEventListener("click", () => {
        if (!lastDotplotSvg) return;
        const blob = new Blob([lastDotplotSvg], { type: "image/svg+xml" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "sutra_dotplot.svg";
        a.click();
      });

      document.getElementById("clearDotplotBtn")?.addEventListener("click", () => {
        lastDotplotData = null;
        lastDotplotSvg = "";
        const expBtn = document.getElementById("dpExportSvgBtn"); if (expBtn) expBtn.disabled = true;
        ["dpSvgWrap", "dpStatus", "dpHoverCoords"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
      });

      // --- 3. Organism Comparison Preset: Human vs Mouse Insulin ---
      document.getElementById("ucInsulinPresetBtn")?.addEventListener("click", () => {
        const dnaPill = document.querySelector('.uc-pill[data-entity="dna"]');
        if (dnaPill) dnaPill.click();
        const idA = document.getElementById("ucIdAInput");
        const idB = document.getElementById("ucIdBInput");
        const tA = document.getElementById("ucTextAInput");
        const tB = document.getElementById("ucTextBInput");
        if (idA) idA.value = "Human_INS_preproinsulin (4INS ctx)";
        if (idB) idB.value = "Mouse_Ins2_preproinsulin";
        if (tA) tA.value = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAG";
        if (tB) tB.value = "ATGGCCCTGTGGATGCGCTTCCTGCCCCTGCTGGCCCTGCTCTTCCTCTGGGAGTCCCACCCCACCCAGGCTTTTGTCAAGCAGCACCTTTGTGGTTCCCACCTGGTGGAGGCTCTCTACCTGGTGTGTGGGGAGCGTGGCTTCTTCTACACACCCATGTCCCGCCGTGAAGTGGAG";
        const stEl = document.getElementById("dpStatus");
        if (stEl) stEl.textContent = "Loaded curated Human vs Mouse Insulin preset (PDB 4INS context).";
        runDotplot();
      });
    }
    initV120Features();

    // =====================================================================
    // v1.3.0: Stats, Exploratory Omics (PCA/Volcano/Heatmap) & Capabilities
    // =====================================================================
    function initV130Features() {
      let capsLoaded = false;
      let lastOmicsData = null;

      async function loadCapabilities() {
        if (capsLoaded) return;
        const bar = document.getElementById("systemCapabilitiesBadges");
        if (!bar) return;
        try {
          const data = await fetchJsonCached(`${API_URL}/api/v1/system/capabilities`);
          capsLoaded = true;
          const items = [];
          Object.entries(data.python_packages || {}).forEach(([k, ok]) => {
            items.push(`<span class="prov-badge ${ok ? "prov-parsed" : "prov-inferred"}" style="opacity:${ok ? "1" : "0.65"};">${escHtml(k)}: ${ok ? "installed" : "absent"}</span>`);
          });
          Object.entries(data.external_tools || {}).forEach(([k, ok]) => {
            items.push(`<span class="prov-badge ${ok ? "prov-parsed" : "prov-inferred"}" style="opacity:${ok ? "1" : "0.65"};">${escHtml(k)}: ${ok ? "installed" : "absent"}</span>`);
          });
          bar.innerHTML = items.join("");
        } catch (_) {}
      }
      document.querySelector('[data-rep-sub="stats"]')?.addEventListener("click", loadCapabilities);

      document.getElementById("omicsLoadDemoBtn")?.addEventListener("click", () => {
        const csvEl = document.getElementById("omicsCsvInput");
        const grpEl = document.getElementById("omicsGroupsInput");
        if (csvEl) {
          csvEl.value = [
            "gene,ctrl_1,ctrl_2,ctrl_3,treat_1,treat_2,treat_3",
            "INS_DEMO,120,130,115,980,1050,940",
            "GCK_DEMO,300,290,310,320,305,295",
            "PDX1_DEMO,80,85,78,420,410,435",
            "MAFA_DEMO,40,42,38,260,255,270",
            "SLC2A2_DEMO,500,480,515,495,505,490",
            "GCG_DEMO,600,590,610,120,110,130",
            "SST_DEMO,450,440,460,95,88,102",
            "GAPDH_DEMO,1000,1020,990,1010,995,1005",
            "ACTB_DEMO,950,940,960,945,955,950",
            "IRS2_DEMO,210,200,220,215,205,212",
          ].join("\n");
        }
        if (grpEl) {
          grpEl.value = JSON.stringify({
            ctrl_1: "ctrl", ctrl_2: "ctrl", ctrl_3: "ctrl",
            treat_1: "treat", treat_2: "treat", treat_3: "treat",
          });
        }
        const st = document.getElementById("omicsStatus");
        if (st) st.textContent = "Loaded SYNTHETIC DEMO expression matrix (not real RNA-seq data).";
      });

      document.getElementById("omicsFileInput")?.addEventListener("change", (ev) => {
        const f = ev.target.files?.[0];
        if (!f) return;
        const r = new FileReader();
        r.onload = () => {
          const el = document.getElementById("omicsCsvInput");
          if (el) el.value = String(r.result || "");
        };
        r.readAsText(f);
      });

      function renderPcaSvg(pca) {
        const wrap = document.getElementById("omicsPcaSvgWrap");
        if (!wrap || !pca || !(pca.scores || []).length) return;
        const scores = pca.scores;
        const ev = pca.explained_variance_ratio || [];
        const xs = scores.map((s) => s.pc1 || 0);
        const ys = scores.map((s) => s.pc2 || 0);
        const xMin = Math.min(...xs), xMax = Math.max(...xs);
        const yMin = Math.min(...ys), yMax = Math.max(...ys);
        const xSpan = Math.max(1e-6, xMax - xMin);
        const ySpan = Math.max(1e-6, yMax - yMin);
        const w = 330, h = 230, pad = 34;
        const xOf = (v) => pad + ((v - xMin) / xSpan) * (w - pad * 2);
        const yOf = (v) => h - pad - ((v - yMin) / ySpan) * (h - pad * 2);
        const palette = ["#2563eb", "#ea580c", "#16a34a", "#7c3aed", "#dc2626"];
        const grps = Array.from(new Set(scores.map((s) => s.group || "unassigned")));
        const dots = scores.map((s) => {
          const col = palette[grps.indexOf(s.group || "unassigned") % palette.length];
          return `<circle cx="${xOf(s.pc1 || 0).toFixed(1)}" cy="${yOf(s.pc2 || 0).toFixed(1)}" r="5" fill="${col}" opacity="0.9"><title>${escHtml(s.sample)} (${escHtml(s.group)}): PC1=${s.pc1}, PC2=${s.pc2 || 0}</title></circle><text x="${(xOf(s.pc1 || 0) + 7).toFixed(1)}" y="${(yOf(s.pc2 || 0) + 3).toFixed(1)}" font-size="9" fill="#334155">${escHtml(s.sample)}</text>`;
        }).join("");
        wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);">
          <rect x="${pad}" y="${pad}" width="${w - pad * 2}" height="${h - pad * 2}" fill="#f8fafc" stroke="#cbd5e1"/>
          <text x="${w / 2}" y="18" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">PCA (SVD)</text>
          ${dots}
          <text x="${w / 2}" y="${h - 10}" font-size="9.5" text-anchor="middle" fill="#475569">PC1 (${((ev[0] || 0) * 100).toFixed(1)}%)</text>
          <text x="12" y="${h / 2}" font-size="9.5" text-anchor="middle" fill="#475569" transform="rotate(-90 12 ${h / 2})">PC2 (${((ev[1] || 0) * 100).toFixed(1)}%)</text>
        </svg>`;
      }

      function renderVolcanoSvg(de) {
        const wrap = document.getElementById("omicsVolcanoSvgWrap");
        if (!wrap) return;
        const pts = (de && de.volcano_points) || [];
        if (!pts.length) {
          wrap.innerHTML = `<div style="font-size:12.5px;color:var(--text-muted);padding:12px;border:1px dashed var(--studio-border-strong);border-radius:8px;">Provide 2 sample groups (≥2 replicates each) to compute exploratory DE volcano plot.</div>`;
          return;
        }
        const xs = pts.map((p) => p.log2_fold_change);
        const ys = pts.map((p) => p.neg_log10_fdr);
        const maxAbsX = Math.max(1.5, ...xs.map((v) => Math.abs(v)));
        const maxY = Math.max(2.0, ...ys);
        const w = 330, h = 230, pad = 34;
        const xOf = (v) => pad + ((v + maxAbsX) / (2 * maxAbsX)) * (w - pad * 2);
        const yOf = (v) => h - pad - (v / maxY) * (h - pad * 2);
        const fdrLineY = yOf(-Math.log10(0.05));
        const dots = pts.map((p, idx) => {
          const sig = p.fdr_q_value < 0.05 && Math.abs(p.log2_fold_change) >= 1.0;
          const col = sig ? (p.log2_fold_change > 0 ? "#dc2626" : "#2563eb") : "#64748b";
          return `<circle class="volcano-pt" data-vidx="${idx}" cx="${xOf(p.log2_fold_change).toFixed(1)}" cy="${yOf(p.neg_log10_fdr).toFixed(1)}" r="${sig ? 4.5 : 3}" fill="${col}" style="cursor:pointer;"><title>${escHtml(p.feature)}: log2FC=${p.log2_fold_change}, FDR=${p.fdr_q_value}</title></circle>`;
        }).join("");
        wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);">
          <rect x="${pad}" y="${pad}" width="${w - pad * 2}" height="${h - pad * 2}" fill="#f8fafc" stroke="#cbd5e1"/>
          <line x1="${pad}" y1="${fdrLineY.toFixed(1)}" x2="${w - pad}" y2="${fdrLineY.toFixed(1)}" stroke="#dc2626" stroke-dasharray="3,3"/>
          <text x="${w / 2}" y="18" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">Volcano Plot (Exploratory BH-FDR)</text>
          ${dots}
          <text x="${w / 2}" y="${h - 10}" font-size="9.5" text-anchor="middle" fill="#475569">log2 Fold Change (${escHtml(de.group_b)} vs ${escHtml(de.group_a)})</text>
          <text x="12" y="${h / 2}" font-size="9.5" text-anchor="middle" fill="#475569" transform="rotate(-90 12 ${h / 2})">−log10(FDR q)</text>
        </svg>`;
        wrap.querySelectorAll(".volcano-pt").forEach((el) => {
          el.addEventListener("click", () => {
            const pt = pts[Number(el.getAttribute("data-vidx"))];
            if (pt && typeof window.__sutraOpenInspector === "function") {
              window.__sutraOpenInspector({
                type: "omics_feature",
                identity: pt.feature,
                values: { log2FC: pt.log2_fold_change, "FDR q": pt.fdr_q_value, "t-stat": pt.t_statistic, "p approx": pt.p_value_approx },
                provenance: "exploratory_statistics",
                actions: [{ label: "Trace in SŪTRA", traceQuery: pt.feature }],
              });
            }
          });
        });
      }

      function renderHeatmapSvg(hm) {
        const wrap = document.getElementById("omicsHeatmapSvgWrap");
        if (!wrap || !hm || !(hm.features || []).length) return;
        const rows = hm.features.length, cols = hm.samples.length;
        const cw = Math.max(18, Math.min(34, Math.floor(200 / Math.max(1, cols))));
        const ch = 16, padL = 86, padT = 28, padB = 34;
        const w = padL + cols * cw + 12;
        const h = padT + rows * ch + padB;
        function zColor(z) {
          const t = Math.max(-2, Math.min(2, z)) / 2;
          if (t >= 0) {
            const g = Math.round(255 * (1 - t * 0.72));
            return `rgb(239,${g},${g})`;
          }
          const r = Math.round(255 * (1 + t * 0.75));
          return `rgb(${r},${r},246)`;
        }
        let cells = "";
        for (let r = 0; r < rows; r++) {
          cells += `<text x="${padL - 4}" y="${padT + r * ch + 11}" font-size="9" text-anchor="end" fill="#334155">${escHtml(hm.features[r].slice(0, 12))}</text>`;
          for (let c = 0; c < cols; c++) {
            const val = hm.values[r][c];
            cells += `<rect x="${padL + c * cw}" y="${padT + r * ch}" width="${cw - 1}" height="${ch - 1}" fill="${zColor(val)}"><title>${escHtml(hm.features[r])} / ${escHtml(hm.samples[c])}: z=${val}</title></rect>`;
          }
        }
        const sLabels = hm.samples.map((s, c) =>
          `<text x="${padL + c * cw + cw / 2}" y="${padT + rows * ch + 12}" font-size="8" text-anchor="middle" fill="#475569">${escHtml(s.slice(0, 7))}</text>`
        ).join("");
        wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:340px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);">
          <text x="${w / 2}" y="16" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">Top-${rows} Heatmap (Row Z-Score)</text>
          ${cells}${sLabels}
        </svg>`;
      }

      document.getElementById("omicsRunBtn")?.addEventListener("click", async () => {
        loadCapabilities();
        const stEl = document.getElementById("omicsStatus");
        const csv_text = (document.getElementById("omicsCsvInput")?.value || "").trim();
        if (!csv_text) {
          if (stEl) stEl.textContent = "Paste/upload a CSV/TSV matrix or click 'Load SYNTHETIC DEMO Matrix'.";
          return;
        }
        let groups = null;
        const gRaw = (document.getElementById("omicsGroupsInput")?.value || "").trim();
        if (gRaw) {
          try { groups = JSON.parse(gRaw); } catch (_) {
            if (stEl) stEl.textContent = "Sample Groups must be valid JSON object.";
            return;
          }
        }
        const normalization = document.getElementById("omicsNormSelect")?.value || "log2_cpm";
        const k_clusters = Number(document.getElementById("omicsKInput")?.value || 2);
        if (stEl) stEl.innerHTML = `<span class="sutra-inline-spinner"></span> Running PCA, clustering &amp; exploratory DE...`;
        try {
          const res = await fetch(`${API_URL}/api/v1/omics/explore`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ csv_text, groups, normalization, k_clusters }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          lastOmicsData = data;
          const expBtn = document.getElementById("omicsExportJsonBtn"); if (expBtn) expBtn.disabled = false;
          if (stEl) {
            stEl.textContent = `${data.n_features} features × ${data.n_samples} samples • Missing imputed=0: ${data.missing_values_imputed_zero} • ` +
              `DE sig (FDR < 0.05): ${data.differential_expression?.significant_fdr_0_05 ?? 0} [exploratory_statistics]`;
          }
          renderPcaSvg(data.pca);
          renderVolcanoSvg(data.differential_expression);
          renderHeatmapSvg(data.heatmap);
          const tblWrap = document.getElementById("omicsTableWrap");
          const rows = (data.differential_expression?.results || []).slice(0, 40).map((r) =>
            `<tr><td class="mono">${escHtml(r.feature)}</td><td>${r.log2_fold_change}</td><td>${r.t_statistic}</td><td>${r.p_value_approx}</td><td><strong>${r.fdr_q_value}</strong></td></tr>`
          ).join("");
          if (tblWrap) {
            tblWrap.innerHTML = rows
              ? `<table style="width:100%;font-size:12px;"><thead><tr><th>Feature</th><th>log2FC</th><th>t-stat</th><th>p (approx)</th><th>FDR q (BH)</th></tr></thead><tbody>${rows}</tbody></table>`
              : "";
          }
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      });

      document.getElementById("statsRegRunBtn")?.addEventListener("click", async () => {
        const parseNums = (s) => s.split(/[\s,]+/).filter(Boolean).map(Number);
        const x = parseNums(document.getElementById("statsRegXInput")?.value || "1,2,3,4,5");
        const y = parseNums(document.getElementById("statsRegYInput")?.value || "2.1,3.9,6.2,7.8,10.1");
        const wrap = document.getElementById("statsRegSvgWrap");
        try {
          const res = await fetch(`${API_URL}/api/v1/stats/regression`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ x, y }),
          });
          const d = await res.json();
          if (!res.ok) throw new Error(d.detail || `HTTP ${res.status}`);
          const pts = d.points || [];
          const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
          const xMin = Math.min(...xs), xMax = Math.max(...xs);
          const yMin = Math.min(...ys, d.slope * xMin + d.intercept);
          const yMax = Math.max(...ys, d.slope * xMax + d.intercept);
          const w = 330, h = 230, pad = 34;
          const xOf = (v) => pad + ((v - xMin) / Math.max(1e-6, xMax - xMin)) * (w - pad * 2);
          const yOf = (v) => h - pad - ((v - yMin) / Math.max(1e-6, yMax - yMin)) * (h - pad * 2);
          const dots = pts.map(([px, py]) => `<circle cx="${xOf(px).toFixed(1)}" cy="${yOf(py).toFixed(1)}" r="3.5" fill="#0f172a"/>`).join("");
          if (wrap) {
            wrap.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px;border:1px solid var(--studio-border-strong);border-radius:8px;background:var(--studio-surface);">
              <rect x="${pad}" y="${pad}" width="${w - pad * 2}" height="${h - pad * 2}" fill="#f8fafc" stroke="#cbd5e1"/>
              <line x1="${xOf(xMin).toFixed(1)}" y1="${yOf(d.slope * xMin + d.intercept).toFixed(1)}" x2="${xOf(xMax).toFixed(1)}" y2="${yOf(d.slope * xMax + d.intercept).toFixed(1)}" stroke="#2563eb" stroke-width="2"/>
              ${dots}
              <text x="${w / 2}" y="18" font-size="11" font-weight="700" text-anchor="middle" fill="#0f172a">OLS Fit: R²=${d.r_squared} (p≈${d.p_value_approx})</text>
              <text x="${w / 2}" y="${h - 10}" font-size="9" text-anchor="middle" fill="#475569">y = ${d.slope}x + ${d.intercept}</text>
            </svg>`;
          }
        } catch (e) {
          if (wrap) wrap.innerHTML = `<div class="error-msg">${escHtml(e.message || e)}</div>`;
        }
      });

      document.getElementById("omicsDownloadRBtn")?.addEventListener("click", async () => {
        const res = await fetch(`${API_URL}/api/v1/r/script`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ template_id: "omics_deseq2_pca" }),
        });
        const data = await res.json();
        if (!res.ok) return;
        const blob = new Blob([data.script || ""], { type: "text/plain" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = data.filename || "omics_deseq2_pca.R";
        a.click();
      });

      document.getElementById("omicsExportJsonBtn")?.addEventListener("click", () => {
        if (!lastOmicsData) return;
        const blob = new Blob([JSON.stringify(lastOmicsData, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = "sutra_omics_explore.json";
        a.click();
      });

      document.getElementById("clearOmicsBtn")?.addEventListener("click", () => {
        lastOmicsData = null;
        const expBtn = document.getElementById("omicsExportJsonBtn"); if (expBtn) expBtn.disabled = true;
        ["omicsCsvInput", "omicsGroupsInput", "statsRegXInput", "statsRegYInput"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
        ["omicsStatus", "omicsPcaSvgWrap", "omicsVolcanoSvgWrap", "omicsHeatmapSvgWrap", "statsRegSvgWrap", "omicsTableWrap"].forEach((id) => { const el = document.getElementById(id); if (el) el.innerHTML = ""; });
      });
    }
    initV130Features();

    // =====================================================================
    // v1.4.0: Persistent Workflows CRUD, Learning Lab & Accessibility
    // =====================================================================
    function initV140Features() {
      // --- 1. Persistent Workflows CRUD + Progress Bar ---
      function updateWfProgress(done, total, elapsedMs, labelOverride) {
        const card = document.getElementById("wfProgressCard");
        const lbl = document.getElementById("wfProgressLabel");
        const eta = document.getElementById("wfProgressEta");
        const bar = document.getElementById("wfProgressBar");
        if (!card) return;
        card.style.display = "block";
        const pct = total > 0 ? Math.round((done / total) * 100) : 0;
        if (lbl) lbl.textContent = labelOverride || `Step ${done} / ${total} (${pct}%)`;
        if (bar) bar.style.width = `${pct}%`;
        if (eta) {
          if (done >= total && total > 0) {
            eta.textContent = `Completed in ${(elapsedMs / 1000).toFixed(2)}s`;
          } else if (done > 0 && elapsedMs > 0) {
            const est = ((elapsedMs / done) * (total - done)) / 1000;
            eta.textContent = `ETA ~${est.toFixed(1)}s`;
          } else {
            eta.textContent = "Calculating...";
          }
        }
      }

      async function refreshSavedWorkflows() {
        const listEl = document.getElementById("wfSavedList");
        const stEl = document.getElementById("wfSavedStatus");
        if (!listEl) return;
        try {
          const res = await fetch(`${API_URL}/api/v1/workflows/saved`);
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
          const wfs = data.workflows || [];
          if (!wfs.length) {
            listEl.innerHTML = `<div style="font-size:12px;color:var(--text-muted);">No saved workflows yet.</div>`;
            return;
          }
          listEl.innerHTML = `<table style="width:100%;font-size:12px;"><thead><tr><th>Name</th><th>Steps</th><th>Runs</th><th>Actions</th></tr></thead><tbody>` +
            wfs.map((w) => `<tr>
              <td><strong>${escHtml(w.name)}</strong><div style="font-size:12px;color:var(--text-muted);">${escHtml(w.description || "")}</div></td>
              <td>${(w.steps || []).length}</td>
              <td>${w.run_count || 0}</td>
              <td style="white-space:nowrap;">
                <button type="button" class="export-btn wf-act-rerun" data-wf-id="${escHtml(w.wf_id)}" style="font-size:12px;padding:3px 6px;">Rerun</button>
                <button type="button" class="export-btn wf-act-dup" data-wf-id="${escHtml(w.wf_id)}" style="font-size:12px;padding:3px 6px;">Duplicate</button>
                <button type="button" class="export-btn wf-act-exp" data-wf-idx="${escHtml(w.wf_id)}" style="font-size:12px;padding:3px 6px;">Export</button>
                <button type="button" class="export-btn wf-act-del" data-wf-id="${escHtml(w.wf_id)}" style="font-size:12px;padding:3px 6px;color:var(--text-accent-rose);">Delete</button>
              </td>
            </tr>`).join("") + `</tbody></table>`;

          const byId = new Map(wfs.map((w) => [w.wf_id, w]));
          listEl.querySelectorAll(".wf-act-rerun").forEach((btn) => {
            btn.addEventListener("click", async () => {
              const id = btn.getAttribute("data-wf-id");
              const wf = byId.get(id);
              const t0 = performance.now();
              const stepCount = (wf?.steps || []).length || 1;
              updateWfProgress(0, stepCount, 0);
              try {
                const r = await fetch(`${API_URL}/api/v1/workflows/saved/${encodeURIComponent(id)}/rerun`, { method: "POST" });
                const d = await r.json();
                if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
                updateWfProgress(d.completed_steps || stepCount, d.total_steps || stepCount, performance.now() - t0);
                const out = document.getElementById("wfRunOutput");
                if (out) out.innerHTML = `<pre class="mono" style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:6px;padding:8px;overflow:auto;max-height:220px;">${escHtml(JSON.stringify(d.outputs || d, null, 2))}</pre>`;
                refreshSavedWorkflows();
              } catch (e) {
                if (stEl) stEl.textContent = "Rerun error: " + (e.message || e);
              }
            });
          });
          listEl.querySelectorAll(".wf-act-dup").forEach((btn) => {
            btn.addEventListener("click", async () => {
              const id = btn.getAttribute("data-wf-id");
              const r = await fetch(`${API_URL}/api/v1/workflows/saved/${encodeURIComponent(id)}/duplicate`, { method: "POST" });
              if (r.ok) { if (stEl) stEl.textContent = "Duplicated workflow."; refreshSavedWorkflows(); }
            });
          });
          listEl.querySelectorAll(".wf-act-del").forEach((btn) => {
            btn.addEventListener("click", async () => {
              const id = btn.getAttribute("data-wf-id");
              const r = await fetch(`${API_URL}/api/v1/workflows/saved/${encodeURIComponent(id)}`, { method: "DELETE" });
              if (r.ok) { if (stEl) stEl.textContent = "Deleted workflow."; refreshSavedWorkflows(); }
            });
          });
          listEl.querySelectorAll(".wf-act-exp").forEach((btn) => {
            btn.addEventListener("click", () => {
              const wf = byId.get(btn.getAttribute("data-wf-idx"));
              if (!wf) return;
              const blob = new Blob([JSON.stringify(wf, null, 2)], { type: "application/json" });
              const a = document.createElement("a");
              a.href = URL.createObjectURL(blob);
              a.download = `sutra_workflow_${wf.wf_id}.json`;
              a.click();
            });
          });
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      }

      document.querySelector('[data-rep-sub="workflows"]')?.addEventListener("click", refreshSavedWorkflows);
      document.getElementById("wfSavedRefreshBtn")?.addEventListener("click", refreshSavedWorkflows);
      document.getElementById("wfSaveBtn")?.addEventListener("click", async () => {
        const stEl = document.getElementById("wfSavedStatus");
        const name = (document.getElementById("wfSaveNameInput")?.value || "").trim();
        const description = (document.getElementById("wfSaveDescInput")?.value || "").trim();
        let steps = [];
        try {
          steps = JSON.parse(document.getElementById("wfSaveStepsInput")?.value || "[]");
        } catch (_) {
          if (stEl) stEl.textContent = "Steps must be valid JSON array.";
          return;
        }
        try {
          const r = await fetch(`${API_URL}/api/v1/workflows/saved`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, description, steps }),
          });
          const d = await r.json();
          if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
          if (stEl) stEl.textContent = `Saved '${d.name}'.`;
          refreshSavedWorkflows();
        } catch (e) {
          if (stEl) stEl.textContent = "Error: " + (e.message || e);
        }
      });
      document.getElementById("wfImportFile")?.addEventListener("change", (ev) => {
        const f = ev.target.files?.[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = async () => {
          const stEl = document.getElementById("wfSavedStatus");
          try {
            const r = await fetch(`${API_URL}/api/v1/workflows/saved`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ raw_json: String(reader.result || "") }),
            });
            const d = await r.json();
            if (!r.ok) throw new Error(d.detail || `HTTP ${r.status}`);
            if (stEl) stEl.textContent = `Imported '${d.name}'.`;
            refreshSavedWorkflows();
          } catch (e) {
            if (stEl) stEl.textContent = "Import failed: " + (e.message || e);
          }
        };
        reader.readAsText(f);
      });
      document.getElementById("clearWfSavedBtn")?.addEventListener("click", () => {
        const out = document.getElementById("wfRunOutput"); if (out) out.innerHTML = "";
        const card = document.getElementById("wfProgressCard"); if (card) card.style.display = "none";
        const st = document.getElementById("wfSavedStatus"); if (st) st.textContent = "";
      });

      // --- 2. Interactive Learning Lab (lazy-loaded via fetchJsonCached) ---
      let learnLoaded = false;
      async function loadLearningLab() {
        if (learnLoaded) return;
        const scBox = document.getElementById("learnScenariosBox");
        const qBox = document.getElementById("learnQuizBox");
        if (!scBox || !qBox) return;
        try {
          const [scData, qData] = await Promise.all([
            fetchJsonCached(`${API_URL}/api/v1/learning/scenarios`),
            fetchJsonCached(`${API_URL}/api/v1/learning/quiz`),
          ]);
          learnLoaded = true;
          scBox.innerHTML = (scData.scenarios || []).map((s) =>
            `<div style="background:var(--studio-surface-alt);border:1px solid var(--studio-border-strong);border-radius:8px;padding:10px;font-size:12px;">
              <strong style="color:var(--text-primary);">${escHtml(s.title)}</strong>
              <p style="margin:4px 0;color:var(--text-secondary);">${escHtml(s.summary)}</p>
              <div style="font-size:12.5px;color:var(--text-accent-sky);margin-bottom:4px;">${escHtml(s.grounded_fact)}</div>
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <span class="prov-badge prov-curated">${escHtml(s.source_module)}</span>
                <button type="button" class="export-btn learn-jump-btn" data-jump-view="${escHtml(s.try_in_view)}" style="font-size:12px;padding:2px 7px;">Try It</button>
              </div>
            </div>`
          ).join("");
          scBox.querySelectorAll(".learn-jump-btn").forEach((b) => {
            b.addEventListener("click", () => switchView(b.getAttribute("data-jump-view") || "analysis"));
          });
          qBox.innerHTML = `<h4 style="margin:6px 0;font-size:13px;color:var(--text-accent-indigo);">Self-Check Quiz (${(qData.questions || []).length} grounded items)</h4>` +
            (qData.questions || []).map((q, qi) =>
              `<div style="background:var(--studio-surface);border:1px solid var(--studio-border);border-radius:8px;padding:8px 10px;margin-bottom:6px;font-size:12px;">
                <div style="font-weight:600;margin-bottom:4px;">${qi + 1}. ${escHtml(q.question)}</div>
                <div style="display:flex;flex-wrap:wrap;gap:6px;">
                  ${(q.options || []).map((opt, oi) =>
                    `<button type="button" class="export-btn quiz-opt-btn" data-qi="${qi}" data-oi="${oi}" data-ci="${q.correct_index}" style="font-size:12.5px;padding:3px 8px;">${escHtml(opt)}</button>`
                  ).join("")}
                </div>
                <div class="quiz-fb" id="quizFb_${qi}" style="font-size:12.5px;margin-top:4px;color:var(--text-muted);"></div>
              </div>`
            ).join("");
          qBox.querySelectorAll(".quiz-opt-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
              const qi = Number(btn.getAttribute("data-qi"));
              const oi = Number(btn.getAttribute("data-oi"));
              const ci = Number(btn.getAttribute("data-ci"));
              const q = (qData.questions || [])[qi];
              const fb = document.getElementById(`quizFb_${qi}`);
              if (!fb || !q) return;
              if (oi === ci) {
                fb.style.color = "#15803d";
                fb.textContent = `Correct! ${q.explanation} [${q.source_module}]`;
              } else {
                fb.style.color = "#b91c1c";
                fb.textContent = `Not quite — try again. Hint: ${q.source_module}`;
              }
            });
          });
        } catch (e) {
          scBox.innerHTML = `<div class="error-msg">${escHtml(e.message || e)}</div>`;
        }
      }
      document.getElementById("learnLoadBtn")?.addEventListener("click", loadLearningLab);
      document.getElementById("learningLabCard")?.addEventListener("toggle", (e) => {
        if (e.currentTarget.open) loadLearningLab();
      });

      // --- 3. Accessibility: Focus restore handled centrally in Quick Jump / Inspector listener ---
    }
    initV140Features();

    // =====================================================================
    // v1.5.0: Light/Dark Theme, Global Error Boundary, Offline Banner,
    //         and 60-Second Guided Insulin Biological Thread Tour
    // =====================================================================
    function initV150Polish() {
      // --- 1. Light / Dark Theme Toggle ---
      const THEME_STORAGE_KEY = "sutra_theme";
      const themeBtn = document.getElementById("themeToggleBtn");
      const themeIcon = document.getElementById("themeToggleIcon");
      const themeLabel = document.getElementById("themeToggleLabel");

      function getCurrentTheme() {
        const attr = document.documentElement.getAttribute("data-theme");
        if (attr === "dark" || attr === "light") return attr;
        try {
          const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
          if (saved === "dark" || saved === "light") return saved;
        } catch (_) {}
        return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches)
          ? "dark"
          : "light";
      }

      function applyTheme(theme, persist = false) {
        const chosen = theme === "dark" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", chosen);
        if (themeBtn) {
          themeBtn.setAttribute("aria-pressed", chosen === "dark" ? "true" : "false");
          themeBtn.setAttribute(
            "aria-label",
            chosen === "dark" ? "Switch to Light theme" : "Switch to Dark theme"
          );
        }
        if (themeIcon) themeIcon.textContent = chosen === "dark" ? "\u2600" : "\u263E";
        if (themeLabel) themeLabel.textContent = chosen === "dark" ? "Light" : "Dark";
        if (persist) {
          try {
            window.localStorage.setItem(THEME_STORAGE_KEY, chosen);
          } catch (_) {}
        }
        if (typeof _lastProtHydroData !== "undefined" && _lastProtHydroData) {
          drawHydropathyChart(_lastProtHydroData);
        }
      }

      function toggleTheme() {
        const next = getCurrentTheme() === "dark" ? "light" : "dark";
        applyTheme(next, true);
        showToast(`Switched to ${next === "dark" ? "Dark" : "Light"} theme.`, [], 2500);
      }

      applyTheme(getCurrentTheme(), false);
      themeBtn?.addEventListener("click", toggleTheme);
      window.__sutraToggleTheme = toggleTheme;

      // --- 2. Offline / Local Server Unreachable Banner ---
      const offlineBanner = document.getElementById("sutraOfflineBanner");
      const offlineText = document.getElementById("sutraOfflineBannerText");
      const offlineRetryBtn = document.getElementById("sutraOfflineRetryBtn");
      const offlineDismissBtn = document.getElementById("sutraOfflineDismissBtn");
      let offlineDismissedForCycle = false;

      function showOfflineBanner(customMsg) {
        if (!offlineBanner || offlineDismissedForCycle) return;
        if (offlineText && customMsg) {
          offlineText.innerHTML = `<strong>Server unreachable / offline:</strong> ${escHtml(customMsg)}`;
        }
        offlineBanner.style.display = "block";
      }

      function hideOfflineBanner() {
        offlineDismissedForCycle = false;
        if (offlineBanner) offlineBanner.style.display = "none";
      }

      window.__sutraShowOfflineBanner = showOfflineBanner;
      window.__sutraHideOfflineBanner = hideOfflineBanner;

      offlineDismissBtn?.addEventListener("click", () => {
        offlineDismissedForCycle = true;
        if (offlineBanner) offlineBanner.style.display = "none";
      });

      offlineRetryBtn?.addEventListener("click", async () => {
        offlineDismissedForCycle = false;
        try {
          const r = await fetch(`${API_URL}/api/v1/health`, { cache: "no-store" });
          if (r.ok) {
            hideOfflineBanner();
            showToast("SŪTRA local server is reachable again.", [], 3000);
          } else {
            showOfflineBanner(`Health check returned HTTP ${r.status}. Run ./scripts/start_sutra.sh if needed.`);
          }
        } catch (_) {
          showOfflineBanner("Still unreachable. Run ./scripts/start_sutra.sh to start the local SŪTRA server, then retry.");
        }
      });

      window.addEventListener("offline", () => {
        offlineDismissedForCycle = false;
        showOfflineBanner("Your browser is offline. Cached UI shell remains available, while live analysis requires the local server (./scripts/start_sutra.sh).");
      });
      window.addEventListener("online", () => {
        hideOfflineBanner();
      });
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        showOfflineBanner("Your browser is offline. Cached UI shell remains available, while live analysis requires the local server (./scripts/start_sutra.sh).");
      }

      // --- 3. Global Error Boundary (non-spammy, escaped error toasts) ---
      let lastErrorMsg = "";
      let lastErrorAt = 0;

      function surfaceGlobalError(label, rawErr) {
        const msg = (rawErr && (rawErr.message || String(rawErr))) || "";
        if (!msg || /ResizeObserver loop/i.test(msg)) return;
        const clean = `${label}: ${msg}`.slice(0, 220);
        const now = Date.now();
        if (clean === lastErrorMsg && now - lastErrorAt < 4000) return;
        lastErrorMsg = clean;
        lastErrorAt = now;
        showToast(clean, [], 9000, true);
      }

      window.addEventListener("error", (errEvt) => {
        surfaceGlobalError("Unexpected UI error", errEvt.error || errEvt.message);
      });
      window.addEventListener("unhandledrejection", (rejEvt) => {
        const reason = rejEvt.reason;
        if (reason && reason.name === "AbortError") return;
        surfaceGlobalError("Unhandled async error", reason);
      });

      // --- 4. 60-Second Guided "Insulin Biological Thread" Tour Card ---
      const TOUR_KEY = "sutra_insulin_tour_v1";
      const tourCard = document.getElementById("insulinTourCard");
      const tourFill = document.getElementById("insulinTourProgressFill");
      const tourLabel = document.getElementById("insulinTourProgressLabel");
      const tourResetBtn = document.getElementById("insulinTourResetBtn");
      const tourDismissBtn = document.getElementById("insulinTourDismissBtn");
      let tourState = { done: [], dismissed: false };

      try {
        const raw = window.localStorage.getItem(TOUR_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && Array.isArray(parsed.done)) {
            tourState = { done: parsed.done, dismissed: !!parsed.dismissed };
          }
        }
      } catch (_) {}

      function saveTourState() {
        try {
          window.localStorage.setItem(TOUR_KEY, JSON.stringify(tourState));
        } catch (_) {}
      }

      function renderTourState() {
        if (!tourCard) return;
        tourCard.style.display = tourState.dismissed ? "none" : "block";
        const doneSet = new Set(tourState.done);
        const pct = Math.round((doneSet.size / 6) * 100);
        if (tourFill) tourFill.style.width = `${pct}%`;
        if (tourLabel) tourLabel.textContent = `${doneSet.size} / 6 done`;
        tourCard.querySelectorAll("[data-tour-step]").forEach((btn) => {
          const stepNum = Number(btn.getAttribute("data-tour-step"));
          btn.classList.toggle("is-done", doneSet.has(stepNum));
          btn.classList.toggle("is-current", !doneSet.has(stepNum) && stepNum === (doneSet.size + 1));
        });
      }

      function runTourStep(stepNum) {
        if (!tourState.done.includes(stepNum)) {
          tourState.done.push(stepNum);
          saveTourState();
          renderTourState();
        }
        if (stepNum === 1) {
          switchView("databases");
          const el = document.getElementById("dbNcbiInput");
          if (el) el.value = "NM_000207.3";
          document.getElementById("dbNcbiFetchBtn")?.click();
        } else if (stepNum === 2) {
          switchView("rna");
          const sub = document.querySelector('#rnaSubNavBar [data-rna-sub="splicing"]');
          if (sub) sub.click();
        } else if (stepNum === 3) {
          switchView("damage");
          document.getElementById("dmgLoadInsulinBtn")?.click();
          const tSel = document.getElementById("dmgTypeSelect");
          if (tSel) tSel.value = "uv_pyrimidine_dimer";
          document.getElementById("dmgRunBtn")?.click();
        } else if (stepNum === 4) {
          switchView("protein");
        } else if (stepNum === 5) {
          switchView("structure");
          const b = document.querySelector('.struct-live-pdb-btn[data-pdb="4INS"]');
          if (b) b.click();
        } else if (stepNum === 6) {
          switchView("reports");
          const sub = document.querySelector('#repSubNavBar [data-rep-sub="center"]');
          if (sub) sub.click();
          document.getElementById("repLoadBundleBtn")?.click();
        }
      }

      if (tourCard) {
        tourCard.querySelectorAll("[data-tour-step]").forEach((btn) => {
          btn.addEventListener("click", () => runTourStep(Number(btn.getAttribute("data-tour-step"))));
        });
      }
      tourResetBtn?.addEventListener("click", () => {
        tourState = { done: [], dismissed: false };
        saveTourState();
        renderTourState();
      });
      tourDismissBtn?.addEventListener("click", () => {
        tourState.dismissed = true;
        saveTourState();
        renderTourState();
      });
      renderTourState();

      window.__sutraStartInsulinTour = () => {
        tourState.dismissed = false;
        saveTourState();
        renderTourState();
        switchView("home");
        tourCard?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      };
    }
    initV150Polish();

    // 2. Reference catalogs are lazy-loaded & cached on demand when tabs open
    // (Codons, Biology, Pathways, Databases, ncRNA).

    // 3. Resolve initial view from URL hash
    const initialHash = (window.location.hash || "").replace("#", "");
    if (["home", "compare", "codons", "analysis", "biology", "rna", "mutation", "damage", "protein", "structure", "pathways", "reports", "projects", "databases", "history", "library"].includes(initialHash)) {
      switchView(initialHash, false);
    } else {
      switchView("analysis", false);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApp);
  } else {
    initApp();
  }

})();
