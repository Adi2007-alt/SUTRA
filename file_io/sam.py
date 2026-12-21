"""Plain-text SAM alignment summary parser.

Pure Python, zero web-framework imports.
Honestly notes that binary BAM/CRAM decoding requires external pysam/htslib.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

MAX_SAM_RECORDS = 20_000
_CIGAR_OP_RE = re.compile(r"(\d+)([MIDNSHP=X])")


def parse_sam(text: str, *, max_records: int = MAX_SAM_RECORDS) -> dict[str, Any]:
    """Summarize plain-text SAM headers, mapping flags, MAPQ bins, and CIGAR ops."""
    sq_refs: list[dict[str, str]] = []
    read_groups: list[dict[str, str]] = []
    total = 0
    mapped = 0
    unmapped = 0
    paired = 0
    reverse_strand = 0
    mapq_bins = Counter()
    cigar_ops = Counter()
    ref_counts = Counter()
    preview: list[dict[str, Any]] = []
    truncated = False

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("@"):
            parts = line.split("\t")
            tag = parts[0]
            kv = dict(p.split(":", 1) for p in parts[1:] if ":" in p)
            if tag == "@SQ":
                sq_refs.append(kv)
            elif tag == "@RG":
                read_groups.append(kv)
            continue
        if total >= max_records:
            truncated = True
            break
        cols = line.split("\t")
        if len(cols) < 11:
            continue
        total += 1
        qname = cols[0]
        try:
            flag = int(cols[1])
            pos = int(cols[3])
            mapq = int(cols[4])
        except ValueError:
            continue
        rname = cols[2]
        cigar = cols[5]
        is_unmapped = bool(flag & 0x4) or rname == "*"
        if is_unmapped:
            unmapped += 1
        else:
            mapped += 1
            ref_counts[rname] += 1
        if flag & 0x1:
            paired += 1
        if flag & 0x10:
            reverse_strand += 1

        if mapq == 0:
            mapq_bins["0"] += 1
        elif mapq < 10:
            mapq_bins["1-9"] += 1
        elif mapq < 20:
            mapq_bins["10-19"] += 1
        elif mapq < 30:
            mapq_bins["20-29"] += 1
        elif mapq < 60:
            mapq_bins["30-59"] += 1
        else:
            mapq_bins["60+"] += 1

        if cigar and cigar != "*":
            for num_s, op in _CIGAR_OP_RE.findall(cigar):
                cigar_ops[op] += int(num_s)

        if len(preview) < 10:
            preview.append({
                "qname": qname,
                "flag": flag,
                "rname": rname,
                "pos": pos,
                "mapq": mapq,
                "cigar": cigar,
                "mapped": not is_unmapped,
            })

    if total == 0 and not sq_refs and not read_groups:
        raise ValueError("No valid SAM header or alignment records found.")

    return {
        "format": "sam",
        "provenance_tag": "computed",
        "reference_count": len(sq_refs),
        "references": sq_refs[:50],
        "read_groups": read_groups[:20],
        "alignment_count": total,
        "mapped_count": mapped,
        "unmapped_count": unmapped,
        "mapped_percent": round(mapped / total * 100.0, 2) if total else 0.0,
        "paired_count": paired,
        "reverse_strand_count": reverse_strand,
        "mapq_distribution": {k: mapq_bins.get(k, 0) for k in ("0", "1-9", "10-19", "20-29", "30-59", "60+")},
        "cigar_summary": {
            "match_M_eq_X": cigar_ops["M"] + cigar_ops["="] + cigar_ops["X"],
            "insertions_I": cigar_ops["I"],
            "deletions_D": cigar_ops["D"],
            "skipped_N": cigar_ops["N"],
            "soft_clip_S": cigar_ops["S"],
            "hard_clip_H": cigar_ops["H"],
        },
        "top_references": [{"rname": r, "count": c} for r, c in ref_counts.most_common(10)],
        "preview": preview,
        "truncated": truncated,
        "note": (
            "Plain-text SAM summary only. Binary BAM and CRAM files require external "
            "pysam/htslib which is not bundled in this environment."
        ),
    }
