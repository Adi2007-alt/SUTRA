"""Full SŪTRA command-line interface (CLI) dispatcher.

Pure Python, zero mandatory web-framework imports (``uvicorn`` imported lazily
only when ``serve`` is invoked).

Exit codes:
    0 — Success
    1 — Invalid input / usage error
    2 — Validation failure
    3 — Processing failure
    4 — Configuration / runtime environment error
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from comparison.alignment import align_sequences
from core.batch import analyze_batch
from core.benchmark import run_benchmark
from core.sequence import Sequence
from dna.composition import gc_content, nucleotide_counts
from dna.orf import six_frame_orfs
from dna.restriction import digest_dna
from dna.statistics import basic_stats
from file_io.fasta import FastaParseError, read_fasta
from file_io.fastq import compute_fastq_qc
from file_io.structured import decompress_gzip_safe
from file_io.validation import validate_sequences
from reporting.center import generate_report
from reporting.report import generate_report as generate_legacy_report
from rna.transcription import transcribe_dna_to_rna
from rna.translation import translate_rna

EXIT_OK = 0
EXIT_INVALID_INPUT = 1
EXIT_VALIDATION_FAIL = 2
EXIT_PROCESSING_FAIL = 3
EXIT_CONFIG_ERROR = 4

KNOWN_SUBCOMMANDS = frozenset({
    "analyze",
    "validate",
    "stats",
    "translate",
    "orf",
    "compare",
    "fastq-qc",
    "restriction",
    "report",
    "benchmark",
    "serve",
})


def _read_text_source(source: str) -> str:
    """Read text from stdin ('-') or a file path (transparently decompressing .gz)."""
    if source == "-":
        return sys.stdin.read()
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"Input path not found: {source}")
    if path.is_dir():
        raise IsADirectoryError(f"Expected file, got directory: {source}")
    raw = path.read_bytes()
    if path.suffix.lower() == ".gz" or raw[:2] == b"\x1f\x8b":
        raw = decompress_gzip_safe(raw)
    return raw.decode("utf-8", errors="replace")


def _parse_fasta_text(text: str, fallback_id: str = "INPUT") -> list[Sequence]:
    seqs: list[Sequence] = []
    cur_id: str | None = None
    chunks: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(">"):
            if cur_id is not None:
                seqs.append(Sequence(id=cur_id, description="", seq="".join(chunks).upper()))
            cur_id = line[1:].strip().split()[0] or f"SEQ_{len(seqs)+1}"
            chunks = []
        else:
            chunks.append(line)
    if cur_id is not None:
        seqs.append(Sequence(id=cur_id, description="", seq="".join(chunks).upper()))
    elif chunks:
        # Allow bare raw sequence from stdin/file
        seqs.append(Sequence(id=fallback_id, description="", seq="".join(chunks).upper()))
    return seqs


def _load_sequences(source: str) -> list[Sequence]:
    """Load FASTA sequences from file, directory batch, .gz, or stdin ('-')."""
    if source == "-":
        return _parse_fasta_text(sys.stdin.read(), fallback_id="STDIN")
    p = Path(source)
    if not p.exists():
        raise FileNotFoundError(f"Input path not found: {source}")
    if p.is_dir():
        found: list[Sequence] = []
        for f in sorted(p.iterdir()):
            if f.is_file() and f.suffix.lower() in (".fa", ".fasta", ".fna", ".txt", ".gz"):
                found.extend(_parse_fasta_text(_read_text_source(str(f)), fallback_id=f.stem))
        return found
    return _parse_fasta_text(_read_text_source(source), fallback_id=p.stem)


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, default=str))
    elif isinstance(data, str):
        print(data)
    else:
        print(json.dumps(data, indent=2, default=str))


def _build_subparser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sutra", description="SŪTRA Computational Biology Platform CLI")
    sub = p.add_subparsers(dest="command", required=True)

    for cmd_name, help_txt in [
        ("analyze", "Run full DNA composition, stats, and 6-frame ORF analysis."),
        ("validate", "Validate FASTA sequence records."),
        ("stats", "Compute basic length, GC%%, and base composition statistics."),
        ("translate", "Transcribe DNA to mRNA and translate to protein."),
        ("orf", "Find 6-frame open reading frames (ORFs)."),
    ]:
        sp = sub.add_parser(cmd_name, help=help_txt)
        sp.add_argument("input", nargs="?", default="-", help="Input FASTA path, directory, .gz, or '-' for stdin.")
        sp.add_argument("--min-orf-length", type=int, default=30)
        sp.add_argument("--json", action="store_true", dest="as_json")

    sp_cmp = sub.add_parser("compare", help="Globally align two DNA/protein sequences.")
    sp_cmp.add_argument("seq_a", help="First sequence or FASTA path.")
    sp_cmp.add_argument("seq_b", help="Second sequence or FASTA path.")
    sp_cmp.add_argument("--json", action="store_true", dest="as_json")

    sp_fq = sub.add_parser("fastq-qc", help="Compute FastQC-style Read QC metrics on FASTQ/.gz/stdin.")
    sp_fq.add_argument("input", nargs="?", default="-")
    sp_fq.add_argument("--json", action="store_true", dest="as_json")

    sp_res = sub.add_parser("restriction", help="Run in-silico restriction digest & virtual gel model.")
    sp_res.add_argument("input", nargs="?", default="-")
    sp_res.add_argument("--enzymes", default="EcoRI,BamHI,HindIII,SmaI")
    sp_res.add_argument("--circular", action="store_true")
    sp_res.add_argument("--json", action="store_true", dest="as_json")

    sp_rep = sub.add_parser("report", help="Generate multi-format report from FASTA/JSON input.")
    sp_rep.add_argument("input", help="Input FASTA path, .gz, or '-'.")
    sp_rep.add_argument("--format", default="md", dest="fmt")
    sp_rep.add_argument("--output", "-o", required=True)
    sp_rep.add_argument("--title", default="SŪTRA CLI Report")

    sp_bench = sub.add_parser("benchmark", help="Run bounded runtime & tracemalloc memory benchmarks.")
    sp_bench.add_argument("--preset", choices=["small", "standard", "large"], default="small")
    sp_bench.add_argument("--json", action="store_true", dest="as_json")

    sp_srv = sub.add_parser("serve", help="Start the SŪTRA FastAPI/Uvicorn web server.")
    sp_srv.add_argument("--host", default="127.0.0.1")
    sp_srv.add_argument("--port", type=int, default=8000)

    return p


def _run_legacy_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="SUTRA DNA Sequence Analysis Toolkit (legacy mode)")
    parser.add_argument("--input", required=True, help="Path to input FASTA file.")
    parser.add_argument("--output", required=True, help="Path to write report.")
    parser.add_argument("--min-orf-length", type=int, default=1)
    args = parser.parse_args(argv)

    input_path = Path(args.input)
    try:
        sequences = read_fasta(input_path)
    except (FileNotFoundError, FastaParseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    validation = validate_sequences(sequences)
    if validation.has_errors():
        print("Validation errors found:", file=sys.stderr)
        print(validation.summary(), file=sys.stderr)
        return EXIT_INVALID_INPUT

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(sequences) == 1:
        generate_legacy_report(sequences[0], output_path, min_orf_length=args.min_orf_length)
        print(f"Report written to: {output_path}")
    else:
        print(f"Batch mode: {len(sequences)} sequences detected.")
        for seq in sequences:
            seq_output = output_path.parent / f"{output_path.stem}_{seq.id}{output_path.suffix}"
            generate_legacy_report(seq, seq_output, min_orf_length=args.min_orf_length)
            print(f"  Report written to: {seq_output}")
        batch = analyze_batch(sequences, min_orf_length=args.min_orf_length)
        print()
        print("Batch summary:")
        print(f"{'ID':<20}{'Length':<10}{'GC%':<10}{'ORFs':<8}{'Longest ORF':<14}")
        for row in batch.summary_table():
            print(f"{row['sequence_id']:<20}{row['length']:<10}{row['gc_percent']:<10}{row['orf_count']:<8}{row['longest_orf_length']:<14}")
    return EXIT_OK


def run_cli(argv: list[str] | None = None) -> int:
    """Dispatch legacy flags or subcommands with documented exit codes."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list or args_list[0].startswith("-") and args_list[0] not in ("-h", "--help"):
        return _run_legacy_cli(args_list)
    if args_list[0] not in KNOWN_SUBCOMMANDS and args_list[0] not in ("-h", "--help"):
        print(f"Unknown subcommand: {args_list[0]}. Valid: {', '.join(sorted(KNOWN_SUBCOMMANDS))}", file=sys.stderr)
        return EXIT_INVALID_INPUT

    parser = _build_subparser()
    try:
        ns = parser.parse_args(args_list)
    except SystemExit as exc:
        return EXIT_OK if exc.code == 0 else EXIT_INVALID_INPUT

    cmd = ns.command
    try:
        if cmd == "serve":
            proc = subprocess.run(
                [sys.executable, "-m", "uvicorn", "api.main:app", "--host", ns.host, "--port", str(ns.port)],
                check=False,
            )
            return EXIT_OK if proc.returncode == 0 else EXIT_CONFIG_ERROR

        if cmd == "benchmark":
            res = run_benchmark(preset=ns.preset)
            _emit(res, ns.as_json)
            return EXIT_OK

        if cmd == "fastq-qc":
            text = _read_text_source(ns.input)
            res = compute_fastq_qc(text)
            _emit(res, ns.as_json)
            return EXIT_OK

        if cmd == "compare":
            def _resolve(arg: str) -> str:
                if Path(arg).is_file():
                    s = _load_sequences(arg)
                    return s[0].seq if s else ""
                return arg.strip().upper()
            sa, sb = _resolve(ns.seq_a), _resolve(ns.seq_b)
            if not sa or not sb:
                print("Both sequences must be non-empty.", file=sys.stderr)
                return EXIT_INVALID_INPUT
            res = align_sequences(sa, sb)
            _emit(res.to_dict() if hasattr(res, "to_dict") else res, ns.as_json)
            return EXIT_OK

        if cmd == "restriction":
            seqs = _load_sequences(ns.input)
            if not seqs:
                print("No input sequence found.", file=sys.stderr)
                return EXIT_INVALID_INPUT
            enz_list = [e.strip() for e in ns.enzymes.split(",") if e.strip()]
            res = digest_dna(seqs[0].seq, enzymes=enz_list, circular=ns.circular)
            _emit(res, ns.as_json)
            return EXIT_OK

        if cmd == "report":
            seqs = _load_sequences(ns.input)
            if not seqs:
                print("No input sequence found.", file=sys.stderr)
                return EXIT_INVALID_INPUT
            s0 = seqs[0]
            bundle = {
                "sequence_id": s0.id,
                "sequence": s0.seq,
                "dna_stats": {
                    "length_nt": len(s0.seq),
                    "gc_percent": round(gc_content(s0), 2),
                    "base_counts": nucleotide_counts(s0),
                },
            }
            payload, _, _ = generate_report(bundle, fmt=ns.fmt, title=ns.title)
            out_p = Path(ns.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_bytes(payload)
            print(f"Report written: {out_p} ({len(payload)} bytes)")
            return EXIT_OK

        # analyze / validate / stats / translate / orf
        seqs = _load_sequences(ns.input)
        if not seqs:
            print("No sequences found in input.", file=sys.stderr)
            return EXIT_INVALID_INPUT

        val = validate_sequences(seqs)
        if cmd == "validate":
            ok = not val.has_errors()
            _emit({"valid": ok, "sequence_count": len(seqs), "summary": val.summary()}, ns.as_json)
            return EXIT_OK if ok else EXIT_VALIDATION_FAIL

        if val.has_errors():
            print(val.summary(), file=sys.stderr)
            return EXIT_VALIDATION_FAIL

        if cmd == "stats":
            rows = [{"id": s.id, **basic_stats(s), "gc_percent": round(gc_content(s), 2), "base_counts": nucleotide_counts(s)} for s in seqs]
            _emit(rows, ns.as_json)
            return EXIT_OK

        if cmd == "orf":
            out = []
            for s in seqs:
                orfs = six_frame_orfs(s.seq, min_length=ns.min_orf_length)
                out.append({
                    "id": s.id,
                    "orf_count": len(orfs),
                    "orfs": [{"start": o.start, "end": o.end, "strand": o.strand, "frame": o.frame, "length": o.length} for o in orfs[:50]],
                })
            _emit(out, ns.as_json)
            return EXIT_OK

        if cmd == "translate":
            out = []
            for s in seqs:
                mrna = transcribe_dna_to_rna(s.seq)
                tr = translate_rna(mrna, genetic_code=1)
                prot = tr.get("protein_sequence") or tr.get("protein") or str(tr)
                out.append({"id": s.id, "mrna_length": len(mrna), "protein": prot})
            _emit(out, ns.as_json)
            return EXIT_OK

        if cmd == "analyze":
            batch = analyze_batch(seqs, min_orf_length=ns.min_orf_length)
            _emit({"sequence_count": len(seqs), "summary": batch.summary_table()}, ns.as_json)
            return EXIT_OK

    except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except Exception as exc:
        print(f"Processing error: {exc}", file=sys.stderr)
        return EXIT_PROCESSING_FAIL

    return EXIT_OK
