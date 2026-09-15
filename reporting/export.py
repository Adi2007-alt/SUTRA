"""SUTRA result export and serialization module.

Provides pure serialization functions to export already-computed SŪTRA
results (Sequence Analysis, Batch Summary, Sequence Comparison) into standard
machine-readable (JSON, CSV) and human-readable (TXT) representations with
explicit reproducibility metadata, assumptions, and scientific limitations.

CRITICAL ARCHITECTURAL PRINCIPLE:
This module contains representation/serialization logic only. It NEVER
recalculates biological analysis, reparses FASTA files, or duplicates engine logic.
"""

import base64
import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Optional, Union

from core.version import SUTRA_VERSION
from reporting.report import ANALYSIS_ASSUMPTIONS

EXPORT_FORMAT_VERSION = "1.0"

ANALYSIS_LIMITATIONS = (
    "This report reflects a basic DNA analysis toolkit. It does not "
    "perform: multiple genetic code support, true sequence alignment, "
    "protein structure prediction, or database cross-referencing. "
    "Results depend entirely on the parameters stated above."
)

COMPARISON_DISCLAIMER = (
    "Basic positional comparison only. This is not a sequence alignment "
    "or homology search and does not infer evolutionary similarity."
)

COMPARISON_LIMITATIONS = (
    "Positional comparison only. Bases are compared at the same positions across "
    "the overlapping region. This is a basic positional comparison, not a sequence "
    "alignment (such as BLAST or Needleman-Wunsch) and does not infer homology or "
    "evolutionary similarity."
)


def sanitize_filename(name: Optional[str], default: str = "export", extension: str = "") -> str:
    """Produce a safe, conservative ASCII filename from an untrusted identifier.

    Protects against:
      - Path traversal ('..', directory separators '/', '\\')
      - Null bytes and control characters (e.g. \\x00, \\r, \\n)
      - HTTP response header injection (CRLF)
      - Shell or filesystem special characters

    Args:
        name: Untrusted string (e.g. sequence ID or title).
        default: Fallback base name if sanitized name is empty.
        extension: Optional extension to ensure (e.g. '.json', '.txt', '.csv').

    Returns:
        A safe filename containing only alphanumeric characters, underscores,
        hyphens, and periods.
    """
    if not name or not isinstance(name, str):
        base = default
    else:
        # Replace control characters and null bytes with underscore
        cleaned = "".join(c if (ord(c) >= 32 and ord(c) != 127) else "_" for c in name)
        # Replace directory separators and common traversal patterns
        cleaned = cleaned.replace("/", "_").replace("\\", "_")
        # Replace any sequence of two or more dots with underscore
        cleaned = re.sub(r"\.\.+", "_", cleaned)
        # Replace any non-alphanumeric (except . - _) with underscore
        cleaned = re.sub(r"[^a-zA-Z0-9_.-]", "_", cleaned)
        # Prevent hidden files or path traversal by stripping leading/trailing dots/underscores
        cleaned = cleaned.strip("._")
        # Collapse multiple underscores
        cleaned = re.sub(r"_+", "_", cleaned)
        # Check if empty after cleaning
        base = cleaned if cleaned else default

    # Limit base length to 100 characters to prevent filesystem overflow
    base = base[:100].rstrip("._")
    if not base:
        base = default

    if extension:
        if not extension.startswith("."):
            extension = f".{extension}"
        # If base doesn't already end with extension (case-insensitive), append it
        if not base.lower().endswith(extension.lower()):
            base = f"{base}{extension}"

    return base


