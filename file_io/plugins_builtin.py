"""Built-in format plugin registrations and unified auto-detect parser for SŪTRA."""

from __future__ import annotations

import json
from typing import Any

from core.plugins import FormatPlugin, get_default_registry
from file_io.annotations import parse_bed, parse_gff
from file_io.fastq import compute_fastq_qc
from file_io.genbank_embl import parse_embl, parse_genbank
from file_io.sam import parse_sam
from file_io.structured import (
    decompress_gzip_safe,
    extract_tar_gz_safe,
    parse_xml_safe,
    parse_yaml_safe,
)
from file_io.vcf import parse_vcf

_REGISTERED = False


def _decode(data: bytes | str) -> str:
    return data if isinstance(data, str) else data.decode("utf-8", errors="replace")


def _parse_fasta_simple(data: bytes | str) -> dict[str, Any]:
    text = _decode(data)
    records: list[dict[str, Any]] = []
    cur_id = ""
    cur_desc = ""
    chunks: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(">"):
            if cur_id:
                seq = "".join(chunks).upper()
                records.append({"id": cur_id, "description": cur_desc, "length": len(seq), "sequence": seq})
            header = line[1:].strip()
            parts = header.split(None, 1)
            cur_id = parts[0] if parts else f"seq_{len(records)+1}"
            cur_desc = parts[1] if len(parts) > 1 else ""
            chunks = []
        else:
            chunks.append(line)
    if cur_id:
        seq = "".join(chunks).upper()
        records.append({"id": cur_id, "description": cur_desc, "length": len(seq), "sequence": seq})
    if not records:
        raise ValueError("No valid FASTA records found.")
    return {"format": "fasta", "provenance_tag": "computed", "record_count": len(records), "records": records}


def _parse_json_simple(data: bytes | str) -> dict[str, Any]:
    parsed = json.loads(_decode(data))
    return {"format": "json", "provenance_tag": "computed", "data": parsed}


def _ext(filename: str) -> str:
    return (filename or "").lower().strip()


def _head_text(head: bytes) -> str:
    return head[:2048].decode("utf-8", errors="ignore").lstrip()


