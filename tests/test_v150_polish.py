"""Tests for SŪTRA v1.5.0 (M-PRODUCT-POLISH-V150)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.version import SUTRA_VERSION
from rna.pipeline import central_dogma_analysis
from rna.translation import resolve_ambiguous_rna_codon, translate_rna

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_repo_trust_and_architecture_docs_present():
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in lic
    assert "Copyright (c) 2026 SŪTRA Contributors" in lic

    contrib = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    for token in ("pytest", "node --check", "scripts/audit_sutra.py", "escHtml"):
        assert token in contrib

    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    for token in ("Zip-Slip", "Tar-Slip", "XXE", "local-first"):
        assert token.lower() in security.lower()

    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    for mod in ("core", "quickjump", "labs", "structure3d", "omics", "reports"):
        assert mod in arch


def test_styles_css_extracted_precached_and_gzipped():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    css_path = ROOT / "frontend" / "styles.css"
    sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")

    assert css_path.is_file()
    assert f'<link rel="stylesheet" href="/styles.css?v={SUTRA_VERSION}">' in html
    assert "<style>" not in html
    assert "/styles.css" in sw
    m_sw = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m_sw and int(m_sw.group(1)) >= 36
    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 5, 0)

    resp = client.get("/styles.css", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") == "gzip"
    assert len(resp.text) > 50_000


def test_pwa_manifest_and_referenced_icons_exist():
    frontend = ROOT / "frontend"
    manifest = json.loads((frontend / "manifest.json").read_text(encoding="utf-8"))
    for key in ("name", "short_name", "start_url", "display", "theme_color", "background_color", "icons"):
        assert manifest.get(key), f"Missing manifest key: {key}"
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        icon_file = frontend / icon["src"]
        assert icon_file.is_file(), f"Missing PWA icon: {icon['src']}"
        assert icon_file.stat().st_size > 50


def test_ambiguous_codon_atggcntactga_and_multi_aa_expansion():
    # Single-AA degenerate ambiguous codon: GCN -> all 4 encode Alanine (A)
    res = central_dogma_analysis("ATGGCNTACTGA")
    assert res["protein_sequence"] == "MXY"  # backwards compatible
    trans = res["translation"]
    assert trans["ambiguous_codon_count"] == 1
    assert len(trans["ambiguous_codons"]) == 1
    ac = trans["ambiguous_codons"][0]
    assert ac["rna_codon"] == "GCN"
    assert ac["possible_codons"] == ["GCA", "GCC", "GCG", "GCU"]
    assert ac["possible_amino_acids"] == ["A"]
    assert ac["possible_amino_acid_names"] == ["Alanine"]
    assert ac["resolves_to_single_aa"] is True
    assert ac["resolved_amino_acid"] == "A"

    track_c2 = res["codon_track"][1]
    assert track_c2["is_ambiguous"] is True
    assert track_c2["amino_acid_code"] == "X"
    assert "Alanine" in track_c2["amino_acid_name"]
    assert track_c2["possible_amino_acids"] == ["A"]

    # Multi-AA ambiguous codon: AUN -> I (AUU/AUC/AUA) and M (AUG)
    multi = resolve_ambiguous_rna_codon("AUN")
    assert multi["possible_amino_acids"] == ["I", "M"]
    assert multi["resolves_to_single_aa"] is False
    assert multi["resolved_amino_acid"] is None

    # API endpoint surfaces the new fields
    api_resp = client.post("/api/v1/rna/transcribe", data={"sequence": "ATGGCNTACTGA"})
    assert api_resp.status_code == 200
    body = api_resp.json()
    assert body["translation"]["ambiguous_codons"][0]["possible_amino_acids"] == ["A"]

    # Ensure translate_rna directly matches
    tr = translate_rna("AUGGCNUACUGA")
    assert tr["ambiguous_codons"][0]["resolved_amino_acid"] == "A"


def test_health_readiness_endpoint():
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert "no-store" in resp.headers.get("cache-control", "")
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == SUTRA_VERSION
    assert data["engine_packages"] == 16
    assert isinstance(data["sqlite_wal"], bool)


def test_v150_ux_markers_and_eschtml_safety():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    # Light / Dark theme toggle
    assert 'id="themeToggleBtn"' in html
    assert 'html[data-theme="dark"]' in css
    assert "prefers-color-scheme: dark" in html
    assert "sutra_theme" in js

    # Global error boundary & offline banner
    assert 'id="sutraOfflineBanner"' in html
    assert "./scripts/start_sutra.sh" in html
    assert 'window.addEventListener("error"' in js
    assert 'window.addEventListener("unhandledrejection"' in js
    assert "navigator.onLine === false" in js

    # 60-second Guided Insulin Tour card (6 steps)
    assert 'id="insulinTourCard"' in html
    steps = re.findall(r'data-tour-step="(\d+)"', html)
    assert steps == ["1", "2", "3", "4", "5", "6"]

    # Quick Jump integration
    assert "Toggle Light/Dark Theme" in js
    assert "Start Guided Insulin Tour" in js

    # Ambiguous-codon UI badge + escHtml usage
    assert 'id="rnaAmbiguousAlert"' in html
    assert "Ambiguous codon detected" in js
    assert "escHtml(ac.rna_codon" in js
    assert "escHtml(customMsg)" in js
