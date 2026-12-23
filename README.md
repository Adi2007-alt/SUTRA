# SŪTRA — Unified Computational Biology Workbench

**SŪTRA** (*A ZORO Project*) is a local-first, scientifically honest computational biology and bioinformatics platform combining sequence analysis, DNA damage & repair simulation, molecular bench tools (restriction digest, virtual gel, primers, genome track), protein/3D structure sync, pathways & knowledge graph, universal formats & Read QC, reproducible reporting, project archives, a full CLI, and a deterministic retrieval-grounded biology assistant.

- **Release:** `v1.7.2`
- **Service Worker Cache:** `sutra-app-shell-v40` (network-first app shell with `?v=1.7.2` cache busting)
- **API Surface:** `113` `/api/v1/*` routes (all registered ahead of static mounts)
- **Architecture:** `16` pure-Python engine packages with `0` web-framework imports (`fastapi`, `starlette`, `uvicorn` strictly isolated in `api/`)
- **UI & Graphics:** **Biotech Studio Pro + v1.7.2 Hero Contrast/Typography/Cache Polish** (`frontend/styles.css` + self-contained `frontend/ui_gfx.js`, zero external CDNs), offline modern font stacks (`--font-sans`/`--font-display`/`--font-mono`, `tabular-nums`), airy type scale (`15.5px` body / `13.5px` controls / `12.5px` floor), WCAG 2.1 AA/AAA multi-color text & Hero tokens across Obsidian Dark & Porcelain Light themes, transparent 3D Hero canvas with dark viewport framing in Light mode, de-cluttered sidebar rail with thin dark-aware scrollbars, 4-accent laboratory palette (`teal`/`indigo`/`emerald`/`amber`) & density switcher, 1-second session-once splash, top shimmer progress bar, Presentation Mode (`P`), Keyboard Shortcuts modal (`?`), collapsible sidebar rail (`244px` ↔ `68px`) / mobile drawer, **interactive 3D-projected DNA double helix `<canvas>`** (`Double Helix` | `Wave` | `Lattice`, sequence-driven colors, z-depth sorting, drag-to-spin), **5 Featured Bio-Specimens**, **Scale of Life Zoom Explorer** (`0.34 nm` → `1.7 m`), **Live Central Dogma Ribbon + DNA Barcode + H-Bond Schematics**, **3-Ring Radial Codon Wheel** (NCBI Tables 1/2/11), radial KPI gauges, `animateNumber()`, 8 SVG Bento cards with spotlight glow, 10 inline-SVG empty states, `@media print`, and progressive-disclosure `<details>` drawers.
- **Verification:** `549 passed, 1 warning` (`pytest tests/`) + `node --check frontend/app.js && node --check frontend/ui_gfx.js` + `python scripts/audit_sutra.py`

> **Scientific Honesty & Non-Clinical Notice:** SŪTRA explicitly tags results as `computed`, `database_retrieved`, `experimental`, `predicted`, `curated_educational`, `locally_edited`, `conceptual_animation`, `educational_simulation`, `conceptual_gel_estimate`, `lightweight_distance_tree`, or `heuristic`. It is **not** a clinical diagnostic device and does not claim pathogenicity, wet-lab binding specificity, full thermodynamic MD, or LLM-generated biological authority.

---

## Architecture

```text
+-----------------------------------------------------------------------+
|  Presentation Layer: frontend/ (vanilla HTML/CSS/JS, SVG, 3Dmol.js)   |
|  Home | Analysis | Cell | Compare | Codons | RNA | Mutation | Damage  |
|  Protein | Structure 3D | Pathways | Reports/QC/Ask | Projects | Data |
+-----------------------------------------------------------------------+
                                   |
                         HTTP /api/v1/* (113 routes)
                                   |
+-----------------------------------------------------------------------+
|  Web Layer: api/main.py (FastAPI + static mount AFTER all API routes) |
+-----------------------------------------------------------------------+
                                   |
+-----------------------------------------------------------------------+
|  16 Pure-Python Engine Packages (0 FastAPI/Starlette/Uvicorn imports) |
|  core/      file_io/      dna/         rna/          mutation/        |
|  damage/    biology/      knowledge/   protein/      comparison/      |
|  structure/ databases/    visualization/ reporting/  assistant/       |
|  stats/                                                               |
+-----------------------------------------------------------------------+
```

