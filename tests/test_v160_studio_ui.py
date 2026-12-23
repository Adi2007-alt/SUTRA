"""Tests for SŪTRA v1.6.0 (M-STUDIO-UI-GFX-V160) Biotech Studio Pro UI & GFX."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.version import SUTRA_VERSION

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "frontend" / "index.html"
CSS_PATH = ROOT / "frontend" / "styles.css"
JS_PATH = ROOT / "frontend" / "app.js"
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"
SW_PATH = ROOT / "frontend" / "sw.js"

client = TestClient(app)


def test_v160_version_and_ui_gfx_precached_and_gzipped():
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 6, 0)
    assert GFX_PATH.is_file()

    sw = SW_PATH.read_text(encoding="utf-8")
    m_sw = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m_sw and int(m_sw.group(1)) >= 37
    assert "/ui_gfx.js" in sw
    assert "/styles.css" in sw

    resp = client.get("/ui_gfx.js", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") == "gzip"
    assert "window.SutraGFX" in resp.text


def test_v160_no_external_cdns_and_zero_inline_style_tags():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    assert f'<link rel="stylesheet" href="/styles.css?v={SUTRA_VERSION}">' in html
    assert f'<script src="/ui_gfx.js?v={SUTRA_VERSION}" defer></script>' in html
    assert "<style>" not in html

    assert not re.search(r"https?://", css), "External URL found in styles.css"
    assert not re.search(r"https?://", gfx), "External URL found in ui_gfx.js"


def test_v160_shell_hero_gfx_and_progressive_disclosure():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    for elem_id in (
        "sutraSplash",
        "sutraSplashSkipBtn",
        "sutraTopProgressBar",
        "sutraPresentationBar",
        "presentationModeBtn",
        "studioLookBtn",
        "studioLookPopover",
        "topbarContextPill",
        "topbarBarcodeSlot",
        "shortcutsModalBtn",
        "sutraShortcutsModal",
        "shortcutsModalCloseBtn",
        "sutraSidebar",
        "sidebarCollapseBtn",
        "sidebarMobileToggleBtn",
        "sidebarBackdrop",
        "topbarActiveSection",
        "topbarHealthBadge",
        "topbarHealthDot",
        "sutraHeroCanvas",
        "sutraHeroHelixSvg",
        "heroHelixPauseBtn",
        "heroHelixLabelsBtn",
        "heroHelixResetBtn",
        "featuredSpecimensDeck",
        "sutraScaleExplorer",
        "scaleViewport",
        "scaleRangeInput",
        "scaleStopsWrap",
        "scaleJumpBtn",
        "sutraLiveDogmaRibbon",
        "dogmaMiniInput",
        "dogmaRibbonOutput",
        "dogmaSyncHelixBtn",
        "hbondDetailNote",
        "sutraCodonWheelCard",
        "sutraCodonWheelMount",
        "codonWheelTableSelect",
        "homeSmartStartInput",
        "homeSmartStartBtn",
        "starterInsulinBtn",
        "starterTrnaBtn",
        "starterFastqBtn",
        "homeKpiStrip",
    ):
        assert f'id="{elem_id}"' in html, f"Missing v1.6.0 element: {elem_id}"

    # 5 Featured Bio-Specimen cards & 3 H-Bond schematic cards
    specimen_cards = re.findall(r'class="studio-specimen-card"', html)
    assert len(specimen_cards) == 5
    hbond_cards = re.findall(r'data-hbond-pair="', html)
    assert len(hbond_cards) == 3
    for mode in ("Double Helix", "Wave", "Lattice"):
        assert mode in html

    # 8 Bento cards with inline-SVG mini-illustrations
    bento_icons = re.findall(r'class="bento-icon-wrap"', html)
    assert len(bento_icons) == 8

    # Progressive disclosure drawers wrapping secondary options
    adv_drawers = re.findall(r'<details class="sutra-advanced-drawer">', html)
    assert len(adv_drawers) >= 5

    # Design system tokens: Porcelain Light, Obsidian Dark, 4 Accents, Density, Biological Colors
    assert "--studio-bg: #f4f7fb;" in css
    assert "--studio-bg: #060a14;" in css
    for accent in ("teal", "indigo", "emerald", "amber"):
        assert f'html[data-accent="{accent}"]' in css
    assert 'html[data-density="compact"]' in css
    for bio_tok in (
        "--nt-a:", "--nt-t:", "--nt-u:", "--nt-g:", "--nt-c:",
        "--aa-hydrophobic:", "--aa-polar:", "--aa-positive:", "--aa-negative:", "--aa-special:", "--aa-stop:",
        "--strand-fwd:", "--strand-rev:",
    ):
        assert bio_tok in css, f"Missing biological color token: {bio_tok}"

    assert "sutra-presentation-mode" in css and "sutra-presentation-mode" in gfx
    assert "@media print" in css
    assert ".sutra-skeleton" in css
    assert "@keyframes sutraFadeUp" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "prefers-reduced-motion: reduce" in gfx
    assert "sessionStorage" in gfx
    assert "visibilitychange" in gfx
    assert "function escHtml" in gfx
    assert "renderRadialGauge" in gfx
    assert "renderBaseBar" in gfx
    assert "renderDnaBarcode" in gfx
    assert "animateNumber" in gfx
    assert "setHeroSequence" in gfx
    assert "setHeroMode" in gfx
    assert "renderEmptyState" in gfx

    # All 10 custom SVG empty-state keys present
    for key in ("dna", "rna", "cell", "protein", "structure", "pathway", "chart", "search", "folder", "microscope"):
        assert f"    {key}: '<svg" in gfx, f"Missing SVG empty-state illustration: {key}"

    # Quick Jump extras registered
    for qj_label in (
        "Toggle Presentation Mode",
        "Open Scale of Life Explorer",
        "Open Live Dogma & H-Bond Lab",
        "Open Interactive Codon Wheel",
        "Open Live Dogma Playground",
        "Switch Accent Theme",
        "Toggle Compact/Comfortable Density",
        "Toggle Sidebar Rail",
        "Show Keyboard Shortcuts (?)",
    ):
        assert qj_label in gfx, f"Missing Quick Jump extra entry: {qj_label}"

    # CSS brace balance check
    assert css.count("{") == css.count("}")


def test_v160_regression_invariants_preserved():
    html = HTML_PATH.read_text(encoding="utf-8")
    js = JS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in Counter(ids).items() if v > 1}
    assert not dups, f"Duplicate IDs found: {dups}"

    db_start = html.index('id="viewDatabases"')
    db_end = html.index('id="viewHistory"')
    db_boxes = re.findall(
        r'<section[^>]*class="[^"]*db-box[^"]*"[^>]*id="([^"]+)"',
        html[db_start:db_end],
    )
    assert db_boxes == ["dbBoxNcbi", "dbBoxUniprot", "dbBoxRcsb", "universalSearchBox"]

    assert "rnaSeqInput" not in js
    assert "rnaSeqInput" not in gfx

    assert re.search(r'document\.addEventListener\("keydown",\s*\(ev\)\s*=>', js)
