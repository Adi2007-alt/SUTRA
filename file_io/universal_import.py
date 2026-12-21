"""Universal biological & scientific file format detector and safe bulk importer.

Pure-Python module (zero FastAPI / Starlette / UI dependency).
Never trusts filename extensions alone: combines magic bytes, content sniffing,
and extension hints.

Security guarantees for ``.zip`` archives:
  - Zip Slip path traversal blocking (rejects ``..``, leading ``/``, drive letters).
  - Symlink entry blocking (POSIX S_IFLNK mode check).
  - Max files per archive: ``100``.
  - Max single uncompressed file size: ``10 MB``.
  - Max total uncompressed archive size: ``50 MB`` (zip-bomb guard).
  - Skips ``__MACOSX/``, ``.DS_Store``, and dotfiles cleanly.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Optional

MAX_ZIP_FILES = 100
MAX_ZIP_SINGLE_FILE_BYTES = 10 * 1024 * 1024   # 10 MB
MAX_ZIP_TOTAL_BYTES = 50 * 1024 * 1024          # 50 MB zip-bomb guard
ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")

_VALID_DNA_RE = re.compile(r"^[ACGTRYSWKMBDHVN\-\s]+$", re.I)
_VALID_RNA_RE = re.compile(r"^[ACGURYSWKMBDHVN\-\s]+$", re.I)
_VALID_PROT_RE = re.compile(r"^[ACDEFGHIKLMNPQRSTVWYBXZJUO*\-\s]+$", re.I)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_unsafe_zip_member(member_name: str) -> Optional[str]:
    """Return rejection reason if archive member path is unsafe, else None."""
    if not member_name or "\x00" in member_name:
        return "Archive entry name is empty or contains null bytes."
    if "\\" in member_name:
        return f"Rejected unsafe backslash path '{member_name}' (Zip Slip guard)."
    if member_name.startswith("/"):
        return f"Rejected absolute path '{member_name}' (Zip Slip guard)."
    if re.match(r"^[A-Za-z]:", member_name):
        return f"Rejected drive-prefixed path '{member_name}' (Zip Slip guard)."
    parts = PurePosixPath(member_name).parts
    if ".." in parts:
        return f"Rejected path traversal entry '{member_name}' (Zip Slip guard)."
    return None


def _is_junk_zip_member(member_name: str) -> bool:
    norm = member_name.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return True
    if any(p == "__MACOSX" for p in parts):
        return True
    base = parts[-1]
    if base == ".DS_Store" or base.startswith("._") or base.startswith("."):
        return True
    return False


def _sniff_fasta_type(text: str) -> str:
    seq_lines = [ln.strip().upper() for ln in text.splitlines() if ln.strip() and not ln.startswith(">")]
    sample = "".join(seq_lines)[:5000]
    if not sample:
        return "dna"
    letters = set(sample)
    if "U" in letters and "T" not in letters and letters.issubset(set("ACGURYSWKMBDHVN-")):
        return "rna"
    if letters.issubset(set("ACGTRYSWKMBDHVN-")):
        return "dna"
    return "protein"


def _detect_json_origin(parsed: Any) -> tuple[str, str, str, list[str]]:
    """Classify JSON content into (detected_format, data_type, summary, tags)."""
    if isinstance(parsed, dict):
        keys = set(parsed.keys())
        # SŪTRA export bundle / analysis export
        if "sutra_export_type" in keys or ("sutra_version" in keys and "dataset_count" in keys):
            stype = str(parsed.get("sutra_export_type") or "bundle")
            dt = str(parsed.get("data_type") or "other").lower()
            if dt not in ("dna", "rna", "protein", "structure", "pathway", "reaction", "chemical", "variant", "literature"):
                if "structure" in stype:
                    dt = "structure"
                elif "protein" in stype:
                    dt = "protein"
                elif "rna" in stype:
                    dt = "rna"
                elif "mutation" in stype:
                    dt = "variant"
                elif "analysis" in stype or "compare" in stype or "align" in stype:
                    dt = "dna"
                else:
                    dt = "other"
            return "json:sutra_export", dt, f"SŪTRA export JSON ({stype}).", ["json", "sutra_export"]

        # UniProtKB REST JSON
        if "primaryAccession" in keys and ("uniProtkbId" in keys or "proteinDescription" in keys):
            acc = parsed.get("primaryAccession")
            return "json:uniprot", "protein", f"UniProtKB JSON record ({acc}).", ["json", "uniprot", "curated"]

        # RCSB PDB JSON
        if "rcsb_id" in keys or ("struct" in keys and "exptl" in keys) or "rcsb_entry_info" in keys:
            pid = parsed.get("rcsb_id") or "PDB"
            return "json:rcsb_pdb", "structure", f"RCSB PDB metadata JSON ({pid}).", ["json", "rcsb", "experimental"]

        # AlphaFold prediction JSON
        if "uniprotAccession" in keys and ("globalMetricValue" in keys or "paeImageUrl" in keys or "entryId" in keys):
            eid = parsed.get("entryId") or parsed.get("uniprotAccession")
            return "json:alphafold", "structure", f"AlphaFold prediction JSON ({eid}, predicted).", ["json", "alphafold", "predicted"]

        # Reactome JSON
        if ("stId" in keys and "schemaClass" in keys) or ("stId" in keys and "displayName" in keys) or ("contained_events" in keys):
            sid = parsed.get("stId") or "pathway"
            sc = str(parsed.get("schemaClass") or "").lower()
            dt = "reaction" if "reaction" in sc else "pathway"
            return "json:reactome", dt, f"Reactome JSON record ({sid}).", ["json", "reactome", "curated"]

        # PubChem PUG REST JSON
        if "PropertyTable" in keys or "PC_Compounds" in keys:
            return "json:pubchem", "chemical", "PubChem compound JSON.", ["json", "pubchem"]

        # ChEBI 2.0 / OLS4 JSON
        if "chebi_accession" in keys or ("_embedded" in keys and "chebi" in json.dumps(parsed)[:500].lower()):
            cid = parsed.get("chebi_accession") or "ChEBI"
            return "json:chebi", "chemical", f"ChEBI JSON record ({cid}).", ["json", "chebi", "curated"]

        # Rhea JSON
        if "rhea-id" in keys or "rheaId" in keys or (parsed.get("provider") == "rhea"):
            return "json:rhea", "reaction", "Rhea reaction JSON.", ["json", "rhea", "curated"]

        # SŪTRA provider wrapper JSON (e.g. from /api/v1/db/fetch)
        if "provider" in keys and "normalized" in keys:
            prov = str(parsed.get("provider") or "database").lower()
            dt = str(parsed.get("data_type") or "other").lower()
            if dt not in ("dna", "rna", "protein", "structure", "pathway", "reaction", "chemical", "variant", "literature"):
                dt = "other"
            return f"json:{prov}", dt, f"Provider JSON export ({prov}).", ["json", prov]

        # Generic dict fallback
        if any(k in keys for k in ("smiles", "molecular_formula", "inchi", "inchikey", "chebi_id", "cid")):
            return "json", "chemical", f"Chemical JSON object ({len(keys)} keys).", ["json", "chemical"]
        if any(k in keys for k in ("clinvar_summary", "variations", "mutation")):
            return "json", "variant", f"Variant JSON object ({len(keys)} keys).", ["json", "variant"]
        if any(k in keys for k in ("articles", "pmid", "pmcid")):
            return "json", "literature", f"Literature JSON object ({len(keys)} keys).", ["json", "literature"]
        if any(k in keys for k in ("pathway", "stId")):
            return "json", "pathway", f"Pathway JSON object ({len(keys)} keys).", ["json", "pathway"]
        return "json", "other", f"Generic JSON object ({len(keys)} top-level keys).", ["json"]

    if isinstance(parsed, list):
        if parsed and isinstance(parsed[0], dict) and "uniprotAccession" in parsed[0]:
            return "json:alphafold", "structure", f"AlphaFold prediction list JSON ({len(parsed)} entries).", ["json", "alphafold", "predicted"]
        return "json", "other", f"JSON array ({len(parsed)} item(s)).", ["json"]

    return "json", "other", "JSON scalar value.", ["json"]


def _sniff_text_format(filename: str, text: str) -> dict[str, Any]:
    """Detect format, data_type, summary, warnings, and tags from decoded text."""
    ext = Path((filename or "").lower()).suffix
    stripped = (text or "").lstrip()
    head = stripped[:4000]
    first_lines = head.splitlines()[:40]
    warnings: list[str] = []

    if not stripped:
        return {
            "detected_format": "empty",
            "data_type": "other",
            "status": "skipped",
            "summary": "File is empty.",
            "warnings": ["Empty file skipped."],
            "tags": ["skipped"],
        }

    # 1. JSON (content sniff before extension)
    if ext == ".json" or stripped.startswith(("{", "[")):
        try:
            parsed = json.loads(text)
            fmt, dt, summary, tags = _detect_json_origin(parsed)
            return {"detected_format": fmt, "data_type": dt, "status": "imported", "summary": summary, "warnings": warnings, "tags": tags}
        except ValueError as exc:
            if ext == ".json":
                return {
                    "detected_format": "json",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": f"Malformed JSON: {exc}",
                    "warnings": [f"JSON parse error: {exc}"],
                    "tags": ["json", "malformed"],
                }

    # 2. Structure & chemistry formats (content sniff first)
    if ext in (".cif", ".mmcif") or any(ln.strip().startswith(("data_", "_atom_site.")) for ln in first_lines) or "_atom_site." in head:
        return {"detected_format": "mmcif", "data_type": "structure", "status": "imported", "summary": "mmCIF 3D structure file.", "warnings": warnings, "tags": ["structure", "mmcif"]}

    if ext in (".pdb", ".ent") or any(ln.startswith(("HEADER", "ATOM  ", "HETATM", "EXPDTA", "MODEL ")) for ln in first_lines):
        return {"detected_format": "pdb", "data_type": "structure", "status": "imported", "summary": "PDB 3D coordinate structure file.", "warnings": warnings, "tags": ["structure", "pdb"]}

    if ext == ".mol2" or "@<TRIPOS>MOLECULE" in head or "@<TRIPOS>ATOM" in head:
        return {"detected_format": "mol2", "data_type": "chemical", "status": "imported", "summary": "Tripos MOL2 molecular structure file.", "warnings": warnings, "tags": ["chemical", "structure", "mol2"]}

    if ext in (".sdf", ".sd", ".mol") or "V2000" in head or "V3000" in head or "$$$$" in text[:30_000]:
        fmt = "mol" if (ext == ".mol" and "$$$$" not in text[:30_000]) else "sdf"
        rec_cnt = max(1, len([r for r in text.split("$$$$") if r.strip()]))
        return {"detected_format": fmt, "data_type": "chemical", "status": "imported", "summary": f"{fmt.upper()} molecule file ({rec_cnt} record(s)).", "warnings": warnings, "tags": ["chemical", "structure", fmt]}

    if ext == ".xyz":
        return {"detected_format": "xyz", "data_type": "chemical", "status": "imported", "summary": "XYZ Cartesian atomic coordinates.", "warnings": warnings, "tags": ["chemical", "structure", "xyz"]}
    if len(first_lines) >= 3 and re.match(r"^\s*\d+\s*$", first_lines[0]):
        parts2 = first_lines[2].split()
        if len(parts2) >= 4 and re.match(r"^[A-Z][a-z]?$", parts2[0]):
            try:
                float(parts2[1]); float(parts2[2]); float(parts2[3])
                return {"detected_format": "xyz", "data_type": "chemical", "status": "imported", "summary": f"XYZ coordinates ({first_lines[0].strip()} atoms).", "warnings": warnings, "tags": ["chemical", "structure", "xyz"]}
            except ValueError:
                pass

    # 3. Sequence & genomics formats
    if ext in (".fq", ".fastq") or (len(first_lines) >= 4 and first_lines[0].startswith("@") and first_lines[2].startswith("+")):
        lines = text.splitlines()
        n_records = len(lines) // 4
        lengths: list[int] = []
        phred_sum = 0
        phred_cnt = 0
        for idx in range(0, min(len(lines) - 3, 4000), 4):
            if lines[idx].startswith("@") and lines[idx + 2].startswith("+"):
                lengths.append(len(lines[idx + 1].strip()))
                qual = lines[idx + 3].strip()
                for ch in qual:
                    phred_sum += ord(ch) - 33
                    phred_cnt += 1
        mean_q = round(phred_sum / phred_cnt, 1) if phred_cnt else 0.0
        mean_len = round(sum(lengths) / len(lengths), 1) if lengths else 0.0
        return {
            "detected_format": "fastq",
            "data_type": "dna",
            "status": "imported",
            "summary": f"FASTQ read file ({n_records} read(s), avg len {mean_len} bp, mean Phred Q{mean_q}).",
            "warnings": warnings,
            "tags": ["fastq", "sequencing"],
            "extra_meta": {"read_count": n_records, "mean_length": mean_len, "mean_phred": mean_q},
        }

    if ext in (".fasta", ".fa", ".fna", ".ffn", ".faa", ".frn") or stripped.startswith(">"):
        n_rec = sum(1 for ln in text.splitlines() if ln.startswith(">"))
        dtype = _sniff_fasta_type(stripped)
        if ext == ".faa":
            dtype = "protein"
        elif ext in (".fna", ".ffn"):
            dtype = "dna"
        return {"detected_format": "fasta", "data_type": dtype, "status": "imported", "summary": f"FASTA ({dtype.upper()}, {max(n_rec, 1)} sequence(s)).", "warnings": warnings, "tags": ["fasta", dtype]}

    if ext in (".gb", ".gbk", ".genbank") or (stripped.startswith("LOCUS ") and ("FEATURES" in text[:20_000] or "ORIGIN" in text[:20_000])):
        dtype = "protein" if " aa " in head[:200].lower() else "dna"
        return {"detected_format": "genbank", "data_type": dtype, "status": "imported", "summary": f"GenBank flat file ({dtype.upper()}).", "warnings": warnings, "tags": ["genbank", dtype]}

    if ext == ".embl" or (first_lines and first_lines[0].startswith("ID   ") and any(ln.startswith("SQ   ") for ln in text.splitlines()[:200])):
        return {"detected_format": "embl", "data_type": "dna", "status": "imported", "summary": "EMBL annotated sequence flat file.", "warnings": warnings, "tags": ["embl", "dna"]}

    if ext == ".vcf" or head.startswith("##fileformat=VCF") or any(ln.startswith("#CHROM\t") for ln in first_lines):
        header_lines = sum(1 for ln in text.splitlines() if ln.startswith("#"))
        variants = sum(1 for ln in text.splitlines() if ln.strip() and not ln.startswith("#"))
        return {
            "detected_format": "vcf",
            "data_type": "variant",
            "status": "imported",
            "summary": f"VCF variant file ({variants} variant record(s), {header_lines} header line(s)).",
            "warnings": warnings,
            "tags": ["vcf", "variant"],
            "extra_meta": {"variant_count": variants, "header_lines": header_lines},
        }

    if ext in (".gff", ".gff3", ".gtf") or head.startswith("##gff-version"):
        fmt = "gtf" if ext == ".gtf" else "gff"
        feat_cnt = sum(1 for ln in text.splitlines() if ln.strip() and not ln.startswith("#"))
        return {"detected_format": fmt, "data_type": "dna", "status": "imported", "summary": f"{fmt.upper()} genomic feature table ({feat_cnt} feature(s)).", "warnings": warnings, "tags": [fmt, "genomics"]}

    if ext == ".bed":
        row_cnt = sum(1 for ln in text.splitlines() if ln.strip() and not ln.startswith(("#", "track ", "browser ")))
        return {"detected_format": "bed", "data_type": "dna", "status": "imported", "summary": f"BED genomic intervals ({row_cnt} interval(s)).", "warnings": warnings, "tags": ["bed", "genomics"]}

    # 4. XML
    if ext == ".xml" or stripped.startswith("<?xml") or (stripped.startswith("<") and ">" in head[:200]):
        try:
            root = ET.fromstring(text)
            tag = root.tag.split("}")[-1] if "}" in root.tag else root.tag
            return {"detected_format": "xml", "data_type": "other", "status": "imported", "summary": f"XML document (root <{tag}>).", "warnings": warnings, "tags": ["xml"]}
        except ET.ParseError as exc:
            if ext == ".xml":
                return {"detected_format": "xml", "data_type": "other", "status": "warning", "summary": f"XML imported with parse warning: {exc}", "warnings": [f"Malformed XML: {exc}"], "tags": ["xml", "warning"]}

    # 5. Tabular CSV / TSV
    if ext in (".csv", ".tsv"):
        fmt = "tsv" if ext == ".tsv" else "csv"
        lines = [ln for ln in text.splitlines() if ln.strip()]
        header = lines[0].lower() if lines else ""
        if any(k in header for k in ("rsid", "variant", "clinvar", "mutation", "consequence")):
            dt = "variant"
        elif any(k in header for k in ("rhea", "equation", "reaction")):
            dt = "reaction"
        elif any(k in header for k in ("smiles", "inchi", "formula", "chebi", "pubchem")):
            dt = "chemical"
        else:
            dt = "other"
        return {"detected_format": fmt, "data_type": dt, "status": "imported", "summary": f"{fmt.upper()} table ({max(len(lines) - 1, 0)} data row(s)).", "warnings": warnings, "tags": [fmt, dt]}

    # 6. Plain .txt content sniffing (raw DNA / RNA / protein / notes)
    compact = re.sub(r"\s+", "", stripped)
    if len(compact) >= 6 and compact.isalpha():
        letters = set(compact.upper())
        if "U" in letters and "T" not in letters and _VALID_RNA_RE.match(compact):
            return {"detected_format": "txt:raw_rna", "data_type": "rna", "status": "imported", "summary": f"Raw RNA text ({len(compact)} nt).", "warnings": warnings, "tags": ["txt", "rna"]}
        if _VALID_DNA_RE.match(compact):
            return {"detected_format": "txt:raw_dna", "data_type": "dna", "status": "imported", "summary": f"Raw DNA text ({len(compact)} bp).", "warnings": warnings, "tags": ["txt", "dna"]}
        if _VALID_PROT_RE.match(compact):
            return {"detected_format": "txt:raw_protein", "data_type": "protein", "status": "imported", "summary": f"Raw protein text ({len(compact)} aa).", "warnings": warnings, "tags": ["txt", "protein"]}

    return {
        "detected_format": "txt",
        "data_type": "other",
        "status": "imported",
        "summary": f"Plain text / notes ({len(text)} chars).",
        "warnings": warnings,
        "tags": ["txt", "notes"],
    }


def _handle_xlsx_bytes(filename: str, raw: bytes) -> dict[str, Any]:
    """Attempt XLSX parsing if openpyxl is available, else return clear install hint."""
    try:
        import openpyxl  # type: ignore
    except ImportError:
        return {
            "filename": filename,
            "detected_format": "xlsx",
            "data_type": "other",
            "status": "skipped",
            "summary": "XLSX import requires optional package 'openpyxl' (pip install openpyxl).",
            "warnings": ["Optional dependency 'openpyxl' is not installed; file was skipped cleanly."],
            "dataset_id": None,
            "sha256": _sha256_bytes(raw),
            "content_text": None,
            "tags": ["xlsx", "skipped"],
            "extra_meta": {},
        }

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheet_names = list(wb.sheetnames)
        ws = wb.active
        rows_tsv: list[str] = []
        for idx, row in enumerate(ws.iter_rows(values_only=True)):
            rows_tsv.append("\t".join("" if v is None else str(v) for v in row))
            if idx >= 5000:
                break
        wb.close()
        tsv_text = "\n".join(rows_tsv)
        return {
            "filename": filename,
            "detected_format": "xlsx",
            "data_type": "other",
            "status": "imported",
            "summary": f"XLSX workbook ({len(sheet_names)} sheet(s); active '{ws.title}' converted to TSV, {len(rows_tsv)} rows).",
            "warnings": [],
            "dataset_id": None,
            "sha256": _sha256_text(tsv_text),
            "content_text": tsv_text,
            "tags": ["xlsx", "tsv"],
            "extra_meta": {"sheets": sheet_names},
        }
    except Exception as exc:
        return {
            "filename": filename,
            "detected_format": "xlsx",
            "data_type": "other",
            "status": "skipped",
            "summary": f"Could not parse XLSX workbook: {exc}",
            "warnings": [str(exc)],
            "dataset_id": None,
            "sha256": _sha256_bytes(raw),
            "content_text": None,
            "tags": ["xlsx", "malformed"],
            "extra_meta": {},
        }


def inspect_single_file(filename: str, raw: bytes) -> dict[str, Any]:
    """Inspect a single non-archive file and return structured import descriptor."""
    ext = Path((filename or "").lower()).suffix
    if ext == ".xlsx":
        return _handle_xlsx_bytes(filename, raw)

    # Check if raw bytes are actually an XLSX/ZIP masquerading with wrong extension
    if b"\x00" in raw:
        return {
            "filename": filename,
            "detected_format": "binary",
            "data_type": "other",
            "status": "skipped",
            "summary": "Unsupported binary file (contains null bytes).",
            "warnings": ["Binary files (except .zip and .xlsx) cannot be imported as text datasets."],
            "dataset_id": None,
            "sha256": _sha256_bytes(raw),
            "content_text": None,
            "tags": ["binary", "skipped"],
            "extra_meta": {},
        }

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {
            "filename": filename,
            "detected_format": "binary",
            "data_type": "other",
            "status": "skipped",
            "summary": "File is not valid UTF-8 text.",
            "warnings": ["UTF-8 decoding failed; skipped cleanly."],
            "dataset_id": None,
            "sha256": _sha256_bytes(raw),
            "content_text": None,
            "tags": ["encoding_error", "skipped"],
            "extra_meta": {},
        }

    info = _sniff_text_format(filename, text)
    return {
        "filename": filename,
        "detected_format": info["detected_format"],
        "data_type": info["data_type"],
        "status": info["status"],
        "summary": info["summary"],
        "warnings": list(info.get("warnings") or []),
        "dataset_id": None,
        "sha256": _sha256_text(text),
        "content_text": text if info["status"] in ("imported", "warning") else None,
        "tags": list(info.get("tags") or []),
        "extra_meta": dict(info.get("extra_meta") or {}),
    }


def extract_and_inspect_zip(
    archive_name: str,
    raw_zip: bytes,
    *,
    max_files: int = MAX_ZIP_FILES,
    max_single_bytes: int = MAX_ZIP_SINGLE_FILE_BYTES,
    max_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Safely inspect and extract supported text files from a ZIP archive.

    Never writes anything to disk. Enforces Zip Slip, symlink, file-count,
    per-file size, and total uncompressed size (zip-bomb) limits.
    """
    descriptors: list[dict[str, Any]] = []
    security = {
        "archive": archive_name,
        "max_files": max_files,
        "max_single_file_bytes": max_single_bytes,
        "max_total_bytes": max_total_bytes,
        "blocked_entries": 0,
        "skipped_junk": 0,
        "total_extracted_bytes": 0,
    }

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_zip), mode="r")
    except zipfile.BadZipFile as exc:
        descriptors.append({
            "filename": archive_name,
            "detected_format": "zip",
            "data_type": "other",
            "status": "skipped",
            "summary": f"Corrupt or invalid ZIP archive: {exc}",
            "warnings": [f"ZIP error: {exc}"],
            "dataset_id": None,
            "sha256": _sha256_bytes(raw_zip),
            "content_text": None,
            "tags": ["zip", "corrupt"],
            "extra_meta": {},
        })
        return descriptors, security

    with zf:
        infos = zf.infolist()
        file_count = 0
        total_uncompressed = 0

        for zi in infos:
            member_name = zi.filename
            if zi.is_dir():
                continue

            # Symlink check (POSIX mode bits stored in upper 16 bits of external_attr)
            mode = (zi.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                security["blocked_entries"] += 1
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "symlink",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": "Blocked symlink entry inside ZIP archive.",
                    "warnings": ["Security guard: symlinks are rejected."],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "blocked"],
                    "extra_meta": {},
                })
                continue

            # Zip Slip path traversal check
            unsafe_reason = _is_unsafe_zip_member(member_name)
            if unsafe_reason:
                security["blocked_entries"] += 1
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "unsafe_path",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": unsafe_reason,
                    "warnings": [unsafe_reason],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "blocked"],
                    "extra_meta": {},
                })
                continue

            if _is_junk_zip_member(member_name):
                security["skipped_junk"] += 1
                continue

            file_count += 1
            if file_count > max_files:
                security["blocked_entries"] += 1
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "limit_exceeded",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": f"Exceeded maximum archive file limit ({max_files} files).",
                    "warnings": [f"Archive stopped after {max_files} files."],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "limit"],
                    "extra_meta": {},
                })
                break

            if zi.file_size > max_single_bytes:
                security["blocked_entries"] += 1
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "oversized",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": f"Entry exceeds single-file limit ({max_single_bytes // (1024 * 1024)} MB).",
                    "warnings": ["Zip-bomb guard: declared entry size too large."],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "limit"],
                    "extra_meta": {},
                })
                continue

            # Bounded streaming read (never trust zi.file_size header alone!)
            try:
                with zf.open(zi, mode="r") as stream:
                    chunks: list[bytes] = []
                    read_total = 0
                    aborted_reason: Optional[str] = None
                    while True:
                        chunk = stream.read(65536)
                        if not chunk:
                            break
                        read_total += len(chunk)
                        if read_total > max_single_bytes:
                            aborted_reason = f"Actual uncompressed size exceeds {max_single_bytes // (1024 * 1024)} MB single-file limit."
                            break
                        if total_uncompressed + read_total > max_total_bytes:
                            aborted_reason = f"Archive exceeds total uncompressed size limit ({max_total_bytes // (1024 * 1024)} MB zip-bomb guard)."
                            break
                        chunks.append(chunk)
            except Exception as exc:
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "corrupt",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": f"Failed to read archive entry: {exc}",
                    "warnings": [str(exc)],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "corrupt"],
                    "extra_meta": {},
                })
                continue

            if aborted_reason:
                security["blocked_entries"] += 1
                descriptors.append({
                    "filename": f"{archive_name}:{member_name}",
                    "detected_format": "zip_bomb_blocked",
                    "data_type": "other",
                    "status": "skipped",
                    "summary": aborted_reason,
                    "warnings": [aborted_reason],
                    "dataset_id": None,
                    "sha256": "",
                    "content_text": None,
                    "tags": ["zip", "blocked"],
                    "extra_meta": {},
                })
                if "total uncompressed" in aborted_reason:
                    break
                continue

            total_uncompressed += read_total
            security["total_extracted_bytes"] = total_uncompressed
            entry_bytes = b"".join(chunks)
            base_name = PurePosixPath(member_name).name
            desc = inspect_single_file(base_name, entry_bytes)
            desc["archive_member"] = member_name
            desc["tags"] = sorted(set(desc.get("tags", []) + ["from_zip"]))
            descriptors.append(desc)

    return descriptors, security


def process_upload_payload(
    filename: str,
    raw: bytes,
    *,
    max_zip_files: int = MAX_ZIP_FILES,
    max_zip_single_bytes: int = MAX_ZIP_SINGLE_FILE_BYTES,
    max_zip_total_bytes: int = MAX_ZIP_TOTAL_BYTES,
) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
    """Process any uploaded file (single file or ``.zip`` archive) via content sniffing."""
    lower_name = (filename or "").lower()
    is_zip = lower_name.endswith(".zip") or raw.startswith(ZIP_MAGIC)
    # Note: XLSX files are ZIP containers — honor .xlsx extension before treating as archive
    if lower_name.endswith(".xlsx"):
        return [inspect_single_file(filename, raw)], None
    if is_zip:
        return extract_and_inspect_zip(
            filename,
            raw,
            max_files=max_zip_files,
            max_single_bytes=max_zip_single_bytes,
            max_total_bytes=max_zip_total_bytes,
        )
    return [inspect_single_file(filename, raw)], None