---

## Quickstart

### 1. Local Launcher (recommended)
```bash
./scripts/start_sutra.sh
# Custom port (never kills unrelated processes):
./scripts/start_sutra.sh --port 8001
```
Open `http://127.0.0.1:8000`.

### 2. Docker / Docker Compose
```bash
docker compose up --build
```
Runs as a non-root user (`sutra`), persists SQLite storage in a named volume (`sutra_data`), and includes a live `/api/v1/health` check.

---

## CLI Usage (`main.py`)

Legacy flags (`--input` / `--output`) remain fully supported alongside subcommands:

```bash
python main.py analyze input.fasta --json
python main.py validate input.fasta --json
python main.py stats input.fasta.gz --json
python main.py orf input.fasta --min-orf-length 90 --json
python main.py translate input.fasta --json
python main.py compare ATGGCCCT ATGGCGCT --json
python main.py fastq-qc reads.fastq.gz --json
python main.py restriction input.fasta --enzymes EcoRI,BamHI,SmaI --circular --json
python main.py report input.fasta --format tar_gz --output out.tar.gz
python main.py benchmark --preset small --json
python main.py serve --host 127.0.0.1 --port 8000
# Piped stdin:
cat input.fasta | python main.py stats - --json
```

**Exit codes:** `0` success · `1` invalid input/usage · `2` validation failure · `3` processing failure · `4` configuration/runtime error.

---

## Pure-Python Engine Modules (16 Packages)

| Package | Responsibility |
| --- | --- |
| `core/` | `Sequence`, `Dataset`, `Workspace`, `PluginRegistry`, `ProjectStore` (SQLite WAL), `RunVersionStore` (`v1->v2->v3` diff), `WorkflowStore` (persistent CRUD), `jobs`, `workflows`, `benchmark`, `r_bridge`, `cli`, `version` |
| `file_io/` | FASTA, FASTQ + Read QC, GenBank, EMBL, GFF/GFF3/GTF, BED (0→1-based), VCF (+ Mutation Lab handoff), SAM summary, XXE-guarded XML, safe YAML subset, bomb/Tar-Slip-guarded `.gz`/`.tar.gz`, built-in plugin auto-detector |
| `dna/` | Composition, stats, reverse complement, 6-frame ORFs, conceptual replication fork, 24-enzyme restriction digest & virtual gel, primer QC & pair designer, Motif Lab (`dna/motifs.py`: exact/IUPAC/ReDoS-safe regex, CpG heuristic, repeats) |
| `rna/` | Transcription, translation across NCBI genetic codes, splicing/isoforms, 7-class ncRNA & tRNA anticodon lookup |
| `mutation/` | Wildtype vs. Mutant DNA→RNA→Protein consequence classification (non-clinical) |
| `damage/` | 10-type DNA damage catalog & BER/NER/MMR/DSB educational repair simulator |
| `biology/` | Prokaryotic/animal/plant cell maps & 5 model organisms |
| `knowledge/` | 4 curated pathways, typed Biological Knowledge Graph (BFS trace/search), Biological Story generator, Interactive Learning scenarios & quiz (`knowledge/learning.py`) |
| `protein/` | Molecular weight, pI, charge, GRAVY, extinction coefficient, residue composition, heuristic PROSITE-style motifs/TM window/low-complexity/signal hint (`protein/motifs.py`) |
| `comparison/` | Pairwise alignment, universal entity compare, bounded pairwise dot-plot (`comparison/dotplot.py`), lightweight star MSA, UPGMA/NJ phylogeny (`lightweight_distance_tree`) |
| `structure/` | PDB/mmCIF/SDF/MOL2/XYZ parsing, non-destructive editing, Å measurements, heavy-atom binding contacts (`structure/contacts.py`), sequence-to-structure mapping, bio explanations, GIF export |
| `databases/` | NCBI, UniProt, RCSB PDB, PubChem/ChEBI/Rhea universal search, SQLite WAL cache, fetch history & unified data library |
| `visualization/` | Matplotlib chart helpers |
| `reporting/` | Multi-format Report Center & lossless archive generator/importer |
| `assistant/` | Deterministic zero-network retrieval-grounded Q&A (`local_grounded_retrieval`) + disabled-by-default BYO-LLM provider interface |
| `stats/` | NumPy/Pandas descriptive stats, Pearson/Spearman correlation, OLS regression, Welch's t-test + permutation test, chi-square, and exploratory Omics lab (SVD PCA, deterministic k-means, exact BH-FDR DE volcano/heatmap) |

