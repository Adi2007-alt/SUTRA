"""WCAG 2.1 contrast & typography tests for SŪTRA v1.7.0 (M-TYPOGRAPHY-CONTRAST-MODERN-V170)."""

from __future__ import annotations

import re
from pathlib import Path

from core.version import SUTRA_VERSION

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = ROOT / "frontend" / "styles.css"
HTML_PATH = ROOT / "frontend" / "index.html"
JS_PATH = ROOT / "frontend" / "app.js"
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"
SW_PATH = ROOT / "frontend" / "sw.js"

REQUIRED_TEXT_TOKENS = (
    "--text-primary",
    "--text-secondary",
    "--text-muted",
    "--text-heading",
    "--text-eyebrow",
    "--text-link",
    "--text-accent-indigo",
    "--text-accent-teal",
    "--text-accent-emerald",
    "--text-accent-amber",
    "--text-accent-rose",
    "--text-accent-sky",
    "--text-code",
)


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


def _extract_v170_tokens(css: str) -> tuple[dict[str, str], dict[str, str]]:
    v170 = css[css.index("v1.7.0 (M-TYPOGRAPHY-CONTRAST-MODERN-V170)") :]
    light_vars = _parse_block_vars(v170, ":root,")
    dark_vars = _parse_block_vars(v170, 'html[data-theme="dark"]')
    return light_vars, dark_vars


def test_v170_version_and_sw_cache_bumped():
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 7, 0)
    sw = SW_PATH.read_text(encoding="utf-8")
    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 38


def test_v170_wcag_contrast_light_and_dark_themes():
    css = CSS_PATH.read_text(encoding="utf-8")
    light_vars, dark_vars = _extract_v170_tokens(css)

    themes = (
        ("light", light_vars, ("#f4f7fb", "#ffffff")),
        ("dark", dark_vars, ("#060a14", "#0d1424")),
    )
    for theme_name, tvars, (canvas_bg, card_bg) in themes:
        for tok in REQUIRED_TEXT_TOKENS:
            assert tok in tvars, f"Missing {tok} in {theme_name} theme"
            fg = tvars[tok].strip()
            assert re.fullmatch(r"#[0-9a-fA-F]{6}", fg), f"Expected 6-digit hex for {tok}: {fg}"

        # Primary body ink >= 7.0:1 (AAA) on both canvas and card
        for surface_name, bg in (("canvas", canvas_bg), ("card", card_bg)):
            assert _contrast_ratio(tvars["--text-primary"], bg) >= 7.0, (
                f"{theme_name} --text-primary vs {surface_name} below 7.0:1"
            )
            assert _contrast_ratio(tvars["--text-secondary"], bg) >= 4.5, (
                f"{theme_name} --text-secondary vs {surface_name} below 4.5:1"
            )
            assert _contrast_ratio(tvars["--text-muted"], bg) >= 4.5, (
                f"{theme_name} --text-muted vs {surface_name} below 4.5:1"
            )

        # Multi-color semantic roles >= 4.5:1 vs card surface
        for tok in (
            "--text-link",
            "--text-accent-teal",
            "--text-accent-indigo",
            "--text-accent-emerald",
            "--text-accent-amber",
            "--text-accent-rose",
            "--text-accent-sky",
        ):
            ratio = _contrast_ratio(tvars[tok], card_bg)
            assert ratio >= 4.5, f"{theme_name} {tok} ({tvars[tok]}) vs card ({card_bg}) = {ratio:.2f} < 4.5"

        # Code chip fg vs chip bg >= 4.5:1
        assert _contrast_ratio(tvars["--text-code"], tvars["--text-code-bg"]) >= 4.5

        # Primary button white text >= 4.5:1
        assert _contrast_ratio(tvars["--btn-primary-text"], tvars["--btn-primary-start"]) >= 4.5

        # Distinct semantic text color hexes (not all mapped to one grey!)
        distinct_accents = {
            tvars[tok].lower()
            for tok in (
                "--text-accent-indigo",
                "--text-accent-teal",
                "--text-accent-emerald",
                "--text-accent-amber",
                "--text-accent-rose",
                "--text-accent-sky",
            )
        }
        assert len(distinct_accents) == 6, f"{theme_name} accent text colors should be distinct: {distinct_accents}"


def test_v170_type_scale_floors_and_no_tiny_active_ui_fonts():
    css = CSS_PATH.read_text(encoding="utf-8")
    light_vars, _ = _extract_v170_tokens(css)

    fs_base = float(re.search(r"([0-9.]+)px", light_vars["--fs-base"]).group(1))
    fs_sm = float(re.search(r"([0-9.]+)px", light_vars["--fs-sm"]).group(1))
    fs_xs = float(re.search(r"([0-9.]+)px", light_vars["--fs-xs"]).group(1))
    assert fs_base >= 15.0
    assert fs_sm >= 13.0
    assert fs_xs >= 12.0

    # Zero sub-11.5px font-size declarations in CSS, HTML, UI GFX, or JS
    for path in (CSS_PATH, HTML_PATH, GFX_PATH, JS_PATH):
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"font-size\s*:\s*([0-9.]+)\s*px", text, re.I):
            val = float(m.group(1))
            assert val >= 11.5, f"Sub-11.5px font-size ({val}px) found in {path.name}"


def test_v170_offline_fonts_and_css_brace_balance():
    css = CSS_PATH.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}"), "Unbalanced braces in styles.css"
    assert not re.search(r"https?://", css), "External URL found in styles.css"
    for font_tok in ("--font-sans:", "--font-display:", "--font-mono:", "tabular-nums"):
        assert font_tok in css
    assert "opacity: 1 !important" in css
