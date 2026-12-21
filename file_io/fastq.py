"""FASTQ parser and FastQC-style Read QC metrics engine.

Pure Python, zero web-framework imports.
Supports Phred+33 (Sanger/Illumina 1.8+) and Phred+64 (legacy Illumina 1.3–1.7)
detection, multi-line record validation, corrupt record reporting, and bounded
per-base quality/length/GC/N/duplicate/overrepresented-prefix metrics.
"""

from __future__ import annotations

import math
from collections import Counter
from statistics import median
from typing import Any

MAX_FASTQ_RECORDS = 50_000
MAX_FASTQ_BYTES = 20 * 1024 * 1024
MAX_QC_PROFILE_POSITIONS = 500
TOP_OVERREPRESENTED_LIMIT = 10


class FastqParseError(ValueError):
    """Raised when FASTQ input is malformed or exceeds safety bounds."""


def detect_phred_encoding(qual_chars: str) -> dict[str, Any]:
    """Detect likely Phred ASCII offset (+33 vs +64) from observed quality characters."""
    if not qual_chars:
        return {"offset": 33, "encoding": "Phred+33 (assumed)", "confidence": "low", "note": "No quality characters observed."}
    ords = [ord(c) for c in qual_chars]
    min_o = min(ords)
    max_o = max(ords)
    if min_o < 59:
        return {
            "offset": 33,
            "encoding": "Phred+33 (Sanger / Illumina 1.8+)",
            "confidence": "high",
            "ascii_range": [min_o, max_o],
            "note": f"Observed ASCII {min_o}–{max_o}; values <59 uniquely indicate Phred+33.",
        }
    if max_o > 74 and min_o >= 64:
        return {
            "offset": 64,
            "encoding": "Phred+64 (legacy Illumina 1.3–1.7)",
            "confidence": "high",
            "ascii_range": [min_o, max_o],
            "note": f"Observed ASCII {min_o}–{max_o}; values >74 with min >=64 indicate legacy Phred+64.",
        }
    return {
        "offset": 33,
        "encoding": "Phred+33 (ambiguous ASCII 59–74, defaulted to +33)",
        "confidence": "medium",
        "ascii_range": [min_o, max_o],
        "note": f"Observed ASCII {min_o}–{max_o} overlaps Phred+33 and Phred+64; verify instrument origin.",
    }


def parse_fastq(
    text: str,
    *,
    max_records: int = MAX_FASTQ_RECORDS,
    phred_offset: int | None = None,
) -> dict[str, Any]:
    """Parse plain-text FASTQ records (including multi-line wrapped sequences/quals)."""
    if len(text.encode("utf-8")) > MAX_FASTQ_BYTES:
        raise FastqParseError(f"FASTQ text exceeds maximum allowed size ({MAX_FASTQ_BYTES // (1024 * 1024)} MB).")

    raw_lines = [ln.rstrip("\r") for ln in text.splitlines()]
    # Drop trailing empty lines only
    while raw_lines and raw_lines[-1] == "":
        raw_lines.pop()

    if not raw_lines:
        raise FastqParseError("FASTQ input is empty.")

    records: list[dict[str, Any]] = []
    warnings: list[str] = []
    errors: list[str] = []
    qual_sample_chunks: list[str] = []
    sample_len = 0

    i = 0
    n = len(raw_lines)
    truncated = False

    while i < n:
        # Skip blank lines between records
        if raw_lines[i] == "":
            i += 1
            continue
        if len(records) >= max_records:
            truncated = True
            warnings.append(f"Record limit reached ({max_records}); remaining reads were not parsed.")
            break

        header = raw_lines[i]
        if not header.startswith("@"):
            errors.append(f"Line {i + 1}: expected '@' header, got {header[:40]!r}")
            break
        i += 1

        seq_parts: list[str] = []
        while i < n and not raw_lines[i].startswith("+"):
            seq_parts.append(raw_lines[i].strip())
            i += 1

        if i >= n or not raw_lines[i].startswith("+"):
            errors.append(f"Line {i + 1}: missing '+' quality separator for record {header[:40]!r}")
            break
        if len(seq_parts) > 1:
            warnings.append(f"Record {header[1:].split()[0]} uses multi-line sequence formatting.")
        i += 1  # consume '+' line

        seq = "".join(seq_parts).upper()
        qual_parts: list[str] = []
        qual_len = 0
        while i < n and qual_len < len(seq):
            chunk = raw_lines[i].strip()
            qual_parts.append(chunk)
            qual_len += len(chunk)
            i += 1

        qual = "".join(qual_parts)
        # Check if next line is an extra quality line before a header
        if i < n and raw_lines[i] != "" and not raw_lines[i].startswith("@"):
            extra = raw_lines[i].strip()
            errors.append(
                f"Record {header[1:].split()[0]}: unexpected quality/extra characters at line {i + 1} "
                f"(length mismatch: seq={len(seq)}, qual>{len(qual)}, next={extra[:20]!r})."
            )
            break

        if len(qual) != len(seq):
            errors.append(
                f"Record {header[1:].split()[0]}: sequence length ({len(seq)}) != quality length ({len(qual)})."
            )
            break

        rec_id = header[1:].split()[0] if len(header) > 1 else f"read_{len(records) + 1}"
        records.append({"id": rec_id, "header": header[1:], "sequence": seq, "quality": qual})
        if sample_len < 100_000:
            qual_sample_chunks.append(qual)
            sample_len += len(qual)

    if errors:
        raise FastqParseError("; ".join(errors[:5]))
    if not records:
        raise FastqParseError("No valid FASTQ records found.")

    detected = detect_phred_encoding("".join(qual_sample_chunks))
    offset = phred_offset if phred_offset in (33, 64) else detected["offset"]
    if phred_offset in (33, 64) and phred_offset != detected["offset"]:
        warnings.append(
            f"User-specified Phred+{phred_offset} overrides auto-detected Phred+{detected['offset']}."
        )

    return {
        "format": "fastq",
        "records": records,
        "record_count": len(records),
        "truncated": truncated,
        "phred_detection": detected,
        "phred_offset": offset,
        "warnings": warnings,
    }


