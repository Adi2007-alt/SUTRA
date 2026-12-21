"""Pure-Python Universal Compare engine for DNA, RNA, Protein, Molecule & 3D Structure.

Zero FastAPI/Starlette/Uvicorn dependencies. Reuses existing SUTRA engines
(``comparison.alignment``, ``comparison.sequence_compare``, ``dna.composition``,
``dna.statistics``, ``protein.properties``, ``structure.small_molecule``,
``structure.parser``) and returns a uniform schema-v1 comparison envelope with
SHA-256 input hashes, explicit assumptions, limitations, and provenance.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Optional

from comparison.alignment import MAX_ALIGNMENT_LENGTH, align_sequences
from comparison.sequence_compare import compare_sequences, compare_sequences_positional
from core.sequence import VALID_DNA_CHARACTERS, Sequence
from core.version import SUTRA_VERSION
from dna.composition import at_content, gc_content
from dna.statistics import melting_temp_estimate
from protein.chemistry import AMINO_ACID_CHEMISTRY
from protein.properties import analyze_protein_properties
from structure.parser import StructureInfo, StructureParseError, parse_structure
from structure.small_molecule import (
    SmallMoleculeParseError,
    detect_structure_format,
    parse_small_molecule,
)

try:
    import numpy as np  # type: ignore[import-untyped]
    _HAS_NUMPY = True
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]
    _HAS_NUMPY = False

SCHEMA_VERSION = 1
MAX_UNIVERSAL_INPUT_BYTES = 5 * 1024 * 1024  # 5 MB per side
VALID_ENTITY_TYPES = frozenset({"dna", "rna", "protein", "molecule", "structure"})
VALID_RNA_CHARACTERS = frozenset({"A", "U", "G", "C", "R", "Y", "S", "W", "K", "M", "B", "D", "H", "V", "N"})

# Standard IUPAC average atomic weights (g/mol) for approximate small-molecule MW estimation.
STANDARD_ATOMIC_WEIGHTS: dict[str, float] = {
    "H": 1.008, "HE": 4.0026, "LI": 6.94, "BE": 9.0122, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "NE": 20.180, "NA": 22.990, "MG": 24.305,
    "AL": 26.982, "SI": 28.085, "P": 30.974, "S": 32.06, "CL": 35.45, "AR": 39.948,
    "K": 39.098, "CA": 40.078, "SC": 44.956, "TI": 47.867, "V": 50.942, "CR": 51.996,
    "MN": 54.938, "FE": 55.845, "CO": 58.933, "NI": 58.693, "CU": 63.546, "ZN": 65.38,
    "GA": 69.723, "GE": 72.630, "AS": 74.922, "SE": 78.971, "BR": 79.904, "KR": 83.798,
    "I": 126.90, "AG": 107.87, "PT": 195.08, "AU": 196.97, "HG": 200.59, "PB": 207.2,
}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _guard_input_size(raw: str, label: str) -> str:
    if raw is None or not isinstance(raw, str):
        raise ValueError(f"{label} must be a non-empty text string.")
    if len(raw.encode("utf-8")) > MAX_UNIVERSAL_INPUT_BYTES:
        raise ValueError(
            f"{label} exceeds maximum allowed size ({MAX_UNIVERSAL_INPUT_BYTES // (1024 * 1024)} MB)."
        )
    if not raw.strip():
        raise ValueError(f"{label} is empty.")
    return raw


def _strip_fasta_if_present(raw: str, default_id: str) -> tuple[str, str]:
    """Return (record_id, concatenated_sequence) supporting raw text or FASTA."""
    lines = raw.strip().splitlines()
    if lines and lines[0].lstrip().startswith(">"):
        header = lines[0].lstrip()[1:].strip()
        rec_id = (header.split()[0] if header else default_id) or default_id
        seq_parts = []
        for ln in lines[1:]:
            s = ln.strip()
            if s.startswith(">"):
                break
            seq_parts.append(s)
        return rec_id, "".join(seq_parts).replace(" ", "").upper()
    return default_id, "".join(raw.split()).upper()


def _build_envelope(
    entity_type: str,
    method: str,
    parameters: dict[str, Any],
    input_a: dict[str, Any],
    input_b: dict[str, Any],
    summary_deltas: dict[str, Any],
    shared: dict[str, Any],
    differences: dict[str, Any],
    alignment_or_mapping: Any,
    assumptions: list[str],
    limitations: str,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "entity_type": entity_type,
        "method": method,
        "parameters": parameters,
        "inputs": {"a": input_a, "b": input_b},
        "summary_deltas": summary_deltas,
        "shared": shared,
        "differences": differences,
        "alignment_or_mapping": alignment_or_mapping,
        "assumptions": assumptions,
        "limitations": limitations,
        "provenance": {
            "source_type": "computed",
            "sutra_version": SUTRA_VERSION,
            "computed_at_utc": datetime.now(timezone.utc).isoformat(),
        },
    }


def _round_delta(b: Optional[float], a: Optional[float], digits: int = 4) -> Optional[float]:
    if a is None or b is None:
        return None
    if not (math.isfinite(a) and math.isfinite(b)):
        return None
    return round(b - a, digits)


def _compare_dna(
    raw_a: str,
    raw_b: str,
    id_a: str,
    id_b: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    parsed_id_a, seq_a = _strip_fasta_if_present(raw_a, id_a)
    parsed_id_b, seq_b = _strip_fasta_if_present(raw_b, id_b)
    if not seq_a or not seq_b:
        raise ValueError("Both DNA sequences must be non-empty.")

    inv_a = sorted({c for c in seq_a if c not in VALID_DNA_CHARACTERS})
    inv_b = sorted({c for c in seq_b if c not in VALID_DNA_CHARACTERS})
    if inv_a:
        raise ValueError(f"Sequence A contains invalid DNA character(s): {', '.join(inv_a)}.")
    if inv_b:
        raise ValueError(f"Sequence B contains invalid DNA character(s): {', '.join(inv_b)}.")

    mode = str(params.get("mode") or "global").lower()
    if mode not in ("global", "local", "positional"):
        raise ValueError("DNA comparison mode must be 'global', 'local', or 'positional'.")

    so_a = Sequence(id=parsed_id_a, description="", seq=seq_a, source="universal_compare")
    so_b = Sequence(id=parsed_id_b, description="", seq=seq_b, source="universal_compare")

    gc_a, gc_b = round(gc_content(so_a), 2), round(gc_content(so_b), 2)
    at_a, at_b = round(at_content(so_a), 2), round(at_content(so_b), 2)
    amb_a, amb_b = so_a.ambiguous_base_count(), so_b.ambiguous_base_count()
    tm_a, tm_b = round(melting_temp_estimate(so_a), 2), round(melting_temp_estimate(so_b), 2)

    assumptions = [
        "DNA inputs are normalized to uppercase with whitespace removed.",
        "Tm estimates use the basic Wallace rule (4*(G+C) + 2*(A+T)), accurate only for short oligos (~<20 nt).",
    ]

    if mode == "positional":
        summary = compare_sequences(seq_a, seq_b)
        pos_detail = compare_sequences_positional(seq_a, seq_b) if summary.compared_length <= 2000 else None
        method = "positional_overlap"
        assumptions.append("Positional comparison aligns index 0..min(len_a, len_b)-1 without introducing gaps.")
        alignment_or_mapping: Any = {
            "mode": "positional",
            "compared_length": summary.compared_length,
            "matches": summary.matches,
            "mismatches": summary.mismatches,
            "percent_identity": round(summary.percent_identity, 4),
            "positional_matches": pos_detail,
            "positional_detail_included": pos_detail is not None,
        }
        shared_info = {"matches": summary.matches, "percent_identity": round(summary.percent_identity, 4)}
        diff_info = {"mismatches": summary.mismatches, "unequal_tail_nt": abs(len(seq_a) - len(seq_b))}
        id_metric = round(summary.percent_identity, 2)
    else:
        aln = align_sequences(
            seq_a=seq_a,
            seq_b=seq_b,
            mode=mode,
            match_score=float(params.get("match_score", 2.0)),
            mismatch_score=float(params.get("mismatch_score", -1.0)),
            gap_open=float(params.get("gap_open", -5.0)),
            gap_extend=float(params.get("gap_extend", -1.0)),
            sequence_a_id=parsed_id_a,
            sequence_b_id=parsed_id_b,
        )
        method = aln["algorithm"]
        assumptions.extend(aln["provenance"]["assumptions"])
        alignment_or_mapping = aln
        shared_info = {
            "matches": aln["matches"],
            "percent_identity_aligned": aln["percent_identity_aligned"],
            "percent_identity_ungapped": aln["percent_identity_ungapped"],
        }
        diff_info = {
            "mismatches": aln["mismatches"],
            "gaps": aln["gaps"],
            "gap_opens": aln["gap_opens"],
        }
        id_metric = aln["percent_identity_aligned"]

    return _build_envelope(
        entity_type="dna",
        method=method,
        parameters={"mode": mode, **{k: v for k, v in params.items() if k in ("match_score", "mismatch_score", "gap_open", "gap_extend")}},
        input_a={"id": parsed_id_a, "length_or_size": len(seq_a), "sha256": _sha256_text(seq_a)},
        input_b={"id": parsed_id_b, "length_or_size": len(seq_b), "sha256": _sha256_text(seq_b)},
        summary_deltas={
            "length_a": len(seq_a),
            "length_b": len(seq_b),
            "length_delta": len(seq_b) - len(seq_a),
            "gc_percent_a": gc_a,
            "gc_percent_b": gc_b,
            "gc_percent_delta": _round_delta(gc_b, gc_a, 2),
            "at_percent_a": at_a,
            "at_percent_b": at_b,
            "at_percent_delta": _round_delta(at_b, at_a, 2),
            "ambiguous_a": amb_a,
            "ambiguous_b": amb_b,
            "ambiguous_delta": amb_b - amb_a,
            "tm_wallace_a_c": tm_a,
            "tm_wallace_b_c": tm_b,
            "tm_wallace_delta_c": _round_delta(tm_b, tm_a, 2),
            "percent_identity": id_metric,
        },
        shared=shared_info,
        differences=diff_info,
        alignment_or_mapping=alignment_or_mapping,
        assumptions=assumptions,
        limitations=(
            "Linear nucleotide comparison only; does not model secondary structure, "
            "nearest-neighbor salt-corrected Tm, or evolutionary substitution matrices."
        ),
    )


def _rna_composition(seq: str) -> dict[str, Any]:
    length = len(seq)
    gc = seq.count("G") + seq.count("C")
    au = seq.count("A") + seq.count("U")
    standard = gc + au
    amb = length - standard
    return {
        "length": length,
        "gc_percent": round(gc / length * 100.0, 2) if length else 0.0,
        "au_percent": round(au / length * 100.0, 2) if length else 0.0,
        "ambiguous_count": amb,
        "counts": {"A": seq.count("A"), "U": seq.count("U"), "G": seq.count("G"), "C": seq.count("C")},
    }


def _compare_rna(
    raw_a: str,
    raw_b: str,
    id_a: str,
    id_b: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    parsed_id_a, seq_a = _strip_fasta_if_present(raw_a, id_a)
    parsed_id_b, seq_b = _strip_fasta_if_present(raw_b, id_b)
    if not seq_a or not seq_b:
        raise ValueError("Both RNA sequences must be non-empty.")

    allow_dna_to_rna = bool(params.get("allow_dna_to_rna", True))
    assumptions = ["RNA inputs are normalized to uppercase with whitespace removed."]
    converted_notes: list[str] = []

    if allow_dna_to_rna:
        if "T" in seq_a:
            t_cnt = seq_a.count("T")
            seq_a = seq_a.replace("T", "U")
            converted_notes.append(f"Side A: converted {t_cnt} thymine (T) base(s) to uracil (U).")
        if "T" in seq_b:
            t_cnt = seq_b.count("T")
            seq_b = seq_b.replace("T", "U")
            converted_notes.append(f"Side B: converted {t_cnt} thymine (T) base(s) to uracil (U).")
        if converted_notes:
            assumptions.extend(converted_notes)

    inv_a = sorted({c for c in seq_a if c not in VALID_RNA_CHARACTERS})
    inv_b = sorted({c for c in seq_b if c not in VALID_RNA_CHARACTERS})
    if inv_a:
        raise ValueError(f"Sequence A contains invalid RNA character(s): {', '.join(inv_a)}.")
    if inv_b:
        raise ValueError(f"Sequence B contains invalid RNA character(s): {', '.join(inv_b)}.")

    mode = str(params.get("mode") or "global").lower()
    if mode not in ("global", "local", "positional"):
        raise ValueError("RNA comparison mode must be 'global', 'local', or 'positional'.")

    comp_a = _rna_composition(seq_a)
    comp_b = _rna_composition(seq_b)

    if mode == "positional":
        summary = compare_sequences(seq_a, seq_b)
        pos_detail = compare_sequences_positional(seq_a, seq_b) if summary.compared_length <= 2000 else None
        method = "positional_overlap"
        alignment_or_mapping: Any = {
            "mode": "positional",
            "compared_length": summary.compared_length,
            "matches": summary.matches,
            "mismatches": summary.mismatches,
            "percent_identity": round(summary.percent_identity, 4),
            "positional_matches": pos_detail,
            "positional_detail_included": pos_detail is not None,
        }
        shared_info = {"matches": summary.matches, "percent_identity": round(summary.percent_identity, 4)}
        diff_info = {"mismatches": summary.mismatches, "unequal_tail_nt": abs(len(seq_a) - len(seq_b))}
        id_metric = round(summary.percent_identity, 2)
    else:
        aln = align_sequences(
            seq_a=seq_a,
            seq_b=seq_b,
            mode=mode,
            match_score=float(params.get("match_score", 2.0)),
            mismatch_score=float(params.get("mismatch_score", -1.0)),
            gap_open=float(params.get("gap_open", -5.0)),
            gap_extend=float(params.get("gap_extend", -1.0)),
            sequence_a_id=parsed_id_a,
            sequence_b_id=parsed_id_b,
        )
        method = aln["algorithm"]
        assumptions.extend(aln["provenance"]["assumptions"])
        alignment_or_mapping = aln
        shared_info = {
            "matches": aln["matches"],
            "percent_identity_aligned": aln["percent_identity_aligned"],
            "percent_identity_ungapped": aln["percent_identity_ungapped"],
        }
        diff_info = {
            "mismatches": aln["mismatches"],
            "gaps": aln["gaps"],
            "gap_opens": aln["gap_opens"],
        }
        id_metric = aln["percent_identity_aligned"]

    return _build_envelope(
        entity_type="rna",
        method=method,
        parameters={"mode": mode, "allow_dna_to_rna": allow_dna_to_rna},
        input_a={"id": parsed_id_a, "length_or_size": len(seq_a), "sha256": _sha256_text(seq_a)},
        input_b={"id": parsed_id_b, "length_or_size": len(seq_b), "sha256": _sha256_text(seq_b)},
        summary_deltas={
            "length_a": comp_a["length"],
            "length_b": comp_b["length"],
            "length_delta": comp_b["length"] - comp_a["length"],
            "gc_percent_a": comp_a["gc_percent"],
            "gc_percent_b": comp_b["gc_percent"],
            "gc_percent_delta": _round_delta(comp_b["gc_percent"], comp_a["gc_percent"], 2),
            "au_percent_a": comp_a["au_percent"],
            "au_percent_b": comp_b["au_percent"],
            "au_percent_delta": _round_delta(comp_b["au_percent"], comp_a["au_percent"], 2),
            "ambiguous_a": comp_a["ambiguous_count"],
            "ambiguous_b": comp_b["ambiguous_count"],
            "ambiguous_delta": comp_b["ambiguous_count"] - comp_a["ambiguous_count"],
            "percent_identity": id_metric,
            "t_to_u_conversions": converted_notes,
        },
        shared=shared_info,
        differences=diff_info,
        alignment_or_mapping=alignment_or_mapping,
        assumptions=assumptions,
        limitations=(
            "Primary-sequence RNA comparison only; does not predict RNA secondary structure "
            "(stems/loops/G:U wobble pairs) or post-transcriptional RNA modifications."
        ),
    )


def _compare_protein(
    raw_a: str,
    raw_b: str,
    id_a: str,
    id_b: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    parsed_id_a, seq_a = _strip_fasta_if_present(raw_a, id_a)
    parsed_id_b, seq_b = _strip_fasta_if_present(raw_b, id_b)
    ph = float(params.get("ph", 7.4))
    mode = str(params.get("mode") or "global").lower()
    if mode not in ("global", "local"):
        raise ValueError("Protein comparison mode must be 'global' or 'local'.")

    prop_a = analyze_protein_properties(seq_a, sequence_id=parsed_id_a, source="universal_compare", ph=ph)
    prop_b = analyze_protein_properties(seq_b, sequence_id=parsed_id_b, source="universal_compare", ph=ph)
    clean_a, clean_b = prop_a["sequence"], prop_b["sequence"]

    aln = align_sequences(
        seq_a=clean_a,
        seq_b=clean_b,
        mode=mode,
        match_score=float(params.get("match_score", 2.0)),
        mismatch_score=float(params.get("mismatch_score", -1.0)),
        gap_open=float(params.get("gap_open", -5.0)),
        gap_extend=float(params.get("gap_extend", -1.0)),
        sequence_a_id=parsed_id_a,
        sequence_b_id=parsed_id_b,
    )

    # Extract residue substitutions with side-chain property-class changes
    substitutions: list[dict[str, Any]] = []
    pos_a = aln["start_a"] if aln["start_a"] > 0 else 1
    pos_b = aln["start_b"] if aln["start_b"] > 0 else 1
    for ca, cb in zip(aln["aligned_a"], aln["aligned_b"]):
        if ca != "-" and cb != "-" and ca != cb:
            cls_a = AMINO_ACID_CHEMISTRY[ca].side_chain_class if ca in AMINO_ACID_CHEMISTRY else "ambiguous"
            cls_b = AMINO_ACID_CHEMISTRY[cb].side_chain_class if cb in AMINO_ACID_CHEMISTRY else "ambiguous"
            substitutions.append({
                "pos_a": pos_a,
                "pos_b": pos_b,
                "from_aa": ca,
                "to_aa": cb,
                "from_class": cls_a,
                "to_class": cls_b,
                "class_changed": cls_a != cls_b,
            })
        if ca != "-":
            pos_a += 1
        if cb != "-":
            pos_b += 1

    cls_map_a = {c["side_chain_class"]: c["count"] for c in prop_a["class_breakdown"]}
    cls_map_b = {c["side_chain_class"]: c["count"] for c in prop_b["class_breakdown"]}
    all_classes = sorted(set(cls_map_a) | set(cls_map_b))
    class_deltas = [
        {
            "side_chain_class": cls,
            "count_a": cls_map_a.get(cls, 0),
            "count_b": cls_map_b.get(cls, 0),
            "delta": cls_map_b.get(cls, 0) - cls_map_a.get(cls, 0),
        }
        for cls in all_classes
    ]

    mw_a_da = prop_a["molecular_weight"]["average_da"]
    mw_b_da = prop_b["molecular_weight"]["average_da"]
    cys_a = prop_a["aa_counts"].get("C", 0)
    cys_b = prop_b["aa_counts"].get("C", 0)

    return _build_envelope(
        entity_type="protein",
        method=aln["algorithm"],
        parameters={"mode": mode, "ph": ph},
        input_a={"id": parsed_id_a, "length_or_size": len(clean_a), "sha256": _sha256_text(clean_a)},
        input_b={"id": parsed_id_b, "length_or_size": len(clean_b), "sha256": _sha256_text(clean_b)},
        summary_deltas={
            "length_a": prop_a["length"],
            "length_b": prop_b["length"],
            "length_delta": prop_b["length"] - prop_a["length"],
            "percent_identity": aln["percent_identity_aligned"],
            "percent_identity_ungapped": aln["percent_identity_ungapped"],
            "mw_da_a": round(mw_a_da, 2),
            "mw_da_b": round(mw_b_da, 2),
            "mw_da_delta": _round_delta(mw_b_da, mw_a_da, 2),
            "mw_kda_a": round(mw_a_da / 1000.0, 3),
            "mw_kda_b": round(mw_b_da / 1000.0, 3),
            "mw_kda_delta": _round_delta(mw_b_da / 1000.0, mw_a_da / 1000.0, 3),
            "pi_a": prop_a["isoelectric_point"],
            "pi_b": prop_b["isoelectric_point"],
            "pi_delta": _round_delta(prop_b["isoelectric_point"], prop_a["isoelectric_point"], 3),
            "net_charge_ph_a": prop_a["net_charge_at_ph"],
            "net_charge_ph_b": prop_b["net_charge_at_ph"],
            "net_charge_ph_delta": _round_delta(prop_b["net_charge_at_ph"], prop_a["net_charge_at_ph"], 4),
            "gravy_a": prop_a["gravy"],
            "gravy_b": prop_b["gravy"],
            "gravy_delta": _round_delta(prop_b["gravy"], prop_a["gravy"], 4),
            "aromaticity_a": prop_a["aromaticity"],
            "aromaticity_b": prop_b["aromaticity"],
            "aromaticity_delta": _round_delta(prop_b["aromaticity"], prop_a["aromaticity"], 4),
            "cys_count_a": cys_a,
            "cys_count_b": cys_b,
            "cys_count_delta": cys_b - cys_a,
        },
        shared={
            "matches": aln["matches"],
            "percent_identity_aligned": aln["percent_identity_aligned"],
            "percent_identity_ungapped": aln["percent_identity_ungapped"],
        },
        differences={
            "mismatches": aln["mismatches"],
            "gaps": aln["gaps"],
            "class_changed_substitutions": sum(1 for s in substitutions if s["class_changed"]),
            "total_substitutions": len(substitutions),
            "class_deltas": class_deltas,
            "substitutions": substitutions[:200],
            "substitutions_truncated": len(substitutions) > 200,
        },
        alignment_or_mapping=aln,
        assumptions=[
            "Protein alignment uses linear match/mismatch/affine-gap scoring (not BLOSUM62/PAM250).",
            f"Physicochemical deltas use unmodified linear chain estimates at pH {ph} (EMBOSS pKa constants, Kyte-Doolittle hydropathy).",
        ],
        limitations=(
            "Sequence-level comparison only; does not predict 3D structural rearrangement, "
            "folding stability (ΔΔG), post-translational modifications, or pathogenicity."
        ),
    )


def _approx_mw_from_elements(element_counts: dict[str, int]) -> tuple[Optional[float], list[str]]:
    if not element_counts:
        return None, []
    total = 0.0
    unknown: list[str] = []
    for el, count in element_counts.items():
        key = el.upper().strip()
        w = STANDARD_ATOMIC_WEIGHTS.get(key)
        if w is None:
            unknown.append(key)
        else:
            total += w * count
    return (round(total, 3) if total > 0 else None), unknown


def _parse_molecule_input(raw: str, default_id: str) -> dict[str, Any]:
    """Parse SDF/MOL/MOL2/XYZ coordinate text OR PubChem/ChEBI JSON metadata."""
    stripped = raw.strip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid molecule JSON for {default_id}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"Molecule JSON for {default_id} must be a JSON object.")
        norm = obj.get("normalized") if isinstance(obj.get("normalized"), dict) else obj
        formula = str(norm.get("molecular_formula") or norm.get("formula") or obj.get("molecular_formula") or "").strip()
        mw_val = norm.get("molecular_weight") or norm.get("mw") or obj.get("molecular_weight")
        try:
            mw_f = float(mw_val) if mw_val is not None else None
        except (TypeError, ValueError):
            mw_f = None
        el_counts: dict[str, int] = {}
        if formula:
            import re
            for el, num in re.findall(r"([A-Z][a-z]?)(\d*)", formula):
                el_counts[el] = el_counts.get(el, 0) + (int(num) if num else 1)
        if mw_f is None and el_counts:
            mw_f, _ = _approx_mw_from_elements(el_counts)
        return {
            "id": str(norm.get("title") or norm.get("name") or obj.get("accession") or default_id),
            "source_kind": "json_metadata",
            "format": "json",
            "formula": formula,
            "atom_count": int(sum(el_counts.values())) if el_counts else None,
            "bond_count": None,
            "element_counts": el_counts,
            "approx_mw": round(mw_f, 3) if mw_f is not None else None,
            "mw_unknown_elements": [],
            "span_xyz": None,
            "bounds": None,
            "has_coordinates": False,
        }

    fmt = detect_structure_format(raw, "")
    if fmt not in ("sdf", "mol", "mol2", "xyz"):
        # Try SDF fallback if someone pasted a bare MOL block
        if "V2000" in raw or "V3000" in raw:
            fmt = "sdf"
        else:
            raise ValueError(
                f"Unrecognized small molecule format for {default_id}. "
                "Provide SDF, MOL, MOL2, XYZ coordinate text, or chemical JSON metadata."
            )
    try:
        parsed = parse_small_molecule(raw, fmt=fmt, source_label=default_id)
    except SmallMoleculeParseError as exc:
        raise ValueError(f"Molecule parse error ({default_id}): {exc}") from exc

    el_counts = dict(parsed.get("element_counts") or {})
    mw, unknown_els = _approx_mw_from_elements(el_counts)
    bounds = parsed.get("bounds") or {}
    span_xyz = [
        round(float(bounds.get("max_x", 0.0)) - float(bounds.get("min_x", 0.0)), 3),
        round(float(bounds.get("max_y", 0.0)) - float(bounds.get("min_y", 0.0)), 3),
        round(float(bounds.get("max_z", 0.0)) - float(bounds.get("min_z", 0.0)), 3),
    ]
    return {
        "id": str(parsed.get("title") or default_id),
        "source_kind": "coordinates",
        "format": parsed["format"],
        "formula": parsed.get("molecular_formula") or "",
        "atom_count": int(parsed.get("atom_count") or 0),
        "bond_count": int(parsed.get("bond_count") or 0),
        "element_counts": el_counts,
        "approx_mw": mw,
        "mw_unknown_elements": unknown_els,
        "span_xyz": span_xyz,
        "bounds": bounds,
        "has_coordinates": True,
    }


def _compare_molecule(
    raw_a: str,
    raw_b: str,
    id_a: str,
    id_b: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    mol_a = _parse_molecule_input(raw_a, id_a)
    mol_b = _parse_molecule_input(raw_b, id_b)

    els_a = mol_a["element_counts"]
    els_b = mol_b["element_counts"]
    all_els = sorted(set(els_a) | set(els_b))
    shared_els = sorted(set(els_a) & set(els_b))
    unique_a = sorted(set(els_a) - set(els_b))
    unique_b = sorted(set(els_b) - set(els_a))

    element_diff = [
        {
            "element": el,
            "count_a": els_a.get(el, 0),
            "count_b": els_b.get(el, 0),
            "delta": els_b.get(el, 0) - els_a.get(el, 0),
        }
        for el in all_els
    ]

    span_delta = None
    if mol_a["span_xyz"] is not None and mol_b["span_xyz"] is not None:
        span_delta = [round(mol_b["span_xyz"][i] - mol_a["span_xyz"][i], 3) for i in range(3)]

    atom_delta = (
        mol_b["atom_count"] - mol_a["atom_count"]
        if mol_a["atom_count"] is not None and mol_b["atom_count"] is not None
        else None
    )
    bond_delta = (
        mol_b["bond_count"] - mol_a["bond_count"]
        if mol_a["bond_count"] is not None and mol_b["bond_count"] is not None
        else None
    )

    assumptions = [
        "Approximate average molecular weight uses standard IUPAC average atomic weights summed over parsed element counts (implicit hydrogens are NOT inferred from valence).",
        "Chemical fingerprint Tanimoto similarity is NOT computed because no cheminformatics fingerprint library (e.g. RDKit) is installed.",
    ]
    if mol_a["mw_unknown_elements"] or mol_b["mw_unknown_elements"]:
        assumptions.append(
            f"Unrecognized element symbol(s) excluded from MW sum: "
            f"{', '.join(sorted(set(mol_a['mw_unknown_elements'] + mol_b['mw_unknown_elements'])))}"
        )

    return _build_envelope(
        entity_type="molecule",
        method="formula_element_geometry_diff",
        parameters={"fingerprint_similarity_available": False},
        input_a={
            "id": mol_a["id"],
            "length_or_size": mol_a["atom_count"] if mol_a["atom_count"] is not None else len(raw_a),
            "sha256": _sha256_text(raw_a),
        },
        input_b={
            "id": mol_b["id"],
            "length_or_size": mol_b["atom_count"] if mol_b["atom_count"] is not None else len(raw_b),
            "sha256": _sha256_text(raw_b),
        },
        summary_deltas={
            "formula_a": mol_a["formula"],
            "formula_b": mol_b["formula"],
            "formulas_equal": bool(mol_a["formula"] and mol_a["formula"] == mol_b["formula"]),
            "format_a": mol_a["format"],
            "format_b": mol_b["format"],
            "atom_count_a": mol_a["atom_count"],
            "atom_count_b": mol_b["atom_count"],
            "atom_count_delta": atom_delta,
            "bond_count_a": mol_a["bond_count"],
            "bond_count_b": mol_b["bond_count"],
            "bond_count_delta": bond_delta,
            "approx_mw_a": mol_a["approx_mw"],
            "approx_mw_b": mol_b["approx_mw"],
            "approx_mw_delta": _round_delta(mol_b["approx_mw"], mol_a["approx_mw"], 3),
            "span_xyz_a": mol_a["span_xyz"],
            "span_xyz_b": mol_b["span_xyz"],
            "span_xyz_delta": span_delta,
            "tanimoto_similarity": None,
            "tanimoto_note": "Not computed (no fingerprint library such as RDKit is installed; similarity is never fabricated).",
        },
        shared={"elements": shared_els, "same_formula": bool(mol_a["formula"] and mol_a["formula"] == mol_b["formula"])},
        differences={
            "unique_elements_a": unique_a,
            "unique_elements_b": unique_b,
            "element_table": element_diff,
        },
        alignment_or_mapping={
            "a": {"id": mol_a["id"], "format": mol_a["format"], "formula": mol_a["formula"], "bounds": mol_a["bounds"], "has_coordinates": mol_a["has_coordinates"]},
            "b": {"id": mol_b["id"], "format": mol_b["format"], "formula": mol_b["formula"], "bounds": mol_b["bounds"], "has_coordinates": mol_b["has_coordinates"]},
        },
        assumptions=assumptions,
        limitations=(
            "Compares explicit parsed atoms, bond counts, Hill formula, bounding box, and approximate "
            "MW only. Does not infer missing hydrogens, aromaticity, stereochemistry, conformer RMSD, "
            "or fingerprint Tanimoto similarity."
        ),
    )


def _kabsch_rmsd(coords_p: list[tuple[float, float, float]], coords_q: list[tuple[float, float, float]]) -> float:
    """Compute optimal rigid-body superposition RMSD (Å) via Kabsch SVD algorithm."""
    if not _HAS_NUMPY:
        raise RuntimeError("NumPy is required for Kabsch 3D superposition.")
    P = np.asarray(coords_p, dtype=np.float64)
    Q = np.asarray(coords_q, dtype=np.float64)
    p_centroid = P.mean(axis=0)
    q_centroid = Q.mean(axis=0)
    Pc = P - p_centroid
    Qc = Q - q_centroid
    H = Pc.T @ Qc
    U, _S, Vt = np.linalg.svd(H)
    d = np.linalg.det(U @ Vt)
    diag = np.array([1.0, 1.0, -1.0 if d < 0.0 else 1.0], dtype=np.float64)
    R = U @ np.diag(diag) @ Vt
    Pc_rot = Pc @ R
    diff = Pc_rot - Qc
    rmsd = float(np.sqrt(np.mean(np.sum(diff * diff, axis=1))))
    return round(rmsd, 4)


def _extract_backbone_coords(struct_info: StructureInfo, chain_id: str, atom_name: str) -> list[Optional[tuple[float, float, float]]]:
    """Extract per-residue coordinate (CA for protein, P for nucleic acid) aligned with chain.residues."""
    chain = next((c for c in struct_info.chains if c.chain_id == chain_id), None)
    if chain is None:
        return []
    if atom_name == "CA":
        return [res.ca_coords for res in chain.residues]

    # Lookup phosphorus coordinates from struct_info.atoms
    p_lookup: dict[tuple[str, int, str], tuple[float, float, float]] = {}
    for atom in struct_info.atoms:
        if atom.get("chain") == chain_id and str(atom.get("name") or "").strip().upper() == "P":
            key = (chain_id, int(atom.get("resseq") or 0), str(atom.get("icode") or ""))
            if key not in p_lookup:
                p_lookup[key] = (float(atom["x"]), float(atom["y"]), float(atom["z"]))
    return [p_lookup.get((chain_id, res.pdb_resseq, res.icode)) for res in chain.residues]


def _compare_structure(
    raw_a: str,
    raw_b: str,
    id_a: str,
    id_b: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    fmt_a = detect_structure_format(raw_a, "")
    fmt_b = detect_structure_format(raw_b, "")
    if fmt_a not in ("pdb", "mmcif"):
        fmt_a = "auto"
    if fmt_b not in ("pdb", "mmcif"):
        fmt_b = "auto"

    try:
        st_a = parse_structure(raw_a, fmt=fmt_a, source_label=id_a)
    except StructureParseError as exc:
        raise ValueError(f"Structure A parse error: {exc}") from exc
    try:
        st_b = parse_structure(raw_b, fmt=fmt_b, source_label=id_b)
    except StructureParseError as exc:
        raise ValueError(f"Structure B parse error: {exc}") from exc

    poly_chains_a = [c for c in st_a.chains if c.molecule_type in ("protein", "dna", "rna", "hybrid")]
    poly_chains_b = [c for c in st_b.chains if c.molecule_type in ("protein", "dna", "rna", "hybrid")]

    req_ch_a = str(params.get("chain_a") or "").strip()
    req_ch_b = str(params.get("chain_b") or "").strip()

    ch_a = next((c for c in st_a.chains if c.chain_id == req_ch_a), None) if req_ch_a else (poly_chains_a[0] if poly_chains_a else (st_a.chains[0] if st_a.chains else None))
    ch_b = next((c for c in st_b.chains if c.chain_id == req_ch_b), None) if req_ch_b else (poly_chains_b[0] if poly_chains_b else (st_b.chains[0] if st_b.chains else None))

    ligs_a = sorted({lig.name.upper() for lig in st_a.ligands})
    ligs_b = sorted({lig.name.upper() for lig in st_b.ligands})
    shared_ligs = sorted(set(ligs_a) & set(ligs_b))
    unique_ligs_a = sorted(set(ligs_a) - set(ligs_b))
    unique_ligs_b = sorted(set(ligs_b) - set(ligs_a))

    total_res_a = sum(c.length for c in st_a.chains)
    total_res_b = sum(c.length for c in st_b.chains)
    total_gaps_a = sum(len(c.gaps) for c in st_a.chains)
    total_gaps_b = sum(len(c.gaps) for c in st_b.chains)

    rmsd_val: Optional[float] = None
    superposed_count = 0
    superposed_atom_type = "CA"
    rmsd_note = ""
    chain_alignment: Optional[dict[str, Any]] = None

    if ch_a is not None and ch_b is not None and ch_a.sequence and ch_b.sequence:
        if ch_a.length <= MAX_ALIGNMENT_LENGTH and ch_b.length <= MAX_ALIGNMENT_LENGTH:
            aln = align_sequences(
                seq_a=ch_a.sequence,
                seq_b=ch_b.sequence,
                mode="global",
                sequence_a_id=f"{st_a.pdb_id or id_a}:{ch_a.chain_id}",
                sequence_b_id=f"{st_b.pdb_id or id_b}:{ch_b.chain_id}",
            )
            chain_alignment = aln

            is_nucleic = ch_a.molecule_type in ("dna", "rna") and ch_b.molecule_type in ("dna", "rna")
            superposed_atom_type = "P" if is_nucleic else "CA"
            coords_a = _extract_backbone_coords(st_a, ch_a.chain_id, superposed_atom_type)
            coords_b = _extract_backbone_coords(st_b, ch_b.chain_id, superposed_atom_type)

            matched_p: list[tuple[float, float, float]] = []
            matched_q: list[tuple[float, float, float]] = []
            ia = 0
            ib = 0
            for ra, rb in zip(aln["aligned_a"], aln["aligned_b"]):
                ca = coords_a[ia] if (ra != "-" and ia < len(coords_a)) else None
                cb = coords_b[ib] if (rb != "-" and ib < len(coords_b)) else None
                if ra != "-" and rb != "-" and ca is not None and cb is not None:
                    matched_p.append(ca)
                    matched_q.append(cb)
                if ra != "-":
                    ia += 1
                if rb != "-":
                    ib += 1

            superposed_count = len(matched_p)
            if not _HAS_NUMPY:
                rmsd_note = "RMSD unavailable: NumPy is not installed."
            elif superposed_count < 3:
                rmsd_note = f"RMSD unavailable: only {superposed_count} matched {superposed_atom_type} atom pair(s) (minimum 3 required for Kabsch superposition)."
            else:
                rmsd_val = _kabsch_rmsd(matched_p, matched_q)
                rmsd_note = f"Rigid-body Kabsch superposition on {superposed_count} sequence-aligned {superposed_atom_type} atom pair(s)."
        else:
            rmsd_note = f"Chain alignment skipped: chain length exceeds {MAX_ALIGNMENT_LENGTH} residues."
    else:
        rmsd_note = "RMSD unavailable: one or both structures lack a comparable polymer chain."

    return _build_envelope(
        entity_type="structure",
        method="metadata_chain_align_kabsch_rmsd",
        parameters={
            "chain_a": ch_a.chain_id if ch_a else None,
            "chain_b": ch_b.chain_id if ch_b else None,
            "available_chains_a": [c.chain_id for c in st_a.chains],
            "available_chains_b": [c.chain_id for c in st_b.chains],
            "numpy_available": _HAS_NUMPY,
        },
        input_a={"id": st_a.pdb_id or id_a, "length_or_size": st_a.atom_count, "sha256": _sha256_text(raw_a)},
        input_b={"id": st_b.pdb_id or id_b, "length_or_size": st_b.atom_count, "sha256": _sha256_text(raw_b)},
        summary_deltas={
            "format_a": st_a.format,
            "format_b": st_b.format,
            "method_a": st_a.experimental_method or "—",
            "method_b": st_b.experimental_method or "—",
            "resolution_a_angstrom": st_a.resolution_angstrom,
            "resolution_b_angstrom": st_b.resolution_angstrom,
            "resolution_delta_angstrom": _round_delta(st_b.resolution_angstrom, st_a.resolution_angstrom, 3),
            "chain_count_a": len(st_a.chains),
            "chain_count_b": len(st_b.chains),
            "chain_count_delta": len(st_b.chains) - len(st_a.chains),
            "chain_types_a": sorted({c.molecule_type for c in st_a.chains}),
            "chain_types_b": sorted({c.molecule_type for c in st_b.chains}),
            "total_residues_a": total_res_a,
            "total_residues_b": total_res_b,
            "total_residues_delta": total_res_b - total_res_a,
            "total_atoms_a": st_a.atom_count,
            "total_atoms_b": st_b.atom_count,
            "total_atoms_delta": st_b.atom_count - st_a.atom_count,
            "water_count_a": st_a.water_count,
            "water_count_b": st_b.water_count,
            "water_count_delta": st_b.water_count - st_a.water_count,
            "disulfide_count_a": len(st_a.disulfide_bonds),
            "disulfide_count_b": len(st_b.disulfide_bonds),
            "disulfide_count_delta": len(st_b.disulfide_bonds) - len(st_a.disulfide_bonds),
            "gap_count_a": total_gaps_a,
            "gap_count_b": total_gaps_b,
            "gap_count_delta": total_gaps_b - total_gaps_a,
            "chain_sequence_identity": chain_alignment["percent_identity_aligned"] if chain_alignment else None,
            "ca_rmsd_angstrom": rmsd_val,
            "superposed_atom_count": superposed_count,
            "superposed_atom_type": superposed_atom_type,
            "rmsd_note": rmsd_note,
        },
        shared={"ligands_and_ions": shared_ligs},
        differences={
            "unique_ligands_a": unique_ligs_a,
            "unique_ligands_b": unique_ligs_b,
            "chains_a": [{"chain_id": c.chain_id, "type": c.molecule_type, "length": c.length, "gaps": len(c.gaps)} for c in st_a.chains],
            "chains_b": [{"chain_id": c.chain_id, "type": c.molecule_type, "length": c.length, "gaps": len(c.gaps)} for c in st_b.chains],
        },
        alignment_or_mapping=chain_alignment,
        assumptions=[
            "Chains are paired by user selection or first polymer chain in each file, then globally sequence-aligned before backbone superposition.",
            "RMSD uses exact rigid-body Kabsch SVD superposition over aligned CA atoms (proteins) or P atoms (DNA/RNA) with reflection correction.",
            "Disulfide bonds combine explicit SSBOND/struct_conn records and geometry-inferred SG-SG pairs from structure.parser.",
        ],
        limitations=(
            "Single-chain rigid-body backbone RMSD only; does not perform flexible multi-domain "
            "alignment, all-atom RMSD, TM-score, or binding-energy calculations."
        ),
    )


def compare_universal(
    entity_type: str,
    input_a: str,
    input_b: str,
    id_a: str = "A",
    id_b: str = "B",
    parameters: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compare two biological/chemical entities under a unified schema-v1 envelope."""
    et = (entity_type or "").strip().lower()
    if et not in VALID_ENTITY_TYPES:
        raise ValueError(
            f"Unsupported entity_type '{entity_type}'. Expected one of: {', '.join(sorted(VALID_ENTITY_TYPES))}."
        )
    raw_a = _guard_input_size(input_a, "Input A")
    raw_b = _guard_input_size(input_b, "Input B")
    params = dict(parameters or {})
    clean_id_a = (id_a or "A").strip()[:120] or "A"
    clean_id_b = (id_b or "B").strip()[:120] or "B"

    if et == "dna":
        return _compare_dna(raw_a, raw_b, clean_id_a, clean_id_b, params)
    if et == "rna":
        return _compare_rna(raw_a, raw_b, clean_id_a, clean_id_b, params)
    if et == "protein":
        return _compare_protein(raw_a, raw_b, clean_id_a, clean_id_b, params)
    if et == "molecule":
        return _compare_molecule(raw_a, raw_b, clean_id_a, clean_id_b, params)
    return _compare_structure(raw_a, raw_b, clean_id_a, clean_id_b, params)
