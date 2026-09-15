const API_URL = "http://127.0.0.1:8000";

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

let selectedFile = null;
let lastResults = null;
let lastSelectedOrf = null;
let currentSequenceDetail = null;
let lastCompareResult = null;

// ---------- File selection ----------

function setSelectedFile(file) {
  selectedFile = file;
  analyzeBtn.disabled = !file;
  statusDiv.textContent = file ? `Selected: ${file.name}` : "";
}

fileInput.addEventListener("change", (e) => {
  setSelectedFile(e.target.files[0]);
});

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
  if (e.dataTransfer.files.length > 0) {
    setSelectedFile(e.dataTransfer.files[0]);
  }
});

// ---------- Analyze (summary) ----------

analyzeBtn.addEventListener("click", async () => {
  if (!selectedFile) return;

  errorDiv.textContent = "";
  warningsDiv.textContent = "";
  overviewCard.style.display = "none";
  chartCard.style.display = "none";
  detailCard.style.display = "none";
  statusDiv.textContent = "Analyzing...";
  analyzeBtn.disabled = true;

  const formData = new FormData();
  formData.append("file", selectedFile);

  try {
    const response = await fetch(`${API_URL}/api/v1/analyze`, { method: "POST", body: formData });
    const data = await response.json();

    if (!response.ok) {
      errorDiv.textContent = `Error: ${data.detail || "Unknown error"}`;
      statusDiv.textContent = "";
      return;
    }

    statusDiv.textContent = `Done. ${data.sequence_count} sequence(s) analyzed.`;
    if (data.validation_warnings && data.validation_warnings.length > 0) {
      warningsDiv.textContent = "Warnings: " + data.validation_warnings.join(" | ");
    }

    lastResults = data.results;
    renderOverviewTable(data.results);
    drawGcChart(data.results);
    overviewCard.style.display = "block";
    chartCard.style.display = "block";
  } catch (err) {
    errorDiv.textContent = `SUTRA backend unreachable. Analysis requires the SUTRA server to be running at ${API_URL}. This app works offline for browsing the interface, but analysis always needs a live connection to the backend. (${err.message})`;
    statusDiv.textContent = "";
  } finally {
    analyzeBtn.disabled = false;
  }
});

// ---------- Overview table ----------

function renderOverviewTable(results) {
  if (!results || results.length === 0) {
    overviewTable.innerHTML = "<tr><td>No results.</td></tr>";
    return;
  }

  const columns = Object.keys(results[0]);
  let html = "<thead><tr>";
  for (const col of columns) html += `<th>${col}</th>`;
  html += "</tr></thead><tbody>";

  for (const row of results) {
    html += `<tr class="clickable-row" data-seq-id="${row.sequence_id}">`;
    for (const col of columns) html += `<td>${row[col]}</td>`;
    html += "</tr>";
  }
  html += "</tbody>";
  overviewTable.innerHTML = html;

  document.querySelectorAll("#overviewTable tr.clickable-row").forEach((row) => {
    row.addEventListener("click", () => {
      document.querySelectorAll("#overviewTable tr").forEach((r) => r.classList.remove("selected-row"));
      row.classList.add("selected-row");
      loadSequenceDetail(row.dataset.seqId);
    });
  });
}

// ---------- GC chart (canvas) ----------

function drawGcChart(results) {
  const canvas = document.getElementById("gcChart");
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const padding = 50;
  const chartWidth = canvas.width - padding * 2;
  const chartHeight = canvas.height - padding * 2;
  const barWidth = (chartWidth / results.length) * 0.5;
  const gap = (chartWidth / results.length) * 0.5;

  ctx.strokeStyle = "#ccc";
  ctx.beginPath();
  ctx.moveTo(padding, padding);
  ctx.lineTo(padding, padding + chartHeight);
  ctx.lineTo(padding + chartWidth, padding + chartHeight);
  ctx.stroke();

  ctx.fillStyle = "#555";
  ctx.font = "11px Arial";
  ctx.textAlign = "right";
  for (let pct = 0; pct <= 100; pct += 25) {
    const y = padding + chartHeight - (pct / 100) * chartHeight;
    ctx.fillText(pct + "%", padding - 8, y + 4);
    ctx.strokeStyle = "#eee";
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
    ctx.font = "11px Arial";
    ctx.fillText(row.sequence_id, x + barWidth / 2, padding + chartHeight + 16);
    ctx.fillText(row.gc_percent + "%", x + barWidth / 2, y - 6);
  });
}

