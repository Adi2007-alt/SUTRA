"""Universal Report Center supporting TXT, MD, HTML, JSON, CSV, TSV, PDF, R script, and .sutra.zip.

Pure Python, zero FastAPI/Starlette/Uvicorn imports.
Uses matplotlib.backends.backend_pdf.PdfPages for multi-page vector PDF output.
Guards against HTML XSS (html.escape), CSV formula injection, Zip-Slip, and zip bombs.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import platform
import shutil
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.version import SUTRA_VERSION

SUPPORTED_FORMATS = (
    "txt",
    "md",
    "html",
    "json",
    "csv",
    "tsv",
    "pdf",
    "r_script",
    "sutra_zip",
    "fasta",
    "genbank",
    "gff3",
    "xml",
    "svg",
    "tar_gz",
    "xlsx",
)
MAX_IMPORT_ZIP_BYTES = 50 * 1024 * 1024
MAX_IMPORT_ENTRIES = 200


class OptionalDependencyError(RuntimeError):
    """Raised when an optional export format requires an uninstalled package."""


def _csv_safe(val: Any) -> str:
    """Neutralize spreadsheet formula injection by prefixing risky leading chars."""
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _flatten_metrics(bundle: dict) -> list[tuple[str, str, str]]:
    """Extract (section, metric, value) summary rows cleanly from any SŪTRA bundle."""
    rows: list[tuple[str, str, str]] = []
    for key, val in sorted(bundle.items()):
        if key in ("provenance", "disclaimer", "assumptions"):
            continue
        if isinstance(val, dict):
            for k2, v2 in sorted(val.items()):
                if isinstance(v2, (str, int, float, bool)) or v2 is None:
                    rows.append((str(key), str(k2), "" if v2 is None else str(v2)))
                elif isinstance(v2, dict):
                    rows.append((str(key), str(k2), f"{len(v2)} fields"))
                elif isinstance(v2, list):
                    rows.append((str(key), str(k2), f"{len(v2)} items"))
        elif isinstance(val, list):
            rows.append(("summary", str(key), f"{len(val)} items"))
        else:
            rows.append(("summary", str(key), "" if val is None else str(val)))
    return rows


def _extract_numeric_chart_data(bundle: dict) -> tuple[str, list[str], list[float]]:
    """Find best available numeric series (base counts or conservation) for embedded charts."""
    # Check nested base counts
    for candidate in (bundle, bundle.get("dna_stats", {}), bundle.get("outputs", {}).get("dna_stats", {})):
        if isinstance(candidate, dict) and isinstance(candidate.get("base_counts"), dict):
            bc = candidate["base_counts"]
            labels = [k for k in ("A", "T", "G", "C", "U", "N") if k in bc and isinstance(bc[k], (int, float))]
            if labels:
                return "Nucleotide Base Composition", labels, [float(bc[k]) for k in labels]
    # Check MSA conservation
    msa = bundle.get("msa_conservation") or bundle.get("msa") or {}
    if isinstance(msa, dict) and isinstance(msa.get("conservation_scores"), list) and msa["conservation_scores"]:
        scores = msa["conservation_scores"][:40]
        return "Conservation Score (First 40 Cols)", [str(i + 1) for i in range(len(scores))], [float(s) for s in scores]
    return "Section Field Counts", ["Metadata"], [float(max(1, len(bundle)))]


def _build_metadata(bundle: dict, title: str) -> dict:
    raw = json.dumps(bundle, sort_keys=True, default=str).encode("utf-8")
    return {
        "schema_version": "1.0",
        "title": title,
        "sutra_version": SUTRA_VERSION,
        "python_version": platform.python_version(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "bundle_sha256": _sha256_bytes(raw),
        "rscript_available": shutil.which("Rscript") is not None,
        "method_note": (
            "Generated deterministically from supplied SŪTRA computational/educational outputs. "
            "Not a clinical diagnostic report or proof of disease causation."
        ),
    }


def _render_txt(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> bytes:
    lines = [
        "=" * 72,
        f"SŪTRA REPORT: {meta['title']}",
        "=" * 72,
        f"SŪTRA Version : {meta['sutra_version']}",
        f"Python Version: {meta['python_version']}",
        f"Generated UTC : {meta['generated_utc']}",
        f"Bundle SHA-256: {meta['bundle_sha256']}",
        "-" * 72,
        "SUMMARY METRICS",
        "-" * 72,
    ]
    for sec, k, v in rows:
        lines.append(f"[{sec}] {k}: {v[:180]}")
    lines.extend([
        "-" * 72,
        "METHOD & LIMITATIONS",
        meta["method_note"],
        "=" * 72,
    ])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_md(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> bytes:
    lines = [
        f"# {meta['title']}",
        "",
        f"- **SŪTRA Version:** `{meta['sutra_version']}`",
        f"- **Python Version:** `{meta['python_version']}`",
        f"- **Generated (UTC):** `{meta['generated_utc']}`",
        f"- **Bundle SHA-256:** `{meta['bundle_sha256']}`",
        "",
        "## Summary Metrics",
        "",
        "| Section | Metric | Value |",
        "| --- | --- | --- |",
    ]
    for sec, k, v in rows:
        sv = v.replace("|", "\\|").replace("\n", " ")[:180]
        lines.append(f"| `{sec}` | `{k}` | {sv} |")
    lines.extend([
        "",
        "## How Was This Calculated?",
        "",
        meta["method_note"],
        "",
    ])
    return "\n".join(lines).encode("utf-8")


def _inline_svg_bar_chart(title: str, labels: list[str], values: list[float]) -> str:
    w, h = 560, 170
    max_v = max(values) if values else 1.0
    if max_v <= 0:
        max_v = 1.0
    bar_w = max(8, int((w - 80) / max(1, len(labels))) - 6)
    bars = []
    for i, (lbl, val) in enumerate(zip(labels, values)):
        bh = int((val / max_v) * 105)
        x = 45 + i * (bar_w + 6)
        y = 135 - bh
        bars.append(
            f'<rect x="{x}" y="{y}" width="{bar_w}" height="{bh}" rx="3" fill="#2563eb"/>'
            f'<text x="{x + bar_w / 2:.1f}" y="152" font-size="10" text-anchor="middle" fill="#334155">{html.escape(str(lbl)[:6])}</text>'
            f'<text x="{x + bar_w / 2:.1f}" y="{max(16, y - 4)}" font-size="9" text-anchor="middle" fill="#0f172a">{html.escape(f"{val:.0f}" if val == int(val) else f"{val:.2f}")}</text>'
        )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;">'
        f'<text x="16" y="20" font-size="12" font-weight="700" fill="#0f172a">{html.escape(title)}</text>'
        + "".join(bars)
        + "</svg>"
    )


def _render_html(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> bytes:
    chart_title, labels, values = _extract_numeric_chart_data(bundle)
    svg = _inline_svg_bar_chart(chart_title, labels, values)
    tr_html = "\n".join(
        f"<tr><td>{html.escape(s)}</td><td><code>{html.escape(k)}</code></td><td>{html.escape(v[:240])}</td></tr>"
        for s, k, v in rows
    )
    raw_pretty = html.escape(json.dumps(bundle, indent=2, default=str)[:40000])
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(meta['title'])}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #0f172a; margin: 24px auto; max-width: 960px; padding: 0 16px; line-height: 1.5; }}
  h1 {{ margin: 0 0 6px; font-size: 24px; }}
  .meta {{ font-size: 12px; color: #475569; margin-bottom: 16px; background: #f1f5f9; padding: 10px 12px; border-radius: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 12px 0; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #e2e8f0; }}
  pre {{ background: #f8fafc; border: 1px solid #cbd5e1; padding: 10px; border-radius: 6px; overflow-x: auto; font-size: 11px; }}
  @media print {{ details {{ display: block; }} body {{ margin: 0; max-width: none; }} }}
</style>
</head>
<body>
  <h1>{html.escape(meta['title'])}</h1>
  <div class="meta">
    <strong>SŪTRA:</strong> {html.escape(meta['sutra_version'])} &middot;
    <strong>Python:</strong> {html.escape(meta['python_version'])} &middot;
    <strong>UTC:</strong> {html.escape(meta['generated_utc'])} &middot;
    <strong>SHA-256:</strong> <code>{html.escape(meta['bundle_sha256'][:20])}…</code>
  </div>
  <h2>Visual Summary</h2>
  {svg}
  <h2>Summary Metrics</h2>
  <table><thead><tr><th>Section</th><th>Metric</th><th>Value</th></tr></thead><tbody>{tr_html}</tbody></table>
  <details open><summary><strong>Method Transparency &amp; Honest Limitations</strong></summary><p>{html.escape(meta['method_note'])}</p></details>
  <details><summary><strong>Raw JSON Payload (escaped preview)</strong></summary><pre>{raw_pretty}</pre></details>
</body>
</html>
"""
    return doc.encode("utf-8")


