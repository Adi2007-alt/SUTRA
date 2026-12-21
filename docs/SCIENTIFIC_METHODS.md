# SŪTRA Scientific Methods, Policies & Limitations

This document summarizes the core computational methods implemented across SŪTRA's pure-Python engine packages, the exact formulas used, genetic-code and ORF policies, and explicit scientific honesty boundaries.

> **Provenance Philosophy:** Every SŪTRA output carries an honest evidence tag (e.g., `computed`, `database_retrieved`, `curated_educational`, `heuristic_pattern_match`, `exploratory_statistics`, `geometric_contact_estimate`). Heuristic and educational approximations are never presented as experimental validation.

---

## 1. Sequence Composition & Nucleic Acid Metrics

- **GC% & AT% (`dna/composition.py`)**
  - Computed over unambiguous canonical bases `A, T, G, C` only (IUPAC ambiguous characters are counted separately and excluded from the denominator).
  - $\mathrm{GC\%} = \frac{G + C}{A + T + G + C} \times 100$
  - $\mathrm{AT\%} = \frac{A + T}{A + T + G + C} \times 100$
  - Returns `0.0` when the unambiguous count is zero.
- **Melting Temperature ($T_m$)**
  - **Wallace rule (`dna/statistics.py` & `dna/primers.py`):**
    $$T_m^{\mathrm{Wallace}} = 4(G + C) + 2(A + T)$$
    Intended only as a rough reference for short oligos ($L < 14\text{–}20$ nt). Ambiguous bases are excluded.
  - **Salt-adjusted approximation (`dna/primers.py`):**
    $$T_m^{\mathrm{salt}} = 81.5 + 16.6 \log_{10}([\mathrm{Na}^+]) + 41.0 \cdot f_{\mathrm{GC}} - \frac{600}{L}$$
    where $[\mathrm{Na}^+]$ is in molar ($\mathrm{na\_mm} / 1000$, floored at $10^{-4}$ M) and $f_{\mathrm{GC}} = (G + C)/L$. Falls back to Wallace rule when $L < 14$ nt.
  - **Limitation:** Does **not** implement full SantaLucia nearest-neighbor $\Delta H / \Delta S$ thermodynamics or Primer3 secondary-structure free-energy models.
- **CpG Island Scan (`dna/motifs.py`)**
  - Gardiner-Garden-style sliding-window heuristic (`gardiner_garden_style_heuristic`).
  - Defaults: `window_size = 200` bp (clamped `50–2000`), `min_gc = 0.50`, `min_obs_exp = 0.60`.
  - Observed/Expected CpG ratio uses:
    $$\mathrm{O/E} = \frac{n_{\mathrm{CpG}} \cdot L}{n_C \cdot n_G}$$
  - **Limitation:** Putative compositional islands only — **not** experimental methylation proof.
- **Motif & Repeat Scanning (`dna/motifs.py`)**
  - Supports exact, IUPAC-degenerate, and ReDoS-safe bounded regex matching across both strands with **1-based inclusive coordinates**.
  - Curated educational presets (`TATA-box`, `CAAT`, `Kozak`, `Poly-A`, `Shine-Dalgarno`) are tagged `curated_educational`.

---

## 2. Genetic Codes & ORF Detection Policies

- **Supported NCBI Genetic Codes (`protein/genetic_codes.py`)**
  - Table `1` — Standard Genetic Code
  - Table `2` — Vertebrate Mitochondrial Code
  - Table `11` — Bacterial, Archaeal and Plant Plastid Code
- **Six-Frame ORF Detection (`dna/orf.py`)**
  - **Start codon policy (default module):** `ATG` only (no alternative initiation codons unless explicitly configured by a genetic-code-aware caller).
  - **Stop codons (standard table):** `TAA`, `TAG`, `TGA`.
  - **Partial codons:** trailing 1–2 nucleotides that cannot form a complete triplet are ignored.
  - **Frame labels:** `+1, +2, +3` (forward strand) and `-1, -2, -3` (reverse strand).
  - **Coordinates:** **1-based, inclusive**, relative to the original input sequence orientation.
  - **Lengths:** include the stop codon.
  - **Nested/overlapping ORFs:** all valid in-frame `ATG -> stop` pairs are reported separately.

---

## 3. Protein Properties & Heuristic Motifs

- **Residue Chemistry & Hydropathy (`protein/chemistry.py`, `protein/motifs.py`)**
  - Standard 20 amino acids (plus extended display metadata for `X/B/Z/U/O`).
  - **Kyte-Doolittle hydropathy profile:** sliding-window mean of Kyte-Doolittle hydrophobicity values (window clamped `1–51`, default `9`).
