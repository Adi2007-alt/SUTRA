# SUTRA - Authoritative Roadmap

This is the single source of truth for SUTRA's remaining scope. It is
updated at the start of every new milestone. It does not replace
docs/VISION.md (the original long-form idea document) -- it organizes
that vision into ordered, dependency-aware, testable milestones.

## Ground rules (apply to every milestone below)

1. DESIGN -> IMPLEMENT -> TEST -> VALIDATE AGAINST KNOWN ANSWER ->
   EDGE CASES -> INTEGRATION TEST -> UI TEST -> DOCUMENT -> COMMIT.
2. The scientific engine (core/, dna/, protein/, comparison/,
   visualization/, reporting/) is only modified when a milestone
   genuinely requires new biological computation -- never rewritten
   casually, never modified "while we're in there."
3. Every new biological computation gets a real reference sequence
   or dataset and a known-answer test, same as the original 117.
4. No fabricated results, no faked progress/ETA, no claiming a
   computational prediction is experimentally proven.
5. Every milestone ends with the full test suite passing and a
   clean, documented commit before the next milestone starts.

## Current verified state (baseline for this roadmap)

- Engine: complete pure-Python scientific packages (`core/`, `file_io/`, `dna/`,
  `rna/`, `mutation/`, `damage/`, `biology/`, `knowledge/`, `protein/` incl. NCBI genetic codes 1/2/11, `comparison/`,
  `structure/` PDB & mmCIF parser/mapper, `databases/` NCBI/UniProt/RCSB clients
  with lazy SQLite TTL cache, `visualization/`, `reporting/`).
- Latest completed milestone: `v0.18.0` (`M-REPORTS-WORKFLOWS-SCALE`, 464 tests passing, SW `v24`).
- Platform Foundation: Dataset, Workspace, provenance auditing, and ZIP export foundation.
- API: FastAPI versioned routes (`/api/v1/health`, `/analyze`, `/analyze/detail`,
  `/compare`, `/compare/universal`, `/compare/samples/{entity_type}`, `/align`, `/rna/transcribe`, `/mutation/analyze`, `/protein/analyze`,
  `/genetic-codes`, `/codons`, `/amino-acids`, `/structure/sample`, `/structure/samples`,
  `/structure/parse`, `/structure/edit`, `/structure/measure`, `/structure/explain`,
  `/structure/map-sequence`, `/db/providers`, `/db/universal-search`, `/db/fetch`,
  `/db/ncbi/{acc}`, `/db/uniprot/{acc}`, `/db/pdb/{id}`, `/db/cache/stats`, `/db/cache`,
  `/history*`, `/library*`, and all `/export/*` routes).
- Frontend: responsive vanilla JS PWA (service worker v18) covering Sequence Analysis,
  unified **Compare** (DNA, RNA, Protein, Small Molecule, 3D Structure with dual 3Dmol.js),
  Codon Explorer, Central Dogma / RNA, Mutation Lab,
  Protein Explorer, viewer-first Structure 3D (2-column 3Dmol.js v2.5.5 + Interactive
  Part Inspector with click-to-explain, direct live PDB buttons, non-destructive edits),
  4-box auto-routing Databases tab (NCBI, UniProt, RCSB PDB, Universal Search),
  persistent Fetch History tab with Destination Picker dropdown, Unified Data Library
  tab (multi-file/ZIP import, smart routing, Bulk Export ZIP, Delete Selected), consistent
  Clear/Reset bars across all 10 tabs, header `Reset Workspace` & `Learning`/`Research`
  mode toggle, collapsible calculation transparency cards, Workflow Quick Strips,
  top-right toast notifications with quick-switch chips, Active Trace handoffs, and
  universal JSON exports.
- Quality & CI: AST architecture boundary tests, full insulin end-to-end smoke test,
  bio-explain & UX-reset contract tests, and `.github/workflows/ci.yml` (Python 3.12–3.14 + Node JS check).
- Tests: 392 total, all passing (0 errors, 1 known Starlette httpx deprecation warning).
- Git: clean history, one commit per verified unit of work.

## Architecture decisions locked in now

- All API routes will be moved under /api/v1/ before new routes are
  added, so future breaking changes don't require frontend rewrites.
- Every future biological object (Gene, Protein, Structure, Pathway,
  Mutation, Cell, Organism) follows the same convention as Sequence:
  a stable id, an explicit source, and an explicit
  "computed-by-SUTRA vs retrieved-from-<database>" provenance tag.
  This is a naming/shape convention adopted now; the objects
  themselves are only built when their milestone arrives.
- Frontend stays vanilla JS/HTML/CSS until a milestone concretely
  requires component state management too complex for that (e.g. a
  workflow builder) -- React is not adopted speculatively.
- Cross-platform target is a responsive, installable PWA (one
  codebase, works in a browser on Windows/Linux/Android) rather than
  separate native apps.

## Milestone map

