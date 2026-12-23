# SŪTRA Architecture

SŪTRA follows a strict 3-layer separation designed for scientific testability, concurrency safety, and local-first operation.

```text
frontend/ (vanilla HTML/CSS/JS PWA, SVG, lazy 3Dmol.js)
        │  HTTP /api/v1/*
api/main.py (thin FastAPI layer, GZip, Cache-Control, X-Process-Time-Ms)
        │  top-level eager imports (zero _ModuleLock deadlocks)
16 Pure-Python Engine Packages (zero fastapi / starlette / uvicorn imports)
  core · file_io · dna · rna · mutation · damage · biology · knowledge
  protein · comparison · structure · databases · visualization · reporting
  assistant · stats
```

## Layer Invariants

- **Engine Purity:** Enforced by `tests/test_architecture.py` and `scripts/audit_sutra.py`.
- **Route Ordering:** Every `/api/v1/*` route is registered ahead of the root `/` `StaticFiles` mount.
- **No Function-Local Imports in `api/main.py`:** Enforced via AST check in `tests/test_perf_stability.py`.
- **SQLite WAL Persistence:** `DataStore`, `DatabaseCache`, `JobManager`, `ProjectStore`, `RunVersionStore`, and `WorkflowStore` enable `PRAGMA journal_mode=WAL;`, `synchronous=NORMAL`, and `busy_timeout=5000`.
- **App Shell vs Live API:** `frontend/sw.js` caches only static app-shell assets (`./index.html`, `./styles.css`, `./app.js`, `./manifest.json`, `./icon.svg`, `./codon_data.json`) and explicitly bypasses `/api/`.

## Frontend Modularization Plan

To preserve stability and keep existing static test assertions intact during `v1.5.0`, `frontend/app.js` remains a single classic script while inline CSS has already been extracted into `frontend/styles.css`. In a future milestone (`v1.6.0+`), `frontend/app.js` can be incrementally split into native ES modules under `frontend/js/` (zero bundler required) with a thin compatibility entrypoint:

| Planned Module | Responsibilities | Existing Source Area |
| --- | --- | --- |
| `frontend/js/core.js` | API client (`fetchJsonCached`, `formatApiError`), `escHtml`, `safeParseJson`, theme toggle, error boundary, offline banner, toast system, tab routing, Learning/Research mode, Active Trace bar | Top of `app.js` + mode/nav/UX utilities |
| `frontend/js/quickjump.js` | `Ctrl+K` / `Cmd+K` Command Palette, lazy catalog hydration, grouped empty state, smart fallbacks, keyboard navigation, Guided Insulin Tour | `initUnifiedUxSync()` palette & home tour |
| `frontend/js/labs.js` | Sequence Analysis, ORFs, Restriction & Virtual Gel, Primers, Motif Lab, Central Dogma/RNA, Replication, Splicing, ncRNA, Mutation Lab, Damage & Repair, Cell/Organism, Codon Explorer | Analysis/RNA/Mutation/Damage/Biology/Codons |
| `frontend/js/structure3d.js` | Protein Explorer, `3Dmol.js` lazy loader, non-destructive edits, Å ruler, Binding Contacts, DNA/RNA base picker, turntable/Focus Tour, GIF export, process animations | Protein + Structure 3D sections |
| `frontend/js/omics.js` | Universal Compare, Pairwise Dot-Plot SVG, interactive Phylogeny tree, Stats & Omics Lab (SVD PCA, Volcano, Heatmap, OLS regression), R script bridge | Compare + v1.2/v1.3 stats/omics sections |
| `frontend/js/reports.js` | Databases (4 boxes), History & Run Versions/Diff, Data Library, Projects CRUD/archives, Report Center, Workflow Builder CRUD, Knowledge Graph & Story, Ask SŪTRA | Databases/History/Library/Projects/Reports/KG |

**Migration order:**
1. Add `<script type="module" src="js/main.js"></script>` only after moving pure helpers (`core.js`) behind shared exports.
2. Precache every `frontend/js/*.js` module in `sw.js` `APP_SHELL_FILES`.
3. Update static regex assertions in `tests/` (`test_v12_audit.py`, `test_workflows_learning_a11y.py`, `test_v141_quickjump.py`, `scripts/audit_sutra.py`) to scan `frontend/js/**/*.js` alongside `frontend/app.js`.
4. Add a `node --check` sweep over all module files in CI.
