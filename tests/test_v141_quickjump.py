"""Regression tests for SŪTRA v1.4.1 (M-QUICKJUMP-UX-V141)."""

from __future__ import annotations

import re
from pathlib import Path

from core.version import SUTRA_VERSION

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "frontend" / "index.html"
JS_PATH = ROOT / "frontend" / "app.js"
SW_PATH = ROOT / "frontend" / "sw.js"
METHODS_DOC = ROOT / "docs" / "SCIENTIFIC_METHODS.md"


def test_version_and_sw_bumped_to_v141_v35():
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 4, 1)
    sw = SW_PATH.read_text(encoding="utf-8")
    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 35


def test_quickjump_dom_elements_and_footer_hints():
    html = HTML_PATH.read_text(encoding="utf-8")
    for elem_id in (
        "openCmdPaletteBtn",
        "sutraCmdPalette",
        "cmdPaletteInput",
        "cmdPaletteSpinner",
        "closeCmdPaletteBtn",
        "cmdPaletteResults",
        "cmdPaletteHydrateNote",
        "cmdPaletteFooter",
        "cmdPaletteCount",
    ):
        assert f'id="{elem_id}"' in html, f"Missing Quick Jump DOM element: {elem_id}"

    assert "Quick Jump" in html
    assert "Ctrl+K" in html
    assert "Navigate" in html and "Enter Open" in html and "Esc Close" in html
    # Responsive mobile media query for narrow viewports (e.g. 390px)
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert f'href="/styles.css?v={SUTRA_VERSION}"' in html
    assert "@media (max-width: 520px)" in css
    assert "@media (max-height: 760px)" in css


def test_quickjump_grouped_empty_state_and_starter_actions():
    js = JS_PATH.read_text(encoding="utf-8")
    for section in (
        "Start Here / Quick Actions",
        "Continue / Recent",
        "Try Searching / Ask SŪTRA",
        "Indexed Reference Items",
    ):
        assert section in js, f"Missing empty-state section: {section}"

    for mod_group in ("Explore", "Analyze", "Simulate", "Data & Projects", "Reports"):
        assert f'group: "{mod_group}"' in js or f'"{mod_group}"' in js

    for starter in (
        "NM_000207.3",
        "Human vs Mouse Insulin Compare",
        "Simulate UV Damage & Repair",
        "Open 1EHZ tRNA in 3D",
        "Open 4INS Insulin in 3D",
        "Generate Sample Report Bundle",
        "Open Stats & Omics Demo",
    ):
        assert starter in js, f"Missing Quick Action: {starter}"

    for chip in (
        "DNA repair pathways",
        "charged to nonpolar mutation",
        "mitochondrial genetic code",
        "trace insulin",
        "glycolysis ATP",
    ):
        assert chip in js, f"Missing suggestion chip: {chip}"


def test_quickjump_lazy_hydration_fallbacks_keyboard_and_escaping():
    js = JS_PATH.read_text(encoding="utf-8")
    assert "async function hydrateCmdIndexOnce()" in js
    assert "Promise.allSettled(endpoints.map((ep) => fetchJsonCached(ep.url)))" in js
    for ep in (
        "/api/v1/biology/organisms",
        "/api/v1/biology/cells/animal",
        "/api/v1/knowledge/pathways",
        "/api/v1/dna/restriction/enzymes",
        "/api/v1/dna/motifs/presets",
        "/api/v1/structure/samples",
        "/api/v1/projects?limit=15",
        "/api/v1/library?limit=15",
        "/api/v1/history?limit=6",
    ):
        assert ep in js, f"Quick Jump missing lazy catalog endpoint: {ep}"

    # No dead-end blank box: explicit smart fallbacks
    assert 'Ask SŪTRA about "${q}"' in js
    assert 'Search Databases for "${q}"' in js
    assert 'Search Knowledge Graph for "${q}"' in js
    assert "No matching jump target." not in js

    # Keyboard support & single Escape/Ctrl+K listener
    assert 'e.key === "ArrowDown"' in js
    assert 'e.key === "ArrowUp"' in js
    assert "scrollIntoView" in js
    ctrl_k_handlers = re.findall(r'key\.toLowerCase\(\)\s*===\s*"k"', js)
    assert len(ctrl_k_handlers) == 1, f"Expected 1 unified Ctrl+K listener, found {len(ctrl_k_handlers)}"

    # escHtml used inside Quick Jump renderer
    start = js.index("function renderCmdItemRow")
    end = js.index("function closeCmdPalette")
    palette_slice = js[start:end]
    assert "escHtml(item.label)" in palette_slice
    assert "escHtml(item.subtitle)" in palette_slice
    assert "escHtml(chip)" in palette_slice
    assert "escHtml(title)" in palette_slice

    # Offline honesty helper and Trace links
    assert "function formatApiError(" in js
    assert "local server is unreachable" in js
    assert "window.__sutraTraceInGraph = traceInSutra;" in js
    assert "Trace in SŪTRA" in js


def test_scientific_methods_doc_exists_and_covers_core_formulas():
    assert METHODS_DOC.is_file()
    text = METHODS_DOC.read_text(encoding="utf-8")
    for topic in (
        "GC%",
        "Wallace",
        "salt-adjusted",
        "Gardiner-Garden",
        "Kyte-Doolittle",
        "UPGMA",
        "Neighbor-Joining",
        "Benjamini-Hochberg",
        "numpy.linalg.svd",
        "exploratory_statistics",
    ):
        assert topic.lower() in text.lower(), f"Missing topic in SCIENTIFIC_METHODS.md: {topic}"
