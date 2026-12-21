# SŪTRA v0.18.0 — Computational Biology & Sequence Analysis Workbench

**SŪTRA** is a modular, provenance-first computational biology toolkit and
interactive web dashboard spanning **Organism -> Cell -> Organelle -> DNA ->
Replication/Splicing/ncRNA -> Damage & Repair -> Mutation -> Protein ->
3D Structure -> Pathways & Knowledge Graph -> Reports & Workflows -> External Databases**.

Every biological computation lives in pure-Python scientific packages with
zero FastAPI or UI dependency (enforced by AST tests in `tests/test_architecture.py`).
FastAPI (`api/main.py`) exposes thin, versioned `/api/v1/*` routes and serves the
vanilla JS/HTML/CSS Progressive Web App (`frontend/`) directly.

---

## Key Features (v0.14.0 – v0.18.0)

- **DNA Damage & Repair Lab (`damage/`, v0.14.0)**: 10 sequence-level physical, chemical, and replication-error lesion models (UV dimers, IR break/deletion, SSB, DSB, alkylation `O6-meG`, oxidation `8-oxoG`, deamination `C→T`/`CpG`/`A→G`, interstrand crosslink, mismatch, homopolymer slippage) with deterministic seeding, SHA-256 provenance, conceptual repair pathways (**BER, NER, MMR, HR, NHEJ**), offline inline-SVG step animation, and before/after mRNA/protein consequence diffs (all tagged `educational_simulation`).
- **Replication Fork, Splicing & ncRNAs (`dna/replication.py`, `rna/splicing.py`, `rna/ncrna.py`, v0.15.0)**: Antiparallel strand synthesis with Okazaki fragment tracking and MMR handoff; canonical `GT..AG` heuristic splice motif scanning, poly-A detection (`AATAAA`/`ATTAAA`), exon-skipping Isoform A vs B protein comparison, and splice-site disruption warnings; 7-class ncRNA reference library, Watson-Crick + `G-U` wobble heuristic hairpin scan (explicitly NOT MFE folding), and tRNA anticodon lookup across NCBI genetic codes 1/2/11.
- **Cell & Organism Explorer (`biology/`, v0.16.0)**: Interactive clickable inline-SVG maps for prokaryotic, eukaryotic animal, and eukaryotic plant cells with organelle roles, genetic-code links (Tables 1/2/11), disruption notes, 5 curated model organisms (*E. coli*, *S. cerevisiae*, *A. thaliana*, *M. musculus*, *H. sapiens*), and the top **Biological Thread** navigation bar.
- **Pathways, Knowledge Graph & Biological Story (`knowledge/`, v0.17.0)**: 4 curated starter pathways (`central_dogma`, `dna_damage_response`, `glycolysis`, `insulin_synthesis_signaling`), typed Biological Knowledge Graph (`KnowledgeNode`/`KnowledgeEdge`) with BFS shortest-path Trace, neighborhood expansion, deterministic keyword search, dynamic session ingestion, and grounded **Biological Story** dossiers with honest missing-link markers.
- **Universal Report Center, MSA, Jobs & Workflows (`reporting/center.py`, `comparison/msa.py`, `core/jobs.py`, `core/workflows.py`, v0.18.0)**: Exports `TXT`, `MD`, `HTML` (escaped + inline SVG), `JSON`, `CSV`/`TSV` (formula-injection safe), multi-page vector `PDF` (`matplotlib.backends.backend_pdf.PdfPages`), external `R` template script (honestly checks `Rscript` availability), and reproducible `.sutra.zip` bundles with SHA-256 manifest + Zip-Slip/bomb-guarded import. Includes bounded lightweight star MSA (2–20 sequences), SQLite-backed background job queue with measured-rate ETA (`"Calculating..."` before first step), and 3 preset declarative workflow templates.

