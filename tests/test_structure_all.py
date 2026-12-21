"""Tests for M-STRUCTURE-ALL: DNA/RNA/complexes, SDF/MOL/MOL2/XYZ, inspection & editing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from structure.editor import (
    LOCAL_EDIT_NOTICE,
    StructureEditError,
    apply_structure_edits,
    calculate_angle,
    calculate_distance,
)
from structure.parser import parse_structure
from structure.small_molecule import (
    SmallMoleculeParseError,
    detect_structure_format,
    parse_small_molecule,
)

client = TestClient(api_main.app)

_DNA_PDB = """HEADER    DNA TEST
ATOM      1  P    DA A   1       0.000   0.000   0.000  1.00 10.00           P
ATOM      2  O5'  DA A   1       1.400   0.000   0.000  1.00 10.00           O
ATOM      3  C4'  DA A   1       2.500   0.000   0.000  1.00 10.00           C
ATOM      4  P    DT A   2       4.000   0.000   0.000  1.00 10.00           P
ATOM      5  O5'  DT A   2       5.400   0.000   0.000  1.00 10.00           O
ATOM      6  P    DG A   3       7.000   0.000   0.000  1.00 10.00           P
ATOM      7  O5'  DG A   3       8.400   0.000   0.000  1.00 10.00           O
ATOM      8  P    DC A   4      10.000   0.000   0.000  1.00 10.00           P
ATOM      9  O5'  DC A   4      11.400   0.000   0.000  1.00 10.00           O
HETATM   10  ZN   ZN A 101       5.000   2.000   0.000  1.00 12.00          ZN
HETATM   11  O   HOH A 201       1.000   3.000   0.000  1.00 20.00           O
END
"""

_RNA_MOD_PDB = """HEADER    RNA TEST
ATOM      1  P     A A   1       0.000   0.000   0.000  1.00 12.00           P
ATOM      2  O5'   A A   1       1.300   0.000   0.000  1.00 12.00           O
ATOM      3  O2'   A A   1       2.400   1.000   0.000  1.00 12.00           O
ATOM      4  P   PSU A   2       4.000   0.000   0.000  1.00 12.00           P
ATOM      5  O5' PSU A   2       5.300   0.000   0.000  1.00 12.00           O
ATOM      6  P     G A   3       7.000   0.000   0.000  1.00 12.00           P
ATOM      7  O5'   G A   3       8.300   0.000   0.000  1.00 12.00           O
ATOM      8  P     C A   4      10.000   0.000   0.000  1.00 12.00           P
ATOM      9  O5'   C A   4      11.300   0.000   0.000  1.00 12.00           O
END
"""

_COMPLEX_PDB = """HEADER    PROTEIN-DNA COMPLEX
ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00 10.00           N
ATOM      2  CA  ALA A   1       1.458   0.000   0.000  1.00 10.00           C
ATOM      3  C   ALA A   1       2.000   1.400   0.000  1.00 10.00           C
ATOM      4  O   ALA A   1       1.300   2.400   0.000  1.00 10.00           O
ATOM      5  P    DA B   1       6.000   0.000   0.000  1.00 15.00           P
ATOM      6  O5'  DA B   1       7.400   0.000   0.000  1.00 15.00           O
ATOM      7  P    DT B   2       9.000   0.000   0.000  1.00 15.00           P
ATOM      8  O5'  DT B   2      10.400   0.000   0.000  1.00 15.00           O
HETATM    9  O   HOH A 301       3.000   3.000   3.000  1.00 25.00           O
HETATM   10  O   HOH B 302       8.000   3.000   3.000  1.00 25.00           O
END
"""

_WATER_SDF = """Water
  SUTRA

  3  2  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    0.9572    0.0000    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
   -0.2400    0.9266    0.0000 H   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0  0  0  0
  1  3  1  0  0  0  0
M  END
> <PUBCHEM_COMPOUND_CID>
962

$$$$
"""

_ETHANOL_V3000_MOL = """EthanolV3000
  SUTRA

  0  0  0     0  0            999 V3000
