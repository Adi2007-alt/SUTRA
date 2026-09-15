"""Tests for basic sequence comparison."""

from comparison.sequence_compare import compare_sequences


def test_identical_sequences_100_percent():
    result = compare_sequences("ATGC", "ATGC")
    assert result.matches == 4
    assert result.mismatches == 0
    assert result.percent_identity == 100.0


def test_completely_different_sequences_0_percent():
    result = compare_sequences("AAAA", "TTTT")
    assert result.matches == 0
    assert result.mismatches == 4
    assert result.percent_identity == 0.0


def test_partial_match():
    result = compare_sequences("ATGC", "ATCC")  # differ at position 3 (0-based 2)
    assert result.matches == 3
    assert result.mismatches == 1
    assert result.percent_identity == 75.0


def test_different_length_compares_overlap_only():
    result = compare_sequences("ATGCATGC", "ATGC")  # second is shorter
    assert result.length_a == 8
    assert result.length_b == 4
    assert result.compared_length == 4
    assert result.matches == 4
    assert result.percent_identity == 100.0


def test_empty_sequences():
    result = compare_sequences("", "")
    assert result.compared_length == 0
    assert result.percent_identity == 0.0


def test_case_insensitive_comparison():
    result = compare_sequences("atgc", "ATGC")
    assert result.percent_identity == 100.0


def test_real_human_vs_mouse_insulin_protein():
    """Ground truth independently verified: 110 residues each, 90 matches,
    81.8181...% identity.
    """
    human_protein = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN"
    )
    mouse_protein = (
        "MALWMRFLPLLALLFLWESHPTQAFVKQHLCGSHLVEALYLVCGERGFFYTPMSRREVEDPQVAQLELGGGPGAGDLQTLALEVAQQKRGIVDQCCTSICSLYQLENYCN"
    )
    assert len(human_protein) == 110
    assert len(mouse_protein) == 110

    result = compare_sequences(human_protein, mouse_protein)
    assert result.compared_length == 110
    assert result.matches == 90
    assert result.mismatches == 20
    assert round(result.percent_identity, 4) == round(90 / 110 * 100, 4)


from comparison.sequence_compare import compare_sequences_positional
from dna.orf import six_frame_orfs
from file_io.fasta import read_fasta


def test_positional_all_match():
    result = compare_sequences_positional("ATGC", "ATGC")
    assert result == [True, True, True, True]


def test_positional_all_mismatch():
    result = compare_sequences_positional("AAAA", "TTTT")
    assert result == [False, False, False, False]


def test_positional_partial_match():
    result = compare_sequences_positional("ATGC", "ATCC")
    assert result == [True, True, False, True]


def test_positional_case_insensitive():
    result = compare_sequences_positional("atgc", "ATGC")
    assert result == [True, True, True, True]


def test_positional_unequal_length_uses_overlap_only():
    result = compare_sequences_positional("ATGCATGC", "ATGC")
    assert len(result) == 4
    assert result == [True, True, True, True]


def test_positional_empty_sequences():
    result = compare_sequences_positional("", "")
    assert result == []


def test_positional_matches_summary_match_count():
    """The count of True values in the positional list must always equal
    ComparisonResult.matches from compare_sequences() on the same input --
    both functions must agree, since they implement the same comparison
    policy.
    """
    from comparison.sequence_compare import compare_sequences

    seq_a = "ATGCATGCAAAGGGCCCTTT"
    seq_b = "ATGCATCCAAATGGCCCATT"
    summary = compare_sequences(seq_a, seq_b)
    positional = compare_sequences_positional(seq_a, seq_b)
    assert sum(positional) == summary.matches
    assert len(positional) == summary.compared_length


def test_real_human_vs_mouse_insulin_cds_nucleotide_identity():
    """Ground truth independently verified: comparing the real human
    (NM_000207.3) and mouse (NM_008387.5) insulin CDS nucleotide
    sequences (both 333 nt, extracted via the verified ORF pipeline)
    gives 275 matches out of 333 compared positions = 82.5826% identity.
    This differs from the 81.82% protein-level identity (see
    test_real_human_vs_mouse_insulin_protein) because synonymous codon
    differences appear at the DNA level but not after translation.
    """
    from comparison.sequence_compare import compare_sequences

    human_seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    human_orfs = six_frame_orfs(human_seqs[0].seq, min_length=1)
    human_cds = next(o for o in human_orfs if o.frame == 3 and o.start == 60 and o.end == 392)

    mouse_seqs = read_fasta("sample_data/mouse_insulin_NM_008387.fasta")
    mouse_orfs = six_frame_orfs(mouse_seqs[0].seq, min_length=1)
    mouse_cds = next(o for o in mouse_orfs if o.frame == 2 and o.start == 92 and o.end == 424)

    assert len(human_cds.nt_sequence) == 333
    assert len(mouse_cds.nt_sequence) == 333

    summary = compare_sequences(human_cds.nt_sequence, mouse_cds.nt_sequence)
    assert summary.compared_length == 333
    assert summary.matches == 275
    assert round(summary.percent_identity, 4) == round(275 / 333 * 100, 4)

    positional = compare_sequences_positional(human_cds.nt_sequence, mouse_cds.nt_sequence)
    assert len(positional) == 333
    assert sum(positional) == 275
