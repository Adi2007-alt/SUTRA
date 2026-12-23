"""Tests for pure-Python conceptual process animations (M-BIO-PROCESS-ANIM)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from structure.process_models import (
    CONCEPTUAL_DISCLAIMER,
    EVIDENCE_TYPE,
    get_process_animation,
    list_supported_process_keys,
)

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_dna_bases_replication_and_transcription_complements():
    expected = {
        "DA": ("A", "T", "U", 2),
        "DT": ("T", "A", "A", 2),
        "DG": ("G", "C", "C", 3),
        "DC": ("C", "G", "G", 3),
    }
    for key, (base, pair_dna, pair_rna, hbonds) in expected.items():
        data = get_process_animation(key)
        assert data["category"] == "DNA BASE"
        assert data["diagram_type"] == "dna_pair"
        assert data["evidence_type"] == EVIDENCE_TYPE == "conceptual_animation"
        assert CONCEPTUAL_DISCLAIMER in data["disclaimer"]
        assert data["metadata"]["base"] == base
        assert data["metadata"]["pair_dna"] == pair_dna
        assert data["metadata"]["pair_rna"] == pair_rna
        assert data["metadata"]["h_bonds"] == hbonds
        phases = [s["phase"] for s in data["steps"]]
        assert "Replication" in phases
        assert "Transcription" in phases
        rep_step = next(s for s in data["steps"] if s["phase"] == "Replication")
        tx_step = next(s for s in data["steps"] if s["phase"] == "Transcription")
        assert f"DNA {pair_dna}" in rep_step["title"]
        assert f"RNA {pair_rna}" in tx_step["title"]


def test_rna_bases_translation_steps_and_disambiguation():
    u_data = get_process_animation("U")
    assert u_data["category"] == "RNA BASE"
    assert u_data["diagram_type"] == "rna_translation"
    assert u_data["evidence_type"] == "conceptual_animation"
    assert "Uracil" in u_data["title"]
    assert any("codon" in s["caption"].lower() for s in u_data["steps"])
    assert any("trna" in s["caption"].lower() for s in u_data["steps"])

    # Disambiguate shared base C as RNA vs DNA
    rna_c = get_process_animation("C", molecule_type="rna")
    dna_c = get_process_animation("C", molecule_type="dna")
    assert rna_c["category"] == "RNA BASE"
    assert rna_c["diagram_type"] == "rna_translation"
    assert dna_c["category"] == "DNA BASE"
    assert dna_c["diagram_type"] == "dna_pair"


def test_all_twenty_standard_amino_acids_covered():
    aa20 = [
        "ALA", "ARG", "ASN", "ASP", "CYS",
        "GLN", "GLU", "GLY", "HIS", "ILE",
        "LEU", "LYS", "MET", "PHE", "PRO",
        "SER", "THR", "TRP", "TYR", "VAL",
    ]
    for code in aa20:
        data = get_process_animation(code)
        assert data["category"] == "AMINO ACID"
        assert data["diagram_type"] == "amino_acid"
        assert data["evidence_type"] == "conceptual_animation"
        assert len(data["steps"]) >= 3
        assert any(s["phase"] == "Peptide Bond" for s in data["steps"])
    # Check distinct folding categories
    assert get_process_animation("GLY")["metadata"]["group"] == "glycine_flexibility"
    assert get_process_animation("PRO")["metadata"]["group"] == "proline_kink"
    assert get_process_animation("CYS")["metadata"]["group"] == "cysteine_disulfide"
    assert get_process_animation("ASP")["metadata"]["group"] == "charged_salt_bridge"
    assert get_process_animation("LEU")["metadata"]["group"] == "hydrophobic_core"
    assert get_process_animation("SER")["metadata"]["group"] == "polar_surface"


def test_disulfide_ions_water_and_unknown_ligand_fallback():
    ds = get_process_animation("DISULFIDE")
    assert ds["category"] == "DISULFIDE"
    assert ds["diagram_type"] == "disulfide"
    assert ds["evidence_type"] == "conceptual_animation"

    for ion in ("ZN", "MG", "CA", "FE"):
        data = get_process_animation(ion)
        assert data["category"] == "ION / COFACTOR"
        assert data["diagram_type"] == "metal_ion"
        assert data["evidence_type"] == "conceptual_animation"
        assert data["metadata"]["ion_symbol"] == ion

    wat = get_process_animation("HOH")
    assert wat["category"] == "WATER"
    assert wat["diagram_type"] == "water"
    assert wat["evidence_type"] == "conceptual_animation"

    lig = get_process_animation("XYZ99")
    assert lig["category"] == "LIGAND"
    assert lig["diagram_type"] == "ligand"
    assert lig["evidence_type"] == "conceptual_animation"
    assert "XYZ99" in lig["title"]


def test_supported_process_keys_catalog():
    cat = list_supported_process_keys()
    assert len(cat["amino_acids"]) == 20
    assert len(cat["dna_bases"]) == 4
    assert len(cat["rna_bases"]) == 4
    assert "ZN" in cat["metal_ions"]
    assert "DISULFIDE" in cat["special"]


def test_api_process_endpoint_and_frontend_controls():
    resp_dc = client.get("/api/v1/structure/process/DC")
    assert resp_dc.status_code == 200
    d = resp_dc.json()
    assert d["category"] == "DNA BASE"
    assert d["evidence_type"] == "conceptual_animation"
    assert d["metadata"]["pair_dna"] == "G"

    resp_rna_a = client.get("/api/v1/structure/process/A?molecule_type=rna")
    assert resp_rna_a.status_code == 200
    assert resp_rna_a.json()["category"] == "RNA BASE"

    resp_too_long = client.get("/api/v1/structure/process/" + "X" * 40)
    assert resp_too_long.status_code == 400

    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for elem_id in (
        "structProcessPanel",
        "structProcessSvgWrap",
        "structProcPlayBtn",
        "structProcPauseBtn",
        "structProcPrevBtn",
        "structProcNextBtn",
        "structProcResetBtn",
        "structProcSpeedSelect",
        "structProcExportGifBtn",
        "structProcessDots",
    ):
        assert f'id="{elem_id}"' in html, f"Missing process control {elem_id}"
    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css
    assert "CONCEPTUAL ANIMATION" in html