### Current Verification & Honest Limitations
- **Automated suite:** 464 tests passing, 1 pre-existing Starlette `httpx` deprecation warning; `node --check frontend/app.js` exit 0.
- **Optional external tools NOT installed:** `reportlab`, `fpdf`, `pyyaml`, `rdkit`, `playwright`, `Rscript` (PDF uses `matplotlib` `PdfPages`; R scripts are emitted as external templates; Tanimoto similarity is not computed without RDKit; splicing & hairpins use honest heuristics rather than SpliceAI/ViennaRNA).
- **Scientific honesty:** Computational and educational simulations never claim clinical diagnosis, real chemical reaction kinetics, molecular dynamics, or proven disease causation.

## Earlier Key Features (v0.13.0 and prior)

- **3D Selection-Shape Fix & Base Highlighting (`frontend/app.js`, `frontend/index.html`)**: Clicking any atom, residue, helix, chain, ion, water, or DNA/RNA base preserves its active 3D representation (`Cartoon`, `Cylinder / Tube`, `Ball & Stick`, `Stick`, `Sphere`) instead of forcing `{ sphere }`, adding high-contrast color highlight, floating label, and optional subtle VDW surface glow. Includes opt-in **`Override selection as sphere`** (unchecked by default) and a color-coded **Nucleotide Base Picker** (`All A`, `All T`, `All G`, `All C`, `All U`) showing Watson–Crick pairing partner & H-bond count.
- **3D Viewer Motion & Bounded Video/GIF Export (`structure/gif_export.py`, `POST /api/v1/structure/export-gif`)**: Adds smooth turntable **Play / Pause Rotation**, **Focus Tour** (disulfides/ions/ligands/base pairs with captions), speed selector (`1×`/`2×`/`4×`), explicit static-coordinates badge, client-side **Export Video (WebM)** via `canvas.captureStream()` + `MediaRecorder` (with honest browser-support fallback), and server-side **Export GIF** (Pillow-powered with strict caps: max 36 frames, max 800×800 px, max 8 MB payload, HTTP 400/413/501 guards).
- **Offline "How It Works" Conceptual Animations (`structure/process_models.py`, `GET /api/v1/structure/process/{entity_key}`)**: Interactive inline SVG animation player inside the Structure 3D Part Inspector illustrating DNA base pairing/replication/transcription, RNA codon translation, all 20 amino acids, disulfide S–S formation, metal-ion coordination, water solvation, and ligand recognition — tagged `conceptual_animation` with Play/Pause/Prev/Next/Reset, `1×`/`2×`/`4×`, step timeline dots, `prefers-reduced-motion` support, and GIF export.

- **Universal Compare (`comparison/universal.py`, `/api/v1/compare/universal`)**: Unified `Compare` tab supporting **DNA**, **RNA** (with logged `T→U` conversion), **Protein** (MW, pI, net charge, GRAVY, aromaticity, Cys, class deltas & substitutions), **Small Molecule** (`SDF`/`MOL`/`MOL2`/`XYZ` & PubChem/ChEBI JSON — explicit element/formula/atom/bond/MW deltas, **never** fabricating Tanimoto without RDKit), and **3D Structure** (`PDB`/`mmCIF` metadata/ligand/disulfide/gap diffs, chain alignment, **NumPy Kabsch CA/P RMSD** with reflection correction, and dual `3Dmol.js` viewers). Supports Paste/Upload, offline sample pairs (`/api/v1/compare/samples/{entity_type}`), Data Library dropdowns, and schema-v1 JSON export with SHA-256 hashes.
- **Consistent Clear / Reset Controls & Learning/Research Mode**: Every tab features a uniform Clear/Reset bar (instant non-destructive filter clears vs. confirmed destructive deletes on History/Library/SQLite cache), header **`Reset Workspace`** (preserves SQLite records), **`Learning` / `Research` mode** toggle (`localStorage`), collapsible **"How was this calculated?"** method cards, and Workflow Quick Strips.

