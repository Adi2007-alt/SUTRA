"""End-to-end Mutation Lab pipeline (Wildtype vs. Mutant DNA -> mRNA -> Protein).

Reuses the existing `rna/` and `protein/` modules without modifying them.
"""

from datetime import datetime, timezone
from typing import Optional

from core.sequence import IUPAC_AMBIGUOUS_CODES, VALID_DNA_CHARACTERS
from core.version import SUTRA_VERSION
from mutation.consequence import classify_consequence
from mutation.edits import EditSpec, apply_dna_edit
from protein.codon_table import get_amino_acid_info, get_codon_info
from protein.genetic_codes import get_genetic_code, get_genetic_code_label, translate_codon_with_table
from rna.transcription import (
    VALID_STRANDS,
    derive_coding_dna,
    normalize_dna_string,
    transcribe_dna_to_rna,
)
from rna.translation import translate_rna

VALID_MODES = ("edit", "pair")
MAX_COMPARISON_CODONS = 2000

MUTATION_DISCLAIMER = (
    "Deterministic molecular sequence consequence only (DNA -> mRNA -> Protein under "
    "NCBI Translation Table 1). This is NOT a clinical variant classification, "
    "pathogenicity score, or disease-causation prediction."
)

MUTATION_ASSUMPTIONS = [
    "Strand policy follows standard FASTA 5'->3' orientation: 'coding' treats input DNA "
    "as 5'->3' sense (T->U); 'template' applies IUPAC-aware reverse complement via "
    "dna.reverse_complement before transcription (T->U).",
    "Optional region coordinates (region_start, region_end) are 1-based inclusive "
    "relative to the input wildtype DNA sequence.",
    "Single-edit mode coordinates (edit_position) are 1-based relative to the derived "
    "5'->3' wildtype coding sequence (after optional region slicing and strand conversion).",
    "Insertion edits insert alt_bases immediately BEFORE 1-based position "
    "(valid range: 1..length+1, where length+1 appends at the 3' end).",
    "Translation uses the standard genetic code (NCBI Translation Table 1), halting at "
    "the first stop codon (UAA, UAG, UGA). Trailing 1-2 partial bases are excluded from "
    "translation and reported explicitly.",
    "Codons containing any IUPAC ambiguous base translate to 'X' and trigger "
    "'ambiguous_or_indeterminate' classification when they affect the mutated region.",
    "Pair mode compares codons positionally from codon 1; for indels, downstream codons "
    "are shown side-by-side at matching codon indices to highlight frameshift divergence.",
    "Splice-site disruption, regulatory/UTR effects, RNA secondary structure, protein "
    "folding, and clinical pathogenicity are NOT modeled.",
]


def _validate_dna_input(raw_seq: str, label: str) -> str:
    cleaned = normalize_dna_string(raw_seq or "")
    if not cleaned:
        raise ValueError(f"{label} sequence is empty.")
    invalid = sorted({b for b in cleaned if b not in VALID_DNA_CHARACTERS})
    if invalid:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid else ""
        raise ValueError(f"Invalid DNA character(s) in {label}: {', '.join(invalid)}.{hint}")
    return cleaned


def _codon_info_fields(dna_codon: str, rna_codon: str, genetic_code: int = 1) -> dict:
    if not dna_codon or len(dna_codon) != 3:
        return {
            "aa_code": "",
            "aa_code3": "-",
            "aa_name": "Missing / partial",
            "is_ambiguous": False,
            "is_start": False,
            "is_stop": False,
        }
    if any(b in IUPAC_AMBIGUOUS_CODES for b in rna_codon):
        return {
            "aa_code": "X",
            "aa_code3": "Unk",
            "aa_name": "Unknown (ambiguous codon)",
            "is_ambiguous": True,
            "is_start": False,
            "is_stop": False,
        }
    if genetic_code != 1:
        tbl = get_genetic_code(genetic_code)
        aa1 = translate_codon_with_table(dna_codon, genetic_code=genetic_code)
        if aa1 == "*":
            return {
                "aa_code": "*",
                "aa_code3": "Stop",
                "aa_name": "Stop",
                "is_ambiguous": False,
                "is_start": False,
                "is_stop": True,
            }
        aa_info = get_amino_acid_info(aa1) or {}
        return {
            "aa_code": aa1,
            "aa_code3": aa_info.get("code_3", aa1),
            "aa_name": aa_info.get("name", aa1),
            "is_ambiguous": False,
            "is_start": dna_codon.upper() in tbl.start_codons,
            "is_stop": False,
        }
    info = get_codon_info(rna_codon)
    if not info:
        return {
            "aa_code": "X",
            "aa_code3": "Unk",
            "aa_name": "Unknown",
            "is_ambiguous": True,
            "is_start": False,
            "is_stop": False,
        }
    return {
        "aa_code": info["amino_acid_code"],
        "aa_code3": info["amino_acid_code3"],
        "aa_name": info["amino_acid_name"],
        "is_ambiguous": False,
        "is_start": info["is_start"],
        "is_stop": info["is_stop"],
    }


