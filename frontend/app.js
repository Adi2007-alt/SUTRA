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
