"""Computational sequence-level DNA damage models (educational simulation).

Models physical damage (UV pyrimidine dimers, ionizing-radiation break/deletion,
SSB, DSB), chemical damage (alkylation O6-meG, oxidation 8-oxoG, deamination,
interstrand crosslinking), and spontaneous replication errors (mismatch,
homopolymer slippage indel) with deterministic seeding and SHA-256 provenance.
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timezone
from typing import Optional

from core.sequence import VALID_DNA_CHARACTERS
from core.version import SUTRA_VERSION
from rna.transcription import normalize_dna_string

EVIDENCE_TYPE = "educational_simulation"

DAMAGE_DISCLAIMER = (
    "Educational sequence-level DNA damage and repair simulation only. "
    "Models conceptual lesion placement and canonical base-change tendencies — "
    "NOT real chemical reaction kinetics, photophysics, molecular dynamics, "
    "clinical variant classification, or proven disease causation."
)

DAMAGE_ASSUMPTIONS: list[str] = [
    "Input DNA is treated as the 5'->3' strand using 1-based inclusive coordinates.",
    "Lesion positions are chosen deterministically from eligible sequence motifs when a seed is supplied.",
    "Induced base substitutions represent textbook conceptual mispairing outcomes (e.g., 8-oxoG -> T, "
    "O6-meG -> A, C deamination -> T) rather than stochastic enzymatic kinetics.",
    "Structural break/crosslink markers (SSB, DSB, interstrand crosslink, TT dimer photoproduct) "
    "flag vulnerable sequence positions; downstream repair pathways determine whether the DNA is "
    "restored or acquires an error.",
    "Ambiguous IUPAC bases are preserved when ineligible for a lesion motif.",
    "Results are NOT clinical diagnoses and do NOT prove pathogenicity or disease causation.",
]

DAMAGE_CATALOG: dict[str, dict] = {
    "uv_pyrimidine_dimer": {
        "id": "uv_pyrimidine_dimer",
        "name": "UV Pyrimidine Dimer (CPD / 6-4PP concept)",
        "category": "physical",
        "target_motifs": ["TT", "TC", "CT", "CC"],
        "typical_repair": "NER",
        "alternative_repairs": ["BER"],
        "mechanism": (
            "UV-B/UV-C photons can covalently link adjacent pyrimidines (TT, TC, CT, CC) "
            "into cyclobutane pyrimidine dimers (CPDs) or 6-4 photoproducts, distorting the helix. "
            "Bypass replication can introduce a conceptual C->T transition at C-containing dimers."
        ),
        "conceptual_change": "Photoproduct flag; optional C->T conceptual transition if C is present.",
        "is_bulky": True,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "ionizing_break_deletion": {
        "id": "ionizing_break_deletion",
        "name": "Ionizing Radiation Break / Small Deletion",
        "category": "physical",
        "target_motifs": ["ANY"],
        "typical_repair": "NHEJ",
        "alternative_repairs": ["HR"],
        "mechanism": (
            "High-energy ionizing radiation can damage the sugar-phosphate backbone directly or via "
            "radiolysis-derived reactive oxygen species, leading to small deletions if ends are "
            "resected or imperfectly joined."
        ),
        "conceptual_change": "Conceptual 1-2 nt deletion at break site.",
        "is_bulky": False,
        "is_break": True,
        "evidence_type": EVIDENCE_TYPE,
    },
    "ssb": {
        "id": "ssb",
        "name": "Single-Strand Break (SSB)",
        "category": "physical",
        "target_motifs": ["ANY"],
        "typical_repair": "BER",
        "alternative_repairs": ["NHEJ"],
        "mechanism": (
            "A nick or gap in one phosphodiester backbone strand, commonly arising from oxidative "
            "attack or intermediate excision steps. Usually repaired accurately using the intact "
            "opposite strand as a template."
        ),
        "conceptual_change": "Backbone nick marker on one strand (base sequence intact until replication/processing).",
        "is_bulky": False,
        "is_break": True,
        "evidence_type": EVIDENCE_TYPE,
    },
    "dsb": {
        "id": "dsb",
        "name": "Double-Strand Break (DSB)",
        "category": "physical",
        "target_motifs": ["ANY"],
        "typical_repair": "HR",
        "alternative_repairs": ["NHEJ"],
        "mechanism": (
            "Simultaneous breaks in both sugar-phosphate backbones close together. Among the most "
            "severe DNA lesions because no intact local template strand remains at the break; "
            "repaired conceptually via high-fidelity HR (with sister template) or error-prone NHEJ."
        ),
        "conceptual_change": "Both-strand break marker; unresolved DSB risks loss or rearrangement.",
        "is_bulky": False,
        "is_break": True,
        "evidence_type": EVIDENCE_TYPE,
    },
    "alkylation": {
        "id": "alkylation",
        "name": "Alkylation (O6-methylguanine concept)",
        "category": "chemical",
        "target_motifs": ["G"],
        "typical_repair": "BER",
        "alternative_repairs": ["MMR", "NER"],
        "mechanism": (
            "Alkylating agents can transfer methyl/ethyl groups onto nucleophilic DNA atoms. "
            "O6-methylguanine tends to mispair with thymine during replication, creating a "
            "conceptual G->A transition after two rounds."
        ),
        "conceptual_change": "Conceptual G->A transition.",
        "is_bulky": False,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "oxidation": {
        "id": "oxidation",
        "name": "Oxidation (8-oxoG concept)",
        "category": "chemical",
        "target_motifs": ["G"],
        "typical_repair": "BER",
        "alternative_repairs": ["NER", "MMR"],
        "mechanism": (
            "Reactive oxygen species frequently oxidize guanine to 8-oxo-7,8-dihydroguanine "
            "(8-oxoG), which can adopt a syn conformation and mispair with adenine, yielding "
            "a conceptual G->T transversion."
        ),
        "conceptual_change": "Conceptual G->T transversion.",
        "is_bulky": False,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "deamination": {
        "id": "deamination",
        "name": "Deamination (C->T / CpG / A->G concept)",
        "category": "chemical",
        "target_motifs": ["CG", "C", "A"],
        "typical_repair": "BER",
        "alternative_repairs": ["MMR"],
        "mechanism": (
            "Hydrolytic loss of an amino group converts cytosine to uracil (or 5-methylcytosine "
            "at CpG dinucleotides directly to thymine), resulting in a conceptual C->T transition. "
            "Adenine deamination yields hypoxanthine, modeling a conceptual A->G transition."
        ),
        "conceptual_change": "Conceptual C->T (preferred at CpG) or A->G transition.",
        "is_bulky": False,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "crosslinking": {
        "id": "crosslinking",
        "name": "Interstrand Crosslink (CG / GC concept)",
        "category": "chemical",
        "target_motifs": ["CG", "GC"],
        "typical_repair": "NER",
        "alternative_repairs": ["HR"],
        "mechanism": (
            "Bifunctional agents (conceptually e.g., psoralen or platinum adducts) can covalently "
            "tether opposite DNA strands at CG/GC steps, blocking helicase unwinding and transcription."
        ),
        "conceptual_change": "Interstrand covalent tether flag at CG/GC dinucleotide.",
        "is_bulky": True,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "replication_mismatch": {
        "id": "replication_mismatch",
        "name": "Spontaneous Replication Mismatch",
        "category": "replication_error",
        "target_motifs": ["A", "T", "G", "C"],
        "typical_repair": "MMR",
        "alternative_repairs": ["BER"],
        "mechanism": (
            "Occasional DNA polymerase misincorporation escapes proofreading and creates a "
            "non-Watson-Crick base pair (modeled as a transition/transversion substitution)."
        ),
        "conceptual_change": "Conceptual single-base substitution.",
        "is_bulky": False,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
    "replication_slippage_indel": {
        "id": "replication_slippage_indel",
        "name": "Replication Slippage Indel (Homopolymer)",
        "category": "replication_error",
        "target_motifs": ["AAA", "TTT", "CCC", "GGG"],
        "typical_repair": "MMR",
        "alternative_repairs": ["NHEJ"],
        "mechanism": (
            "During replication of short tandem repeats or homopolymer runs (>=3 identical bases), "
            "nascent and template strands can transiently slip and misalign, introducing a 1-nt "
            "insertion or deletion loop."
        ),
        "conceptual_change": "Conceptual 1-nt deletion or insertion inside homopolymer run.",
        "is_bulky": False,
        "is_break": False,
        "evidence_type": EVIDENCE_TYPE,
    },
}

_INTENSITY_FRACTIONS = {
    "low": 1,
    "medium": 2,
    "high": 4,
}


def sha256_text(text: str) -> str:
    """Return hex SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_dna_for_damage(raw_seq: str) -> str:
    """Normalize and validate DNA input sequence."""
    cleaned = normalize_dna_string(raw_seq or "")
    if not cleaned:
        raise ValueError("DNA sequence is empty.")
    invalid = sorted({b for b in cleaned if b not in VALID_DNA_CHARACTERS})
    if invalid:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid else ""
        raise ValueError(f"Invalid DNA character(s): {', '.join(invalid)}.{hint}")
    return cleaned


