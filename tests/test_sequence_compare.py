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
