"""VCF variant parser with SNP/Indel classification and Mutation Lab handoff helper.

Pure Python, zero web-framework imports.
"""

from __future__ import annotations

from typing import Any

MAX_VCF_RECORDS = 5_000


def _classify_variant(ref: str, alt: str) -> str:
    if alt in (".", "*", "<DEL>", "<DUP>", "<INV>", "<CNV>"):
        return "structural_or_symbolic"
    if len(ref) == 1 and len(alt) == 1:
        return "snp"
    if len(ref) == len(alt):
        return "mnv"
    if len(alt) > len(ref):
        return "insertion"
    return "deletion"


def _parse_info(raw_info: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not raw_info or raw_info == ".":
        return out
    for part in raw_info.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k] = v
        elif part:
            out[part] = True
    return out


def _mutation_lab_handoff(chrom: str, pos: int, ref: str, alt: str) -> dict[str, Any] | None:
    """Build a direct single-edit payload compatible with Mutation Lab."""
    vtype = _classify_variant(ref, alt)
    if vtype == "snp":
        return {"mutation_type": "substitution", "position": pos, "ref": ref, "alt": alt, "chrom": chrom}
    if vtype == "insertion" and alt.startswith(ref):
        return {"mutation_type": "insertion", "position": pos + len(ref), "ref": ref, "alt": alt[len(ref):], "chrom": chrom}
    if vtype == "deletion" and ref.startswith(alt):
        return {"mutation_type": "deletion", "position": pos + len(alt), "ref": ref[len(alt):], "alt": "", "chrom": chrom}
    return None


def parse_vcf(text: str, *, max_records: int = MAX_VCF_RECORDS) -> dict[str, Any]:
    """Parse VCF v4.x metadata and variant records."""
    meta_lines: list[str] = []
    file_format = ""
    samples: list[str] = []
    variants: list[dict[str, Any]] = []
    warnings: list[str] = []
    counts = {"snp": 0, "mnv": 0, "insertion": 0, "deletion": 0, "structural_or_symbolic": 0}
    truncated = False

    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("##"):
            if line.startswith("##fileformat="):
                file_format = line.split("=", 1)[1].strip()
            if len(meta_lines) < 50:
                meta_lines.append(line)
            continue
        if line.startswith("#CHROM"):
            header_cols = line[1:].split("\t")
            if len(header_cols) > 9:
                samples = header_cols[9:]
            continue
        if len(variants) >= max_records:
            truncated = True
            warnings.append(f"VCF record limit reached ({max_records}); remaining variants truncated.")
            break
        cols = line.split("\t") if "\t" in line else line.split()
        if len(cols) < 8:
            warnings.append(f"Line {line_no}: expected >=8 VCF columns, got {len(cols)}; skipped.")
            continue
        try:
            pos = int(cols[1])
        except ValueError:
            warnings.append(f"Line {line_no}: invalid POS '{cols[1]}'; skipped.")
            continue
        chrom = cols[0]
        var_id = cols[2]
        ref = cols[3].upper()
        alts = [a.strip().upper() for a in cols[4].split(",") if a.strip()]
        qual_val: float | None = None
        if cols[5] != ".":
            try:
                qual_val = float(cols[5])
            except ValueError:
                qual_val = None
        flt = cols[6]
        info = _parse_info(cols[7])

        for alt in alts:
            vtype = _classify_variant(ref, alt)
            counts[vtype] = counts.get(vtype, 0) + 1
            variants.append({
                "chrom": chrom,
                "pos": pos,
                "id": var_id,
                "ref": ref,
                "alt": alt,
                "qual": qual_val,
                "filter": flt,
                "info": info,
                "variant_type": vtype,
                "mutation_lab_handoff": _mutation_lab_handoff(chrom, pos, ref, alt),
            })

    if not variants and not file_format:
        raise ValueError("No valid VCF header or variant records found.")

    return {
        "format": "vcf",
        "provenance_tag": "computed",
        "file_format": file_format or "VCF (unspecified version)",
        "metadata_line_count": len(meta_lines),
        "metadata_preview": meta_lines[:20],
        "samples": samples,
        "variant_count": len(variants),
        "type_counts": counts,
        "truncated": truncated,
        "warnings": warnings[:30],
        "variants": variants,
        "note": (
            "Informational variant parsing only; SŪTRA does NOT provide clinical variant "
            "interpretation, pathogenicity classification, or medical diagnosis."
        ),
    }