def list_damage_catalog() -> list[dict]:
    """Return damage catalog entries in canonical order."""
    return [dict(v) for v in DAMAGE_CATALOG.values()]


def _eligible_positions(seq: str, damage_type: str) -> list[dict]:
    """Find 1-based eligible lesion sites in sequence for a damage type."""
    n = len(seq)
    sites: list[dict] = []

    if damage_type == "uv_pyrimidine_dimer":
        for i in range(n - 1):
            di = seq[i : i + 2]
            if di in ("TT", "TC", "CT", "CC"):
                sites.append({"pos": i + 1, "end_pos": i + 2, "motif": di, "priority": 2 if "C" in di else 1})
    elif damage_type in ("oxidation", "alkylation"):
        for i, ch in enumerate(seq):
            if ch == "G":
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": "G", "priority": 2})
    elif damage_type == "deamination":
        for i in range(n):
            if i < n - 1 and seq[i : i + 2] == "CG":
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": "CpG", "priority": 3})
            elif seq[i] == "C":
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": "C", "priority": 2})
            elif seq[i] == "A":
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": "A", "priority": 1})
    elif damage_type == "crosslinking":
        for i in range(n - 1):
            di = seq[i : i + 2]
            if di in ("CG", "GC"):
                sites.append({"pos": i + 1, "end_pos": i + 2, "motif": di, "priority": 2})
    elif damage_type == "replication_slippage_indel":
        i = 0
        while i < n:
            if seq[i] in ("A", "T", "G", "C"):
                j = i + 1
                while j < n and seq[j] == seq[i]:
                    j += 1
                run_len = j - i
                if run_len >= 3:
                    sites.append({"pos": i + 1, "end_pos": j, "motif": seq[i] * min(run_len, 6), "priority": run_len})
                i = j
            else:
                i += 1
    elif damage_type == "replication_mismatch":
        for i, ch in enumerate(seq):
            if ch in ("A", "T", "G", "C"):
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": ch, "priority": 1})
    elif damage_type in ("ionizing_break_deletion", "ssb", "dsb"):
        for i, ch in enumerate(seq):
            if ch in ("A", "T", "G", "C"):
                sites.append({"pos": i + 1, "end_pos": i + 1, "motif": ch, "priority": 1})

    return sites


