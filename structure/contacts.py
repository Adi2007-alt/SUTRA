"""Pure-Python 3D binding-pocket / ligand heavy-atom contact inspector.

Computes exact Euclidean heavy-atom distances between a chosen target
(ligand/HETATM, residue, or chain) and surrounding atoms in a PDB/mmCIF structure.

Uses vectorized ``numpy`` distance matrices when available, with a pure-Python
fallback. All outputs carry ``evidence_type="geometric_contact_estimate"`` and
explicitly disclaim binding affinity, docking, or QM hydrogen-bond calculations.
"""

from __future__ import annotations

import math
from typing import Any, Optional

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from structure.parser import (
    MAX_STRUCTURE_ATOMS,
    MAX_STRUCTURE_BYTES,
    WATER_RESNAMES,
    StructureParseError,
    _detect_format,
    _format_res_label,
    _infer_element,
    _tokenize_mmcif,
)

DEFAULT_CONTACT_CUTOFF = 4.5
MIN_CONTACT_CUTOFF = 1.5
MAX_CONTACT_CUTOFF = 8.0
EVIDENCE_TYPE = "geometric_contact_estimate"


def _extract_pdb_atoms(text: str, include_waters: bool = False) -> list[dict[str, Any]]:
    atoms: list[dict[str, Any]] = []
    seen_model = False
    for line in text.splitlines():
        rec = line[:6].strip()
        if rec == "MODEL":
            if seen_model:
                break
            seen_model = True
            continue
        if rec == "ENDMDL" and seen_model:
            break
        if rec not in ("ATOM", "HETATM") or len(line) < 54:
            continue
        altloc = line[16:17].strip()
        if altloc and altloc != "A":
            continue
        atom_name = line[12:16].strip()
        resname = line[17:20].strip().upper()
        if not include_waters and resname in WATER_RESNAMES:
            continue
        chain_id = line[21:22].strip() or "_"
        try:
            resseq = int(line[22:26].strip())
            x = float(line[30:38].strip())
            y = float(line[38:46].strip())
            z = float(line[46:54].strip())
        except ValueError:
            continue
        icode = line[26:27].strip()
        explicit_el = line[76:78].strip() if len(line) >= 78 else ""
        element = _infer_element(atom_name, explicit_el)
        # Skip hydrogens for heavy-atom contact calculation
        if element.upper() in ("H", "D"):
            continue
        atoms.append({
            "record_type": rec,
            "atom_name": atom_name,
            "element": element,
            "resname": resname,
            "chain": chain_id,
            "resseq": resseq,
            "icode": icode,
            "res_label": _format_res_label(resseq, icode),
            "x": x,
            "y": y,
            "z": z,
        })
        if len(atoms) >= MAX_STRUCTURE_ATOMS:
            break
    return atoms


