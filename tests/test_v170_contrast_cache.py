"""WCAG 2.1 Hero/body contrast, layout, and SW cache reliability tests (M-HERO-CONTRAST-TYPE-FIX-V170)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.version import SUTRA_VERSION

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = ROOT / "frontend" / "styles.css"
HTML_PATH = ROOT / "frontend" / "index.html"
JS_PATH = ROOT / "frontend" / "app.js"
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"
SW_PATH = ROOT / "frontend" / "sw.js"

client = TestClient(app)


def _srgb_to_linear(channel: int) -> float:
    c = channel / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance(hex_color: str) -> float:
    hx = hex_color.strip().lstrip("#")
    if len(hx) == 3:
        hx = "".join(ch * 2 for ch in hx)
    r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    return (
        0.2126 * _srgb_to_linear(r)
        + 0.7152 * _srgb_to_linear(g)
        + 0.0722 * _srgb_to_linear(b)
    )


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = sorted((_relative_luminance(fg), _relative_luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _parse_block_vars(css: str, marker: str) -> dict[str, str]:
    idx = css.index(marker)
    brace_open = css.index("{", idx)
    depth = 0
    for pos in range(brace_open, len(css)):
        if css[pos] == "{":
            depth += 1
        elif css[pos] == "}":
            depth -= 1
            if depth == 0:
                body = css[brace_open + 1 : pos]
                return dict(re.findall(r"(--[a-zA-Z0-9-]+)\s*:\s*([^;]+);", body))
    raise AssertionError(f"Unclosed CSS block starting at {marker}")


def test_hero_canvas_transparent_and_no_white_canvas_bug():
    css = CSS_PATH.read_text(encoding="utf-8")
    assert not re.search(r"canvas\s*\{\s*background\s*:\s*white\b", css, re.I), (
        "Regression: global canvas { background: white; } covers the dark .studio-hero card!"
    )
    assert "canvas { background: transparent; }" in css
    assert re.search(r"#sutraHeroCanvas\s*\{[^}]*background:\s*transparent\s*!important", css, re.S)


def test_hero_and_body_wcag_contrast_both_themes():
    css = CSS_PATH.read_text(encoding="utf-8")
    hero_sec = css[css.index("M-HERO-CONTRAST-TYPE-FIX-V170") :]
    light_hero = _parse_block_vars(hero_sec, ":root,")
    dark_hero = _parse_block_vars(hero_sec, 'html[data-theme="dark"]')

    v170_sec = css[css.index("v1.7.0 (M-TYPOGRAPHY-CONTRAST-MODERN-V170)") :]
    light_type = _parse_block_vars(v170_sec, ":root,")
    dark_type = _parse_block_vars(v170_sec, 'html[data-theme="dark"]')

    # Type-scale floors
    fs_base = float(re.search(r"([0-9.]+)px", light_type["--fs-base"]).group(1))
    fs_sm = float(re.search(r"([0-9.]+)px", light_type["--fs-sm"]).group(1))
    fs_xs = float(re.search(r"([0-9.]+)px", light_type["--fs-xs"]).group(1))
    assert fs_base >= 15.0
    assert fs_sm >= 13.0
    assert fs_xs >= 12.0

    for theme, hvars, tvars in (
        ("light", light_hero, light_type),
        ("dark", dark_hero, dark_type),
    ):
        for bg_tok in ("--hero-bg-start", "--hero-bg-end"):
            bg = hvars[bg_tok].strip()
            assert _contrast_ratio(hvars["--hero-title"], bg) >= 7.0, (
                f"{theme} hero title vs {bg_tok} < 7.0"
            )
            assert _contrast_ratio(hvars["--hero-subtitle"], bg) >= 7.0, (
                f"{theme} hero subtitle vs {bg_tok} < 7.0"
            )
            assert _contrast_ratio(hvars["--hero-eyebrow"], bg) >= 4.5, (
                f"{theme} hero eyebrow vs {bg_tok} < 4.5"
            )

        assert _contrast_ratio(hvars["--hero-eyebrow"], hvars["--hero-eyebrow-bg"]) >= 4.5
        assert _contrast_ratio(hvars["--hero-chip-text"], hvars["--hero-chip-bg"]) >= 4.5
        assert _contrast_ratio(hvars["--hero-btn-ghost-text"], hvars["--hero-btn-ghost-bg"]) >= 4.5
        assert _contrast_ratio(hvars["--hero-caption"], hvars["--hero-viewport-bg"]) >= 4.5
        assert _contrast_ratio(hvars["--hero-hud-text"], hvars["--hero-hud-bg"]) >= 4.5

        # Semantic accent roles on main card surface
        card_bg = "#ffffff" if theme == "light" else "#0d1424"
        for tok in (
            "--text-accent-teal",
            "--text-accent-indigo",
            "--text-accent-emerald",
            "--text-accent-amber",
            "--text-accent-rose",
            "--text-accent-sky",
        ):
            assert _contrast_ratio(tvars[tok], card_bg) >= 4.5, (
                f"{theme} {tok} vs card_bg < 4.5"
            )


def test_hero_eyebrow_sidebar_declutter_scrollbars_and_legacy_dark_surfaces():
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")

    eyebrow_m = re.search(r'class="studio-hero-eyebrow"[^>]*>([^<]+)<', html)
    assert eyebrow_m, "Missing .studio-hero-eyebrow"
    eyebrow = eyebrow_m.group(1)
    assert eyebrow.index("Biotech Studio") < eyebrow.index("A ZORO Project")
    assert SUTRA_VERSION in eyebrow

    # Filter pills stay in DOM, visually hidden via CSS
    assert 'class="nav-group-bar"' in html
    for grp in ("all", "explore", "analyze", "simulate", "data", "reports"):
        assert f'data-nav-group="{grp}"' in html
    assert re.search(r"\.sutra-sidebar\s+\.nav-group-bar\s*\{\s*display:\s*none\s*!important;", css)

    # Thin dark-aware scrollbars
    assert "scrollbar-width: thin;" in css
    assert "--scrollbar-thumb:" in css

    # Legacy light surfaces receive Dark-mode overrides
    for selector in (
        'html[data-theme="dark"] .struct-res-btn',
        'html[data-theme="dark"] .codon-box',
        'html[data-theme="dark"] .inspector-card',
        'html[data-theme="dark"] .genetic-code-grid-wrapper',
        'html[data-theme="dark"] .mode-pill-btn.active',
    ):
        assert selector in css, f"Missing dark override: {selector}"

    assert css.count("{") == css.count("}"), "Unbalanced braces in styles.css"


def test_sw_network_first_cache_headers_and_failsafe_overlays():
    sw = SW_PATH.read_text(encoding="utf-8")
    html = HTML_PATH.read_text(encoding="utf-8")
    css = CSS_PATH.read_text(encoding="utf-8")

    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 40
    assert 'url.pathname.startsWith("/api/")' in sw
    assert "ignoreSearch: true" in sw
    assert "self.skipWaiting()" in sw
    assert "self.clients.claim()" in sw
    assert "caches.delete(key)" in sw
    assert "location.reload" not in sw

    for path in ("/", "/index.html", "/styles.css", "/ui_gfx.js", "/app.js", "/sw.js"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert resp.headers.get("cache-control") == "no-cache"

    assert client.get("/api/v1/codons").headers.get("cache-control") == "public, max-age=3600"
    assert "no-store" in client.get("/api/v1/health").headers.get("cache-control", "")

    assert f'<link rel="stylesheet" href="/styles.css?v={SUTRA_VERSION}">' in html
    assert f'<script src="/app.js?v={SUTRA_VERSION}"></script>' in html
    assert f'<script src="/ui_gfx.js?v={SUTRA_VERSION}" defer></script>' in html
    assert "[hidden] { display: none !important; }" in css

    for overlay_id in ("sutraSplash", "sutraPresentationBar", "studioLookPopover"):
        tag = re.search(rf'<div[^>]*id="{overlay_id}"[^>]*>', html)
        assert tag and re.search(r"\bhidden\b", tag.group(0)), f"{overlay_id} missing native hidden"
    svg_tag = re.search(r'<svg[^>]*class="sutra-splash-svg"[^>]*>', html)
    assert svg_tag and "max-width:" in svg_tag.group(0)