def _build_codon_comparison(
    wt_coding: str,
    wt_mrna: str,
    mut_coding: str,
    mut_mrna: str,
    reading_frame: int,
    genetic_code: int = 1,
) -> tuple[list[dict], int, int]:
    """Build side-by-side WT vs. MUT codon alignment track."""
    offset = reading_frame - 1
    wt_codons = [(wt_coding[i:i + 3], wt_mrna[i:i + 3]) for i in range(offset, len(wt_coding) - 2, 3)]
    mut_codons = [(mut_coding[i:i + 3], mut_mrna[i:i + 3]) for i in range(offset, len(mut_coding) - 2, 3)]
    total = max(len(wt_codons), len(mut_codons))

    records: list[dict] = []
    changed_codons = 0
    changed_aas = 0

    for idx in range(total):
        wt_d, wt_r = wt_codons[idx] if idx < len(wt_codons) else ("", "")
        mut_d, mut_r = mut_codons[idx] if idx < len(mut_codons) else ("", "")
        wt_meta = _codon_info_fields(wt_d, wt_r, genetic_code=genetic_code)
        mut_meta = _codon_info_fields(mut_d, mut_r, genetic_code=genetic_code)

        dna_changed = wt_d != mut_d
        aa_changed = wt_meta["aa_code"] != mut_meta["aa_code"]
        if dna_changed:
            changed_codons += 1
        if aa_changed:
            changed_aas += 1

        records.append({
            "codon_index": idx + 1,
            "nt_start": offset + idx * 3 + 1,
            "nt_end": offset + idx * 3 + 3,
            "wt_dna_codon": wt_d or "---",
            "wt_rna_codon": wt_r or "---",
            "wt_aa_code": wt_meta["aa_code"] or "-",
            "wt_aa_code3": wt_meta["aa_code3"],
            "wt_aa_name": wt_meta["aa_name"],
            "mut_dna_codon": mut_d or "---",
            "mut_rna_codon": mut_r or "---",
            "mut_aa_code": mut_meta["aa_code"] or "-",
            "mut_aa_code3": mut_meta["aa_code3"],
            "mut_aa_name": mut_meta["aa_name"],
            "dna_changed": dna_changed,
            "aa_changed": aa_changed,
            "is_ambiguous": wt_meta["is_ambiguous"] or mut_meta["is_ambiguous"],
            "wt_is_start": wt_meta["is_start"],
            "wt_is_stop": wt_meta["is_stop"],
            "mut_is_start": mut_meta["is_start"],
            "mut_is_stop": mut_meta["is_stop"],
        })

    return records, changed_codons, changed_aas