Milestones are grouped by dependency tier. Tier 1 milestones can be
built in any order relative to each other. Tier 2 depends on at
least one Tier 1 milestone. Tier 3 depends on Tier 2.

### Tier 1 - independent, foundational

- [DONE] M-TYPOGRAPHY-CONTRAST-MODERN-V170: Upgraded offline typography (`--font-sans`/`--font-display`/`--font-mono`, `tabular-nums`), airy type scale (`--fs-base: 15.5px`, `--fs-sm: 13.5px`, `--fs-xs: 12.5px`), WCAG 2.1 AA/AAA multi-color semantic text roles across Porcelain Light & Deep Obsidian Dark, eliminated sub-`12px` font sizes & dim inline styles across `styles.css`/`index.html`/`ui_gfx.js`/`app.js`, harmonized saturated gradient buttons across all 4 accents, polished cards/tables/inputs/modals/nav/responsive layouts, and added `tests/test_v170_typography_contrast.py`. 16 engine packages, 113 `/api/v1/*` routes, 541 tests passing, SW `v38`.
- [DONE] M-STUDIO-UI-GFX-V160: Biotech Studio Light/Dark CSS custom-property system (`frontend/styles.css`), lightweight `frontend/ui_gfx.js`, collapsible left sidebar rail / mobile drawer, slim sticky top bar with live `/api/v1/health` dot + DNA Barcode active-context pill, top shimmer progress bar (`#sutraTopProgressBar`), **sequence-driven 3D-projected DNA `<canvas>` hero** (`Double Helix` | `Wave` | `Lattice`, drag-to-spin, reduced-motion & visibility-aware), **5 Featured Bio-Specimens**, **Scale of Life Zoom Explorer** (`0.34 nm` → `1.7 m`), **Live Dogma Ribbon + DNA Barcode + clickable Base-Pair H-Bond schematics**, **3-Ring Radial Codon Wheel** (Tables 1/2/11), One-Box Smart Start + 3 starter cards, 8 bespoke inline-SVG Bento cards, `renderEmptyState()` (10 SVG illustrations), `renderRadialGauge()`, `renderDnaBarcode()`, `animateNumber()`, progressive-disclosure `<details class="sutra-advanced-drawer">` accordions, recessed 3D studio bezel, 4-box icon-header Databases grid, Presentation Mode (`P`), Shortcuts Modal (`?`), and `tests/test_v160_studio_ui.py`. 16 engine packages, 113 `/api/v1/*` routes, 537 tests passing, SW `v37`.
- [DONE] M-PRODUCT-POLISH-V150: MIT `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `docs/ARCHITECTURE.md`, extracted `frontend/styles.css`, PWA manifest/icon polish, Light/Dark theme toggle, global error boundary & offline banner, 60-second Guided Insulin Tour, ambiguous-codon IUPAC expansion & UI badge, `/api/v1/health` readiness metadata. 16 engine packages, 113 `/api/v1/*` routes, 533 tests passing, SW `v36`.
- [DONE] M-QUICKJUMP-UX-V141: Upgraded `Ctrl+K` / `Cmd+K` Quick Jump into a grouped Command & Suggestion Palette with lazy hydration, fallbacks, keyboard navigation, Trace links, `formatApiError()`, and `docs/SCIENTIFIC_METHODS.md`. 527 tests passing, SW `v35`.
- [DONE] M-WORKFLOW-LEARN-A11Y-QA-V140: Persistent WorkflowStore CRUD (`core/workflows.py`), grounded Learning scenarios/quiz (`knowledge/learning.py`), accessibility pass (`Escape`/focus/skip-link/`aria-label`), final audit & docs. 16 engine packages, 113 `/api/v1/*` routes, 522 tests passing, SW `v34`.
- [DONE] M-STATS-OMICS-BRIDGES-V130: Pure-Python `stats/` package (descriptive/correlation/OLS/Welch/chi2 + exploratory Omics PCA/k-means/BH-FDR DE/volcano/heatmap), `system/capabilities`, and DESeq2/stats `.R` templates. 16 engine packages, 518 tests passing, SW `v33`.
- [DONE] M-VERSIONING-DOTPLOT-COMP-V120: SQLite WAL run versioning `v1->v2->v3` & diff (`core/history_versions.py`), bounded pairwise dot-plot SVG (`comparison/dotplot.py`), interactive phylo collapse/zoom, and Human vs Mouse Insulin preset. 513 tests passing, SW `v32`.
- [DONE] M-MOTIF-PROTEIN-3D-CONTACTS-V110: DNA Motif Lab (`dna/motifs.py`), protein heuristic motifs/TM/signal scan (`protein/motifs.py`), 3D heavy-atom ligand contact inspector (`structure/contacts.py`), Home 3D drop zone. 510 tests passing, SW `v31`.
- [DONE] M-TEST-AUDIT-V12: Audited v0.11 features, fixed stale `rnaSeqInput` handoff ID, escaped 3 `innerHTML` interpolations, fixed `bio_explain.py` ligand-braces `.format()` edge case, added live smoke & DOM-ID regression tests (`tests/test_v12_audit.py`). 380 tests passing.
- [DONE] M-CLEAR-ALL-TABS: Added consistent Clear/Reset bars across all 10 tabs, non-destructive filter resets + confirmed destructive actions on History/Data Library/SQLite cache, Delete Selected (with confirm), and header `Reset Workspace` action.
- [DONE] M-UNIVERSAL-COMPARE: Added pure-Python `comparison/universal.py` (DNA, RNA with logged T→U, Protein with MW/pI/charge/GRAVY/class deltas & substitutions, Small Molecule SDF/MOL/MOL2/XYZ/JSON with element diff & no fake Tanimoto, 3D Structure PDB/mmCIF with chain alignment & NumPy Kabsch CA/P RMSD), `/api/v1/compare/universal` + `/api/v1/compare/samples/{entity_type}`, unified `Compare` tab with dual 3Dmol.js views & Library pickers, and `tests/test_universal_compare.py`. 392 tests passing.
- [DONE] M-UX-LEARN-POLISH-V12: Added header `Learning`/`Research` mode toggle (`localStorage`), collapsible "How was this calculated?" transparency cards, Workflow Quick Strips, responsive narrow-screen nav wrapping, SW v18, `SUTRA_VERSION = 0.12.0`, and updated README/CHANGELOG/ROADMAP.
- [DONE] M-API-V1: Moved all routes under /api/v1/. 117 tests
  passing. Frontend updated to match.
- [DONE] M-PWA: Added manifest.json, icon.svg, sw.js. Service
  worker caches only the app shell (HTML/CSS/JS), explicitly
  excludes /api/ from caching. Verified: service worker requires a
  secure context and does NOT register on file:// pages (browser
  platform restriction) -- frontend must be served over http://
  (e.g. python3 -m http.server) for installability/offline shell
  to work. Honest "backend unreachable" message added to app.js for
  when the API server is down. Verified end-to-end in-browser.
- [DONE] M-COMPARE-UI: Browser UI for the existing two-sequence comparison
  endpoint (two-file and single-file/two-ID modes, identity meter,
  positional match/mismatch track with chunked wrapping, >2000 bp fallback,
  and scientific disclaimer).
- [DONE] M-CODON-EXPLORER: Comprehensive standard genetic code and amino
  acid reference platform (all 64 codons, 20 proteinogenic amino acids,
  chemical properties, hydropathy, degeneracy, 4x4 interactive matrix,
  DNA/RNA toggle, real-time search and filtering).
- [DONE] M-EXPORT: Download buttons for existing reports (text/JSON) and
  chart images directly from the browser. Uses only existing data.
- [DONE] M-FOUNDATION-UX: Foundation + UI Reliability Consolidation.
  Resolved interactive UI issues across top navigation tabs, sequence
  overview row interactions, codon explorer controls/matrix, comparison
  modes, analysis sub-tabs, and export buttons. Established Core Platform
  Foundation modules (`core/dataset.py`, `core/workspace.py`) providing
  `Dataset` and `Workspace` structures for multi-sequence data, session
  state, and provenance audit trails. Implemented complete reproducible
  ZIP export bundle (`POST /api/v1/export/analysis/zip`) packaging structured
  JSON, formatted text reports, batch CSV, comparison metrics, chart PNGs,
  and cryptographic `MANIFEST.json`. Added full keyboard accessibility
  (`tabindex="0"`, `role="tab"`, `role="button"`, Arrow/Enter/Space navigation),
  ARIA attributes, and native static frontend hosting directly from FastAPI.
  Upgraded Service Worker to cache v5 with embedded codon reference dataset.
  188 tests passing.

### Tier 2 - depends on Tier 1 and/or new engine modules

- [DONE] M-RNA: Transcription (DNA -> RNA) and Central Dogma Engine.
  Added independent `rna/` package (transcription with explicit `coding` /
  `template` strand policy in standard FASTA 5'->3' orientation, RNA
  validation, GC%/AU% composition with unambiguous denominators, NCBI Table 1
  translation, codon alignment, and provenance metadata), thin
  `POST /api/v1/rna/transcribe` endpoint, Central Dogma / RNA dashboard tab,
  service worker v6, and 28 new unit/NCBI-insulin/API tests (216 passing).
- [DONE] M-PROTEIN-CHEMISTRY: Protein & Chemistry physicochemical engine
  (SŪTRA v0.6). Added pure-Python `protein/chemistry.py` (20 standard amino
  acid reference table with formulas, average/monoisotopic residue masses,
  side-chain classes, EMBOSS pKa constants, and Kyte-Doolittle hydropathy)
  and `protein/properties.py` (validation with optional ambiguity handling,
  composition, class breakdown, MW accounting for peptide-bond water loss,
  theoretical pI via bisection, net charge @ pH 7.4/configurable, GRAVY,
  sliding-window hydropathy profile, aromaticity, Pace et al. 280 nm
  extinction coefficient, and full provenance). Added `POST /api/v1/protein/analyze`,
  interactive Protein Explorer tab (SW v8), and 16 new unit/preproinsulin/API
  tests (254 passing).
- [DONE] M-ALIGNMENT: True gapped pairwise sequence alignment (Needleman-Wunsch
  global & Smith-Waterman local). Preserved `comparison/sequence_compare.py`
  and `/api/v1/compare` untouched. Added `comparison/alignment.py` using
  `Bio.Align.PairwiseAligner` (with pure-Python affine-gap DP fallback),
  configurable match/mismatch/gap_open/gap_extend penalties, 5,000 bp/aa safety
  guard, both documented identity metrics (`percent_identity_aligned` and
  `percent_identity_ungapped`), and provenance metadata. Added
  `POST /api/v1/align`, Compare tab algorithm toggle + wrapped 60-char
  color-coded alignment viewer (SW v9), and 13 new unit/insulin/API tests
  (267 passing). Confirmed global alignment of full human vs. mouse insulin
  mRNAs achieves 69.90% aligned (79.33% ungapped) identity vs. 26.24% naive
  positional overlap.
- [DONE] M-QUALITY-V08: Quality, CI, architecture boundary tests, E2E smoke
  test, `SUTRA_VERSION = "0.8.0"`, and complete README/CHANGELOG/ROADMAP
  overhaul. 305 tests passing.
- [DONE] M-BIOLOGY-DEPTH: Multi-genetic-code support, universal JSON exports,
  and Trace History Inspector. Added `protein/genetic_codes.py` (NCBI Tables
  `1` Standard, `2` Vertebrate Mitochondrial, `11` Bacterial/Archaeal/Plant
  Plastid) with backward-compatible optional `genetic_code=1` across `rna/`,
  `mutation/`, `protein/` auto-translate, and API routes plus
  `GET /api/v1/genetic-codes`. Added active-table UI dropdowns + notices,
  unified reproducible JSON exports (`exportReproducibleJson`) across Alignment,
  Protein, RNA, Mutation Lab, Structure 3D, and Databases, and collapsible
  **Trace History & Provenance Inspector** drawer off the Active Trace bar
  (SW v14). 301 tests passing.
- [DONE] M-DATABASES: Biological Database Integration Layer (SŪTRA v0.8).
  Added pure-Python `databases/` package (`cache.py` lazy thread-safe SQLite
  TTL cache; `clients.py` `httpx` clients for NCBI E-utilities, UniProt REST,
  and RCSB PDB with strict regex accession validation preventing SSRF/path
  injection, timeouts, byte caps, typed errors, injectable `MockTransport`,
  and mandatory `"database_retrieved"` provenance wrapper). Added
  `GET /api/v1/db/ncbi/{accession}`, `GET /api/v1/db/uniprot/{accession}`,
  `GET /api/v1/db/pdb/{pdb_id}`, `GET /api/v1/db/cache/stats`, and
  `DELETE /api/v1/db/cache`. Added **Databases** tab with provenance/cache-hit
  badges and one-click Trace handoffs to RNA, Mutation Lab, Protein Explorer,
  and Structure 3D (SW v13). Updated `.gitignore` to ignore SQLite caches.
  295 tests passing.
- [DONE] M-DATAHUB-UI: Dynamic **Databases** tab driven by
  `GET /api/v1/db/providers` with facet checkboxes, honest provenance badges,
  cache/auto-save controls, and excluded-provider notice; new **History** tab
  (search/filters, Re-open, Re-fetch bypass cache, Open in Library, Delete, Clear);
  new **Data Library** tab (multi-file drag-and-drop import, type filters,
  row-selection **Bulk Export ZIP**, smart "Open in..." routing, preview modal).
  Service Worker bumped to `v15` and `SUTRA_VERSION` bumped to `0.9.0`.
- [DONE] M-HISTORY-LIBRARY: Added SQLite-backed `databases/store.py` reusing
  `SUTRA_DB_CACHE_PATH` for `fetch_history` and `datasets` (Unified Data Library
  with SHA-256 checksums, 10 MB size limit HTTP 413, bulk auto-classification
  import, and ZIP export with `MANIFEST.json`). Added `/api/v1/history*` and
  `/api/v1/library*` routes ahead of static mounts and auto-recording on all
  `/api/v1/db/*` lookups.
- [DONE] M-DATAHUB-PROVIDERS: Refactored `databases/` with extensible
  `ProviderRegistry` (`databases/registry.py`, `databases/providers/`) and
  12 enabled adapters: NCBI (w/ genbank & clinvar facets), UniProt, RCSB PDB
  (`experimental`), ENA, AlphaFold DB (`predicted`), Ensembl, Reactome, Rhea,
  ChEBI 2.0 (OLS4 REST fallback, no SOAP), PubChem, InterPro, and Europe PMC.
  KEGG explicitly documented as academic-only and NOT enabled by default. Added
  `GET /api/v1/db/providers` and `POST /api/v1/db/fetch` while preserving all
  existing `/api/v1/db/*` routes.
- [DONE] M-STRUCTURE-UX: Auto-select `stick`/`sphere` representation for
  structures missing complete peptide backbone atoms (`N`, `CA`, `C`, `O`) via
  `has_full_backbone` and `render_hint` metadata + inline notice; pinned
  `3Dmol.js` CDN to `2.5.5` with offline fallback; added **Download Raw
  PDB/mmCIF** and **Save 3D Snapshot (PNG)** export buttons in Structure 3D tab.
- [DONE] M-STRUCTURE-3D: Structure & 3D Synchronization (SŪTRA v0.7).
  Added pure-Python `structure/` package (`parser.py` for PDB & mmCIF with
  metadata, chains, CA coords, numbering gaps, HETATM ligands/ions vs water
  count, `SSBOND_record` vs `geometry_inferred` disulfide tagging; `mapping.py`
  aligning protein sequences onto structure chains via `comparison.alignment`
  with N-terminal offset reporting). Added explicitly synthetic offline test
  fixture `sample_data/sample_insulin_b_chain_mini.pdb`. Added
  `GET /api/v1/structure/sample`, `POST /api/v1/structure/parse`, and
  `POST /api/v1/structure/map-sequence`. Added **Structure 3D** dashboard tab
  with lazy `3Dmol.js` CDN loading + honest offline fallback, representation
  controls, clickable residue strip, and bidirectional Protein Explorer trace
  handoffs (SW v12). 289 tests passing.
- [DONE] M-AUDIT-HARDENING: Full codebase audit & security hardening.
  Added bounded file uploads (10 MB configurable via `SUTRA_MAX_UPLOAD_BYTES`,
  HTTP 413), upload filename sanitization (path traversal/null-byte/CRLF),
  strict UTF-8/null-byte checks in `file_io/fasta.py`, duplicate-empty-ID
  validation, `/api/v1/analyze/detail` validation guard, finite-number
  checks in `comparison/alignment.py` and `protein/properties.py`,
  strict JSON serialization (`allow_nan=False`), configurable CORS origins,
  pinned `httpx` in `requirements.txt`, hoisted `escHtml` + `safeParseJson`
  across `frontend/app.js` fixing unescaped `innerHTML` insertions and
  non-JSON HTTP error handling (SW v11). 282 tests passing.
- [DONE] M-TRACE: Cross-module SŪTRA Trace workflow (SW v10). Added compact
  Active Trace breadcrumb bar with clickable jump-back steps and Clear button,
  plus seamless handoffs: ORF Explorer -> RNA Tab / Mutation Lab / Protein Explorer,
  Central Dogma / RNA Tab -> Mutation Lab / Protein Explorer, and Mutation Lab ->
  Compare WT vs. Mutant Protein (global alignment) / Inspect Mutant Protein.
- [DONE] M-MUTATION-LAB: Mutation consequence pipeline (Wildtype vs. Mutant
  DNA -> mRNA -> Protein). Added independent `mutation/` package supporting
  single-edit mode (1-based substitution, insertion, deletion) and WT/MUT pair
  mode with deterministic classification (`no_change`, `synonymous`,
  `missense` with amino-acid property class change, `nonsense`, `start_loss`,
  `stop_loss`, `in_frame_insertion`, `in_frame_deletion`, `frameshift` with
  premature stop detection, `ambiguous_or_indeterminate`), simplified
  c./p. notation, provenance metadata, and explicit non-clinical disclaimer.
  Added thin `POST /api/v1/mutation/analyze` endpoint, Mutation Lab dashboard
  tab, service worker v7, and 22 new unit/insulin/API tests (238 passing).
- M-CHEMISTRY-VIZ: 2D structure diagrams for nucleotides/amino acids
  (static SVG, not computed) in the frontend. Independent of engine.
- M-BATCH-SCALE: Real progress reporting (sequences processed / total,
  never a fabricated ETA) for large multi-sequence batches; chunked
  processing so the UI stays responsive. Depends on M-API-V1.

### Tier 3 - depends on Tier 2 and/or external data

- [DONE] M-UX-FRIENDLY-V10: Added 4th Universal Search UI box alongside intact
  provider cards, smart 400 recovery button, Data Library ZIP/universal import
  report banner, beginner-friendly collapsible Advanced Options across tabs,
  Service Worker v16, and v0.10.0 documentation (README, CHANGELOG, ROADMAP).
- [DONE] M-UNIVERSAL-IMPORT: Universal format detector, website JSON router
  (UniProt, RCSB, AlphaFold, Reactome, PubChem, ChEBI, Rhea, SŪTRA export),
  and safe bulk ZIP importer (`file_io/universal_import.py`) with Zip Slip,
  symlink, file-count (100), single-file (10 MB), and total uncompressed
  (50 MB) zip-bomb guards integrated into `POST /api/v1/library/import`.
- [DONE] M-STRUCTURE-ALL: Full biomolecular & small-molecule Structure 3D
  support (`structure/small_molecule.py` for SDF/MOL V2000-V3000/MOL2/XYZ,
  `structure/parser.py` DNA/RNA/hybrid/ligand/solvent classification + nucleic
  backbone detection + modified nucleotide mapping + per-atom inspection,
  `structure/editor.py` non-destructive editing & Å distance/angle math tagged
  `locally_edited`), `/api/v1/structure/{samples,edit,measure}` routes, and
  interactive 3D viewer controls (base colors, visibility toggles, 2-click ruler,
  non-destructive editor, sample chips).
- [DONE] M-UNIVERSAL-SEARCH: Pure-Python concurrent ID + free-text name search
  engine (`databases/universal_search.py`), hardened Rhea/ChEBI 2.0 parsing,
  `POST /api/v1/db/universal-search` with auto history logging, and smart
  cross-provider 400 suggestions on legacy endpoints.
- [DONE] M-DATABASE-NCBI: Fetch-by-accession from NCBI directly in the app
  (completed in `M-DATABASES` via `databases/clients.py` and `/api/v1/db/ncbi/{accession}`).
- [DONE] M-DATABASE-UNIPROT-PDB: Same pattern for UniProt/PDB
  (completed in `M-DATABASES` via `/api/v1/db/uniprot/{accession}` and `/api/v1/db/pdb/{pdb_id}`).
- [DONE] M-3D-VIEWER: Integrate an existing molecular viewer (`3Dmol.js`
  with lazy CDN and honest offline fallback — completed in `M-STRUCTURE-3D`).
- M-KNOWLEDGE-GRAPH / M-TRACE / M-INSPECTOR: Once Gene/Protein/
  Structure objects exist with the shared id/source/provenance
  convention, build the click-to-trace feature connecting them.
- M-WORKFLOW-BUILDER: Visual pipeline builder once enough discrete
  analysis steps exist to chain together meaningfully.
- M-R-INTEGRATION: Only when a specific statistical need arises that
  Python doesn't cover well (e.g. certain Bioconductor-only methods).
  Invoked as a subprocess, kept fully optional.
- M-CELL-ORGANISM / M-PATHWAYS: Long-term, curated-data-heavy;
  revisited once database integration (Tier 3 above) is solid.
- M-EDU-MODE: A Learn/Research toggle changing verbosity of
  explanations -- can slot in any time after there is enough content
  to toggle between.
- M-AI-LAYER: Explicitly last. Only after enough real, structured
  data exists for it to explain -- retrieval-grounded only, never
  inventing biology, per our standing rule.

## Testing/validation strategy for all future modules

Every new engine module needs, before merge:
- At least one real reference sequence/dataset (from NCBI or another
  authoritative source), not only synthetic test strings.
- A documented, explicit statement of any biological assumption or
  simplification (same pattern as the ORF start-codon policy, Tm
  method, etc. in the existing engine).
- Edge case tests appropriate to that module's domain.
- An API test exercising the new route(s) via FastAPI's TestClient.
- A manual browser verification step with a screenshot or explicit
  confirmation before the milestone is marked complete.

## Completed in v0.13.0 (M-STRUCT-INTERACT-V13)

- [DONE] **M-STRUCT-STYLE-FIX**: Fixed 3D click-selection sphere override (preserves Cartoon, Cylinder/Tube, Ball & Stick, Stick, Sphere), added opt-in sphere override checkbox (default unchecked), and added color-coded DNA/RNA nucleotide base picker (`All A`/`T`/`G`/`C`/`U`) with Watson–Crick H-bond summaries.
- [DONE] **M-STRUCT-MOTION-EXPORT**: Added 3D turntable rotation, Focus Tour with captions, speed selector (`1×`/`2×`/`4×`), honest static-coordinates badge, WebM capture with fallback notice, and bounded Pillow PNG-to-GIF export (`POST /api/v1/structure/export-gif`).
- [DONE] **M-BIO-PROCESS-ANIM**: Added pure-Python `structure/process_models.py`, `GET /api/v1/structure/process/{entity_key}`, offline inline-SVG "How It Works" conceptual animation player (Play/Pause/Prev/Next/Reset/Speed/Dots/GIF export, `prefers-reduced-motion` compliant), SW `v19`, and `SUTRA_VERSION` `0.13.0`.

## Completed in v0.19.0 (M-FORMATS-QC-PLUGINS)

- [DONE] **Plugin Registry** (`core/plugins.py`): `FormatPlugin` & `AnalysisPlugin` registry with priority ordering and safe error isolation.
- [DONE] **Universal Formats & Read QC** (`file_io/`): FASTQ parser + FastQC-style QC metrics, GenBank/EMBL, GFF/GFF3/GTF & BED coordinate normalization, VCF + Mutation Lab handoff, plain-text SAM summary, XXE-guarded XML, safe YAML subset, and bomb/Tar-Slip-guarded `.gz`/`.tar.gz`.
- [DONE] **Lossless Exports** (`reporting/center.py`): Added `fasta`, `genbank`, `gff3`, `xml`, `svg`, `tar_gz`, and honest `xlsx` HTTP 501 fallback.
- [DONE] **UI & API**: `GET /api/v1/plugins`, `POST /api/v1/qc/fastq`, `POST /api/v1/io/parse`, **Read QC & Formats** sub-tab, SW `v25`, `SUTRA_VERSION` `0.19.0` (481 tests passing).

## Completed in v0.20.0 (M-SEQ-LAB-PHYLO)

- [DONE] **Restriction Digest & Virtual Gel** (`dna/restriction.py`): 24 enzymes, linear/circular topology, methylation caveats, `conceptual_gel_estimate`.
- [DONE] **Primer Lab** (`dna/primers.py`): Salt-adjusted Tm/GC/3'-clamp/dimer/hairpin analyzer, binding scan, and lightweight pair designer.
- [DONE] **Genome / Annotation Track & Collision-Free ORF Lanes**: Greedy interval lane packer + zoomable linear/circular inline-SVG track.
- [DONE] **Lightweight Phylogeny** (`comparison/phylo.py`): UPGMA/NJ dendrogram, Newick export, Jukes–Cantor saturation guard (`lightweight_distance_tree`).
- [DONE] SW `v26`, `SUTRA_VERSION` `0.20.0` (485 tests passing).

## Completed in v0.21.0 (M-UNIFIED-UX-SYNC)

- [DONE] **Projects Manager** (`core/projects.py`): SQLite-backed CRUD + lossless `.sutra.zip`/`.tar.gz` export/import with integrity/traversal guards.
- [DONE] **Home Dashboard (`#viewHome`)**, **Universal Inspector Drawer**, **`Ctrl+K` / `Cmd+K` Quick Jump Palette**, and **Responsive Grouped Nav Filter**.
- [DONE] **Bidirectional `Sequence ↔ Structure` Residue Sync** (preserves active 3D representation).
- [DONE] SW `v27`, `SUTRA_VERSION` `0.21.0` (488 tests passing).

## Completed in v0.22.0 (M-ASSISTANT-R-CLI-SCALE)

- [DONE] **Retrieval-Grounded Biology Assistant** (`assistant/`): Deterministic zero-network Q&A citing real module/session provenance; BYO-LLM adapter disabled by default.
- [DONE] **Optional R Bridge** (`core/r_bridge.py`): Honest `Rscript`/package detection and runnable `.R` script templates.
- [DONE] **Full `sutra` CLI** (`core/cli.py`, `main.py`): 11 subcommands, legacy compatibility, stdin (`-`), `.gz`, directory batch, exit codes `0/1/2/3/4`.
- [DONE] **Benchmark Engine** (`core/benchmark.py`): Bounded runtime & `tracemalloc` peak heap measurements.
- [DONE] SW `v28`, `SUTRA_VERSION` `0.22.0` (493 tests passing).

## Completed in v1.0.0 (M-RELEASE-HARDENING)

- [DONE] **Static Integrity & Privacy Audit** (`scripts/audit_sutra.py`) + `assistant` added to `tests/test_architecture.py` (15 pure-Python engine packages, 0 layer violations).
- [DONE] **Deeper QA & E2E Journey** (`tests/test_v1_e2e_hardening.py`) + fixed `assistant/engine.py` `generate_biological_story(entity_query=...)` bug.
- [DONE] **Containerization & Launcher**: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `scripts/start_sutra.sh`.
- [DONE] **CI & Docs**: `.github/workflows/ci.yml`, `README.md`, `CHANGELOG.md`, `ROADMAP.md`, `SUTRA_VERSION` `1.0.0`, SW `v29`.

## Completed in v1.6.0 (M-STUDIO-UI-GFX-V160)

- [DONE] **Biotech Studio Pro Visual System** (`frontend/styles.css`): Porcelain Light (`#f4f7fb`) & Deep Lab Obsidian Dark (`#060a14`), 4-accent laboratory palette (`teal`/`indigo`/`emerald`/`amber`), density switcher, unified biological color tokens (`--nt-*`, `--aa-*`, `--strand-*`), spotlight glow, custom scrollbars, toast progress bar, and `@media print`.
- [DONE] **Workbench Shell, Splash & Presentation Mode** (`frontend/index.html`, `frontend/ui_gfx.js`): 1-second session-once animated DNA-thread splash, `244px` ↔ `68px` collapsible sidebar rail + mobile frosted drawer, Live Active Context Pill, Studio Look Popover, Presentation Mode (`P`), Keyboard Shortcuts modal (`?`), single-key shortcuts (`P`, `T`, `S`, `?`), and 7 Quick Jump extras.
- [DONE] **Interactive Offline GFX**: Real-time perspective 3D-projected DNA double helix `<canvas>` (z-depth sorting, drag-to-spin, HUD controls), Live Central Dogma Ribbon, 3-Ring Radial Codon Wheel (NCBI Tables 1/2/11), radial KPI gauges, stacked base bars, 10 custom SVG empty states, 3D observatory bezel with quick-load chips, and 5 progressive-disclosure `<details>` drawers.
- [DONE] `SUTRA_VERSION` `1.6.0`, SW `v37` (precaching `/ui_gfx.js`), extended `scripts/audit_sutra.py` & `tests/test_v160_studio_ui.py` (`537 passed, 1 warning`).

## Completed in v1.7.0–v1.7.2 (Typography, SW Network-First & Hero Contrast Fix)

- [DONE] **v1.7.0 (`M-TYPOGRAPHY-CONTRAST-MODERN-V170`)**: Offline modern font stacks (`--font-sans`/`--font-display`/`--font-mono`), larger type scale (`15.5px` base / `13.5px` sm / `12.5px` xs), WCAG 2.1 semantic text roles, inline style cleanup (`541 passed, 1 warning`).
- [DONE] **v1.7.1 (`M-SW-CACHEBUST-FIX`)**: Network-first app-shell Service Worker (`ignoreSearch: true`), `Cache-Control: no-cache` on app shell + `/sw.js`, `?v=` query busting, native `hidden` overlay fail-safes & bounded `#sutraSplash` SVG.
- [DONE] **v1.7.2 (`M-HERO-CONTRAST-TYPE-FIX-V170`)**: Removed legacy `canvas { background: white; }` root cause painting over Dark-mode `.studio-hero`, added cohesive Dark (`#0b1224`→`#101b36`) & Light (`#f8fbff`→`#eef6ff` + dark helix viewport) Hero palettes, centered 3D helix in `.studio-hero-gfx`, reordered eyebrow to `Biotech Studio · v1.7.2 · A ZORO Project`, compacted Hero/Home vertical spacing, visually hid redundant sidebar filter pills while preserving DOM/IDs, added thin dark-aware scrollbars, polished single-row top bar (`Reset` + palette icon), added legacy dark-surface overrides, bumped SW to `v40`, and added `tests/test_v170_contrast_cache.py` (`549 passed, 1 warning`).

## Completed in v1.8.0 (M-DECLUTTER-IA-LAYOUT-V180)

- [DONE] **Slim Single-Row Top Bar & Consolidated `⋯` Tools Menu**: Balanced 3-zone `56px` header (`brand/page title` | centered `Quick Jump · Ctrl+K` | health dot, `Learning | Research`, theme icon, `⋯` Tools menu carrying native `hidden` and housing Studio Look, Presentation Mode, Active Context, Inspector, Shortcuts, Reset).
- [DONE] **Quiet Sidebar Footer & Whisper-Thin Thread Bar**: Hairline group dividers, single-line `v1.8.0 · Offline-First · About` footer popover (`16` engines, `113` API endpoints, `MIT License`), slim `32px` `#biologicalThreadBar` hidden on `#home`.
- [DONE] **4-Zone `#home` Dashboard & Tabbed Showcase**: Compact Hero with inline Smart Start bar + corner 3D Helix `Controls` toggle, unified `#sutraHomeShowcaseTabs` card (`Specimens`, `Codon & Dogma`, `Scale of Life`, `60s Tour`), minimal 4-tile status strip, and 2-column bottom utility row (`Drop Any File` + `Recent Activity`).
- [DONE] **Flattened Workspace Elevation & Collapsed Caveats**: 3-level hierarchy (Canvas → Card → borderless Inner Surface), `1380px` container width, collapsed semantic `.sutra-method-drawer` caveat drawers, collapsed `#structContactsPanel` by default, SW `v41`, `?v=1.8.0` cache busting, and `tests/test_v180_declutter.py` (`554 passed, 1 warning`).

## Post-v1.0.0 Future Directions (Non-Goals for v1.0.0)

- Optional `pysam`/htslib adapter for binary BAM/CRAM decoding.
- Optional nearest-neighbor primer thermodynamics (`SantaLucia` / Primer3) & maximum-likelihood phylogeny wrappers (IQ-TREE/RAxML) when external binaries are supplied.
- Optional live-browser Playwright visual regression suite in CI.

**M-CHEMISTRY-VIZ / M-BATCH-SCALE / M-KNOWLEDGE-GRAPH.**

SŪTRA v0.13.0 builds on v0.12.0 with interactive shape-preserving 3D
selection, motion/GIF/WebM export, and offline conceptual biology animations.
Future scope includes static 2D chemical structure SVGs, chunked large-file
batch job queue with real progress, pathways/knowledge graph, cell/organism
models, optional R integration, and retrieval-grounded AI explanations.
