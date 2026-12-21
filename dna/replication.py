"""Conceptual DNA replication fork simulator (pure Python, zero web imports).

Generates antiparallel template/complement strands (5'->3' / 3'->5'),
leading-strand continuous synthesis and lagging-strand Okazaki fragment windows,
replication-fork stage timeline, and optional deterministically seeded polymerase
errors formatted for direct handoff to ``damage.repair`` (MMR).
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from damage.models import validate_dna_for_damage
from dna.reverse_complement import reverse_complement

EVIDENCE_TYPE = "educational_simulation"

_COMP = {
    "A": "T", "T": "A", "G": "C", "C": "G",
    "R": "Y", "Y": "R", "S": "S", "W": "W",
    "K": "M", "M": "K", "B": "V", "V": "B",
    "D": "H", "H": "D", "N": "N",
}


def _complement(seq: str) -> str:
    return "".join(_COMP.get(b, "N") for b in seq)


def simulate_dna_replication(
    dna_sequence: str,
    error_rate: float = 0.0,
    seed: Optional[int] = 42,
    okazaki_size: int = 30,
    sequence_id: str = "INPUT_DNA",
) -> dict:
    """Simulate conceptual semiconservative DNA replication with fork timeline.

    Args:
        dna_sequence: Parental 5'->3' DNA strand.
        error_rate: Conceptual per-base substitution probability (0.0 to 0.25).
        seed: Deterministic integer seed.
        okazaki_size: Lagging-strand conceptual Okazaki chunk length (10..500 nt).
        sequence_id: Optional identifier for provenance.
    """
    parent_5to3 = validate_dna_for_damage(dna_sequence)
    if error_rate < 0.0 or error_rate > 0.25:
        raise ValueError("error_rate must be between 0.0 and 0.25.")
    if okazaki_size < 5 or okazaki_size > 500:
        raise ValueError("okazaki_size must be between 5 and 500 nt.")

    actual_seed = 42 if seed is None else int(seed)
    rng = random.Random(actual_seed)

    # Antiparallel parental bottom strand (3'->5' aligned to parent_5to3)
    parent_bottom_3to5 = _complement(parent_5to3)
    parent_bottom_5to3 = reverse_complement(parent_5to3)

    # Leading strand synthesized continuously 5'->3' complementary to bottom 3'->5'
    leading_chars = list(parent_5to3)
    # Lagging strand synthesized discontinuously 5'->3' complementary to top 5'->3' (written 3'->5' aligned)
    lagging_aligned_chars = list(parent_bottom_3to5)

    errors: list[dict] = []
    mmr_lesions: list[dict] = []

    if error_rate > 0.0:
        for i, ref_b in enumerate(parent_5to3):
            if ref_b not in ("A", "T", "G", "C"):
                continue
            if rng.random() < error_rate:
                choices = [b for b in ("A", "T", "G", "C") if b != ref_b]
                alt_b = rng.choice(choices)
                leading_chars[i] = alt_b
                pos = i + 1
                err_id = f"R{len(errors) + 1}"
                errors.append({
                    "error_id": err_id,
                    "strand": "leading_nascent",
                    "position": pos,
                    "ref_base": ref_b,
                    "alt_base": alt_b,
                    "expected_pair": f"{ref_b}:{_COMP[ref_b]}",
                    "observed_pair": f"{alt_b}:{_COMP[ref_b]}",
                    "kind": "mismatch",
                    "recommended_repair": "MMR",
                })
                mmr_lesions.append({
                    "lesion_id": err_id,
                    "damage_type": "replication_mismatch",
                    "position": pos,
                    "end_position": pos,
                    "motif": ref_b,
                    "ref_base": ref_b,
                    "alt_base": alt_b,
                    "edit_kind": "substitution",
                    "description": f"Replication fork mismatch on leading strand: {ref_b}{pos}->{alt_b} (eligible for MMR).",
                    "selection_mode": "replication_error_rate",
                    "recommended_repair": "MMR",
                    "alternative_repairs": ["BER"],
                    "evidence_type": EVIDENCE_TYPE,
                })

    leading_5to3 = "".join(leading_chars)
    lagging_aligned_3to5 = "".join(lagging_aligned_chars)
    lagging_5to3 = lagging_aligned_3to5[::-1]

    # Partition lagging strand into conceptual Okazaki fragments (synthesized right-to-left in 5'->3' direction)
    n = len(parent_5to3)
    okazaki_fragments: list[dict] = []
    frag_idx = 1
    for start in range(0, n, okazaki_size):
        end = min(start + okazaki_size, n)
        frag_aligned_3to5 = lagging_aligned_3to5[start:end]
        okazaki_fragments.append({
            "fragment_id": f"OK{frag_idx}",
            "start_1based": start + 1,
            "end_1based": end,
            "length": end - start,
            "primer_note": "Short RNA primer (conceptual ~8-12 nt in vivo, later replaced by DNA)",
            "sequence_5to3": frag_aligned_3to5[::-1],
            "aligned_3to5": frag_aligned_3to5,
        })
        frag_idx += 1

    timeline = [
        {
            "step": 1,
            "stage": "Initiation & Helicase Unwinding",
            "enzyme": "Initiator / DNA Helicase (MCM / DnaB)",
            "detail": f"Helicase breaks hydrogen bonds across {n} bp to expose antiparallel single-stranded templates.",
        },
        {
            "step": 2,
            "stage": "RNA Primer Synthesis",
            "enzyme": "DNA Primase",
            "detail": f"Primase lays short RNA primers for the leading strand and {len(okazaki_fragments)} lagging-strand fragment(s).",
        },
        {
            "step": 3,
            "stage": "Leading Strand Synthesis",
            "enzyme": "DNA Polymerase delta/epsilon (Pol III)",
            "detail": f"Continuous 5'->3' synthesis produces a {n} nt leading daughter strand ({len(errors)} mismatch(es)).",
        },
        {
            "step": 4,
            "stage": "Lagging Strand (Okazaki Fragments)",
            "enzyme": "DNA Polymerase + RNase H / Pol I",
            "detail": f"Discontinuous 5'->3' synthesis creates {len(okazaki_fragments)} Okazaki fragment(s) of up to {okazaki_size} nt.",
        },
        {
            "step": 5,
            "stage": "Ligation & Proofreading/MMR Check",
            "enzyme": "DNA Ligase + MMR (MutS/MutL)",
            "detail": (
                f"Ligase seals backbone nicks. {len(errors)} mismatch(es) flagged for Mismatch Repair (MMR)."
                if errors
                else "Ligase seals backbone nicks. Two identical semiconservative daughter duplexes produced."
            ),
        },
    ]

    return {
        "schema_version": "1.0",
        "module": "dna.replication",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "sequence_id": sequence_id,
        "input_sha256": hashlib.sha256(parent_5to3.encode("utf-8")).hexdigest(),
        "parameters": {
            "error_rate": error_rate,
            "seed": actual_seed,
            "okazaki_size": okazaki_size,
        },
        "length_nt": n,
        "parent_top_5to3": parent_5to3,
        "parent_bottom_3to5": parent_bottom_3to5,
        "parent_bottom_5to3": parent_bottom_5to3,
        "leading_daughter_5to3": leading_5to3,
        "lagging_daughter_5to3": lagging_5to3,
        "lagging_aligned_3to5": lagging_aligned_3to5,
        "okazaki_fragment_count": len(okazaki_fragments),
        "okazaki_fragments": okazaki_fragments,
        "error_count": len(errors),
        "errors": errors,
        "mmr_handoff": {
            "original_sequence": parent_5to3,
            "damaged_sequence": leading_5to3,
            "lesions": mmr_lesions,
            "recommended_pathway": "MMR",
        },
        "timeline": timeline,
        "disclaimer": (
            "Educational conceptual DNA replication simulation. Real replication forks involve "
            "origin licensing, replisome torsion, topoisomerases, telomeres, and chromatin remodeling "
            "not modeled here."
        ),
    }