def analyze_mutation(
    wt_sequence: str,
    mode: str = "edit",
    strand: str = "coding",
    reading_frame: int = 1,
    region_start: Optional[int] = None,
    region_end: Optional[int] = None,
    wt_sequence_id: str = "WILDTYPE",
    mut_sequence_id: str = "MUTANT",
    source: str = "direct-input",
    # Single-edit mode params
    edit_type: Optional[str] = None,
    edit_position: Optional[int] = None,
    alt_bases: Optional[str] = None,
    ref_bases: Optional[str] = None,
    delete_length: int = 1,
    # Pair mode params
    mut_sequence: Optional[str] = None,
    genetic_code: int = 1,
) -> dict:
    """Run the full Wildtype vs. Mutant Central Dogma consequence analysis.

    Raises:
        ValueError: On invalid mode, strand, reading frame, region coordinates,
            edit specification, or DNA characters.
    """
    mode_norm = (mode or "").strip().lower()
    if mode_norm not in VALID_MODES:
        raise ValueError(f"Invalid mode '{mode}'. Expected one of: {', '.join(VALID_MODES)}.")

    strand_norm = (strand or "").strip().lower()
    if strand_norm not in VALID_STRANDS:
        raise ValueError(f"Invalid strand '{strand}'. Expected one of: {', '.join(VALID_STRANDS)}.")

    if reading_frame not in (1, 2, 3):
        raise ValueError(f"Reading frame must be 1, 2, or 3, got {reading_frame}.")
    code_label = get_genetic_code_label(genetic_code)

    wt_full = _validate_dna_input(wt_sequence, "wildtype")
    wt_full_len = len(wt_full)

    if region_start is None and region_end is None:
        eff_start = 1
        eff_end = wt_full_len
        region_applied = False
    else:
        eff_start = 1 if region_start is None else region_start
        eff_end = wt_full_len if region_end is None else region_end
        if eff_start < 1 or eff_end < 1:
            raise ValueError("Region coordinates must be >= 1 (1-based inclusive).")
        if eff_start > eff_end:
            raise ValueError(f"region_start ({eff_start}) must be <= region_end ({eff_end}).")
        if eff_end > wt_full_len:
            raise ValueError(
                f"region_end ({eff_end}) exceeds wildtype sequence length ({wt_full_len} bp)."
            )
        region_applied = True

    wt_selected = wt_full[eff_start - 1:eff_end]
    wt_coding = derive_coding_dna(wt_selected, strand=strand_norm)

    warnings: list[str] = []
    edit_spec: Optional[EditSpec] = None
    edit_summary: Optional[dict] = None

    if mode_norm == "edit":
        if not edit_type:
            raise ValueError("edit_type is required in 'edit' mode ('substitution', 'insertion', or 'deletion').")
        if edit_position is None:
            raise ValueError("edit_position (1-based) is required in 'edit' mode.")
        mut_coding, edit_spec = apply_dna_edit(
            wt_coding,
            edit_type=edit_type,
            position=edit_position,
            alt_bases=alt_bases,
            ref_bases=ref_bases,
            delete_length=delete_length,
        )
        edit_summary = {
            "edit_type": edit_spec.edit_type,
            "position": edit_spec.position,
            "end_position": edit_spec.end_position,
            "ref_bases": edit_spec.ref_bases,
            "alt_bases": edit_spec.alt_bases,
            "delete_length": edit_spec.delete_length,
            "convention": edit_spec.convention,
        }
    else:
        mut_full = _validate_dna_input(mut_sequence or "", "mutant")
        if region_applied:
            if len(mut_full) == wt_full_len:
                mut_selected = mut_full[eff_start - 1:eff_end]
            else:
                mut_selected = mut_full
                warnings.append(
                    f"Mutant sequence length ({len(mut_full)} bp) differs from full wildtype length "
                    f"({wt_full_len} bp); region slice {eff_start}..{eff_end} was applied to wildtype only."
                )
        else:
            mut_selected = mut_full
        mut_coding = derive_coding_dna(mut_selected, strand=strand_norm)

    # Transcribe & translate both WT and MUT via existing rna/ engine
    wt_mrna = transcribe_dna_to_rna(wt_coding, strand="coding")
    mut_mrna = transcribe_dna_to_rna(mut_coding, strand="coding")

    wt_trans = translate_rna(
        wt_mrna, reading_frame=reading_frame, include_stop=False, stop_at_first_stop=True, genetic_code=genetic_code
    )
    mut_trans = translate_rna(
        mut_mrna, reading_frame=reading_frame, include_stop=False, stop_at_first_stop=True, genetic_code=genetic_code
    )

    classification = classify_consequence(
        wt_coding_dna=wt_coding,
        mut_coding_dna=mut_coding,
        wt_translation=wt_trans,
        mut_translation=mut_trans,
        reading_frame=reading_frame,
        edit_spec=edit_spec,
        genetic_code=genetic_code,
    )

    total_codons = max(wt_trans["total_complete_codons"], mut_trans["total_complete_codons"])
    comparison_included = total_codons <= MAX_COMPARISON_CODONS
    if comparison_included:
        codon_comparison, changed_codon_count, changed_aa_count = _build_codon_comparison(
            wt_coding, wt_mrna, mut_coding, mut_mrna, reading_frame, genetic_code=genetic_code
        )
    else:
        codon_comparison = []
        # Compute accurate summary counts even if track payload is omitted
        offset = reading_frame - 1
        wt_c = [wt_coding[i:i + 3] for i in range(offset, len(wt_coding) - 2, 3)]
        mut_c = [mut_coding[i:i + 3] for i in range(offset, len(mut_coding) - 2, 3)]
        changed_codon_count = sum(
            1 for i in range(max(len(wt_c), len(mut_c)))
            if (wt_c[i] if i < len(wt_c) else "") != (mut_c[i] if i < len(mut_c) else "")
        )
        changed_aa_count = sum(
            1 for i in range(max(len(wt_trans["protein_sequence"]), len(mut_trans["protein_sequence"])))
            if (wt_trans["protein_sequence"][i] if i < len(wt_trans["protein_sequence"]) else "")
            != (mut_trans["protein_sequence"][i] if i < len(mut_trans["protein_sequence"]) else "")
        )

    # Positional nucleotide differences across overlapping prefix + length delta
    overlap = min(len(wt_coding), len(mut_coding))
    changed_nt_count = sum(1 for i in range(overlap) if wt_coding[i] != mut_coding[i]) + abs(len(mut_coding) - len(wt_coding))

    if any(b in IUPAC_AMBIGUOUS_CODES for b in wt_coding) or any(b in IUPAC_AMBIGUOUS_CODES for b in mut_coding):
        warnings.append(
            "One or both sequences contain IUPAC ambiguous base(s); codons with ambiguous bases translate to 'X'."
        )

    return {
        "mode": mode_norm,
        "strand": strand_norm,
        "reading_frame": reading_frame,
        "region": {
            "start": eff_start,
            "end": eff_end,
            "length": len(wt_selected),
            "full_wt_length": wt_full_len,
            "coordinate_convention": "1-based inclusive relative to wildtype input DNA",
            "applied": region_applied,
        },
        "edit": edit_summary,
        "consequence": classification["consequence"],
        "consequence_label": classification["consequence_label"],
        "description": classification["description"],
        "dna_notation": classification["dna_notation"],
        "protein_notation": classification["protein_notation"],
        "affected_codon_range": classification["affected_codon_range"],
        "property_change": classification["property_change"],
        "frameshift_info": classification["frameshift_info"],
        "flags": {
            "affects_start_codon": classification["affects_start_codon"],
            "affects_stop_codon": classification["affects_stop_codon"],
            "introduces_premature_stop": classification["introduces_premature_stop"],
        },
        "length_delta_nt": classification["length_delta_nt"],
        "length_delta_aa": classification["length_delta_aa"],
        "diff_summary": {
            "changed_nt_count": changed_nt_count,
            "changed_codon_count": changed_codon_count,
            "changed_aa_count": changed_aa_count,
        },
        "wildtype": {
            "id": wt_sequence_id,
            "coding_dna": wt_coding,
            "mrna": wt_mrna,
            "protein": wt_trans["protein_sequence"],
            "length_nt": len(wt_coding),
            "protein_length_aa": wt_trans["amino_acid_length"],
            "stop_codon": wt_trans["stop_codon"],
            "stop_codon_index": wt_trans["stop_codon_index"],
            "partial_codon": wt_trans["partial_codon"],
        },
        "mutant": {
            "id": mut_sequence_id,
            "coding_dna": mut_coding,
            "mrna": mut_mrna,
            "protein": mut_trans["protein_sequence"],
            "length_nt": len(mut_coding),
            "protein_length_aa": mut_trans["amino_acid_length"],
            "stop_codon": mut_trans["stop_codon"],
            "stop_codon_index": mut_trans["stop_codon_index"],
            "partial_codon": mut_trans["partial_codon"],
        },
        "codon_comparison_included": comparison_included,
        "codon_comparison_limit": MAX_COMPARISON_CODONS,
        "codon_comparison": codon_comparison,
        "warnings": warnings,
        "provenance": {
            "id": wt_sequence_id,
            "source": source,
            "origin_tag": "computed-by-SUTRA",
            "sutra_version": SUTRA_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "analysis_type": "mutation_consequence",
            "method": (
                "Wildtype vs. Mutant DNA -> mRNA -> Protein comparison "
                "reusing rna/ transcription & translation and protein.codon_table"
            ),
            "genetic_code_id": genetic_code,
            "genetic_code": code_label,
            "strand_policy": strand_norm,
            "coordinate_convention": "1-based inclusive",
            "assumptions": list(MUTATION_ASSUMPTIONS),
            "disclaimer": MUTATION_DISCLAIMER,
        },
    }
