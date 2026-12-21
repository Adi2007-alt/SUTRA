"""Regression and smoke tests from the v0.12 audit of v0.11 features."""

import re
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from structure.bio_explain import explain_structure_part

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "frontend" / "index.html"
JS_PATH = ROOT / "frontend" / "app.js"

client = TestClient(app)


def test_smoke_core_routes_and_static_assets():
    """Verify key v0.11 API endpoints and app shell static files respond 200."""
    get_routes = [
        "/api/v1/health",
        "/",
        "/app.js",
        "/manifest.json",
        "/sw.js",
        "/api/v1/structure/samples",
        "/api/v1/db/providers",
        "/api/v1/history",
        "/api/v1/library",
    ]
    for path in get_routes:
        resp = client.get(path)
        assert resp.status_code == 200, f"GET {path} returned {resp.status_code}"

    explain_resp = client.post(
        "/api/v1/structure/explain",
        json={"resname": "CYS", "chain": "A", "resseq": 6, "atom_name": "SG", "element": "S"},
    )
    assert explain_resp.status_code == 200
    data = explain_resp.json()
    assert data["category"] == "AMINO ACID"
    assert data["evidence_type"] in ("general_biochemistry", "structure_derived", "curated_annotation")


def test_databases_tab_has_strictly_four_boxes():
    """Confirm Databases view displays strictly 4 boxes: NCBI, UniProt, RCSB PDB, Universal Search."""
    html = HTML_PATH.read_text(encoding="utf-8")
    start = html.index('id="viewDatabases"')
    end = html.index('id="viewHistory"')
    db_section = html[start:end]
    box_ids = re.findall(r'<section[^>]*class="[^"]*db-box[^"]*"[^>]*id="([^"]+)"', db_section)
    assert box_ids == ["dbBoxNcbi", "dbBoxUniprot", "dbBoxRcsb", "universalSearchBox"]


def test_frontend_ids_unique_and_js_references_valid():
    """Ensure no duplicate HTML IDs and every static getElementById target exists."""
    html = HTML_PATH.read_text(encoding="utf-8")
    js = JS_PATH.read_text(encoding="utf-8")

    all_html_ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in Counter(all_html_ids).items() if v > 1}
    assert not dups, f"Duplicate HTML IDs found: {dups}"

    html_id_set = set(all_html_ids)
    js_tpl_ids = set(re.findall(r'\bid="([^"$]+)"', js))
    js_get_ids = sorted(set(re.findall(r'getElementById\("([^"]+)"\)', js)))
    missing = [elem_id for elem_id in js_get_ids if elem_id not in html_id_set and elem_id not in js_tpl_ids]
    assert not missing, f"JS getElementById references missing HTML elements: {missing}"


def test_struct_to_rna_handoff_targets_existing_rna_input():
    """Regression test: Structure 3D -> RNA handoff must use rnaDnaInput, not stale rnaSeqInput."""
    js = JS_PATH.read_text(encoding="utf-8")
    assert "rnaSeqInput" not in js
    assert "rnaDnaInput" in js


def test_bio_explain_braces_in_ligand_resname_no_crash():
    """Regression test: unknown ligand resname containing braces must not trigger str.format errors."""
    out = explain_structure_part(resname="{LIG}", chain="Z", resseq=99, record_type="HETATM")
    assert out["category"] == "LIGAND"
    assert "{LIG}" in out["what_if_removed"]
    assert out["disclaimer"]


def test_frontend_innerhtml_interpolation_escaped():
    """Check key audited innerHTML lines apply escHtml()."""
    js = JS_PATH.read_text(encoding="utf-8")
    for line_no, line in enumerate(js.splitlines(), 1):
        if "unequalNotice.innerHTML" in line or "heroNotes.innerHTML" in line:
            assert "escHtml(" in line, f"Line {line_no} missing escHtml(): {line}"


def test_v12_clear_controls_learn_mode_and_version():
    """Confirm v0.12.0 version, SW v18, Learning/Research toggle, and Clear controls on all tabs."""
    from core.version import SUTRA_VERSION

    html = HTML_PATH.read_text(encoding="utf-8")
    sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
    import re
    ver_parts = tuple(int(x) for x in SUTRA_VERSION.split("."))
    assert ver_parts >= (0, 12, 0), f"Expected SUTRA_VERSION >= 0.12.0, got {SUTRA_VERSION}"
    sw_match = re.search(r"sutra-app-shell-v(\d+)", sw)
    assert sw_match and int(sw_match.group(1)) >= 18, "Expected sw.js cache >= v18"

    expected_ids = [
        "resetWorkspaceBtn",
        "modeLearningBtn",
        "modeResearchBtn",
        "clearAnalysisBtn",
        "clearCompareBtn",
        "clearCodonsBtn",
        "clearRnaBtn",
        "clearMutationBtn",
        "clearProteinBtn",
        "clearStructureBtn",
        "clearDatabasesBtn",
        "histClearFiltersBtn",
        "histClearAllBtn",
        "libClearFiltersBtn",
        "libDeleteSelectedBtn",
    ]
    for elem_id in expected_ids:
        assert f'id="{elem_id}"' in html, f"Missing expected v0.12 control: {elem_id}"