// ---------- Sequence detail ----------

async function loadSequenceDetail(sequenceId) {
  detailCard.style.display = "block";
  document.getElementById("detailTitle").textContent = "Loading " + sequenceId + "...";

  const formData = new FormData();
  formData.append("file", selectedFile);
  formData.append("sequence_id", sequenceId);

  try {
    const response = await fetch(`${API_URL}/api/v1/analyze/detail`, { method: "POST", body: formData });
    const data = await response.json();

    if (!response.ok) {
      document.getElementById("detailTitle").textContent = "Error";
      document.getElementById("detailDescription").textContent = data.detail || "Unknown error";
      return;
    }

    renderSequenceDetail(data);
    detailCard.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    document.getElementById("detailTitle").textContent = "Request failed";
    document.getElementById("detailDescription").textContent = err.message;
  }
}

function renderSequenceDetail(data) {
  document.getElementById("detailTitle").textContent = data.sequence_id;
  document.getElementById("detailDescription").textContent = data.description;

  const stats = document.getElementById("detailStats");
  stats.innerHTML = `
    <div class="stat-box"><div class="label">Length</div><div class="value">${data.length} bp</div></div>
    <div class="stat-box"><div class="label">GC%</div><div class="value">${data.gc_percent.toFixed(2)}%</div></div>
    <div class="stat-box"><div class="label">AT%</div><div class="value">${data.at_percent.toFixed(2)}%</div></div>
    <div class="stat-box"><div class="label">ORFs found</div><div class="value">${data.orf_count}</div></div>
    <div class="stat-box"><div class="label">Ambiguous bases</div><div class="value">${data.ambiguous_base_count}</div></div>
    <div class="stat-box"><div class="label">Tm estimate</div><div class="value">${data.melting_temp_estimate}</div></div>
  `;

  drawCompositionChart(data.base_counts);
  renderOrfTrack(data);
  renderCodonUsageTable(data.codon_usage);
  document.getElementById("revCompBlock").textContent = data.reverse_complement;

  // Default translation explorer to the longest ORF
  if (data.orfs && data.orfs.length > 0) {
    renderCodonStrip(data.orfs[0]);
  } else {
    document.getElementById("codonStrip").innerHTML = "<p>No ORFs found for this sequence.</p>";
  }

  lastSelectedOrf = data;
  currentSequenceDetail = data;
}

// ---------- Composition chart ----------

function drawCompositionChart(baseCounts) {
  const canvas = document.getElementById("compositionChart");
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

  ctx.strokeStyle = "#ccc";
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
    ctx.font = "13px Arial";
    ctx.fillText(base, x + barWidth / 2, padding + chartHeight + 20);
    ctx.font = "11px Arial";
    ctx.fillText(count, x + barWidth / 2, y - 6);
  });
}

// ---------- ORF Explorer (visual track) ----------