- **Universal Database Search (`databases/universal_search.py`)**: Concurrent ID + free-text name search across 11 name-capable providers (`NCBI`, `UniProt`, `RCSB PDB`, `ENA`, `Ensembl`, `Reactome`, `Rhea`, `ChEBI 2.0`, `PubChem`, `InterPro`, `Europe PMC`) plus ID-only `AlphaFold DB` (honestly tagged *ID lookup only — use UniProt name hit to jump here*), strict anti-SSRF filtering, `ThreadPoolExecutor(max_workers=8)` with per-provider timeouts, ranked results, provider status breakdown, and smart cross-provider 400 suggestions.
- **Structure 3D — All Biomolecules & Small Molecules (`structure/`)**: Parses **proteins, DNA, RNA, hybrid complexes, ligands, ions, waters**, and **small molecules** (`PDB`, `mmCIF`, `SDF` V2000/V3000, `MOL`, `MOL2`, `XYZ`). Includes DNA/RNA sequence extraction with honest modified nucleotide mapping, smart auto-styling (base coloring `A`/`T`/`U`/`G`/`C`, CPK elements, Cartoon/Ball-and-Stick/Stick/Sphere), visibility toggles, interactive Atom/Residue Inspector & **2-click Å distance ruler**, and **non-destructive local editing** (`locally_edited` provenance badge).
- **Universal Import & Safe Bulk ZIP (`file_io/universal_import.py`)**: Auto-detects format by magic bytes + content sniffing across **FASTA, FASTQ, GenBank, EMBL, GFF/GTF, BED, VCF, PDB, mmCIF, SDF, MOL, MOL2, XYZ, CSV, TSV, XML, XLSX*** (optional `openpyxl`), plain **`.txt`** (raw DNA/RNA/protein/notes), **website JSON exports** (UniProt, RCSB, AlphaFold, Reactome, PubChem, ChEBI, Rhea, SŪTRA), and **bulk `.zip` bundles** with Zip Slip, symlink, file-count (100), single-file (10 MB), and total uncompressed (50 MB) zip-bomb guards.

- **DNA Sequence Analysis (`core/`, `file_io/`, `dna/`)**: Strict UTF-8 FASTA parsing (null-byte & malformed checks), IUPAC validation, GC%/AT% composition (unambiguous denominator), Wallace Tm estimate, IUPAC-aware reverse complement, six-frame ORF scanning & ranking, codon usage, batch summary, matplotlib plots, and reproducible JSON/TXT/CSV/ZIP bundle exports with SHA-256 manifest.
- **Central Dogma / RNA (`rna/`)**: Explicit `coding` / `template` strand transcription (standard FASTA 5'->3'), RNA validation & composition, reading-frame translation, aligned codon track, and **NCBI Translation Tables 1, 2, and 11** (`protein/genetic_codes.py`).
- **Mutation Lab (`mutation/`)**: Deterministic molecular consequence pipeline (single-edit substitution/insertion/deletion & WT/MUT pair mode) classifying `no_change`, `synonymous`, `missense` (with side-chain property transition), `nonsense`, `start_loss`, `stop_loss`, `in_frame_insertion`, `in_frame_deletion`, `frameshift`, and `ambiguous_or_indeterminate`. Supports genetic codes `1`, `2`, and `11`.
- **Protein Explorer (`protein/`)**: Physicochemical property engine (EMBOSS pKa theoretical pI & net charge at configurable pH, dehydrated IUPAC average & monoisotopic MW, Kyte-Doolittle GRAVY & sliding-window hydropathy profile, aromaticity, Pace et al. 1995 280 nm extinction coefficient, amino acid composition, and interactive residue inspector).
- **Comparison & Alignment (`comparison/`)**: Naive positional overlap comparison (`/api/v1/compare`) **plus** true gapped affine pairwise alignment (`Needleman-Wunsch` global & `Smith-Waterman` local via `Bio.Align.PairwiseAligner` with pure-Python Gotoh fallback, `/api/v1/align`).
- **Structure & 3D Synchronization (`structure/`)**: Pure-Python PDB and mmCIF parser (metadata, chains, CA coords, peptide backbone completeness detection `has_full_backbone` / `render_hint`, missing-residue numbering gap detection, HETATM ligands/ions vs water summary, `SSBOND_record` vs `geometry_inferred` disulfide tagging at <= 2.3 Å), global-alignment sequence-to-structure residue mapper (handles signal-peptide offsets!), raw PDB/mmCIF download, 3D PNG snapshot export, and **3Dmol.js v2.5.5** web viewer via pinned CDN with automatic Stick/Sphere fallback for incomplete backbones and honest offline fallback.
- **Extensible Database DataHub (`databases/`)**: Provenance-first `ProviderRegistry` with 12 enabled `httpx` adapters — **NCBI E-utilities** (FASTA, GenBank/CDS, ClinVar summary), **UniProtKB**, **RCSB PDB** (`experimental`), **ENA**, **AlphaFold DB** (`predicted`), **Ensembl**, **Reactome**, **Rhea**, **ChEBI 2.0** (OLS4 REST fallback, no SOAP), **PubChem**, **InterPro**, and **Europe PMC** — with strict anti-SSRF regex validation, selectable **data facets**, 10 s timeouts, 10 MB byte caps, and lazy thread-safe SQLite TTL caching (`data/sutra_cache.sqlite3`). KEGG is honestly documented as academic-only and NOT enabled by default.
- **Persistent Fetch History & Unified Data Library (`databases/store.py`)**: SQLite-backed `fetch_history` and `datasets` registry reusing `SUTRA_DB_CACHE_PATH`. Auto-logs every `/api/v1/db/*` lookup, supports bulk multi-file drag-and-drop import with auto-classification (FASTA/GenBank/PDB/mmCIF/SDF/JSON/CSV/TSV/TXT), SHA-256 checksums, 10 MB size guard (HTTP `413`), smart tab routing ("Open in..."), and one-click **Bulk Export ZIP** with `MANIFEST.json`.
- **Active Trace, History Inspector & Universal Exports**: Cross-module one-click handoffs across DNA -> RNA -> Mutation -> Protein -> Structure 3D -> Databases -> History -> Data Library, collapsible **Trace History & Provenance Inspector** drawer, and uniform reproducible JSON exports on every tab.

