# Changelog

All notable changes to **SŪTRA** are documented here, derived chronologically
from Git commit history on `main`.

## [1.8.1] — 2026-12-23 (M-QA-BUGFIX-CI-V181)

### Fixed & Hardened
- **CI Workflow & Bare `pytest` Imports (`pytest.ini`, `.github/workflows/ci.yml`):** Added root `pytest.ini` (`pythonpath = .`, `testpaths = tests`) so both bare `pytest` and `python -m pytest` resolve project packages reliably on clean clones (fixes `ModuleNotFoundError` for `comparison`/`api` on bare `pytest`). Updated CI workflow to set `MPLBACKEND: Agg`, invoke `python -m pytest tests/ -v`, and run `node --check` on both `frontend/app.js` and `frontend/ui_gfx.js`.
- **[HIGH] Corrupt `.gz` / `.tar.gz` HTTP 500 → HTTP 400 (`file_io/structured.py`):** Wrapped `decompress_gzip_safe` and `extract_tar_gz_safe` to catch `(gzip.BadGzipFile, EOFError, OSError, zlib.error)` and `tarfile.TarError`, raising clean `ValueError` messages with zero server path leaks. Verified `/api/v1/io/parse` and `/api/v1/qc/fastq` return HTTP `400` on malformed, fake, and truncated archives.
- **[MEDIUM] `GET /favicon.ico` 404 (`frontend/index.html`, `api/main.py`):** Added `<link rel="icon" type="image/svg+xml" href="/icon.svg">` to `<head>` and registered `GET /favicon.ico` ahead of the static mount serving `frontend/icon.svg` with `image/svg+xml` and `Cache-Control: no-cache` (HTTP `200`).
- **[MEDIUM] Dark-Mode Hardcoded Light Backgrounds (`frontend/styles.css`, `frontend/app.js`):** Added `html[data-theme="dark"]` theme-aware overrides for `.method-card-learn`, `.sutra-cmd-group`, `.sutra-cmd-chip`, `.prot-hydro-canvas-wrap`, `.prot-residue-btn.selected`, and confirmed legacy light panels across the workbench. Updated `drawHydropathyChart()` in `frontend/app.js` to render legible dark-mode grid/axis/curve colors (`#5eead4` curve, `#cbd5e1` ticks) and redraw automatically on theme toggle.
- **[MEDIUM] Hero 3D Helix Overlapping Text on `<=720px` (`frontend/styles.css`, `frontend/ui_gfx.js`):** Under `@media (max-width: 720px)`, moved `#sutraHeroCanvas` and `.studio-hero-gfx` out of absolute full-card overlay into normal stacked `grid-row: 2` flow (`height: 240px`) directly below the Hero headline, subtitle, Smart Start bar, and CTAs; updated `draw3dHelixFrame()` to center inside the stacked canvas rect while keeping `background: transparent` and the `1280px+` desktop side-by-side layout intact.
- **[LOW] Temp-Path Leak, DB 2×2 Grid, Toast Placement & Cache Headers (`api/main.py`, `frontend/index.html`, `frontend/styles.css`):** Added `_sanitize_fasta_error()` across all `FastaParseError` handlers so empty/invalid FASTA HTTP `400` responses report the sanitized upload filename instead of `/tmp/...`. Shortened UniProt/RCSB button labels to `Fetch & Open` (preserving destination `title` tooltips), slimmed `#univTargetSelect`, enforced `white-space: nowrap` on `.db-box-header .prov-badge`, moved `.sutra-toast-container` to bottom-right (`bottom: 20px; right: 20px`) clearing the `56px` sticky top bar, and added explicit `Cache-Control: no-cache` for `/manifest.json`, `/codon_data.json`, `/icon.svg`, `/icon-maskable.svg`, and `/favicon.ico`.
- **Version, SW Cache & Regression Tests:** Bumped `core/version.py` → `1.8.1`, `frontend/sw.js` → `sutra-app-shell-v42`, `?v=1.8.1` asset query strings, relaxed `test_v180_declutter.py` version assertion to track `SUTRA_VERSION`, and added `tests/test_v181_qa_fixes.py` (`560 passed, 1 warning`, `styles.css` braces `1377/1377`).

## [1.8.0] — 2026-12-23 (M-DECLUTTER-IA-LAYOUT-V180)

### Changed & Polished
- **Slim Single-Row Top Bar & Consolidated Tools Menu (`frontend/index.html`, `frontend/ui_gfx.js`, `frontend/styles.css`):** Refactored `.studio-topbar` to a balanced 3-zone `56px` layout: brand + active page title left, centered `Quick Jump · Ctrl+K` pill, and right-aligned health dot (no bulky text badge), compact `Learning | Research` toggle, Sun/Moon icon, and one consolidated **`⋯` Tools / Workspace Menu** (`#topbarToolsMenu`, native `hidden`) grouping Studio Look, Presentation Mode (`P`), Active Context / Universal Inspector, Keyboard Shortcuts (`?`), and Reset Workspace while keeping all original DOM IDs intact.
- **Quiet Sidebar Footer & Whisper-Thin Biological Thread Bar:** Added subtle hairline dividers between sidebar groups and a single-line footer (`v1.8.0 · Offline-First · About`) opening `#sidebarAboutPopover` (`16` engines, `113` API endpoints, `MIT License`, capabilities shortcut). Styled `#biologicalThreadBar` as a slim `32px` border-bottom rail and hid it on `#home` (`body[data-active-view="home"] #biologicalThreadBar`).
- **Home Decluttered into 4 Calm, Harmonious Zones:**
  1. **Unified Hero Card** — Simplified eyebrow (`Biotech Studio · A ZORO Project`), 1-line subtitle, inline **Smart Start** input bar (`Launch`), 2 clean CTAs (`Analyze Data`, `Explore Biology`), visually hidden dev chips & duplicate Hero buttons, and corner `Controls` toggle (`#heroHudToggleBtn`) for the transparent 3D Hero Helix canvas.
  2. **Tabbed Interactive Studio Showcase (`#sutraHomeShowcaseTabs`)** — Consolidated competing Home bands into 4 segmented tabs (`Specimens` default visible; `Codon & Dogma`, `Scale of Life`, and `60s Tour` natively `hidden` until selected, persisted in `localStorage`).
  3. **Minimal 4-Tile Status Row** — `Active Sequence` | `3D Structure` | `Projects` | `Saved Fetches` (redundant `Server Status` tile visually hidden with IDs intact).
  4. **2-Column Bottom Utility Row** — Compact `Drop Any File` card left + combined `Recent Activity` (`Projects` & `Recent Fetches`) right. Legacy duplicate 8-card `.home-grid` and 3-card `.studio-starter-grid` stay visually hidden with DOM IDs preserved.
- **Flattened Workspace Nesting & Collapsed Caveats:** Established a 3-level elevation hierarchy (Canvas → Card → borderless Inner Subtle Surface), consistent `1380px` max-width & `24px`/`16px` rhythm, hid redundant `.workflow-quick-strip` strips, collapsed `#compareDisclaimer`, `#alignDisclaimer`, RNA `scientific-disclaimer`, `#mutDisclaimerBox`, and Omics warning banner into semantic `<details class="sutra-method-drawer">` drawers (collapsed by default with compact status pills), and collapsed `#structContactsPanel` by default for a viewer-first 3D workspace.
- **Version, SW Cache & Tests:** Bumped `core/version.py` → `1.8.0`, `frontend/sw.js` → `sutra-app-shell-v41`, `?v=1.8.0` query strings in `frontend/index.html`, updated the single eyebrow version check in `tests/test_v170_contrast_cache.py`, and added `tests/test_v180_declutter.py` (`554 passed, 1 warning`, `styles.css` braces `1341/1341`).

## [1.7.2] — 2026-12-23 (M-HERO-CONTRAST-TYPE-FIX-V170)