def _length_histogram(lengths: list[int], bins: int = 12) -> list[dict[str, Any]]:
    if not lengths:
        return []
    lo, hi = min(lengths), max(lengths)
    if lo == hi:
        return [{"bin_start": lo, "bin_end": hi, "label": f"{lo}", "count": len(lengths)}]
    step = max(1, math.ceil((hi - lo + 1) / bins))
    counts: Counter[int] = Counter()
    for val in lengths:
        idx = (val - lo) // step
        counts[idx] += 1
    out = []
    max_idx = (hi - lo) // step
    for idx in range(max_idx + 1):
        b0 = lo + idx * step
        b1 = min(hi, b0 + step - 1)
        out.append({"bin_start": b0, "bin_end": b1, "label": f"{b0}-{b1}" if b0 != b1 else f"{b0}", "count": counts.get(idx, 0)})
    return out


def _gc_histogram(gc_values: list[float]) -> list[dict[str, Any]]:
    # 10% bins from 0-100%
    counts = [0] * 10
    for gc in gc_values:
        idx = min(9, max(0, int(gc // 10)))
        counts[idx] += 1
    return [{"bin_start": i * 10, "bin_end": (i + 1) * 10, "label": f"{i*10}-{(i+1)*10}%", "count": counts[i]} for i in range(10)]


def compute_fastq_qc(
    text: str,
    *,
    max_records: int = MAX_FASTQ_RECORDS,
    phred_offset: int | None = None,
    preview_reads: int = 10,
) -> dict[str, Any]:
    """Parse FASTQ and compute comprehensive FastQC-style Read QC metrics."""
    parsed = parse_fastq(text, max_records=max_records, phred_offset=phred_offset)
    records = parsed["records"]
    offset = parsed["phred_offset"]

    lengths: list[int] = []
    gc_per_read: list[float] = []
    total_bases = 0
    total_gc = 0
    total_n = 0
    total_ambig = 0
    total_q20 = 0
    total_q30 = 0
    total_q_sum = 0.0

    # Per-base accumulators (bounded to MAX_QC_PROFILE_POSITIONS)
    pos_counts: list[int] = []
    pos_q_sum: list[float] = []
    pos_q20: list[int] = []
    pos_q30: list[int] = []
    pos_q_min: list[int] = []
    pos_q_max: list[int] = []

    seq_counts: Counter[str] = Counter()
    prefix_counts: Counter[str] = Counter()
    prefix_len = 20

    for rec in records:
        seq = rec["sequence"]
        qual = rec["quality"]
        L = len(seq)
        lengths.append(L)
        total_bases += L
        seq_counts[seq] += 1
        if L >= 12:
            prefix_counts[seq[: min(prefix_len, L)]] += 1

        gc_r = seq.count("G") + seq.count("C")
        n_r = seq.count("N")
        atgc_r = seq.count("A") + seq.count("T") + gc_r
        total_gc += gc_r
        total_n += n_r
        total_ambig += max(0, L - atgc_r)
        gc_per_read.append((gc_r / L * 100.0) if L else 0.0)

        for idx, ch in enumerate(qual):
            q = ord(ch) - offset
            total_q_sum += q
            if q >= 20:
                total_q20 += 1
            if q >= 30:
                total_q30 += 1
            if idx < MAX_QC_PROFILE_POSITIONS:
                if idx >= len(pos_counts):
                    pos_counts.append(0)
                    pos_q_sum.append(0.0)
                    pos_q20.append(0)
                    pos_q30.append(0)
                    pos_q_min.append(q)
                    pos_q_max.append(q)
                pos_counts[idx] += 1
                pos_q_sum[idx] += q
                if q >= 20:
                    pos_q20[idx] += 1
                if q >= 30:
                    pos_q30[idx] += 1
                if q < pos_q_min[idx]:
                    pos_q_min[idx] = q
                if q > pos_q_max[idx]:
                    pos_q_max[idx] = q

    read_count = len(records)
    unique_reads = len(seq_counts)
    duplicate_reads = read_count - unique_reads
    duplicate_rate_pct = round((duplicate_reads / read_count * 100.0) if read_count else 0.0, 2)

    per_base_profile = []
    for idx in range(len(pos_counts)):
        c = pos_counts[idx]
        per_base_profile.append({
            "position": idx + 1,
            "count": c,
            "mean_q": round(pos_q_sum[idx] / c, 2) if c else 0.0,
            "min_q": pos_q_min[idx],
            "max_q": pos_q_max[idx],
            "pct_q20": round(pos_q20[idx] / c * 100.0, 2) if c else 0.0,
            "pct_q30": round(pos_q30[idx] / c * 100.0, 2) if c else 0.0,
        })

    overrepresented = [
        {
            "prefix": pfx,
            "count": cnt,
            "percent": round(cnt / read_count * 100.0, 2),
        }
        for pfx, cnt in prefix_counts.most_common(TOP_OVERREPRESENTED_LIMIT)
        if cnt > 1 or read_count <= 5
    ]

    mean_q = round(total_q_sum / total_bases, 2) if total_bases else 0.0
    q20_pct = round(total_q20 / total_bases * 100.0, 2) if total_bases else 0.0
    q30_pct = round(total_q30 / total_bases * 100.0, 2) if total_bases else 0.0
    gc_pct = round(total_gc / total_bases * 100.0, 2) if total_bases else 0.0
    n_pct = round(total_n / total_bases * 100.0, 2) if total_bases else 0.0
    ambig_pct = round(total_ambig / total_bases * 100.0, 2) if total_bases else 0.0

    # Simple FastQC-style status checks
    checks = {
        "base_quality": "pass" if mean_q >= 28 else ("warn" if mean_q >= 20 else "fail"),
        "q30_fraction": "pass" if q30_pct >= 75 else ("warn" if q30_pct >= 50 else "fail"),
        "n_content": "pass" if n_pct < 1.0 else ("warn" if n_pct < 5.0 else "fail"),
        "duplication": "pass" if duplicate_rate_pct < 20.0 else ("warn" if duplicate_rate_pct < 50.0 else "fail"),
    }

    return {
        "format": "fastq",
        "provenance_tag": "computed",
        "phred_encoding": parsed["phred_detection"]["encoding"],
        "phred_offset": offset,
        "phred_detection": parsed["phred_detection"],
        "truncated": parsed["truncated"],
        "warnings": parsed["warnings"],
        "summary": {
            "read_count": read_count,
            "total_bases": total_bases,
            "min_length": min(lengths),
            "mean_length": round(total_bases / read_count, 2),
            "median_length": float(median(lengths)),
            "max_length": max(lengths),
            "mean_q": mean_q,
            "q20_percent": q20_pct,
            "q30_percent": q30_pct,
            "gc_percent": gc_pct,
            "n_percent": n_pct,
            "ambiguous_percent": ambig_pct,
            "unique_reads": unique_reads,
            "duplicate_reads": duplicate_reads,
            "duplicate_rate_percent": duplicate_rate_pct,
        },
        "checks": checks,
        "length_histogram": _length_histogram(lengths),
        "gc_distribution": _gc_histogram(gc_per_read),
        "per_base_quality": per_base_profile,
        "overrepresented_prefixes": overrepresented,
        "preview_reads": [
            {"id": r["id"], "length": len(r["sequence"]), "sequence": r["sequence"][:120], "quality_preview": r["quality"][:120]}
            for r in records[:preview_reads]
        ],
        "method_note": (
            "Pure-Python FastQC-style read summary computed deterministically from supplied FASTQ text. "
            f"Per-base profile covers first {MAX_QC_PROFILE_POSITIONS} cycles."
        ),
    }