function renderOrfTrack(data) {
  const track = document.getElementById("orfTrack");
  track.innerHTML = "";

  if (!data.orfs || data.orfs.length === 0) {
    track.innerHTML = "<p style='padding:10px;'>No ORFs found.</p>";
    return;
  }

  const seqLength = data.length;
  const trackWidth = track.clientWidth || 1000;
  const laneHeight = 18;

  data.orfs.forEach((orf, i) => {
    const bar = document.createElement("div");
    const leftPct = (Math.min(orf.start, orf.end) / seqLength) * 100;
    const widthPct = (orf.length / seqLength) * 100;
    bar.className = "orf-bar " + (orf.strand === "+" ? "forward" : "reverse");
    bar.style.left = leftPct + "%";
    bar.style.width = Math.max(widthPct, 0.5) + "%";
    bar.style.top = (10 + (i % 4) * (laneHeight + 4)) + "px";
    bar.title = `Frame ${orf.frame > 0 ? "+" + orf.frame : orf.frame}, ${orf.start}-${orf.end}, ${orf.length} nt`;
    bar.addEventListener("click", () => {
      renderCodonStrip(orf);
      showOrfSelectedInfo(orf);
      document.querySelector('.tab-btn[data-tab="translation"]').click();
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
  info.innerHTML = `
    <div class="card" style="padding:12px; background:#f7f9fb;">
      <strong>Selected ORF:</strong> Frame ${orf.frame > 0 ? "+" + orf.frame : orf.frame},
      strand ${orf.strand}, position ${orf.start}-${orf.end}, length ${orf.length} nt
      <div class="mono" style="margin-top:8px;">${orf.translation}</div>
    </div>
  `;
}

// ---------- Translation Explorer (codon strip) ----------

function renderCodonStrip(orf) {
  const strip = document.getElementById("codonStrip");
  strip.innerHTML = "";

  const nt = orf.nt_sequence;
  if (!nt) {
    strip.innerHTML = "<p>No nucleotide data available for this ORF.</p>";
    return;
  }

  const translation = orf.translation;
  const stopCodons = new Set(["TAA", "TAG", "TGA"]);

  for (let i = 0; i < nt.length - 2; i += 3) {
    const codon = nt.substring(i, i + 3);
    const aaIndex = i / 3;
    const aa = aaIndex < translation.length ? translation[aaIndex] : (stopCodons.has(codon) ? "*" : "?");

    const box = document.createElement("div");
    box.className = "codon-box" + (stopCodons.has(codon) ? " stop" : "");
    box.innerHTML = `<div class="nt">${codon}</div><div class="aa">${aa}</div>`;
    strip.appendChild(box);
  }
}

// ---------- Codon usage table ----------

function renderCodonUsageTable(codonUsage) {
  const table = document.getElementById("codonUsageTable");
  if (!codonUsage || codonUsage.length === 0) {
    table.innerHTML = "<tr><td>No codon usage data.</td></tr>";
    return;
  }

  let html = "<thead><tr><th>Codon</th><th>Amino Acid</th><th>Count</th><th>Percent</th></tr></thead><tbody>";
  for (const c of codonUsage) {
    html += `<tr><td class="mono">${c.codon}</td><td>${c.amino_acid}</td><td>${c.count}</td><td>${c.percent.toFixed(2)}%</td></tr>`;
  }
  html += "</tbody>";
  table.innerHTML = html;
}

// ---------- Tabs ----------

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById("panel-" + btn.dataset.tab).classList.add("active");
  });
});

// =========================================================================
// SŪTRA Top-Level Navigation (Analysis vs Comparison vs Codon Explorer)
// =========================================================================

const navAnalysisBtn = document.getElementById("navAnalysisBtn");
const navCompareBtn = document.getElementById("navCompareBtn");
const navCodonBtn = document.getElementById("navCodonBtn");
const viewAnalysis = document.getElementById("viewAnalysis");
const viewCompare = document.getElementById("viewCompare");
const viewCodons = document.getElementById("viewCodons");

function switchView(viewName) {
  const views = [
    { name: "analysis", btn: navAnalysisBtn, panel: viewAnalysis },
    { name: "compare", btn: navCompareBtn, panel: viewCompare },
    { name: "codons", btn: navCodonBtn, panel: viewCodons },
  ];

  views.forEach((v) => {
    if (v.btn && v.panel) {
      if (v.name === viewName) {
        v.btn.classList.add("active");
        v.panel.classList.add("active");
        v.panel.style.display = "block";
      } else {
        v.btn.classList.remove("active");
        v.panel.classList.remove("active");
        v.panel.style.display = "none";
      }
    }
  });

  if (viewName === "codons") {
    initCodonExplorer();
  }
}

if (navAnalysisBtn) navAnalysisBtn.addEventListener("click", () => switchView("analysis"));
if (navCompareBtn) navCompareBtn.addEventListener("click", () => switchView("compare"));
if (navCodonBtn) navCodonBtn.addEventListener("click", () => switchView("codons"));

// =========================================================================
// Comparison Sub-Modes & State Management
// =========================================================================

const subModeTwoFilesBtn = document.getElementById("subModeTwoFilesBtn");
const subModeMultiFastaBtn = document.getElementById("subModeMultiFastaBtn");
const panelTwoFiles = document.getElementById("panelTwoFiles");
const panelMultiFasta = document.getElementById("panelMultiFasta");

let currentCompareMode = "two-files"; // "two-files" | "multi-fasta"