---

## Supported Import / Export Matrix

- **Import / Auto-Detect (`POST /api/v1/io/parse`):** FASTQ (`.fastq`/`.fq`/`.gz`, Phred+33/+64 Read QC), FASTA, GenBank, EMBL, GFF/GFF3/GTF, BED, VCF, plain-text SAM, XML (XXE-guarded), YAML (safe subset), JSON, `.gz`, `.tar.gz`, `.sutra.zip`, PDB/mmCIF/SDF/MOL2/XYZ.
- **Report Center Exports (`POST /api/v1/reports/generate`):** `txt`, `md`, `html`, `json`, `csv`, `tsv`, `pdf` (vector via matplotlib `PdfPages`), `r_script`, `fasta`, `genbank`, `gff3`, `xml`, `svg`, `tar_gz`, `sutra_zip` (`xlsx` returns honest HTTP `501` recommending CSV/TSV when `openpyxl` is absent).
- **Project Archives:** Lossless `.sutra.zip` and `.tar.gz` with `input/`, `results/`, `reports/`, `metadata/`, `workflow/`, `README.txt`, and SHA-256 `manifest.json`.

---

## Optional Dependencies Matrix

| Package / Binary | Status in Default Slim Install | Behavior When Absent |
| --- | --- | --- |
| `numpy`, `pandas`, `Bio`, `PIL`, `matplotlib` | Installed | Full core functionality |
| `openpyxl` | Optional | `xlsx` export returns HTTP `501` recommending `csv`/`tsv` |
| `pyyaml` | Optional | Uses documented safe YAML subset parser |
| `Rscript` (`ggplot2`, `Biostrings`, etc.) | Optional | Detects `available: false`; generates downloadable `.R` templates |
| `pysam` / htslib | Optional | Plain-text SAM supported; honestly notes binary BAM/CRAM require `pysam` |
| `Playwright` / `RDKit` / `ReportLab` | Not required | Not needed for tests, CI, or core PDF/chart/structure workflows |

---

## Honest Limitations & Non-Goals

- **No clinical/diagnostic claims:** Mutation, VCF, damage, and primer outputs are computational/educational only.
- **Lightweight bio algorithms:** Star MSA and UPGMA/NJ trees are educational/exploratory (not MAFFT/ClustalW/RAxML/IQ-TREE/BEAST); primer Tm uses basic salt-adjusted / Wallace approximations (not full SantaLucia NN/Primer3); virtual gel uses a conceptual log10 curve.
- **No bundled LLM or hidden network calls:** `Ask SŪTRA` defaults strictly to deterministic local retrieval and refuses ungrounded queries.
- **No binary BAM/CRAM decoding:** Plain-text SAM summaries only without external `pysam`/htslib.
- **Live browser visuals:** Static DOM/JS integrity and syntax are verified automatically (`scripts/audit_sutra.py` + `node --check`); headless browser screenshot checks require manual verification when Playwright is not installed.

---

## License

SŪTRA is released under the **MIT License** — see [LICENSE](LICENSE).

## Documentation

- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — 3-layer invariants and Frontend Modularization Plan
- [SCIENTIFIC_METHODS.md](docs/SCIENTIFIC_METHODS.md) — formulas, genetic-code policies, and limitations
- [ROADMAP.md](docs/ROADMAP.md) — completed and planned milestones
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md)

## Verification Commands

```bash
./venv/bin/python -m pytest tests/ -v
node --check frontend/app.js
./venv/bin/python scripts/audit_sutra.py
./venv/bin/python main.py benchmark --preset small --json
```
