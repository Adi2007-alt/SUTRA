"""Regression tests for M-STRUCT-STYLE-FIX (shape-preserving 3D selection & base picker)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "frontend" / "index.html"
JS_PATH = ROOT / "frontend" / "app.js"


def test_style_selector_includes_cylinder_tube_and_surface():
    html = HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r'<select[^>]*id="structStyleSelect"[^>]*>(.*?)</select>', html, re.DOTALL)
    assert match, "structStyleSelect not found"
    opts = set(re.findall(r'value="([^"]+)"', match.group(1)))
    assert {"auto", "cartoon", "cylinder_tube", "ball_and_stick", "stick", "sphere"}.issubset(opts)
    assert 'id="structSurfaceChk"' in html


def test_override_sphere_checkbox_defaults_unchecked():
    html = HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r'<input[^>]*id="structOverrideSphereChk"[^>]*>', html)
    assert match, "structOverrideSphereChk missing"
    assert "checked" not in match.group(0).lower()


def test_nucleotide_base_picker_buttons_present():
    html = HTML_PATH.read_text(encoding="utf-8")
    assert 'id="structBasePicker"' in html
    assert 'id="structBaseFilterClearBtn"' in html
    for base in ("A", "T", "G", "C", "U"):
        assert f'data-base="{base}"' in html, f"Missing base filter button for {base}"


def test_selection_handler_has_no_forced_sphere_override():
    js = JS_PATH.read_text(encoding="utf-8")
    # Old buggy hardcoded highlight lines must stay gone.
    assert 'addStyle({ chain: highlightChain, resi: highlightResseq }, { stick: { color: "#facc15", radius: 0.3 }, sphere: { color: "#facc15", scale: 0.5 } })' not in js
    assert '{ stick: { color: b.type === "disulfide_bond" ? "#f97316" : "#38bdf8", radius: 0.28 }, sphere: { color: b.type === "disulfide_bond" ? "#f97316" : "#38bdf8", scale: 0.35 } }' not in js
    assert "function buildShapePreservingSpec(" in js
    assert "let currentStructStyle =" in js
    assert "let structActiveBaseFilter =" in js
    assert "function normalizeBaseLetter(" in js


def test_build_shape_preserving_spec_behavior_via_node():
    if not shutil.which("node"):
        pytest.skip("node not installed")
    js = JS_PATH.read_text(encoding="utf-8")
    fn_match = re.search(r"(function buildShapePreservingSpec\(.*?\n  \})", js, re.DOTALL)
    norm_match = re.search(r"(function normalizeBaseLetter\(.*?\n  \})", js, re.DOTALL)
    assert fn_match and norm_match
    probe = f"""
{norm_match.group(1)}
{fn_match.group(1)}
const out = {{
  cartoonHi: buildShapePreservingSpec("cartoon", {{ color: "#facc15" }}, {{ isHighlight: true }}),
  cylHi: buildShapePreservingSpec("cylinder_tube", {{ color: "#facc15" }}, {{ isHighlight: true }}),
  cylNaHi: buildShapePreservingSpec("cylinder_tube", {{ color: "#3b82f6" }}, {{ isNucleicAcid: true, isHighlight: true }}),
  stickHi: buildShapePreservingSpec("stick", {{ color: "#facc15" }}, {{ isHighlight: true }}),
  ballStickHi: buildShapePreservingSpec("ball_and_stick", {{ color: "#facc15" }}, {{ isHighlight: true }}),
  sphereHi: buildShapePreservingSpec("sphere", {{ color: "#facc15" }}, {{ isHighlight: true }}),
  optInSphere: buildShapePreservingSpec("cartoon", {{ color: "#facc15" }}, {{ isHighlight: true, overrideSphere: true }}),
  bases: ["DA", "DT", "DG", "DC", "A", "U", "G", "C", "PSU", "ALA"].map(normalizeBaseLetter),
}};
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(["node", "-e", probe], capture_output=True, text=True, check=True)
    res = json.loads(proc.stdout)
    assert "cartoon" in res["cartoonHi"] and "sphere" not in res["cartoonHi"]
    assert res["cylHi"]["cartoon"]["tubes"] is True and "sphere" not in res["cylHi"]
    assert res["cylNaHi"]["cartoon"]["style"] == "trace" and "sphere" not in res["cylNaHi"]
    assert "stick" in res["stickHi"] and "sphere" not in res["stickHi"]
    assert "stick" in res["ballStickHi"] and "sphere" in res["ballStickHi"]
    assert "sphere" in res["sphereHi"]
    assert "sphere" in res["optInSphere"] and "cartoon" not in res["optInSphere"]
    assert res["bases"] == ["A", "T", "G", "C", "A", "U", "G", "C", "U", None]