def export_sequence_detail_json(detail: dict[str, Any]) -> dict[str, Any]:
    """Serialize an existing sequence analysis detail result into a structured JSON export.

    Wraps the detail in a standard SŪTRA reproducibility metadata envelope.
    """
    if not isinstance(detail, dict) or not detail:
        raise ValueError("Invalid detail data: expected non-empty dictionary.")

    return {
        "sutra_version": SUTRA_VERSION,
        "export_format_version": EXPORT_FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "analysis_type": "sequence_analysis_detail",
        "method": "SUTRA DNA sequence analysis pipeline (composition, six-frame ORF scan, standard translation, codon usage)",
        "assumptions": list(ANALYSIS_ASSUMPTIONS),
        "limitations": ANALYSIS_LIMITATIONS,
        "data": detail,
    }


def export_sequence_detail_text(detail: dict[str, Any]) -> str:
    """Format an existing sequence analysis detail result into a human-readable text report.

    Reuses standard SŪTRA report conventions without recalculating any values.
    """
    if not isinstance(detail, dict) or not detail:
        raise ValueError("Invalid detail data: expected non-empty dictionary.")

    timestamp = datetime.now(timezone.utc).isoformat()
    seq_id = detail.get("sequence_id", "UNKNOWN")
    desc = detail.get("description", "")
    length = detail.get("length", 0)
    gc = detail.get("gc_percent", 0.0)
    at = detail.get("at_percent", 0.0)
    base_counts = detail.get("base_counts", {})
    ambig = detail.get("ambiguous_base_count", 0)
    tm = detail.get("melting_temp_estimate", "N/A")
    revcomp = detail.get("reverse_complement", "")
    orfs = detail.get("orfs", [])
    orf_count = detail.get("orf_count", len(orfs))
    codon_usage = detail.get("codon_usage", [])

    lines: list[str] = []
    lines.append("=" * 70)
    lines.append("SUTRA DNA SEQUENCE ANALYSIS REPORT")
    lines.append("=" * 70)
    lines.append("")
    lines.append(f"Generated: {timestamp}")
    lines.append(f"SUTRA version: {SUTRA_VERSION}")
    lines.append("Export format version: 1.0")
    lines.append("Analysis type: sequence_analysis_detail")
    lines.append("Method: SUTRA DNA sequence analysis pipeline (composition, six-frame ORF scan, standard translation, codon usage)")
    lines.append("")

    warnings = detail.get("warnings") or detail.get("validation_warnings")
    if warnings:
        lines.append("-- WARNINGS --")
        if isinstance(warnings, list):
            for w in warnings:
                lines.append(f"  Warning: {w}")
        else:
            lines.append(f"  Warning: {warnings}")
        lines.append("")

    lines.append("-- INPUT --")
    lines.append(f"Sequence ID: {seq_id}")
    if desc:
        lines.append(f"Description: {desc}")
    lines.append(f"Length: {length} bp")
    lines.append("")

    lines.append("-- COMPOSITION & STATISTICS (Source: computed by SUTRA) --")
    if base_counts:
        lines.append(f"Base counts: {base_counts}")
    lines.append(f"GC content: {gc:.4f}%")
    lines.append(f"AT content: {at:.4f}%")
    lines.append(f"Ambiguous bases: {ambig}")
    lines.append(f"Melting temperature estimate (Wallace rule): {tm}")
    lines.append("")

    lines.append(f"-- ORFs (Source: computed by SUTRA) --")
    lines.append(f"Total ORFs found (6-frame scan): {orf_count}")
    if orfs:
        best_orf = orfs[0]
        strand_sign = "+" if best_orf.get("strand") == "+" or best_orf.get("frame", 0) > 0 else "-"
        frame_val = best_orf.get("frame", 0)
        frame_str = f"{frame_val:+d}" if isinstance(frame_val, int) and frame_val != 0 else str(frame_val)
        lines.append(
            f"Longest ORF: frame {frame_str}, "
            f"position {best_orf.get('start')}-{best_orf.get('end')}, "
            f"length {best_orf.get('length')} nt"
        )
        protein = best_orf.get("translation", "")
        if protein:
            lines.append(f"Longest ORF translation ({len(protein)} aa): {protein}")
        lines.append("")
        lines.append("Top ORFs by length:")
        for orf in orfs[:5]:
            f_val = orf.get("frame", 0)
            f_str = f"{f_val:+d}" if isinstance(f_val, int) and f_val != 0 else str(f_val)
            lines.append(
                f"  frame {f_str}, {orf.get('start')}-{orf.get('end')}, "
                f"length {orf.get('length')} nt"
            )
    else:
        lines.append("No ORFs found matching threshold.")
    lines.append("")

    if codon_usage:
        lines.append("-- CODON USAGE (Source: computed by SUTRA; from longest ORF) --")
        for record in codon_usage[:10]:
            lines.append(
                f"  {record.get('codon')} ({record.get('amino_acid')}): "
                f"{record.get('count')} ({record.get('percent', 0.0):.2f}%)"
            )
        lines.append("")

    if revcomp:
        lines.append("-- REVERSE COMPLEMENT (5' -> 3') --")
        preview = revcomp[:60] + ("..." if len(revcomp) > 60 else "")
        lines.append(f"Preview: {preview}")
        lines.append("")

    lines.append("-- DOCUMENTED ASSUMPTIONS & PARAMETERS --")
    for assumption in ANALYSIS_ASSUMPTIONS:
        lines.append(f"  - {assumption}")
    lines.append("")

    lines.append("-- LIMITATIONS --")
    lines.append(f"  {ANALYSIS_LIMITATIONS}")
    lines.append("")
    lines.append("=" * 70)

    return "\n".join(lines)


