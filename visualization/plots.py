"""Visualization: GC content, nucleotide composition, ORF length, and codon usage plots.

Uses matplotlib with the non-interactive 'Agg' backend, since this is a
CLI tool with no display -- plots are saved directly to files, not shown
interactively.
"""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from pathlib import Path
from typing import Union


def plot_gc_content(sequence_ids: list[str], gc_percents: list[float], output_path: Union[str, Path]) -> None:
    """Bar chart of GC% per sequence, saved to output_path."""
    fig, ax = plt.subplots(figsize=(max(6, len(sequence_ids) * 0.8), 5))
    ax.bar(sequence_ids, gc_percents, color="steelblue")
    ax.set_ylabel("GC content (%)")
    ax.set_xlabel("Sequence")
    ax.set_title("GC Content by Sequence")
    ax.set_ylim(0, 100)
    plt.xticks(rotation=45, ha="right")
    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def plot_nucleotide_composition(sequence_id: str, base_counts: dict[str, int], output_path: Union[str, Path]) -> None:
    """Bar chart of nucleotide composition for a single sequence."""
    bases = sorted(base_counts.keys())
    counts = [base_counts[b] for b in bases]

    fig, ax = plt.subplots(figsize=(6, 5))
    ax.bar(bases, counts, color="darkorange")
    ax.set_ylabel("Count")
    ax.set_xlabel("Base")
    ax.set_title(f"Nucleotide Composition: {sequence_id}")
    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def plot_orf_length_distribution(orf_lengths: list[int], output_path: Union[str, Path]) -> None:
    """Histogram of ORF lengths."""
    fig, ax = plt.subplots(figsize=(6, 5))
    if orf_lengths:
        ax.hist(orf_lengths, bins=min(20, len(set(orf_lengths))) or 1, color="seagreen", edgecolor="black")
    ax.set_xlabel("ORF length (nt)")
    ax.set_ylabel("Frequency")
    ax.set_title("ORF Length Distribution")
    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def plot_codon_usage(codon_usage_records: list[dict], output_path: Union[str, Path], top_n: int = 20) -> None:
    """Bar chart of the top_n most frequent codons.

    Args:
        codon_usage_records: List of dicts as returned by
            protein.codon_usage.codon_usage_table() (already sorted
            by count, descending).
        output_path: Where to save the plot.
        top_n: Number of top codons to display (default 20, to keep
            the chart readable rather than showing all 64).
    """
    top_records = codon_usage_records[:top_n]
    codons = [r["codon"] for r in top_records]
    percents = [r["percent"] for r in top_records]

    fig, ax = plt.subplots(figsize=(max(8, len(codons) * 0.4), 5))
    ax.bar(codons, percents, color="mediumpurple")
    ax.set_ylabel("Usage (%)")
    ax.set_xlabel("Codon")
    ax.set_title(f"Codon Usage (top {len(top_records)})")
    plt.xticks(rotation=90)
    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)