def _pick_sites(
    eligible: list[dict],
    rng: random.Random,
    intensity: str,
    requested_positions: Optional[list[int]],
    seq_len: int,
) -> list[dict]:
    """Select lesion sites either from explicit user positions or deterministically via rng."""
    if requested_positions:
        chosen: list[dict] = []
        seen: set[int] = set()
        for raw_pos in requested_positions:
            p = int(raw_pos)
            if p < 1 or p > seq_len:
                raise ValueError(f"Requested lesion position {p} is out of range (1..{seq_len}).")
            if p in seen:
                continue
            seen.add(p)
            match = next((s for s in eligible if s["pos"] <= p <= s["end_pos"]), None)
            if match:
                chosen.append({**match, "pos": p, "selection_mode": "user_specified"})
            else:
                raise ValueError(f"Position {p} is not an eligible site for this damage type.")
        return sorted(chosen, key=lambda s: s["pos"])

    if not eligible:
        return []

    target_count = _INTENSITY_FRACTIONS.get(intensity, 2)
    target_count = min(target_count, len(eligible))

    # Weight slightly toward higher-priority motifs (e.g., CpG for deamination, C-containing UV dimers)
    pool = list(eligible)
    rng.shuffle(pool)
    pool.sort(key=lambda s: s["priority"], reverse=True)
    # Mix top candidates with shuffled variety for realistic spread
    top_slice = pool[: max(target_count * 3, 6)]
    rng.shuffle(top_slice)

    chosen = []
    used_spans: list[tuple[int, int]] = []
    for cand in top_slice + pool:
        if len(chosen) >= target_count:
            break
        if any(not (cand["end_pos"] < u0 or cand["pos"] > u1) for u0, u1 in used_spans):
            continue
        chosen.append({**cand, "selection_mode": "seeded_deterministic"})
        used_spans.append((cand["pos"], cand["end_pos"]))
    return sorted(chosen, key=lambda s: s["pos"])


