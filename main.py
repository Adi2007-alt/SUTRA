"""SUTRA Phase 1 CLI entry point.

Usage:
    python main.py --input <fasta_file> --output <report_file> [--min-orf-length N]

For batch input (multiple sequences in one FASTA file), a separate
report is generated per sequence, plus a combined summary table printed
to the console.
"""

import argparse
import sys
from pathlib import Path

from file_io.fasta import read_fasta, FastaParseError
from file_io.validation import validate_sequences
from core.batch import analyze_batch
from reporting.report import generate_report


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="SUTRA Phase 1 -- DNA Sequence Analysis Toolkit"
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to input FASTA file (single or multiple sequences)."
    )
    parser.add_argument(
        "--output", required=True,
        help="Path to write the report. For multi-sequence input, this is "
             "used as a prefix; each sequence gets its own '<prefix>_<id>.txt' file."
    )
    parser.add_argument(
        "--min-orf-length", type=int, default=1,
        help="Minimum ORF length in nucleotides, including the stop codon (default: 1)."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    input_path = Path(args.input)

    try:
        sequences = read_fasta(input_path)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except FastaParseError as exc:
        print(f"Error parsing FASTA file: {exc}", file=sys.stderr)
        return 1

    validation = validate_sequences(sequences)
    if validation.has_errors():
        print("Validation errors found:", file=sys.stderr)
        print(validation.summary(), file=sys.stderr)
        return 1
    if validation.has_warnings():
        print("Validation warnings:")
        print(validation.summary())
        print()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if len(sequences) == 1:
        generate_report(sequences[0], output_path, min_orf_length=args.min_orf_length)
        print(f"Report written to: {output_path}")
    else:
        print(f"Batch mode: {len(sequences)} sequences detected.")
        for seq in sequences:
            seq_output = output_path.parent / f"{output_path.stem}_{seq.id}{output_path.suffix}"
            generate_report(seq, seq_output, min_orf_length=args.min_orf_length)
            print(f"  Report written to: {seq_output}")

        batch = analyze_batch(sequences, min_orf_length=args.min_orf_length)
        print()
        print("Batch summary:")
        print(f"{'ID':<20}{'Length':<10}{'GC%':<10}{'ORFs':<8}{'Longest ORF':<14}")
        for row in batch.summary_table():
            print(
                f"{row['sequence_id']:<20}{row['length']:<10}"
                f"{row['gc_percent']:<10}{row['orf_count']:<8}{row['longest_orf_length']:<14}"
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
