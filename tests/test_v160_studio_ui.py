"""Tests for SŪTRA v1.6.0 (M-STUDIO-UI-GFX-V160)."""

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
    assert SUTRA_VERSION == "1.6.0"
    assert GFX_PATH.is_file()

    sw = SW_PATH.read_text(encoding="utf-8")
    assert 'CACHE_NAME = "sutra-app-shell-v37"' in sw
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

    assert '<link rel="stylesheet" href="/styles.css">' in html
    assert '<script src="/ui_gfx.js" defer></script>' in html
    assert "<style>" not in html

    # No external http(s) URLs introduced in styles.css or ui_gfx.js
    assert not re.search(r"https?://", css), "External URL found in styles.css"
    assert not re.search(r"https?://", gfx), "External URL found in ui_gfx.js"


def test_v160_shell_hero_gfx_and_progressive_disclosure():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    # App shell, collapsible sidebar rail, mobile drawer & live health dot
    for elem_id in (
        "sutraSidebar",
        "sidebarCollapseBtn",
        "sidebarMobileToggleBtn",
        "sidebarBackdrop",
        "topbarActiveSection",
        "topbarHealthBadge",
        "topbarHealthDot",
        "sutraHeroCanvas",
        "sutraHeroHelixSvg",
        "homeSmartStartInput",
        "homeSmartStartBtn",
        "starterInsulinBtn",
        "starterTrnaBtn",
        "starterFastqBtn",
        "homeKpiStrip",
    ):
        assert f'id="{elem_id}"' in html, f"Missing v1.6.0 element: {elem_id}"

    # 8 Bento cards with inline-SVG mini-illustrations
    bento_icons = re.findall(r'class="bento-icon-wrap"', html)
    assert len(bento_icons) == 8

    # Progressive disclosure drawers wrapping secondary options
    adv_drawers = re.findall(r'<details class="sutra-advanced-drawer">', html)
    assert len(adv_drawers) >= 5

    # Design system tokens & skeleton loaders & reduced-motion guards
    assert "--studio-bg: #f5f7fb;" in css
    assert "--studio-bg: #090e1a;" in css
    assert ".sutra-skeleton" in css
    assert "@keyframes sutraFadeUp" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "prefers-reduced-motion: reduce" in gfx
    assert "visibilitychange" in gfx
    assert "function escHtml" in gfx
    assert "renderEmptyState" in gfx

    # CSS brace balance check
    assert css.count("{") == css.count("}")


def test_v160_regression_invariants_preserved():
    html = HTML_PATH.read_text(encoding="utf-8")
    js = JS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    # Unique DOM IDs
    ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in Counter(ids).items() if v > 1}
    assert not dups, f"Duplicate IDs found: {dups}"

    # Databases tab strictly 4 boxes
    db_start = html.index('id="viewDatabases"')
    db_end = html.index('id="viewHistory"')
    db_boxes = re.findall(
        r'<section[^>]*class="[^"]*db-box[^"]*"[^>]*id="([^"]+)"',
        html[db_start:db_end],
    )
    assert db_boxes == ["dbBoxNcbi", "dbBoxUniprot", "dbBoxRcsb", "universalSearchBox"]

    # rnaSeqInput remains absent
    assert "rnaSeqInput" not in js
    assert "rnaSeqInput" not in gfx

    # Unified keydown listener parameter in app.js remains named `ev`
    assert re.search(r'document\.addEventListener\("keydown",\s*\(ev\)\s*=>', js)
