"""Conceptual DNA repair pathway models (BER, NER, MMR, HR, NHEJ).

Pure-Python educational simulations tagged ``evidence_type: "educational_simulation"``.
Returns step-by-step repair timelines, fidelity status (``restored``,
``error_introduced``, ``unresolved``), and honest caveats.
"""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from damage.models import (
    DAMAGE_CATALOG,
    DAMAGE_DISCLAIMER,
    EVIDENCE_TYPE,
    sha256_text,
    validate_dna_for_damage,
)

REPAIR_CATALOG: dict[str, dict] = {
    "BER": {
        "id": "BER",
        "name": "Base Excision Repair (BER)",
        "handles": ["oxidation", "deamination", "alkylation", "ssb"],
        "typical_fidelity": "high",
        "key_actors": ["DNA glycosylase", "AP endonuclease (APE1)", "DNA polymerase beta", "DNA ligase I/III"],
        "summary": (
            "Corrects small, non-helix-distorting single-base lesions (oxidized, deaminated, "
            "or alkylated bases) and single-strand breaks by excising the damaged base and "
            "synthesizing a replacement using the intact opposite strand."
        ),
        "steps_template": [
            ("Damage Recognition", "A lesion-specific DNA glycosylase detects the chemically altered base."),
            ("Excision / Processing", "The damaged base is cleaved to create an abasic (AP) site; AP endonuclease nicks the backbone."),
            ("Synthesis", "DNA polymerase inserts the complementary nucleotide guided by the intact opposite strand."),
            ("Ligation", "DNA ligase seals the remaining phosphodiester nick."),
        ],
        "caveat": "Conceptual single-nucleotide replacement; ignores glycosylase substrate kinetics and chromatin context.",
        "evidence_type": EVIDENCE_TYPE,
    },
    "NER": {
        "id": "NER",
        "name": "Nucleotide Excision Repair (NER)",
        "handles": ["uv_pyrimidine_dimer", "crosslinking"],
        "typical_fidelity": "high",
        "key_actors": ["Damage sensor (XPC/XPE or RNAPII)", "TFIIH helicase (XPB/XPD)", "XPF/XPG endonucleases", "Pol delta/epsilon", "DNA ligase I"],
        "summary": (
            "Removes bulky, helix-distorting lesions such as UV pyrimidine dimers and "
            "chemical adducts by excising a short oligonucleotide patch (~24-30 nt) around "
            "the lesion and filling the gap from the opposite strand."
        ),
        "steps_template": [
            ("Damage Recognition", "Global-genome or transcription-coupled sensors recognize helix distortion."),
            ("Excision / Processing", "Dual endonucleases incise on both sides of the lesion to remove a short oligonucleotide patch."),
            ("Synthesis", "DNA polymerase fills the gap using the undamaged complementary strand."),
            ("Ligation", "DNA ligase seals the repaired backbone."),
        ],
        "caveat": "Conceptual patch excision; real NER excises ~12 nt (prokaryotes) or ~24-30 nt (eukaryotes).",
        "evidence_type": EVIDENCE_TYPE,
    },
    "MMR": {
        "id": "MMR",
        "name": "Mismatch Repair (MMR)",
        "handles": ["replication_mismatch", "replication_slippage_indel"],
        "typical_fidelity": "high",
        "key_actors": ["MutS homologs (MSH2/MSH6/MSH3)", "MutL homologs (MLH1/PMS2)", "Exonuclease (EXO1)", "Pol delta", "DNA ligase I"],
        "summary": (
            "Scans newly replicated DNA for base-base mismatches and small insertion-deletion "
            "loops caused by polymerase slippage, excising the nascent error segment and "
            "resynthesizing against the parental template."
        ),
        "steps_template": [
            ("Damage Recognition", "MutS-like complexes scan newly synthesized DNA and bind the mismatch or small indel loop."),
            ("Excision / Processing", "Strand-discrimination signals direct MutL/EXO1 to excise a segment of the newly synthesized strand."),
            ("Synthesis", "DNA polymerase resynthesizes the gap accurately using the parental template."),
            ("Ligation", "DNA ligase closes the backbone nick."),
        ],
        "caveat": "Conceptual strand-directed correction; assumes the undamaged input represents the parental template.",
        "evidence_type": EVIDENCE_TYPE,
    },
    "HR": {
        "id": "HR",
        "name": "Homologous Recombination (HR)",
        "handles": ["dsb", "crosslinking", "ionizing_break_deletion"],
        "typical_fidelity": "high",
        "key_actors": ["MRN complex", "CtIP / resection nucleases", "RAD51", "BRCA1/BRCA2", "DNA polymerase", "DNA ligase"],
        "summary": (
            "High-fidelity double-strand break (DSB) repair pathway available primarily in S/G2 "
            "phase when a sister chromatid provides an exact homologous template for accurate "
            "resynthesis across both broken strands."
        ),
        "steps_template": [
            ("Damage Recognition", "The MRN complex senses the double-strand break and activates damage signaling."),
            ("Excision / Processing", "5'->3' end resection creates 3' single-stranded overhangs coated by RPA and RAD51."),
            ("Synthesis", "Strand invasion finds the homologous template (sister chromatid) and copies missing sequence accurately."),
            ("Ligation", "Junctions resolve and DNA ligase seals both strands, restoring original sequence."),
        ],
        "caveat": "Assumes an identical sister-chromatid template is available (S/G2-like context).",
        "evidence_type": EVIDENCE_TYPE,
    },
    "NHEJ": {
        "id": "NHEJ",
        "name": "Non-Homologous End Joining (NHEJ)",
        "handles": ["dsb", "ionizing_break_deletion"],
        "typical_fidelity": "error_prone",
        "key_actors": ["Ku70/Ku80 heterodimer", "DNA-PKcs", "Artemis nuclease", "Pol mu/lambda", "XRCC4 / DNA ligase IV"],
        "summary": (
            "Fast, template-independent double-strand break repair active throughout the cell "
            "cycle. Directly trims and ligates broken DNA ends, which frequently introduces small "
            "insertions or deletions (indels) at the junction."
        ),
        "steps_template": [
            ("Damage Recognition", "Ku70/Ku80 rapidly binds the exposed broken DNA ends."),
            ("Excision / Processing", "End-processing enzymes (e.g., Artemis) trim incompatible overhangs — risking loss of 1-3 nt."),
            ("Synthesis", "Short template-independent gap filling may insert 1-2 nt before joining."),
            ("Ligation", "XRCC4/DNA ligase IV directly joins the processed ends, often leaving a small scar."),
        ],
        "caveat": "NHEJ is often accurate for clean ends in vivo, but this educational model demonstrates its characteristic small-indel risk.",
        "evidence_type": EVIDENCE_TYPE,
    },
}