function setComparisonMode(mode) {
  currentCompareMode = mode;
  if (mode === "multi-fasta") {
    subModeMultiFastaBtn.classList.add("active");
    subModeMultiFastaBtn.setAttribute("aria-selected", "true");
    subModeTwoFilesBtn.classList.remove("active");
    subModeTwoFilesBtn.setAttribute("aria-selected", "false");
    panelMultiFasta.style.display = "block";
    panelTwoFiles.style.display = "none";
  } else {
    subModeTwoFilesBtn.classList.add("active");
    subModeTwoFilesBtn.setAttribute("aria-selected", "true");
    subModeMultiFastaBtn.classList.remove("active");
    subModeMultiFastaBtn.setAttribute("aria-selected", "false");
    panelTwoFiles.style.display = "block";
    panelMultiFasta.style.display = "none";
  }
  clearComparisonErrors();
}

if (subModeTwoFilesBtn && subModeMultiFastaBtn) {
  subModeTwoFilesBtn.addEventListener("click", () => setComparisonMode("two-files"));
  subModeMultiFastaBtn.addEventListener("click", () => setComparisonMode("multi-fasta"));
}

// =========================================================================
// Client-side FASTA Header & Sequence Extractor
// =========================================================================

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
          seq: currentSeq.join(""),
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
      seq: currentSeq.join(""),
    });
  }

  return sequences;
}

// =========================================================================
// Mode 1: Two Separate FASTA Files
// =========================================================================

const dropZoneA = document.getElementById("dropZoneA");
const dropZoneB = document.getElementById("dropZoneB");
const fileInputA = document.getElementById("fileInputA");
const fileInputB = document.getElementById("fileInputB");
const fileBadgeA = document.getElementById("fileBadgeA");
const fileBadgeB = document.getElementById("fileBadgeB");
const compareBtnTwoFiles = document.getElementById("compareBtnTwoFiles");

let compareFileA = null;
let compareFileB = null;
let parsedSeqA = null;
let parsedSeqB = null;

async function handleFileASelected(file) {
  if (!file) return;
  compareFileA = file;
  fileBadgeA.textContent = `Reading ${file.name}...`;
  try {
    const seqs = await parseFastaFile(file);
    if (seqs.length === 0) {
      fileBadgeA.className = "file-summary-badge";
      fileBadgeA.textContent = `Error: No FASTA sequences found in ${file.name}`;
      parsedSeqA = null;
    } else {
      parsedSeqA = seqs[0];
      fileBadgeA.className = "file-summary-badge ready";
      fileBadgeA.textContent = `${file.name} (${parsedSeqA.id}, ${parsedSeqA.seq.length} nt)`;
    }
  } catch (err) {
    fileBadgeA.className = "file-summary-badge";
    fileBadgeA.textContent = `Error reading ${file.name}`;
    parsedSeqA = null;
  }
  updateTwoFilesButtonState();
}

async function handleFileBSelected(file) {
  if (!file) return;
  compareFileB = file;
  fileBadgeB.textContent = `Reading ${file.name}...`;
  try {
    const seqs = await parseFastaFile(file);
    if (seqs.length === 0) {
      fileBadgeB.className = "file-summary-badge";
      fileBadgeB.textContent = `Error: No FASTA sequences found in ${file.name}`;
      parsedSeqB = null;
    } else {
      parsedSeqB = seqs[0];
      fileBadgeB.className = "file-summary-badge ready";
      fileBadgeB.textContent = `${file.name} (${parsedSeqB.id}, ${parsedSeqB.seq.length} nt)`;
    }
  } catch (err) {
    fileBadgeB.className = "file-summary-badge";
    fileBadgeB.textContent = `Error reading ${file.name}`;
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
      if (e.target.files.length > 0) handler(e.target.files[0]);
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
      if (e.dataTransfer.files.length > 0) handler(e.dataTransfer.files[0]);
    });
  });
}

// =========================================================================
// Mode 2: Single Multi-FASTA File
// =========================================================================

const dropZoneMulti = document.getElementById("dropZoneMulti");
const fileInputMulti = document.getElementById("fileInputMulti");
const fileBadgeMulti = document.getElementById("fileBadgeMulti");
const multiSelectGrid = document.getElementById("multiSelectGrid");
const seqSelectA = document.getElementById("seqSelectA");
const seqSelectB = document.getElementById("seqSelectB");
const compareBtnMulti = document.getElementById("compareBtnMulti");