def _apply_lesions_to_sequence(seq: str, damage_type: str, sites: list[dict], rng: random.Random) -> tuple[str, list[dict]]:
    """Apply conceptual sequence edits from right to left so 1-based coords remain accurate."""
    lesions: list[dict] = []
    seq_chars = list(seq)

    # First construct lesion records in ascending order
    for idx, site in enumerate(sites):
        pos = site["pos"]
        ref_base = seq[pos - 1]
        lesion = {
            "lesion_id": f"L{idx + 1}",
            "damage_type": damage_type,
            "position": pos,
            "end_position": site["end_pos"],
            "motif": site["motif"],
            "ref_base": ref_base,
            "alt_base": ref_base,
            "edit_kind": "marker",
            "description": "",
            "selection_mode": site["selection_mode"],
            "recommended_repair": DAMAGE_CATALOG[damage_type]["typical_repair"],
            "alternative_repairs": list(DAMAGE_CATALOG[damage_type]["alternative_repairs"]),
            "evidence_type": EVIDENCE_TYPE,
        }

        if damage_type == "uv_pyrimidine_dimer":
            di = seq[pos - 1 : min(pos + 1, len(seq))]
            lesion["ref_base"] = di
            if "C" in di:
                # Conceptual C->T transition at the first C in the dipyrimidine
                c_offset = di.index("C")
                lesion["position"] = pos + c_offset
                lesion["ref_base"] = "C"
                lesion["alt_base"] = "T"
                lesion["edit_kind"] = "substitution"
                lesion["description"] = (
                    f"UV photoproduct at {di} ({pos}-{site['end_pos']}); "
                    f"conceptual C->T transition at position {pos + c_offset}."
                )
            else:
                lesion["alt_base"] = di
                lesion["edit_kind"] = "marker"
                lesion["description"] = f"UV TT dimer photoproduct risk flag at positions {pos}-{site['end_pos']}."

        elif damage_type == "oxidation":
            lesion["alt_base"] = "T"
            lesion["edit_kind"] = "substitution"
            lesion["description"] = f"8-oxoG oxidation concept at G{pos}: conceptual G->T transversion."

        elif damage_type == "alkylation":
            lesion["alt_base"] = "A"
            lesion["edit_kind"] = "substitution"
            lesion["description"] = f"O6-methylguanine alkylation concept at G{pos}: conceptual G->A transition."

        elif damage_type == "deamination":
            if ref_base == "C":
                lesion["alt_base"] = "T"
                lesion["edit_kind"] = "substitution"
                label = "CpG 5mC->T" if site["motif"] == "CpG" else "C->U/T"
                lesion["description"] = f"Deamination ({label}) concept at C{pos}: conceptual C->T transition."
            elif ref_base == "A":
                lesion["alt_base"] = "G"
                lesion["edit_kind"] = "substitution"
                lesion["description"] = f"Adenine deamination concept at A{pos}: conceptual A->G transition."

        elif damage_type == "crosslinking":
            di = seq[pos - 1 : min(pos + 1, len(seq))]
            lesion["ref_base"] = di
            lesion["alt_base"] = di
            lesion["edit_kind"] = "marker"
            lesion["description"] = f"Interstrand crosslink concept flag at {di} ({pos}-{site['end_pos']})."

        elif damage_type == "ssb":
            lesion["edit_kind"] = "break_marker"
            lesion["description"] = f"Single-strand break (SSB) nick marker after nucleotide {pos} ({ref_base})."

        elif damage_type == "dsb":
            lesion["edit_kind"] = "break_marker"
            lesion["description"] = f"Double-strand break (DSB) marker across both strands at position {pos}."

        elif damage_type == "ionizing_break_deletion":
            del_len = 1 if len(seq) < 6 else rng.choice([1, 2])
            del_len = min(del_len, max(1, len(seq) - pos))
            deleted = seq[pos - 1 : pos - 1 + del_len]
            lesion["ref_base"] = deleted
            lesion["alt_base"] = ""
            lesion["end_position"] = pos - 1 + del_len
            lesion["edit_kind"] = "deletion"
            lesion["description"] = f"Ionizing-radiation break model deleting {del_len} nt ({deleted}) at pos {pos}."

        elif damage_type == "replication_mismatch":
            choices = [b for b in ("A", "T", "G", "C") if b != ref_base]
            transition = {"A": "G", "G": "A", "C": "T", "T": "C"}.get(ref_base, choices[0])
            alt = transition if rng.random() < 0.65 else rng.choice(choices)
            lesion["alt_base"] = alt
            lesion["edit_kind"] = "substitution"
            lesion["description"] = f"Spontaneous polymerase mismatch concept at {ref_base}{pos}->{alt}."

        elif damage_type == "replication_slippage_indel":
            if rng.random() < 0.5:
                lesion["ref_base"] = ref_base
                lesion["alt_base"] = ""
                lesion["edit_kind"] = "deletion"
                lesion["description"] = f"Homopolymer slippage 1-nt deletion of '{ref_base}' inside {site['motif']} at pos {pos}."
            else:
                lesion["ref_base"] = ""
                lesion["alt_base"] = ref_base
                lesion["edit_kind"] = "insertion"
                lesion["description"] = f"Homopolymer slippage 1-nt insertion of '{ref_base}' inside {site['motif']} at pos {pos}."

        lesions.append(lesion)

    # Apply sequence edits from rightmost coordinate to leftmost
    for les in sorted(lesions, key=lambda x: x["position"], reverse=True):
        idx = les["position"] - 1
        kind = les["edit_kind"]
        if kind == "substitution":
            if 0 <= idx < len(seq_chars):
                seq_chars[idx] = les["alt_base"]
        elif kind == "deletion":
            end_idx = min(idx + len(les["ref_base"]), len(seq_chars))
            if 0 <= idx < end_idx:
                del seq_chars[idx:end_idx]
        elif kind == "insertion":
            if 0 <= idx <= len(seq_chars):
                seq_chars.insert(idx, les["alt_base"])

    return "".join(seq_chars), lesions