def _extract_mmcif_atoms(text: str, include_waters: bool = False) -> list[dict[str, Any]]:
    tokens = _tokenize_mmcif(text)
    atoms: list[dict[str, Any]] = []
    i = 0
    n = len(tokens)
    while i < n:
        if tokens[i] == "loop_":
            i += 1
            headers: list[str] = []
            while i < n and tokens[i].startswith("_"):
                headers.append(tokens[i])
                i += 1
            if headers and any(h.startswith("_atom_site.") for h in headers):
                ncols = len(headers)
                idx = {h: pos for pos, h in enumerate(headers)}
                g_rec = idx.get("_atom_site.group_PDB")
                g_atom = idx.get("_atom_site.label_atom_id", idx.get("_atom_site.auth_atom_id"))
                g_alt = idx.get("_atom_site.label_alt_id")
                g_comp = idx.get("_atom_site.auth_comp_id", idx.get("_atom_site.label_comp_id"))
                g_asym = idx.get("_atom_site.auth_asym_id", idx.get("_atom_site.label_asym_id"))
                g_seq = idx.get("_atom_site.auth_seq_id", idx.get("_atom_site.label_seq_id"))
                g_ins = idx.get("_atom_site.pdbx_PDB_ins_code")
                g_el = idx.get("_atom_site.type_symbol")
                g_x = idx.get("_atom_site.Cartn_x")
                g_y = idx.get("_atom_site.Cartn_y")
                g_z = idx.get("_atom_site.Cartn_z")
                g_model = idx.get("_atom_site.pdbx_PDB_model_num")
                first_model: Optional[str] = None
                while i + ncols <= n and not tokens[i].startswith(("_", "loop_", "data_")):
                    row = tokens[i : i + ncols]
                    i += ncols
                    if g_model is not None:
                        mod = row[g_model]
                        if first_model is None:
                            first_model = mod
                        elif mod != first_model:
                            continue
                    alt = row[g_alt] if g_alt is not None else "."
                    if alt not in (".", "?", "", "A"):
                        continue
                    if None in (g_x, g_y, g_z, g_comp, g_asym, g_seq):
                        continue
                    resname = row[g_comp].upper()  # type: ignore[index]
                    if not include_waters and resname in WATER_RESNAMES:
                        continue
                    rec = row[g_rec].upper() if g_rec is not None else "ATOM"
                    atom_name = row[g_atom] if g_atom is not None else "C"
                    chain_id = row[g_asym] if row[g_asym] not in (".", "?") else "_"  # type: ignore[index]
                    ins = row[g_ins] if g_ins is not None and row[g_ins] not in (".", "?") else ""
                    el = _infer_element(atom_name, row[g_el] if g_el is not None else "")
                    if el.upper() in ("H", "D"):
                        continue
                    try:
                        resseq = int(row[g_seq])  # type: ignore[index]
                        x = float(row[g_x])  # type: ignore[index]
                        y = float(row[g_y])  # type: ignore[index]
                        z = float(row[g_z])  # type: ignore[index]
                    except ValueError:
                        continue
                    atoms.append({
                        "record_type": rec,
                        "atom_name": atom_name,
                        "element": el,
                        "resname": resname,
                        "chain": chain_id,
                        "resseq": resseq,
                        "icode": ins,
                        "res_label": _format_res_label(resseq, ins),
                        "x": x,
                        "y": y,
                        "z": z,
                    })
                    if len(atoms) >= MAX_STRUCTURE_ATOMS:
                        return atoms
                break
        else:
            i += 1
    return atoms


def extract_heavy_atoms(
    text: str,
    fmt: Optional[str] = None,
    include_waters: bool = False,
) -> tuple[str, list[dict[str, Any]]]:
    """Extract all heavy atoms (model 1, primary altloc) from PDB or mmCIF text."""
    if not isinstance(text, str) or not text.strip():
        raise StructureParseError("Structure content must be a non-empty string.")
    if "\x00" in text:
        raise StructureParseError("Structure content contains null bytes.")
    if len(text.encode("utf-8")) > MAX_STRUCTURE_BYTES:
        raise StructureParseError("Structure exceeds maximum allowed size.")
    detected = (fmt or "").strip().lower()
    if not detected or detected == "auto":
        detected = _detect_format(text)
    if detected in ("cif", "mmcif"):
        return "mmcif", _extract_mmcif_atoms(text, include_waters=include_waters)
    if detected in ("pdb", "ent"):
        return "pdb", _extract_pdb_atoms(text, include_waters=include_waters)
    raise StructureParseError(f"Unsupported structure format '{fmt}'.")


def _summarize_targets(atoms: list[dict[str, Any]]) -> dict[str, Any]:
    ligands: dict[tuple[str, str, int, str], int] = {}
    chains: set[str] = set()
    for a in atoms:
        chains.add(a["chain"])
        if a["record_type"] == "HETATM" and a["resname"] not in WATER_RESNAMES:
            key = (a["resname"], a["chain"], a["resseq"], a["icode"])
            ligands[key] = ligands.get(key, 0) + 1
    return {
        "chains": sorted(chains),
        "ligands": [
            {
                "resname": k[0],
                "chain": k[1],
                "resseq": k[2],
                "res_label": _format_res_label(k[2], k[3]),
                "heavy_atoms": cnt,
            }
            for k, cnt in sorted(ligands.items())
        ],
    }


