"""End-to-end DNA Damage -> Optional Repair -> Mutation Consequence -> Protein Delta pipeline.

Reuses existing ``mutation``, ``rna``, and ``protein`` pure-Python engines.
Zero web-framework imports.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from damage.models import (
    DAMAGE_DISCLAIMER,
    EVIDENCE_TYPE,
    simulate_dna_damage,
)
from damage.repair import simulate_dna_repair
from mutation.pipeline import analyze_mutation
from protein.properties import analyze_protein_properties


def _safe_protein_summary(aa_seq: str, label: str) -> Optional[dict]:
    """Compute protein physicochemical summary when sequence has >= 1 valid AA."""
    clean = (aa_seq or "").replace("*", "").strip()
    if not clean:
        return None
    try:
        res = analyze_protein_properties(clean, sequence_id=label, source="damage-pipeline")
        return {
            "length": res["length"],
            "molecular_weight_da": res["molecular_weight"]["average_da"],
            "isoelectric_point": res["isoelectric_point"],
            "net_charge_ph74": res["net_charge_at_7_4"],
            "gravy": res["gravy"],
            "aromaticity": res["aromaticity"],
            "cysteine_count": res["aa_counts"].get("C", 0),
        }
    except ValueError:
        return None


def _compute_protein_delta(wt_aa: str, alt_aa: str) -> dict:
    wt_props = _safe_protein_summary(wt_aa, "WT")
    alt_props = _safe_protein_summary(alt_aa, "RESULT")
    if not wt_props or not alt_props:
        return {
            "available": False,
            "reason": "One or both translated sequences contain no non-stop amino acids.",
            "wt": wt_props,
            "result": alt_props,
            "deltas": None,
        }
    return {
        "available": True,
        "wt": wt_props,
        "result": alt_props,
        "deltas": {
            "length": alt_props["length"] - wt_props["length"],
            "molecular_weight_da": round(alt_props["molecular_weight_da"] - wt_props["molecular_weight_da"], 2),
            "isoelectric_point": round(alt_props["isoelectric_point"] - wt_props["isoelectric_point"], 3),
            "net_charge_ph74": round(alt_props["net_charge_ph74"] - wt_props["net_charge_ph74"], 3),
            "gravy": round(alt_props["gravy"] - wt_props["gravy"], 4),
            "cysteine_count": alt_props["cysteine_count"] - wt_props["cysteine_count"],
        },
    }


def _build_consequence_chain(wt_seq: str, target_seq: str, label: str, genetic_code: int) -> dict:
    if wt_seq == target_seq:
        wt_mut = analyze_mutation(
            wt_sequence=wt_seq,
            mode="pair",
            mut_sequence=wt_seq,
            wt_sequence_id="WILDTYPE",
            mut_sequence_id=label,
            genetic_code=genetic_code,
        )
        wt_aa = wt_mut["wildtype"]["protein"]
        return {
            "changed": False,
            "consequence_class": "unchanged",
            "consequence_label": "Unchanged",
            "consequence_summary": "DNA sequence matches wildtype — no coding sequence change.",
            "wt_mrna": wt_mut["wildtype"]["mrna"],
            "result_mrna": wt_mut["mutant"]["mrna"],
            "wt_protein": wt_aa,
            "result_protein": wt_mut["mutant"]["protein"],
            "amino_acid_delta": _compute_protein_delta(wt_aa, wt_mut["mutant"]["protein"]),
            "codon_changes": [],
            "mutation_result": wt_mut,
        }

    mut = analyze_mutation(
        wt_sequence=wt_seq,
        mode="pair",
        mut_sequence=target_seq,
        wt_sequence_id="WILDTYPE",
        mut_sequence_id=label,
        genetic_code=genetic_code,
    )
    wt_aa = mut["wildtype"]["protein"]
    alt_aa = mut["mutant"]["protein"]
    changed_codons = [
        c for c in mut.get("codon_comparison", [])
        if c.get("dna_changed") or c.get("aa_changed")
    ][:25]

    return {
        "changed": True,
        "consequence_class": mut.get("consequence", "changed"),
        "consequence_label": mut.get("consequence_label", "Changed"),
        "consequence_summary": mut.get("description", "Sequence changed relative to wildtype."),
        "wt_mrna": mut["wildtype"]["mrna"],
        "result_mrna": mut["mutant"]["mrna"],
        "wt_protein": wt_aa,
        "result_protein": alt_aa,
        "amino_acid_delta": _compute_protein_delta(wt_aa, alt_aa),
        "codon_changes": changed_codons,
        "mutation_result": mut,
    }


def _context_note(damage_type: str, consequence_class: str, repair_fidelity: Optional[str]) -> str:
    if repair_fidelity == "restored":
        return (
            "With conceptual template-guided repair restoring the wildtype sequence, downstream mRNA "
            "and protein coding integrity are maintained. In living cells, persistent or unrepaired "
            f"{damage_type} lesions can still elevate mutational burden depending on cell-cycle state "
            "and pathway efficiency."
        )
    cls_l = (consequence_class or "").lower()
    if "frameshift" in cls_l or "nonsense" in cls_l or "start" in cls_l:
        return (
            f"Computational consequence '{consequence_class}' substantially alters reading frame or "
            "terminates translation early. In real biology, such changes may trigger nonsense-mediated "
            "decay or disrupt protein folding — this sequence-level model does NOT prove disease causation."
        )
    if "missense" in cls_l:
        return (
            "Computational missense change alters one or more amino acids; functional impact depends on "
            "residue burial, active-site proximity, conservation, and post-translational context. "
            "Inspect in Protein Explorer or Structure 3D; do NOT treat as clinical pathogenicity."
        )
    if "synonymous" in cls_l:
        return (
            "Codon changed without altering the encoded amino acid. While chemically conservative at the "
            "protein level, synonymous changes can occasionally affect splicing, codon usage, or mRNA "
            "stability in vivo (not modeled here)."
        )
    return (
        "Sequence-level marker or context note only. Structural and pathway effects depend on real "
        "cellular context, chromatin accessibility, and repair timing."
    )


def run_damage_repair_pipeline(
    dna_sequence: str,
    damage_type: str = "uv_pyrimidine_dimer",
    intensity: str = "medium",
    seed: Optional[int] = 42,
    positions: Optional[list[int]] = None,
    repair_pathway: Optional[str] = None,
    genetic_code: int = 1,
    sequence_id: str = "INPUT_DNA",
) -> dict:
    """Run full Normal DNA -> Damage -> Optional Repair -> Consequence -> Protein Delta."""
    damage_res = simulate_dna_damage(
        dna_sequence=dna_sequence,
        damage_type=damage_type,
        intensity=intensity,
        seed=seed,
        positions=positions,
        sequence_id=sequence_id,
    )

    wt_seq = damage_res["original_sequence"]
    dmg_seq = damage_res["damaged_sequence"]

    damaged_consequence = _build_consequence_chain(wt_seq, dmg_seq, "DAMAGED", genetic_code)

    repair_res = None
    final_consequence = damaged_consequence
    final_seq = dmg_seq
    repair_fidelity = None

    if repair_pathway:
        repair_res = simulate_dna_repair(
            original_sequence=wt_seq,
            damaged_sequence=dmg_seq,
            lesions=damage_res["lesions"],
            pathway=repair_pathway,
            seed=seed,
        )
        final_seq = repair_res["repaired_sequence"]
        repair_fidelity = repair_res["fidelity_status"]
        final_consequence = _build_consequence_chain(wt_seq, final_seq, f"REPAIRED_{repair_res['pathway']}", genetic_code)

    return {
        "schema_version": "1.0",
        "module": "damage.pipeline",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "sequence_id": sequence_id,
        "genetic_code": genetic_code,
        "damage": damage_res,
        "repair": repair_res,
        "unrepaired_consequence": {k: v for k, v in damaged_consequence.items() if k != "mutation_result"},
        "final_sequence": final_seq,
        "final_consequence": {k: v for k, v in final_consequence.items() if k != "mutation_result"},
        "context_note": _context_note(damage_type, final_consequence["consequence_class"], repair_fidelity),
        "disclaimer": DAMAGE_DISCLAIMER,
    }
