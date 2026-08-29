"""Batch processing: run the full analysis pipeline over multiple sequences.

Combines FASTA parsing, validation, composition, statistics, ORF
detection, translation, and codon usage into a single per-sequence
result, plus a batch-level summary table.
"""

from dataclasses import dataclass, field

from core.sequence import Sequence
from dna.composition import gc_content, at_content
from dna.statistics import basic_stats
from dna.orf import six_frame_orfs, longest_orf
from protein.translator import translate


@dataclass
class SequenceAnalysisResult:
    """Full analysis result for a single sequence."""

    sequence_id: str
    length: int
    gc_percent: float
    at_percent: float
    ambiguous_base_count: int
    orf_count: int
    longest_orf_length: int
    longest_orf_protein: str


@dataclass
class BatchResult:
    """Results for an entire batch of sequences."""

    results: list[SequenceAnalysisResult] = field(default_factory=list)

    def summary_table(self) -> list[dict]:
        """Return a list of flat dicts, one per sequence, for tabular display."""
        return [
            {
                "sequence_id": r.sequence_id,
                "length": r.length,
                "gc_percent": round(r.gc_percent, 2),
                "at_percent": round(r.at_percent, 2),
                "ambiguous_bases": r.ambiguous_base_count,
                "orf_count": r.orf_count,
                "longest_orf_length": r.longest_orf_length,
            }
            for r in self.results
        ]


def analyze_sequence(seq: Sequence, min_orf_length: int = 1) -> SequenceAnalysisResult:
    """Run the full analysis pipeline on a single Sequence."""
    stats = basic_stats(seq)
    orfs = six_frame_orfs(seq.seq, min_length=min_orf_length)
    best_orf = longest_orf(orfs)

    return SequenceAnalysisResult(
        sequence_id=seq.id,
        length=seq.length,
        gc_percent=gc_content(seq),
        at_percent=at_content(seq),
        ambiguous_base_count=stats["ambiguous_base_count"],
 orf_count=len(orfs),
        longest_orf_length=best_orf.length if best_orf else 0,
        longest_orf_protein=translate(best_orf.nt_sequence) if best_orf else "",
    )


def analyze_batch(sequences: list[Sequence], min_orf_length: int = 1) -> BatchResult:
    """Run the full analysis pipeline on a list of sequences.

    Order of results matches the order of the input list, so behavior
    is deterministic given the same input file.
    """
    batch = BatchResult()
    for seq in sequences:
        batch.results.append(analyze_sequence(seq, min_orf_length=min_orf_length))
    return batch