def compute_structure_contacts(
    structure_text: str,
    target_resname: Optional[str] = None,
    target_chain: Optional[str] = None,
    target_resseq: Optional[int] = None,
    cutoff_angstrom: float = DEFAULT_CONTACT_CUTOFF,
    fmt: Optional[str] = None,
    include_waters: bool = False,
    max_pairs: int = 200,
) -> dict[str, Any]:
    """Compute exact Euclidean heavy-atom contacts around a ligand, residue, or chain."""
    try:
        cutoff = float(cutoff_angstrom)
    except (TypeError, ValueError) as exc:
        raise ValueError("cutoff_angstrom must be a numeric value between 1.5 and 8.0.") from exc
    if not math.isfinite(cutoff) or cutoff < MIN_CONTACT_CUTOFF or cutoff > MAX_CONTACT_CUTOFF:
        raise ValueError(
            f"cutoff_angstrom must be between {MIN_CONTACT_CUTOFF} and {MAX_CONTACT_CUTOFF} Å (got {cutoff_angstrom})."
        )

    detected_fmt, atoms = extract_heavy_atoms(structure_text, fmt=fmt, include_waters=include_waters)
    if not atoms:
        raise StructureParseError("No heavy-atom coordinates found in structure input.")

    available = _summarize_targets(atoms)
    t_resname = target_resname.strip().upper() if target_resname else None
    t_chain = target_chain.strip() if target_chain else None
    t_resseq = int(target_resseq) if target_resseq is not None else None

    if t_resname is None and t_chain is None and t_resseq is None:
        # Auto-pick first ligand if available, otherwise return error explaining selection
        if available["ligands"]:
            first = available["ligands"][0]
            t_resname = first["resname"]
            t_chain = first["chain"]
            t_resseq = first["resseq"]
        else:
            raise ValueError("Specify target_resname, target_chain, or target_resseq (no HETATM ligands found).")

    def _is_target(atom: dict[str, Any]) -> bool:
        if t_resname is not None and atom["resname"] != t_resname:
            return False
        if t_chain is not None and atom["chain"] != t_chain:
            return False
        if t_resseq is not None and atom["resseq"] != t_resseq:
            return False
        return True

    target_atoms = [a for a in atoms if _is_target(a)]
    if not target_atoms:
        raise ValueError(
            f"No heavy atoms matched target (resname={t_resname}, chain={t_chain}, resseq={t_resseq})."
        )
    env_atoms = [a for a in atoms if not _is_target(a)]
    if not env_atoms:
        return {
            "schema_version": "1.0",
            "format": detected_fmt,
            "evidence_type": EVIDENCE_TYPE,
            "disclaimer": (
                "Purely geometric heavy-atom Euclidean distance calculation. "
                "Does NOT represent binding affinity, docking energy, or quantum-mechanical hydrogen bonding."
            ),
            "target": {"resname": t_resname, "chain": t_chain, "resseq": t_resseq, "heavy_atom_count": len(target_atoms)},
            "cutoff_angstrom": cutoff,
            "available_targets": available,
            "contacting_residues": [],
            "contacting_residue_count": 0,
            "closest_atom_pairs": [],
            "total_contact_pairs": 0,
            "distance_stats": None,
        }

    # Exact pairwise Euclidean distances
    pairs: list[tuple[float, int, int]] = []
    if np is not None:
        t_coords = np.array([[a["x"], a["y"], a["z"]] for a in target_atoms], dtype=np.float64)
        e_coords = np.array([[a["x"], a["y"], a["z"]] for a in env_atoms], dtype=np.float64)
        # Process in chunks to keep peak memory tiny on large structures
        chunk_size = 512
        cut2 = cutoff * cutoff
        for start in range(0, len(e_coords), chunk_size):
            e_chunk = e_coords[start : start + chunk_size]
            diff = t_coords[:, None, :] - e_chunk[None, :, :]
            dist2 = np.sum(diff * diff, axis=2)
            ti_idx, ei_idx = np.where(dist2 <= cut2)
            for ti, ei in zip(ti_idx.tolist(), ei_idx.tolist()):
                pairs.append((float(math.sqrt(dist2[ti, ei])), ti, start + ei))
    else:  # pragma: no cover
        cut2 = cutoff * cutoff
        for ti, ta in enumerate(target_atoms):
            tx, ty, tz = ta["x"], ta["y"], ta["z"]
            for ei, ea in enumerate(env_atoms):
                dx = tx - ea["x"]
                dy = ty - ea["y"]
                dz = tz - ea["z"]
                d2 = dx * dx + dy * dy + dz * dz
                if d2 <= cut2:
                    pairs.append((math.sqrt(d2), ti, ei))

    pairs.sort(key=lambda item: item[0])

    residue_map: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    all_dists = [p[0] for p in pairs]
    for dist, ti, ei in pairs:
        ta = target_atoms[ti]
        ea = env_atoms[ei]
        rkey = (ea["chain"], ea["resseq"], ea["icode"], ea["resname"])
        entry = residue_map.get(rkey)
        if entry is None:
            residue_map[rkey] = {
                "chain": ea["chain"],
                "resseq": ea["resseq"],
                "res_label": ea["res_label"],
                "resname": ea["resname"],
                "record_type": ea["record_type"],
                "min_distance_angstrom": round(dist, 3),
                "contact_atom_pair_count": 1,
                "closest_target_atom": ta["atom_name"],
                "closest_env_atom": ea["atom_name"],
                "closest_target_element": ta["element"],
                "closest_env_element": ea["element"],
            }
        else:
            entry["contact_atom_pair_count"] += 1

    contacting_residues = sorted(residue_map.values(), key=lambda r: (r["min_distance_angstrom"], r["chain"], r["resseq"]))

    closest_pairs = [
        {
            "distance_angstrom": round(dist, 3),
            "target": {
                "chain": target_atoms[ti]["chain"],
                "resname": target_atoms[ti]["resname"],
                "resseq": target_atoms[ti]["resseq"],
                "atom_name": target_atoms[ti]["atom_name"],
                "element": target_atoms[ti]["element"],
            },
            "contact": {
                "chain": env_atoms[ei]["chain"],
                "resname": env_atoms[ei]["resname"],
                "resseq": env_atoms[ei]["resseq"],
                "atom_name": env_atoms[ei]["atom_name"],
                "element": env_atoms[ei]["element"],
            },
        }
        for dist, ti, ei in pairs[: max(1, min(1000, int(max_pairs)))]
    ]

    distance_stats: Optional[dict[str, float]] = None
    if all_dists:
        s_dists = sorted(all_dists)
        mid = len(s_dists) // 2
        median = s_dists[mid] if len(s_dists) % 2 == 1 else (s_dists[mid - 1] + s_dists[mid]) / 2.0
        distance_stats = {
            "min": round(s_dists[0], 3),
            "max": round(s_dists[-1], 3),
            "mean": round(sum(s_dists) / len(s_dists), 3),
            "median": round(median, 3),
        }

    return {
        "schema_version": "1.0",
        "format": detected_fmt,
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": (
            "Purely geometric heavy-atom Euclidean distance calculation. "
            "Does NOT represent binding affinity, docking energy, or quantum-mechanical hydrogen bonding."
        ),
        "target": {
            "resname": t_resname,
            "chain": t_chain,
            "resseq": t_resseq,
            "heavy_atom_count": len(target_atoms),
        },
        "cutoff_angstrom": cutoff,
        "available_targets": available,
        "contacting_residues": contacting_residues,
        "contacting_residue_count": len(contacting_residues),
        "closest_atom_pairs": closest_pairs,
        "total_contact_pairs": len(pairs),
        "distance_stats": distance_stats,
    }
