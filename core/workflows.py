"""Declarative JSON workflow builder & runner with preset templates.

Pure Python, zero web-framework imports.
Chains real SŪTRA pure-Python engines with step-by-step provenance logging.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from comparison.msa import compute_star_msa
from core.sequence import Sequence
from core.version import SUTRA_VERSION
from damage import run_damage_repair_pipeline
from dna.composition import gc_content, nucleotide_counts
from file_io.fasta import read_fasta
from knowledge import generate_biological_story
from protein.properties import analyze_protein_properties
from rna.transcription import transcribe_dna_to_rna
from rna.translation import translate_rna

_REPO_ROOT = Path(__file__).resolve().parent.parent

VALID_STEPS = frozenset({
    "fasta_load",
    "dna_stats",
    "damage_sim",
    "repair_sim",
    "rna_translate",
    "protein_analyze",
    "knowledge_story",
    "msa_compare",
})

WORKFLOW_TEMPLATES: dict[str, dict] = {
    "insulin_full_thread": {
        "id": "insulin_full_thread",
        "name": "Insulin Full Thread",
        "description": "Load human INS sample -> DNA stats -> Transcription/Translation -> Protein properties -> Grounded Biological Story.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "dna_stats", "params": {}},
            {"step": "rna_translate", "params": {"genetic_code": 1}},
            {"step": "protein_analyze", "params": {}},
            {"step": "knowledge_story", "params": {"query": "insulin"}},
        ],
    },
    "mutation_damage_audit": {
        "id": "mutation_damage_audit",
        "name": "Mutation & Damage Audit",
        "description": "Load human INS CDS -> Simulate oxidation damage -> Conceptual BER repair -> Protein property check.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "damage_sim", "params": {"damage_type": "oxidation", "intensity": "medium", "seed": 42}},
            {"step": "repair_sim", "params": {"pathway": "BER", "seed": 42}},
            {"step": "rna_translate", "params": {"genetic_code": 1}},
            {"step": "protein_analyze", "params": {}},
        ],
    },
    "human_mouse_comparative": {
        "id": "human_mouse_comparative",
        "name": "Human vs Mouse Comparative Report",
        "description": "Load bundled human INS and mouse Ins2 FASTAs -> DNA stats -> Lightweight star MSA conservation.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "dna_stats", "params": {}},
            {"step": "msa_compare", "params": {"compare_sample": "mouse_insulin_NM_008387.fasta"}},
        ],
    },
}


def list_workflow_templates() -> list[dict]:
    return [dict(v) for v in WORKFLOW_TEMPLATES.values()]


def _load_sample_seq(filename: str) -> tuple[str, str]:
    safe = Path(filename).name
    target = _REPO_ROOT / "sample_data" / safe
    if not target.is_file():
        raise ValueError(f"Bundled sample file not found: {safe}")
    seqs = read_fasta(target)
    if not seqs:
        raise ValueError(f"No sequences found in sample file: {safe}")
    return seqs[0].id, seqs[0].seq


def run_workflow(
    steps: list[dict],
    initial_sequence: Optional[str] = None,
    initial_id: str = "WORKFLOW_SEQ",
    workflow_name: str = "Custom Workflow",
    progress_cb: Optional[Callable[[int, int, Optional[dict]], None]] = None,
    is_cancelled_cb: Optional[Callable[[], bool]] = None,
) -> dict:
    """Validate and execute a declarative workflow step sequence."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("Workflow must define at least one step.")
    for s in steps:
        sname = str(s.get("step") or "")
        if sname not in VALID_STEPS:
            raise ValueError(f"Unknown workflow step '{sname}'. Valid steps: {', '.join(sorted(VALID_STEPS))}.")

    state: dict = {
        "sequence_id": initial_id,
        "dna_sequence": "".join((initial_sequence or "").upper().split()) or None,
        "protein_sequence": None,
        "last_damage": None,
    }
    outputs: dict = {}
    provenance_log: list[dict] = []
    total = len(steps)

    for idx, entry in enumerate(steps, start=1):
        if is_cancelled_cb and is_cancelled_cb():
            return {
                "workflow_name": workflow_name,
                "status": "cancelled",
                "completed_steps": idx - 1,
                "total_steps": total,
                "provenance_log": provenance_log,
                "outputs": outputs,
            }
        sname = str(entry["step"])
        params = entry.get("params") or {}
        step_result: dict = {}

        if sname == "fasta_load":
            if state["dna_sequence"] and not params.get("sample"):
                step_result = {"sequence_id": state["sequence_id"], "length_nt": len(state["dna_sequence"]), "source": "provided_input"}
            else:
                sample = str(params.get("sample") or "insulin_NM_000207.fasta")
                sid, seq = _load_sample_seq(sample)
                state["sequence_id"] = sid
                state["dna_sequence"] = seq
                step_result = {"sequence_id": sid, "length_nt": len(seq), "source": f"sample_data/{Path(sample).name}"}

        elif sname == "dna_stats":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("dna_stats requires a DNA sequence (run fasta_load or pass initial_sequence).")
            seq_obj = Sequence(id=state["sequence_id"], description="", seq=seq)
            step_result = {
                "sequence_id": state["sequence_id"],
                "length_nt": len(seq),
                "gc_percent": round(gc_content(seq_obj), 2),
                "base_counts": nucleotide_counts(seq_obj),
                "sha256": hashlib.sha256(seq.encode("utf-8")).hexdigest(),
            }

        elif sname == "damage_sim":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("damage_sim requires a DNA sequence.")
            dmg_type = str(params.get("damage_type") or "oxidation")
            intensity = str(params.get("intensity") or "medium")
            seed = int(params.get("seed", 42))
            res = run_damage_repair_pipeline(seq, damage_type=dmg_type, intensity=intensity, seed=seed, sequence_id=state["sequence_id"])
            state["last_damage"] = res
            step_result = {
                "damage_type": dmg_type,
                "lesion_count": res["damage"]["lesion_count"],
                "unrepaired_consequence": res["unrepaired_consequence"]["consequence_class"],
                "evidence_type": res["evidence_type"],
            }

        elif sname == "repair_sim":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("repair_sim requires a DNA sequence.")
            pw = str(params.get("pathway") or "BER")
            seed = int(params.get("seed", 42))
            if state["last_damage"]:
                d = state["last_damage"]["damage"]
                res = run_damage_repair_pipeline(
                    d["original_sequence"],
                    damage_type=d["parameters"]["damage_type"],
                    intensity=d["parameters"]["intensity"],
                    seed=seed,
                    repair_pathway=pw,
                    sequence_id=state["sequence_id"],
                )
            else:
                res = run_damage_repair_pipeline(seq, damage_type="oxidation", seed=seed, repair_pathway=pw, sequence_id=state["sequence_id"])
            state["last_damage"] = res
            step_result = {
                "pathway": res["repair"]["pathway"],
                "fidelity_status": res["repair"]["fidelity_status"],
                "final_consequence": res["final_consequence"]["consequence_class"],
            }

        elif sname == "rna_translate":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("rna_translate requires a DNA sequence.")
            gc_id = int(params.get("genetic_code", 1))
            mrna = transcribe_dna_to_rna(seq, strand="coding")
            start = mrna.find("AUG")
            orf = mrna[start:] if start >= 0 else mrna
            tr = translate_rna(orf, genetic_code=gc_id, stop_at_first_stop=True, include_stop=False)
            state["protein_sequence"] = tr["protein_sequence"]
            step_result = {
                "mrna_length_nt": len(mrna),
                "protein_length_aa": tr["amino_acid_length"],
                "protein_preview": tr["protein_sequence"][:60],
                "genetic_code": gc_id,
            }

        elif sname == "protein_analyze":
            aa = state["protein_sequence"]
            if not aa:
                raise ValueError("protein_analyze requires a translated protein (run rna_translate first).")
            props = analyze_protein_properties(aa, sequence_id=state["sequence_id"], source="workflow")
            step_result = {
                "length": props["length"],
                "molecular_weight_da": props["molecular_weight"]["average_da"],
                "isoelectric_point": props["isoelectric_point"],
                "gravy": props["gravy"],
            }

        elif sname == "knowledge_story":
            query = str(params.get("query") or state["sequence_id"])
            story = generate_biological_story(query)
            step_result = {
                "query": query,
                "found": story["found"],
                "linked_stage_count": story.get("linked_stage_count", 0),
                "missing_links": story.get("missing_links", []),
            }

        elif sname == "msa_compare":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("msa_compare requires a primary DNA sequence.")
            other_file = str(params.get("compare_sample") or "mouse_insulin_NM_008387.fasta")
            oid, oseq = _load_sample_seq(other_file)
            msa = compute_star_msa([
                {"id": state["sequence_id"], "sequence": seq},
                {"id": oid, "sequence": oseq},
            ])
            step_result = {
                "sequence_count": msa["sequence_count"],
                "alignment_length": msa["alignment_length"],
                "mean_conservation": msa["mean_conservation"],
                "conserved_region_count": len(msa["conserved_regions"]),
                "method": msa["method"],
            }

        outputs[sname] = step_result
        provenance_log.append({
            "step_index": idx,
            "step": sname,
            "params": params,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "status": "completed",
        })
        if progress_cb:
            progress_cb(idx, total, {"last_step": sname, "completed": idx, "total": total})

    return {
        "schema_version": "1.0",
        "workflow_name": workflow_name,
        "sutra_version": SUTRA_VERSION,
        "status": "completed",
        "completed_steps": total,
        "total_steps": total,
        "provenance_log": provenance_log,
        "outputs": outputs,
    }