### Fixed & Polished
- **Root-Cause Hero Card Background Bug (`frontend/styles.css`, `frontend/ui_gfx.js`):** Removed legacy global `canvas { background: white; }` (line 1482) and enforced `#sutraHeroCanvas { background: transparent !important; z-index: 1 !important; }` so the transparent `<canvas>` no longer paints a solid white sheet over `.studio-hero` in Dark or Light mode.
- **Cohesive Dark & Light Hero Palettes + WCAG 2.1 Verification (`frontend/styles.css`):** Added explicit `--hero-*` tokens achieving **16.29–17.82:1** title, **13.28–14.53:1** subtitle, **10.15:1** Dark / **6.41:1** Light eyebrow pill, **12.81–14.97:1** chips, **14.24–17.85:1** ghost buttons, and **12.56–17.06:1** viewport caption/HUD pill contrast. Dark mode uses deep Obsidian/Indigo glass (`#0b1224` → `#101b36`) with bio-teal/indigo radial glow; Light mode uses Porcelain (`#f8fbff` → `#eef6ff`) with dark ink and a dark rounded viewport frame behind `.studio-hero-gfx`.
- **Hero Centering, Eyebrow & Above-the-Fold Compacting (`frontend/index.html`, `frontend/ui_gfx.js`, `frontend/styles.css`):** Reordered eyebrow to `Biotech Studio · v1.7.2 · A ZORO Project`, synced `homeKpiServerSub` to `v1.7.2 · 16 engines`, centered the 3D helix inside `.studio-hero-gfx` on wide viewports, bumped canvas base labels (`10px`/`10.5px`), and tightened Hero/Smart Start/KPI/Specimens vertical spacing so the 5 Featured Bio-Specimens cards sit comfortably near/above the fold on laptop screens.
- **Sidebar De-Clutter, Thin Dark Scrollbars & Top Bar Polish (`frontend/styles.css`, `frontend/index.html`):** Visually hid the redundant 2-row `.nav-group-bar` filter pills via CSS (all DOM nodes & IDs preserved), tightened sidebar nav spacing so all 6 groups (`HOME` → `REPORTS`) fit cleanly, added thin dark-aware scrollbars (`scrollbar-width: thin`), replaced the redundant Sun icon on `#studioLookBtn` with a distinct palette SVG icon, shortened `#resetWorkspaceBtn` label to `Reset`, and tuned top-bar padding/widths for a single clean row at `1280px+`.
- **Legacy Surface Dark-Mode Audit & Secondary Copy Cleanup (`frontend/styles.css`, `frontend/index.html`):** Added `[data-theme="dark"]` overrides for `.struct-res-btn`, `.mode-pill-btn.active`, `.toggle-btn.active`, `.inspector-card`, `.genetic-code-grid-wrapper`, `.codon-box`, `.codon-box.stop`, `.db-box-accent-univ`, and `.upload-box.dragover`; brightened secondary copy and cleaned remaining hardcoded `#576574`, `#52606d`, `#1d4ed8`, and `#64748b` inline styles.
- **Cache Reliability & Regression Tests (`core/version.py`, `frontend/sw.js`, `tests/test_v170_contrast_cache.py`):** Bumped forward to `1.7.2` (preserving existing `v1.7.0` tag and `1.7.1` SW fix `e757040`) and `sutra-app-shell-v40`, updated `?v=1.7.2` query strings in `frontend/index.html`, and added `tests/test_v170_contrast_cache.py` verifying transparent Hero canvas, Hero + body WCAG 2.1 contrast, eyebrow order, hidden filter pills, thin scrollbars, dark surface overrides, network-first SW, `Cache-Control: no-cache`, and native `hidden` overlay fail-safes (`549 passed, 1 warning`).

## [1.7.0] — 2026-12-23 (M-TYPOGRAPHY-CONTRAST-MODERN-V170)

### Added & Changed
- **M-TYPOGRAPHY-CONTRAST-MODERN-V170 (Typography, Color-Contrast & Overall Site Modernization):**
  - **Offline Modern Typography System (`frontend/styles.css`):** Introduced clean zero-CDN font stacks (`--font-sans`, `--font-display`, `--font-mono`) targeting locally installed families (`Ubuntu Sans`, `Ubuntu`, `Carlito`, `JetBrainsMono Nerd Font`, `JetBrainsMono NF`, `Ubuntu Sans Mono`, plus crisp fallbacks), enabled `optimizeLegibility`, antialiasing, and `tabular-nums` on numbers/KPIs/tables/coordinates/sequences.
  - **Larger, Airy Type Scale:** Upgraded base body text to `--fs-base: 15.5px` (`line-height: 1.6`), labels/nav/tables to `--fs-sm: 13.5px`, micro-floor badges/tags/captions to `--fs-xs: 12.5px`, lead/card titles to `--fs-md: 16.5px`, and fluid display headings (`--fs-lg`, `--fs-xl`, `--fs-hero`). Eliminated all sub-`12px` UI font sizes across `styles.css` (117 rules), `index.html` (111 inline rules), `ui_gfx.js` (5 rules), and `app.js` (117 inline + 13 `cssText` rules).
  - **WCAG 2.1 AA/AAA Multi-Color Text Role System:** Added vivid, distinct semantic foreground tokens for both **Crisp Porcelain Lab (Light)** and **Luminous Deep Obsidian (Dark)** (`--text-primary`, `--text-secondary`, `--text-muted`, `--text-heading`, `--text-eyebrow`, `--text-link`, `--text-accent-indigo`, `--text-accent-teal`, `--text-accent-emerald`, `--text-accent-amber`, `--text-accent-rose`, `--text-accent-sky`, `--text-code`), achieving **17.4–18.9:1** primary ink, **13.1–15.4:1** secondary copy, **6.9–9.8:1** muted text, and **>= 4.5:1** on every single colored semantic role across canvas, card, and alt surfaces.
  - **Hardcoded Inline Style Cleanup (`index.html`, `app.js`, `styles.css`):** Replaced hardcoded dim colors (`color:` — 213 in `index.html`, 119 in `app.js`, 78 token/color/font updates + 7 stragglers in `styles.css`), neutral light inline backgrounds (37 in `index.html`, 50 in `app.js`), and inline borders (101 in `index.html`, 43 in `app.js`) with theme-aware CSS variables so Dark Mode has zero blinding white boxes or unreadable dark-on-dark ink.
  - **Overall Site Modernization & Button Contrast:** Added saturated `--btn-primary-start`/`--btn-primary-end` jewel-toned gradients ensuring `>= 5.0:1` white button ink across all 4 accents (`teal`, `indigo`, `emerald`, `amber`) in both Light and Dark themes. Refined card radius (`14px–16px`), visible `1px` borders, shadows, padding (`22px 24px`), color-coded KPI tiles, zebra-striped sticky tables with Indigo uppercase headers, crisp `opacity: 1` placeholders, bold `13.5px` sidebar nav with active Teal bar, high-opacity frosted modals/Quick Jump/Inspector, and clean responsive scaling (`1280px`, `720px`, `390px`).
  - **Service Worker & Automated Contrast Test:** Bumped `core/version.py` -> `1.7.0`, `frontend/sw.js` -> `sutra-app-shell-v38`, updated `tests/test_v160_studio_ui.py` version/SW checks to `>=`, and added pure-stdlib `tests/test_v170_typography_contrast.py` enforcing WCAG 2.1 luminance contrast ratios, distinct semantic hues, type-scale floors, zero sub-`11.5px` font declarations, zero external URLs, and CSS brace balance (`541 passed, 1 warning`).

## [1.6.0] — 2026-12-23 (M-STUDIO-UI-GFX-V160)

### Added & Changed
- **M-STUDIO-UI-GFX-V160 (Biotech Studio Pro UI & Interactive GFX):**
  - **Visual System & Color Architecture (`frontend/styles.css`):** Upgraded dual-theme tokens to **Laboratory Porcelain Light** (`#f4f7fb` canvas, pure white elevated cards) and **Deep Lab Obsidian Dark** (`#060a14` canvas, `#0d1424` translucent frosted cards with `backdrop-filter: blur(12px)` and specular top-edge sheen). Added a **4-Accent Laboratory Palette Switcher** (`teal`, `indigo`, `emerald`, `amber` persisted via `sutra_accent`), **View Density Switch** (`comfortable` | `compact` via `sutra_density`), **Unified Biological Color Tokens** (`--nt-a/t/u/g/c`, `--aa-hydrophobic/polar/positive/negative/special/stop`, `--strand-fwd/rev`), cursor-tracking Bento spotlight glow (`--mx`/`--my`), custom scrollbars, animated toast progress bar, shimmer skeleton loaders, `@keyframes sutraFadeUp`, `prefers-reduced-motion: reduce` guards, and a clean **`@media print`** stylesheet.
  - **Workbench Shell, Splash & Presentation Mode (`frontend/index.html`, `frontend/ui_gfx.js`):** Added a 1-second session-once animated DNA-thread brand splash (`#sutraSplash` with `Skip`/`Esc` and reduced-motion bypass), `244px` ↔ `68px` collapsible desktop sidebar rail (`sutra_sidebar_collapsed`) + mobile frosted drawer (`< 1024px`), slim sticky top bar with **Live Active Context Pill** (`#topbarContextPill`), **Studio Look Popover** (theme + 4 accent swatches + density), **Presentation Mode** (`body.sutra-presentation-mode`, shortcut `P`), **Shortcuts Modal** (`?` with tactile `<kbd>` keycaps & focus restoration), single-key shortcuts (`P`, `T`, `S`, `?` ignoring editable elements/modifiers), living Biological Thread pulse bar, and live `/api/v1/health` dot pill.
  - **Showstopper Offline GUI Graphics (`frontend/index.html`, `frontend/ui_gfx.js`):**
    - Upgraded `<canvas id="sutraHeroCanvas">` to a **real-time perspective 3D-projected interactive DNA Double Helix** with z-depth sorting, **3 visual modes (`Double Helix` | `Wave` | `Lattice`)**, **sequence-driven coloring** synced live from `#dogmaMiniInput` / `Sync to 3D Helix`, dual sugar-phosphate backbones, luminous phosphate nodes, color-coded `A–T` (2 H-bonds) and `G–C` (3 H-bonds) rungs, atmospheric depth fade, ambient particles, live `--accent` color reactivity, pointer hover tilt, **horizontal drag-to-spin**, and corner HUD pills (`Pause/Play`, `Base Labels`, `Reset Tilt`) plus `"Conceptual 3D Helix GFX"` caption.
    - Added **Featured Bio-Specimens Deck** (`#featuredSpecimensDeck`: 5 curated inline-SVG specimen cards launching Human Insulin `NM_000207.3 · 4INS`, Yeast Phe-tRNA `1EHZ`, B-DNA Dodecamer `1BNA`, UV Damage → NER Lab, and FASTQ Read QC Lab).
    - Added **Interactive "Scale of Life" Zoom Explorer** (`#sutraScaleExplorer`) spanning 10 orders of magnitude (`0.34 nm Nucleotide` → `2 nm DNA Helix` → `5 nm Protein (4INS)` → `25 nm Ribosome` → `1 µm Mitochondrion` → `20 µm Cell` → `1.7 m Organism`) with horizontal slider, clickable stops, glowing inline-SVG viewport, real scale bar, and `Jump into this layer →` CTA.
    - Added **Live Central Dogma Mini-Playground + DNA Barcode + H-Bond Schematics** (`#sutraLiveDogmaRibbon`) with preset chips (`Insulin Start`, `Ambiguous GCN`, `Point Mutation`), live color-coded `5' DNA` → `mRNA` → `Amino Acid Beads`, **DNA Barcode fingerprint SVG strip** (also embedded in `#topbarContextPill`), clickable **Base-Pair H-Bond Schematic cards** (`A=T · 2 H-bonds`, `G≡C · 3 H-bonds`, `A=U · RNA pair` with Light/Dark theme-adaptive connector contrast), `Sync to 3D Helix`, and `Open Full Analysis →` handoff.
    - Added **Interactive 3-Ring Radial Codon Wheel** (`#sutraCodonWheelMount`) pure-JS SVG sunburst covering NCBI Translation Tables 1, 2 (Vert. Mito), and 11 (Bacterial) with live readout, `Inspect`, and `Send to RNA Lab`.
    - Added ultra-thin top loading progress shimmer bar (`#sutraTopProgressBar`), iridescent gradient card border treatment, glass tooltips, connected horizontal stepper rail on the 6-step Guided Insulin Tour, `window.SutraGFX.renderRadialGauge()`, `renderBaseBar()`, `renderDnaBarcode()`, `animateNumber()`, `setHeroSequence()`, `setHeroMode()`, **10 custom inline-SVG empty states** (`dna`, `rna`, `cell`, `protein`, `structure`, `pathway`, `chart`, `search`, `folder`, `microscope`), quick-load PDB chips (`1BNA`, `1EHZ`, `4INS`) inside the recessed `#structViewerBox` bezel, 8 Bento quick-action cards with inline-SVG illustrations, and 5 `<details class="sutra-advanced-drawer">` progressive-disclosure accordions.
    - Registered 9 Studio Controls & GFX actions into `Ctrl+K` Quick Jump via `window.__sutraExtraCmdItems` (incl. `Open Scale of Life Explorer` and `Open Live Dogma & H-Bond Lab`).
  - **Service Worker, Audit & Tests:** `core/version.py` `1.6.0`, `frontend/sw.js` `sutra-app-shell-v37` (precaching `/ui_gfx.js`), extended `scripts/audit_sutra.py` to enforce zero external `http(s)://` URLs in `styles.css`/`ui_gfx.js` and recognize dynamic template IDs in `ui_gfx.js`, updated `tests/test_v160_studio_ui.py` (`537 passed, 1 warning`).

