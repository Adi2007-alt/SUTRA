"""Pure-Python parser for small-molecule coordinate formats (SDF, MOL, MOL2, XYZ).

Zero FastAPI or UI dependencies. Parses V2000/V3000 MOL/SDF connection tables,
Tripos MOL2 atom/bond blocks, and XYZ coordinate files into structured records
with element counts, Hill-notation molecular formula estimates, bond lists, and
bounding boxes.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Optional

from core.version import SUTRA_VERSION

MAX_SMALL_MOL_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_SMALL_MOL_ATOMS = 50_000


class SmallMoleculeParseError(ValueError):
    """Raised when SDF, MOL, MOL2, or XYZ content is empty or malformed."""


def detect_structure_format(text: str, filename: str = "") -> str:
    """Auto-detect structure/molecule format from content and optional filename."""
    ext = ""
    if filename and "." in filename:
        ext = "." + filename.rsplit(".", 1)[-1].strip().lower()

    head_lines = (text or "").splitlines()[:250]
    head = "\n".join(head_lines)

    # Strong content signatures first (never trust extension alone)
    if any(ln.strip().startswith(("data_", "_atom_site.")) for ln in head_lines[:100]) or "_atom_site." in head:
        return "mmcif"
    if any(ln.startswith(("ATOM  ", "HETATM", "HEADER", "EXPDTA", "MODEL ")) for ln in head_lines[:120]):
        return "pdb"
    if "@<TRIPOS>MOLECULE" in head or "@<TRIPOS>ATOM" in head:
        return "mol2"
    if "V2000" in head or "V3000" in head or "$$$$" in text[:50_000]:
        if ext == ".mol" and "$$$$" not in text:
            return "mol"
        return "sdf"

    # XYZ signature: line 1 = integer atom count, line 3+ = Element x y z
    non_empty = [ln.strip() for ln in head_lines if ln.strip()]
    if len(non_empty) >= 2:
        try:
            n_atoms = int(non_empty[0])
            if n_atoms > 0 and len(head_lines) >= 3:
                sample = head_lines[2].split()
                if len(sample) >= 4 and re.match(r"^[A-Z][a-z]?$", sample[0]):
                    float(sample[1]), float(sample[2]), float(sample[3])
                    return "xyz"
        except (ValueError, IndexError):
            pass

    # Extension fallback
    ext_map = {
        ".pdb": "pdb",
        ".ent": "pdb",
        ".cif": "mmcif",
        ".mmcif": "mmcif",
        ".sdf": "sdf",
        ".sd": "sdf",
        ".mol": "mol",
        ".mol2": "mol2",
        ".xyz": "xyz",
    }
    return ext_map.get(ext, "unknown")


def _hill_formula(element_counts: dict[str, int]) -> str:
    """Format element counts in standard Hill notation (C, H, then alphabetical)."""
    if not element_counts:
        return ""
    parts: list[str] = []
    if "C" in element_counts:
        parts.append("C" if element_counts["C"] == 1 else f"C{element_counts['C']}")
        if "H" in element_counts:
            parts.append("H" if element_counts["H"] == 1 else f"H{element_counts['H']}")
        for el in sorted(k for k in element_counts if k not in ("C", "H")):
            cnt = element_counts[el]
            parts.append(el if cnt == 1 else f"{el}{cnt}")
    else:
        for el in sorted(element_counts):
            cnt = element_counts[el]
            parts.append(el if cnt == 1 else f"{el}{cnt}")
    return "".join(parts)


def _compute_bounds(atoms: list[dict[str, Any]]) -> dict[str, Any]:
    if not atoms:
        return {"min_x": 0.0, "max_x": 0.0, "min_y": 0.0, "max_y": 0.0, "min_z": 0.0, "max_z": 0.0, "center": [0.0, 0.0, 0.0]}
    xs = [a["x"] for a in atoms]
    ys = [a["y"] for a in atoms]
    zs = [a["z"] for a in atoms]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    return {
        "min_x": round(min_x, 4),
        "max_x": round(max_x, 4),
        "min_y": round(min_y, 4),
        "max_y": round(max_y, 4),
        "min_z": round(min_z, 4),
        "max_z": round(max_z, 4),
        "center": [
            round((min_x + max_x) / 2.0, 4),
            round((min_y + max_y) / 2.0, 4),
            round((min_z + max_z) / 2.0, 4),
        ],
    }


def _normalize_element(raw: str) -> str:
    s = re.sub(r"[^A-Za-z]", "", (raw or "").strip())
    if not s:
        return "X"
    if len(s) == 1:
        return s.upper()
    return s[0].upper() + s[1:].lower()


def _parse_v2000_block(lines: list[str], counts_idx: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cline = lines[counts_idx]
    try:
        n_atoms = int(cline[0:3].strip())
        n_bonds = int(cline[3:6].strip())
    except ValueError:
        parts = cline.split()
        if len(parts) < 2:
            raise SmallMoleculeParseError(f"Malformed V2000 counts line: '{cline}'")
        n_atoms, n_bonds = int(parts[0]), int(parts[1])

    if n_atoms > MAX_SMALL_MOL_ATOMS:
        raise SmallMoleculeParseError(f"Molecule exceeds max atom limit ({MAX_SMALL_MOL_ATOMS:,}).")

    atoms: list[dict[str, Any]] = []
    start_a = counts_idx + 1
    for i in range(n_atoms):
        if start_a + i >= len(lines):
            break
        ln = lines[start_a + i]
        parts = ln.split()
        if len(parts) < 4:
            continue
        try:
            x, y, z = float(parts[0]), float(parts[1]), float(parts[2])
        except ValueError as exc:
            raise SmallMoleculeParseError(f"Malformed V2000 atom line: '{ln}'") from exc
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise SmallMoleculeParseError("Non-finite atomic coordinate in MOL/SDF block.")
        el = _normalize_element(parts[3])
        atoms.append({
            "serial": i + 1,
            "name": f"{el}{i + 1}",
            "element": el,
            "chain": "A",
            "resname": "LIG",
            "resseq": 1,
            "icode": "",
            "x": round(x, 4),
            "y": round(y, 4),
            "z": round(z, 4),
            "b_factor": 0.0,
            "record_type": "HETATM",
        })

    bonds: list[dict[str, Any]] = []
    start_b = start_a + n_atoms
    for j in range(n_bonds):
        if start_b + j >= len(lines):
            break
        ln = lines[start_b + j]
        try:
            a1 = int(ln[0:3].strip())
            a2 = int(ln[3:6].strip())
            order = int(ln[6:9].strip())
        except ValueError:
            parts = ln.split()
            if len(parts) < 3:
                continue
            try:
                a1, a2, order = int(parts[0]), int(parts[1]), int(parts[2])
            except ValueError:
                continue
        bonds.append({"a1": a1, "a2": a2, "order": order})
    return atoms, bonds


def _parse_v3000_block(lines: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    atoms: list[dict[str, Any]] = []
    bonds: list[dict[str, Any]] = []
    section: Optional[str] = None
    for raw in lines:
        s = raw.strip()
        if not s.startswith("M  V30"):
            continue
        body = s[6:].strip()
        if body.startswith("BEGIN ATOM"):
            section = "atom"
            continue
        if body.startswith("END ATOM"):
            section = None
            continue
        if body.startswith("BEGIN BOND"):
            section = "bond"
            continue
        if body.startswith("END BOND"):
            section = None
            continue
        parts = body.split()
        if section == "atom" and len(parts) >= 5:
            try:
                serial = int(parts[0])
                el = _normalize_element(parts[1])
                x, y, z = float(parts[2]), float(parts[3]), float(parts[4])
            except ValueError:
                continue
            atoms.append({
                "serial": serial,
                "name": f"{el}{serial}",
                "element": el,
                "chain": "A",
                "resname": "LIG",
                "resseq": 1,
                "icode": "",
                "x": round(x, 4),
                "y": round(y, 4),
                "z": round(z, 4),
                "b_factor": 0.0,
                "record_type": "HETATM",
            })
        elif section == "bond" and len(parts) >= 4:
            try:
                order = int(parts[1])
                a1 = int(parts[2])
                a2 = int(parts[3])
            except ValueError:
                continue
            bonds.append({"a1": a1, "a2": a2, "order": order})
    return atoms, bonds


def _parse_sdf_or_mol(text: str, fmt: str) -> dict[str, Any]:
    records = [r for r in text.split("$$$$") if r.strip()]
    if not records:
        raise SmallMoleculeParseError("Empty SDF/MOL file.")
    first = records[0].lstrip("\r\n")
    lines = first.splitlines()
    title = lines[0].strip() if lines else "Small Molecule"
    if not title:
        title = "Small Molecule"

    # Find V2000 or V3000 header line
    counts_idx = None
    is_v3000 = False
    for idx, ln in enumerate(lines[:10]):
        if "V3000" in ln:
            counts_idx = idx
            is_v3000 = True
            break
        if "V2000" in ln:
            counts_idx = idx
            break
    if counts_idx is None:
        # Fallback if counts line is line index 3 without explicit V2000 tag
        if len(lines) >= 4 and len(lines[3].split()) >= 2:
            counts_idx = 3
        else:
            raise SmallMoleculeParseError("No V2000/V3000 counts header found in MOL/SDF content.")

    if is_v3000:
        atoms, bonds = _parse_v3000_block(lines)
        version = "V3000"
    else:
        atoms, bonds = _parse_v2000_block(lines, counts_idx)
        version = "V2000"

    if not atoms:
        raise SmallMoleculeParseError("No atoms parsed from MOL/SDF block.")

    # Parse SDF data properties (> <TAG>)
    properties: dict[str, str] = {}
    i = 0
    while i < len(lines):
        m = re.match(r"^>\s*<([^>]+)>", lines[i])
        if m:
            key = m.group(1).strip()
            vals: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip():
                vals.append(lines[i].strip())
                i += 1
            properties[key] = " ".join(vals)
        else:
            i += 1

    return {
        "format": fmt,
        "version": version,
        "title": title,
        "record_count": len(records),
        "atoms": atoms,
        "bonds": bonds,
        "properties": properties,
    }


def _parse_mol2(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    title = "MOL2 Molecule"
    section: Optional[str] = None
    atoms: list[dict[str, Any]] = []
    bonds: list[dict[str, Any]] = []
    mol_header_lines: list[str] = []

    for raw in lines:
        s = raw.strip()
        if s.startswith("@<TRIPOS>"):
            section = s[9:].strip().upper()
            continue
        if not s or s.startswith("#"):
            continue
        if section == "MOLECULE":
            mol_header_lines.append(s)
            if len(mol_header_lines) == 1:
                title = s
        elif section == "ATOM":
            parts = s.split()
            if len(parts) < 6:
                continue
            try:
                serial = int(parts[0])
                atom_name = parts[1]
                x, y, z = float(parts[2]), float(parts[3]), float(parts[4])
            except ValueError as exc:
                raise SmallMoleculeParseError(f"Malformed MOL2 ATOM line: '{raw}'") from exc
            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                raise SmallMoleculeParseError("Non-finite atomic coordinate in MOL2.")
            sybyl_type = parts[5]
            el = _normalize_element(sybyl_type.split(".")[0])
            resname = parts[7][:6].upper() if len(parts) >= 8 else "LIG"
            try:
                resseq = int(parts[6]) if len(parts) >= 7 else 1
            except ValueError:
                resseq = 1
            atoms.append({
                "serial": serial,
                "name": atom_name,
                "element": el,
                "sybyl_type": sybyl_type,
                "chain": "A",
                "resname": resname,
                "resseq": resseq,
                "icode": "",
                "x": round(x, 4),
                "y": round(y, 4),
                "z": round(z, 4),
                "b_factor": 0.0,
                "record_type": "HETATM",
            })
        elif section == "BOND":
            parts = s.split()
            if len(parts) < 4:
                continue
            try:
                a1 = int(parts[1])
                a2 = int(parts[2])
            except ValueError:
                continue
            btype = parts[3].lower()
            order_map = {"1": 1, "2": 2, "3": 3, "ar": 4, "am": 1, "du": 1, "un": 1}
            bonds.append({"a1": a1, "a2": a2, "order": order_map.get(btype, 1), "bond_type": btype})

    if not atoms:
        raise SmallMoleculeParseError("No @<TRIPOS>ATOM entries found in MOL2 content.")

    return {
        "format": "mol2",
        "version": "TRIPOS",
        "title": title,
        "record_count": 1,
        "atoms": atoms,
        "bonds": bonds,
        "properties": {},
    }


def _parse_xyz(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    if len(lines) < 3:
        raise SmallMoleculeParseError("XYZ file must have at least 3 lines (count, comment, coordinates).")
    try:
        expected = int(lines[0].strip())
    except ValueError as exc:
        raise SmallMoleculeParseError("First line of XYZ file must be the integer atom count.") from exc
    if expected <= 0 or expected > MAX_SMALL_MOL_ATOMS:
        raise SmallMoleculeParseError(f"XYZ atom count {expected} is out of valid range (1–{MAX_SMALL_MOL_ATOMS:,}).")

    title = lines[1].strip() or "XYZ Molecule"
    atoms: list[dict[str, Any]] = []
    for idx, raw in enumerate(lines[2:], start=1):
        s = raw.strip()
        if not s:
            continue
        parts = s.split()
        if len(parts) < 4:
            continue
        try:
            x, y, z = float(parts[1]), float(parts[2]), float(parts[3])
        except ValueError as exc:
            raise SmallMoleculeParseError(f"Malformed XYZ coordinate line: '{raw}'") from exc
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            raise SmallMoleculeParseError("Non-finite atomic coordinate in XYZ.")
        el = _normalize_element(parts[0])
        atoms.append({
            "serial": len(atoms) + 1,
            "name": f"{el}{len(atoms) + 1}",
            "element": el,
            "chain": "A",
            "resname": "MOL",
            "resseq": 1,
            "icode": "",
            "x": round(x, 4),
            "y": round(y, 4),
            "z": round(z, 4),
            "b_factor": 0.0,
            "record_type": "HETATM",
        })
        if len(atoms) >= expected:
            break

    if not atoms:
        raise SmallMoleculeParseError("No coordinate lines parsed from XYZ content.")

    return {
        "format": "xyz",
        "version": "XYZ",
        "title": title,
        "record_count": 1,
        "atoms": atoms,
        "bonds": [],
        "properties": {},
    }


def parse_small_molecule(
    text: str,
    fmt: str = "auto",
    source_label: str = "direct-input",
) -> dict[str, Any]:
    """Parse SDF, MOL, MOL2, or XYZ content into a unified structure dictionary."""
    if not text or not isinstance(text, str) or not text.strip():
        raise SmallMoleculeParseError("Small-molecule coordinate content is empty.")
    if "\x00" in text:
        raise SmallMoleculeParseError("Small-molecule file contains null bytes.")
    if len(text.encode("utf-8")) > MAX_SMALL_MOL_BYTES:
        raise SmallMoleculeParseError(
            f"File exceeds maximum allowed size ({MAX_SMALL_MOL_BYTES // (1024 * 1024)} MB)."
        )

    detected = (fmt or "auto").strip().lower()
    if detected == "auto":
        detected = detect_structure_format(text, source_label)
    if detected in ("sdf", "sd"):
        parsed = _parse_sdf_or_mol(text, "sdf")
    elif detected == "mol":
        parsed = _parse_sdf_or_mol(text, "mol")
    elif detected == "mol2":
        parsed = _parse_mol2(text)
    elif detected == "xyz":
        parsed = _parse_xyz(text)
    else:
        raise SmallMoleculeParseError(f"Unsupported small-molecule format '{fmt}'. Expected sdf, mol, mol2, or xyz.")

    atoms = parsed["atoms"]
    bonds = parsed["bonds"]
    el_counts = dict(Counter(a["element"] for a in atoms))
    formula = _hill_formula(el_counts)
    bounds = _compute_bounds(atoms)
    render_hint = "ball_and_stick" if bonds or len(atoms) > 1 else "sphere"

    warnings: list[str] = []
    if parsed["format"] == "xyz":
        warnings.append("XYZ format contains coordinates only (no explicit bond orders); viewer infers connectivity by distance.")
    if parsed["record_count"] > 1:
        warnings.append(f"Multi-record SDF detected ({parsed['record_count']} records); parsed the first molecule.")

    return {
        "format": parsed["format"],
        "version": parsed["version"],
        "pdb_id": None,
        "title": parsed["title"],
        "classification": "small_molecule",
        "experimental_method": None,
        "resolution_angstrom": None,
        "atom_count": len(atoms),
        "hetatm_count": len(atoms),
        "bond_count": len(bonds),
        "water_count": 0,
        "record_count": parsed["record_count"],
        "element_counts": el_counts,
        "molecular_formula": formula,
        "bounds": bounds,
        "properties": parsed["properties"],
        "chains": [],
        "ligands": [
            {
                "name": parsed["title"][:20],
                "chain_id": "A",
                "resseq": 1,
                "icode": "",
                "atom_count": len(atoms),
                "is_ion": False,
            }
        ],
        "disulfide_bonds": [],
        "atoms": atoms[:5000],
        "atoms_truncated": len(atoms) > 5000,
        "bonds": bonds[:10000],
        "molecule_types": ["small_molecule"],
        "has_protein": False,
        "has_dna": False,
        "has_rna": False,
        "has_hybrid": False,
        "has_small_molecule": True,
        "has_full_backbone": False,
        "render_hint": render_hint,
        "warnings": warnings,
        "provenance": {
            "source_type": "parsed_from_file",
            "origin_tag": "parsed_from_file",
            "source": source_label,
            "format": parsed["format"],
            "parser": f"SUTRA v{SUTRA_VERSION} structure.small_molecule",
            "parsed_at_utc": datetime.now(timezone.utc).isoformat(),
            "limitations": (
                "Parses coordinates, element symbols, and explicit bond tables only; "
                "does not compute conformers, partial charges, or force-field energies."
            ),
        },
    }
