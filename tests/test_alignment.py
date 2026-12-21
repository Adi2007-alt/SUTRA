"""Unit and biological validation tests for comparison.alignment."""

import pytest

from comparison.alignment import align_sequences, _pure_python_align
from comparison.sequence_compare import compare_sequences
from file_io.fasta import read_fasta


class TestPairwiseAlignment:
    def test_identical_sequences_100_percent(self):
        seq = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTG"
        res = align_sequences(seq, seq, mode="global")
        assert res["percent_identity_aligned"] == 100.0
        assert res["percent_identity_ungapped"] == 100.0
        assert res["matches"] == len(seq)
        assert res["mismatches"] == 0
        assert res["gaps"] == 0
        assert res["gap_opens"] == 0
        assert res["midline"] == "|" * len(seq)

    def test_single_snp(self):
        res = align_sequences("ATGCGTACGT", "ATGAGTACGT", mode="global")
        assert res["matches"] == 9
        assert res["mismatches"] == 1
        assert res["gaps"] == 0
        assert res["percent_identity_aligned"] == 90.0
        assert res["percent_identity_ungapped"] == 90.0
        assert res["midline"] == "|||.||||||"

    def test_internal_insertion_deletion_recovers_high_identity(self):
        seq_a = "ATGCGTAACCGGTTAACCGG"
        seq_b = "ATGCGTAACCCGGGTTAACCGG"  # 2-bp internal insertion (CG)
        # Naive positional comparison suffers a frameshift after position 10
        naive = compare_sequences(seq_a, seq_b)
        aln = align_sequences(seq_a, seq_b, mode="global")
        assert aln["gaps"] == 2
        assert aln["gap_opens"] == 1
        assert aln["matches"] == len(seq_a)
        assert aln["percent_identity_ungapped"] == 100.0
        assert aln["percent_identity_aligned"] > naive.percent_identity

    def test_unequal_lengths_global(self):
        res = align_sequences("ATGCGT", "AAAATGCGTTTT", mode="global")
        assert res["aligned_length"] == 12
        assert res["matches"] == 6
        assert res["gaps"] == 6
        assert res["percent_identity_aligned"] == 50.0
        assert res["percent_identity_ungapped"] == 100.0

    def test_local_vs_global_behavior(self):
        seq_a = "CCCCCCCCATGCGTACGTAAAAAAAA"
        seq_b = "GGGGGGGGATGCGTACGTTTTTTTTT"
        loc = align_sequences(seq_a, seq_b, mode="local")
        glob = align_sequences(seq_a, seq_b, mode="global")
        assert loc["algorithm"] == "Smith-Waterman (Local)"
        assert glob["algorithm"] == "Needleman-Wunsch (Global)"
        assert loc["percent_identity_aligned"] == 100.0
        assert loc["aligned_a"] == "ATGCGTACGT"
        assert loc["aligned_b"] == "ATGCGTACGT"
        assert loc["start_a"] == 9
        assert loc["end_a"] == 18
        assert loc["percent_identity_aligned"] > glob["percent_identity_aligned"]

    def test_lowercase_and_whitespace_and_iupac(self):
        res = align_sequences("  atg n cg ", "ATGNCG", mode="global")
        assert res["percent_identity_aligned"] == 100.0
        assert res["aligned_a"] == "ATGNCG"
        assert res["matches"] == 6

    def test_scoring_logged_in_provenance(self):
        res = align_sequences(
            "ACGT", "AGGT", mode="global",
            match_score=3, mismatch_score=-2, gap_open=-6, gap_extend=-1.5,
        )
        assert res["scoring"]["match_score"] == 3.0
        assert res["scoring"]["mismatch_score"] == -2.0
        assert res["scoring"]["gap_open"] == -6.0
        assert res["scoring"]["gap_extend"] == -1.5
        assert res["provenance"]["scoring_parameters"]["match_score"] == 3.0
        assert "identity_definitions" in res

    def test_max_length_guard_and_validation_errors(self):
        long_seq = "A" * 5001
        with pytest.raises(ValueError, match="maximum alignment guard"):
            align_sequences(long_seq, "ACGT", mode="global")
        with pytest.raises(ValueError, match="Invalid alignment mode"):
            align_sequences("ACGT", "ACGT", mode="semi")
        with pytest.raises(ValueError, match="gap_open"):
            align_sequences("ACGT", "ACGT", gap_open=5)
        with pytest.raises(ValueError, match="gap_extend"):
            align_sequences("ACGT", "ACGT", gap_extend=1)
        with pytest.raises(ValueError, match="empty"):
            align_sequences("   ", "ACGT")

    def test_pure_python_fallback_matches_basic_alignment(self):
        a, b, score, sa, ea, sb, eb = _pure_python_align(
            "ATGCGTAACC", "ATGCGTTAACC", "global", 2.0, -1.0, -5.0, -1.0
        )
        assert len(a) == len(b)
        assert a.replace("-", "") == "ATGCGTAACC"
        assert b.replace("-", "") == "ATGCGTTAACC"
        assert score == 15.0  # 10 matches (20) - 1 gap open (5)
        assert (sa, ea, sb, eb) == (1, 10, 1, 11)


class TestHumanVsMouseInsulinAlignment:
    def test_global_alignment_beats_naive_positional_overlap(self):
        human = read_fasta("sample_data/insulin_NM_000207.fasta")[0]
        mouse = read_fasta("sample_data/mouse_insulin_NM_008387.fasta")[0]

        naive = compare_sequences(human.seq, mouse.seq)
        aln = align_sequences(
            human.seq,
            mouse.seq,
            mode="global",
            sequence_a_id=human.id,
            sequence_b_id=mouse.id,
        )

        # Baseline naive positional overlap is ~26.24% due to 5' UTR length offset
        assert naive.percent_identity < 30.0
        # Global gapped alignment resolves the UTR offset and exceeds 65%
        assert aln["percent_identity_aligned"] > 65.0
        assert aln["percent_identity_ungapped"] > 75.0
        assert aln["gaps"] > 0
        assert aln["matches"] > naive.matches
        assert aln["aligned_a"].replace("-", "") == human.seq.upper()
        assert aln["aligned_b"].replace("-", "") == mouse.seq.upper()