def list_repair_catalog() -> list[dict]:
    """Return all repair pathway catalog entries."""
    return [dict(v) for v in REPAIR_CATALOG.values()]


def _induce_nhej_scar(seq: str, pos: int, rng: random.Random) -> tuple[str, str]:
    """Apply a small conceptual 1-3 nt deletion or 1 nt insertion near break site."""
    idx = max(0, min(pos - 1, len(seq) - 1))
    if len(seq) <= 4:
        return seq, "Ends joined with no extra loss (sequence too short for deletion)."
    if rng.random() < 0.7:
        del_len = min(rng.choice([1, 2, 3]), len(seq) - idx)
        removed = seq[idx : idx + del_len]
        new_seq = seq[:idx] + seq[idx + del_len :]
        return new_seq, f"NHEJ end-trimming deleted {del_len} nt ('{removed}') at position {idx + 1}."
    ins_base = rng.choice(["A", "C", "G", "T"])
    new_seq = seq[:idx] + ins_base + seq[idx:]
    return new_seq, f"NHEJ template-independent fill inserted '{ins_base}' at position {idx + 1}."


def simulate_dna_repair(
    original_sequence: str,
    damaged_sequence: str,
    lesions: list[dict],
    pathway: str = "AUTO",
    seed: Optional[int] = 42,
) -> dict:
    """Apply a conceptual DNA repair pathway to damaged DNA and lesions.

    Args:
        original_sequence: Intact wildtype 5'->3' DNA (used as template reference for HR/BER/NER/MMR).
        damaged_sequence: DNA sequence after damage simulation.
        lesions: List of lesion dicts emitted by ``simulate_dna_damage``.
        pathway: One of ``BER``, ``NER``, ``MMR``, ``HR``, ``NHEJ``, or ``AUTO``.
        seed: Optional integer seed for deterministic NHEJ scar simulation.

    Raises:
        ValueError: On invalid DNA inputs or unknown pathway.
    """
    orig = validate_dna_for_damage(original_sequence)
    dmg = validate_dna_for_damage(damaged_sequence)
    pw_raw = (pathway or "AUTO").strip().upper()

    if pw_raw == "AUTO":
        if lesions:
            dtype = lesions[0].get("damage_type", "")
            pw = DAMAGE_CATALOG.get(dtype, {}).get("typical_repair", "BER")
        else:
            pw = "BER"
    else:
        pw = pw_raw

    if pw not in REPAIR_CATALOG:
        raise ValueError(
            f"Unknown repair pathway '{pathway}'. Valid pathways: AUTO, {', '.join(REPAIR_CATALOG.keys())}."
        )

    info = REPAIR_CATALOG[pw]
    actual_seed = 42 if seed is None else int(seed)
    rng = random.Random(actual_seed)

    if not lesions:
        return {
            "schema_version": "1.0",
            "module": "damage.repair",
            "sutra_version": SUTRA_VERSION,
            "evidence_type": EVIDENCE_TYPE,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "pathway": pw,
            "pathway_info": dict(info),
            "pathway_match": "not_applicable",
            "fidelity_status": "restored",
            "repaired_sequence": orig,
            "original_sha256": sha256_text(orig),
            "damaged_sha256": sha256_text(dmg),
            "repaired_sha256": sha256_text(orig),
            "lesion_outcomes": [],
            "timeline": [
                {
                    "step": 1,
                    "stage": "Scan Complete",
                    "detail": "No lesions were supplied to repair; sequence remains identical to input.",
                    "status": "ok",
                }
            ],
            "caveats": [info["caveat"]],
            "disclaimer": DAMAGE_DISCLAIMER,
        }

    # Evaluate compatibility between chosen pathway and lesions
    handles = set(info["handles"])
    matched_count = sum(1 for les in lesions if les.get("damage_type") in handles)
    if matched_count == len(lesions):
        pathway_match = "canonical"
    elif matched_count > 0:
        pathway_match = "partial"
    else:
        pathway_match = "mismatched"

    lesion_outcomes: list[dict] = []
    caveats: list[str] = [info["caveat"]]
    error_notes: list[str] = []

    if pathway_match == "mismatched":
        # Non-canonical pathway cannot cleanly fix these lesions in this conceptual model
        repaired_seq = dmg
        fidelity_status = "unresolved"
        caveats.append(
            f"{pw} is not the canonical pathway for the selected lesion type(s); "
            f"lesions remain unresolved or unrepaired in this conceptual model."
        )
        for les in lesions:
            lesion_outcomes.append({
                "lesion_id": les.get("lesion_id"),
                "damage_type": les.get("damage_type"),
                "position": les.get("position"),
                "status": "unresolved",
                "note": f"{pw} does not canonically recognize '{les.get('damage_type')}'. Recommended: {les.get('recommended_repair')}.",
            })
        outcome_detail = (
            f"Pathway mismatch: {pw} left {len(lesions)} lesion(s) unresolved "
            f"(recommended: {lesions[0].get('recommended_repair')})."
        )
        outcome_status = "unresolved"

    elif pw == "NHEJ":
        # Error-prone joining model: introduces a small indel scar at the first break/lesion site
        # (even if the initial damage was a deletion, further end processing trims/modifies junction).
        repaired_seq = dmg
        first_pos = lesions[0].get("position", max(1, len(repaired_seq) // 2))
        repaired_seq, scar_note = _induce_nhej_scar(repaired_seq, int(first_pos), rng)
        error_notes.append(scar_note)
        fidelity_status = "error_introduced"
        for les in lesions:
            lesion_outcomes.append({
                "lesion_id": les.get("lesion_id"),
                "damage_type": les.get("damage_type"),
                "position": les.get("position"),
                "status": "error_introduced",
                "note": scar_note if les is lesions[0] else "Joined via error-prone end-processing concept.",
            })
        outcome_detail = f"Break ligated via NHEJ, but with potential sequence scar: {scar_note}"
        outcome_status = "error_introduced"

    elif pw in ("BER", "NER", "MMR", "HR"):
        # High-fidelity template-guided pathways restore the original sequence for handled lesions
        if pathway_match == "canonical":
            repaired_seq = orig
            fidelity_status = "restored"
            for les in lesions:
                lesion_outcomes.append({
                    "lesion_id": les.get("lesion_id"),
                    "damage_type": les.get("damage_type"),
                    "position": les.get("position"),
                    "status": "restored",
                    "note": f"Conceptually restored by {pw} using intact template strand.",
                })
            outcome_detail = f"All {len(lesions)} lesion(s) conceptually restored with high fidelity by {pw}."
            outcome_status = "restored"
        else:
            # Partial match: sequence keeps damaged state with warning
            repaired_seq = dmg
            fidelity_status = "error_introduced"
            for les in lesions:
                ok = les.get("damage_type") in handles
                lesion_outcomes.append({
                    "lesion_id": les.get("lesion_id"),
                    "damage_type": les.get("damage_type"),
                    "position": les.get("position"),
                    "status": "restored" if ok else "unresolved",
                    "note": f"Handled by {pw}." if ok else f"Outside canonical {pw} scope (try {les.get('recommended_repair')}).",
                })
            outcome_detail = f"{pw} partially addressed {matched_count}/{len(lesions)} lesion(s); remaining damage persists."
            outcome_status = "error_introduced"
    else:  # pragma: no cover
        repaired_seq = dmg
        fidelity_status = "unresolved"
        outcome_detail = "Unrecognized repair state."
        outcome_status = "unresolved"

    timeline = []
    for idx, (stage, detail) in enumerate(info["steps_template"], start=1):
        timeline.append({
            "step": idx,
            "stage": stage,
            "detail": detail,
            "status": "completed" if pathway_match != "mismatched" else ("warning" if idx == 1 else "skipped"),
        })
    timeline.append({
        "step": len(info["steps_template"]) + 1,
        "stage": "Outcome",
        "detail": outcome_detail,
        "status": outcome_status,
    })

    return {
        "schema_version": "1.0",
        "module": "damage.repair",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "pathway": pw,
        "pathway_info": dict(info),
        "pathway_match": pathway_match,
        "fidelity_status": fidelity_status,
        "repaired_sequence": repaired_seq,
        "original_sha256": sha256_text(orig),
        "damaged_sha256": sha256_text(dmg),
        "repaired_sha256": sha256_text(repaired_seq),
        "error_notes": error_notes,
        "lesion_outcomes": lesion_outcomes,
        "timeline": timeline,
        "caveats": caveats,
        "disclaimer": DAMAGE_DISCLAIMER,
    }
