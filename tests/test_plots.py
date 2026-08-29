"""Tests for plot generation.

These tests confirm plots are generated as real, non-empty files from
real computed data. They do not verify visual/pixel correctness --
that would need manual review, not automated testing.
"""

import os
from pathlib import Path

from visualization.plots import (
    plot_gc_content,
    plot_nucleotide_composition,
    plot_orf_length_distribution,
    plot_codon_usage,
)
from file_io.fasta import read_fasta
from dna.composition import gc_content
from dna.orf import six_frame_orfs
from protein.codon_usage import codon_usage_table


def test_plot_gc_content_creates_file(tmp_path):
    output = tmp_path / "gc.png"
    plot_gc_content(["seq1", "seq2"], [45.0, 55.0], output)
    assert output.exists()
    assert output.stat().st_size > 0


def test_plot_nucleotide_composition_creates_file(tmp_path):
    output = tmp_path / "comp.png"
    plot_nucleotide_composition("seq1", {"A": 10, "T": 8, "G": 12, "C": 9}, output)
    assert output.exists()
    assert output.stat().st_size > 0


def test_plot_orf_length_distribution_creates_file(tmp_path):
    output = tmp_path / "orf_lengths.png"
    plot_orf_length_distribution([30, 45, 60, 60, 90], output)
    assert output.exists()
    assert output.stat().st_size > 0


def test_plot_orf_length_distribution_handles_empty_list(tmp_path):
    output = tmp_path / "empty_orfs.png"
    plot_orf_length_distribution([], output)
    assert output.exists()


def test_plot_codon_usage_creates_file(tmp_path):
    output = tmp_path / "codon_usage.png"
    records = [
        {"codon": "ATG", "amino_acid": "M", "count": 10, "percent": 40.0},
        {"codon": "CTG", "amino_acid": "L", "count": 8, "percent": 32.0},
        {"codon": "GGG", "amino_acid": "G", "count": 7, "percent": 28.0},
    ]
    plot_codon_usage(records, output)
    assert output.exists()
    assert output.stat().st_size > 0


def test_all_plots_from_real_insulin_data(tmp_path):
    """Run all four plot functions using real computed insulin data,
    confirming the full computation-to-visualization pipeline works
    end-to-end without error.
    """
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    seq = seqs[0]

    gc = gc_content(seq)
    plot_gc_content([seq.id], [gc], tmp_path / "real_gc.png")
    assert (tmp_path / "real_gc.png").exists()

    from dna.composition import nucleotide_counts
    plot_nucleotide_composition(seq.id, nucleotide_counts(seq), tmp_path / "real_comp.png")
    assert (tmp_path / "real_comp.png").exists()

    orfs = six_frame_orfs(seq.seq, min_length=1)
    plot_orf_length_distribution([o.length for o in orfs], tmp_path / "real_orfs.png")
    assert (tmp_path / "real_orfs.png").exists()

    cds_orf = next(o for o in orfs if o.frame == 3 and o.start == 60 and o.end == 392)
    usage = codon_usage_table(cds_orf.nt_sequence)
    plot_codon_usage(usage, tmp_path / "real_codons.png")
    assert (tmp_path / "real_codons.png").exists()
