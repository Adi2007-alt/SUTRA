"""End-to-end Central Dogma pipeline (DNA -> mRNA -> Protein) with provenance.

Orchestrates transcription, RNA validation, RNA composition statistics,
standard genetic code translation, and codon-level alignment with
explicit biological assumptions and provenance metadata.
"""

import math
from datetime import datetime, timezone
from typing import Optional

from core.sequence import VALID_DNA_CHARACTERS
from core.version import SUTRA_VERSION
from rna.composition import rna_basic_stats
from rna.sequence import validate_rna_sequence
from rna.transcription import VALID_STRANDS, derive_coding_dna, normalize_dna_string, transcribe_dna_to_rna
from rna.translation import align_central_dogma_codons, translate_rna
from protein.genetic_codes import get_genetic_code_label

MAX_CODON_TRACK_CODONS = 2000

CENTRAL_DOGMA_ASSUMPTIONS = [
    "Strand policy follows standard FASTA 5'->3' orientation: 'coding' treats "
    "input DNA as the 5'->3' sense (non-template) strand and replaces T->U directly; "
    "'template' treats input DNA as the 5'->3' antisense (template) strand, computes "
    "the IUPAC-aware reverse complement via dna.reverse_complement, and then replaces T->U.",
    "Region slice coordinates (region_start, region_end) are 1-based inclusive "
    "relative to the original input DNA sequence.",
    "Aligned codon track coordinates (nt_start, nt_end) are 1-based inclusive "
    "relative to the transcribed 5'->3' coding DNA / mRNA sequence.",
    "RNA GC% and AU% are calculated as percentages of unambiguous bases (A, U, G, C) "
    "only; IUPAC ambiguous codes are counted separately and excluded from denominators.",
    "Translation uses the standard genetic code (NCBI Translation Table 1) only; "
    "no alternative start codons or non-standard genetic codes are applied.",
    "Partial-codon policy: trailing 1-2 leftover bases that do not form a complete "
    "triplet are excluded from translation and explicitly reported in partial_codon.",
    "Stop-codon policy: when stop_at_first_stop=True, translation halts at the first "
    "stop codon (UAA, UAG, UGA); the '*' symbol is omitted unless include_stop=True. "
    "When stop_at_first_stop=False, stop codons appear as '*' to preserve codon alignment.",
    "Ambiguous-codon policy: any codon containing an IUPAC ambiguity code translates "
    "to 'X' rather than guessing or raising an error.",
]

CENTRAL_DOGMA_LIMITATIONS = (
    "Computational sequence transformation only. Does not simulate RNA splicing, "
    "intron/exon boundaries, 5' capping, polyadenylation, UTR regulation, alternative "
    "start codons, non-standard genetic codes, or experimental gene expression."
)