let compareMultiFile = null;
let multiParsedSeqs = [];

async function handleMultiFileSelected(file) {
  if (!file) return;
  compareMultiFile = file;
  fileBadgeMulti.textContent = `Reading ${file.name}...`;
  clearComparisonErrors();
  multiSelectGrid.style.display = "none";
  compareBtnMulti.disabled = true;

  try {
    const seqs = await parseFastaFile(file);
    if (seqs.length === 0) {
      fileBadgeMulti.className = "file-summary-badge";
      fileBadgeMulti.textContent = `No FASTA sequences found in ${file.name}`;
      multiParsedSeqs = [];
      return;
    }

    multiParsedSeqs = seqs;

    if (seqs.length < 2) {
      fileBadgeMulti.className = "file-summary-badge";
      fileBadgeMulti.textContent = `${file.name} contains only 1 sequence (${seqs[0].id}). Multi-FASTA comparison requires at least 2 sequences.`;
      showComparisonError(`File '${file.name}' contains only 1 sequence ('${seqs[0].id}'). Multi-FASTA comparison requires at least 2 distinct sequences.`);
      return;
    }

    fileBadgeMulti.className = "file-summary-badge ready";
    fileBadgeMulti.textContent = `${file.name} — ${seqs.length} sequences detected`;

    seqSelectA.innerHTML = '<option value="">-- Select Sequence A --</option>';
    seqSelectB.innerHTML = '<option value="">-- Select Sequence B --</option>';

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
    multiSelectGrid.style.display = "grid";

    validateMultiSelection();
  } catch (err) {
    fileBadgeMulti.className = "file-summary-badge";
    fileBadgeMulti.textContent = `Error reading ${file.name}: ${err.message}`;
    showComparisonError(`Could not parse FASTA file: ${err.message}`);
  }
}

function validateMultiSelection() {
  if (!seqSelectA || !seqSelectB) return false;
  const valA = seqSelectA.value;
  const valB = seqSelectB.value;
  const warningsDiv = document.getElementById("compareWarnings");

  if (!valA || !valB) {
    compareBtnMulti.disabled = true;
    warningsDiv.textContent = "";
    return false;
  }

  if (valA === valB) {
    compareBtnMulti.disabled = true;
    warningsDiv.textContent = "Warning: Sequence A and Sequence B must be different sequences.";
    return false;
  }

  warningsDiv.textContent = "";
  compareBtnMulti.disabled = false;
  return true;
}

if (seqSelectA && seqSelectB) {
  seqSelectA.addEventListener("change", validateMultiSelection);
  seqSelectB.addEventListener("change", validateMultiSelection);
}

if (fileInputMulti && dropZoneMulti) {
  fileInputMulti.addEventListener("change", (e) => {
    if (e.target.files.length > 0) handleMultiFileSelected(e.target.files[0]);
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
    if (e.dataTransfer.files.length > 0) handleMultiFileSelected(e.dataTransfer.files[0]);
  });
}

// =========================================================================
// Execute Sequence Comparison (API Invocation & State Handling)
// =========================================================================

let isComparing = false;
const compareStatusDiv = document.getElementById("compareStatus");
const compareErrorDiv = document.getElementById("compareError");
const compareResultsCard = document.getElementById("compareResultsCard");

function clearComparisonErrors() {
  if (compareStatusDiv) compareStatusDiv.textContent = "";
  if (compareErrorDiv) compareErrorDiv.textContent = "";
  const warningsDiv = document.getElementById("compareWarnings");
  if (warningsDiv) warningsDiv.textContent = "";
}

function showComparisonError(msg) {
  if (compareErrorDiv) compareErrorDiv.textContent = msg;
  if (compareStatusDiv) compareStatusDiv.textContent = "";
}

