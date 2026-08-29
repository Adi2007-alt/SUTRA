"""Tests for codon usage frequency analysis."""

from protein.codon_usage import codon_counts, codon_usage_table
from dna.orf import six_frame_orfs
from file_io.fasta import read_fasta


def test_codon_counts_simple():
    sequence = "ATGATGCCC"
    counts = codon_counts(sequence)
    assert counts == {"ATG": 2, "CCC": 1}


def test_codon_counts_ambiguous_grouped_separately():
    sequence = "ATGNNNCCC"
    counts = codon_counts(sequence)
    assert counts["ATG"] == 1
    assert counts["CCC"] == 1
    assert counts["AMBIGUOUS"] == 1
    assert "NNN" not in counts


def test_codon_counts_partial_codon_excluded():
    sequence = "ATGCCCAT"  # trailing "AT" is a partial codon, must be excluded
    counts = codon_counts(sequence)
    assert sum(counts.values()) == 2


def test_codon_usage_table_percentages_sum_to_100():
    sequence = "ATGATGCCC"  # 2 ATG, 1 CCC = 3 total
    table = codon_usage_table(sequence)
    total_percent = sum(record["percent"] for record in table)
    assert round(total_percent, 5) == 100.0


def test_codon_usage_table_includes_amino_acid():
    sequence = "ATGATGCCC"
    table = codon_usage_table(sequence)
    atg_record = next(r for r in table if r["codon"] == "ATG")
    assert atg_record["amino_acid"] == "M"
    assert atg_record["count"] == 2


def test_codon_usage_table_sorted_by_count_descending():
    sequence = "ATGATGATGCCC"  # 3 ATG, 1 CCC
    table = codon_usage_table(sequence)
    counts = [r["count"] for r in table]
    assert counts == sorted(counts, reverse=True)


def test_codon_usage_deterministic_tiebreak():
    sequence = "AAACCCGGGTTT"  # all appear exactly once -- tie on count
    table1 = codon_usage_table(sequence)
    table2 = codon_usage_table(sequence)
    assert table1 == table2
    codons_in_order = [r["codon"] for r in table1]
    assert codons_in_order == sorted(codons_in_order)


def test_real_insulin_cds_codon_usage():
    """Verified independently: 333bp CDS, 111 codons, first=ATG, last=TAG,
    ATG count=2, most common codon=CTG with 14 occurrences.
    """
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    sequence = seqs[0].seq

    orfs = six_frame_orfs(sequence, min_length=1)
    cds_orf = next(orf for orf in orfs if orf.frame == 3 and orf.start == 60 and orf.end == 392)

    counts = codon_counts(cds_orf.nt_sequence)
    assert sum(counts.values()) == 111
    assert counts["ATG"] == 2

    table = codon_usage_table(cds_orf.nt_sequence)
    most_common = table[0]
    assert most_common["codon"] == "CTG"
    assert most_common["count"] == 14