def register_builtin_plugins() -> None:
    """Idempotently register all built-in format plugins with the default registry."""
    global _REGISTERED
    if _REGISTERED:
        return
    reg = get_default_registry()

    builtins = [
        FormatPlugin(
            name="fastq",
            display_name="FASTQ Reads + QC",
            extensions=(".fastq", ".fq"),
            description="FASTQ sequence/quality parser with FastQC-style Phred+33/+64 Read QC.",
            priority=10,
            detect=lambda fn, hb: _ext(fn).endswith((".fastq", ".fq")) or (
                _head_text(hb).startswith("@") and "\n+" in _head_text(hb)
            ),
            parse=lambda data, **kw: compute_fastq_qc(_decode(data), **kw),
        ),
        FormatPlugin(
            name="genbank",
            display_name="GenBank Flat File",
            extensions=(".gb", ".gbk", ".genbank"),
            description="GenBank sequence & feature table parser (locus, accession, organism, CDS/exon/gene).",
            priority=20,
            detect=lambda fn, hb: _ext(fn).endswith((".gb", ".gbk", ".genbank")) or _head_text(hb).startswith("LOCUS "),
            parse=lambda data, **kw: parse_genbank(_decode(data)),
        ),
        FormatPlugin(
            name="embl",
            display_name="EMBL Flat File",
            extensions=(".embl", ".emb"),
            description="EMBL-ENA sequence & feature table parser.",
            priority=25,
            detect=lambda fn, hb: _ext(fn).endswith((".embl", ".emb")) or (
                _head_text(hb).startswith("ID   ") and ("\nAC   " in _head_text(hb) or "\nSQ   " in _head_text(hb))
            ),
            parse=lambda data, **kw: parse_embl(_decode(data)),
        ),
        FormatPlugin(
            name="vcf",
            display_name="VCF Variant Call Format",
            extensions=(".vcf",),
            description="VCF v4.x variant parser with SNP/Indel classification and Mutation Lab handoff.",
            priority=30,
            detect=lambda fn, hb: _ext(fn).endswith(".vcf") or _head_text(hb).startswith("##fileformat=VCF") or _head_text(hb).startswith("#CHROM"),
            parse=lambda data, **kw: parse_vcf(_decode(data)),
        ),
        FormatPlugin(
            name="gff",
            display_name="GFF / GFF3 / GTF Annotations",
            extensions=(".gff", ".gff3", ".gtf"),
            description="1-based inclusive genomic feature parser supporting GFF/GFF3/GTF attributes.",
            priority=35,
            detect=lambda fn, hb: _ext(fn).endswith((".gff", ".gff3", ".gtf")) or _head_text(hb).startswith("##gff-version"),
            parse=lambda data, **kw: parse_gff(_decode(data)),
        ),
        FormatPlugin(
            name="bed",
            display_name="BED Intervals",
            extensions=(".bed",),
            description="0-based half-open BED3–BED12 parser normalized to 1-based inclusive coordinates.",
            priority=40,
            detect=lambda fn, hb: _ext(fn).endswith(".bed"),
            parse=lambda data, **kw: parse_bed(_decode(data)),
        ),
        FormatPlugin(
            name="sam",
            display_name="SAM Alignment Summary",
            extensions=(".sam",),
            description="Plain-text SAM summary (flags, MAPQ, CIGAR). Binary BAM/CRAM require external pysam/htslib.",
            priority=45,
            requires_external=("pysam (only for binary BAM/CRAM)",),
            detect=lambda fn, hb: _ext(fn).endswith(".sam") or _head_text(hb).startswith(("@HD\t", "@SQ\t")),
            parse=lambda data, **kw: parse_sam(_decode(data)),
        ),
        FormatPlugin(
            name="xml",
            display_name="XML (XXE-Guarded)",
            extensions=(".xml",),
            description="Safe stdlib XML parser rejecting <!DOCTYPE and <!ENTITY declarations.",
            priority=50,
            detect=lambda fn, hb: _ext(fn).endswith(".xml") or _head_text(hb).startswith(("<?xml", "<")),
            parse=lambda data, **kw: parse_xml_safe(_decode(data)),
        ),
        FormatPlugin(
            name="json",
            display_name="JSON Structured Data",
            extensions=(".json",),
            description="Strict JSON loader.",
            priority=55,
            detect=lambda fn, hb: _ext(fn).endswith(".json") or _head_text(hb).startswith(("{", "[")),
            parse=lambda data, **kw: _parse_json_simple(data),
        ),
        FormatPlugin(
            name="fasta",
            display_name="FASTA Sequences",
            extensions=(".fa", ".fasta", ".fna", ".faa", ".ffn"),
            description="Multi-record FASTA nucleotide/protein sequence parser.",
            priority=60,
            detect=lambda fn, hb: _ext(fn).endswith((".fa", ".fasta", ".fna", ".faa", ".ffn")) or _head_text(hb).startswith(">"),
            parse=lambda data, **kw: _parse_fasta_simple(data),
        ),
        FormatPlugin(
            name="yaml",
            display_name="YAML (Safe Subset)",
            extensions=(".yaml", ".yml"),
            description="Uses PyYAML if installed; otherwise SŪTRA safe nested subset parser.",
            priority=70,
            detect=lambda fn, hb: _ext(fn).endswith((".yaml", ".yml")),
            parse=lambda data, **kw: parse_yaml_safe(_decode(data)),
        ),
    ]
    for p in builtins:
        reg.register_format(p, replace=False)
    _REGISTERED = True


def parse_auto(
    data: bytes | str,
    filename: str = "",
    *,
    format_hint: str | None = None,
) -> dict[str, Any]:
    """Transparently unwrap .gz / .tar.gz safely, detect format via PluginRegistry, and parse."""
    register_builtin_plugins()
    reg = get_default_registry()

    raw_bytes = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    fn_low = _ext(filename)

    if fn_low.endswith((".tar.gz", ".tgz")):
        extracted = extract_tar_gz_safe(raw_bytes)
        entries = []
        for inner_name, inner_bytes in sorted(extracted.items()):
            plugin, _ = reg.detect_format(inner_name, inner_bytes[:4096])
            entries.append({
                "path": inner_name,
                "size_bytes": len(inner_bytes),
                "detected_format": plugin.name if plugin else "unknown",
            })
        return {
            "format": "tar_gz",
            "archive_entry_count": len(entries),
            "entries": entries,
            "provenance_tag": "computed",
            "note": "Archive validated safely (Tar-Slip, symlink, device, and size-bomb guards passed).",
        }

    if fn_low.endswith(".gz") or raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = decompress_gzip_safe(raw_bytes)
        if fn_low.endswith(".gz"):
            filename = filename[:-3]

    if format_hint:
        plugin = reg.get_format(format_hint)
        if not plugin:
            raise ValueError(f"Unknown format hint: '{format_hint}'.")
        result = plugin.parse(raw_bytes)
        result["plugin"] = plugin.name
        return result

    plugin, detect_errors = reg.detect_format(filename, raw_bytes[:4096])
    if not plugin:
        raise ValueError(
            "Unable to auto-detect format. Supported: FASTQ, FASTA, GenBank, EMBL, GFF/GFF3/GTF, BED, VCF, SAM, XML, YAML, JSON, .gz, .tar.gz."
        )
    result = plugin.parse(raw_bytes)
    result["plugin"] = plugin.name
    if detect_errors:
        result["detector_warnings"] = detect_errors
    return result