---

## Quickstart

### Install

```bash
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Run the Web Dashboard + API (Recommended)

```bash
./venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000/** in your browser. FastAPI serves both the
`/api/v1/*` API and the frontend static app shell (`manifest.json`, `sw.js` v18).

### Run the Phase 1 CLI

```bash
./venv/bin/python main.py sample_data/insulin_NM_000207.fasta
./venv/bin/python main.py sample_data/batch_insulin_human_mouse.fasta --batch --output-dir sample_data/report_output
```

---

## Architecture

```mermaid
flowchart LR
  UI["Vanilla JS PWA (frontend/, SW v14)"] --> API["FastAPI Thin Layer (api/main.py, /api/v1/*)"]
  API --> CORE["core/ & file_io/"]
  API --> DNA["dna/"]
  API --> RNA["rna/"]
  API --> MUT["mutation/"]
  API --> PROT["protein/ (incl. genetic_codes.py)"]
  API --> CMP["comparison/"]
  API --> STR["structure/ (PDB & mmCIF)"]
  API --> DB["databases/ (httpx + SQLite TTL cache)"]
  API --> REP["reporting/ & visualization/"]
```

Architectural boundary rules are enforced by `tests/test_architecture.py` (AST
check ensuring zero `fastapi`, `starlette`, or `uvicorn` imports inside any
scientific engine package, and all `/api/v1/` routes registered ahead of the
static mount).

---

## API Endpoint Inventory (`/api/v1/*`)

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Service health check |
| `POST` | `/api/v1/analyze` | Batch FASTA upload analysis |
| `POST` | `/api/v1/analyze/detail` | Full single-sequence DNA detail (ORFs, codon usage, Tm, revcomp) |
| `POST` | `/api/v1/compare` | Positional overlap comparison (2 files or multi-FASTA + IDs) |
| `POST` | `/api/v1/align` | True gapped Needleman-Wunsch / Smith-Waterman alignment |
| `GET` | `/api/v1/codons`, `/api/v1/codons/{codon}` | Standard genetic code reference & lookup |
| `GET` | `/api/v1/amino-acids`, `/api/v1/amino-acids/{id}` | Amino acid biochemical reference |
| `GET` | `/api/v1/genetic-codes` | Supported NCBI translation tables (1, 2, 11) |
| `POST` | `/api/v1/rna/transcribe` | Central Dogma DNA -> mRNA -> Protein (`genetic_code` optional) |
| `POST` | `/api/v1/mutation/analyze` | Mutation consequence lab (`edit`/`pair`, `genetic_code` optional) |
| `POST` | `/api/v1/protein/analyze` | Protein physicochemical analysis (`genetic_code` optional for DNA) |
| `GET` | `/api/v1/structure/sample` | Bundled synthetic offline PDB fixture |
| `POST` | `/api/v1/structure/parse` | Parse PDB/mmCIF structure upload or raw text |
| `POST` | `/api/v1/structure/map-sequence` | Align protein sequence to structure chain residues |
| `GET` | `/api/v1/db/ncbi/{accession}` | Retrieve NCBI E-utilities FASTA (cached) |
| `GET` | `/api/v1/db/uniprot/{accession}` | Retrieve UniProtKB JSON summary (cached) |
| `GET` | `/api/v1/db/pdb/{pdb_id}` | Retrieve RCSB PDB metadata & optional coordinates (cached) |
| `GET` | `/api/v1/db/cache/stats` | SQLite lookup cache statistics |
| `DELETE` | `/api/v1/db/cache` | Clear SQLite lookup cache |
| `POST` | `/api/v1/export/analysis/{json,text,zip}` | Reproducible DNA analysis exports |
| `POST` | `/api/v1/export/batch/csv` | Batch summary CSV export |
| `POST` | `/api/v1/export/compare/{json,text}` | Comparison report exports |

---

## Provenance Labeling Policy

Every SŪTRA output explicitly labels the origin of its data and never mixes
computed, parsed, inferred, and retrieved values silently:

| Provenance Tag | Meaning |
|---|---|
| `computed-by-SUTRA` | Deterministic calculation performed by SŪTRA's local engine |
| `parsed_from_file` | Extracted directly from a user-provided PDB/mmCIF/FASTA file |
| `SSBOND_record` | Disulfide bond explicitly declared in file metadata |
| `geometry_inferred` | CYS–CYS SG–SG distance <= 2.3 Å inferred from coordinates |
| `database_retrieved` | Fetched from NCBI / UniProt / RCSB PDB (with URL, UTC timestamp, `cache_hit`) |

---

## Security & Operational Limits

- **Bounded Uploads**: All upload endpoints stream via `_read_upload_bounded` (default **10 MB**, configurable with `SUTRA_MAX_UPLOAD_BYTES`, returning HTTP `413`).
- **Input & Filename Safety**: Strict UTF-8 decoding, null-byte rejection, filename path-traversal/CRLF sanitization, strict regex whitelists on external database accessions (SSRF prevention), finite-number checks (`allow_nan=False`), and consistent HTML escaping (`escHtml`) in `frontend/app.js`.
- **CORS**: Configurable via comma-separated `SUTRA_CORS_ORIGINS` (defaults to `*` for local development without credentials).
- **SQLite Cache**: Stored at `SUTRA_DB_CACHE_PATH` (default `data/sutra_cache.sqlite3`), created lazily and ignored by Git.

---

## Testing

```bash
./venv/bin/python -m pytest tests/ -v
node --check frontend/app.js
```

Current verified status: **305 passed, 0 failed** (1 known Starlette `httpx`
deprecation warning), zero network access required for pytest (`httpx.MockTransport`
used for database tests and a synthetic offline PDB fixture for structure tests).

---

## Honest Limitations & Non-Goals

- **Not a clinical tool**: Mutation Lab computes deterministic molecular consequences only — never clinical pathogenicity, ACMG classification, or disease predictions.
- **Sample structure fixture is synthetic**: `sample_data/sample_insulin_b_chain_mini.pdb` (`pdb_id: SYNT`) contains minimal synthetic test coordinates for offline verification and is explicitly marked non-experimental.
- **3Dmol.js requires internet on first load**: When offline or blocked by CSP/firewall, the Structure 3D tab honestly degrades to showing parsed chains, ligands, disulfides, gaps, and residue mapping without fabricating 3D rendering.
- **No fabricated progress/ETAs or fake AI**: Database lookups require live internet when uncached. Future large-batch queues, pathways, cell/organism models, R integration, and retrieval-grounded AI explanations remain roadmap items (v0.9+).