## [1.5.0] — 2026-12-23 (M-PRODUCT-POLISH-V150)

### Added & Changed
- **M-PRODUCT-POLISH-V150**:
  - **Repo Trust & Hygiene Docs:** Added MIT `LICENSE` (`Copyright (c) 2026 SŪTRA Contributors`), `CONTRIBUTING.md`, `SECURITY.md`, and `docs/ARCHITECTURE.md` (including the Frontend Modularization Plan mapping `frontend/app.js` into future ES modules: `core`, `quickjump`, `labs`, `structure3d`, `omics`, `reports`). Added License & Documentation links to `README.md`.
  - **Inline CSS Extraction & PWA Polish:** Extracted inline `<style>` from `frontend/index.html` into `frontend/styles.css` (linked via `<link rel="stylesheet" href="/styles.css">`, precached in `frontend/sw.js` -> `sutra-app-shell-v36`, gzip-compressed via `GZipMiddleware`). Polished `frontend/manifest.json` and added `frontend/icon-maskable.svg` alongside `frontend/icon.svg` so all referenced icons exist with zero 404s.
  - **Light / Dark Theme Toggle:** Added header `#themeToggleBtn` persisting `sutra_theme` safely in `localStorage`, honoring `prefers-color-scheme` on first paint (zero FOUC), with high-contrast `[data-theme="dark"]` variables across cards, tables, modals, drawers, inputs, and Quick Jump.
  - **Global Error Boundary & Offline Server Banner:** Added non-spammy, deduplicated `window` `error` / `unhandledrejection` handlers surfacing dismissible escaped error toasts (`escHtml()`), plus `#sutraOfflineBanner` triggered on `offline` events and unreachable `/api/v1/*` calls with Retry Health and `./scripts/start_sutra.sh` guidance.
  - **60-Second Guided "Insulin Biological Thread" Tour:** Added dismissible 6-step stepper card (`#insulinTourCard`) on `#home` with progress bar (`localStorage`-persisted) linking directly to Insulin DNA (`NM_000207.3`), RNA & Splicing, UV Damage/Repair, Protein Explorer, `4INS` 3D Structure, and Pathway Story & Report Center.
  - **Quick Jump Integration:** Added `"Toggle Light/Dark Theme"` and `"Start Guided Insulin Tour"` starter actions inside `Ctrl+K` Quick Jump.
  - **Ambiguous-Codon Transparency:** Added `resolve_ambiguous_rna_codon()` and backwards-compatible `ambiguous_codons` / codon-track expansion metadata in `rna/translation.py` (e.g., `ATGGCNTACTGA` -> `GCN` expands to `GCA/GCC/GCG/GCU`, all encoding `A / Alanine`), preserving `protein_sequence = "MXY"`, plus `#rnaAmbiguousAlert` banner and codon-inspector details in the UI.
  - **Readiness Endpoint:** Extended `GET /api/v1/health` (`Cache-Control: no-store`) to return `version`, `engine_packages: 16`, and live `sqlite_wal` status.
  - Added `tests/test_v150_polish.py` and updated `tests/test_v141_quickjump.py` & `tests/test_process_models.py` for extracted `styles.css` (`533 passed, 1 warning`).

## [1.4.1] — 2026-12-22 (M-QUICKJUMP-UX-V141)

### Added & Fixed
- **M-QUICKJUMP-UX-V141**:
  - Upgraded `Ctrl+K` / `Cmd+K` Quick Jump Palette into a grouped Command & Suggestion Palette (`frontend/index.html`, `frontend/app.js`, `sw.js` -> `sutra-app-shell-v35`):
    - Crisp empty-state sections: **Start Here / Quick Actions** (Human Insulin `NM_000207.3`, Human vs Mouse Insulin Compare, UV Damage & Repair, `1EHZ` tRNA 3D, `4INS` Insulin 3D, Sample Report Bundle, Stats & Omics Demo), **Continue / Recent** (active sequence/3D structure + recent History & Projects, omitted when empty), **Try Searching / Ask SŪTRA** chips, **Jump to Any Module / Sub-Tab** (`Explore`, `Analyze`, `Simulate`, `Data & Projects`, `Reports`), and **Indexed Reference Items**.
    - One-time lazy hydration via `fetchJsonCached()` on first palette open (organisms, organelles, pathways, restriction enzymes, motif presets, 3D sample datasets, saved projects, library items, and recent history) with a non-blocking spinner and honest offline notice.
    - Full keyboard navigation (`ArrowUp`/`ArrowDown` with highlight & scroll-into-view, `Enter` execute or smart fallback, `Esc` close with reliable focus restoration after removing the conflicting duplicate `keydown` listener).
    - Replaced dead-end `"No matching jump target."` with explicit **`Ask SŪTRA about "<query>"`**, **`Search Databases for "<query>"`**, and **`Search Knowledge Graph for "<query>"`** fallback rows.
    - Added footer bar with keyboard hints (`↑↓ Navigate · Enter Open · Esc Close`) and dynamic result count, touch-friendly `Quick Jump` + `Ctrl+K` header badge, and responsive CSS for `1280px`, `~720px`, and `390px` viewports.
  - Added reusable `window.__sutraTraceInGraph` helper and `"Trace in SŪTRA"` buttons on Universal Inspector, Damage & Repair summary, Knowledge Graph search cards, Motif Lab results, Restriction Digest results, and Volcano plot inspector payload.
  - Added `formatApiError()` helper giving honest local-server-unreachable messages on network failures in `fetchJsonCached()`, Ask SŪTRA, Universal Search, Projects, Motif Lab, and Restriction Digest.
  - Added `docs/SCIENTIFIC_METHODS.md` documenting core formulas (GC%, Wallace vs salt-adjusted Tm, Gardiner-Garden CpG, Kyte-Doolittle, UPGMA/NJ, BH-FDR, SVD PCA), genetic-code/ORF policies, and explicit scientific limitations.
  - Added `tests/test_v141_quickjump.py` and bumped `SUTRA_VERSION` to `1.4.1` and Service Worker to `sutra-app-shell-v35`.

## [1.4.0] — 2026-12-22 (M-WORKFLOW-LEARN-A11Y-QA)