def _render_delimited(rows: list[tuple[str, str, str]], delimiter: str = ",") -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter)
    writer.writerow(["section", "metric", "value"])
    for sec, k, v in rows:
        writer.writerow([_csv_safe(sec), _csv_safe(k), _csv_safe(v)])
    return buf.getvalue().encode("utf-8")


def _render_chart_png(bundle: dict) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    chart_title, labels, values = _extract_numeric_chart_data(bundle)
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    ax.bar(labels, values, color="#2563eb")
    ax.set_title(chart_title, fontsize=11, fontweight="bold")
    ax.set_ylabel("Value")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=140)
    plt.close(fig)
    return buf.getvalue()


def _render_pdf(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    buf = io.BytesIO()
    chart_title, labels, values = _extract_numeric_chart_data(bundle)

    with PdfPages(buf) as pdf:
        # Page 1: Title, Metadata & Summary Table
        fig = plt.figure(figsize=(8.27, 11.69))
        fig.text(0.08, 0.93, meta["title"], fontsize=16, fontweight="bold", color="#0f172a")
        fig.text(
            0.08,
            0.885,
            f"SŪTRA v{meta['sutra_version']}  |  Python {meta['python_version']}  |  UTC: {meta['generated_utc']}\n"
            f"Bundle SHA-256: {meta['bundle_sha256']}",
            fontsize=8.5,
            color="#475569",
        )
        y = 0.83
        fig.text(0.08, y, "Summary Metrics", fontsize=11, fontweight="bold")
        y -= 0.025
        for sec, k, v in rows[:38]:
            line = f"[{sec}] {k}: {v[:85]}"
            fig.text(0.09, y, line, fontsize=7.8, family="monospace", color="#1e293b")
            y -= 0.019
            if y < 0.08:
                break
        fig.text(0.08, 0.04, meta["method_note"], fontsize=7.5, color="#64748b", wrap=True)
        pdf.savefig(fig)
        plt.close(fig)

        # Page 2: Visual Chart & Provenance
        fig2, ax = plt.subplots(figsize=(8.27, 5.5))
        ax.bar(labels, values, color="#1d4ed8")
        ax.set_title(chart_title, fontsize=12, fontweight="bold")
        ax.set_ylabel("Value")
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig2.text(
            0.08,
            0.03,
            "Provenance: Deterministic plot generated by matplotlib PdfPages inside SŪTRA reporting.center.",
            fontsize=8,
            color="#475569",
        )
        fig2.tight_layout(rect=(0, 0.06, 1, 1))
        pdf.savefig(fig2)
        plt.close(fig2)

    return buf.getvalue()


def _render_r_script(meta: dict) -> bytes:
    avail_note = "detected" if meta["rscript_available"] else "NOT installed in this environment"
    script = f"""# SŪTRA External R Visualization Template (ggplot2 / dplyr)
# Report Title: {meta['title']}
# SŪTRA Version: {meta['sutra_version']} | Generated UTC: {meta['generated_utc']}
# Note: This is an external template script. Rscript status on host: {avail_note}.
# SŪTRA does NOT claim this script was executed inside Python.

library(readr)
library(dplyr)
library(ggplot2)

tables <- read_csv("tables.csv", show_col_types = FALSE)

summary_tbl <- tables %>%
  group_by(section) %>%
  summarise(metric_count = n(), .groups = "drop")

print(summary_tbl)

p <- ggplot(summary_tbl, aes(x = reorder(section, metric_count), y = metric_count)) +
  geom_col(fill = "#2563eb") +
  coord_flip() +
  labs(
    title = "{meta['title'].replace('"', "'")}",
    subtitle = "Metrics per section exported from SŪTRA",
    x = "Section",
    y = "Metric Count"
  ) +
  theme_minimal()

ggsave("sutra_r_summary.png", plot = p, width = 7, height = 4.5, dpi = 150)
"""
    return script.encode("utf-8")


def _extract_primary_sequence(bundle: dict) -> tuple[str, str]:
    """Find best available sequence (id, seq) inside a SŪTRA bundle."""
    for candidate in (bundle, bundle.get("inputs", {}), bundle.get("outputs", {}), bundle.get("dna_stats", {})):
        if not isinstance(candidate, dict):
            continue
        seq = candidate.get("sequence") or candidate.get("dna_sequence") or candidate.get("input_sequence") or ""
        if isinstance(seq, str) and len(seq.strip()) > 0:
            sid = str(candidate.get("sequence_id") or candidate.get("id") or "SUTRA_SEQ").split()[0]
            clean = "".join(ch for ch in seq.upper() if ch.isalpha())
            if clean:
                return sid, clean
    return "SUTRA_SEQ", ""


def _render_fasta(bundle: dict, meta: dict) -> bytes:
    sid, seq = _extract_primary_sequence(bundle)
    if not seq:
        seq = "ATGGCCTAA"
        sid = f"{sid}_PLACEHOLDER_NO_SEQ_IN_BUNDLE"
    lines = [f">{sid} | exported_by=SUTRA-{meta['sutra_version']} | title={meta['title']}"]
    for i in range(0, len(seq), 70):
        lines.append(seq[i : i + 70])
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_genbank(bundle: dict, meta: dict) -> bytes:
    sid, seq = _extract_primary_sequence(bundle)
    if not seq:
        seq = "ATGGCCTAA"
    locus = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in sid)[:16] or "SUTRA_SEQ"
    date_str = datetime.now(timezone.utc).strftime("%d-%b-%Y").upper()
    lines = [
        f"LOCUS       {locus:<16} {len(seq):>8} bp    DNA     linear   UNK {date_str}",
        f"DEFINITION  {meta['title']}.",
        f"ACCESSION   {locus}",
        f"COMMENT     Exported by SUTRA {meta['sutra_version']} (bundle sha256={meta['bundle_sha256'][:16]}).",
        "FEATURES             Location/Qualifiers",
        f"     source          1..{len(seq)}",
        f'                     /note="SUTRA export; UTC={meta["generated_utc"]}"',
    ]
    orfs = bundle.get("orfs") or (bundle.get("outputs") or {}).get("orfs") or []
    if isinstance(orfs, list):
        for idx, orf in enumerate(orfs[:20], 1):
            if isinstance(orf, dict) and isinstance(orf.get("start"), int) and isinstance(orf.get("end"), int):
                st = max(1, orf["start"])
                en = min(len(seq), orf["end"])
                if en >= st:
                    loc = f"complement({st}..{en})" if str(orf.get("strand", "+")) == "-" else f"{st}..{en}"
                    lines.append(f"     CDS             {loc}")
                    lines.append(f'                     /label="ORF_{idx}"')
    lines.append("ORIGIN")
    low = seq.lower()
    for i in range(0, len(low), 60):
        chunk = low[i : i + 60]
        grouped = " ".join(chunk[j : j + 10] for j in range(0, len(chunk), 10))
        lines.append(f"{i + 1:>9} {grouped}")
    lines.append("//")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_gff3(bundle: dict, meta: dict) -> bytes:
    sid, seq = _extract_primary_sequence(bundle)
    seq_len = max(1, len(seq))
    lines = [
        "##gff-version 3",
        f"# Exported by SUTRA {meta['sutra_version']} | title={meta['title']}",
        f"##sequence-region {sid} 1 {seq_len}",
        f"{sid}\tSUTRA\tregion\t1\t{seq_len}\t.\t+\t.\tID={sid};Note=SUTRA_export",
    ]
    feats = bundle.get("features") or bundle.get("orfs") or (bundle.get("outputs") or {}).get("orfs") or []
    if isinstance(feats, list):
        for idx, feat in enumerate(feats[:50], 1):
            if isinstance(feat, dict) and isinstance(feat.get("start"), int) and isinstance(feat.get("end"), int):
                st = max(1, feat["start"])
                en = max(st, feat["end"])
                strand = feat.get("strand") if feat.get("strand") in ("+", "-", ".") else "+"
                ftype = str(feat.get("type") or "CDS").replace("\t", "_")
                fid = str(feat.get("id") or f"feat_{idx}").replace(";", "_")
                lines.append(f"{sid}\tSUTRA\t{ftype}\t{st}\t{en}\t.\t{strand}\t0\tID={fid}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_xml(bundle: dict, meta: dict) -> bytes:
    root = ET.Element("SutraReport", {"version": meta["sutra_version"], "schema": meta["schema_version"]})
    m_el = ET.SubElement(root, "Metadata")
    for k, v in meta.items():
        child = ET.SubElement(m_el, str(k))
        child.text = str(v)

    def _append(parent: ET.Element, key: str, value: Any, depth: int = 0) -> None:
        safe_tag = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(key)) or "item"
        if safe_tag[0].isdigit():
            safe_tag = "n_" + safe_tag
        if depth > 6:
            el = ET.SubElement(parent, safe_tag)
            el.text = str(value)[:400]
            return
        if isinstance(value, dict):
            el = ET.SubElement(parent, safe_tag)
            for k2, v2 in list(value.items())[:80]:
                _append(el, str(k2), v2, depth + 1)
        elif isinstance(value, list):
            el = ET.SubElement(parent, safe_tag, {"count": str(len(value))})
            for v2 in value[:80]:
                _append(el, "item", v2, depth + 1)
        else:
            el = ET.SubElement(parent, safe_tag)
            el.text = "" if value is None else str(value)[:1000]

    b_el = ET.SubElement(root, "Bundle")
    for k, v in bundle.items():
        _append(b_el, str(k), v, 1)
    return (b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n")


def _render_svg_export(bundle: dict, meta: dict) -> bytes:
    chart_title, labels, values = _extract_numeric_chart_data(bundle)
    svg = _inline_svg_bar_chart(f"{meta['title']} — {chart_title}", labels, values)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n' + svg + "\n").encode("utf-8")


def _render_xlsx(rows: list[tuple[str, str, str]], meta: dict) -> bytes:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise OptionalDependencyError(
            "XLSX export requires the optional 'openpyxl' package, which is not installed in this environment. "
            "Use 'csv' or 'tsv' for lossless spreadsheet-compatible exports."
        ) from exc
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metrics"
    ws.append(["section", "metric", "value"])
    for sec, k, v in rows:
        ws.append([_csv_safe(sec), _csv_safe(k), _csv_safe(v)])
    ws_m = wb.create_sheet("Metadata")
    for k, v in meta.items():
        ws_m.append([k, str(v)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _build_archive_files(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> dict[str, bytes]:
    readme = (
        f"SŪTRA Lossless Analysis Archive\n"
        f"Title: {meta['title']}\n"
        f"SŪTRA Version: {meta['sutra_version']}\n"
        f"Generated UTC: {meta['generated_utc']}\n"
        f"Bundle SHA-256: {meta['bundle_sha256']}\n\n"
        "Directory Layout:\n"
        "  input/    - Raw sequence inputs (FASTA)\n"
        "  results/  - Structured JSON, CSV, TSV, GenBank, GFF3, XML outputs\n"
        "  figures/  - Vector SVG and PNG summary figures\n"
        "  reports/  - Human-readable TXT, Markdown, HTML, PDF, and R template\n"
        "  metadata/ - Reproducibility metadata\n"
        "  manifest.json - SHA-256 checksums for every file in this archive\n"
    ).encode("utf-8")
    files: dict[str, bytes] = {
        "README.txt": readme,
        "input/sequence.fasta": _render_fasta(bundle, meta),
        "results/data.json": json.dumps({"metadata": meta, "bundle": bundle}, indent=2, default=str).encode("utf-8"),
        "results/tables.csv": _render_delimited(rows, ","),
        "results/tables.tsv": _render_delimited(rows, "\t"),
        "results/sequence.gbk": _render_genbank(bundle, meta),
        "results/annotations.gff3": _render_gff3(bundle, meta),
        "results/report.xml": _render_xml(bundle, meta),
        "figures/summary.svg": _render_svg_export(bundle, meta),
        "figures/composition.png": _render_chart_png(bundle),
        "reports/report.txt": _render_txt(bundle, meta, rows),
        "reports/report.md": _render_md(bundle, meta, rows),
        "reports/report.html": _render_html(bundle, meta, rows),
        "reports/report.pdf": _render_pdf(bundle, meta, rows),
        "reports/analysis_script.R": _render_r_script(meta),
        "metadata/metadata.json": json.dumps(meta, indent=2).encode("utf-8"),
    }
    return files


def _render_tar_gz(bundle: dict, meta: dict, rows: list[tuple[str, str, str]]) -> bytes:
    files = _build_archive_files(bundle, meta, rows)
    manifest = {
        "schema_version": "1.0",
        "package_type": "sutra_lossless_tar_gz",
        "metadata": meta,
        "files": {name: {"size_bytes": len(content), "sha256": _sha256_bytes(content)} for name, content in sorted(files.items())},
    }
    manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, content in [("manifest.json", manifest_bytes), *sorted(files.items())]:
            ti = tarfile.TarInfo(name=name)
            ti.size = len(content)
            tf.addfile(ti, io.BytesIO(content))
    return buf.getvalue()


def generate_report(
    bundle: dict,
    fmt: str = "md",
    title: str = "SŪTRA Analysis Report",
) -> tuple[bytes, str, str]:
    """Generate a downloadable report in the requested format.

    Returns:
        (payload_bytes, content_type, suggested_filename)
    """
    f = (fmt or "").strip().lower()
    if f not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported report format '{fmt}'. Valid formats: {', '.join(SUPPORTED_FORMATS)}.")
    if not isinstance(bundle, dict):
        raise ValueError("Report bundle must be a JSON object/dict.")

    meta = _build_metadata(bundle, title=title)
    rows = _flatten_metrics(bundle)
    slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in title.lower()).strip("_") or "sutra_report"
    slug = slug[:48]

    if f == "txt":
        return _render_txt(bundle, meta, rows), "text/plain; charset=utf-8", f"{slug}.txt"
    if f == "md":
        return _render_md(bundle, meta, rows), "text/markdown; charset=utf-8", f"{slug}.md"
    if f == "html":
        return _render_html(bundle, meta, rows), "text/html; charset=utf-8", f"{slug}.html"
    if f == "json":
        payload = {"metadata": meta, "bundle": bundle}
        return json.dumps(payload, indent=2, default=str).encode("utf-8"), "application/json", f"{slug}.json"
    if f == "csv":
        return _render_delimited(rows, ","), "text/csv; charset=utf-8", f"{slug}.csv"
    if f == "tsv":
        return _render_delimited(rows, "\t"), "text/tab-separated-values; charset=utf-8", f"{slug}.tsv"
    if f == "pdf":
        return _render_pdf(bundle, meta, rows), "application/pdf", f"{slug}.pdf"
    if f == "r_script":
        return _render_r_script(meta), "text/plain; charset=utf-8", f"{slug}.R"
    if f == "fasta":
        return _render_fasta(bundle, meta), "text/plain; charset=utf-8", f"{slug}.fasta"
    if f == "genbank":
        return _render_genbank(bundle, meta), "text/plain; charset=utf-8", f"{slug}.gbk"
    if f == "gff3":
        return _render_gff3(bundle, meta), "text/plain; charset=utf-8", f"{slug}.gff3"
    if f == "xml":
        return _render_xml(bundle, meta), "application/xml; charset=utf-8", f"{slug}.xml"
    if f == "svg":
        return _render_svg_export(bundle, meta), "image/svg+xml; charset=utf-8", f"{slug}.svg"
    if f == "tar_gz":
        return _render_tar_gz(bundle, meta, rows), "application/gzip", f"{slug}.tar.gz"
    if f == "xlsx":
        return (
            _render_xlsx(rows, meta),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{slug}.xlsx",
        )

    # Full reproducible .sutra.zip package with SHA-256 manifest
    files: dict[str, bytes] = {
        "report.txt": _render_txt(bundle, meta, rows),
        "report.md": _render_md(bundle, meta, rows),
        "report.html": _render_html(bundle, meta, rows),
        "data.json": json.dumps({"metadata": meta, "bundle": bundle}, indent=2, default=str).encode("utf-8"),
        "tables.csv": _render_delimited(rows, ","),
        "report.pdf": _render_pdf(bundle, meta, rows),
        "plots/composition.png": _render_chart_png(bundle),
        "analysis_script.R": _render_r_script(meta),
    }
    manifest = {
        "schema_version": "1.0",
        "package_type": "sutra_project_bundle",
        "metadata": meta,
        "files": {name: {"size_bytes": len(content), "sha256": _sha256_bytes(content)} for name, content in sorted(files.items())},
    }
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))
        for name, content in sorted(files.items()):
            zf.writestr(name, content)
    return zbuf.getvalue(), "application/zip", f"{slug}.sutra.zip"


def import_sutra_zip(zip_bytes: bytes) -> dict:
    """Safely validate and restore a ``.sutra.zip`` project package.

    Defends against Zip-Slip path traversal and uncompressed zip bombs.
    """
    if len(zip_bytes) > MAX_IMPORT_ZIP_BYTES:
        raise ValueError("Project ZIP exceeds maximum allowed compressed size (50 MB).")

    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_IMPORT_ENTRIES:
            raise ValueError(f"ZIP contains too many entries ({len(infos)} > {MAX_IMPORT_ENTRIES}).")

        total_uncompressed = 0
        for info in infos:
            name = info.filename
            # Reject absolute paths or parent traversal (Zip-Slip guard)
            norm = os.path.normpath(name).replace("\\", "/")
            if norm.startswith("/") or norm.startswith("../") or "/../" in norm or ":" in norm:
                raise ValueError(f"Unsafe path detected inside ZIP (Zip-Slip guard): {name}")
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_IMPORT_ZIP_BYTES:
                raise ValueError("ZIP uncompressed size exceeds safety guard (50 MB).")

        if "manifest.json" not in zf.namelist():
            raise ValueError("Invalid .sutra.zip package: missing manifest.json.")

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        checksum_errors: list[str] = []
        for fname, meta in (manifest.get("files") or {}).items():
            if fname not in zf.namelist():
                checksum_errors.append(f"Missing listed file: {fname}")
                continue
            actual_sha = _sha256_bytes(zf.read(fname))
            if actual_sha != meta.get("sha256"):
                checksum_errors.append(f"SHA-256 mismatch for {fname}")
        if checksum_errors:
            raise ValueError("Project ZIP integrity check failed: " + "; ".join(checksum_errors))

        restored_bundle = None
        if "data.json" in zf.namelist():
            parsed = json.loads(zf.read("data.json").decode("utf-8"))
            restored_bundle = parsed.get("bundle", parsed)

        return {
            "valid": True,
            "manifest": manifest,
            "bundle": restored_bundle,
            "file_count": len(manifest.get("files") or {}),
        }
