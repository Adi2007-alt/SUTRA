"""Pure-Python GenBank and EMBL flat-file parsers.

Zero web-framework imports. Extracts locus/accession, organism, definition,
annotations/features (gene, CDS, exon, mRNA, etc.), and sequence string.
"""

from __future__ import annotations

import re
from typing import Any

MAX_FEATURES = 500
_LOCATION_RE = re.compile(r"(complement\()?(\d+)\.\.(\d+)\)?")


def _parse_location(loc: str) -> tuple[int | None, int | None, str]:
    m = _LOCATION_RE.search(loc or "")
    if not m:
        return None, None, "+"
    strand = "-" if m.group(1) else "+"
    return int(m.group(2)), int(m.group(3)), strand


def _parse_genbank_record(block: str) -> dict[str, Any]:
    lines = block.splitlines()
    locus = ""
    definition = ""
    accession = ""
    organism = ""
    features: list[dict[str, Any]] = []
    seq_chars: list[str] = []

    section = "header"
    current_feat: dict[str, Any] | None = None
    last_qual_key: str | None = None

    for raw in lines:
        if raw.startswith("//"):
            break
        if raw.startswith("FEATURES"):
            section = "features"
            continue
        if raw.startswith("ORIGIN"):
            if current_feat:
                features.append(current_feat)
                current_feat = None
            section = "origin"
            continue

        if section == "header":
            if raw.startswith("LOCUS"):
                parts = raw.split()
                locus = parts[1] if len(parts) > 1 else ""
            elif raw.startswith("DEFINITION"):
                definition = raw[12:].strip()
            elif raw.startswith("ACCESSION"):
                accession = raw[12:].strip().split()[0] if raw[12:].strip() else ""
            elif raw.strip().startswith("ORGANISM"):
                organism = raw.strip()[len("ORGANISM"):].strip()
        elif section == "features":
            if len(raw) >= 21 and raw[:5].strip() == "" and raw[5:21].strip():
                if current_feat and len(features) < MAX_FEATURES:
                    features.append(current_feat)
                ftype = raw[5:21].strip()
                loc = raw[21:].strip()
                start, end, strand = _parse_location(loc)
                current_feat = {
                    "type": ftype,
                    "location": loc,
                    "start": start,
                    "end": end,
                    "strand": strand,
                    "qualifiers": {},
                }
                last_qual_key = None
            elif current_feat is not None:
                stripped = raw.strip()
                if stripped.startswith("/"):
                    if "=" in stripped:
                        k, v = stripped[1:].split("=", 1)
                        v_clean = v.strip().strip('"')
                        current_feat["qualifiers"][k] = v_clean
                        last_qual_key = k
                    else:
                        k = stripped[1:]
                        current_feat["qualifiers"][k] = True
                        last_qual_key = k
                elif last_qual_key and isinstance(current_feat["qualifiers"].get(last_qual_key), str):
                    current_feat["qualifiers"][last_qual_key] += stripped.rstrip('"')
        elif section == "origin":
            seq_chars.append("".join(ch for ch in raw if ch.isalpha()).upper())

    if current_feat and len(features) < MAX_FEATURES:
        features.append(current_feat)

    sequence = "".join(seq_chars)
    return {
        "id": accession or locus or "unknown",
        "locus": locus,
        "accession": accession,
        "definition": definition,
        "organism": organism,
        "length": len(sequence),
        "sequence": sequence,
        "feature_count": len(features),
        "features": features,
    }


def parse_genbank(text: str) -> dict[str, Any]:
    """Parse one or more GenBank flat-file records."""
    blocks = [b for b in re.split(r"(?m)^//\s*$", text) if "LOCUS" in b or "ORIGIN" in b]
    if not blocks:
        raise ValueError("No valid GenBank records found (missing LOCUS/ORIGIN markers).")
    records = [_parse_genbank_record(b) for b in blocks[:50]]
    return {
        "format": "genbank",
        "provenance_tag": "computed",
        "parser": "pure_python_genbank",
        "record_count": len(records),
        "records": records,
    }


def _parse_embl_record(block: str) -> dict[str, Any]:
    id_line = ""
    accession = ""
    description = ""
    organism = ""
    features: list[dict[str, Any]] = []
    seq_chars: list[str] = []
    in_seq = False
    current_feat: dict[str, Any] | None = None

    for raw in block.splitlines():
        if raw.startswith("//"):
            break
        if raw.startswith("SQ"):
            if current_feat and len(features) < MAX_FEATURES:
                features.append(current_feat)
                current_feat = None
            in_seq = True
            continue
        if in_seq:
            seq_chars.append("".join(ch for ch in raw if ch.isalpha()).upper())
            continue
        tag = raw[:2]
        body = raw[5:].strip() if len(raw) > 5 else ""
        if tag == "ID":
            id_line = body.split(";")[0].strip()
        elif tag == "AC":
            accession = body.split(";")[0].strip()
        elif tag == "DE":
            description = (description + " " + body).strip()
        elif tag == "OS":
            organism = body.rstrip(".")
        elif tag == "FT":
            ft_body = raw[5:]
            if ft_body[:16].strip():
                if current_feat and len(features) < MAX_FEATURES:
                    features.append(current_feat)
                ftype = ft_body[:16].strip()
                loc = ft_body[16:].strip()
                start, end, strand = _parse_location(loc)
                current_feat = {
                    "type": ftype,
                    "location": loc,
                    "start": start,
                    "end": end,
                    "strand": strand,
                    "qualifiers": {},
                }
            elif current_feat is not None:
                stripped = ft_body.strip()
                if stripped.startswith("/") and "=" in stripped:
                    k, v = stripped[1:].split("=", 1)
                    current_feat["qualifiers"][k] = v.strip().strip('"')

    if current_feat and len(features) < MAX_FEATURES:
        features.append(current_feat)

    sequence = "".join(seq_chars)
    return {
        "id": accession or id_line or "unknown",
        "accession": accession,
        "definition": description,
        "organism": organism,
        "length": len(sequence),
        "sequence": sequence,
        "feature_count": len(features),
        "features": features,
    }


def parse_embl(text: str) -> dict[str, Any]:
    """Parse one or more EMBL flat-file records."""
    blocks = [b for b in re.split(r"(?m)^//\s*$", text) if re.search(r"(?m)^ID\s{3}", b) or re.search(r"(?m)^SQ\s", b)]
    if not blocks:
        raise ValueError("No valid EMBL records found (missing ID/SQ markers).")
    records = [_parse_embl_record(b) for b in blocks[:50]]
    return {
        "format": "embl",
        "provenance_tag": "computed",
        "parser": "pure_python_embl",
        "record_count": len(records),
        "records": records,
    }