### Added & Changed
- **M-WORKFLOW-LEARN-A11Y-QA**:
  - Extended `core/workflows.py` with `WorkflowStore` (SQLite WAL, `synchronous=NORMAL`, `busy_timeout=5000`, indexed): full persistent CRUD (`create`, `list`, `get`, `update`, `duplicate`, `delete`, `rerun`, schema-validated `import_workflow_json`).
  - Added pure-Python `knowledge/learning.py`: curated `"What Happens If?"` scenarios and deterministic self-check quiz items derived directly from live SŪTRA engines (`protein.codon_table`, `protein.genetic_codes`, `damage.catalog`, `rna.splicing`, `dna.statistics`, `dna.restriction`, `biology`). Fixed real dict-key mismatches (`recognition_site`, `amino_acid_name`, `GeneticCodeTable.codon_map`, `Sequence` arg).
  - Added FastAPI routes (top-level imports, ahead of `/`): `GET/POST /api/v1/workflows/saved`, `POST /api/v1/workflows/saved/{wf_id}/duplicate`, `PUT/DELETE /api/v1/workflows/saved/{wf_id}`, `POST /api/v1/workflows/saved/{wf_id}/rerun` (`no-store`), plus `GET /api/v1/learning/scenarios` and `GET /api/v1/learning/quiz` (`max-age=3600` + `lru_cache`).
  - Updated frontend (`sw.js` -> `sutra-app-shell-v34`): Persistent Workflow Builder CRUD + Import/Export JSON + step progress bar (`Step X / N`, elapsed/measured ETA); Interactive Learning Lab card (`method-card-learn`, auto-hidden in Research mode, lazy-loaded via `fetchJsonCached`); accessibility pass (skip-to-content link, `aria-label` on close buttons, `Escape` closes Universal Inspector & `Ctrl+K` with focus restoration).
  - Added `tests/test_workflows_learning_a11y.py`.
  - Updated `README.md` accurately for SŪTRA `v1.4.0` (`113` `/api/v1/*` routes, `16` pure-Python engine packages, `522 passed, 1 warning`).
  - Bumped `SUTRA_VERSION` to `1.4.0` and Service Worker to `sutra-app-shell-v34`.

## [1.3.0] — 2026-12-22 (M-STATS-OMICS-BRIDGES)

### Added & Changed
- **M-STATS-OMICS-BRIDGES**:
  - Added pure-Python `stats/` package (now **16** pure-Python engine packages verified by `tests/test_architecture.py` & `scripts/audit_sutra.py`):
    - `stats/engine.py`: descriptive stats (`n`, `mean`, `median`, `std`, `q1/q3`, `iqr`, `min/max`, `skewness`), Pearson & Spearman correlation matrices, OLS simple linear regression (`slope`, `intercept`, `r_squared`, `residuals`, approximate two-sided p-value with explicit `normal_approximation_no_scipy` note), two-group Welch's t-test + Cohen's d + deterministic permutation p-value, and chi-square contingency test with Fisher note.
    - `stats/omics.py`: bounded CSV/TSV exploratory expression-matrix lab (`log2_cpm`, `log2`, `cpm`, `none`), exact SVD PCA (`numpy.linalg.svd`), deterministic k-means + average-linkage dendrogram JSON, exploratory differential expression with exact Benjamini–Hochberg FDR (`q`-value), volcano points, and row Z-score heatmap. Explicitly labeled `exploratory_statistics — NOT DESeq2/edgeR/limma`.
  - Extended `core/r_bridge.py` with `omics_deseq2_pca` and `descriptive_stats` runnable `.R` templates (fixed `data.script` key in frontend download handler).
  - Added FastAPI routes (top-level imports, ahead of `/`): `GET /api/v1/system/capabilities`, `POST /api/v1/stats/describe`, `POST /api/v1/stats/compare`, `POST /api/v1/stats/regression`, and `POST /api/v1/omics/explore`.
  - Added **Stats & Omics** sub-tab under `Reports & Workflows` (`sw.js` -> `sutra-app-shell-v33`) with `SYNTHETIC DEMO` loader, System Capabilities badges, inline-SVG PCA / Volcano (clickable to Universal Inspector!) / Heatmap / OLS Regression charts, JSON export, DESeq2 `.R` template download, and Clear button.
  - Added `tests/test_stats_omics.py` and updated `tests/test_architecture.py` & `scripts/audit_sutra.py` to enforce 16 pure-Python packages.
  - Bumped `SUTRA_VERSION` to `1.3.0` and Service Worker to `sutra-app-shell-v33` (`518 passed, 1 warning`).

## [1.2.0] — 2026-12-22 (M-VERSIONING-DOTPLOT-COMP)

### Added & Changed
- **M-VERSIONING-DOTPLOT-COMP**:
  - Added pure-Python `core/history_versions.py` (SQLite WAL, `synchronous=NORMAL`, `busy_timeout=5000`, indexed): immutable git-like analysis run snapshots (`v1 -> v2 -> v3`) with `root_id`, `parent_run_id`, `project_id`, `version_num`, `label`, `module`, `input_hash`, `parameters_json`, `metrics_json`, `result_summary_json`, `notes`, `created_at`, plus structured `diff_runs(run_a, run_b)`.
  - Added pure-Python `comparison/dotplot.py`: bounded windowed pairwise dot-plot matrix (DNA/RNA/protein, forward + optional DNA reverse complement, stride downsampling notice when exceeding `max_dim`).
  - Added FastAPI routes (top-level imports, ahead of `/`, `no-store` on `/api/v1/runs*`): `GET /api/v1/runs`, `POST /api/v1/runs`, `GET /api/v1/runs/{run_id}`, `GET /api/v1/runs/lineage/{root_id}`, `POST /api/v1/runs/diff`, and `POST /api/v1/compare/dotplot`.
  - Updated frontend (`sw.js` -> `sutra-app-shell-v32`): Run Versions & Diff panel inside History with `v1 → v2 → v3` lineage chips and side-by-side parameter/metric delta table; Pairwise Dot-Plot inline-SVG viewer inside Compare with forward/revcomp toggles, hover coordinates, and SVG export; interactive phylogenetic tree zoom (`+`/`-`/`Reset`), branch-length labels, and clade collapse/expand; one-click `"Human vs Mouse Insulin Full Compare"` preset (`4INS` context).
  - Added `tests/test_versioning_dotplot.py`.
  - Bumped `SUTRA_VERSION` to `1.2.0` and Service Worker to `sutra-app-shell-v32` (`513 passed, 1 warning`).

## [1.1.0] — 2026-12-22 (M-MOTIF-PROTEIN-3D-CONTACTS)

### Added & Changed
- **M-MOTIF-PROTEIN-3D-CONTACTS**:
  - Added pure-Python `dna/motifs.py` (Motif Laboratory): exact, IUPAC-degenerate, and ReDoS-safe bounded regex search on both strands with 1-based coordinates, curated educational presets (TATA-box `TATAWAW`, CAAT box, Kozak `RCCATGG`, Poly-A `AWTAAA`, Shine-Dalgarno `AGGAGG`), CpG island windowed heuristic (`gardiner_garden_style_heuristic`), and simple tandem repeat / homopolymer scan.
  - Added pure-Python `protein/motifs.py`: curated PROSITE-style lightweight presets (N-glycosylation, PKC/CK2 phosphorylation, RGD, ATP/GTP P-loop, leucine zipper, C2H2 zinc finger — tagged `heuristic_pattern_match — not functional validation`), Kyte-Doolittle sliding-window hydropathy profile reusing `protein/chemistry.py`, putative TM window heuristic (`heuristic_window_not_TMHMM`), low-complexity entropy scan, and N-terminal hydrophobic signal-region hint.
  - Added pure-Python `structure/contacts.py`: heavy-atom Euclidean contact inspector (`numpy` vectorized with pure-Python fallback, cutoff `1.5–8.0 Å`, default `4.5 Å`), returning contacting residues, closest atom pairs, distance stats, and honest `geometric_contact_estimate` provenance tag.
  - Added FastAPI routes (top-level imports, registered ahead of `/`): `GET /api/v1/dna/motifs/presets` (`max-age=3600` + `lru_cache`), `POST /api/v1/dna/motifs/scan`, `GET /api/v1/protein/motifs/presets` (`max-age=3600` + `lru_cache`), `POST /api/v1/protein/motifs/scan`, and `POST /api/v1/structure/contacts`.
  - Updated frontend (`sw.js` -> `sutra-app-shell-v31`): Motif Lab sub-tab with preset chips, inline-SVG track, and Annotation Track handoff; Protein Explorer Motifs & Hydropathy inline-SVG panel synced to Structure 3D; Structure 3D Binding Contacts panel preserving active 3Dmol.js representation; Home Dashboard drag-and-drop PDB/mmCIF/SDF zone and quick custom PDB-vs-PDB compare trigger.
  - Added `tests/test_motifs_contacts.py` and updated `tests/test_perf_stability.py` version assertion to semver `>= (1, 0, 1)`.
  - Bumped `SUTRA_VERSION` to `1.1.0` and Service Worker to `sutra-app-shell-v31` (`510 passed, 1 warning`).

## [1.0.1] — 2026-12-22 (M-PERF-STABILITY-V101)

