"""Tests for batch processing across multiple sequences."""

from core.batch import analyze_sequence, analyze_batch
from file_io.fasta import read_fasta


def test_analyze_single_sequence_real_insulin():
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    result = analyze_sequence(seqs[0])
    assert result.sequence_id == "NM_000207.3"
    assert result.length == 465
    assert round(result.gc_percent, 4) == 63.8710
    assert result.longest_orf_length == 333
    assert result.longest_orf_protein == (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
        "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
        "YQLENYCN"
    )


def test_analyze_batch_real_human_and_mouse():
    seqs = read_fasta("sample_data/batch_insulin_human_mouse.fasta")
    assert len(seqs) == 2

    batch = analyze_batch(seqs)
    assert len(batch.results) == 2

    human_result = next(r for r in batch.results if r.sequence_id == "NM_000207.3")
    mouse_result = next(r for r in batch.results if r.sequence_id == "NM_008387.5")

    assert human_result.longest_orf_length == 333
    assert mouse_result.longest_orf_length == 333
    assert human_result.longest_orf_protein != mouse_result.longest_orf_protein


def test_batch_summary_table_structure():
    seqs = read_fasta("sample_data/batch_insulin_human_mouse.fasta")
    batch = analyze_batch(seqs)
    table = batch.summary_table()

    assert len(table) == 2
    for row in table:
        assert set(row.keys()) == {
            "sequence_id", "length", "gc_percent", "at_percent",
            "ambiguous_bases", "orf_count", "longest_orf_length",
        }


def test_batch_preserves_input_order():
    seqs = read_fasta("sample_data/batch_insulin_human_mouse.fasta")
    batch = analyze_batch(seqs)
    result_ids = [r.sequence_id for r in batch.results]
    assert result_ids == [seqs[0].id, seqs[1].id]