def export_batch_summary_csv(batch_results: Any) -> str:
    """Format a batch analysis summary table into standard CSV format.

    Supports either a list of sequence summary dictionaries or a dictionary
    wrapper containing a 'results' list.

    Preserves columns:
      sequence_id, length, gc_percent, at_percent, ambiguous_bases, orf_count, longest_orf_length
    """
    if isinstance(batch_results, dict) and "results" in batch_results:
        batch_results = batch_results["results"]

    if not isinstance(batch_results, list):
        raise ValueError("Invalid batch results: expected list of dictionaries or object with 'results'.")

    headers = [
        "sequence_id",
        "length",
        "gc_percent",
        "at_percent",
        "ambiguous_bases",
        "orf_count",
        "longest_orf_length",
    ]

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=headers, lineterminator="\n")
    writer.writeheader()

    for row in batch_results:
        writer.writerow({
            "sequence_id": row.get("sequence_id", ""),
            "length": row.get("length", 0),
            "gc_percent": row.get("gc_percent", 0.0),
            "at_percent": row.get("at_percent", 0.0),
            "ambiguous_bases": row.get("ambiguous_bases", 0),
            "orf_count": row.get("orf_count", 0),
            "longest_orf_length": row.get("longest_orf_length", 0),
        })

    return output.getvalue()


def export_comparison_json(compare_data: dict[str, Any]) -> dict[str, Any]:
    """Serialize an existing sequence comparison result into a structured JSON export.

    Preserves all computed comparison metrics and includes explicit scientific
    method and limitation statements.
    """
    if not isinstance(compare_data, dict) or not compare_data:
        raise ValueError("Invalid comparison data: expected non-empty dictionary.")

    data: dict[str, Any] = {
        "sequence_a_id": compare_data.get("sequence_a_id"),
        "sequence_b_id": compare_data.get("sequence_b_id"),
        "length_a": compare_data.get("length_a"),
        "length_b": compare_data.get("length_b"),
        "compared_length": compare_data.get("compared_length"),
        "matches": compare_data.get("matches"),
        "mismatches": compare_data.get("mismatches"),
        "percent_identity": compare_data.get("percent_identity"),
        "positional_detail_included": compare_data.get("positional_detail_included", False),
    }

    if "positional_matches" in compare_data:
        data["positional_matches"] = compare_data["positional_matches"]

    if "warnings" in compare_data:
        data["warnings"] = compare_data["warnings"]

    return {
        "sutra_version": SUTRA_VERSION,
        "export_format_version": EXPORT_FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "analysis_type": "sequence_comparison",
        "method": "basic positional comparison",
        "scientific_disclaimer": COMPARISON_DISCLAIMER,
        "limitations": COMPARISON_LIMITATIONS,
        "data": data,
    }