### Fixed & Improved
- **M-PERF-STABILITY-V101**:
  - Fixed cold-start concurrency `_DeadlockError` (`_ModuleLock('databases.store')` and `_ModuleLock('databases.providers')`) by hoisting all 114 function-local imports in `api/main.py` to module top-level (preserving module-attribute access for `databases.store.get_default_store` and `databases.cache.get_default_cache` monkeypatches) and registering `databases.providers` deterministically in `databases/__init__.py`. Cleaned function-local internal imports from `databases/clients.py`, `databases/registry.py`, and `databases/universal_search.py`.
  - Added FastAPI `GZipMiddleware(minimum_size=500)` (79.8% smaller `app.js`, 81.3% smaller `index.html`, 95.6% smaller `/api/v1/codons`, 96.4% smaller 5 kb `/api/v1/dna/replicate` over the wire).
  - Added pure-ASGI `_PerfAndCacheHeadersMiddleware` emitting numeric `X-Process-Time-Ms` and `Cache-Control` headers (`public, max-age=3600` on immutable reference catalogs, `no-cache` on `/sw.js`, `no-store` on `/api/v1/history`, `/api/v1/library`, `/api/v1/projects`, `/api/v1/jobs`, `/api/v1/db/cache/stats`), plus `functools.lru_cache` pre-serialized UTF-8 JSON responses for immutable catalogs.
  - Enabled SQLite `PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA busy_timeout=5000;`, and lookup/sort indexes across `databases/store.py`, `databases/cache.py`, `core/jobs.py`, and `core/projects.py`.
  - Eliminated eager startup API bursts in `frontend/app.js` by lazy-loading Codons, Biology, and Pathways catalogs only when their tabs open; added `fetchJsonCached(url)` (session cache + in-flight GET deduplication), client-side memoization for `/api/v1/structure/explain` and `/api/v1/structure/process/{key}`, 200ms debounced search with `AbortController` cancellation, and non-blocking inline loading spinners (`.sutra-inline-spinner`).
  - Added `tests/test_perf_stability.py` (fresh-subprocess 12-worker concurrency test, zero function-local imports guard, gzip/cache/timing headers, SQLite WAL checks, SW/JS sanity checks).
  - Bumped `SUTRA_VERSION` to `1.0.1` and Service Worker to `sutra-app-shell-v30` (`504 passed, 1 warning`).

## [1.0.0] — 2026-12-22 (M-RELEASE-HARDENING)

### Added & Changed
- **M-RELEASE-HARDENING**:
  - Added static integrity, architecture, service-worker, and privacy/secret audit script `scripts/audit_sutra.py` covering all 15 pure-Python engine packages (`assistant` added to `tests/test_architecture.py`), frontend IDs, `aria-controls`, `getElementById`, `escHtml`, `sw.js` precache, route order, and tracked-file privacy scan.
  - Fixed a real bug caught by v1.0.0 hardening tests: `assistant/engine.py` called `generate_biological_story(focus=...)` instead of `entity_query=...`.
  - Added `tests/test_v1_e2e_hardening.py` covering v0.15/v0.16/v0.17 edge cases and a full end-to-end journey (`FASTQ QC -> Restriction/Primers -> Damage -> Phylogeny -> Project Archive -> Report Center -> Grounded Assistant`).
  - Added `Dockerfile` (non-root user, `/api/v1/health` healthcheck), `docker-compose.yml`, `.dockerignore`, and executable `scripts/start_sutra.sh` (port-check safe launcher).
  - Updated `.github/workflows/ci.yml` to run `python scripts/audit_sutra.py`.
  - Rewrote `README.md` accurately for SŪTRA v1.0.0 (architecture, CLI, 15 modules, import/export matrix, optional dependencies, honest limitations).
  - Bumped `SUTRA_VERSION` to `1.0.0` and Service Worker to `sutra-app-shell-v29` (`498 passed, 1 warning`).

## [0.22.0] — 2026-12-22 (M-ASSISTANT-R-CLI-SCALE)

### Added & Changed
- **M-ASSISTANT-R-CLI-SCALE**:
  - Added pure-Python `assistant/` package (`engine.py`, `provider.py`, `__init__.py`): 100% deterministic, zero-network retrieval-grounded biology assistant citing sources & provenance tags across active session state, codons, damage/repair pathways, organisms/cells, restriction enzymes, pathways, and knowledge graph; explicitly refuses ungrounded queries. Pluggable BYO-LLM provider interface is disabled by default (`mode: "local_grounded_retrieval"`).
  - Added pure-Python `core/r_bridge.py`: detects `Rscript` and tracked R/Bioconductor packages honestly (`ggplot2`, `dplyr`, `readr`, `Biostrings`, `ShortRead`, `DESeq2`) and generates downloadable `.R` templates (`sequence_stats`, `fastq_qc`, `mutation_damage`, `conservation`).
  - Added pure-Python `core/cli.py` and updated `main.py`: preserved `--input`/`--output` backward compatibility, added subcommands `analyze`, `validate`, `stats`, `translate`, `orf`, `compare`, `fastq-qc`, `restriction`, `report`, `benchmark`, `serve` (via `subprocess` — zero `uvicorn` import in `core/`), piped stdin (`-`), directory batch, `.gz`, `--json`, and documented exit codes (`0/1/2/3/4`).
  - Added pure-Python `core/benchmark.py`: bounded wall-clock & `tracemalloc` peak Python memory benchmark engine with hardware/Python caveats.
  - Added FastAPI routes `POST /api/v1/assistant/ask`, `GET /api/v1/r/status`, `POST /api/v1/r/script`, and `POST /api/v1/system/benchmark`.
  - Added **Ask SŪTRA** (`LOCAL RETRIEVAL — NO LLM`) and **Benchmark & R** sub-tabs inside `Reports & Workflows` with Clear controls.
  - Bumped `SUTRA_VERSION` to `0.22.0` and Service Worker to `sutra-app-shell-v28` (493 tests passing).

## [0.21.0] — 2026-12-22 (M-UNIFIED-UX-SYNC)

### Added & Changed
- **M-UNIFIED-UX-SYNC**:
  - Added pure-Python SQLite-backed `core/projects.py` (`ProjectStore`, reusing `SUTRA_DB_CACHE_PATH`) with CRUD, notes/tags/snapshots/workflow runs, lossless `.sutra.zip` and `.tar.gz` export (`input/`, `results/`, `reports/`, `metadata/`, `workflow/`, `README.txt`, SHA-256 `manifest.json`), and safe archive import/restore (Zip-Slip/Tar-Slip/bomb guards).
  - Added FastAPI routes `GET/POST /api/v1/projects`, `GET/PATCH/DELETE /api/v1/projects/{project_id}`, `GET /api/v1/projects/{project_id}/export`, and `POST /api/v1/projects/import`.
  - Added **Home Dashboard** (`#viewHome`) with 8 quick-action cards, SŪTRA branding spotlight, and recent Projects/History feeds.
  - Added **Projects Manager** view (`#viewProjects`) with snapshot attach, export (`.sutra.zip`/`.tar.gz`), and archive import.
  - Added **Slide-Over Universal Inspector Drawer** (`#sutraInspectorDrawer`) and **`Ctrl+K` / `Cmd+K` Global Quick Jump Palette** (`#sutraCmdPalette`).
  - Added **Bidirectional `Sequence ↔ Structure` Residue Sync**: clicking a residue in Protein Explorer highlights/zooms in `3Dmol.js` preserving active representation style; clicking an atom in `3Dmol.js` highlights the residue strip and opens the Universal Inspector.
  - Added grouped category filter bar (`All`/`Explore`/`Analyze`/`Simulate`/`Data & Projects`/`Reports`) and responsive mobile rules (`720px` & `480px`).
  - Bumped `SUTRA_VERSION` to `0.21.0` and Service Worker to `sutra-app-shell-v27` (488 tests passing).

## [0.20.0] — 2026-12-22 (M-SEQ-LAB-PHYLO)

