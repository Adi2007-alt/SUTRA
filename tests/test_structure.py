"""Tests for M-STRUCTURE-3D: PDB/mmCIF parser, mapper, and /api/v1/structure/* API."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from structure.mapping import map_sequence_to_chain
from structure.parser import StructureParseError, parse_structure, parse_structure_file

SAMPLE_PDB = Path("sample_data/sample_insulin_b_chain_mini.pdb")
client = TestClient(app)

MINI_MMCIF = """data_TEST
_entry.id TEST
_struct.title 'Minimal Synthetic mmCIF Fixture'
_struct_keywords.pdbx_keywords 'SYNTHETIC FIXTURE'
_exptl.method 'SYNTHETIC TEST FIXTURE'
_refine.ls_d_res_high 1.50
loop_
_struct_conn.id
_struct_conn.conn_type_id
_struct_conn.ptnr1_auth_asym_id
_struct_conn.ptnr1_auth_seq_id
_struct_conn.ptnr2_auth_asym_id
_struct_conn.ptnr2_auth_seq_id
disulf1 disulf A 1 A 3
loop_
_atom_site.group_PDB
_atom_site.id
_atom_site.auth_atom_id
_atom_site.auth_comp_id
_atom_site.auth_asym_id
_atom_site.auth_seq_id
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
_atom_site.pdbx_PDB_model_num
ATOM   1 CA CYS A 1 0.000 0.000 0.000 1
ATOM   2 SG CYS A 1 1.000 0.000 0.000 1
ATOM   3 CA ALA A 2 3.800 0.000 0.000 1
ATOM   4 CA CYS A 3 7.600 0.000 0.000 1
ATOM   5 SG CYS A 3 2.950 0.000 0.000 1
ATOM   6 CA GLY A 6 11.400 0.000 0.000 1
HETATM 7 ZN ZN  A 101 5.000 5.000 5.000 1
HETATM 8 O  HOH A 201 9.000 9.000 9.000 1
"""


def test_parse_sample_pdb_fixture():
    info = parse_structure_file(SAMPLE_PDB)
    assert info.format == "pdb"
    assert info.pdb_id == "SYNT"
    assert info.resolution_angstrom == 1.80
    assert info.provenance["origin_tag"] == "parsed_from_file"
    assert info.provenance["source_type"] == "parsed_from_file"

    # Two protein chains: A (8 residues), B (6 residues)
    assert len(info.chains) == 2
    ch_a, ch_b = info.chains[0], info.chains[1]
    assert ch_a.chain_id == "A"
    assert ch_a.molecule_type == "protein"
    assert ch_a.sequence == "FVCQHLGS"
    assert ch_a.length == 8
    assert ch_b.chain_id == "B"
    assert ch_b.sequence == "GICECC"
    assert ch_b.length == 6

    # Missing-residue numbering gap in chain A (5 -> 8, ~2 missing)
    assert len(ch_a.gaps) == 1
    assert ch_a.gaps[0]["after_resseq"] == 5
    assert ch_a.gaps[0]["before_resseq"] == 8
    assert ch_a.gaps[0]["missing_estimate"] == 2

    # HETATM ligand vs water separation
    assert info.water_count == 2
    assert len(info.ligands) == 1
    assert info.ligands[0].name == "ZN"
    assert info.ligands[0].is_ion is True

    # Disulfides: 1 from SSBOND record (A:3 - B:3), 1 geometry_inferred (B:5 - B:6)
    sources = {b.source for b in info.disulfide_bonds}
    assert "SSBOND_record" in sources
    assert "geometry_inferred" in sources
    ssbond = next(b for b in info.disulfide_bonds if b.source == "SSBOND_record")
    assert ssbond.distance_angstrom == pytest.approx(2.03, abs=0.01)
    inferred = next(b for b in info.disulfide_bonds if b.source == "geometry_inferred")
    assert inferred.distance_angstrom <= 2.3


def test_parse_pdb_without_disulfide_inference():
    info = parse_structure_file(SAMPLE_PDB, infer_disulfides=False)
    assert len(info.disulfide_bonds) == 1
    assert info.disulfide_bonds[0].source == "SSBOND_record"


def test_parse_mmcif_fixture():
    info = parse_structure(MINI_MMCIF, fmt="auto", source_label="mini.cif")
    assert info.format == "mmcif"
    assert info.pdb_id == "TEST"
    assert info.title == "Minimal Synthetic mmCIF Fixture"
    assert info.resolution_angstrom == 1.50
    assert len(info.chains) == 1
    ch = info.chains[0]
    assert ch.sequence == "CACG"
    assert len(ch.gaps) == 1
    assert ch.gaps[0]["after_resseq"] == 3
    assert ch.gaps[0]["before_resseq"] == 6
    assert info.water_count == 1
    assert len(info.ligands) == 1 and info.ligands[0].name == "ZN"
    assert len(info.disulfide_bonds) == 1
    assert info.disulfide_bonds[0].source == "SSBOND_record"
    assert info.disulfide_bonds[0].distance_angstrom == pytest.approx(1.95, abs=0.01)


def test_map_sequence_with_signal_peptide_offset():
    info = parse_structure_file(SAMPLE_PDB)
    # Prepend a 24-aa mock signal peptide (like human preproinsulin!) before chain A
    signal_peptide = "MALWMRLLPLLALLALWGPDPAAA"
    query = signal_peptide + "FVCQHLGS"
    result = map_sequence_to_chain(query, info, chain_id="A", sequence_id="PREPRO_SYNTH")
    assert result["chain_id"] == "A"
    assert result["n_terminal_offset"] == 24
    assert result["first_mapped_query_pos"] == 25
    assert result["first_mapped_pdb_res_label"] == "1"
    assert result["exact_matches"] == 8
    assert result["mismatches"] == 0
    assert result["percent_identity_ungapped"] == 100.0
    assert result["structure_coverage_percent"] == 100.0
    assert result["provenance"]["origin_tag"] == "computed-by-SUTRA"


def test_map_sequence_missing_chain_raises():
    info = parse_structure_file(SAMPLE_PDB)
    with pytest.raises(ValueError, match="Chain 'Z' not found"):
        map_sequence_to_chain("FVCQHLGS", info, chain_id="Z")


def test_parse_invalid_and_empty_inputs():
    with pytest.raises(StructureParseError):
        parse_structure("")
    with pytest.raises(StructureParseError):
        parse_structure("   \n\t  ")
    with pytest.raises(StructureParseError):
        parse_structure("HEADER   NO ATOMS HERE\nEND\n")
    with pytest.raises(StructureParseError):
        parse_structure("ATOM\x00BAD")
    with pytest.raises(StructureParseError):
        parse_structure("ATOM 1 CA ALA A 1", fmt="xyz")


def test_api_structure_sample_and_parse_and_map():
    s_resp = client.get("/api/v1/structure/sample")
    assert s_resp.status_code == 200
    assert s_resp.json()["is_synthetic_fixture"] is True
    pdb_text = s_resp.json()["content"]

    p_resp = client.post("/api/v1/structure/parse", data={"content": pdb_text})
    assert p_resp.status_code == 200
    pdata = p_resp.json()
    assert pdata["pdb_id"] == "SYNT"
    assert len(pdata["chains"]) == 2
    assert pdata["water_count"] == 2
    # sg_coords stripped from API payload
    assert "sg_coords" not in pdata["chains"][0]["residues"][0]

    # File upload mode
    f_resp = client.post(
        "/api/v1/structure/parse",
        files={"file": ("sample.pdb", io.BytesIO(pdb_text.encode("utf-8")), "text/plain")},
    )
    assert f_resp.status_code == 200
    assert f_resp.json()["atom_count"] == pdata["atom_count"]

    # Map endpoint with offset
    m_resp = client.post(
        "/api/v1/structure/map-sequence",
        data={
            "protein_sequence": "MALWMRLLPLLALLALWGPDPAAAFVCQHLGS",
            "chain_id": "A",
            "content": pdb_text,
        },
    )
    assert m_resp.status_code == 200
    mdata = m_resp.json()
    assert mdata["n_terminal_offset"] == 24
    assert mdata["exact_matches"] == 8

    # Error handling
    bad_resp = client.post("/api/v1/structure/parse", data={"content": "GARBAGE"})
    assert bad_resp.status_code == 400


def test_has_full_backbone_detection_and_render_hint():
    # 1. Sample fixture has N, CA, SG (no C or O) -> incomplete backbone, render_hint="stick"
    sample_info = parse_structure_file(SAMPLE_PDB)
    assert sample_info.has_full_backbone is False
    assert sample_info.render_hint == "stick"
    assert sample_info.provenance["has_full_backbone"] is False
    assert sample_info.provenance["render_hint"] == "stick"
    assert all(ch.has_full_backbone is False for ch in sample_info.chains)
    assert any("incomplete peptide backbone" in w.lower() for w in sample_info.warnings)

    # 2. Strictly CA-only PDB -> incomplete backbone, render_hint="sphere"
    ca_only_pdb = (
        "HEADER    CA ONLY                                 01-JAN-26   CA01\n"
        "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00 10.00           C\n"
        "ATOM      2  CA  GLY A   2       3.800   0.000   0.000  1.00 10.00           C\n"
        "END\n"
    )
    ca_info = parse_structure(ca_only_pdb)
    assert ca_info.has_full_backbone is False
    assert ca_info.render_hint == "sphere"
    assert ca_info.chains[0].render_hint == "sphere"
    assert ca_info.chains[0].backbone_coverage_fraction == 0.0

    # 3. Complete peptide backbone (N, CA, C, O) PDB -> cartoon
    full_bb_pdb = (
        "HEADER    FULL BB                                 01-JAN-26   FB01\n"
        "ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00 10.00           N\n"
        "ATOM      2  CA  ALA A   1       1.458   0.000   0.000  1.00 10.00           C\n"
        "ATOM      3  C   ALA A   1       2.009   1.420   0.000  1.00 10.00           C\n"
        "ATOM      4  O   ALA A   1       1.251   2.390   0.000  1.00 10.00           O\n"
        "ATOM      5  N   GLY A   2       3.310   1.530   0.000  1.00 10.00           N\n"
        "ATOM      6  CA  GLY A   2       3.940   2.840   0.000  1.00 10.00           C\n"
        "ATOM      7  C   GLY A   2       5.460   2.790   0.000  1.00 10.00           C\n"
        "ATOM      8  O   GLY A   2       6.090   1.730   0.000  1.00 10.00           O\n"
        "END\n"
    )
    full_info = parse_structure(full_bb_pdb)
    assert full_info.has_full_backbone is True
    assert full_info.render_hint == "cartoon"
    assert full_info.chains[0].has_full_backbone is True
    assert full_info.chains[0].backbone_coverage_fraction == 1.0
    assert not any("incomplete peptide backbone" in w.lower() for w in full_info.warnings)

    # 4. Complete peptide backbone mmCIF -> cartoon
    full_bb_mmcif = """data_FULL
_entry.id FULL
loop_
_atom_site.group_PDB
_atom_site.id
_atom_site.auth_atom_id
_atom_site.auth_comp_id
_atom_site.auth_asym_id
_atom_site.auth_seq_id
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
ATOM 1 N  ALA A 1 0.0 0.0 0.0
ATOM 2 CA ALA A 1 1.4 0.0 0.0
ATOM 3 C  ALA A 1 2.0 1.4 0.0
ATOM 4 O  ALA A 1 1.2 2.4 0.0
"""
    cif_info = parse_structure(full_bb_mmcif, fmt="mmcif")
    assert cif_info.has_full_backbone is True
    assert cif_info.render_hint == "cartoon"

    # 5. API exposes has_full_backbone and render_hint
    resp = client.post("/api/v1/structure/parse", data={"content": ca_only_pdb})
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_full_backbone"] is False
    assert body["render_hint"] == "sphere"