def export_comparison_text(compare_data: dict[str, Any]) -> str:
    """Format an existing sequence comparison result into a human-readable text report.

    Includes explicit statements of method, metrics, overhang notices for
    unequal-length sequences, and mandatory disclaimers.
    """
    if not isinstance(compare_data, dict) or not compare_data:
        raise ValueError("Invalid comparison data: expected non-empty dictionary.")

    timestamp = datetime.now(timezone.utc).isoformat()
    seq_a = compare_data.get("sequence_a_id", "A")
    seq_b = compare_data.get("sequence_b_id", "B")
    len_a = compare_data.get("length_a", 0)
    len_b = compare_data.get("length_b", 0)
    compared_len = compare_data.get("compared_length", 0)
    matches = compare_data.get("matches", 0)
    mismatches = compare_data.get("mismatches", 0)
    pct = compare_data.get("percent_identity", 0.0)
    pos_included = compare_data.get("positional_detail_included", False)

    lines: list[str] = []
    lines.append("=" * 70)
    lines.append("SUTRA SEQUENCE COMPARISON REPORT")
    lines.append("=" * 70)
    lines.append("")
    lines.append(f"Generated: {timestamp}")
    lines.append(f"SUTRA version: {SUTRA_VERSION}")
    lines.append("Export format version: 1.0")
    lines.append("Analysis type: sequence_comparison")
    lines.append("Method: basic positional comparison")
    lines.append("")

    warnings = compare_data.get("warnings")
    if warnings:
        lines.append("-- WARNINGS --")
        if isinstance(warnings, list):
            for w in warnings:
                lines.append(f"  Warning: {w}")
        else:
            lines.append(f"  Warning: {warnings}")
        lines.append("")

    lines.append("-- COMPARISON METRICS --")
    lines.append(f"Sequence A: {seq_a} ({len_a} nt)")
    lines.append(f"Sequence B: {seq_b} ({len_b} nt)")
    lines.append(f"Compared Region: positions 1 to {compared_len} ({compared_len} nt)")
    lines.append(f"Matches: {matches}")
    lines.append(f"Mismatches: {mismatches}")
    lines.append(f"Positional Identity: {pct:.4f}%")
    lines.append(f"Positional Detail Included: {'Yes' if pos_included else 'No'}")
    lines.append("")

    if len_a != len_b:
        diff = abs(len_a - len_b)
        longer = seq_a if len_a > len_b else seq_b
        lines.append("-- UNEQUAL LENGTH NOTICE --")
        lines.append(
            f"Sequences differ in length ({len_a} nt vs {len_b} nt). "
            f"Only the overlapping region (first {compared_len} nt) was compared."
        )
        lines.append(f"Uncompared overhang: {diff} nt in {longer}.")
        lines.append("")

    lines.append("-- SCIENTIFIC DISCLAIMER & LIMITATIONS --")
    lines.append(f"  {COMPARISON_DISCLAIMER}")
    lines.append(f"  {COMPARISON_LIMITATIONS}")
    lines.append(
        "  Does not perform sequence alignment (such as BLAST, Needleman-Wunsch, "
        "or Smith-Waterman) and does not account for insertions, deletions, or gaps."
    )
    lines.append("")
    lines.append("=" * 70)

    return "\n".join(lines)