### Added & Changed
- **M-SEQ-LAB-PHYLO**:
  - Added pure-Python `dna/restriction.py` (24 Type II enzymes with IUPAC matching, methylation caveats, linear/circular topology including origin-spanning cuts, and log10 virtual agarose gel tagged `conceptual_gel_estimate`).
  - Added pure-Python `dna/primers.py` (length, GC%, 3' GC clamp, homopolymer flag, salt-adjusted Tm estimate vs. Wallace rule, heuristic hairpin/dimer checks, IUPAC both-strand binding scan, amplicon check, and lightweight sliding-window pair designer).
  - Added pure-Python `comparison/phylo.py` (UPGMA & Neighbor-Joining over `comparison.msa.compute_star_msa`, p-distance and Jukes–Cantor with `p >= 0.75` saturation guard, Newick export, tagged `lightweight_distance_tree`).
  - Upgraded `renderOrfTrack()` in `frontend/app.js` to a collision-aware greedy interval lane packer with dynamic track height.
  - Added FastAPI endpoints `GET /api/v1/dna/restriction/enzymes`, `POST /api/v1/dna/restriction/digest`, `POST /api/v1/dna/primers/analyze`, `POST /api/v1/dna/primers/design`, and `POST /api/v1/compare/phylo`.
  - Added **Restriction & Gel**, **Primer Lab**, and **Annotation Track** (zoomable linear/circular SVG overlaying ORFs, cuts, and GFF/BED annotations) inside Sequence Analysis, plus **Phylogenetic Tree** dendrogram & Newick download inside `Reports & Workflows -> Multi-Seq Conservation`.
  - Bumped `SUTRA_VERSION` to `0.20.0` and Service Worker to `sutra-app-shell-v26` (485 tests passing).

## [0.19.0] — 2026-12-22 (M-FORMATS-QC-PLUGINS)

### Added & Changed
- **M-FORMATS-QC-PLUGINS**:
  - Added pure-Python `core/plugins.py` (`FormatPlugin`, `AnalysisPlugin`, `PluginRegistry`) with priority-ordered discovery, format auto-detection, and safe error isolation.
  - Expanded `file_io/` with `fastq.py` (Phred+33/+64 detection, multi-line & corrupt validation, FastQC-style Read QC metrics), `genbank_embl.py`, `annotations.py` (GFF/GFF3/GTF 1-based & BED 0-based->1-based normalization), `vcf.py` (SNP/MNV/indel classification + Mutation Lab handoff), `sam.py` (plain-text SAM summary with honest BAM/CRAM note), `structured.py` (XXE-guarded XML rejecting `<!DOCTYPE`/`<!ENTITY`, safe YAML subset parser, gzip-bomb and Tar-Slip/symlink/device guarded `.gz`/`.tar.gz`), and `plugins_builtin.py` (`parse_auto`, `register_builtin_plugins`).
  - Expanded `reporting/center.py` with `fasta`, `genbank`, `gff3`, `xml`, `svg`, `tar_gz` (lossless archive with `input/`, `results/`, `figures/`, `reports/`, `metadata/`, `README.txt`, SHA-256 `manifest.json`), and honest `xlsx` (`OptionalDependencyError` -> HTTP 501 recommending CSV/TSV when `openpyxl` is absent).
  - Added FastAPI routes `GET /api/v1/plugins`, `POST /api/v1/qc/fastq`, and `POST /api/v1/io/parse` ahead of static mounts.
  - Added **Read QC & Formats** sub-tab inside `Reports & Workflows` with drag-and-drop auto-detection, FastQC-style inline-SVG QC dashboard, VCF -> Mutation Lab handoff, GFF/BED -> Annotation Track handoff, SAM summary, synthetic sample loaders, plugin registry viewer, and Clear control.
  - Fixed VCF -> Mutation Lab element IDs (`mutEditPosition`, `mutAltBases`, `mutRefBases`, `mutDeleteLength`) caught by `tests/test_v12_audit.py`.
  - Bumped `SUTRA_VERSION` to `0.19.0` and Service Worker to `sutra-app-shell-v25` (481 tests passing).

## [0.18.0] — 2026-12-21 (M-REPORTS-WORKFLOWS-SCALE)

### Added & Changed
- **M-REPORTS-WORKFLOWS-SCALE**:
  - Added pure-Python `reporting/center.py` emitting `txt`, `md`, `html` (escaped + inline SVG chart), `json`, `csv`/`tsv` (formula-injection safe), multi-page vector `pdf` (`matplotlib.backends.backend_pdf.PdfPages`), external `r_script` template (checks `Rscript` honestly), and `.sutra.zip` reproducible packages with SHA-256 `manifest.json` + safe `import_sutra_zip()` (Zip-Slip & size-bomb guards).
  - Added pure-Python `comparison/msa.py` (bounded 2–20 sequence lightweight star alignment, consensus, conservation scores, conserved regions; honestly labeled `"lightweight_star_alignment"`).
  - Added pure-Python `core/jobs.py` (thread-safe SQLite-backed job queue with checkpoints, cancellation, and real measured-rate ETA showing `"Calculating..."` before first step).
  - Added pure-Python `core/workflows.py` (declarative workflow runner with 3 presets: `insulin_full_thread`, `mutation_damage_audit`, `human_mouse_comparative`).
  - Added FastAPI endpoints `POST /api/v1/reports/generate`, `POST /api/v1/reports/import-zip`, `POST /api/v1/compare/msa`, `GET /api/v1/workflows/templates`, `POST /api/v1/workflows/run`, `POST /api/v1/jobs`, `GET /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`, and `POST /api/v1/jobs/{job_id}/cancel`.
  - Added **Reports & Workflows** tab (`Report Center` | `Workflow Builder` | `Jobs & ETA` | `Multi-Seq Conservation`) with Clear Tab button and inline MD/TXT preview.
  - Updated `README.md`, `docs/ROADMAP.md`, and `CHANGELOG.md`. Bumped `SUTRA_VERSION` to `0.18.0` and Service Worker to `sutra-app-shell-v24` (464 tests passing).

## [0.17.0] — 2026-12-21 (M-PATHWAYS-KG)

### Added & Changed
- **M-PATHWAYS-KG**: Added pure-Python `knowledge/` package (`pathways.py`, `graph.py`, `story.py`) with zero web-framework imports (added to `ENGINE_PACKAGES` in `tests/test_architecture.py`). Includes 4 curated educational pathways (`central_dogma`, `dna_damage_response`, `glycolysis`, `insulin_synthesis_signaling`) with reaction enzymes/substrates/products/cofactors/external reference hints, a typed Biological Knowledge Graph (`KnowledgeNode`, `KnowledgeEdge`) with integrity validation, BFS shortest-path Trace, neighborhood expansion, deterministic keyword search, dynamic session context ingestion, and grounded **Biological Story** generator with honest gap markers.
- Added API endpoints `GET /api/v1/knowledge/pathways`, `GET /api/v1/knowledge/pathways/{pathway_id}`, `POST /api/v1/knowledge/graph/query`, and `POST /api/v1/knowledge/story`.
- Added **Pathways & Graph** tab with 4 inner sub-tabs (`Pathway & Reactions`, `Knowledge Graph`, `Biological Story`, `Smart Search`), inline-SVG pathway flow & zoomable node-click knowledge graph viewer with shortest-path highlighting, and Clear Tab control.
- Bumped `SUTRA_VERSION` to `0.17.0` and Service Worker to `sutra-app-shell-v23` (445 tests passing).

## [0.16.0] — 2026-12-21 (M-CELL-ORGANISM)

### Added & Changed
- **M-CELL-ORGANISM**: Added pure-Python `biology/` package (`cells.py`, `organisms.py`) with curated educational datasets for prokaryotic, eukaryotic animal, and eukaryotic plant cells (organelle roles, processes, genetic code tables 1/2/11, disruption notes, linked modules) and 5 model organisms (*E. coli*, *S. cerevisiae*, *A. thaliana*, *M. musculus*, *H. sapiens*) with verified links to bundled `sample_data/` files or live accession IDs. Added `biology/` to `ENGINE_PACKAGES` in `tests/test_architecture.py`.
- Added API endpoints `GET /api/v1/biology/cells`, `GET /api/v1/biology/cells/{cell_type}`, `GET /api/v1/biology/organisms`, and `GET /api/v1/biology/organisms/{organism_id}`.
- Added **Cell & Organism** tab with interactive clickable inline-SVG cell maps, organelle inspector cards, genetic-code launch links, Clear/Reset button, and top **Biological Thread** navigation bar (`Organism -> Cell -> Organelle -> DNA/Gene -> RNA -> Damage/Repair -> Protein -> Structure 3D`).
- Bumped `SUTRA_VERSION` to `0.16.0` and Service Worker to `sutra-app-shell-v22` (441 tests passing).

## [0.15.0] — 2026-12-21 (M-DOGMASIM-NCRNA)

### Added & Changed
- **M-DOGMASIM-NCRNA**: Added pure-Python `dna/replication.py` (antiparallel strand synthesis, leading/lagging Okazaki chunks, 5-step fork timeline, deterministic mismatch injection with MMR handoff), `rna/splicing.py` (5' cap annotation, poly-A `AATAAA`/`ATTAAA` scan, canonical `GT..AG` heuristic motif scan, exon-skipping Isoform A vs B protein comparison, splice-site disruption warnings), and `rna/ncrna.py` (7-class ncRNA catalog, Watson-Crick + `G-U` wobble heuristic hairpin scan, tRNA anticodon-to-codon lookup across NCBI genetic codes).
- Added API endpoints `POST /api/v1/dna/replicate`, `POST /api/v1/rna/splice`, `GET /api/v1/rna/ncrna/catalog`, and `POST /api/v1/rna/ncrna/analyze`.
- Extended **Central Dogma / RNA** with 4 inner sub-tabs (`Transcription & Dogma`, `Replication Fork`, `Splicing & Isoforms`, `ncRNA Explorer`), SVG animations, synthetic starter buttons, Clear controls, and handoffs to Damage Lab (MMR), Compare, and Protein Explorer.
- Bumped `SUTRA_VERSION` to `0.15.0` and Service Worker to `sutra-app-shell-v21` (438 tests passing).

## [0.14.0] — 2026-12-21 (M-DAMAGE-REPAIR)

### Added & Changed
- **M-DAMAGE-REPAIR**: Added pure-Python `damage/` package (`models.py`, `repair.py`, `pipeline.py`) with zero web-framework imports (AST boundary enforced in `tests/test_architecture.py`). Models physical damage (UV pyrimidine dimers, ionizing break/deletion, SSB, DSB), chemical damage (alkylation O6-meG, oxidation 8-oxoG, deamination C→T/CpG/A→G, interstrand crosslink), and replication errors (mismatch, homopolymer slippage indel) with deterministic seeding and SHA-256 provenance.
- Added conceptual repair pathways (`BER`, `NER`, `MMR`, `HR`, `NHEJ`) with step-by-step timelines, fidelity outcomes (`restored`, `error_introduced`, `unresolved`), and end-to-end consequence chain reusing `mutation/` and `protein/`. All outputs tagged `evidence_type: "educational_simulation"`.
- Added FastAPI endpoints `GET /api/v1/damage/catalog`, `POST /api/v1/damage/simulate`, and `POST /api/v1/damage/repair`.
- Added **Damage & Repair** tab with lesion track, clickable repair pathway selector, offline inline-SVG step animation (`Play/Pause/Prev/Next/Reset`, `1×`/`2×`/`4×`, `prefers-reduced-motion`), before/after mRNA/protein diff cards, JSON export, Clear Tab, and handoffs to Mutation Lab, Protein Explorer, and Compare.
- Added `.gitignore` rule for `reports_afk/`. Relaxed `tests/test_v12_audit.py` version/SW assertions to semver `>= 0.12.0` / `>= v18`.
- Bumped `SUTRA_VERSION` to `0.14.0` and Service Worker to `sutra-app-shell-v20` (434 tests passing).

## [0.13.0] — 2026-12-21 (M-STRUCT-STYLE-FIX, M-STRUCT-MOTION-EXPORT, M-BIO-PROCESS-ANIM)

### Added & Changed
- **M-BIO-PROCESS-ANIM**: Added pure-Python `structure/process_models.py` (DNA/RNA bases, all 20 standard amino acids, disulfide S–S, metal ions, water, ligand fallback; all tagged `evidence_type: "conceptual_animation"` with explicit disclaimer distinguishing teaching animations from experimental trajectories/MD). Added `GET /api/v1/structure/process/{entity_key}` ahead of static mounts. Built offline inline-SVG **"How It Works"** animation player inside the Structure 3D Part Inspector with Play/Pause/Prev/Next/Reset, `1×`/`2×`/`4×` speed, clickable step dots, `prefers-reduced-motion` respect, and GIF export via `/api/v1/structure/export-gif`. Bumped `SUTRA_VERSION` to `0.13.0` and Service Worker to `sutra-app-shell-v19`.
- **M-STRUCT-MOTION-EXPORT**: Added pure-Python `structure/gif_export.py` (Pillow-powered, strict caps: max 36 frames, max 800×800 px, max 8 MB payload, HTTP 400/413/501 guards) and `POST /api/v1/structure/export-gif`. Added Structure 3D Motion toolbar (**Play / Pause Rotation**, **Focus Tour**, `1×`/`2×`/`4×` speed, static-coordinates badge), **Export Video (WebM)** (`canvas.captureStream()` + `MediaRecorder` w/ fallback notice), and **Export GIF**.
- **M-STRUCT-STYLE-FIX**: Fixed 3D click-selection shape override bug via `buildShapePreservingSpec()`; added **`Cylinder / Tube`** style (`cartoon: { tubes: true }` / `style: "trace"`), opt-in **`Override selection as sphere`** (unchecked by default), floating selection label + subtle VDW glow, and dedicated color-coded **Nucleotide Base Picker** (`All A`, `All T`, `All G`, `All C`, `All U`) with pairing/H-bond summary.

## [0.12.0] — 2026-12-21 (M-TEST-AUDIT-V12, M-CLEAR-ALL-TABS, M-UNIVERSAL-COMPARE, M-UX-LEARN-POLISH-V12)

### Added & Changed
- **M-UX-LEARN-POLISH-V12**: Added header **`Learning` / `Research` mode** toggle (persisted safely in `localStorage`), collapsible **"How was this calculated?"** method transparency cards (GC%/Wallace Tm, identity denominators, CA/P RMSD, no-fake-Tanimoto, MW/pI/hydropathy/extinction, evidence badges), Workflow Quick Strips on starter tabs, responsive narrow-screen nav wrapping, `SUTRA_VERSION` bump to `0.12.0`, Service Worker bump to `v18`, and updated docs (392 tests passing).
- **M-UNIVERSAL-COMPARE**: Added pure-Python `comparison/universal.py` (schema-v1 envelope with SHA-256 input hashes, assumptions, limitations, provenance) covering **DNA**, **RNA** (logged `T→U`), **Protein** (MW/pI/charge/GRAVY/aromaticity/Cys/class deltas & substitution highlights), **Small Molecule** (`SDF`/`MOL`/`MOL2`/`XYZ` & JSON metadata; explicitly reports Tanimoto not computed without RDKit), and **3D Structure** (`PDB`/`mmCIF` metadata/ligand/disulfide/gap diff, chain alignment, NumPy Kabsch rigid-body `CA`/`P` RMSD with reflection correction & <3-atom graceful note). Added `POST /api/v1/compare/universal` (JSON/multipart/Data Library IDs) and `GET /api/v1/compare/samples/{entity_type}` (leaving legacy `/api/v1/compare` and `/api/v1/align` untouched). Unified top nav `Compare` tab with entity pills, Library pickers, dual `3Dmol.js` canvases, and JSON export. Added `tests/test_universal_compare.py`.
- **M-CLEAR-ALL-TABS**: Added consistent Clear/Reset bars across all 10 tabs, non-destructive filter clears + confirmed destructive clears on History/Data Library/SQLite cache, `Delete Selected` (with confirm), and header `Reset Workspace` (clears in-memory session state without deleting SQLite Library/History).
- **M-TEST-AUDIT-V12**: Audited v0.11 features, ran `TestClient` smoke pass, fixed stale `rnaSeqInput` handoff ID in Structure 3D -> RNA (`rnaDnaInput`), escaped 3 `innerHTML` interpolations with `escHtml()`, fixed `structure/bio_explain.py` ligand-braces `.format()` edge case, and added `tests/test_v12_audit.py`.

## [0.11.0] — 2026-12-21 (M-UX-RESET-V11)

### Added & Changed
- **M-UX-RESET-V11 — Databases Tab Reset & Auto-Routing**: Removed the cluttered 12-card "Biological Database Hub" grid and category filter pills. Replaced with **strictly 4 equal-clarity boxes**: **NCBI**, **UniProt**, **RCSB PDB**, and **Universal Search** (with all extra backend providers quietly searchable via Universal Search). Every fetch saves automatically to History & Data Library and **auto-routes** directly into the right workspace tab (`Structure 3D`, `Protein Explorer`, `Sequence Analysis`, `Central Dogma / RNA`, or readable detail modal for metadata-only records). UniProt fetches stash curated features for automatic display in Structure 3D. Added dynamic fetch button labels, secondary `"Save only"` buttons on Universal Search rows, and top-right toast notifications with one-click cross-tab switch chips.
- **M-UX-RESET-V11 — Structure 3D Viewer-First + Click-to-Explain**: Added pure-Python `structure/bio_explain.py` covering all 20 standard amino acids, DNA/RNA nucleotides, common ions/cofactors (`ZN`, `MG`, `CA`, `FE`, `HEM`, `ATP`, etc.), water (`HOH`), unknown ligands, structure-derived disulfide/coordination/gap context, and UniProt curated feature merging, all using calibrated language and explicit disclaimer. Added `POST /api/v1/structure/explain` ahead of static mounts. Redesigned Structure 3D with a compact loader bar, direct live RCSB PDB example buttons (`4INS`, `1BNA`, `1EHZ`, `1TUP`), and a 2-column desktop layout (**3D Viewer** | **Interactive Part Inspector**) with non-destructive `"Remove This from 3D Preview"` and `"Undo / Reset to Original"`.
- **M-UX-RESET-V11 — History Destination Picker & Nav Polish**: Added a **Destination `<select>` dropdown** (`Sequence Analysis (DNA)`, `Central Dogma / RNA`, `Mutation Lab`, `Sequence Comparison`, `Protein Explorer`, `Structure 3D`, `Data Library (Details / Export)`) with smart auto-default, mismatch warnings, and **`Open ->`** button on every successful History row. Polished the top navigation bar (single-line horizontal layout on desktop, fixed stray button focus/hover tints, `.link-btn` styling). Bumped Service Worker to `v17` and `SUTRA_VERSION` to `0.11.0`. Added `tests/test_bio_explain.py` (374 tests passing).

## [0.10.0] — 2026-12-21 (M-UNIVERSAL-SEARCH, M-STRUCTURE-ALL, M-UNIVERSAL-IMPORT, M-UX-FRIENDLY-V10)

### Added
- **M-UX-FRIENDLY-V10**: Added the **4th Universal Search (All Websites)** box in the Databases tab alongside the intact provider cards (example chips, target dropdown, ranked cards with provenance badges, AlphaFold jump button, collapsible Provider Status Breakdown, and one-click recovery from 400 suggestions). Upgraded Data Library drag-and-drop zone with detailed Import Summary Banner and smart routing (`Open in 3D Viewer` for small molecules). Tucked advanced parameters (alignment scoring/gap penalties, protein window/pH/genetic code, DB facets/cache flags, structure disulfide inference) into clean `<details>` sections. Bumped Service Worker to `v16` and `SUTRA_VERSION` to `0.10.0`.
- **M-UNIVERSAL-IMPORT**: Added pure-Python `file_io/universal_import.py` supporting FASTA, FASTQ, GenBank, EMBL, GFF/GTF, BED, VCF, PDB, mmCIF, SDF, MOL, MOL2, XYZ, CSV, TSV, XML, optional XLSX (`openpyxl`), `.txt` content sniffing, website JSON auto-detection (UniProt, RCSB, AlphaFold, Reactome, PubChem, ChEBI, Rhea, SŪTRA export), and safe `.zip` bulk import with Zip Slip, symlink, 100-file, 10 MB/file, and 50 MB zip-bomb guards. Integrated into `POST /api/v1/library/import` returning detailed per-file import reports.
- **M-STRUCTURE-ALL**: Added `structure/small_molecule.py` (SDF/MOL V2000-V3000, MOL2, XYZ) and `structure/editor.py` (non-destructive water/ligand/chain editing, chain renaming, custom annotations tagged `locally_edited`, Å distance & angle math). Upgraded `structure/parser.py` for DNA/RNA/hybrid/ligand/solvent chain classification, nucleic backbone detection, modified nucleotide mapping, and per-atom inspection. Added `/api/v1/structure/{samples,edit,measure}` endpoints and upgraded the Structure 3D UI with base coloring, visibility toggles, clickable atom inspector, 2-click Å distance ruler, non-destructive editor, and sample chips.
- **M-UNIVERSAL-SEARCH**: Added pure-Python `databases/universal_search.py` (concurrent ID & free-text name search across 12 providers via `ThreadPoolExecutor(max_workers=8)`, strict anti-SSRF guard, score-ranked results preserving provenance tags, structured `provider_statuses`, hardened Rhea/ChEBI 2.0 degradation), `POST /api/v1/db/universal-search` with auto history logging, and smart cross-provider 400 suggestions on legacy endpoints.

## [0.9.0] — 2026-12-21 (M-STRUCTURE-UX, M-DATAHUB-PROVIDERS, M-HISTORY-LIBRARY, M-DATAHUB-UI)

### Added
- **M-DATAHUB-UI**: Upgraded **Databases** tab dynamically populated from `GET /api/v1/db/providers` with category filters, selectable **data facet checkboxes**, honest provenance badges (`EXPERIMENTAL`, `PREDICTED`, `CURATED`, `DATABASE RETRIEVED`), cache-hit status, force-refresh & auto-save toggles, and KEGG exclusion notice. Added **History** tab (searchable/filterable log with Re-open, Re-fetch bypass cache, Open in Library, Delete, Clear) and **Data Library** tab (multi-file drag-and-drop import, data-type filters, row checkboxes for **Bulk Export ZIP**, smart "Open in..." routing, and raw JSON/text preview modal). Bumped Service Worker to `v15` and `SUTRA_VERSION` to `0.9.0`.
- **M-HISTORY-LIBRARY**: Added SQLite-backed `databases/store.py` (`fetch_history` and `datasets` tables reusing `SUTRA_DB_CACHE_PATH`), auto-recording on all `/api/v1/db/*` lookups, `/api/v1/history*` and `/api/v1/library*` endpoints, bulk multi-file auto-classification import, SHA-256 checksums, 10 MB size guard (HTTP `413`), and ZIP bundle export with `MANIFEST.json`.
- **M-DATAHUB-PROVIDERS**: Added extensible `ProviderRegistry` (`databases/registry.py`, `databases/providers/`) with 12 enabled adapters (NCBI upgraded with `genbank`/`clinvar`, UniProt upgraded with `disulfides`/features, RCSB PDB tagged `experimental`, ENA, AlphaFold DB tagged `predicted`, Ensembl, Reactome, Rhea, ChEBI 2.0 w/ OLS4 REST fallback and no SOAP, PubChem, InterPro, Europe PMC), `GET /api/v1/db/providers`, and `POST /api/v1/db/fetch`. KEGG explicitly documented as academic-only and NOT enabled by default.
- **M-STRUCTURE-UX**: Added peptide backbone completeness detection (`has_full_backbone`, `render_hint`) in `structure/parser.py`, auto-switching 3Dmol.js to `Stick`/`Sphere` with inline notice for skeleton/CA-only fixtures, pinned `3Dmol.js` CDN to `2.5.5` with offline fallback, and added **Download Raw PDB/mmCIF** and **Save 3D Snapshot (PNG)** buttons.

## [0.8.0] — 2026-12-21 (M-AUDIT-HARDENING, M-STRUCTURE-3D, M-DATABASES, M-BIOLOGY-DEPTH, M-QUALITY-V08)

### Added
- **M-QUALITY-V08**: AST architecture-boundary tests (`tests/test_architecture.py`), full multi-module insulin e2e smoke test (`tests/test_smoke_e2e.py`), GitHub Actions CI workflow (`.github/workflows/ci.yml`), `SUTRA_VERSION` bump to `0.8.0`, and full README/CHANGELOG/ROADMAP overhaul (305 tests passing).
- **M-BIOLOGY-DEPTH** (`4a19c08`): `protein/genetic_codes.py` adding NCBI Translation Tables `1` (Standard), `2` (Vertebrate Mitochondrial), and `11` (Bacterial, Archaeal & Plant Plastid); `GET /api/v1/genetic-codes`; optional `genetic_code` parameter across RNA, Mutation Lab, and Protein auto-translate; unified `exportReproducibleJson` exports on Alignment & Protein Explorer; collapsible **Trace History & Provenance Inspector** drawer (SW v14).
- **M-DATABASES** (`a53796b`): Pure-Python `databases/` package (`cache.py` lazy SQLite TTL cache; `clients.py` `httpx` clients for NCBI E-utilities, UniProtKB REST, and RCSB PDB with regex accession whitelisting, timeouts, byte caps, and `"database_retrieved"` provenance wrapper), `/api/v1/db/*` routes, and **Databases** UI tab with one-click Trace handoffs (SW v13).
- **M-STRUCTURE-3D** (`5e24440`): Pure-Python `structure/` package (`parser.py` PDB/mmCIF parser with gap detection, HETATM/water separation, `SSBOND_record` vs `geometry_inferred` disulfides; `mapping.py` alignment-based residue mapper handling signal-peptide offsets), explicitly synthetic offline fixture `sample_data/sample_insulin_b_chain_mini.pdb`, `/api/v1/structure/*` routes, and **Structure 3D** tab with lazy `3Dmol.js` CDN + honest offline fallback (SW v12).

### Fixed & Hardened
- **M-AUDIT-HARDENING** (`6a98b4f`): Bounded streaming uploads (default 10 MB, HTTP `413`), upload filename sanitization (path traversal/null-byte/CRLF), strict UTF-8 and null-byte rejection in `file_io/fasta.py`, duplicate-empty-ID validation, `/api/v1/analyze/detail` validation guard against invalid/empty sequences, finite-number checks in `comparison/alignment.py` and `protein/properties.py`, strict JSON dumps (`allow_nan=False`), configurable `SUTRA_CORS_ORIGINS`, pinned `httpx==0.28.1` in `requirements.txt`, hoisted `escHtml` and `safeParseJson` across `frontend/app.js` fixing unescaped `innerHTML` insertions and non-JSON HTTP error handling (SW v11).

## [0.6.0] — Protein Chemistry, Gapped Alignment & Active Trace (`41371f9`–`8943ac0`)
- **M-TRACE** (`8943ac0`): Active Trace breadcrumb bar and cross-module DNA -> RNA -> Mutation -> Protein handoffs (SW v10).
- **M-ALIGNMENT** (`e134496`): Needleman-Wunsch (global) and Smith-Waterman (local) gapped pairwise alignment via `Bio.Align.PairwiseAligner` + pure-Python Gotoh fallback, `/api/v1/align`, and wrapped alignment viewer (SW v9).
- **M-PROTEIN-CHEMISTRY** (`41371f9`): Pure-Python `protein/chemistry.py` and `protein/properties.py` (MW, EMBOSS pI/charge, GRAVY, hydropathy profile, aromaticity, Pace et al. extinction coefficient), `/api/v1/protein/analyze`, and Protein Explorer UI (SW v8).

## [0.5.0] — Mutation Lab (`2bd5e78`, merged `66b79bf`)
- **M-MUTATION-LAB**: Deterministic WT vs. MUT consequence engine (`mutation/`), `/api/v1/mutation/analyze`, and Mutation Lab UI (238 tests passing, SW v7).

## [0.4.0] — RNA & Central Dogma (`0a3b804`, merged `8627c06`)
- **M-RNA**: Independent `rna/` transcription/validation/composition/translation pipeline, `/api/v1/rna/transcribe`, and Central Dogma UI (216 tests passing, SW v6).

## [0.3.0] — Platform Foundation, Exports, Codon Explorer & Compare UI
- **M-FOUNDATION-UX** (`ca3d19f`): `core/dataset.py`, `core/workspace.py`, reproducible ZIP bundle export (`POST /api/v1/export/analysis/zip`), keyboard/ARIA accessibility, native FastAPI static serving (188 tests passing, SW v5).
- **M-EXPORT** (`c80f5c3`): Reproducible JSON/TXT/CSV result exports.
- **M-CODON-EXPLORER** (`b6d244f`): Standard genetic code 64-codon matrix and amino acid reference platform.
- **M-COMPARE-UI** (`1998545`, `4648168`, `350abc7`): Interactive two-file and multi-FASTA positional comparison UI and `/api/v1/compare`.

## [0.2.0] — FastAPI Backend v1, PWA & Interactive Dashboard
- **M-PWA** (`b027b47`): `manifest.json`, `icon.svg`, and app-shell-only `sw.js`.
- **M-API-V1** (`8eadfa6`): Versioned all API routes under `/api/v1/` (117 tests passing).
- Initial FastAPI backend (`c997e7a`, `3f5cafd`) and responsive v0.2 dashboard (`8deed74`).

## [0.1.0] — Phase 1 CLI DNA Analysis Toolkit (`627363c`–`23ca2e1`)
- Foundational `core/`, `file_io/`, `dna/`, `protein/`, `comparison/`, `visualization/`, and `reporting/` modules verified against real human (`NM_000207.3`) and mouse (`NM_008387.5`) insulin sequences (109 tests passing).