async function executeComparison() {
  if (isComparing) return;

  clearComparisonErrors();
  if (compareResultsCard) compareResultsCard.style.display = "none";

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
  } else {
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
  }

  isComparing = true;
  if (compareBtnTwoFiles) compareBtnTwoFiles.disabled = true;
  if (compareBtnMulti) compareBtnMulti.disabled = true;
  if (compareStatusDiv) compareStatusDiv.textContent = "Comparing sequences...";

  try {
    const response = await fetch(`${API_URL}/api/v1/compare`, {
      method: "POST",
      body: formData,
    });

    const data = await response.json();

    if (!response.ok) {
      showComparisonError(`Error: ${data.detail || "Comparison request failed"}`);
      return;
    }

    renderComparisonResults(data, seqAString, seqBString);
    if (compareStatusDiv) compareStatusDiv.textContent = "Comparison complete.";
    if (compareResultsCard) {
      compareResultsCard.style.display = "block";
      compareResultsCard.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (err) {
    showComparisonError(
      `SUTRA backend unreachable. Comparison requires the SUTRA server to be running at ${API_URL}. This app works offline for browsing the interface, but comparison always needs a live connection to the backend. (${err.message})`
    );
  } finally {
    isComparing = false;
    updateTwoFilesButtonState();
    validateMultiSelection();
  }
}

if (compareBtnTwoFiles) compareBtnTwoFiles.addEventListener("click", executeComparison);
if (compareBtnMulti) compareBtnMulti.addEventListener("click", executeComparison);

// =========================================================================
// Render Comparison Results, Metrics & Positional Track
// =========================================================================

function renderComparisonResults(data, seqAStr, seqBStr) {
  document.getElementById("compareResultTitle").textContent = `${data.sequence_a_id} vs ${data.sequence_b_id}`;
  document.getElementById("compareResultBadge").textContent = `${data.percent_identity.toFixed(2)}%`;

  // Scientific disclaimer
  document.getElementById("disclaimerComparedLen").textContent = `${data.compared_length} nt`;
  const unequalNotice = document.getElementById("disclaimerUnequalLen");
  if (data.length_a !== data.length_b) {
    unequalNotice.style.display = "block";
    unequalNotice.innerHTML = `<em>Notice:</em> Sequences differ in length (${data.length_a} nt vs ${data.length_b} nt). Only the overlapping region (first ${data.compared_length} nt) was compared.`;
  } else {
    unequalNotice.style.display = "none";
  }

  // Summary Metrics Grid
  document.getElementById("statSeqA").textContent = data.sequence_a_id;
  document.getElementById("statSeqB").textContent = data.sequence_b_id;
  document.getElementById("statLenA").textContent = `${data.length_a} nt`;
  document.getElementById("statLenB").textContent = `${data.length_b} nt`;
  document.getElementById("statComparedLen").textContent = `${data.compared_length} nt`;
  document.getElementById("statMatches").textContent = data.matches;
  document.getElementById("statMismatches").textContent = data.mismatches;
  document.getElementById("statPercent").textContent = `${data.percent_identity.toFixed(2)}%`;

  // Positional Identity Meter
  const matchPct = data.compared_length > 0 ? (data.matches / data.compared_length) * 100 : 0;
  const mismatchPct = data.compared_length > 0 ? (data.mismatches / data.compared_length) * 100 : 0;

  document.getElementById("meterValueText").textContent = `${data.percent_identity.toFixed(2)}% Identity`;
  document.getElementById("meterFillMatch").style.width = `${matchPct}%`;
  document.getElementById("meterFillMismatch").style.width = `${mismatchPct}%`;
  document.getElementById("meterMatchCount").textContent = data.matches;
  document.getElementById("meterMismatchCount").textContent = data.mismatches;

  const tailNote = document.getElementById("meterTailNote");
  if (data.length_a !== data.length_b) {
    const diff = Math.abs(data.length_a - data.length_b);
    tailNote.textContent = `| Uncompared overhang: ${diff} nt in longer sequence`;
  } else {
    tailNote.textContent = "";
  }

  // Positional Track or Fallback
  const fallbackMsg = document.getElementById("positionalFallbackMsg");
  const trackLegend = document.getElementById("trackLegend");
  const inspector = document.getElementById("positionInspector");
  const trackContainer = document.getElementById("positionalTrackContainer");

  if (!data.positional_detail_included || !data.positional_matches) {
    fallbackMsg.style.display = "block";
    trackLegend.style.display = "none";
    inspector.style.display = "none";
    trackContainer.innerHTML = "";
    return;
  }

  fallbackMsg.style.display = "none";
  trackLegend.style.display = "flex";
  inspector.style.display = "flex";

  renderPositionalTrack(
    data.positional_matches,
    seqAStr,
    seqBStr,
    data.sequence_a_id,
    data.sequence_b_id
  );

  lastCompareResult = data;
}

function renderPositionalTrack(positionalMatches, seqAStr, seqBStr, seqAId, seqBId) {
  const container = document.getElementById("positionalTrackContainer");
  container.innerHTML = "";
  const total = positionalMatches.length;
  const CHUNK_SIZE = 50;

  // Initialize inspector with first position
  updateInspector(0, positionalMatches[0], seqAStr, seqBStr, seqAId, seqBId, total);

  const fragment = document.createDocumentFragment();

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

      cell.addEventListener("mouseenter", () => {
        updateInspector(i, isMatch, seqAStr, seqBStr, seqAId, seqBId, total);
      });

      cell.addEventListener("click", () => {
        container.querySelectorAll(".pos-cell.selected").forEach((c) => c.classList.remove("selected"));
        cell.classList.add("selected");
        updateInspector(i, isMatch, seqAStr, seqBStr, seqAId, seqBId, total);
      });

      cell.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          cell.click();
        }
      });

      cellsGroup.appendChild(cell);
    }

    row.appendChild(cellsGroup);

    const rulerEnd = document.createElement("span");
    rulerEnd.className = "pos-ruler-end";
    rulerEnd.textContent = end;
    row.appendChild(rulerEnd);

    fragment.appendChild(row);
  }

  container.appendChild(fragment);
}