def generate_export_manifest(
    files_info: list[dict[str, Any]],
    analysis_type: str = "sutra_complete_bundle",
) -> dict[str, Any]:
    """Generate a reproducibility and provenance manifest for an export bundle."""
    return {
        "sutra_version": SUTRA_VERSION,
        "export_format_version": EXPORT_FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bundle_type": analysis_type,
        "files": files_info,
        "assumptions": list(ANALYSIS_ASSUMPTIONS),
        "limitations": ANALYSIS_LIMITATIONS,
    }


def export_analysis_zip(
    detail: Optional[dict[str, Any]] = None,
    batch_results: Optional[Any] = None,
    comparison: Optional[dict[str, Any]] = None,
    client_images: Optional[dict[str, str]] = None,
    extra_files: Optional[dict[str, Union[str, bytes]]] = None,
) -> bytes:
    """Package analysis detail, batch summary, comparison, and charts into a reproducible ZIP bundle.

    Pure representation and serialization module. NEVER recalculates biological analysis.
    Uses Python standard library zipfile.
    """
    if not detail and not batch_results and not comparison and not extra_files:
        raise ValueError("Cannot create empty export bundle: supply detail, batch_results, comparison, or extra_files.")

    zip_buffer = io.BytesIO()
    files_record: list[dict[str, Any]] = []

    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        def _add_file(arcname: str, content: Union[str, bytes], description: str) -> None:
            raw = content.encode("utf-8") if isinstance(content, str) else content
            zf.writestr(arcname, raw)
            sha256 = hashlib.sha256(raw).hexdigest()
            files_record.append({
                "filename": arcname,
                "description": description,
                "size_bytes": len(raw),
                "sha256": sha256,
            })

        if detail:
            seq_id = sanitize_filename(detail.get("sequence_id", "sequence"))
            json_data = export_sequence_detail_json(detail)
            _add_file(f"analysis_{seq_id}.json", json.dumps(json_data, indent=2), "Structured JSON sequence analysis result")
            txt_data = export_sequence_detail_text(detail)
            _add_file(f"report_{seq_id}.txt", txt_data, "Human-readable sequence analysis report")

        if batch_results:
            csv_data = export_batch_summary_csv(batch_results)
            _add_file("batch_summary.csv", csv_data, "Tabular CSV batch analysis summary")

        if comparison:
            seq_a = sanitize_filename(comparison.get("sequence_a_id", "A"))
            seq_b = sanitize_filename(comparison.get("sequence_b_id", "B"))
            comp_json = export_comparison_json(comparison)
            _add_file(f"comparison_{seq_a}_vs_{seq_b}.json", json.dumps(comp_json, indent=2), "Structured JSON comparison result")
            comp_txt = export_comparison_text(comparison)
            _add_file(f"comparison_{seq_a}_vs_{seq_b}.txt", comp_txt, "Human-readable comparison report")

        if client_images:
            for name, img_val in client_images.items():
                safe_name = sanitize_filename(name, default="chart", extension=".png")
                try:
                    if isinstance(img_val, str) and "," in img_val and "base64" in img_val:
                        # Data URI format: data:image/png;base64,...
                        b64_part = img_val.split(",", 1)[1]
                        raw_bytes = base64.b64decode(b64_part)
                    elif isinstance(img_val, str):
                        raw_bytes = base64.b64decode(img_val)
                    elif isinstance(img_val, bytes):
                        raw_bytes = img_val
                    else:
                        continue
                    _add_file(f"charts/{safe_name}", raw_bytes, f"Generated visualization chart ({safe_name})")
                except Exception:
                    # Ignore invalid image payloads without failing the rest of the export
                    pass

        if extra_files:
            for fname, fcontent in extra_files.items():
                safe_fname = sanitize_filename(fname, default="file")
                _add_file(safe_fname, fcontent, f"Supplementary file ({safe_fname})")

        # Finally, generate and write MANIFEST.json
        manifest = generate_export_manifest(files_record)
        manifest_raw = json.dumps(manifest, indent=2).encode("utf-8")
        zf.writestr("MANIFEST.json", manifest_raw)

    return zip_buffer.getvalue()

