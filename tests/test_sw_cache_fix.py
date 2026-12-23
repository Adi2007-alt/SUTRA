"""Regression tests for split-brain caching fix (M-SW-CACHEBUST-FIX)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.version import SUTRA_VERSION

ROOT = Path(__file__).resolve().parent.parent
SW_PATH = ROOT / "frontend" / "sw.js"
HTML_PATH = ROOT / "frontend" / "index.html"
CSS_PATH = ROOT / "frontend" / "styles.css"
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"

client = TestClient(app)


def test_sw_network_first_lifecycle_and_query_handling():
    sw = SW_PATH.read_text(encoding="utf-8")

    # Cache version bumped beyond v38
    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 39

    # Lifecycle hooks: skipWaiting, delete older sutra-app-shell-* caches, clients.claim
    assert "self.skipWaiting()" in sw
    assert "self.clients.claim()" in sw
    assert 'key.startsWith("sutra-app-shell-")' in sw
    assert "caches.delete(key)" in sw

    # Network-first fetch strategy (fetch before caches.match fallback), never caches /api/
    assert "url.pathname.startsWith(\"/api/\")" in sw
    assert "fetch(networkReq)" in sw
    assert "ignoreSearch: true" in sw
    assert "return cached || fetch(event.request)" not in sw

    # No blind reload loop
    assert "location.reload" not in sw
    assert "controllerchange" not in sw

    # Root and core app-shell assets explicitly covered
    assert '"/"' in sw
    for asset in ("/index.html", "/styles.css", "/ui_gfx.js", "/app.js", "/manifest.json", "/codon_data.json"):
        assert asset in sw, f"Missing app-shell asset in sw.js: {asset}"


def test_api_returns_no_cache_for_app_shell_and_preserves_api_headers():
    for path in ("/", "/index.html", "/styles.css", "/ui_gfx.js", "/app.js", "/sw.js"):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        assert resp.headers.get("cache-control") == "no-cache", (
            f"Expected Cache-Control: no-cache on {path}, got {resp.headers.get('cache-control')}"
        )

    # Immutable reference catalog remains public, max-age=3600
    codons = client.get("/api/v1/codons")
    assert codons.status_code == 200
    assert codons.headers.get("cache-control") == "public, max-age=3600"

    # Health and dynamic endpoints remain no-store
    for dyn in ("/api/v1/health", "/api/v1/history", "/api/v1/library"):
        resp = client.get(dyn)
        assert resp.status_code == 200
        assert "no-store" in resp.headers.get("cache-control", "")


def test_index_html_cache_busting_query_strings():
    html = HTML_PATH.read_text(encoding="utf-8")
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 7, 1)
    assert f'<link rel="stylesheet" href="/styles.css?v={SUTRA_VERSION}">' in html
    assert f'<script src="/app.js?v={SUTRA_VERSION}"></script>' in html
    assert f'<script src="/ui_gfx.js?v={SUTRA_VERSION}" defer></script>' in html


def test_failsafe_hidden_overlays_and_bounded_splash_svg():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")
    gfx = GFX_PATH.read_text(encoding="utf-8")

    # Top-level [hidden] rule present
    assert "[hidden] { display: none !important; }" in css

    # Presentation bar and Studio Look popover carry native HTML hidden attribute
    pres_m = re.search(r'<div[^>]*id="sutraPresentationBar"[^>]*>', html)
    assert pres_m and re.search(r"\bhidden\b", pres_m.group(0)), (
        "sutraPresentationBar missing native hidden attribute"
    )
    pop_m = re.search(r'<div[^>]*id="studioLookPopover"[^>]*>', html)
    assert pop_m and re.search(r"\bhidden\b", pop_m.group(0)), (
        "studioLookPopover missing native hidden attribute"
    )

    # #sutraSplash starts hidden and its inline SVG has explicit sizing bounds
    splash_m = re.search(r'<div[^>]*id="sutraSplash"[^>]*>', html)
    assert splash_m and re.search(r"\bhidden\b", splash_m.group(0)), (
        "sutraSplash missing native hidden attribute"
    )
    svg_m = re.search(r'<svg[^>]*class="sutra-splash-svg"[^>]*>', html)
    assert svg_m, "Missing .sutra-splash-svg"
    svg_tag = svg_m.group(0)
    assert "max-width:" in svg_tag or 'width="' in svg_tag
    assert "height:" in svg_tag or 'height="' in svg_tag

    # JS keeps hidden synced cleanly
    assert "splash.hidden = true" in gfx
    assert "pop.hidden = !open" in gfx
    assert "bar.hidden = !on" in gfx

    # CSS positioning rules intact
    assert ".sutra-splash {" in css and "position: fixed;" in css
    assert ".sutra-presentation-bar {" in css and "body.sutra-presentation-mode .sutra-presentation-bar {" in css
    assert ".studio-look-popover {" in css