function updateInspector(index, isMatch, seqAStr, seqBStr, seqAId, seqBId, totalLen) {
  const badge = document.getElementById("inspStatusBadge");
  if (!badge) return;
  badge.className = `inspector-badge ${isMatch ? "match" : "mismatch"}`;
  badge.textContent = isMatch ? "Match" : "Mismatch";

  document.getElementById("inspPosNum").textContent = index + 1;
  document.getElementById("inspTotalLen").textContent = totalLen;

  const ntsDiv = document.getElementById("inspNts");
  if (seqAStr && seqBStr && index < seqAStr.length && index < seqBStr.length) {
    const baseA = seqAStr[index].toUpperCase();
    const baseB = seqBStr[index].toUpperCase();
    ntsDiv.innerHTML = `<strong>${seqAId}:</strong> <span style="color:#2980b9;">${baseA}</span> &nbsp;|&nbsp; <strong>${seqBId}:</strong> <span style="color:#2980b9;">${baseB}</span>`;
  } else {
    ntsDiv.textContent = "";
  }
}

// =========================================================================
// M-CODON-EXPLORER: Standard Genetic Code Reference Platform
// =========================================================================

let allCodonsData = [];
let allAminoAcidsData = [];
let geneticGridData = [];
let currentNotation = "DNA"; // "DNA" (T) | "RNA" (U)
let currentCodonFilter = "all";
let codonSearchTerm = "";
let selectedCodonKey = "ATG";
let codonExplorerInitialized = false;

async function initCodonExplorer() {
  if (codonExplorerInitialized) return;

  try {
    const [codonsRes, aasRes] = await Promise.all([
      fetch(`${API_URL}/api/v1/codons`),
      fetch(`${API_URL}/api/v1/amino-acids`),
    ]);

    if (!codonsRes.ok || !aasRes.ok) {
      console.warn("Failed to fetch codon reference data from backend");
      return;
    }

    const codonsData = await codonsRes.json();
    const aasData = await aasRes.json();

    allCodonsData = codonsData.codons;
    geneticGridData = codonsData.grid;
    allAminoAcidsData = aasData.amino_acids;

    renderGeneticCodeGrid();
    renderAminoAcidsTable();
    inspectCodon(selectedCodonKey);

    setupCodonExplorerEvents();
    codonExplorerInitialized = true;
  } catch (err) {
    console.warn("Could not initialize Codon Explorer:", err.message);
  }
}

