"""GFF/GFF3/GTF and BED annotation parsers with explicit coordinate normalization.

Pure Python, zero web-framework imports.
Coordinate convention:
- GFF/GFF3/GTF files are 1-based, inclusive [start, end].
- BED files are 0-based, half-open [chromStart, chromEnd).
  All parsed features normalize to 1-based inclusive (start_1based, end_1based)
  while preserving raw coordinates for transparency.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote

MAX_ANNOTATION_RECORDS = 10_000
_GTF_ATTR_RE = re.compile(r'(\S+)\s+"([^"]*)"')


def _parse_gff_attributes(attr_str: str, is_gtf: bool) -> dict[str, str]:
    attrs: dict[str, str] = {}
    s = (attr_str or "").strip()
    if not s or s == ".":
        return attrs
    if is_gtf or (' "' in s and "=" not in s.split(";")[0]):
        for key, val in _GTF_ATTR_RE.findall(s):
            attrs[key] = val
        return attrs
    for item in s.split(";"):
        item = item.strip()
        if not item:
            continue
        if "=" in item:
            k, v = item.split("=", 1)
            attrs[unquote(k.strip())] = unquote(v.strip())
        else:
            attrs[item] = "true"
    return attrs


def parse_gff(text: str, *, max_records: int = MAX_ANNOTATION_RECORDS) -> dict[str, Any]:
    """Parse GFF, GFF3, or GTF annotation lines."""
    features: list[dict[str, Any]] = []
    directives: list[str] = []
    warnings: list[str] = []
    detected_flavor = "gff3"
    truncated = False

    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("##"):
            directives.append(line)
            if "gff-version 2" in line.lower():
                detected_flavor = "gff2"
            continue
        if line.startswith("#"):
            continue
        if line == "##FASTA":
            break
        if len(features) >= max_records:
            truncated = True
            warnings.append(f"Feature limit reached ({max_records}); remaining rows truncated.")
            break
        cols = line.split("\t")
        if len(cols) < 9:
            warnings.append(f"Line {line_no}: expected 9 tab-delimited columns, got {len(cols)}; skipped.")
            continue
        try:
            start = int(cols[3])
            end = int(cols[4])
        except ValueError:
            warnings.append(f"Line {line_no}: invalid integer start/end ({cols[3]}, {cols[4]}); skipped.")
            continue
        if start < 1 or end < start:
            warnings.append(f"Line {line_no}: invalid 1-based range {start}..{end}; skipped.")
            continue
        score = None if cols[5] == "." else cols[5]
        is_gtf = ' "' in cols[8] and "=" not in cols[8].split(";")[0]
        if is_gtf:
            detected_flavor = "gtf"
        attrs = _parse_gff_attributes(cols[8], is_gtf=is_gtf)
        feat_id = attrs.get("ID") or attrs.get("gene_id") or attrs.get("transcript_id") or attrs.get("Name") or f"feat_{len(features) + 1}"
        features.append({
            "id": feat_id,
            "seqid": cols[0],
            "source": cols[1],
            "type": cols[2],
            "start": start,
            "end": end,
            "start_1based": start,
            "end_1based": end,
            "length": end - start + 1,
            "score": score,
            "strand": cols[7] if cols[6] not in ("+", "-", ".") else cols[6],
            "phase": cols[7],
            "attributes": attrs,
            "coordinate_system": "1-based inclusive",
        })

    if not features and not directives:
        raise ValueError("No valid GFF/GFF3/GTF records found.")

    type_counts: dict[str, int] = {}
    for f in features:
        type_counts[f["type"]] = type_counts.get(f["type"], 0) + 1

    return {
        "format": detected_flavor,
        "provenance_tag": "computed",
        "coordinate_note": "GFF/GFF3/GTF coordinates are 1-based inclusive [start, end].",
        "directives": directives[:30],
        "feature_count": len(features),
        "type_counts": type_counts,
        "truncated": truncated,
        "warnings": warnings[:30],
        "features": features,
    }


def parse_bed(text: str, *, max_records: int = MAX_ANNOTATION_RECORDS) -> dict[str, Any]:
    """Parse BED3–BED12 annotation lines and normalize coordinates to 1-based inclusive."""
    features: list[dict[str, Any]] = []
    warnings: list[str] = []
    truncated = False

    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("track ") or line.startswith("browser "):
            continue
        if len(features) >= max_records:
            truncated = True
            warnings.append(f"Record limit reached ({max_records}); remaining rows truncated.")
            break
        cols = line.split("\t") if "\t" in line else line.split()
        if len(cols) < 3:
            warnings.append(f"Line {line_no}: expected at least 3 BED columns, got {len(cols)}; skipped.")
            continue
        try:
            chrom_start = int(cols[1])
            chrom_end = int(cols[2])
        except ValueError:
            warnings.append(f"Line {line_no}: invalid BED coordinates ({cols[1]}, {cols[2]}); skipped.")
            continue
        if chrom_start < 0 or chrom_end <= chrom_start:
            warnings.append(f"Line {line_no}: invalid 0-based half-open range [{chrom_start}, {chrom_end}); skipped.")
            continue
        name = cols[3] if len(cols) > 3 else f"bed_{len(features) + 1}"
        score = cols[4] if len(cols) > 4 else None
        strand = cols[5] if len(cols) > 5 and cols[5] in ("+", "-", ".") else "."
        features.append({
            "id": name,
            "seqid": cols[0],
            "type": "region",
            "raw_start_0based": chrom_start,
            "raw_end_halfopen": chrom_end,
            "start": chrom_start + 1,
            "end": chrom_end,
            "start_1based": chrom_start + 1,
            "end_1based": chrom_end,
            "length": chrom_end - chrom_start,
            "score": score,
            "strand": strand,
            "coordinate_system": "raw 0-based half-open [start, end), normalized to 1-based inclusive",
        })

    if not features:
        raise ValueError("No valid BED records found.")

    return {
        "format": "bed",
        "provenance_tag": "computed",
        "coordinate_note": (
            "BED uses 0-based half-open [chromStart, chromEnd); "
            "start_1based = chromStart + 1, end_1based = chromEnd."
        ),
        "feature_count": len(features),
        "truncated": truncated,
        "warnings": warnings[:30],
        "features": features,
    }
