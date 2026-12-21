"""Non-destructive structure editing and geometric measurement helpers for SŪTRA.

Pure-Python module (zero FastAPI/UI dependency). Every edited output returns
a NEW coordinate text leaving the original untouched, and is explicitly tagged
``provenance.source_type = "locally_edited"``.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Optional

from core.version import SUTRA_VERSION
from structure.parser import WATER_RESNAMES, parse_structure
from structure.small_molecule import detect_structure_format, parse_small_molecule

LOCAL_EDIT_NOTICE = (
    "Local edits are computational modifications, not experimentally solved coordinates. "
    "The original input structure is preserved untouched."
)


class StructureEditError(ValueError):
    """Raised when a requested edit or measurement cannot be performed."""


def _point_tuple(atom: dict[str, Any] | list[float] | tuple[float, float, float]) -> tuple[float, float, float]:
    if isinstance(atom, dict):
        return (float(atom["x"]), float(atom["y"]), float(atom["z"]))
    if isinstance(atom, (list, tuple)) and len(atom) == 3:
        return (float(atom[0]), float(atom[1]), float(atom[2]))
    raise StructureEditError("Atom coordinate must be a dict with x/y/z or a 3-element coordinate list.")


def calculate_distance(atom_a: dict[str, Any] | list[float], atom_b: dict[str, Any] | list[float]) -> dict[str, Any]:
    """Calculate Euclidean distance (in Ångströms) between any two atoms."""
    ax, ay, az = _point_tuple(atom_a)
    bx, by, bz = _point_tuple(atom_b)
    dx, dy, dz = bx - ax, by - ay, bz - az
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    return {
        "distance_angstrom": round(dist, 4),
        "delta": {"dx": round(dx, 4), "dy": round(dy, 4), "dz": round(dz, 4)},
        "unit": "Å",
        "provenance": {
            "source_type": "computed",
            "method": "Euclidean distance between reported atomic coordinates.",
        },
    }


def calculate_angle(
    atom_a: dict[str, Any] | list[float],
    atom_b: dict[str, Any] | list[float],
    atom_c: dict[str, Any] | list[float],
) -> dict[str, Any]:
    """Calculate angle A-B-C (vertex at B) in degrees from three atomic coordinates."""
    ax, ay, az = _point_tuple(atom_a)
    bx, by, bz = _point_tuple(atom_b)
    cx, cy, cz = _point_tuple(atom_c)
    v1 = (ax - bx, ay - by, az - bz)
    v2 = (cx - bx, cy - by, cz - bz)
    n1 = math.sqrt(sum(c * c for c in v1))
    n2 = math.sqrt(sum(c * c for c in v2))
    if n1 == 0.0 or n2 == 0.0:
        raise StructureEditError("Cannot compute angle with coincident atoms (zero-length vector).")
    dot = sum(v1[i] * v2[i] for i in range(3))
    cos_theta = max(-1.0, min(1.0, dot / (n1 * n2)))
    angle_deg = math.degrees(math.acos(cos_theta))
    return {
        "angle_degrees": round(angle_deg, 3),
        "unit": "deg",
        "vertex": "atom_b",
        "provenance": {
            "source_type": "computed",
            "method": "Vector dot-product angle A-B-C from reported atomic coordinates.",
        },
    }


def _edit_pdb_text(
    text: str,
    remove_waters: bool,
    remove_ligands: set[str],
    remove_all_hetatm: bool,
    keep_chains: Optional[set[str]],
    rename_chains: dict[str, str],
    annotations: list[dict[str, Any]],
) -> tuple[str, int, int, list[str]]:
    ops: list[str] = []
    if remove_waters:
        ops.append("remove_waters")
    if remove_all_hetatm:
        ops.append("remove_all_hetatm")
    elif remove_ligands:
        ops.append(f"remove_ligands:{','.join(sorted(remove_ligands))}")
    if keep_chains is not None:
        ops.append(f"keep_chains:{','.join(sorted(keep_chains))}")
    if rename_chains:
        ops.append(f"rename_chains:{','.join(f'{k}->{v}' for k, v in sorted(rename_chains.items()))}")
    if annotations:
        ops.append(f"annotations:{len(annotations)}")

    header_remarks = [
        "REMARK 999 SUTRA LOCALLY EDITED STRUCTURE",
        f"REMARK 999 NOTICE: {LOCAL_EDIT_NOTICE}",
    ]
    for ann in annotations[:25]:
        label = str(ann.get("label") or ann.get("text") or "").replace("\n", " ").strip()[:60]
        target = str(ann.get("target") or "").replace("\n", " ").strip()[:20]
        if label:
            header_remarks.append(f"REMARK 999 NOTE {target}: {label}" if target else f"REMARK 999 NOTE: {label}")

    out_lines: list[str] = []
    kept = 0
    removed = 0
    inserted_remarks = False

    for line in text.splitlines():
        rec = line[:6].strip()
        if not inserted_remarks and rec in ("ATOM", "HETATM", "MODEL", "TER"):
            out_lines.extend(header_remarks)
            inserted_remarks = True

        if rec in ("ATOM", "HETATM"):
            resname = line[17:20].strip().upper()
            chain = line[21:22].strip() or "A"

            drop = False
            if rec == "HETATM":
                if remove_all_hetatm:
                    drop = True
                elif remove_waters and resname in WATER_RESNAMES:
                    drop = True
                elif remove_ligands and resname in remove_ligands:
                    drop = True
            if keep_chains is not None and chain not in keep_chains:
                drop = True

            if drop:
                removed += 1
                continue

            if chain in rename_chains and len(line) >= 22:
                new_ch = rename_chains[chain][0]
                line = f"{line[:21]}{new_ch}{line[22:]}"
            out_lines.append(line)
            kept += 1
        elif rec == "TER" and len(line) >= 22:
            chain = line[21:22].strip() or "A"
            if keep_chains is not None and chain not in keep_chains:
                continue
            if chain in rename_chains:
                line = f"{line[:21]}{rename_chains[chain][0]}{line[22:]}"
            out_lines.append(line)
        else:
            out_lines.append(line)

    if not inserted_remarks:
        out_lines = header_remarks + out_lines

    return "\n".join(out_lines) + "\n", kept, removed, ops


def _edit_mmcif_text(
    text: str,
    remove_waters: bool,
    remove_ligands: set[str],
    remove_all_hetatm: bool,
    keep_chains: Optional[set[str]],
    rename_chains: dict[str, str],
    annotations: list[dict[str, Any]],
) -> tuple[str, int, int, list[str]]:
    ops: list[str] = []
    if remove_waters:
        ops.append("remove_waters")
    if remove_all_hetatm:
        ops.append("remove_all_hetatm")
    elif remove_ligands:
        ops.append(f"remove_ligands:{','.join(sorted(remove_ligands))}")
    if keep_chains is not None:
        ops.append(f"keep_chains:{','.join(sorted(keep_chains))}")
    if rename_chains:
        ops.append(f"rename_chains:{','.join(f'{k}->{v}' for k, v in sorted(rename_chains.items()))}")
    if annotations:
        ops.append(f"annotations:{len(annotations)}")

    lines = text.splitlines()
    out_lines: list[str] = [
        "# SUTRA LOCALLY EDITED MMCIF",
        f"# NOTICE: {LOCAL_EDIT_NOTICE}",
    ]
    for ann in annotations[:25]:
        label = str(ann.get("label") or ann.get("text") or "").replace("\n", " ").strip()[:80]
        if label:
            out_lines.append(f"# NOTE: {label}")

    in_atom_loop = False
    headers: list[str] = []
    kept = 0
    removed = 0

    idx_group = idx_comp = idx_chain = None
    for raw in lines:
        s = raw.strip()
        if s == "loop_":
            in_atom_loop = False
            headers = []
            idx_group = idx_comp = idx_chain = None
            out_lines.append(raw)
            continue
        if s.startswith("_atom_site."):
            in_atom_loop = True
            headers.append(s)
            if s == "_atom_site.group_PDB":
                idx_group = len(headers) - 1
            elif s in ("_atom_site.auth_comp_id", "_atom_site.label_comp_id") and idx_comp is None:
                idx_comp = len(headers) - 1
            elif s == "_atom_site.auth_asym_id":
                idx_chain = len(headers) - 1
            elif s == "_atom_site.label_asym_id" and idx_chain is None:
                idx_chain = len(headers) - 1
            out_lines.append(raw)
            continue
        if in_atom_loop and (s.startswith("_") or s == "#" or not s):
            in_atom_loop = False
            out_lines.append(raw)
            continue
        if in_atom_loop and headers:
            tokens = s.split()
            if len(tokens) < len(headers):
                out_lines.append(raw)
                continue
            group = tokens[idx_group].upper() if idx_group is not None else "ATOM"
            comp = tokens[idx_comp].upper() if idx_comp is not None else ""
            chain = tokens[idx_chain] if idx_chain is not None else "A"

            drop = False
            if group == "HETATM":
                if remove_all_hetatm:
                    drop = True
                elif remove_waters and comp in WATER_RESNAMES:
                    drop = True
                elif remove_ligands and comp in remove_ligands:
                    drop = True
            if keep_chains is not None and chain not in keep_chains:
                drop = True

            if drop:
                removed += 1
                continue
            if idx_chain is not None and chain in rename_chains:
                tokens[idx_chain] = rename_chains[chain]
                raw = " ".join(tokens)
            out_lines.append(raw)
            kept += 1
        else:
            out_lines.append(raw)

    return "\n".join(out_lines) + "\n", kept, removed, ops


def apply_structure_edits(
    text: str,
    fmt: str = "auto",
    source_label: str = "direct-input",
    remove_waters: bool = False,
    remove_ligands: Optional[list[str]] = None,
    remove_all_hetatm: bool = False,
    keep_chains: Optional[list[str]] = None,
    rename_chains: Optional[dict[str, str]] = None,
    annotations: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Apply non-destructive edits and return new text + re-parsed metadata."""
    if not text or not text.strip():
        raise StructureEditError("Structure content cannot be empty.")

    detected = (fmt or "auto").strip().lower()
    if detected == "auto":
        detected = detect_structure_format(text, source_label)
    if detected == "cif":
        detected = "mmcif"

    lig_set = {x.strip().upper() for x in (remove_ligands or []) if x and x.strip()}
    chain_set = {x.strip() for x in keep_chains if x and x.strip()} if keep_chains is not None else None
    rename_map = {
        str(k).strip(): str(v).strip()
        for k, v in (rename_chains or {}).items()
        if str(k).strip() and str(v).strip()
    }
    ann_list = [a for a in (annotations or []) if isinstance(a, dict)]

    if detected == "pdb":
        edited_text, kept, removed, ops = _edit_pdb_text(
            text, remove_waters, lig_set, remove_all_hetatm, chain_set, rename_map, ann_list
        )
        reparsed = parse_structure(edited_text, fmt="pdb", source_label=f"edited:{source_label}").to_dict()
    elif detected == "mmcif":
        edited_text, kept, removed, ops = _edit_mmcif_text(
            text, remove_waters, lig_set, remove_all_hetatm, chain_set, rename_map, ann_list
        )
        reparsed = parse_structure(edited_text, fmt="mmcif", source_label=f"edited:{source_label}").to_dict()
    elif detected in ("sdf", "mol", "mol2", "xyz"):
        ops = [f"annotations:{len(ann_list)}"] if ann_list else ["copy_preserved"]
        edited_text = text
        reparsed = parse_small_molecule(edited_text, fmt=detected, source_label=f"edited:{source_label}")
        kept = reparsed["atom_count"]
        removed = 0
    else:
        raise StructureEditError(f"Unsupported format '{fmt}' for structure editing.")

    if kept == 0:
        raise StructureEditError("Requested edits would remove every atom from the structure.")

    provenance = {
        "source_type": "locally_edited",
        "origin_tag": "locally_edited",
        "source": source_label,
        "format": detected,
        "editor": f"SUTRA v{SUTRA_VERSION} structure.editor",
        "edited_at_utc": datetime.now(timezone.utc).isoformat(),
        "operations_applied": ops,
        "notice": LOCAL_EDIT_NOTICE,
    }
    reparsed["provenance"] = {**reparsed.get("provenance", {}), **provenance}

    return {
        "format": detected,
        "edited_text": edited_text,
        "operations_applied": ops,
        "kept_atoms": kept,
        "removed_atoms": removed,
        "annotations": ann_list,
        "parsed_structure": reparsed,
        "provenance": provenance,
    }