function setupCodonExplorerEvents() {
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
      codonSearchTerm = e.target.value.trim().toUpperCase();
      applyCodonFilters();
    });
  }

  if (filterPillsContainer) {
    filterPillsContainer.querySelectorAll(".filter-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        filterPillsContainer.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
        currentCodonFilter = pill.dataset.filter;
        applyCodonFilters();
      });
    });
  }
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

    // 4 cell blocks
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
          card.dataset.aaName = codon.amino_acid_name.toUpperCase();
          card.dataset.chem = codon.chemical_group;
          card.dataset.isStart = codon.is_start;
          card.dataset.isStop = codon.is_stop;

          if (codon.dna_codon === selectedCodonKey) {
            card.classList.add("selected");
          }

          const tripletText = currentNotation === "RNA" ? codon.rna_codon : codon.dna_codon;
          let badgeHtml = "";
          if (codon.is_start) badgeHtml = '<span class="codon-badge-start">START</span>';
          if (codon.is_stop) badgeHtml = '<span class="codon-badge-stop">STOP</span>';

          card.innerHTML = `
            <span class="codon-card-triplet">${tripletText}${badgeHtml}</span>
            <span class="codon-card-aa">${codon.amino_acid_code3}</span>
          `;

          card.addEventListener("click", () => {
            selectCodon(codon.dna_codon);
          });

          cellBlock.appendChild(card);
        });
      }

      gridContainer.appendChild(cellBlock);
    });

    // 3rd base end label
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
      const dna = card.dataset.dna;
      const rna = card.dataset.rna;
      const aaCode = card.dataset.aa;
      const aaName = card.dataset.aaName;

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
    if (c.dataset.dna === dnaCodon) {
      c.classList.add("selected");
    } else {
      c.classList.remove("selected");
    }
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
      const synDisplay = currentNotation === "RNA" ? syn.replace("T", "U") : syn;
      pill.textContent = synDisplay;
      if (syn === dnaCodon) {
        pill.style.background = "#2980b9";
        pill.style.color = "white";
        pill.style.borderColor = "#2980b9";
      }
      pill.addEventListener("click", () => {
        selectCodon(syn);
      });
      heroSynonymousList.appendChild(pill);
    });
  }

  if (heroNotes) {
    if (codon.is_stop) {
      heroNotes.innerHTML = `<strong>Stop Signal (${codon.stop_name}):</strong> Nonsense codon causing release-factor binding and termination of peptide synthesis.`;
    } else if (aa) {
      heroNotes.innerHTML = `<strong>Biochemical Notes:</strong> ${aa.notes}`;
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
    tr.style.cursor = "pointer";

    const codonPills = aa.codons
      .map((c) => `<span class="mono" style="background:#f1f5f9; padding:1px 5px; border-radius:3px; margin-right:3px; border:1px solid #e2e8f0;">${c}</span>`)
      .join("");

    tr.innerHTML = `
      <td><strong>${aa.name}</strong></td>
      <td class="mono"><strong>${aa.code_1}</strong></td>
      <td class="mono">${aa.code_3}</td>
      <td><span class="filter-pill chem-${aa.chemical_group}" style="font-size:11px; padding:2px 8px; pointer-events:none;">${aa.chemical_group_label}</span></td>
      <td>${aa.molecular_weight.toFixed(2)}</td>
      <td>${aa.hydropathy > 0 ? "+" : ""}${aa.hydropathy.toFixed(1)}</td>
      <td>${codonPills}</td>
      <td>${aa.degeneracy}-fold</td>
    `;

    tr.addEventListener("click", () => {
      if (aa.codons.length > 0) {
        selectCodon(aa.codons[0]);
        document.getElementById("codonInspectorPanel").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });

    tbody.appendChild(tr);
  });
}

// =========================================================================
// M-EXPORT: File Download Helpers & Event Listeners
// =========================================================================

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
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
    alert(`Export request error: ${err.message}`);
  }
}

function downloadCanvasImage(canvasId, fallbackFilename) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) {
    alert("Canvas element not found.");
    return;
  }
  canvas.toBlob((blob) => {
    if (blob) {
      downloadBlob(blob, fallbackFilename);
    } else {
      alert("Could not generate image from chart.");
    }
  }, "image/png");
}

// Export button event listeners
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

const exportGcChartPngBtn = document.getElementById("exportGcChartPngBtn");
if (exportGcChartPngBtn) {
  exportGcChartPngBtn.addEventListener("click", () => {
    if (!lastResults || !lastResults.length) {
      alert("No GC chart to export.");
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