- **Heuristic Protein Scans (`protein/motifs.py`)**
  - Lightweight PROSITE-style motif presets tagged `heuristic_pattern_match — not functional validation`.
  - Putative transmembrane (TM) helix window heuristic tagged `heuristic_window_not_TMHMM`.
  - Low-complexity Shannon-entropy window scan and N-terminal hydrophobic signal-region hint (residues `1–30`, window `8` aa).
  - **Limitation:** Does **not** replace SignalP, TMHMM, Pfam, InterProScan, or experimental assays.

---

## 4. Structure Contacts & Comparison / Phylogenetics

- **Heavy-Atom Contacts (`structure/contacts.py`)**
  - Euclidean distance scan between heavy atoms (default cutoff `4.5 Å`, allowed `1.5–8.0 Å`) using vectorized NumPy with pure-Python fallback.
  - Tagged `geometric_contact_estimate` — does not compute binding $\Delta G$, hydrogen-bond energetics, or solvation.
- **Pairwise Dot-Plot (`comparison/dotplot.py`)**
  - Bounded windowed match matrix supporting DNA, RNA, and protein (optional reverse-complement pass for DNA) with stride downsampling notice above `max_dim`.
- **Phylogenetic Tree Construction (`comparison/phylo.py`)**
  - Supports **2–20 sequences** per run.
  - Pairwise distance models: **p-distance** (mismatches over non-double-gap aligned columns) and **Jukes-Cantor** correction (with saturation guard when $p \ge 0.75$).
  - Algorithms:
    - **UPGMA:** unweighted pair-group method with arithmetic mean (cluster-size-weighted averaging).
    - **Neighbor-Joining (NJ):** Saitou-Nei $Q$-matrix criterion $Q_{uv} = (n - 2) d_{uv} - r_u - r_v$ with non-negative branch-length clamping. Falls back to UPGMA when only 2 sequences are provided.
  - **Limitation:** Lightweight educational trees — not bootstrap-validated maximum likelihood (IQ-TREE / RAxML) or Bayesian inference (MrBayes).

---

## 5. Statistics & Exploratory Omics (`stats/`)

All outputs in `stats/engine.py` and `stats/omics.py` carry `evidence_type: "exploratory_statistics"`.

- **Descriptive Statistics (`stats/engine.py`):** $n$, missing/non-finite count dropped, mean, median, sample standard deviation (`ddof=1`), quartiles `Q1/Q3`, IQR, min/max, and skewness.
- **Correlations & Regression (`stats/engine.py`):**
  - Pearson and Spearman correlation matrices.
  - OLS simple linear regression (`slope`, `intercept`, `r_squared`, residuals).
  - Two-group **Welch's t-test**, **Cohen's d**, and deterministic permutation p-value.
  - **Chi-square contingency test** using the Wilson-Hilferty cube-root normal approximation for upper-tail probabilities when $\text{df} > 1$.
  - **Approximation Notice:** When `scipy` is absent, analytical two-sided p-values use `math.erfc`-based normal approximations (`normal_approximation_no_scipy`).
- **Exploratory Expression Matrix Lab (`stats/omics.py`):**
  - Bounded to `≤ 2,000` features, `≤ 200` samples, `≤ 2 MB` input text.
  - Normalizations: `log2_cpm` ($\log_2(\mathrm{CPM} + 1)$), `log2` ($\log_2(x + 1)$), `cpm`, or `none`.
  - **PCA:** exact Singular Value Decomposition via `numpy.linalg.svd`.
  - **Clustering:** deterministic k-means (farthest-point style initialization) + lightweight average-linkage hierarchical clustering JSON.
  - **Differential Expression & FDR:** two-group fold change and normal-approximation p-value adjusted with **exact Benjamini-Hochberg step-up FDR**:
    $$q_{(i)} = \min_{k \ge i} \left( \min\left(1,\; \frac{p_{(k)} \cdot m}{k}\right) \right)$$
  - **Limitation:** Explicitly **NOT** DESeq2, edgeR, or limma. For publication RNA-seq, export and run the generated `.R` template in an external Bioconductor environment.

---

## 6. Reproducibility & Safety Guarantees

- Deterministic seeds supported in damage/repair simulations and permutation tests.
- Immutable experiment run versioning (`core/history_versions.py`) stores `input_hash`, parameters, metrics, and lineage (`v1 -> v2 -> v3`) in SQLite WAL.
- Project archives (`.sutra.zip` / `.tar.gz`) store manifest checksums verified on import.
- Local SQLite persistence (`DataStore`, `DatabaseCache`, `JobManager`, `ProjectStore`, `RunVersionStore`, `WorkflowStore`) uses WAL mode (`synchronous=NORMAL`, `busy_timeout=5000`).
- Service worker (`frontend/sw.js`) caches only the static app shell; `/api/v1/*` analysis requests always hit the live backend and surface an honest unreachable-server message when offline.