def simulate_dna_damage(
    dna_sequence: str,
    damage_type: str = "uv_pyrimidine_dimer",
    intensity: str = "medium",
    seed: Optional[int] = 42,
    positions: Optional[list[int]] = None,
    sequence_id: str = "INPUT_DNA",
) -> dict:
    """Simulate computational sequence-level DNA damage.

    Raises:
        ValueError: On invalid DNA characters, unknown damage type, invalid intensity,
            or out-of-range/ineligible requested lesion positions.
    """
    seq = validate_dna_for_damage(dna_sequence)
    dtype = (damage_type or "").strip().lower()
    if dtype not in DAMAGE_CATALOG:
        raise ValueError(
            f"Unknown damage_type '{damage_type}'. Valid types: {', '.join(DAMAGE_CATALOG.keys())}."
        )
    inten = (intensity or "medium").strip().lower()
    if inten not in _INTENSITY_FRACTIONS:
        raise ValueError(f"Invalid intensity '{intensity}'. Expected one of: low, medium, high.")

    actual_seed = 42 if seed is None else int(seed)
    rng = random.Random(actual_seed)

    eligible = _eligible_positions(seq, dtype)
    chosen = _pick_sites(eligible, rng, inten, positions, len(seq))
    damaged_seq, lesions = _apply_lesions_to_sequence(seq, dtype, chosen, rng)

    return {
        "schema_version": "1.0",
        "module": "damage.models",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "sequence_id": sequence_id,
        "input_sha256": sha256_text(seq),
        "parameters": {
            "damage_type": dtype,
            "intensity": inten,
            "seed": actual_seed,
            "requested_positions": [int(p) for p in positions] if positions else None,
        },
        "damage_info": dict(DAMAGE_CATALOG[dtype]),
        "original_sequence": seq,
        "damaged_sequence": damaged_seq,
        "original_length": len(seq),
        "damaged_length": len(damaged_seq),
        "eligible_site_count": len(eligible),
        "eligible_positions_preview": [s["pos"] for s in eligible[:60]],
        "lesion_count": len(lesions),
        "lesions": lesions,
        "assumptions": list(DAMAGE_ASSUMPTIONS),
        "disclaimer": DAMAGE_DISCLAIMER,
    }