M  V30 BEGIN CTAB
M  V30 COUNTS 3 2 0 0 0
M  V30 BEGIN ATOM
M  V30 1 C 0.0 0.0 0.0 0
M  V30 2 C 1.5 0.0 0.0 0
M  V30 3 O 2.0 1.3 0.0 0
M  V30 END ATOM
M  V30 BEGIN BOND
M  V30 1 1 1 2
M  V30 2 1 2 3
M  V30 END BOND
M  V30 END CTAB
M  END
"""

_METHANE_MOL2 = """@<TRIPOS>MOLECULE
methane
 5 4 0 0 0
SMALL
NO_CHARGES
@<TRIPOS>ATOM
      1 C1          0.0000    0.0000    0.0000 C.3     1 LIG    0.0000
      2 H1          1.0900    0.0000    0.0000 H       1 LIG    0.0000
      3 H2         -0.3633    1.0277    0.0000 H       1 LIG    0.0000
      4 H3         -0.3633   -0.5138    0.8900 H       1 LIG    0.0000
      5 H4         -0.3633   -0.5138   -0.8900 H       1 LIG    0.0000
@<TRIPOS>BOND
     1     1     2 1
     2     1     3 1
     3     1     4 1
     4     1     5 1
"""

_CO2_XYZ = """3
Carbon dioxide
C 0.000 0.000 0.000
O 1.160 0.000 0.000
O -1.160 0.000 0.000
"""


def test_dna_chain_classification_and_atoms():
    info = parse_structure(_DNA_PDB, fmt="pdb")
    assert info.has_dna is True
    assert info.has_protein is False
    assert info.render_hint == "nucleic_cartoon"
    ch = info.chains[0]
    assert ch.molecule_type == "dna"
    assert ch.sequence == "ATGC"
    assert ch.has_full_backbone is True
    assert len(info.atoms) == 11
    a0 = info.atoms[0]
    assert a0["element"] == "P"
    assert a0["chain"] == "A"
    assert a0["resname"] == "DA"
    assert a0["record_type"] == "ATOM"


def test_rna_chain_with_modified_nucleotide():
    info = parse_structure(_RNA_MOD_PDB, fmt="pdb")
    assert info.has_rna is True
    ch = info.chains[0]
    assert ch.molecule_type == "rna"
    assert ch.sequence == "AUGC"
    assert len(ch.modified_residues) == 1
    assert ch.modified_residues[0]["resname"] == "PSU"
    assert ch.modified_residues[0]["mapped_code"] == "U"
    assert any("modified nucleotide" in w.lower() for w in info.warnings)


def test_protein_dna_complex_hybrid():
    info = parse_structure(_COMPLEX_PDB, fmt="pdb")
    assert info.has_protein is True
    assert info.has_dna is True
    types = {c.chain_id: c.molecule_type for c in info.chains}
    assert types["A"] == "protein"
    assert types["B"] == "dna"
    assert "protein" in info.molecule_types and "dna" in info.molecule_types


def test_small_molecule_formats_sdf_v3000_mol2_xyz():
    assert detect_structure_format(_WATER_SDF) == "sdf"
    assert detect_structure_format(_ETHANOL_V3000_MOL, "ethanol.mol") == "mol"
    assert detect_structure_format(_METHANE_MOL2) == "mol2"
    assert detect_structure_format(_CO2_XYZ) == "xyz"

    sdf = parse_small_molecule(_WATER_SDF, fmt="sdf")
    assert sdf["atom_count"] == 3
    assert sdf["bond_count"] == 2
    assert sdf["molecular_formula"] == "H2O"
    assert sdf["properties"]["PUBCHEM_COMPOUND_CID"] == "962"
    assert sdf["has_small_molecule"] is True

    v3k = parse_small_molecule(_ETHANOL_V3000_MOL, fmt="mol")
    assert v3k["version"] == "V3000"
    assert v3k["molecular_formula"] == "C2O"
    assert v3k["bond_count"] == 2

    m2 = parse_small_molecule(_METHANE_MOL2, fmt="mol2")
    assert m2["molecular_formula"] == "CH4"
    assert m2["bond_count"] == 4

    xyz = parse_small_molecule(_CO2_XYZ, fmt="xyz")
    assert xyz["molecular_formula"] == "CO2"
    assert xyz["bond_count"] == 0
    assert xyz["bounds"]["max_x"] == 1.16

    with pytest.raises(SmallMoleculeParseError):
        parse_small_molecule("not a molecule", fmt="xyz")


def test_distance_and_angle_math():
    d = calculate_distance({"x": 0, "y": 0, "z": 0}, {"x": 3, "y": 4, "z": 0})
    assert d["distance_angstrom"] == 5.0
    assert d["unit"] == "Å"

    a90 = calculate_angle({"x": 1, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 1, "z": 0})
    assert a90["angle_degrees"] == 90.0

    a180 = calculate_angle({"x": -1, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 0}, {"x": 1, "y": 0, "z": 0})
    assert a180["angle_degrees"] == 180.0

    with pytest.raises(StructureEditError):
        calculate_angle({"x": 0, "y": 0, "z": 0}, {"x": 0, "y": 0, "z": 0}, {"x": 1, "y": 0, "z": 0})


def test_non_destructive_structure_editing_and_provenance():
    original_copy = str(_COMPLEX_PDB)
    res = apply_structure_edits(
        _COMPLEX_PDB,
        fmt="pdb",
        remove_waters=True,
        keep_chains=["B"],
        rename_chains={"B": "D"},
        annotations=[{"target": "chain D", "label": "DNA target strand"}],
    )
    assert _COMPLEX_PDB == original_copy  # original untouched
    assert res["removed_atoms"] == 6  # 4 protein atoms + 2 waters
    assert res["kept_atoms"] == 4
    assert res["provenance"]["source_type"] == "locally_edited"
    assert LOCAL_EDIT_NOTICE in res["edited_text"]
    assert "DNA target strand" in res["edited_text"]
    reparsed = res["parsed_structure"]
    assert [c["chain_id"] for c in reparsed["chains"]] == ["D"]
    assert reparsed["water_count"] == 0
    assert reparsed["provenance"]["source_type"] == "locally_edited"

    # Removing all ligands from DNA PDB
    r2 = apply_structure_edits(_DNA_PDB, remove_ligands=["ZN"], remove_waters=True)
    assert r2["removed_atoms"] == 2
    assert r2["parsed_structure"]["ligands"] == []


def test_structure_all_api_endpoints():
    # Samples catalog
    rs = client.get("/api/v1/structure/samples")
    assert rs.status_code == 200
    samples = rs.json()["samples"]
    sample_ids = {s["id"] for s in samples}
    assert {"protein_mini", "dna_mini", "rna_mini", "small_mol_sdf"}.issubset(sample_ids)

    # Parse auto-detected SDF
    rp = client.post("/api/v1/structure/parse", data={"content": _WATER_SDF, "format": "auto"})
    assert rp.status_code == 200
    assert rp.json()["format"] == "sdf"
    assert rp.json()["molecular_formula"] == "H2O"

    # Parse auto-detected DNA PDB
    rd = client.post("/api/v1/structure/parse", data={"content": _DNA_PDB, "format": "auto"})
    assert rd.status_code == 200
    assert rd.json()["has_dna"] is True
    assert rd.json()["chains"][0]["sequence"] == "ATGC"

    # Edit endpoint
    re_resp = client.post(
        "/api/v1/structure/edit",
        json={"content": _COMPLEX_PDB, "remove_waters": True, "keep_chains": ["A"]},
    )
    assert re_resp.status_code == 200
    assert re_resp.json()["provenance"]["source_type"] == "locally_edited"
    assert re_resp.json()["parsed_structure"]["water_count"] == 0

    # Measure endpoint
    rm = client.post(
        "/api/v1/structure/measure",
        json={
            "atom_a": {"x": 0, "y": 0, "z": 0},
            "atom_b": {"x": 0, "y": 3, "z": 0},
            "atom_c": {"x": 4, "y": 3, "z": 0},
        },
    )
    assert rm.status_code == 200
    assert rm.json()["distance"]["distance_angstrom"] == 3.0
    assert rm.json()["angle"]["angle_degrees"] == 90.0
