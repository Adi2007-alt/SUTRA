"""Report generation: assembles analysis results into a readable text report.

Every computed section is explicitly tagged with its source, and every
significant assumption/parameter used in the analysis is stated in the
report itself -- nothing is left implicit.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Union

from core.sequence import Sequence
from core.version import get_environment_info
from file_io.validation import validate_sequences
from dna.composition import gc_content, at_content, nucleotide_counts
from dna.statistics import basic_stats, melting_temp_estimate
from dna.orf import six_frame_orfs, longest_orf, rank_orfs_by_length
from protein.translator import translate
from protein.codon_usage import codon_usage_table

ANALYSIS_ASSUMPTIONS = [
    "GC%/AT% are calculated as a percentage of unambiguous (A/T/G/C) bases only; "
    "ambiguous IUPAC bases are excluded from the denominator.",
    "Melting temperature (Tm) uses the Wallace rule estimate (4*(G+C) + 2*(A+T)), "
    "which is only a rough approximation intended for short sequences.",
    "ORF detection uses an ATG-only start-codon policy; no alternative start "
    "codons are considered in this version.",
    "Only the standard genetic code (NCBI translation table 1) is used for translation.",
    "Trailing 1-2 leftover bases that don't form a complete codon are excluded "
    "from ORF scanning, translation, and codon usage counts (partial-codon policy).",
    "Frame labeling follows convention: +1/+2/+3 for the forward strand, "
    "-1/-2/-3 for the reverse strand. Coordinates are 1-based and relative to "
    "the original input sequence orientation.",
    "Sequence comparison (where used) is a basic position-by-position match, "
    "not a true alignment -- it does not account for insertions or deletions.",
]


def generate_report(
    seq: Sequence,
    output_path: Union[str, Path],
    min_orf_length: int = 1,
) -> None:
    """Generate a complete text report for a single sequence."""
    env = get_environment_info()
    timestamp = datetime.now(timezone.utc).isoformat()

    validation = validate_sequences([seq])
    stats = basic_stats(seq)
    gc = gc_content(seq)
    at = at_content(seq)
    tm = melting_temp_estimate(seq)
    orfs = six_frame_orfs(seq.seq, min_length=min_orf_length)
    ranked_orfs = rank_orfs_by_length(orfs)
    best_orf = longest_orf(orfs)

    lines: list[str] = []
    lines.append("=" * 70)
    lines.append("SUTRA DNA SEQUENCE ANALYSIS REPORT")
    lines.append("=" * 70)
    lines.append("")
    lines.append(f"Generated: {timestamp}")
    lines.append(f"SUTRA version: {env['sutra_version']}")
    lines.append(f"Python version: {env['python_version']}")
    lines.append("")

    lines.append("-- INPUT --")
    lines.append(f"Sequence ID: {seq.id}")
    lines.append(f"Description: {seq.description}")
    lines.append(f"Source: {seq.source}")
    lines.append(f"Length: {seq.length} bp")
    lines.append("")

    lines.append("-- VALIDATION --")
    lines.append(validation.summary())
    lines.append("")

    lines.append("-- COMPOSITION & STATISTICS (Source: computed by SUTRA) --")
    lines.append(f"Base counts: {stats['base_counts']}")
    lines.append(f"GC content: {gc:.4f}%")
    lines.append(f"AT content: {at:.4f}%")
    lines.append(f"Ambiguous bases: {stats['ambiguous_base_count']} "
                 f"({stats['ambiguous_base_percent']:.4f}%)")
    lines.append(f"Melting temperature estimate (Wallace rule): {tm}")
    lines.append("")

    lines.append(f"-- ORFs (Source: computed by SUTRA; min length={min_orf_length}) --")
    lines.append(f"Total ORFs found (6-frame scan): {len(orfs)}")
    if best_orf:
        lines.append(
            f"Longest ORF: frame {best_orf.frame:+d}, "
            f"position {best_orf.start}-{best_orf.end}, length {best_orf.length} nt"
        )
        protein = translate(best_orf.nt_sequence)
        lines.append(f"Longest ORF translation ({len(protein)} aa): {protein}")
    else:
        lines.append("No ORFs found matching the minimum length threshold.")
    lines.append("")
    lines.append("Top 5 ORFs by length:")
    for orf in ranked_orfs[:5]:
        lines.append(f"  frame {orf.frame:+d}, {orf.start}-{orf.end}, length {orf.length}")
    lines.append("")

    if best_orf:
        lines.append("-- CODON USAGE (Source: computed by SUTRA; from longest ORF) --")
        usage = codon_usage_table(best_orf.nt_sequence)
        for record in usage[:10]:
            lines.append(
                f"  {record['codon']} ({record['amino_acid']}): "
                f"{record['count']} ({record['percent']:.2f}%)"
            )
        lines.append("")

    lines.append("-- DOCUMENTED ASSUMPTIONS & PARAMETERS --")
    for assumption in ANALYSIS_ASSUMPTIONS:
        lines.append(f"  - {assumption}")
    lines.append("")

    lines.append("-- LIMITATIONS --")
    lines.append("  This report reflects a basic DNA analysis toolkit. It does not")
    lines.append("  perform: multiple genetic code support, true sequence alignment,")
    lines.append("  protein structure prediction, or database cross-referencing.")
    lines.append("  Results depend entirely on the parameters stated above.")
    lines.append("")

    lines.append("=" * 70)

    output_path = Path(output_path)
    output_path.write_text("\n".join(lines))
