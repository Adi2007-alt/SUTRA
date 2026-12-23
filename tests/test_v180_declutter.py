"""Regression and IA checks for SŪTRA v1.8.0 (M-DECLUTTER-IA-LAYOUT-V180)."""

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
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"
JS_PATH = ROOT / "frontend" / "app.js"
SW_PATH = ROOT / "frontend" / "sw.js"

client = TestClient(app)


def test_v180_version_sw_v41_and_cache_busting():
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 8, 0)
    sw = SW_PATH.read_text(encoding="utf-8")
    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 41
    assert "ignoreSearch: true" in sw
    assert 'url.pathname.startsWith("/api/")' in sw
    assert "self.skipWaiting()" in sw
    assert "self.clients.claim()" in sw
    assert "location.reload" not in sw

    html = HTML_PATH.read_text(encoding="utf-8")
    assert f'<link rel="stylesheet" href="/styles.css?v={SUTRA_VERSION}">' in html
    assert f'<script src="/app.js?v={SUTRA_VERSION}"></script>' in html
    assert f'<script src="/ui_gfx.js?v={SUTRA_VERSION}" defer></script>' in html

    for path in ("/", "/index.html", "/styles.css", "/ui_gfx.js", "/app.js", "/sw.js"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert resp.headers.get("cache-control") == "no-cache"


def test_v180_tabbed_home_showcase_defaults():
    html = HTML_PATH.read_text(encoding="utf-8")
    assert 'id="sutraHomeShowcaseTabs"' in html

    # 4 segmented tabs
    tab_keys = re.findall(r'data-showcase-tab="([^"]+)"', html)
    assert tab_keys == ["specimens", "dogma", "scale", "tour"]

    # Default panel visible, other 3 panels carry native HTML hidden attribute
    p_spec = re.search(r'<div[^>]*id="showcasePanelSpecimens"[^>]*>', html)
    assert p_spec and not re.search(r"\bhidden\b", p_spec.group(0))
    for pid in ("showcasePanelDogma", "showcasePanelScale", "showcasePanelTour"):
        tag = re.search(rf'<div[^>]*id="{pid}"[^>]*>', html)
        assert tag and re.search(r"\bhidden\b", tag.group(0)), f"{pid} must carry hidden initially"

    # Smart Start & 4-zone structure present
    home_start = html.index('id="viewHome"')
    hero_end = html.index("</section>", home_start)
    assert 'id="homeSmartStartInput"' in html[home_start:hero_end]
    assert 'id="homeUtilityRow"' in html
    assert 'id="homeKpiFetchesVal"' in html
    assert 'id="heroHudToggleBtn"' in html

    gfx = GFX_PATH.read_text(encoding="utf-8")
    assert "function initHomeShowcaseTabs" in gfx
    assert "sutra_home_showcase_tab" in gfx


def test_v180_topbar_tools_menu_sidebar_footer_and_thread_bar():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")

    # Consolidated Top Bar Tools menu starts natively hidden
    menu_btn = re.search(r'<button[^>]*id="topbarToolsMenuBtn"[^>]*>', html)
    assert menu_btn
    menu_tag = re.search(r'<div[^>]*id="topbarToolsMenu"[^>]*>', html)
    assert menu_tag and re.search(r"\bhidden\b", menu_tag.group(0)), (
        "topbarToolsMenu must carry native hidden initially"
    )
    menu_start = html.index('id="topbarToolsMenu"')
    menu_end = html.index("</header>", menu_start)
    menu_html = html[menu_start:menu_end]
    for sec_id in (
        "studioLookBtn",
        "studioLookPopover",
        "presentationModeBtn",
        "topbarContextPill",
        "openInspectorBtn",
        "shortcutsModalBtn",
        "resetWorkspaceBtn",
    ):
        assert f'id="{sec_id}"' in menu_html, f"{sec_id} missing from consolidated Tools menu"

    # Quiet sidebar footer About trigger & hidden popover
    assert 'id="sidebarAboutBtn"' in html
    about_tag = re.search(r'<div[^>]*id="sidebarAboutPopover"[^>]*>', html)
    assert about_tag and re.search(r"\bhidden\b", about_tag.group(0))
    assert "16" in html and "113" in html and "MIT" in html

    # Biological thread bar hidden on #home via CSS rule
    assert 'id="biologicalThreadBar"' in html
    assert re.search(
        r'body\[data-active-view="home"\]\s+#biologicalThreadBar\s*\{\s*display:\s*none\s*!important;',
        css,
    )


def test_v180_collapsed_method_drawers_and_honesty_badges():
    html = HTML_PATH.read_text(encoding="utf-8")
    drawers = re.findall(r'<details[^>]*class="[^"]*sutra-method-drawer[^"]*"[^>]*>', html)
    assert len(drawers) >= 5, f"Expected >=5 collapsed method drawers, found {len(drawers)}"
    for tag in drawers:
        assert not re.search(r"\bopen\b", tag), f"Method drawer should start collapsed: {tag}"

    # Scientific honesty pills preserved inside summaries
    for label in ("Positional Only", "Alignment Metric", "Conceptual", "Simulation", "Exploratory"):
        assert label in html, f"Missing scientific honesty badge: {label}"

    # Structure 3D contacts panel starts collapsed
    contacts_tag = re.search(r'<details[^>]*id="structContactsPanel"[^>]*>', html)
    assert contacts_tag and not re.search(r"\bopen\b", contacts_tag.group(0))


def test_v180_integrity_invariants():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    js = JS_PATH.read_text(encoding="utf-8")

    ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in Counter(ids).items() if v > 1}
    assert not dups, f"Duplicate HTML IDs: {dups}"

    db_start = html.index('id="viewDatabases"')
    db_end = html.index('id="viewHistory"')
    db_boxes = re.findall(
        r'<section[^>]*class="[^"]*db-box[^"]*"[^>]*id="([^"]+)"',
        html[db_start:db_end],
    )
    assert db_boxes == ["dbBoxNcbi", "dbBoxUniprot", "dbBoxRcsb", "universalSearchBox"]

    assert css.count("{") == css.count("}"), "Unbalanced braces in styles.css"
    assert "canvas { background: transparent; }" in css
    assert "rnaSeqInput" not in js