def central_dogma_analysis(
    dna_sequence: str,
    strand: str = "coding",
    sequence_id: str = "INPUT",
    description: str = "",
    source: str = "direct-input",
    reading_frame: int = 1,
    region_start: Optional[int] = None,
    region_end: Optional[int] = None,
    include_stop: bool = False,
    stop_at_first_stop: bool = True,
    include_codon_track: bool = True,
    genetic_code: int = 1,
) -> dict:
    """Run the full Central Dogma pipeline on a DNA sequence string.

    Args:
        dna_sequence: Raw DNA sequence (case-insensitive, whitespace ignored).
        strand: 'coding' or 'template' (both provided in FASTA 5'->3' orientation).
        sequence_id: Stable identifier for provenance metadata.
        description: Optional free-text description.
        source: Origin label (e.g. FASTA filename or 'direct-input').
        reading_frame: Translation reading frame (1, 2, or 3).
        region_start: Optional 1-based inclusive start coordinate on input DNA.
        region_end: Optional 1-based inclusive end coordinate on input DNA.
        include_stop: Whether to include trailing '*' when stopping at first stop.
        stop_at_first_stop: Halt at first stop codon if True; translate full frame if False.
        include_codon_track: Include per-codon aligned records if within size cap.

    Returns:
        Structured dictionary with sequences, RNA validation, RNA stats,
        translation summary, aligned codon track, and provenance metadata.

    Raises:
        ValueError: On empty input, invalid strand, invalid reading frame,
            out-of-range region coordinates, or invalid DNA characters.
    """
    strand_normalized = strand.strip().lower()
    if strand_normalized not in VALID_STRANDS:
        raise ValueError(
            f"Invalid strand '{strand}'. Expected one of: {', '.join(VALID_STRANDS)}."
        )

    if reading_frame not in (1, 2, 3):
        raise ValueError(f"Reading frame must be 1, 2, or 3, got {reading_frame}.")
    code_label = get_genetic_code_label(genetic_code)

    full_dna = normalize_dna_string(dna_sequence)
    if not full_dna:
        raise ValueError("Input DNA sequence is empty.")

    invalid_full = sorted({b for b in full_dna if b not in VALID_DNA_CHARACTERS})
    if invalid_full:
        hint = " (DNA input must use 'T', not 'U'.)" if "U" in invalid_full else ""
        raise ValueError(
            f"Invalid DNA character(s): {', '.join(invalid_full)}.{hint}"
        )

    full_length = len(full_dna)
    if region_start is None and region_end is None:
        eff_start = 1
        eff_end = full_length
        region_applied = False
    else:
        eff_start = 1 if region_start is None else region_start
        eff_end = full_length if region_end is None else region_end
        if eff_start < 1 or eff_end < 1:
            raise ValueError("Region coordinates must be >= 1 (1-based inclusive).")
        if eff_start > eff_end:
            raise ValueError(
                f"region_start ({eff_start}) must be <= region_end ({eff_end})."
            )
        if eff_end > full_length:
            raise ValueError(
                f"region_end ({eff_end}) exceeds sequence length ({full_length} bp)."
            )
        region_applied = True

    selected_dna = full_dna[eff_start - 1:eff_end]
    coding_dna = derive_coding_dna(selected_dna, strand=strand_normalized)
    mrna_seq = transcribe_dna_to_rna(selected_dna, strand=strand_normalized)

    rna_validation = validate_rna_sequence(mrna_seq)
    rna_stats = rna_basic_stats(mrna_seq)

    # Ensure JSON-safe ratio (convert float('inf') -> None with explicit note)
    ratio_val = rna_stats["gc_au_ratio"]
    if math.isinf(ratio_val) or math.isnan(ratio_val):
        rna_stats_serializable = {**rna_stats, "gc_au_ratio": None, "gc_au_ratio_note": "undefined (AU% is 0)"}
    else:
        rna_stats_serializable = {**rna_stats, "gc_au_ratio": round(ratio_val, 6)}

    translation = translate_rna(
        mrna_seq,
        reading_frame=reading_frame,
        include_stop=include_stop,
        stop_at_first_stop=stop_at_first_stop,
        genetic_code=genetic_code,
    )

    total_codons = translation["total_complete_codons"]
    track_included = include_codon_track and (total_codons <= MAX_CODON_TRACK_CODONS)
    codon_track = (
        align_central_dogma_codons(
            coding_dna,
            mrna_seq,
            reading_frame=reading_frame,
            stop_at_first_stop=stop_at_first_stop,
            genetic_code=genetic_code,
        )
        if track_included
        else []
    )

    strand_description = (
        "Coding strand (5'->3' sense DNA: direct T->U replacement)"
        if strand_normalized == "coding"
        else "Template strand (standard FASTA 5'->3' antisense DNA: IUPAC-aware reverse complement, then T->U)"
    )

    return {
        "sequence_id": sequence_id,
        "description": description,
        "strand": strand_normalized,
        "strand_description": strand_description,
        "reading_frame": reading_frame,
        "full_input_length": full_length,
        "region": {
            "start": eff_start,
            "end": eff_end,
            "length": len(selected_dna),
            "coordinate_convention": "1-based inclusive relative to input DNA sequence",
            "applied": region_applied,
        },
        "input_dna_sequence": selected_dna,
        "coding_dna_sequence": coding_dna,
        "mrna_sequence": mrna_seq,
        "protein_sequence": translation["protein_sequence"],
        "rna_validation": rna_validation,
        "rna_stats": rna_stats_serializable,
        "translation": translation,
        "codon_track_included": track_included,
        "codon_track_limit": MAX_CODON_TRACK_CODONS,
        "codon_track": codon_track,
        "provenance": {
            "id": sequence_id,
            "source": source,
            "origin_tag": "computed-by-SUTRA",
            "sutra_version": SUTRA_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "analysis_type": "rna_central_dogma",
            "method": (
                "DNA->RNA transcription (coding/template) + RNA validation + "
                "RNA composition + standard genetic code translation"
            ),
            "genetic_code_id": genetic_code,
            "genetic_code": code_label,
            "strand_policy": strand_normalized,
            "strand_orientation": "standard FASTA 5'->3'",
            "coordinate_convention": "1-based inclusive (region relative to input DNA; codon track relative to 5'->3' coding/mRNA)",
            "partial_codon_policy": "exclude_trailing_1_or_2_bases_and_report",
            "stop_codon_policy": {
                "include_stop": include_stop,
                "stop_at_first_stop": stop_at_first_stop,
            },
            "assumptions": list(CENTRAL_DOGMA_ASSUMPTIONS),
            "limitations": CENTRAL_DOGMA_LIMITATIONS,
        },
    }
