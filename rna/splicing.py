"""Pre-mRNA processing, canonical GT-AG heuristic scan, and alternative splicing.

Pure-Python module with zero web-framework imports.
Explicitly labels canonical motif scans as ``"heuristic_motif_scan"`` (NOT a
full spliceosome or ML predictor like SpliceAI).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from damage.models import validate_dna_for_damage
from protein.properties import analyze_protein_properties
from rna.transcription import transcribe_dna_to_rna
from rna.translation import translate_rna

EVIDENCE_TYPE = "heuristic_motif_scan"
POLY_A_MOTIFS = ("AATAAA", "ATTAAA")


def _safe_prot_stats(aa: str, label: str) -> Optional[dict]:
    clean = (aa or "").replace("*", "").strip()
    if not clean:
        return None
    try:
        res = analyze_protein_properties(clean, sequence_id=label, source="splicing-isoform")
        return {
            "length": res["length"],
            "molecular_weight_da": res["molecular_weight"]["average_da"],
            "isoelectric_point": res["isoelectric_point"],
            "net_charge_ph74": res["net_charge_at_7_4"],
            "gravy": res["gravy"],
        }
    except ValueError:
        return None


def _translate_mrna(mrna: str, genetic_code: int) -> str:
    # Start from first AUG if present; otherwise frame 1
    start_idx = mrna.find("AUG")
    orf = mrna[start_idx:] if start_idx >= 0 else mrna
    res = translate_rna(orf, genetic_code=genetic_code, stop_at_first_stop=True, include_stop=False)
    return res["protein_sequence"] if isinstance(res, dict) else str(res)


def scan_splice_motifs(dna_seq: str, min_intron: int = 12, max_intron: int = 2000) -> dict:
    """Lightweight heuristic scan for canonical GT..AG donor/acceptor pairs and poly-A signals."""
    donors = [i + 1 for i in range(len(dna_seq) - 1) if dna_seq[i : i + 2] == "GT"]
    acceptors = [i + 1 for i in range(len(dna_seq) - 1) if dna_seq[i : i + 2] == "AG"]
    poly_a = []
    for motif in POLY_A_MOTIFS:
        idx = dna_seq.find(motif)
        while idx != -1:
            poly_a.append({"motif": motif, "position_1based": idx + 1, "end_1based": idx + len(motif)})
            idx = dna_seq.find(motif, idx + 1)

    candidate_introns = []
    for d in donors:
        for a in acceptors:
            intron_len = (a + 1) - d + 1
            if min_intron <= intron_len <= max_intron:
                candidate_introns.append({
                    "donor_gt_pos": d,
                    "acceptor_ag_pos": a,
                    "intron_start": d,
                    "intron_end": a + 1,
                    "length_nt": intron_len,
                })
                break
        if len(candidate_introns) >= 20:
            break

    return {
        "evidence_type": EVIDENCE_TYPE,
        "donor_gt_positions": donors[:40],
        "acceptor_ag_positions": acceptors[:40],
        "candidate_introns": candidate_introns,
        "poly_a_signals": sorted(poly_a, key=lambda x: x["position_1based"]),
        "note": "Lightweight canonical GT..AG & AATAAA/ATTAAA motif scan — NOT a spliceosome or ML predictor (e.g., SpliceAI).",
    }


def _normalize_exons(exons: list[dict | list | tuple], seq_len: int) -> list[dict]:
    normalized: list[dict] = []
    for idx, ex in enumerate(exons, start=1):
        if isinstance(ex, dict):
            s = int(ex["start"])
            e = int(ex["end"])
            label = str(ex.get("name") or f"Exon {idx}")
        else:
            s, e = int(ex[0]), int(ex[1])
            label = f"Exon {idx}"
        if s < 1 or e < s or e > seq_len:
            raise ValueError(f"Exon coordinate ({s}, {e}) is invalid for sequence length {seq_len}.")
        normalized.append({"index": idx, "name": label, "start": s, "end": e, "length": e - s + 1})
    normalized.sort(key=lambda x: x["start"])
    for prev, curr in zip(normalized, normalized[1:]):
        if curr["start"] <= prev["end"]:
            raise ValueError(f"Exons overlap: {prev['name']} ({prev['start']}-{prev['end']}) and {curr['name']} ({curr['start']}-{curr['end']}).")
    return normalized


def _infer_exons_from_scan(dna_seq: str, scan: dict) -> list[dict]:
    """Derive a non-overlapping exon layout from the first well-formed candidate intron(s)."""
    seq_len = len(dna_seq)
    introns: list[dict] = []
    last_end = 0
    for cand in scan["candidate_introns"]:
        if cand["intron_start"] > last_end + 3 and cand["intron_end"] < seq_len - 3:
            introns.append(cand)
            last_end = cand["intron_end"]
            if len(introns) >= 2:
                break
    if not introns:
        return [{"index": 1, "name": "Exon 1", "start": 1, "end": seq_len, "length": seq_len}]
    exons = []
    cursor = 1
    for idx, intr in enumerate(introns, start=1):
        exons.append({"index": idx, "name": f"Exon {idx}", "start": cursor, "end": intr["intron_start"] - 1, "length": intr["intron_start"] - cursor})
        cursor = intr["intron_end"] + 1
    exons.append({"index": len(introns) + 1, "name": f"Exon {len(introns) + 1}", "start": cursor, "end": seq_len, "length": seq_len - cursor + 1})
    return exons


def _splice_exons(dna_seq: str, exons: list[dict], genetic_code: int, label: str) -> dict:
    mature_dna = "".join(dna_seq[ex["start"] - 1 : ex["end"]] for ex in exons)
    mature_mrna = transcribe_dna_to_rna(mature_dna, strand="coding")
    protein = _translate_mrna(mature_mrna, genetic_code=genetic_code)
    stats = _safe_prot_stats(protein, label)
    return {
        "label": label,
        "exons_included": [ex["name"] for ex in exons],
        "mature_dna": mature_dna,
        "mature_mrna": mature_mrna,
        "mature_length_nt": len(mature_mrna),
        "protein": protein,
        "protein_length_aa": len(protein),
        "protein_properties": stats,
    }


def analyze_splicing(
    dna_sequence: str,
    exons: Optional[list[dict | list | tuple]] = None,
    skip_exon_index: Optional[int] = None,
    variant_position: Optional[int] = None,
    genetic_code: int = 1,
    sequence_id: str = "PRE_MRNA",
) -> dict:
    """Analyze pre-mRNA exons/introns, 5' cap/poly-A, alternative splicing, and splice-site disruption."""
    dna_seq = validate_dna_for_damage(dna_sequence)
    seq_len = len(dna_seq)
    scan = scan_splice_motifs(dna_seq)

    if exons:
        exon_list = _normalize_exons(exons, seq_len)
        exon_source = "user_defined"
    else:
        exon_list = _infer_exons_from_scan(dna_seq, scan)
        exon_source = "heuristic_motif_scan"

    # Build intron records between consecutive exons and validate canonical GT..AG junctions
    introns = []
    for i in range(len(exon_list) - 1):
        i_start = exon_list[i]["end"] + 1
        i_end = exon_list[i + 1]["start"] - 1
        if i_end >= i_start:
            is_seq = dna_seq[i_start - 1 : i_end]
            donor = is_seq[:2] if len(is_seq) >= 2 else is_seq
            acceptor = is_seq[-2:] if len(is_seq) >= 2 else is_seq
            introns.append({
                "index": i + 1,
                "name": f"Intron {i + 1}",
                "start": i_start,
                "end": i_end,
                "length": i_end - i_start + 1,
                "donor_dinucleotide": donor,
                "acceptor_dinucleotide": acceptor,
                "is_canonical_gt_ag": (donor == "GT" and acceptor == "AG"),
            })

    # Optional splice-site variant disruption check
    splice_variant_warning = None
    if variant_position is not None:
        vp = int(variant_position)
        if vp < 1 or vp > seq_len:
            raise ValueError(f"variant_position {vp} is out of range (1..{seq_len}).")
        for intr in introns:
            if intr["start"] <= vp <= intr["start"] + 1:
                splice_variant_warning = (
                    f"Position {vp} lies inside the {intr['name']} 5' donor dinucleotide ({intr['donor_dinucleotide']} "
                    f"at {intr['start']}-{intr['start']+1}). Heuristic warning: disrupting a canonical GT donor "
                    "site may impair splicing or induce exon skipping / intron retention (experimental validation required)."
                )
                break
            if intr["end"] - 1 <= vp <= intr["end"]:
                splice_variant_warning = (
                    f"Position {vp} lies inside the {intr['name']} 3' acceptor dinucleotide ({intr['acceptor_dinucleotide']} "
                    f"at {intr['end']-1}-{intr['end']}). Heuristic warning: disrupting a canonical AG acceptor "
                    "site may impair splicing (experimental validation required)."
                )
                break
        if splice_variant_warning is None:
            splice_variant_warning = (
                f"Position {vp} is outside the canonical GT/AG intron dinucleotides of the modeled junctions "
                "(cryptic splice sites, branchpoints, and ESE/ESS motifs are not evaluated)."
            )

    isoform_a = _splice_exons(dna_seq, exon_list, genetic_code, "Isoform A (all exons)")

    isoform_b = None
    isoform_diff = None
    if len(exon_list) >= 3:
        target_skip = 2 if skip_exon_index is None else int(skip_exon_index)
        kept = [ex for idx, ex in enumerate(exon_list, start=1) if idx != target_skip]
        if len(kept) != len(exon_list):
            isoform_b = _splice_exons(dna_seq, kept, genetic_code, f"Isoform B (skip Exon {target_skip})")
            pa = isoform_a["protein_properties"]
            pb = isoform_b["protein_properties"]
            isoform_diff = {
                "skipped_exon_index": target_skip,
                "mrna_length_delta_nt": isoform_b["mature_length_nt"] - isoform_a["mature_length_nt"],
                "protein_length_delta_aa": isoform_b["protein_length_aa"] - isoform_a["protein_length_aa"],
                "mw_delta_da": round(pb["molecular_weight_da"] - pa["molecular_weight_da"], 2) if (pa and pb) else None,
                "pi_delta": round(pb["isoelectric_point"] - pa["isoelectric_point"], 3) if (pa and pb) else None,
            }

    return {
        "schema_version": "1.0",
        "module": "rna.splicing",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "sequence_id": sequence_id,
        "input_sha256": hashlib.sha256(dna_seq.encode("utf-8")).hexdigest(),
        "pre_mrna_length_nt": seq_len,
        "genetic_code": genetic_code,
        "exon_source": exon_source,
        "five_prime_cap": {
            "annotation": "5' 7-methylguanosine (m7G) cap (conceptual)",
            "role": "Protects pre-mRNA from 5' exonucleases and assists ribosome recruitment.",
        },
        "poly_a_signals": scan["poly_a_signals"],
        "exons": exon_list,
        "introns": introns,
        "motif_scan": scan,
        "isoform_a": isoform_a,
        "isoform_b": isoform_b,
        "isoform_diff": isoform_diff,
        "splice_variant_warning": splice_variant_warning,
        "disclaimer": (
            "Heuristic canonical GT..AG motif scan and deterministic exon-assembly model only. "
            "NOT a spliceosome simulation or machine-learning splice predictor (e.g., SpliceAI)."
        ),
    }
