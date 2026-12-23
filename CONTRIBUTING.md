# Contributing to SŪTRA

Thank you for contributing to **SŪTRA** (*A ZORO Project*). Please keep changes focused, scientifically honest, and compliant with the repository's 3-layer architecture.

## Development Checks

Run all three checks before opening a pull request:

```bash
./venv/bin/python -m pytest tests/ -v
node --check frontend/app.js
./venv/bin/python scripts/audit_sutra.py
```

## Architecture: The 3-Layer Rule

1. **Pure-Python Engine Layer (16 packages):** `core/`, `file_io/`, `dna/`, `rna/`, `mutation/`, `damage/`, `biology/`, `knowledge/`, `protein/`, `comparison/`, `structure/`, `databases/`, `visualization/`, `reporting/`, `assistant/`, `stats/`.
   - **Zero** imports of `fastapi`, `starlette`, or `uvicorn` inside engine packages.
   - All biological calculations, parsers, and data stores live here.
2. **Thin API Layer (`api/main.py`):**
   - Only request validation, error translation, middleware (`GZipMiddleware`, `Cache-Control`, `X-Process-Time-Ms`), and delegation to the engine.
   - Keep **all** imports at module top-level (no function-local imports) to prevent cold-start `_ModuleLock` deadlocks.
   - Register every `/api/v1/*` route **before** the root `/` static mount.
3. **Presentation Layer (`frontend/`):**
   - Vanilla HTML/CSS/JS PWA (`index.html`, `styles.css`, `app.js`, `sw.js`, `manifest.json`).
   - Escape all dynamic HTML interpolations with `escHtml()`.
   - When adding or renaming app-shell files, update `APP_SHELL_FILES` and bump `CACHE_NAME` in `frontend/sw.js`.

## Scientific Honesty Tags

Every computed, retrieved, or simulated output must carry an explicit provenance label matching its actual method — never present a heuristic or educational simulation as experimental or clinical truth:

- `computed` / `computed-by-SUTRA`
- `database_retrieved` / `experimental`
- `predicted` / `heuristic` / `heuristic_pattern_match`
- `curated_educational` / `educational_simulation` / `conceptual_animation`
- `locally_edited` / `geometric_contact_estimate`
- `conceptual_gel_estimate` / `lightweight_distance_tree`
- `exploratory_statistics`

## Pull Request Checklist

- [ ] New scientific logic includes a unit test with a known answer or real reference sequence (plus edge cases).
- [ ] New API routes are registered ahead of `/` and covered by `TestClient` tests.
- [ ] UI changes preserve accessibility (`aria-label`, keyboard navigation, focus restoration, skip link), Light/Dark contrast, and responsive layouts (`1280px`, `~720px`, `390px`).
- [ ] No dynamic HTML bypasses `escHtml()`.
- [ ] No generated/local files committed (`reports_afk/`, `*.sqlite*`, `*.db`, `*.log`, personal emails, secrets, or local home paths).
- [ ] `pytest tests/ -v`, `node --check frontend/app.js`, and `scripts/audit_sutra.py` all exit `0`.
