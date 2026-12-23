"""SUTRA API layer.

This module contains ONLY thin request-handling logic. All actual
biological computation is delegated to the existing, unchanged SUTRA
engine (core/, dna/, protein/, comparison/, visualization/, reporting/).
No biological algorithm is implemented here.
"""

import importlib.util
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Body, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from file_io.fasta import read_fasta, FastaParseError
from file_io.validation import validate_sequences
from core.batch import analyze_batch
from core.version import SUTRA_VERSION

# Eagerly import all internal SŪTRA engine & database packages at module load
# time in deterministic order so concurrent worker threads never contend on
# Python _ModuleLock objects (prevents _DeadlockError on cold start).
import databases.cache as _db_cache
import databases.store as _db_store
import file_io  # noqa: F401 - registers built-in format plugins
from assistant.engine import ask_sutra
from biology import (
    EVIDENCE_TYPE as BIOLOGY_EVIDENCE_TYPE,
    get_cell_type,
    get_organism,
    list_cell_types,
    list_organisms,
)
from comparison.alignment import align_sequences
from comparison.dotplot import compute_dotplot
from comparison.msa import compute_star_msa
from comparison.phylo import build_phylogenetic_tree
from comparison.sequence_compare import compare_sequences, compare_sequences_positional
from comparison.universal import compare_universal
from core.benchmark import run_benchmark
from core.history_versions import diff_runs, get_default_run_store
from core.jobs import get_default_job_manager
from core.plugins import get_default_registry
from core.projects import get_default_project_store
from core.r_bridge import generate_r_script, get_r_status
from core.sequence import VALID_DNA_CHARACTERS
from core.workflows import (
    WORKFLOW_TEMPLATES,
    get_default_workflow_store,
    list_workflow_templates,
    run_workflow,
)
from damage import (
    DAMAGE_DISCLAIMER,
    EVIDENCE_TYPE as DAMAGE_EVIDENCE_TYPE,
    list_damage_catalog,
    list_repair_catalog,
    run_damage_repair_pipeline,
    simulate_dna_repair,
)
from damage.pipeline import _build_consequence_chain, _context_note
from databases.clients import (
    DatabaseError,
    DatabaseNotFoundError,
    DatabaseRateLimitError,
    DatabaseTimeoutError,
    DatabaseValidationError,
    fetch_ncbi_fasta,
    fetch_rcsb_entry,
    fetch_uniprot_entry,
)
from databases.registry import fetch_from_provider, get_provider, get_provider_catalog
from databases.store import DatasetNotFoundError, DatasetTooLargeError
from databases.universal_search import suggest_provider_for_invalid_query, universal_search
from dna.composition import at_content, gc_content, nucleotide_counts
from dna.motifs import get_dna_motif_presets, scan_dna_motifs
from dna.orf import rank_orfs_by_length, six_frame_orfs
from dna.primers import analyze_primer_pair, design_primer_pairs
from dna.replication import simulate_dna_replication
from dna.restriction import digest_dna, list_restriction_enzymes
from dna.reverse_complement import reverse_complement
from dna.statistics import basic_stats, melting_temp_estimate
from file_io.fastq import FastqParseError, compute_fastq_qc
from file_io.plugins_builtin import parse_auto
from file_io.structured import decompress_gzip_safe
from file_io.universal_import import process_upload_payload
from knowledge import (
    EVIDENCE_TYPE as KNOWLEDGE_EVIDENCE_TYPE,
    build_default_knowledge_graph,
    generate_biological_story,
    get_pathway,
    list_pathways,
)
from knowledge.learning import get_learning_quiz, get_learning_scenarios
from mutation.pipeline import analyze_mutation
from protein.codon_table import (
    get_all_amino_acids,
    get_all_codons,
    get_amino_acid_info,
    get_codon_info,
    get_genetic_code_grid,
)
from protein.codon_usage import codon_usage_table
from protein.genetic_codes import (
    get_genetic_code,
    get_genetic_code_label,
    list_genetic_codes,
    translate_dna_with_table,
)
from protein.motifs import get_protein_motif_presets, scan_protein_motifs
from protein.properties import analyze_protein_properties
from protein.translator import translate
from reporting.center import OptionalDependencyError, generate_report, import_sutra_zip
from reporting.export import (
    export_batch_summary_csv,
    export_comparison_json,
    export_comparison_text,
    export_sequence_detail_json,
    export_sequence_detail_text,
    export_analysis_zip,
    sanitize_filename,
)
from rna.ncrna import analyze_ncrna, list_ncrna_catalog
from rna.pipeline import central_dogma_analysis
from rna.splicing import analyze_splicing
from rna.transcription import normalize_dna_string
from stats.engine import (
    chi_square_contingency,
    compare_two_groups,
    correlation_matrix,
    describe_values,
    simple_linear_regression,
)
from stats.omics import explore_expression_matrix
from structure.bio_explain import explain_structure_part
from structure.contacts import compute_structure_contacts
from structure.editor import (
    StructureEditError,
    apply_structure_edits,
    calculate_angle,
    calculate_distance,
)
from structure.gif_export import (
    MAX_GIF_PAYLOAD_BYTES,
    GifExportError,
    GifExportUnavailableError,
    GifPayloadTooLargeError,
    assemble_gif_from_data_urls,
)
from structure.mapping import map_sequence_to_chain
from structure.parser import StructureParseError, parse_structure
from structure.process_models import get_process_animation
from structure.small_molecule import (
    SmallMoleculeParseError,
    detect_structure_format,
    parse_small_molecule,
)

# Configurable upload size guard (default 10 MB) to prevent unbounded memory use.
MAX_UPLOAD_BYTES = int(os.environ.get("SUTRA_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
_UPLOAD_CHUNK_SIZE = 65536


def _sanitize_upload_filename(filename: Optional[str], fallback: str = "upload") -> str:
    """Strip directory paths, null bytes, and control characters from upload names."""
    if not filename or not isinstance(filename, str):
        return fallback
    # Handle both POSIX and Windows separators regardless of host OS
    base = filename.replace("\\", "/").split("/")[-1]
    base = "".join(ch if (32 <= ord(ch) != 127) else "_" for ch in base)
    base = re.sub(r"\.\.+", "_", base).strip(" ._")
    return base[:120] if base else fallback


def _sanitize_fasta_error(exc: Exception, tmp_path: Path, upload_filename: Optional[str]) -> str:
    """Replace server temp paths in FASTA parse errors with sanitized upload filename."""
    safe_name = _sanitize_upload_filename(upload_filename, fallback="uploaded file")
    msg = str(exc).replace(str(tmp_path), safe_name)
    return re.sub(r"/tmp/[^\s,;)]+", safe_name, msg)


async def _read_upload_bounded(upload: UploadFile, max_bytes: Optional[int] = None) -> bytes:
    """Read an uploaded file up to max_bytes, raising HTTP 413 if exceeded."""
    limit = MAX_UPLOAD_BYTES if max_bytes is None else max_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            limit_mb = limit / (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file exceeds maximum allowed size ({limit_mb:.1f} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _safe_json_dumps(obj: Any, indent: int = 2) -> str:
    """Serialize JSON strictly rejecting NaN/Infinity values."""
    try:
        return json.dumps(obj, indent=indent, allow_nan=False)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Payload contains non-JSON-compliant numeric value (NaN/Infinity): {exc}",
        ) from exc


app = FastAPI(title="SUTRA API", version=SUTRA_VERSION)

_IMMUTABLE_CACHE_EXACT = frozenset({
    "/api/v1/codons",
    "/api/v1/amino-acids",
    "/api/v1/damage/catalog",
    "/api/v1/rna/ncrna/catalog",
    "/api/v1/dna/restriction/enzymes",
    "/api/v1/dna/motifs/presets",
    "/api/v1/protein/motifs/presets",
    "/api/v1/learning/scenarios",
    "/api/v1/learning/quiz",
    "/api/v1/db/providers",
})
_IMMUTABLE_CACHE_PREFIXES = (
    "/api/v1/biology/cells",
    "/api/v1/biology/organisms",
    "/api/v1/knowledge/pathways",
    "/api/v1/structure/process/",
)
_NO_STORE_PREFIXES = (
    "/api/v1/health",
    "/api/v1/history",
    "/api/v1/library",
    "/api/v1/projects",
    "/api/v1/jobs",
    "/api/v1/runs",
    "/api/v1/workflows/saved",
    "/api/v1/db/cache/stats",
)


_APP_SHELL_NO_CACHE_EXACT = frozenset({
    "/",
    "/index.html",
    "/styles.css",
    "/ui_gfx.js",
    "/app.js",
    "/sw.js",
    "/manifest.json",
    "/codon_data.json",
    "/icon.svg",
    "/icon-maskable.svg",
    "/favicon.ico",
})


def _select_cache_control(path: str, status_code: int) -> Optional[str]:
    if path in _APP_SHELL_NO_CACHE_EXACT:
        return "no-cache"
    if path.startswith(_NO_STORE_PREFIXES):
        return "no-store"
    if status_code == 200 and (
        path in _IMMUTABLE_CACHE_EXACT or path.startswith(_IMMUTABLE_CACHE_PREFIXES)
    ):
        return "public, max-age=3600"
    return None


class _PerfAndCacheHeadersMiddleware:
    """Lightweight pure-ASGI middleware for X-Process-Time-Ms and Cache-Control."""

    def __init__(self, asgi_app: Any) -> None:
        self.app = asgi_app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        path = scope.get("path", "")

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                headers = list(message.get("headers") or [])
                has_cc = any(k.lower() == b"cache-control" for k, _ in headers)
                headers.append((b"x-process-time-ms", f"{elapsed_ms:.2f}".encode("ascii")))
                if not has_cc:
                    cc = _select_cache_control(path, int(message.get("status", 200)))
                    if cc is not None:
                        headers.append((b"cache-control", cc.encode("ascii")))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)


def _serialize_json_bytes(obj: Any) -> bytes:
    """Serialize compact UTF-8 JSON bytes once for RAM-cached reference catalogs."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


@lru_cache(maxsize=1)
def _cached_codons_bytes() -> bytes:
    codons = get_all_codons()
    grid = get_genetic_code_grid()
    return _serialize_json_bytes({"total_codons": len(codons), "codons": codons, "grid": grid})


@lru_cache(maxsize=1)
def _cached_amino_acids_bytes() -> bytes:
    aas = get_all_amino_acids()
    return _serialize_json_bytes({"total_amino_acids": len(aas), "amino_acids": aas})


@lru_cache(maxsize=1)
def _cached_db_providers_bytes() -> bytes:
    return _serialize_json_bytes(get_provider_catalog())


@lru_cache(maxsize=1)
def _cached_damage_catalog_bytes() -> bytes:
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": DAMAGE_EVIDENCE_TYPE,
        "disclaimer": DAMAGE_DISCLAIMER,
        "damage_types": list_damage_catalog(),
        "repair_pathways": list_repair_catalog(),
    })


@lru_cache(maxsize=1)
def _cached_ncrna_catalog_bytes() -> bytes:
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": "curated_educational",
        "items": list_ncrna_catalog(),
    })


@lru_cache(maxsize=1)
def _cached_restriction_enzymes_bytes() -> bytes:
    items = list_restriction_enzymes()
    return _serialize_json_bytes({"enzyme_count": len(items), "enzymes": items})


@lru_cache(maxsize=1)
def _cached_dna_motif_presets_bytes() -> bytes:
    items = get_dna_motif_presets()
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": "curated_educational",
        "preset_count": len(items),
        "presets": items,
    })


@lru_cache(maxsize=1)
def _cached_protein_motif_presets_bytes() -> bytes:
    items = get_protein_motif_presets()
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": "heuristic_pattern_match — not functional validation",
        "preset_count": len(items),
        "presets": items,
    })


@lru_cache(maxsize=1)
def _cached_learning_scenarios_bytes() -> bytes:
    items = get_learning_scenarios()
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": "curated_educational",
        "count": len(items),
        "scenarios": items,
    })


@lru_cache(maxsize=1)
def _cached_learning_quiz_bytes() -> bytes:
    items = get_learning_quiz()
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": "curated_educational",
        "count": len(items),
        "questions": items,
    })


@lru_cache(maxsize=1)
def _cached_biology_cells_bytes() -> bytes:
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": BIOLOGY_EVIDENCE_TYPE,
        "items": list_cell_types(),
    })


@lru_cache(maxsize=16)
def _cached_biology_cell_detail_bytes(cell_type: str) -> bytes:
    return _serialize_json_bytes(get_cell_type(cell_type))


@lru_cache(maxsize=1)
def _cached_biology_organisms_bytes() -> bytes:
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": BIOLOGY_EVIDENCE_TYPE,
        "items": list_organisms(),
    })


@lru_cache(maxsize=32)
def _cached_biology_organism_detail_bytes(organism_id: str) -> bytes:
    return _serialize_json_bytes(get_organism(organism_id))


@lru_cache(maxsize=1)
def _cached_knowledge_pathways_bytes() -> bytes:
    return _serialize_json_bytes({
        "schema_version": "1.0",
        "evidence_type": KNOWLEDGE_EVIDENCE_TYPE,
        "items": list_pathways(),
    })


@lru_cache(maxsize=32)
def _cached_knowledge_pathway_detail_bytes(pathway_id: str) -> bytes:
    return _serialize_json_bytes(get_pathway(pathway_id))


@lru_cache(maxsize=128)
def _cached_structure_process_bytes(clean_key: str, molecule_type: Optional[str]) -> bytes:
    return _serialize_json_bytes(get_process_animation(clean_key, molecule_type=molecule_type))


# Allow requests from a local frontend dev server during development.
# Configurable via SUTRA_CORS_ORIGINS (comma-separated).
_cors_raw = os.environ.get("SUTRA_CORS_ORIGINS", "*").strip()
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(_PerfAndCacheHeadersMiddleware)


def _check_sqlite_wal() -> bool:
    """Return True when the default SQLite store is operating in WAL journal mode."""
    try:
        db_path = _db_store.get_default_store().db_path
        with sqlite3.connect(str(db_path), timeout=2.0) as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()
        return bool(mode and str(mode[0]).lower() == "wal")
    except Exception:
        return False


@app.get("/api/v1/health")
def health_check() -> dict:
    """Lightweight readiness endpoint confirming API, version, engines, and SQLite WAL."""
    return {
        "status": "ok",
        "service": "SUTRA API",
        "version": SUTRA_VERSION,
        "engine_packages": 16,
        "sqlite_wal": _check_sqlite_wal(),
    }


@app.post("/api/v1/analyze")
async def analyze_fasta(file: UploadFile = File(...)) -> dict:
    """Accept a FASTA file upload and return full analysis results.

    This delegates entirely to the existing engine: file_io.fasta.read_fasta,
    file_io.validation.validate_sequences, and core.batch.analyze_batch.
    No analysis logic is duplicated here.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    contents = await _read_upload_bounded(file)

    # read_fasta expects a file path, so write the upload to a temp file
    # rather than changing the engine's interface to accept raw bytes.
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        try:
            sequences = read_fasta(tmp_path)
        except FastaParseError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"FASTA parse error: {_sanitize_fasta_error(exc, tmp_path, file.filename)}",
            )

        validation = validate_sequences(sequences)
        if validation.has_errors():
            raise HTTPException(
                status_code=400,
                detail=f"Validation failed: {validation.summary()}",
            )

        batch = analyze_batch(sequences)

        return {
            "sequence_count": len(sequences),
            "validation_warnings": validation.warnings,
            "results": batch.summary_table(),
        }
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/api/v1/analyze/detail")
async def analyze_fasta_detail(file: UploadFile = File(...), sequence_id: str = Form(default=None)) -> dict:
    """Return full per-sequence detail: ORFs, translation, codon usage,
    composition, and reverse complement -- for one sequence in the file.

    If sequence_id is not provided, returns detail for the first sequence.
    Delegates entirely to the existing engine; no analysis logic is
    duplicated here.
    """

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    contents = await _read_upload_bounded(file)

    with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        try:
            sequences = read_fasta(tmp_path)
        except FastaParseError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"FASTA parse error: {_sanitize_fasta_error(exc, tmp_path, file.filename)}",
            )

        if sequence_id:
            matching = [s for s in sequences if s.id == sequence_id]
            if not matching:
                raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id}' not found in file.")
            seq = matching[0]
        else:
            seq = sequences[0]

        if seq.length == 0:
            raise HTTPException(status_code=400, detail=f"Sequence '{seq.id}' is empty.")
        invalid_chars = seq.invalid_characters()
        if invalid_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Sequence '{seq.id}' contains invalid character(s): {', '.join(sorted(invalid_chars))}.",
            )

        stats = basic_stats(seq)
        orfs = six_frame_orfs(seq.seq, min_length=1)
        ranked_orfs = rank_orfs_by_length(orfs)

        orf_list = [
            {
                "frame": orf.frame,
                "strand": orf.strand,
                "start": orf.start,
                "end": orf.end,
                "length": orf.length,
                "nt_sequence": orf.nt_sequence,
                "translation": translate(orf.nt_sequence),
            }
            for orf in ranked_orfs[:20]  # cap to top 20 to keep response manageable
        ]

        codon_usage = []
        if orfs:
            longest = ranked_orfs[0]
            codon_usage = codon_usage_table(longest.nt_sequence)

        return {
            "sequence_id": seq.id,
            "description": seq.description,
            "length": seq.length,
            "gc_percent": gc_content(seq),
            "at_percent": at_content(seq),
            "base_counts": stats["base_counts"],
            "ambiguous_base_count": stats["ambiguous_base_count"],
            "melting_temp_estimate": melting_temp_estimate(seq),
            "reverse_complement": reverse_complement(seq.seq),
            "orf_count": len(orfs),
            "orfs": orf_list,
            "codon_usage": codon_usage,
        }
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/api/v1/compare")
async def compare_sequences_endpoint(
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(None),
    sequence_id_a: str = Form(default=None),
    sequence_id_b: str = Form(default=None),
) -> dict:
    """Compare two sequences and return summary stats plus per-position detail.

    Supports two modes:
      1. Two separate files (file_a, file_b) -- compares the first
         sequence in each.
      2. One file (file_a) containing multiple sequences, with
         sequence_id_a and sequence_id_b selecting which two to compare.

    Positional (per-position match/mismatch) detail is only included
    when the compared region is 2000 positions or fewer, to keep the
    response a reasonable size. Summary statistics are always included
    regardless of length.

    Delegates entirely to the existing engine (comparison.sequence_compare);
    no comparison logic is duplicated here.
    """

    if not file_a.filename:
        raise HTTPException(status_code=400, detail="file_a is required.")

    contents_a = await _read_upload_bounded(file_a)
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
        tmp.write(contents_a)
        tmp_path_a = Path(tmp.name)

    tmp_path_b = None
    try:
        try:
            sequences_a = read_fasta(tmp_path_a)
        except FastaParseError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"FASTA parse error in file_a: {_sanitize_fasta_error(exc, tmp_path_a, file_a.filename)}",
            )

        if file_b is not None and file_b.filename:
            # Mode 1: two separate files
            contents_b = await _read_upload_bounded(file_b)
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
                tmp.write(contents_b)
                tmp_path_b = Path(tmp.name)
            try:
                sequences_b = read_fasta(tmp_path_b)
            except FastaParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"FASTA parse error in file_b: {_sanitize_fasta_error(exc, tmp_path_b, file_b.filename)}",
                )

            seq_a = sequences_a[0]
            seq_b = sequences_b[0]
        else:
            # Mode 2: one file, two sequence IDs
            if not sequence_id_a or not sequence_id_b:
                raise HTTPException(
                    status_code=400,
                    detail="Provide either file_b, or both sequence_id_a and sequence_id_b "
                           "to select two sequences from file_a.",
                )
            matching_a = [s for s in sequences_a if s.id == sequence_id_a]
            matching_b = [s for s in sequences_a if s.id == sequence_id_b]
            if not matching_a:
                raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id_a}' not found.")
            if not matching_b:
                raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id_b}' not found.")
            seq_a = matching_a[0]
            seq_b = matching_b[0]

        summary = compare_sequences(seq_a.seq, seq_b.seq)

        response = {
            "sequence_a_id": seq_a.id,
            "sequence_b_id": seq_b.id,
            "length_a": summary.length_a,
            "length_b": summary.length_b,
            "compared_length": summary.compared_length,
            "matches": summary.matches,
            "mismatches": summary.mismatches,
            "percent_identity": summary.percent_identity,
            "positional_detail_included": summary.compared_length <= 2000,
        }

        if summary.compared_length <= 2000:
            response["positional_matches"] = compare_sequences_positional(seq_a.seq, seq_b.seq)

        return response
    finally:
        tmp_path_a.unlink(missing_ok=True)
        if tmp_path_b is not None:
            tmp_path_b.unlink(missing_ok=True)


@app.get("/api/v1/codons")
def list_codons_endpoint() -> Response:
    """Return standard genetic code reference data for all 64 codons and 4x4 grid layout.

    Delegates entirely to protein.codon_table. No biological logic is duplicated here.
    """
    return Response(content=_cached_codons_bytes(), media_type="application/json")


@app.get("/api/v1/codons/{codon}")
def get_codon_endpoint(codon: str) -> dict:
    """Look up biological and chemical properties for a single 3-base codon.

    Supports both DNA ('ATG') and RNA ('AUG') notation, case-insensitively.
    """

    info = get_codon_info(codon)
    if not info:
        raise HTTPException(
            status_code=404,
            detail=f"Invalid codon '{codon}'. Must be a 3-base nucleotide triplet (e.g. ATG or AUG).",
        )
    return info


@app.get("/api/v1/amino-acids")
def list_amino_acids_endpoint() -> Response:
    """Return biochemical properties for all 20 standard proteinogenic amino acids.

    Delegates entirely to protein.codon_table.
    """
    return Response(content=_cached_amino_acids_bytes(), media_type="application/json")


@app.get("/api/v1/amino-acids/{identifier}")
def get_amino_acid_endpoint(identifier: str) -> dict:
    """Look up amino acid reference data by 1-letter code, 3-letter code, or name."""

    info = get_amino_acid_info(identifier)
    if not info:
        raise HTTPException(
            status_code=404,
            detail=f"Amino acid '{identifier}' not found. Provide a 1-letter code (e.g. 'M'), 3-letter code (e.g. 'Met'), or name.",
        )
    return info


# =========================================================================
# M-EXPORT: Reproducible Result Export Endpoints
# =========================================================================


@app.post("/api/v1/export/analysis/json")
def export_analysis_json_endpoint(payload: dict = Body(...)) -> Response:
    """Export already-computed sequence analysis detail as structured JSON."""

    if not payload or not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be a non-empty JSON object.")

    try:
        exported = export_sequence_detail_json(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    seq_id = payload.get("sequence_id", "sequence")
    filename = sanitize_filename(f"sutra_{seq_id}_analysis", default="sutra_analysis", extension=".json")
    content = _safe_json_dumps(exported, indent=2)

    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/export/analysis/text")
def export_analysis_text_endpoint(payload: dict = Body(...)) -> Response:
    """Export already-computed sequence analysis detail as human-readable text report."""

    if not payload or not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be a non-empty JSON object.")

    try:
        content = export_sequence_detail_text(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    seq_id = payload.get("sequence_id", "sequence")
    filename = sanitize_filename(f"sutra_{seq_id}_report", default="sutra_report", extension=".txt")

    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/export/batch/csv")
def export_batch_csv_endpoint(payload: Any = Body(...)) -> Response:
    """Export already-computed batch summary table as tabular CSV."""

    if isinstance(payload, dict) and "results" in payload:
        records = payload["results"]
    elif isinstance(payload, list):
        records = payload
    else:
        raise HTTPException(
            status_code=400,
            detail="Payload must be a list of sequence summary objects or an object containing 'results'.",
        )

    if not isinstance(records, list):
        raise HTTPException(status_code=400, detail="Batch records must be a list.")

    try:
        content = export_batch_summary_csv(records)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    filename = sanitize_filename("sutra_batch_summary", default="sutra_batch_summary", extension=".csv")

    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/export/compare/json")
def export_compare_json_endpoint(payload: dict = Body(...)) -> Response:
    """Export already-computed sequence comparison result as structured JSON."""

    if not payload or not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be a non-empty JSON object.")

    try:
        exported = export_comparison_json(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    seq_a = payload.get("sequence_a_id", "A")
    seq_b = payload.get("sequence_b_id", "B")
    filename = sanitize_filename(f"sutra_compare_{seq_a}_vs_{seq_b}", default="sutra_compare", extension=".json")
    content = _safe_json_dumps(exported, indent=2)

    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/export/compare/text")
def export_compare_text_endpoint(payload: dict = Body(...)) -> Response:
    """Export already-computed sequence comparison result as human-readable text report."""

    if not payload or not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be a non-empty JSON object.")

    try:
        content = export_comparison_text(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    seq_a = payload.get("sequence_a_id", "A")
    seq_b = payload.get("sequence_b_id", "B")
    filename = sanitize_filename(f"sutra_compare_{seq_a}_vs_{seq_b}", default="sutra_compare", extension=".txt")

    return Response(
        content=content,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/export/analysis/zip")
def export_analysis_zip_endpoint(payload: dict = Body(...)) -> Response:
    """Export sequence analysis, batch summary, comparison, and charts as a single ZIP bundle."""

    if not payload or not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Payload must be a non-empty JSON object.")

    detail = payload.get("detail")
    batch_results = payload.get("batch_results")
    comparison = payload.get("comparison")
    images = payload.get("images")

    try:
        zip_bytes = export_analysis_zip(
            detail=detail,
            batch_results=batch_results,
            comparison=comparison,
            client_images=images,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if detail and isinstance(detail, dict) and "sequence_id" in detail:
        seq_id = detail["sequence_id"]
        filename = sanitize_filename(f"sutra_{seq_id}_bundle", default="sutra_bundle", extension=".zip")
    elif comparison and isinstance(comparison, dict) and "sequence_a_id" in comparison:
        seq_a = comparison["sequence_a_id"]
        seq_b = comparison.get("sequence_b_id", "B")
        filename = sanitize_filename(f"sutra_compare_{seq_a}_vs_{seq_b}_bundle", default="sutra_bundle", extension=".zip")
    else:
        filename = sanitize_filename("sutra_analysis_bundle", default="sutra_bundle", extension=".zip")

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =========================================================================
# M-RNA: RNA Transcription & Central Dogma Endpoint
# =========================================================================


@app.post("/api/v1/rna/transcribe")
async def transcribe_rna_endpoint(
    file: UploadFile = File(None),
    sequence: str = Form(default=None),
    sequence_id: str = Form(default=None),
    strand: str = Form(default="coding"),
    reading_frame: int = Form(default=1),
    region_start: str = Form(default=None),
    region_end: str = Form(default=None),
    include_stop: bool = Form(default=False),
    stop_at_first_stop: bool = Form(default=True),
    genetic_code: int = Form(default=1),
) -> dict:
    """Transcribe DNA to RNA and translate to protein (Central Dogma).

    Accepts either a FASTA upload (`file`, optional `sequence_id`) or a
    raw DNA string (`sequence`). Delegates 100% of biological computation
    to `rna.pipeline.central_dogma_analysis`.
    """

    def _parse_optional_int(raw: str | None, field_name: str) -> int | None:
        if raw is None or raw.strip() == "":
            return None
        try:
            return int(raw.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"{field_name} must be an integer (1-based inclusive).",
            ) from exc

    parsed_start = _parse_optional_int(region_start, "region_start")
    parsed_end = _parse_optional_int(region_end, "region_end")

    tmp_path = None
    try:
        if file is not None and file.filename:
            contents = await _read_upload_bounded(file)
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
                tmp.write(contents)
                tmp_path = Path(tmp.name)

            try:
                sequences = read_fasta(tmp_path)
            except FastaParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"FASTA parse error: {_sanitize_fasta_error(exc, tmp_path, file.filename)}",
                )

            if sequence_id:
                matching = [s for s in sequences if s.id == sequence_id]
                if not matching:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Sequence '{sequence_id}' not found in file.",
                    )
                seq_obj = matching[0]
            else:
                seq_obj = sequences[0]

            dna_input = seq_obj.seq
            seq_id = seq_obj.id
            desc = seq_obj.description
            source_label = _sanitize_upload_filename(file.filename, fallback="upload.fasta")
        elif sequence is not None and sequence.strip():
            dna_input = sequence
            seq_id = (sequence_id or "INPUT").strip() or "INPUT"
            desc = "Direct DNA input"
            source_label = "direct-input"
        else:
            raise HTTPException(
                status_code=400,
                detail="Provide either a FASTA 'file' upload or a raw DNA 'sequence' string.",
            )

        try:
            return central_dogma_analysis(
                dna_sequence=dna_input,
                strand=strand,
                sequence_id=seq_id,
                description=desc,
                source=source_label,
                reading_frame=reading_frame,
                region_start=parsed_start,
                region_end=parsed_end,
                include_stop=include_stop,
                stop_at_first_stop=stop_at_first_stop,
                genetic_code=genetic_code,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# =========================================================================
# M-MUTATION-LAB: Mutation Consequence Endpoint
# =========================================================================


@app.post("/api/v1/mutation/analyze")
async def analyze_mutation_endpoint(
    mode: str = Form(default="edit"),
    wt_file: UploadFile = File(None),
    wt_sequence: str = Form(default=None),
    wt_sequence_id: str = Form(default=None),
    mut_file: UploadFile = File(None),
    mut_sequence: str = Form(default=None),
    mut_sequence_id: str = Form(default=None),
    strand: str = Form(default="coding"),
    reading_frame: int = Form(default=1),
    region_start: str = Form(default=None),
    region_end: str = Form(default=None),
    edit_type: str = Form(default=None),
    edit_position: str = Form(default=None),
    ref_bases: str = Form(default=None),
    alt_bases: str = Form(default=None),
    delete_length: str = Form(default="1"),
    genetic_code: int = Form(default=1),
) -> dict:
    """Analyze DNA -> mRNA -> Protein consequence of a mutation or WT/MUT pair.

    Delegates 100% of biological computation to `mutation.pipeline.analyze_mutation`.
    """

    def _parse_opt_int(raw: str | None, name: str) -> int | None:
        if raw is None or raw.strip() == "":
            return None
        try:
            return int(raw.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{name} must be an integer.") from exc

    parsed_start = _parse_opt_int(region_start, "region_start")
    parsed_end = _parse_opt_int(region_end, "region_end")
    parsed_pos = _parse_opt_int(edit_position, "edit_position")
    parsed_del_len = _parse_opt_int(delete_length, "delete_length")
    if parsed_del_len is None:
        parsed_del_len = 1

    tmp_paths: list[Path] = []
    try:
        async def _load_fasta_seq(upload: UploadFile, desired_id: str | None, label: str):
            contents = await _read_upload_bounded(upload)
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
                tmp.write(contents)
                tpath = Path(tmp.name)
            tmp_paths.append(tpath)
            try:
                seqs = read_fasta(tpath)
            except FastaParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"FASTA parse error in {label}: {_sanitize_fasta_error(exc, tpath, upload.filename)}",
                )
            if desired_id:
                match = [s for s in seqs if s.id == desired_id]
                if not match:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Sequence '{desired_id}' not found in {label}.",
                    )
                return match[0]
            return seqs[0]

        if wt_file is not None and wt_file.filename:
            wt_obj = await _load_fasta_seq(wt_file, wt_sequence_id, "wt_file")
            wt_dna = wt_obj.seq
            wt_id = wt_obj.id
            source_label = _sanitize_upload_filename(wt_file.filename, fallback="wildtype.fasta")
        elif wt_sequence is not None and wt_sequence.strip():
            wt_dna = wt_sequence
            wt_id = (wt_sequence_id or "WILDTYPE").strip() or "WILDTYPE"
            source_label = "direct-input"
        else:
            raise HTTPException(
                status_code=400,
                detail="Provide either 'wt_file' (FASTA upload) or 'wt_sequence' (raw DNA).",
            )

        mut_dna = None
        mut_id = (mut_sequence_id or "MUTANT").strip() or "MUTANT"
        if mode.strip().lower() == "pair":
            if mut_file is not None and mut_file.filename:
                mut_obj = await _load_fasta_seq(mut_file, mut_sequence_id, "mut_file")
                mut_dna = mut_obj.seq
                mut_id = mut_obj.id
            elif mut_sequence is not None and mut_sequence.strip():
                mut_dna = mut_sequence
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Pair mode requires either 'mut_file' or 'mut_sequence'.",
                )

        try:
            return analyze_mutation(
                wt_sequence=wt_dna,
                mode=mode,
                strand=strand,
                reading_frame=reading_frame,
                region_start=parsed_start,
                region_end=parsed_end,
                wt_sequence_id=wt_id,
                mut_sequence_id=mut_id,
                source=source_label,
                edit_type=edit_type,
                edit_position=parsed_pos,
                alt_bases=alt_bases,
                ref_bases=ref_bases,
                delete_length=parsed_del_len,
                mut_sequence=mut_dna,
                genetic_code=genetic_code,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    finally:
        for p in tmp_paths:
            p.unlink(missing_ok=True)


# =========================================================================
# M-PROTEIN-CHEMISTRY: Protein Physicochemical Analysis Endpoint
# =========================================================================


@app.post("/api/v1/protein/analyze")
async def analyze_protein_endpoint(
    file: UploadFile = File(None),
    sequence: str = Form(default=None),
    dna_sequence: str = Form(default=None),
    sequence_id: str = Form(default=None),
    window_size: str = Form(default="9"),
    ph: str = Form(default="7.4"),
    allow_ambiguous: bool = Form(default=True),
    strip_trailing_stop: bool = Form(default=True),
    translate_dna: bool = Form(default=False),
    genetic_code: int = Form(default=1),
) -> dict:
    """Analyze physicochemical properties of a protein sequence.

    Accepts one of:
      1. FASTA upload (`file`, optional `sequence_id`).
      2. Raw protein sequence (`sequence`).
      3. Raw DNA sequence (`dna_sequence`, auto-translated via NCBI Table 1).
         If `translate_dna=True` with `file` or `sequence`, translates input DNA
         before running protein property analysis.
    """

    try:
        get_genetic_code(genetic_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        parsed_window = int(window_size.strip()) if window_size and window_size.strip() else 9
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="window_size must be an integer.") from exc

    try:
        parsed_ph = float(ph.strip()) if ph and ph.strip() else 7.4
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="ph must be a number between 0 and 14.") from exc
    if not math.isfinite(parsed_ph):
        raise HTTPException(status_code=400, detail="ph must be a finite number between 0 and 14.")

    def _translate_or_400(raw_dna: str) -> str:
        cleaned = normalize_dna_string(raw_dna)
        if not cleaned:
            raise HTTPException(status_code=400, detail="DNA sequence is empty.")
        invalid = sorted({b for b in cleaned if b not in VALID_DNA_CHARACTERS})
        if invalid:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid DNA character(s) for translation: {', '.join(invalid)}.",
            )
        translated = translate_dna_with_table(cleaned, genetic_code=genetic_code, include_stop=False)
        if not translated:
            raise HTTPException(
                status_code=400,
                detail="Translated protein sequence is empty (input too short or starts with stop codon).",
            )
        return translated

    tmp_path = None
    try:
        desc = ""
        source_label = "direct-input"
        seq_id = (sequence_id or "PROTEIN").strip() or "PROTEIN"

        if file is not None and file.filename:
            contents = await _read_upload_bounded(file)
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
                tmp.write(contents)
                tmp_path = Path(tmp.name)
            try:
                sequences = read_fasta(tmp_path)
            except FastaParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"FASTA parse error: {_sanitize_fasta_error(exc, tmp_path, file.filename)}",
                )

            if sequence_id:
                matching = [s for s in sequences if s.id == sequence_id]
                if not matching:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Sequence '{sequence_id}' not found in file.",
                    )
                seq_obj = matching[0]
            else:
                seq_obj = sequences[0]

            seq_id = seq_obj.id
            desc = seq_obj.description
            safe_name = _sanitize_upload_filename(file.filename, fallback="protein.fasta")
            source_label = safe_name
            if translate_dna:
                protein_input = _translate_or_400(seq_obj.seq)
                source_label = f"{safe_name} (translated DNA)"
            else:
                protein_input = seq_obj.seq
        elif dna_sequence is not None and dna_sequence.strip():
            protein_input = _translate_or_400(dna_sequence)
            source_label = "translated-dna"
            desc = f"Auto-translated from DNA input ({get_genetic_code_label(genetic_code)})"
        elif sequence is not None and sequence.strip():
            if translate_dna:
                protein_input = _translate_or_400(sequence)
                source_label = "translated-dna"
                desc = f"Auto-translated from DNA input ({get_genetic_code_label(genetic_code)})"
            else:
                protein_input = sequence
        else:
            raise HTTPException(
                status_code=400,
                detail="Provide a protein FASTA 'file', raw protein 'sequence', or raw 'dna_sequence'.",
            )

        try:
            return analyze_protein_properties(
                sequence=protein_input,
                sequence_id=seq_id,
                description=desc,
                source=source_label,
                window_size=parsed_window,
                ph=parsed_ph,
                allow_ambiguous=allow_ambiguous,
                strip_trailing_stop=strip_trailing_stop,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


# =========================================================================
# M-ALIGNMENT: True Gapped Pairwise Sequence Alignment Endpoint
# =========================================================================


@app.post("/api/v1/align")
async def align_sequences_endpoint(
    file_a: UploadFile = File(None),
    file_b: UploadFile = File(None),
    sequence_id_a: str = Form(default=None),
    sequence_id_b: str = Form(default=None),
    sequence_a: str = Form(default=None),
    sequence_b: str = Form(default=None),
    mode: str = Form(default="global"),
    match_score: str = Form(default="2"),
    mismatch_score: str = Form(default="-1"),
    gap_open: str = Form(default="-5"),
    gap_extend: str = Form(default="-1"),
) -> dict:
    """Perform gapped pairwise alignment (Needleman-Wunsch or Smith-Waterman).

    Supports three input modes:
      1. Two separate FASTA files (file_a, file_b).
      2. One multi-FASTA file (file_a) with sequence_id_a and sequence_id_b.
      3. Raw sequence pair (sequence_a, sequence_b).

    Existing `/api/v1/compare` remains untouched for positional overlap comparison.
    """

    def _parse_float(raw: str, name: str) -> float:
        try:
            val = float(raw.strip())
        except (ValueError, AttributeError) as exc:
            raise HTTPException(status_code=400, detail=f"{name} must be a valid number.") from exc
        if not math.isfinite(val):
            raise HTTPException(status_code=400, detail=f"{name} must be a finite number.")
        return val

    parsed_match = _parse_float(match_score, "match_score")
    parsed_mismatch = _parse_float(mismatch_score, "mismatch_score")
    parsed_gap_open = _parse_float(gap_open, "gap_open")
    parsed_gap_extend = _parse_float(gap_extend, "gap_extend")

    tmp_paths: list[Path] = []
    try:
        async def _load_fasta(upload: UploadFile, label: str):
            contents = await _read_upload_bounded(upload)
            with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
                tmp.write(contents)
                tpath = Path(tmp.name)
            tmp_paths.append(tpath)
            try:
                return read_fasta(tpath)
            except FastaParseError as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"FASTA parse error in {label}: {_sanitize_fasta_error(exc, tpath, upload.filename)}",
                )

        if file_a is not None and file_a.filename:
            seqs_a = await _load_fasta(file_a, "file_a")
            if file_b is not None and file_b.filename:
                seqs_b = await _load_fasta(file_b, "file_b")
                seq_a_obj = seqs_a[0]
                seq_b_obj = seqs_b[0]
            else:
                if not sequence_id_a or not sequence_id_b:
                    raise HTTPException(
                        status_code=400,
                        detail="Provide either file_b, or both sequence_id_a and sequence_id_b "
                               "to select two sequences from file_a.",
                    )
                match_a = [s for s in seqs_a if s.id == sequence_id_a]
                match_b = [s for s in seqs_a if s.id == sequence_id_b]
                if not match_a:
                    raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id_a}' not found.")
                if not match_b:
                    raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id_b}' not found.")
                seq_a_obj = match_a[0]
                seq_b_obj = match_b[0]
            raw_a, id_a = seq_a_obj.seq, seq_a_obj.id
            raw_b, id_b = seq_b_obj.seq, seq_b_obj.id
        elif sequence_a is not None and sequence_b is not None and sequence_a.strip() and sequence_b.strip():
            raw_a = sequence_a
            raw_b = sequence_b
            id_a = (sequence_id_a or "SEQ_A").strip() or "SEQ_A"
            id_b = (sequence_id_b or "SEQ_B").strip() or "SEQ_B"
        else:
            raise HTTPException(
                status_code=400,
                detail="Provide two FASTA files (file_a, file_b), one multi-FASTA with sequence_id_a/sequence_id_b, or raw sequence_a/sequence_b.",
            )

        try:
            return align_sequences(
                seq_a=raw_a,
                seq_b=raw_b,
                mode=mode,
                match_score=parsed_match,
                mismatch_score=parsed_mismatch,
                gap_open=parsed_gap_open,
                gap_extend=parsed_gap_extend,
                sequence_a_id=id_a,
                sequence_b_id=id_b,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    finally:
        for p in tmp_paths:
            p.unlink(missing_ok=True)


@app.get("/api/v1/genetic-codes")
def list_genetic_codes_endpoint() -> dict:
    """Return metadata for supported NCBI genetic code translation tables (1, 2, 11)."""

    tables = list_genetic_codes()
    return {"total_tables": len(tables), "tables": tables}


# =========================================================================
# M-STRUCTURE-3D: PDB / mmCIF Parsing & Sequence-to-Structure Mapping
# =========================================================================


_SYNTHETIC_DNA_SAMPLE_PDB = """HEADER    SYNTHETIC DNA TEST FIXTURE              01-JAN-26   SDNA
TITLE     SYNTHETIC MINIMAL DNA DUPLEX SNIPPET (NON-EXPERIMENTAL TEST FIXTURE)
REMARK   1 Synthetic coordinates generated solely for offline SŪTRA UI/test demos.
ATOM      1  P    DA A   1       0.000   0.000   0.000  1.00 10.00           P
ATOM      2  O5'  DA A   1       1.400   0.200   0.400  1.00 10.00           O
ATOM      3  C4'  DA A   1       2.500   0.800   0.900  1.00 10.00           C
ATOM      4  C3'  DA A   1       3.600   0.100   1.600  1.00 10.00           C
ATOM      5  P    DT A   2       4.800   0.800   2.500  1.00 10.00           P
ATOM      6  O5'  DT A   2       5.600   1.500   3.400  1.00 10.00           O
ATOM      7  C4'  DT A   2       6.500   2.100   4.100  1.00 10.00           C
ATOM      8  C3'  DT A   2       7.400   1.400   5.000  1.00 10.00           C
ATOM      9  P    DG A   3       8.400   2.200   5.900  1.00 10.00           P
ATOM     10  O5'  DG A   3       9.200   2.800   6.700  1.00 10.00           O
ATOM     11  C4'  DG A   3      10.100   3.400   7.500  1.00 10.00           C
ATOM     12  C3'  DG A   3      10.900   2.700   8.400  1.00 10.00           C
ATOM     13  P    DC A   4      11.800   3.400   9.300  1.00 10.00           P
ATOM     14  O5'  DC A   4      12.600   4.100  10.100  1.00 10.00           O
ATOM     15  C4'  DC A   4      13.400   4.700  10.900  1.00 10.00           C
ATOM     16  C3'  DC A   4      14.300   4.000  11.800  1.00 10.00           C
ATOM     17  P    DG B   1      13.400   0.500  11.200  1.00 10.00           P
ATOM     18  O5'  DG B   1      12.500   0.000  10.200  1.00 10.00           O
ATOM     19  C4'  DG B   1      11.600  -0.600   9.400  1.00 10.00           C
ATOM     20  C3'  DG B   1      10.700   0.100   8.500  1.00 10.00           C
ATOM     21  P    DC B   2       9.700  -0.500   7.600  1.00 10.00           P
ATOM     22  O5'  DC B   2       8.800  -1.100   6.700  1.00 10.00           O
ATOM     23  C4'  DC B   2       7.900  -1.700   5.800  1.00 10.00           C
ATOM     24  C3'  DC B   2       7.000  -1.000   4.900  1.00 10.00           C
ATOM     25  P    DA B   3       6.000  -1.600   4.000  1.00 10.00           P
ATOM     26  O5'  DA B   3       5.100  -2.200   3.100  1.00 10.00           O
ATOM     27  C4'  DA B   3       4.200  -2.800   2.200  1.00 10.00           C
ATOM     28  C3'  DA B   3       3.300  -2.100   1.300  1.00 10.00           C
ATOM     29  P    DT B   4       2.300  -2.700   0.400  1.00 10.00           P
ATOM     30  O5'  DT B   4       1.400  -3.300  -0.400  1.00 10.00           O
ATOM     31  C4'  DT B   4       0.500  -3.900  -1.200  1.00 10.00           C
ATOM     32  C3'  DT B   4      -0.400  -3.200  -2.100  1.00 10.00           C
HETATM   33  MG   MG A 101       6.200   0.200   4.500  1.00 15.00          MG
HETATM   34  O   HOH A 201       2.100   2.500   1.200  1.00 20.00           O
END
"""

_SYNTHETIC_RNA_SAMPLE_PDB = """HEADER    SYNTHETIC RNA TEST FIXTURE              01-JAN-26   SRNA
TITLE     SYNTHETIC MINIMAL RNA SNIPPET (NON-EXPERIMENTAL TEST FIXTURE)
REMARK   1 Synthetic coordinates generated solely for offline SŪTRA UI/test demos.
ATOM      1  P     A A   1       0.000   0.000   0.000  1.00 12.00           P
ATOM      2  O5'   A A   1       1.300   0.300   0.500  1.00 12.00           O
ATOM      3  C4'   A A   1       2.400   0.900   1.100  1.00 12.00           C
ATOM      4  C3'   A A   1       3.500   0.200   1.800  1.00 12.00           C
ATOM      5  O2'   A A   1       4.100  -0.800   1.000  1.00 12.00           O
ATOM      6  P     U A   2       4.700   1.100   2.700  1.00 12.00           P
ATOM      7  O5'   U A   2       5.600   1.800   3.600  1.00 12.00           O
ATOM      8  C4'   U A   2       6.500   2.400   4.400  1.00 12.00           C
ATOM      9  C3'   U A   2       7.400   1.700   5.300  1.00 12.00           C
ATOM     10  O2'   U A   2       8.000   0.700   4.500  1.00 12.00           O
ATOM     11  P     G A   3       8.500   2.500   6.200  1.00 12.00           P
ATOM     12  O5'   G A   3       9.300   3.200   7.000  1.00 12.00           O
ATOM     13  C4'   G A   3      10.200   3.800   7.800  1.00 12.00           C
ATOM     14  C3'   G A   3      11.000   3.100   8.700  1.00 12.00           C
ATOM     15  O2'   G A   3      11.600   2.100   7.900  1.00 12.00           O
ATOM     16  P     C A   4      12.100   3.800   9.600  1.00 12.00           P
ATOM     17  O5'   C A   4      12.900   4.500  10.400  1.00 12.00           O
ATOM     18  C4'   C A   4      13.700   5.100  11.200  1.00 12.00           C
ATOM     19  C3'   C A   4      14.600   4.400  12.100  1.00 12.00           C
ATOM     20  O2'   C A   4      15.200   3.400  11.300  1.00 12.00           O
HETATM   21  O   HOH A 201       3.200   2.600   2.100  1.00 22.00           O
END
"""

_SYNTHETIC_SMALL_MOL_SDF = """Aspirin-Synthetic-Fixture
  SUTRA   3D Synthetic Test Fixture (non-experimental)

 13 13  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.3900    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.0850    1.2040    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.3900    2.4080    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.0000    2.4080    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -0.6950    1.2040    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.1300   -1.2800    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.5300   -2.3400    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    3.4700   -1.2200    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
   -0.7200   -1.1800    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
   -2.0800   -1.1500    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -2.6800   -0.0900    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
   -2.7500   -2.4900    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  2  0  0  0  0
  2  3  1  0  0  0  0
  3  4  2  0  0  0  0
  4  5  1  0  0  0  0
  5  6  2  0  0  0  0
  6  1  1  0  0  0  0
  2  7  1  0  0  0  0
  7  8  2  0  0  0  0
  7  9  1  0  0  0  0
  1 10  1  0  0  0  0
 10 11  1  0  0  0  0
 11 12  2  0  0  0  0
 11 13  1  0  0  0  0
M  END
> <NOTE>
Synthetic minimal aspirin-like heavy-atom test fixture (not experimentally solved).

$$$$
"""


class StructureEditRequest(BaseModel):
    content: str
    format: str = "auto"
    source_label: str = "direct-input"
    remove_waters: bool = False
    remove_ligands: Optional[list[str]] = None
    remove_all_hetatm: bool = False
    keep_chains: Optional[list[str]] = None
    rename_chains: Optional[dict[str, str]] = None
    annotations: Optional[list[dict[str, Any]]] = None


class StructureMeasureRequest(BaseModel):
    atom_a: dict[str, Any]
    atom_b: dict[str, Any]
    atom_c: Optional[dict[str, Any]] = None


class StructureExplainRequest(BaseModel):
    resname: str
    chain: str = "A"
    resseq: Optional[int] = None
    icode: str = ""
    element: str = ""
    atom_name: str = ""
    record_type: str = "ATOM"
    molecule_type: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None
    partner_disulfides: Optional[list[dict[str, Any]]] = None
    nearby_atoms: Optional[list[dict[str, Any]]] = None
    neighbor_gap: Optional[dict[str, Any]] = None
    uniprot_features: Optional[list[dict[str, Any]]] = None
    sequence_offset: int = 0
    uniprot_accession: Optional[str] = None


@app.get("/api/v1/structure/sample")
def get_sample_structure_endpoint() -> dict:
    """Return the bundled synthetic mini PDB fixture for offline demos/tests."""
    sample_path = Path(__file__).resolve().parent.parent / "sample_data" / "sample_insulin_b_chain_mini.pdb"
    if not sample_path.is_file():
        raise HTTPException(status_code=404, detail="Sample structure fixture not found.")
    return {
        "filename": sample_path.name,
        "format": "pdb",
        "is_synthetic_fixture": True,
        "note": "Minimal synthetic test fixture (non-experimental coordinates) for offline verification.",
        "content": sample_path.read_text(encoding="utf-8"),
    }


@app.get("/api/v1/structure/samples")
def get_structure_samples_endpoint() -> dict:
    """Return minimal offline synthetic fixtures for Protein, DNA, RNA, and Small Molecule."""
    sample_path = Path(__file__).resolve().parent.parent / "sample_data" / "sample_insulin_b_chain_mini.pdb"
    prot_content = sample_path.read_text(encoding="utf-8") if sample_path.is_file() else ""
    return {
        "samples": [
            {
                "id": "protein_mini",
                "label": "Protein / Ligand (Synthetic Fixture)",
                "molecule_type": "protein",
                "format": "pdb",
                "filename": "sample_insulin_b_chain_mini.pdb",
                "is_synthetic_fixture": True,
                "note": "Synthetic minimal protein/ligand fixture (non-experimental).",
                "content": prot_content,
            },
            {
                "id": "dna_mini",
                "label": "DNA Duplex (Synthetic Fixture)",
                "molecule_type": "dna",
                "format": "pdb",
                "filename": "synthetic_dna_duplex.pdb",
                "is_synthetic_fixture": True,
                "note": "Synthetic minimal 4-bp DNA snippet (non-experimental). For live experimental DNA, try PDB 1BNA.",
                "content": _SYNTHETIC_DNA_SAMPLE_PDB,
            },
            {
                "id": "rna_mini",
                "label": "RNA Snippet (Synthetic Fixture)",
                "molecule_type": "rna",
                "format": "pdb",
                "filename": "synthetic_rna_snippet.pdb",
                "is_synthetic_fixture": True,
                "note": "Synthetic minimal 4-nt RNA snippet with 2'-OH (non-experimental). For live experimental tRNA, try PDB 1EHZ.",
                "content": _SYNTHETIC_RNA_SAMPLE_PDB,
            },
            {
                "id": "small_mol_sdf",
                "label": "Small Molecule SDF (Synthetic Fixture)",
                "molecule_type": "small_molecule",
                "format": "sdf",
                "filename": "synthetic_aspirin_fixture.sdf",
                "is_synthetic_fixture": True,
                "note": "Synthetic minimal aspirin-like heavy-atom SDF (non-experimental). For live data, search 'aspirin' in PubChem.",
                "content": _SYNTHETIC_SMALL_MOL_SDF,
            },
        ],
        "live_pdb_hints": [
            {"pdb_id": "4INS", "label": "4INS (Insulin)"},
            {"pdb_id": "1BNA", "label": "1BNA (B-DNA)"},
            {"pdb_id": "1EHZ", "label": "1EHZ (tRNA)"},
            {"pdb_id": "1TUP", "label": "1TUP (p53–DNA complex)"},
        ],
    }


@app.post("/api/v1/structure/parse")
async def parse_structure_endpoint(
    file: UploadFile = File(None),
    content: str = Form(default=None),
    format: str = Form(default="auto"),
    infer_disulfides: bool = Form(default=True),
) -> dict:
    """Parse PDB, mmCIF, SDF, MOL, MOL2, or XYZ structure input into structured metadata."""

    source_label = "direct-input"
    raw_text = ""
    fmt_hint = (format or "auto").strip().lower()

    if file is not None and file.filename:
        raw_bytes = await _read_upload_bounded(file)
        if b"\x00" in raw_bytes:
            raise HTTPException(status_code=400, detail="Structure file contains null bytes.")
        try:
            raw_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Structure file is not valid UTF-8 text.") from exc
        source_label = _sanitize_upload_filename(file.filename, fallback="structure.pdb")
    elif content is not None and content.strip():
        raw_text = content
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide either a structure 'file' upload (PDB/mmCIF/SDF/MOL/MOL2/XYZ) or raw structure 'content'.",
        )

    detected = detect_structure_format(raw_text, source_label) if fmt_hint in ("", "auto") else fmt_hint
    if detected in ("sdf", "sd", "mol", "mol2", "xyz"):
        try:
            return parse_small_molecule(raw_text, fmt=detected, source_label=source_label)
        except SmallMoleculeParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    try:
        info = parse_structure(
            raw_text,
            fmt=detected if detected in ("pdb", "ent", "cif", "mmcif") else "auto",
            source_label=source_label,
            infer_disulfides=infer_disulfides,
        )
        return info.to_dict()
    except StructureParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/structure/edit")
def edit_structure_endpoint(req: StructureEditRequest) -> dict:
    """Apply non-destructive edits and return new coordinate text + re-parsed metadata."""

    try:
        return apply_structure_edits(
            text=req.content,
            fmt=req.format,
            source_label=req.source_label,
            remove_waters=req.remove_waters,
            remove_ligands=req.remove_ligands,
            remove_all_hetatm=req.remove_all_hetatm,
            keep_chains=req.keep_chains,
            rename_chains=req.rename_chains,
            annotations=req.annotations,
        )
    except (StructureEditError, StructureParseError, SmallMoleculeParseError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/structure/measure")
def measure_structure_endpoint(req: StructureMeasureRequest) -> dict:
    """Compute distance (2 atoms, Å) or angle (3 atoms, degrees)."""

    try:
        out: dict[str, Any] = {"distance": calculate_distance(req.atom_a, req.atom_b)}
        if req.atom_c is not None:
            out["angle"] = calculate_angle(req.atom_a, req.atom_b, req.atom_c)
        return out
    except (StructureEditError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/v1/structure/explain")
def explain_structure_endpoint(req: StructureExplainRequest) -> dict:
    """Return structured, evidence-labeled biological explanation for a clicked 3D part."""

    return explain_structure_part(
        resname=req.resname,
        chain=req.chain,
        resseq=req.resseq,
        icode=req.icode,
        element=req.element,
        atom_name=req.atom_name,
        record_type=req.record_type,
        molecule_type=req.molecule_type,
        x=req.x,
        y=req.y,
        z=req.z,
        partner_disulfides=req.partner_disulfides,
        nearby_atoms=req.nearby_atoms,
        neighbor_gap=req.neighbor_gap,
        uniprot_features=req.uniprot_features,
        sequence_offset=req.sequence_offset,
        uniprot_accession=req.uniprot_accession,
    )


@app.post("/api/v1/structure/export-gif")
async def export_structure_gif_endpoint(request: Request) -> Response:
    """Assemble validated PNG data-URL frames into a bounded animated GIF."""

    cl_header = request.headers.get("content-length")
    if cl_header:
        try:
            if int(cl_header) > MAX_GIF_PAYLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"GIF request payload exceeds {MAX_GIF_PAYLOAD_BYTES // (1024 * 1024)} MB limit.",
                )
        except ValueError:
            pass

    raw_body = await request.body()
    if len(raw_body) > MAX_GIF_PAYLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"GIF request payload exceeds {MAX_GIF_PAYLOAD_BYTES // (1024 * 1024)} MB limit.",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid UTF-8 JSON.") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object.")

    frames = payload.get("frames")
    duration_ms = payload.get("duration_ms", 120)
    loop = payload.get("loop", 0)
    raw_name = payload.get("filename", "sutra_animation.gif")
    safe_base = _sanitize_upload_filename(str(raw_name), fallback="sutra_animation.gif")
    safe_base = re.sub(r"[^A-Za-z0-9_.-]", "_", safe_base)
    if not safe_base.lower().endswith(".gif"):
        safe_base = f"{safe_base}.gif"

    try:
        gif_bytes = assemble_gif_from_data_urls(
            frames=frames,
            duration_ms=duration_ms,
            loop=loop,
        )
    except GifExportUnavailableError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except GifPayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except GifExportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return Response(
        content=gif_bytes,
        media_type="image/gif",
        headers={"Content-Disposition": f'attachment; filename="{safe_base}"'},
    )


@app.get("/api/v1/structure/process/{entity_key}")
def get_structure_process_endpoint(
    entity_key: str,
    molecule_type: Optional[str] = None,
) -> Response:
    """Return a conceptual step-by-step biological process timeline for an entity."""

    clean_key = (entity_key or "").strip()
    if not clean_key or len(clean_key) > 32:
        raise HTTPException(status_code=400, detail="entity_key must be 1..32 characters.")
    norm_mol = molecule_type.strip().lower() if molecule_type else None
    return Response(
        content=_cached_structure_process_bytes(clean_key, norm_mol),
        media_type="application/json",
    )


@app.post("/api/v1/structure/map-sequence")
async def map_sequence_to_structure_endpoint(
    protein_sequence: str = Form(...),
    chain_id: str = Form(default=None),
    sequence_id: str = Form(default="QUERY"),
    file: UploadFile = File(None),
    content: str = Form(default=None),
    format: str = Form(default="auto"),
) -> dict:
    """Align a protein sequence onto a chosen structure chain and return residue mapping."""

    source_label = "direct-input"
    raw_text = ""
    fmt_hint = (format or "auto").strip().lower()

    if file is not None and file.filename:
        raw_bytes = await _read_upload_bounded(file)
        if b"\x00" in raw_bytes:
            raise HTTPException(status_code=400, detail="Structure file contains null bytes.")
        try:
            raw_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Structure file is not valid UTF-8 text.") from exc
        source_label = _sanitize_upload_filename(file.filename, fallback="structure.pdb")
        if fmt_hint == "auto":
            suffix = Path(source_label).suffix.lower()
            if suffix in (".cif", ".mmcif"):
                fmt_hint = "mmcif"
            elif suffix in (".pdb", ".ent"):
                fmt_hint = "pdb"
    elif content is not None and content.strip():
        raw_text = content
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide either a PDB/mmCIF 'file' upload or raw structure 'content'.",
        )

    try:
        structure = parse_structure(raw_text, fmt=fmt_hint, source_label=source_label)
        return map_sequence_to_chain(
            protein_sequence=protein_sequence,
            structure=structure,
            chain_id=(chain_id.strip() if chain_id and chain_id.strip() else None),
            sequence_id=(sequence_id.strip() if sequence_id and sequence_id.strip() else "QUERY"),
        )
    except (StructureParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# =========================================================================
# M-DATABASES: Biological Database Integration Layer (NCBI / UniProt / PDB)
# =========================================================================


def _db_error_to_http(exc: Exception) -> HTTPException:

    if isinstance(exc, DatabaseValidationError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, DatabaseNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, DatabaseRateLimitError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, DatabaseTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


def _get_db_transport():
    """Hook for deterministic offline HTTP testing via monkeypatching."""
    return None


class DatabaseFetchRequest(BaseModel):
    provider: str
    query_or_accession: str
    facets: Optional[list[str]] = None
    force_refresh: bool = False
    save_to_library: bool = True


class UniversalSearchRequest(BaseModel):
    query: str
    target: str = "all"
    max_results_per_provider: int = 5
    timeout_seconds: float = 6.0


def _db_validation_response(provider_id: str, raw_query: str, exc: Exception) -> Response:
    """Return HTTP 400 with backward-compatible string ``detail`` plus smart ``suggestion``."""

    suggestion_info = suggest_provider_for_invalid_query(provider_id, raw_query)
    content: dict[str, Any] = {"detail": str(exc)}
    if suggestion_info:
        content["suggestion"] = suggestion_info["message"]
        content["suggestion_meta"] = suggestion_info
    return JSONResponse(status_code=400, content=content)


class LibraryExportZipRequest(BaseModel):
    dataset_ids: list[str]


def _extract_library_payload(provider_id: str, result: dict[str, Any]) -> tuple[str, str, str, dict[str, Any]]:
    """Return (data_type, content_text, format, metadata) for saving a DB fetch into Data Library."""
    norm = result.get("normalized") if isinstance(result.get("normalized"), dict) else {}
    prov = result.get("provenance") if isinstance(result.get("provenance"), dict) else {}
    data_type = str(result.get("data_type") or "other").lower()
    if provider_id == "ncbi" and data_type == "other":
        mol = (result.get("molecule_type") or norm.get("molecule_type") or "").lower()
        data_type = "protein" if mol == "protein" else "dna"

    # Prefer usable native format text when present so UI "Open in..." works seamlessly
    if isinstance(norm.get("structure"), dict) and norm["structure"].get("content"):
        s = norm["structure"]
        return "structure", str(s["content"]), str(s.get("format") or "pdb"), {"format": s.get("format") or "pdb", "provenance": prov}
    if isinstance(result.get("structure"), dict) and result["structure"].get("content"):
        s = result["structure"]
        return "structure", str(s["content"]), str(s.get("format") or "pdb"), {"format": s.get("format") or "pdb", "provenance": prov}
    if norm.get("fasta_text"):
        return data_type if data_type in ("dna", "rna", "protein") else "dna", str(norm["fasta_text"]), "fasta", {"format": "fasta", "provenance": prov}
    if result.get("fasta_text"):
        return data_type if data_type in ("dna", "rna", "protein") else "dna", str(result["fasta_text"]), "fasta", {"format": "fasta", "provenance": prov}
    if provider_id == "uniprot" and (norm.get("sequence") or result.get("sequence")):
        seq = norm.get("sequence") or result.get("sequence")
        acc = norm.get("accession") or result.get("accession") or "UNIPROT"
        pname = norm.get("protein_name") or result.get("protein_name") or ""
        fasta = f">{acc} {pname}\n{seq}\n"
        return "protein", fasta, "fasta", {"format": "fasta", "provenance": prov, "normalized": norm}

    # Otherwise store full structured JSON record
    return data_type, json.dumps(result, indent=2, allow_nan=False), "json", {"format": "json", "provenance": prov}


def _record_fetch_outcome(
    provider_id: str,
    query: str,
    facets: Optional[list[str]],
    result: Optional[dict[str, Any]] = None,
    error: Optional[Exception] = None,
    save_to_library: bool = True,
    fallback_source_type: str = "database_retrieved",
) -> Optional[str]:
    """Persist fetch history entry and optionally save successful record to Data Library."""

    store = _db_store.get_default_store()
    dataset_id: Optional[str] = None
    if error is not None:
        try:
            store.record_history(
                provider=provider_id,
                accession_or_query=query,
                facets=facets or [],
                source_type=fallback_source_type,
                status="error",
                cache_hit=False,
                error_message=str(error),
            )
        except Exception:
            pass
        return None

    assert result is not None
    prov = result.get("provenance") if isinstance(result.get("provenance"), dict) else {}
    source_type = str(prov.get("source_type") or fallback_source_type)
    cache_hit = bool(prov.get("cache_hit", False))
    acc = str(result.get("accession") or result.get("pdb_id") or query)
    title = str(result.get("title") or result.get("protein_name") or result.get("description") or acc)
    used_facets = list(facets or result.get("facets") or prov.get("facets") or [])

    if save_to_library:
        try:
            dtype, content_text, fmt, meta = _extract_library_payload(provider_id, result)
            meta["facets"] = used_facets
            label = f"{provider_id.upper()}: {acc} — {title}" if title and title != acc else f"{provider_id.upper()}: {acc}"
            ds = store.save_dataset(
                label=label[:180],
                content_text=content_text,
                data_type=dtype,
                source="database_retrieved",
                provider=provider_id,
                accession=acc,
                metadata=meta,
                tags=[provider_id, dtype, fmt, source_type],
            )
            dataset_id = ds["id"]
        except DatasetTooLargeError:
            dataset_id = None
        except Exception:
            dataset_id = None

    try:
        store.record_history(
            provider=provider_id,
            accession_or_query=query,
            facets=used_facets,
            source_type=source_type,
            status="ok",
            cache_hit=cache_hit,
            record_title=title[:180],
            dataset_id=dataset_id,
        )
    except Exception:
        pass
    return dataset_id


@app.get("/api/v1/db/providers")
def db_providers_endpoint() -> Response:
    """Return full catalog of enabled database providers, selectable facets, and examples."""
    return Response(content=_cached_db_providers_bytes(), media_type="application/json")


@app.post("/api/v1/db/universal-search")
def db_universal_search_endpoint(req: UniversalSearchRequest) -> dict:
    """Run concurrent ID or free-text name search across one or all registered providers."""

    try:
        result = universal_search(
            query=req.query,
            target=req.target,
            max_results_per_provider=req.max_results_per_provider,
            timeout_seconds=req.timeout_seconds,
            transport=_get_db_transport(),
            cache=_db_cache.get_default_cache(),
        )
    except DatabaseError as exc:
        try:
            _db_store.get_default_store().record_history(
                provider=f"universal:{req.target or 'all'}",
                accession_or_query=req.query,
                facets=["universal_search"],
                source_type="database_retrieved",
                status="error",
                cache_hit=False,
                error_message=str(exc),
            )
        except Exception:
            pass
        raise _db_error_to_http(exc)

    try:
        _db_store.get_default_store().record_history(
            provider=f"universal:{result['target']}",
            accession_or_query=result["query"],
            facets=["universal_search", result["mode"]],
            source_type="database_retrieved",
            status="ok",
            cache_hit=False,
            record_title=f"Universal search: {result['total_results']} hit(s) across {result['summary']['providers_ok']} ok provider(s)",
            dataset_id=None,
        )
    except Exception:
        pass
    return result


@app.post("/api/v1/db/fetch")
def db_fetch_endpoint(req: DatabaseFetchRequest):
    """Fetch selected facets from any registered biological database provider."""

    fallback_st = "database_retrieved"
    try:
        fallback_st = get_provider(req.provider).default_source_type
    except DatabaseError:
        pass

    try:
        result = fetch_from_provider(
            provider_id=req.provider,
            query_or_accession=req.query_or_accession,
            facets=req.facets,
            force_refresh=req.force_refresh,
            cache=_db_cache.get_default_cache(),
            transport=_get_db_transport(),
        )
    except DatabaseError as exc:
        _record_fetch_outcome(
            req.provider,
            req.query_or_accession,
            req.facets,
            error=exc,
            save_to_library=False,
            fallback_source_type=fallback_st,
        )
        if isinstance(exc, DatabaseValidationError):
            return _db_validation_response(req.provider, req.query_or_accession, exc)
        raise _db_error_to_http(exc)

    ds_id = _record_fetch_outcome(
        req.provider,
        req.query_or_accession,
        req.facets or result.get("facets"),
        result=result,
        save_to_library=req.save_to_library,
        fallback_source_type=fallback_st,
    )
    if ds_id is not None:
        result["dataset_id"] = ds_id
    return result


@app.get("/api/v1/db/ncbi/{accession}")
def db_ncbi_endpoint(accession: str, db: Optional[str] = None):
    """Retrieve a RefSeq/GenBank FASTA record from NCBI E-utilities with SQLite caching."""

    try:
        result = fetch_ncbi_fasta(
            accession=accession,
            db=db,
            cache=_db_cache.get_default_cache(),
            transport=_get_db_transport(),
        )
    except DatabaseError as exc:
        _record_fetch_outcome("ncbi", accession, ["sequence"], error=exc, save_to_library=False)
        if isinstance(exc, DatabaseValidationError):
            return _db_validation_response("ncbi", accession, exc)
        raise _db_error_to_http(exc)

    ds_id = _record_fetch_outcome("ncbi", accession, ["sequence"], result=result, save_to_library=True)
    if ds_id is not None:
        result["dataset_id"] = ds_id
    return result


@app.get("/api/v1/db/uniprot/{accession}")
def db_uniprot_endpoint(accession: str):
    """Retrieve a protein summary entry from UniProtKB REST API with SQLite caching."""

    try:
        result = fetch_uniprot_entry(
            accession=accession,
            cache=_db_cache.get_default_cache(),
            transport=_get_db_transport(),
        )
    except DatabaseError as exc:
        _record_fetch_outcome("uniprot", accession, ["metadata", "sequence", "features", "xrefs"], error=exc, save_to_library=False, fallback_source_type="curated")
        if isinstance(exc, DatabaseValidationError):
            return _db_validation_response("uniprot", accession, exc)
        raise _db_error_to_http(exc)

    ds_id = _record_fetch_outcome("uniprot", accession, ["metadata", "sequence", "features", "xrefs"], result=result, save_to_library=True, fallback_source_type="curated")
    if ds_id is not None:
        result["dataset_id"] = ds_id
    return result


@app.get("/api/v1/db/pdb/{pdb_id}")
def db_pdb_endpoint(
    pdb_id: str,
    include_structure: bool = False,
    format: str = "pdb",
):
    """Retrieve RCSB PDB metadata JSON (and optional PDB/mmCIF structure text)."""

    facets = ["metadata"]
    if include_structure:
        facets.append("structure_mmcif" if format.lower() in ("cif", "mmcif") else "structure_pdb")
    try:
        result = fetch_rcsb_entry(
            pdb_id=pdb_id,
            include_structure=include_structure,
            structure_format=format,
            cache=_db_cache.get_default_cache(),
            transport=_get_db_transport(),
        )
    except DatabaseError as exc:
        _record_fetch_outcome("rcsb", pdb_id, facets, error=exc, save_to_library=False, fallback_source_type="experimental")
        if isinstance(exc, DatabaseValidationError):
            return _db_validation_response("rcsb", pdb_id, exc)
        raise _db_error_to_http(exc)

    ds_id = _record_fetch_outcome("rcsb", pdb_id, facets, result=result, save_to_library=True, fallback_source_type="experimental")
    if ds_id is not None:
        result["dataset_id"] = ds_id
    return result


# ---------------------------------------------------------------------------
# Fetch History & Unified Data Library (M-HISTORY-LIBRARY)
# ---------------------------------------------------------------------------


@app.get("/api/v1/history")
def list_history_endpoint(
    provider: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """List persistent database search/fetch history with filters and pagination."""

    return _db_store.get_default_store().list_history(
        provider=provider,
        status=status,
        search=search,
        limit=limit,
        offset=offset,
    )


@app.delete("/api/v1/history/{history_id}")
def delete_history_entry_endpoint(history_id: str) -> dict:
    """Delete a single entry from fetch history."""

    deleted = _db_store.get_default_store().delete_history_entry(history_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"History entry '{history_id}' not found.")
    return {"status": "deleted", "id": history_id}


@app.delete("/api/v1/history")
def clear_history_endpoint() -> dict:
    """Clear all entries from fetch history."""

    deleted = _db_store.get_default_store().clear_history()
    return {"status": "cleared", "deleted_entries": deleted}


@app.get("/api/v1/library")
def list_library_endpoint(
    data_type: Optional[str] = None,
    tag: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """List datasets stored in the Unified Data Library."""

    return _db_store.get_default_store().list_datasets(
        data_type=data_type,
        tag=tag,
        search=search,
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/library/{dataset_id}")
def get_library_dataset_endpoint(dataset_id: str) -> dict:
    """Fetch a single dataset (including full content_text) from the Data Library."""

    try:
        return _db_store.get_default_store().get_dataset(dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/v1/library/import")
async def import_library_files_endpoint(
    files: list[UploadFile] = File(...),
    tags: Optional[str] = Form(None),
) -> dict:
    """Universal bulk import (single files, multi-file batches, website JSON, and safe .zip archives)."""

    if not files:
        raise HTTPException(status_code=400, detail="No files provided.")

    extra_tags = [t.strip() for t in (tags or "").split(",") if t.strip()]
    store = _db_store.get_default_store()
    imported: list[dict[str, Any]] = []
    report: list[dict[str, Any]] = []
    zip_reports: list[dict[str, Any]] = []
    warned_count = 0
    skipped_count = 0

    for upload in files:
        safe_name = _sanitize_upload_filename(upload.filename, fallback="imported_file")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await upload.read(_UPLOAD_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"File '{safe_name}' exceeds maximum upload size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MB).",
                )
            chunks.append(chunk)
        raw = b"".join(chunks)

        descriptors, zip_sec = process_upload_payload(safe_name, raw)
        if zip_sec is not None:
            zip_reports.append(zip_sec)

        for desc in descriptors:
            status = desc["status"]
            dataset_id: Optional[str] = None
            content_text = desc.get("content_text")

            if status in ("imported", "warning") and content_text is not None:
                merged_tags = sorted(set((desc.get("tags") or []) + extra_tags))
                meta = {
                    "original_filename": desc["filename"],
                    "format": desc["detected_format"],
                    "summary": desc["summary"],
                    **(desc.get("extra_meta") or {}),
                }
                if desc.get("archive_member"):
                    meta["archive_member"] = desc["archive_member"]
                try:
                    saved = store.save_dataset(
                        label=desc["filename"],
                        content_text=content_text,
                        data_type=desc["data_type"],
                        source="upload",
                        provider=None,
                        accession=None,
                        metadata=meta,
                        tags=merged_tags,
                    )
                    dataset_id = saved["id"]
                    imported.append(saved)
                    if status == "warning":
                        warned_count += 1
                except DatasetTooLargeError as exc:
                    status = "skipped"
                    desc["warnings"].append(str(exc))
                    skipped_count += 1
            else:
                skipped_count += 1

            report.append({
                "filename": desc["filename"],
                "detected_format": desc["detected_format"],
                "data_type": desc["data_type"],
                "status": status,
                "summary": desc["summary"],
                "warnings": desc.get("warnings") or [],
                "dataset_id": dataset_id,
                "sha256": desc.get("sha256") or "",
            })

    return {
        "imported_count": len(imported),
        "warned_count": warned_count,
        "skipped_count": skipped_count,
        "items": imported,
        "report": report,
        "zip_security": zip_reports,
    }


@app.delete("/api/v1/library/{dataset_id}")
def delete_library_dataset_endpoint(dataset_id: str) -> dict:
    """Delete a dataset from the Unified Data Library."""

    deleted = _db_store.get_default_store().delete_dataset(dataset_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found.")
    return {"status": "deleted", "id": dataset_id}


@app.post("/api/v1/library/export-zip")
def export_library_zip_endpoint(req: LibraryExportZipRequest) -> Response:
    """Bundle selected library datasets plus MANIFEST.json into a downloadable ZIP."""

    if not req.dataset_ids:
        raise HTTPException(status_code=400, detail="Select at least one dataset ID to export.")
    try:
        zip_bytes, _ = _db_store.get_default_store().build_export_zip(req.dataset_ids)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="sutra_library_bundle.zip"'},
    )


@app.get("/api/v1/db/cache/stats")
def db_cache_stats_endpoint() -> dict:
    """Return statistics for the local SQLite database lookup cache."""

    return _db_cache.get_default_cache().stats()


@app.delete("/api/v1/db/cache")
def db_cache_clear_endpoint() -> dict:
    """Clear all cached entries from the local SQLite database lookup cache."""

    deleted = _db_cache.get_default_cache().clear()
    return {"status": "cleared", "deleted_entries": deleted}


# =========================================================================
# M-UNIVERSAL-COMPARE: Unified DNA/RNA/Protein/Molecule/Structure Compare
# =========================================================================

_SYNTHETIC_SMALL_MOL_SALICYLIC_SDF = """Salicylic-Acid-Synthetic-Fixture
  SUTRA   3D Synthetic Test Fixture (non-experimental)

 10 10  0  0  0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.3900    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.0850    1.2040    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.3900    2.4080    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.0000    2.4080    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -0.6950    1.2040    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    2.1300   -1.2800    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.5300   -2.3400    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    3.4700   -1.2200    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
   -0.7200   -1.1800    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  2  0  0  0  0
  2  3  1  0  0  0  0
  3  4  2  0  0  0  0
  4  5  1  0  0  0  0
  5  6  2  0  0  0  0
  6  1  1  0  0  0  0
  2  7  1  0  0  0  0
  7  8  2  0  0  0  0
  7  9  1  0  0  0  0
  1 10  1  0  0  0  0
M  END
> <NOTE>
Synthetic minimal salicylic-acid-like heavy-atom SDF fixture (not experimentally solved).

$$$$
"""


def _make_shifted_pdb_fixture(raw_pdb: str, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, perturb_last: float = 0.0) -> str:
    """Create a clearly labeled synthetic variant PDB by offsetting coordinates."""
    lines = []
    seen_per_chain: dict[str, int] = {}
    for ln in raw_pdb.splitlines():
        if ln.startswith("TITLE"):
            lines.append("TITLE     SYNTHETIC PERTURBED FIXTURE FOR OFFLINE COMPARE DEMO (NON-EXPERIMENTAL)")
            continue
        if ln.startswith(("ATOM  ", "HETATM")) and len(ln) >= 54:
            is_poly = ln.startswith("ATOM  ")
            ch = ln[21:22]
            if is_poly:
                seen_per_chain[ch] = seen_per_chain.get(ch, 0) + 1
            try:
                x = float(ln[30:38]) + dx
                y = float(ln[38:46]) + dy
                z = float(ln[46:54]) + dz
                if perturb_last and is_poly and seen_per_chain.get(ch, 0) >= 6:
                    x += perturb_last
                    y += perturb_last * 0.6 * (1 if seen_per_chain[ch] % 2 == 0 else -1)
                lines.append(f"{ln[:30]}{x:8.3f}{y:8.3f}{z:8.3f}{ln[54:]}")
                continue
            except ValueError:
                pass
        lines.append(ln)
    return "\n".join(lines) + "\n"


@app.get("/api/v1/compare/samples/{entity_type}")
def get_universal_compare_samples_endpoint(entity_type: str) -> dict:
    """Return small offline sample pairs for Universal Compare (never fabricated experimental PDBs)."""
    et = (entity_type or "").strip().lower()
    sample_dir = Path(__file__).resolve().parent.parent / "sample_data"

    if et == "dna":
        human = (sample_dir / "insulin_NM_000207.fasta").read_text(encoding="utf-8")
        mouse = (sample_dir / "mouse_insulin_NM_008387.fasta").read_text(encoding="utf-8")
        return {
            "entity_type": "dna",
            "is_synthetic_fixture": False,
            "note": "Real NCBI RefSeq human vs. mouse insulin mRNA/cDNA FASTA records bundled in sample_data/.",
            "a": {"id": "NM_000207.3", "label": "Human Insulin (NM_000207.3)", "content": human},
            "b": {"id": "NM_008387.5", "label": "Mouse Insulin (NM_008387.5)", "content": mouse},
        }
    if et == "rna":
        human = (sample_dir / "insulin_NM_000207.fasta").read_text(encoding="utf-8")
        mouse = (sample_dir / "mouse_insulin_NM_008387.fasta").read_text(encoding="utf-8")
        # Convert coding T->U for RNA display, keeping CDS snippet concise
        h_seq = "".join(ln.strip() for ln in human.splitlines() if ln.strip() and not ln.startswith(">"))[:150].upper().replace("T", "U")
        m_seq = "".join(ln.strip() for ln in mouse.splitlines() if ln.strip() and not ln.startswith(">"))[:150].upper().replace("T", "U")
        return {
            "entity_type": "rna",
            "is_synthetic_fixture": False,
            "note": "First 150 nt of human vs. mouse insulin transcripts (T converted to U).",
            "a": {"id": "INS_HUMAN_RNA_150", "label": "Human INS RNA (5' 150 nt)", "content": f">INS_HUMAN_RNA_150\n{h_seq}\n"},
            "b": {"id": "INS_MOUSE_RNA_150", "label": "Mouse Ins2 RNA (5' 150 nt)", "content": f">INS_MOUSE_RNA_150\n{m_seq}\n"},
        }
    if et == "protein":
        human_wt = (
            "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT"
            "RREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN"
        )
        # Known illustrative B24 Phe->Ser missense substitution (insulin Wakayama-like motif example)
        human_mut = (
            "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFSYTPKT"
            "RREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN"
        )
        _ = translate  # preserve module availability check
        return {
            "entity_type": "protein",
            "is_synthetic_fixture": False,
            "note": "Human preproinsulin WT (P01308 sequence) vs. illustrative single missense variant (F48S / B24 F->S).",
            "a": {"id": "INS_WT_P01308", "label": "Human Preproinsulin (WT)", "content": f">INS_WT_P01308\n{human_wt}\n"},
            "b": {"id": "INS_F48S_VAR", "label": "Human Preproinsulin (F48S variant)", "content": f">INS_F48S_VAR\n{human_mut}\n"},
        }
    if et == "molecule":
        return {
            "entity_type": "molecule",
            "is_synthetic_fixture": True,
            "note": "Synthetic minimal heavy-atom SDF fixtures (non-experimental) comparing aspirin-like vs. salicylic-acid-like scaffolds.",
            "a": {"id": "aspirin_fixture.sdf", "label": "Aspirin-like Fixture (SDF)", "content": _SYNTHETIC_SMALL_MOL_SDF},
            "b": {"id": "salicylic_fixture.sdf", "label": "Salicylic-acid-like Fixture (SDF)", "content": _SYNTHETIC_SMALL_MOL_SALICYLIC_SDF},
        }
    if et == "structure":
        base_pdb = (sample_dir / "sample_insulin_b_chain_mini.pdb").read_text(encoding="utf-8")
        shifted_pdb = _make_shifted_pdb_fixture(base_pdb, dx=3.5, dy=-2.0, dz=1.2, perturb_last=1.4)
        return {
            "entity_type": "structure",
            "is_synthetic_fixture": True,
            "note": "Minimal synthetic PDB test fixture vs. a synthetic translated/locally-perturbed copy (NOT experimental PDB coordinates).",
            "a": {"id": "sample_mini_ref.pdb", "label": "Synthetic Mini PDB (Reference)", "content": base_pdb},
            "b": {"id": "sample_mini_perturbed.pdb", "label": "Synthetic Mini PDB (Shifted + Perturbed)", "content": shifted_pdb},
        }

    raise HTTPException(
        status_code=400,
        detail=f"Unknown entity_type '{entity_type}'. Expected dna, rna, protein, molecule, or structure.",
    )


@app.post("/api/v1/compare/universal")
async def compare_universal_endpoint(request: Request) -> dict:
    """Unified comparison endpoint for DNA, RNA, Protein, Small Molecule, and 3D Structure.

    Accepts either:
      - ``application/json`` body with ``entity_type``, ``input_a``/``input_b`` or ``library_id_a``/``library_id_b``
      - ``multipart/form-data`` with ``entity_type``, raw fields, uploaded ``file_a``/``file_b``, or ``library_id_a``/``library_id_b``
    """

    ctype = (request.headers.get("content-type") or "").lower()
    entity_type = ""
    raw_a: Optional[str] = None
    raw_b: Optional[str] = None
    id_a = "A"
    id_b = "B"
    lib_id_a: Optional[str] = None
    lib_id_b: Optional[str] = None
    params: dict[str, Any] = {}

    if "application/json" in ctype:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Request JSON body must be an object.")
        entity_type = str(body.get("entity_type") or "")
        raw_a = body.get("input_a")
        raw_b = body.get("input_b")
        id_a = str(body.get("id_a") or "A")
        id_b = str(body.get("id_b") or "B")
        lib_id_a = body.get("library_id_a")
        lib_id_b = body.get("library_id_b")
        if isinstance(body.get("parameters"), dict):
            params.update(body["parameters"])
        for k in ("mode", "allow_dna_to_rna", "ph", "chain_a", "chain_b", "match_score", "mismatch_score", "gap_open", "gap_extend"):
            if k in body and body[k] is not None:
                params[k] = body[k]
    else:
        form = await request.form()
        entity_type = str(form.get("entity_type") or "")
        id_a = str(form.get("id_a") or "A")
        id_b = str(form.get("id_b") or "B")
        lib_id_a = str(form.get("library_id_a") or "").strip() or None
        lib_id_b = str(form.get("library_id_b") or "").strip() or None

        file_a = form.get("file_a")
        file_b = form.get("file_b")
        if hasattr(file_a, "read") and getattr(file_a, "filename", None):
            data_a = await _read_upload_bounded(file_a)  # type: ignore[arg-type]
            raw_a = data_a.decode("utf-8-sig", errors="replace")
            if id_a == "A":
                id_a = _sanitize_upload_filename(file_a.filename, fallback="A")
        elif form.get("input_a"):
            raw_a = str(form.get("input_a"))

        if hasattr(file_b, "read") and getattr(file_b, "filename", None):
            data_b = await _read_upload_bounded(file_b)  # type: ignore[arg-type]
            raw_b = data_b.decode("utf-8-sig", errors="replace")
            if id_b == "B":
                id_b = _sanitize_upload_filename(file_b.filename, fallback="B")
        elif form.get("input_b"):
            raw_b = str(form.get("input_b"))

        if form.get("mode"):
            params["mode"] = str(form.get("mode"))
        if form.get("allow_dna_to_rna") is not None:
            params["allow_dna_to_rna"] = str(form.get("allow_dna_to_rna")).lower() not in ("false", "0", "no")
        if form.get("ph"):
            try:
                params["ph"] = float(str(form.get("ph")))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="ph must be a number.") from exc
        if form.get("chain_a"):
            params["chain_a"] = str(form.get("chain_a"))
        if form.get("chain_b"):
            params["chain_b"] = str(form.get("chain_b"))

    # Resolve Data Library IDs when provided
    store = None
    if lib_id_a:
        store = store or _db_store.get_default_store()
        try:
            ds_a = store.get_dataset(lib_id_a)
            raw_a = ds_a["content_text"]
            if id_a == "A":
                id_a = ds_a.get("accession") or ds_a.get("label") or lib_id_a
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Library item A not found: {exc}") from exc
    if lib_id_b:
        store = store or _db_store.get_default_store()
        try:
            ds_b = store.get_dataset(lib_id_b)
            raw_b = ds_b["content_text"]
            if id_b == "B":
                id_b = ds_b.get("accession") or ds_b.get("label") or lib_id_b
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Library item B not found: {exc}") from exc

    if raw_a is None or not str(raw_a).strip():
        raise HTTPException(status_code=400, detail="Side A input is required (input_a, file_a, or library_id_a).")
    if raw_b is None or not str(raw_b).strip():
        raise HTTPException(status_code=400, detail="Side B input is required (input_b, file_b, or library_id_b).")

    try:
        return compare_universal(
            entity_type=entity_type,
            input_a=str(raw_a),
            input_b=str(raw_b),
            id_a=id_a,
            id_b=id_b,
            parameters=params,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-DAMAGE-REPAIR (v0.14.0): Computational DNA Damage & Repair Lab
# =========================================================================

def _strip_fasta_header(raw_text: str, default_id: str = "INPUT_DNA") -> tuple[str, str]:
    """Extract first FASTA record (id, sequence) or return raw sequence."""
    text = (raw_text or "").strip()
    if not text:
        return default_id, ""
    if text.startswith(">"):
        lines = text.splitlines()
        header = lines[0][1:].strip()
        seq_id = header.split()[0] if header else default_id
        seq_lines = []
        for ln in lines[1:]:
            if ln.strip().startswith(">"):
                break
            seq_lines.append(ln.strip())
        return seq_id, "".join(seq_lines)
    return default_id, "".join(text.split())


def _resolve_dna_payload(
    raw_seq: Optional[str],
    library_id: Optional[str],
    default_id: str = "INPUT_DNA",
) -> tuple[str, str]:
    """Resolve DNA sequence and identifier from raw/FASTA text or Data Library ID."""
    if library_id:
        store = _db_store.get_default_store()
        try:
            ds = store.get_dataset(str(library_id))
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Library item not found: {exc}") from exc
        content = ds.get("content_text") or ""
        fallback_id = ds.get("accession") or ds.get("label") or str(library_id)
        seq_id, seq = _strip_fasta_header(content, fallback_id)
        return seq_id, seq
    if raw_seq is None or not str(raw_seq).strip():
        raise HTTPException(status_code=400, detail="DNA input is required (sequence, fasta, or library_id).")
    return _strip_fasta_header(str(raw_seq), default_id)


@app.get("/api/v1/damage/catalog")
def get_damage_catalog() -> Response:
    """Return all computational DNA damage types, repair pathways, and disclaimers."""
    return Response(content=_cached_damage_catalog_bytes(), media_type="application/json")


@app.post("/api/v1/damage/simulate")
def simulate_damage_endpoint(payload: dict[str, Any] = Body(...)):
    """Simulate sequence-level DNA damage and optional downstream consequence."""

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object.")

    raw_seq = payload.get("sequence") or payload.get("dna") or payload.get("fasta")
    library_id = payload.get("library_id")
    default_id = str(payload.get("sequence_id") or "INPUT_DNA")
    seq_id, dna_seq = _resolve_dna_payload(raw_seq, library_id, default_id=default_id)
    if payload.get("sequence_id"):
        seq_id = str(payload["sequence_id"])

    damage_type = str(payload.get("damage_type") or "uv_pyrimidine_dimer")
    intensity = str(payload.get("intensity") or "medium")
    seed = payload.get("seed", 42)
    if seed is not None:
        try:
            seed = int(seed)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="seed must be an integer.") from exc

    positions = payload.get("positions")
    if positions is not None and not isinstance(positions, list):
        raise HTTPException(status_code=400, detail="positions must be a list of 1-based integers.")

    genetic_code = payload.get("genetic_code", 1)
    try:
        genetic_code = int(genetic_code)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="genetic_code must be an integer.") from exc

    repair_pathway = payload.get("repair_pathway")
    if repair_pathway is not None:
        repair_pathway = str(repair_pathway).strip() or None

    try:
        return run_damage_repair_pipeline(
            dna_sequence=dna_seq,
            damage_type=damage_type,
            intensity=intensity,
            seed=seed,
            positions=positions,
            repair_pathway=repair_pathway,
            genetic_code=genetic_code,
            sequence_id=seq_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/damage/repair")
def simulate_repair_endpoint(payload: dict[str, Any] = Body(...)):
    """Apply a conceptual DNA repair pathway to damaged DNA and lesions."""

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object.")

    orig_raw = payload.get("original_sequence")
    dmg_raw = payload.get("damaged_sequence")
    if not orig_raw or not dmg_raw:
        raise HTTPException(status_code=400, detail="original_sequence and damaged_sequence are required.")
    _, orig_seq = _strip_fasta_header(str(orig_raw), "WT")
    _, dmg_seq = _strip_fasta_header(str(dmg_raw), "DAMAGED")

    lesions = payload.get("lesions")
    if lesions is None:
        lesions = []
    if not isinstance(lesions, list):
        raise HTTPException(status_code=400, detail="lesions must be a list of lesion objects.")

    pathway = str(payload.get("pathway") or "AUTO")
    seed = payload.get("seed", 42)
    if seed is not None:
        try:
            seed = int(seed)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="seed must be an integer.") from exc

    genetic_code = payload.get("genetic_code", 1)
    try:
        genetic_code = int(genetic_code)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="genetic_code must be an integer.") from exc

    try:
        repair_res = simulate_dna_repair(
            original_sequence=orig_seq,
            damaged_sequence=dmg_seq,
            lesions=lesions,
            pathway=pathway,
            seed=seed,
        )
        before_cons = _build_consequence_chain(orig_seq, dmg_seq, "DAMAGED", genetic_code)
        after_cons = _build_consequence_chain(
            orig_seq, repair_res["repaired_sequence"], f"REPAIRED_{repair_res['pathway']}", genetic_code
        )
        dtype = lesions[0].get("damage_type", "dna_lesion") if lesions else "none"
        return {
            "repair": repair_res,
            "before_consequence": {k: v for k, v in before_cons.items() if k != "mutation_result"},
            "after_consequence": {k: v for k, v in after_cons.items() if k != "mutation_result"},
            "context_note": _context_note(dtype, after_cons["consequence_class"], repair_res["fidelity_status"]),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-DOGMASIM-NCRNA (v0.15.0): Replication Fork, Splicing & ncRNA Explorer
# =========================================================================

@app.post("/api/v1/dna/replicate")
def replicate_dna_endpoint(payload: dict[str, Any] = Body(...)):
    """Simulate conceptual semiconservative DNA replication with fork timeline."""

    raw_seq = payload.get("sequence") or payload.get("dna") or payload.get("fasta")
    seq_id, dna_seq = _resolve_dna_payload(raw_seq, payload.get("library_id"), default_id=str(payload.get("sequence_id") or "INPUT_DNA"))
    if payload.get("sequence_id"):
        seq_id = str(payload["sequence_id"])
    try:
        error_rate = float(payload.get("error_rate", 0.0))
        okazaki_size = int(payload.get("okazaki_size", 30))
        seed = payload.get("seed", 42)
        seed = None if seed is None else int(seed)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid numeric parameter: {exc}") from exc

    try:
        return simulate_dna_replication(
            dna_sequence=dna_seq,
            error_rate=error_rate,
            seed=seed,
            okazaki_size=okazaki_size,
            sequence_id=seq_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/rna/splice")
def splice_rna_endpoint(payload: dict[str, Any] = Body(...)):
    """Analyze pre-mRNA splicing, poly-A signals, isoforms, and splice-site variants."""

    raw_seq = payload.get("sequence") or payload.get("dna") or payload.get("fasta")
    seq_id, dna_seq = _resolve_dna_payload(raw_seq, payload.get("library_id"), default_id=str(payload.get("sequence_id") or "PRE_MRNA"))
    if payload.get("sequence_id"):
        seq_id = str(payload["sequence_id"])
    exons = payload.get("exons")
    skip_idx = payload.get("skip_exon_index")
    var_pos = payload.get("variant_position")
    try:
        genetic_code = int(payload.get("genetic_code", 1))
        skip_idx = int(skip_idx) if skip_idx not in (None, "") else None
        var_pos = int(var_pos) if var_pos not in (None, "") else None
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid integer parameter: {exc}") from exc

    try:
        return analyze_splicing(
            dna_sequence=dna_seq,
            exons=exons,
            skip_exon_index=skip_idx,
            variant_position=var_pos,
            genetic_code=genetic_code,
            sequence_id=seq_id,
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/rna/ncrna/catalog")
def get_ncrna_catalog() -> Response:
    """Return conceptual reference catalog for coding and non-coding RNA classes."""
    return Response(content=_cached_ncrna_catalog_bytes(), media_type="application/json")


@app.post("/api/v1/rna/ncrna/analyze")
def analyze_ncrna_endpoint(payload: dict[str, Any] = Body(...)):
    """Analyze ncRNA composition, heuristic stem-loop hairpins, and tRNA anticodon."""

    raw_seq = payload.get("sequence") or payload.get("rna") or payload.get("fasta")
    if not raw_seq or not str(raw_seq).strip():
        raise HTTPException(status_code=400, detail="RNA sequence is required.")
    seq_id = str(payload.get("sequence_id") or "NCRNA_SEQ")
    anticodon = payload.get("anticodon")
    try:
        genetic_code = int(payload.get("genetic_code", 1))
        min_stem = int(payload.get("min_stem", 4))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid integer parameter: {exc}") from exc

    try:
        return analyze_ncrna(
            rna_sequence=str(raw_seq),
            anticodon=str(anticodon) if anticodon else None,
            genetic_code=genetic_code,
            min_stem=min_stem,
            sequence_id=seq_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-CELL-ORGANISM (v0.16.0): Cell, Organelle & Model Organism Explorer
# =========================================================================

@app.get("/api/v1/biology/cells")
def get_biology_cells() -> Response:
    """Return all curated educational cell type summaries."""
    return Response(content=_cached_biology_cells_bytes(), media_type="application/json")


@app.get("/api/v1/biology/cells/{cell_type}")
def get_biology_cell_detail(cell_type: str) -> Response:
    """Return detailed organelle map and metadata for a specific cell type."""

    try:
        return Response(
            content=_cached_biology_cell_detail_bytes(cell_type),
            media_type="application/json",
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/v1/biology/organisms")
def get_biology_organisms() -> Response:
    """Return curated model organisms with genetic code tables and sample links."""
    return Response(content=_cached_biology_organisms_bytes(), media_type="application/json")


@app.get("/api/v1/biology/organisms/{organism_id}")
def get_biology_organism_detail(organism_id: str) -> Response:
    """Return details for a specific curated model organism."""

    try:
        return Response(
            content=_cached_biology_organism_detail_bytes(organism_id),
            media_type="application/json",
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# =========================================================================
# M-PATHWAYS-KG (v0.17.0): Pathways, Knowledge Graph & Biological Story
# =========================================================================

@app.get("/api/v1/knowledge/pathways")
def get_knowledge_pathways() -> Response:
    """Return all curated educational biological pathway summaries."""
    return Response(content=_cached_knowledge_pathways_bytes(), media_type="application/json")


@app.get("/api/v1/knowledge/pathways/{pathway_id}")
def get_knowledge_pathway_detail(pathway_id: str) -> Response:
    """Return full reaction steps for a curated biological pathway."""

    try:
        return Response(
            content=_cached_knowledge_pathway_detail_bytes(pathway_id),
            media_type="application/json",
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/knowledge/graph/query")
def query_knowledge_graph(payload: dict[str, Any] = Body(...)):
    """Query the typed Biological Knowledge Graph (full, search, neighbors, or trace)."""

    action = str(payload.get("action") or "summary").strip().lower()
    session_ctx = payload.get("session_context")
    g = build_default_knowledge_graph(session_context=session_ctx if isinstance(session_ctx, dict) else None)

    if action == "summary":
        return g.to_summary()
    if action == "search":
        return {"query": str(payload.get("query") or ""), "results": g.search(str(payload.get("query") or ""))}
    if action == "neighbors":
        node_id = str(payload.get("node_id") or "")
        try:
            return g.neighbors(node_id, depth=int(payload.get("depth", 1)))
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if action == "trace":
        src = str(payload.get("source_id") or "")
        tgt = str(payload.get("target_id") or "")
        return g.trace_between(src, tgt)
    raise HTTPException(status_code=400, detail=f"Unknown graph action '{action}'. Use summary, search, neighbors, or trace.")


@app.post("/api/v1/knowledge/story")
def build_biological_story_endpoint(payload: dict[str, Any] = Body(...)):
    """Generate a deterministic, provenance-tagged Biological Story dossier."""

    query = str(payload.get("query") or payload.get("entity") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query is required to generate a Biological Story.")
    session_ctx = payload.get("session_context")
    return generate_biological_story(query, session_context=session_ctx if isinstance(session_ctx, dict) else None)


# =========================================================================
# M-REPORTS-WORKFLOWS-SCALE (v0.18.0): Report Center, MSA, Jobs & Workflows
# =========================================================================

@app.post("/api/v1/reports/generate")
def generate_report_endpoint(payload: dict[str, Any] = Body(...)):
    """Generate a downloadable report in TXT/MD/HTML/JSON/CSV/TSV/PDF/R/FASTA/GBK/GFF3/XML/SVG/TAR.GZ/ZIP (+XLSX if openpyxl)."""

    fmt = str(payload.get("format") or "md")
    title = str(payload.get("title") or "SŪTRA Analysis Report")
    bundle = payload.get("bundle")
    if not isinstance(bundle, dict):
        raise HTTPException(status_code=400, detail="bundle must be a JSON object.")

    try:
        data, content_type, filename = generate_report(bundle, fmt=fmt, title=title)
    except OptionalDependencyError as exc:
        return JSONResponse(
            status_code=501,
            content={
                "error": "optional_dependency_missing",
                "format": fmt,
                "message": str(exc),
                "recommended_formats": ["csv", "tsv"],
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    safe_name = _sanitize_upload_filename(filename, fallback="sutra_report.txt")
    return Response(
        content=data,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@app.post("/api/v1/reports/import-zip")
async def import_report_zip_endpoint(file: UploadFile = File(...)):
    """Safely validate and restore a .sutra.zip reproducible project bundle."""

    raw = await _read_upload_bounded(file, max_bytes=20 * 1024 * 1024)
    try:
        return import_sutra_zip(raw)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/compare/msa")
def compare_msa_endpoint(payload: dict[str, Any] = Body(...)):
    """Run bounded lightweight star alignment (2-20 sequences) and conservation metrics."""

    sequences = payload.get("sequences")
    ref_id = payload.get("reference_id")
    if not isinstance(sequences, list):
        raise HTTPException(status_code=400, detail="sequences must be a list of {id, sequence} objects.")
    try:
        return compute_star_msa(sequences, reference_id=str(ref_id) if ref_id else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/workflows/templates")
def get_workflow_templates():
    """Return preset reproducible workflow templates."""

    return {"schema_version": "1.0", "templates": list_workflow_templates()}


@app.post("/api/v1/workflows/run")
def run_workflow_endpoint(payload: dict[str, Any] = Body(...)):
    """Execute a declarative workflow template or custom step list."""

    tpl_id = payload.get("template_id")
    steps = payload.get("steps")
    wf_name = str(payload.get("name") or "Custom Workflow")
    if tpl_id:
        tpl = WORKFLOW_TEMPLATES.get(str(tpl_id))
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Unknown workflow template_id: {tpl_id}")
        steps = tpl["steps"]
        wf_name = tpl["name"]
    if not isinstance(steps, list) or not steps:
        raise HTTPException(status_code=400, detail="Provide template_id or a non-empty steps list.")

    try:
        return run_workflow(
            steps=steps,
            initial_sequence=payload.get("initial_sequence"),
            initial_id=str(payload.get("initial_id") or "WORKFLOW_SEQ"),
            workflow_name=wf_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/jobs")
def create_background_job(payload: dict[str, Any] = Body(...)):
    """Queue and run a workflow or MSA job asynchronously with measured-rate ETA."""

    mgr = get_default_job_manager()
    name = str(payload.get("name") or "SŪTRA Workflow Job")
    job_type = str(payload.get("job_type") or "workflow")
    tpl_id = payload.get("template_id") or "insulin_full_thread"
    steps = payload.get("steps")
    if not steps:
        tpl = WORKFLOW_TEMPLATES.get(str(tpl_id))
        if not tpl:
            raise HTTPException(status_code=404, detail=f"Unknown workflow template_id: {tpl_id}")
        steps = tpl["steps"]
        name = payload.get("name") or tpl["name"]

    job = mgr.create_job(name=name, job_type=job_type, total_steps=len(steps))

    def _worker(progress_cb, is_cancelled_cb):
        return run_workflow(
            steps=steps,
            initial_sequence=payload.get("initial_sequence"),
            initial_id=str(payload.get("initial_id") or "JOB_SEQ"),
            workflow_name=name,
            progress_cb=progress_cb,
            is_cancelled_cb=is_cancelled_cb,
        )

    mgr.run_in_background(job["job_id"], _worker)
    return job


@app.get("/api/v1/jobs")
def list_background_jobs(limit: int = 50):
    """List recent background jobs with progress and measured-rate ETA."""

    return {"jobs": get_default_job_manager().list_jobs(limit=limit)}


@app.get("/api/v1/jobs/{job_id}")
def get_background_job(job_id: str):
    """Inspect status, checkpoints, progress, ETA, and result of a background job."""

    job = get_default_job_manager().get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@app.post("/api/v1/jobs/{job_id}/cancel")
def cancel_background_job(job_id: str):
    """Request cancellation of a queued or running background job."""

    try:
        return get_default_job_manager().request_cancel(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# =========================================================================
# M-FORMATS-QC-PLUGINS (v0.19.0): Plugins, FASTQ Read QC & Auto-Parse
# =========================================================================

@app.get("/api/v1/plugins")
def list_plugins_endpoint():
    """List registered format and analysis plugins in priority order."""

    return get_default_registry().catalog()


@app.post("/api/v1/qc/fastq")
async def fastq_qc_endpoint(request: Request):
    """Compute FastQC-style Read QC metrics from raw FASTQ text JSON or uploaded .fastq/.fq/.gz file."""

    ctype = (request.headers.get("content-type") or "").lower()
    phred_offset: Optional[int] = None
    max_records = 50_000
    text = ""
    if "multipart/form-data" in ctype:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Expected multipart field 'file'.")
        raw_bytes = await _read_upload_bounded(upload, max_bytes=20 * 1024 * 1024)
        fname = _sanitize_upload_filename(getattr(upload, "filename", "reads.fastq"))
        if fname.lower().endswith(".gz") or raw_bytes[:2] == b"\x1f\x8b":
            try:
                raw_bytes = decompress_gzip_safe(raw_bytes)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        text = raw_bytes.decode("utf-8", errors="replace")
        raw_off = form.get("phred_offset")
        if raw_off in ("33", "64"):
            phred_offset = int(str(raw_off))
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON request body.") from exc
        text = str(body.get("text") or body.get("fastq") or "")
        if body.get("phred_offset") in (33, 64):
            phred_offset = int(body["phred_offset"])
        if isinstance(body.get("max_records"), int) and 1 <= body["max_records"] <= 50_000:
            max_records = body["max_records"]

    if not text.strip():
        raise HTTPException(status_code=400, detail="FASTQ content is empty.")
    try:
        return compute_fastq_qc(text, max_records=max_records, phred_offset=phred_offset)
    except (FastqParseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/io/parse")
async def parse_universal_io_endpoint(request: Request):
    """Auto-detect and parse FASTQ/FASTA/GenBank/EMBL/GFF/GTF/BED/VCF/SAM/XML/YAML/JSON/.gz/.tar.gz."""

    ctype = (request.headers.get("content-type") or "").lower()
    filename = ""
    format_hint: Optional[str] = None
    raw_bytes = b""

    if "multipart/form-data" in ctype:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Expected multipart field 'file'.")
        raw_bytes = await _read_upload_bounded(upload, max_bytes=20 * 1024 * 1024)
        filename = _sanitize_upload_filename(getattr(upload, "filename", "upload"))
        hint = form.get("format_hint")
        if hint:
            format_hint = str(hint).strip() or None
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON request body.") from exc
        raw_text = str(body.get("text") or body.get("content") or "")
        filename = _sanitize_upload_filename(body.get("filename") or "input.txt")
        format_hint = str(body.get("format_hint")).strip() if body.get("format_hint") else None
        raw_bytes = raw_text.encode("utf-8")

    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Input content is empty.")
    try:
        return parse_auto(raw_bytes, filename=filename, format_hint=format_hint)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-SEQ-LAB-PHYLO (v0.20.0): Restriction, Primers & Lightweight Phylogeny
# =========================================================================

@app.get("/api/v1/dna/restriction/enzymes")
def list_restriction_enzymes_endpoint() -> Response:
    """Return the curated catalog of Type II restriction enzymes."""
    return Response(content=_cached_restriction_enzymes_bytes(), media_type="application/json")


@app.post("/api/v1/dna/restriction/digest")
def digest_dna_endpoint(payload: dict[str, Any] = Body(...)):
    """Simulate a single or multi-enzyme restriction digest and virtual agarose gel."""

    raw_seq = str(payload.get("sequence") or "")
    enzymes = payload.get("enzymes")
    if enzymes is not None and not isinstance(enzymes, list):
        raise HTTPException(status_code=400, detail="enzymes must be a list of enzyme names.")
    circular = bool(payload.get("circular", False))
    try:
        gel_percent = float(payload.get("gel_percent", 1.2))
    except (TypeError, ValueError):
        gel_percent = 1.2
    try:
        return digest_dna(raw_seq, enzymes=enzymes, circular=circular, gel_percent=gel_percent)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/dna/primers/analyze")
def analyze_primers_endpoint(payload: dict[str, Any] = Body(...)):
    """Analyze a forward primer, optional reverse primer, and optional target template."""

    fwd = str(payload.get("forward") or payload.get("primer") or "")
    rev = payload.get("reverse")
    tpl = payload.get("template")
    try:
        na_mm = float(payload.get("na_mm", 50.0))
    except (TypeError, ValueError):
        na_mm = 50.0
    try:
        return analyze_primer_pair(
            fwd,
            reverse_primer=str(rev) if rev else None,
            template=str(tpl) if tpl else None,
            na_mm=na_mm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/dna/primers/design")
def design_primers_endpoint(payload: dict[str, Any] = Body(...)):
    """Design lightweight PCR primer pair candidates on a supplied DNA template."""

    tpl = str(payload.get("template") or payload.get("sequence") or "")
    try:
        return design_primer_pairs(
            tpl,
            primer_len=int(payload.get("primer_len", 20)),
            min_amplicon_bp=int(payload.get("min_amplicon_bp", 60)),
            max_amplicon_bp=int(payload.get("max_amplicon_bp", 400)),
            target_tm_c=float(payload.get("target_tm_c", 60.0)),
            na_mm=float(payload.get("na_mm", 50.0)),
            max_results=int(payload.get("max_results", 5)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/compare/phylo")
def build_phylo_tree_endpoint(payload: dict[str, Any] = Body(...)):
    """Build a lightweight UPGMA or Neighbor-Joining phylogenetic tree (2–20 sequences)."""

    seqs = payload.get("sequences") or []
    method = str(payload.get("method") or "upgma")
    distance_model = str(payload.get("distance_model") or "p_distance")
    try:
        return build_phylogenetic_tree(seqs, method=method, distance_model=distance_model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-UNIFIED-UX-SYNC (v0.21.0): Persistent Projects & Lossless Archives
# =========================================================================

@app.get("/api/v1/projects")
def list_projects_endpoint(limit: int = 100):
    """List saved SŪTRA projects ordered by last updated time."""

    items = get_default_project_store().list_projects(limit=limit)
    return {"project_count": len(items), "projects": items}


@app.post("/api/v1/projects")
def create_project_endpoint(payload: dict[str, Any] = Body(...)):
    """Create a new named SŪTRA project."""

    try:
        return get_default_project_store().create_project(
            name=str(payload.get("name") or ""),
            description=str(payload.get("description") or ""),
            tags=payload.get("tags") if isinstance(payload.get("tags"), list) else [],
            notes=str(payload.get("notes") or ""),
            linked_dataset_ids=payload.get("linked_dataset_ids") if isinstance(payload.get("linked_dataset_ids"), list) else [],
            snapshots=payload.get("snapshots") if isinstance(payload.get("snapshots"), list) else [],
            workflow_runs=payload.get("workflow_runs") if isinstance(payload.get("workflow_runs"), list) else [],
            raw_inputs=payload.get("raw_inputs") if isinstance(payload.get("raw_inputs"), dict) else {},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/projects/import")
async def import_project_endpoint(file: UploadFile = File(...)):
    """Safely validate and import a .sutra.zip or .tar.gz project archive."""

    raw = await _read_upload_bounded(file, max_bytes=20 * 1024 * 1024)
    fname = _sanitize_upload_filename(file.filename, fallback="project.sutra.zip")
    try:
        return get_default_project_store().import_project_archive(raw, filename=fname)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/projects/{project_id}")
def get_project_endpoint(project_id: str):
    """Fetch a single SŪTRA project by ID."""

    proj = get_default_project_store().get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return proj


@app.patch("/api/v1/projects/{project_id}")
def update_project_endpoint(project_id: str, payload: dict[str, Any] = Body(...)):
    """Update project metadata, notes, tags, linked datasets, or append snapshot."""

    try:
        return get_default_project_store().update_project(project_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/v1/projects/{project_id}")
def delete_project_endpoint(project_id: str):
    """Delete a saved SŪTRA project by ID."""

    deleted = get_default_project_store().delete_project(project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return {"deleted": True, "project_id": project_id}


@app.get("/api/v1/projects/{project_id}/export")
def export_project_endpoint(project_id: str, format: str = "sutra_zip"):
    """Export a project as a lossless .sutra.zip or .tar.gz archive with SHA-256 manifest."""

    try:
        data, ctype, fname = get_default_project_store().export_project_archive(project_id, fmt=format)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    safe_name = _sanitize_upload_filename(fname, fallback="project.sutra.zip")
    return Response(
        content=data,
        media_type=ctype,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


# =========================================================================
# M-ASSISTANT-R-CLI-SCALE (v0.22.0): Grounded Assistant, R Bridge & Bench
# =========================================================================

@app.post("/api/v1/assistant/ask")
def assistant_ask_endpoint(payload: dict[str, Any] = Body(...)):
    """Deterministic retrieval-grounded biology assistant (no LLM / no network)."""

    question = str(payload.get("question") or "").strip()
    ctx = payload.get("session_context") if isinstance(payload.get("session_context"), dict) else {}
    try:
        return ask_sutra(question, session_context=ctx)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/r/status")
def r_bridge_status_endpoint():
    """Detect whether external Rscript and optional R/Bioconductor packages are installed."""

    return get_r_status()


@app.post("/api/v1/r/script")
def r_bridge_script_endpoint(payload: dict[str, Any] = Body(...)):
    """Generate a runnable external .R script template without claiming R ran in Python."""

    tpl_id = str(payload.get("template_id") or "sequence_stats")
    title = payload.get("title")
    try:
        return generate_r_script(tpl_id, title=str(title) if title else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/system/benchmark")
def system_benchmark_endpoint(payload: dict[str, Any] = Body(default={})):
    """Run bounded wall-clock & tracemalloc memory benchmarks on synthetic DNA."""

    preset = str((payload or {}).get("preset") or "small")
    lengths = (payload or {}).get("lengths")
    batches = (payload or {}).get("batch_sizes")
    try:
        return run_benchmark(
            preset=preset,
            lengths=lengths if isinstance(lengths, list) else None,
            batch_sizes=batches if isinstance(batches, list) else None,
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-MOTIF-PROTEIN-3D-CONTACTS (v1.1.0): Motif Lab, Protein Motifs, 3D Contacts
# =========================================================================

@app.get("/api/v1/dna/motifs/presets")
def dna_motif_presets_endpoint():
    """Return curated educational DNA motif presets (cached immutable catalog)."""
    return Response(content=_cached_dna_motif_presets_bytes(), media_type="application/json")


@app.post("/api/v1/dna/motifs/scan")
def dna_motif_scan_endpoint(payload: dict[str, Any] = Body(...)):
    """Scan DNA sequence for exact/IUPAC/bounded-regex motifs, CpG islands & tandem repeats."""
    try:
        return scan_dna_motifs(
            sequence=str(payload.get("sequence") or ""),
            pattern=payload.get("pattern"),
            mode=str(payload.get("mode") or "iupac"),
            preset_ids=payload.get("preset_ids") if isinstance(payload.get("preset_ids"), list) else None,
            include_reverse_strand=bool(payload.get("include_reverse_strand", True)),
            include_cpg=bool(payload.get("include_cpg", True)),
            include_repeats=bool(payload.get("include_repeats", True)),
            cpg_window=int(payload.get("cpg_window", 200)),
            min_homopolymer=int(payload.get("min_homopolymer", 5)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/protein/motifs/presets")
def protein_motif_presets_endpoint():
    """Return curated PROSITE-style lightweight protein motif presets (cached immutable catalog)."""
    return Response(content=_cached_protein_motif_presets_bytes(), media_type="application/json")


@app.post("/api/v1/protein/motifs/scan")
def protein_motif_scan_endpoint(payload: dict[str, Any] = Body(...)):
    """Scan protein sequence for heuristic motifs, hydropathy/TM windows, low-complexity & signal hint."""
    try:
        return scan_protein_motifs(
            sequence=str(payload.get("sequence") or ""),
            preset_ids=payload.get("preset_ids") if isinstance(payload.get("preset_ids"), list) else None,
            hydropathy_window=int(payload.get("hydropathy_window", 9)),
            tm_window=int(payload.get("tm_window", 19)),
            tm_threshold=float(payload.get("tm_threshold", 1.6)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/structure/contacts")
def structure_contacts_endpoint(payload: dict[str, Any] = Body(...)):
    """Compute geometric Euclidean heavy-atom contacts around a ligand, residue, or chain."""
    structure_text = payload.get("structure_text")
    sample_id = payload.get("sample_id")
    if not structure_text and sample_id:
        safe_id = str(sample_id).strip()
        sample_path = Path(__file__).resolve().parent.parent / "sample_data" / "sample_insulin_b_chain_mini.pdb"
        sample_map = {
            "protein_mini": sample_path.read_text(encoding="utf-8") if sample_path.is_file() else "",
            "dna_mini": _SYNTHETIC_DNA_SAMPLE_PDB,
            "rna_mini": _SYNTHETIC_RNA_SAMPLE_PDB,
        }
        structure_text = sample_map.get(safe_id)
        if not structure_text:
            raise HTTPException(status_code=404, detail=f"Unknown sample structure '{safe_id}'.")
    if not structure_text:
        raise HTTPException(status_code=400, detail="Provide structure_text or a valid sample_id.")
    try:
        return compute_structure_contacts(
            structure_text=str(structure_text),
            target_resname=payload.get("target_resname"),
            target_chain=payload.get("target_chain"),
            target_resseq=payload.get("target_resseq"),
            cutoff_angstrom=payload.get("cutoff_angstrom", 4.5),
            fmt=payload.get("format"),
            include_waters=bool(payload.get("include_waters", False)),
            max_pairs=int(payload.get("max_pairs", 200)),
        )
    except (ValueError, TypeError, StructureParseError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-VERSIONING-DOTPLOT-COMP (v1.2.0): Run Versioning & Pairwise Dot-Plot
# =========================================================================

@app.get("/api/v1/runs")
def list_runs_endpoint(
    project_id: Optional[str] = None,
    module: Optional[str] = None,
    limit: int = 100,
):
    """List immutable versioned analysis run snapshots (newest first)."""
    items = get_default_run_store().list_runs(project_id=project_id, module=module, limit=limit)
    return {"count": len(items), "runs": items}


@app.post("/api/v1/runs")
def save_run_endpoint(payload: dict[str, Any] = Body(...)):
    """Save a new immutable analysis run snapshot (optionally chained via parent_run_id)."""
    try:
        return get_default_run_store().save_run(
            label=str(payload.get("label") or ""),
            module=str(payload.get("module") or "general"),
            parameters=payload.get("parameters") if isinstance(payload.get("parameters"), dict) else {},
            metrics=payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {},
            result_summary=payload.get("result_summary") if isinstance(payload.get("result_summary"), dict) else {},
            parent_run_id=payload.get("parent_run_id"),
            project_id=payload.get("project_id"),
            input_hash=payload.get("input_hash"),
            notes=str(payload.get("notes") or ""),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/runs/lineage/{root_id}")
def run_lineage_endpoint(root_id: str):
    """Return all versions (v1 -> v2 -> v3) belonging to a run lineage."""
    versions = get_default_run_store().get_lineage(root_id)
    if not versions:
        raise HTTPException(status_code=404, detail=f"Run lineage '{root_id}' not found.")
    return {"root_id": versions[0]["root_id"], "version_count": len(versions), "versions": versions}


@app.post("/api/v1/runs/diff")
def diff_runs_endpoint(payload: dict[str, Any] = Body(...)):
    """Diff two saved run snapshots by run_id_a and run_id_b."""
    run_id_a = str(payload.get("run_id_a") or "").strip()
    run_id_b = str(payload.get("run_id_b") or "").strip()
    if not run_id_a or not run_id_b:
        raise HTTPException(status_code=400, detail="Provide both run_id_a and run_id_b.")
    store = get_default_run_store()
    run_a = store.get_run(run_id_a)
    run_b = store.get_run(run_id_b)
    if run_a is None or run_b is None:
        raise HTTPException(status_code=404, detail="One or both run IDs were not found.")
    return diff_runs(run_a, run_b)


@app.get("/api/v1/runs/{run_id}")
def get_run_endpoint(run_id: str):
    """Retrieve a single immutable analysis run snapshot."""
    run = get_default_run_store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    return run


@app.post("/api/v1/compare/dotplot")
def compare_dotplot_endpoint(payload: dict[str, Any] = Body(...)):
    """Compute a bounded windowed pairwise dot-plot (forward + optional DNA revcomp)."""
    try:
        return compute_dotplot(
            seq_a=str(payload.get("seq_a") or ""),
            seq_b=str(payload.get("seq_b") or ""),
            seq_type=str(payload.get("seq_type") or "dna"),
            window_size=int(payload.get("window_size", 5)),
            stringency=int(payload.get("stringency", 4)),
            include_reverse_complement=bool(payload.get("include_reverse_complement", True)),
            max_dim=int(payload.get("max_dim", 400)),
            max_dots=int(payload.get("max_dots", 6000)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-STATS-OMICS-BRIDGES (v1.3.0): Capabilities, Stats & Exploratory Omics
# =========================================================================

@app.get("/api/v1/system/capabilities")
def system_capabilities_endpoint():
    """Honestly report installed core vs optional Python/external bioinformatics engines."""
    def _has_mod(name: str) -> bool:
        return importlib.util.find_spec(name) is not None

    python_packages = {
        "numpy": _has_mod("numpy"),
        "pandas": _has_mod("pandas"),
        "biopython": _has_mod("Bio"),
        "pillow": _has_mod("PIL"),
        "matplotlib": _has_mod("matplotlib"),
        "openpyxl": _has_mod("openpyxl"),
        "pyyaml": _has_mod("yaml"),
        "pysam": _has_mod("pysam"),
        "scipy": _has_mod("scipy"),
        "rdkit": _has_mod("rdkit"),
        "reportlab": _has_mod("reportlab"),
        "networkx": _has_mod("networkx"),
    }
    external_tools = {
        "Rscript": shutil.which("Rscript") is not None,
        "node": shutil.which("node") is not None,
        "ffmpeg": shutil.which("ffmpeg") is not None,
    }
    r_status = get_r_status()
    return {
        "sutra_version": SUTRA_VERSION,
        "python_packages": python_packages,
        "external_tools": external_tools,
        "r_bridge": {
            "available": r_status["available"],
            "templates": r_status["templates"],
            "note": r_status["note"],
        },
        "note": "Exact runtime probe via importlib.util.find_spec and shutil.which. Absent optional tools are never simulated as executed.",
    }


@app.post("/api/v1/stats/describe")
def stats_describe_endpoint(payload: dict[str, Any] = Body(...)):
    """Compute descriptive statistics (or Pearson/Spearman correlation matrix if columns provided)."""
    try:
        if isinstance(payload.get("columns"), dict):
            return correlation_matrix(payload["columns"], method=str(payload.get("method") or "pearson"))
        return describe_values(payload.get("values") or [], label=str(payload.get("label") or "series"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/stats/compare")
def stats_compare_endpoint(payload: dict[str, Any] = Body(...)):
    """Two-group Welch t-test + Cohen's d (or chi-square contingency test if table provided)."""
    try:
        if isinstance(payload.get("table"), list):
            return chi_square_contingency(payload["table"])
        return compare_two_groups(
            payload.get("group_a") or [],
            payload.get("group_b") or [],
            label_a=str(payload.get("label_a") or "group_a"),
            label_b=str(payload.get("label_b") or "group_b"),
            permutation_iters=int(payload.get("permutation_iters", 0)),
            seed=int(payload.get("seed", 42)),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/stats/regression")
def stats_regression_endpoint(payload: dict[str, Any] = Body(...)):
    """OLS simple linear regression with slope, intercept, R², residuals & approximate p-value."""
    try:
        return simple_linear_regression(payload.get("x") or [], payload.get("y") or [])
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/omics/explore")
def omics_explore_endpoint(payload: dict[str, Any] = Body(...)):
    """Exploratory expression-matrix analysis: normalization, SVD PCA, clustering, BH-FDR DE, heatmap."""
    try:
        return explore_expression_matrix(
            csv_text=str(payload.get("csv_text") or ""),
            groups=payload.get("groups") if isinstance(payload.get("groups"), dict) else None,
            group_a=payload.get("group_a"),
            group_b=payload.get("group_b"),
            normalization=str(payload.get("normalization") or "log2_cpm"),
            k_clusters=int(payload.get("k_clusters", 2)),
            top_heatmap_n=int(payload.get("top_heatmap_n", 25)),
            delimiter=payload.get("delimiter"),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =========================================================================
# M-WORKFLOW-LEARN-A11Y-QA (v1.4.0): Saved Workflow CRUD & Learning Lab
# =========================================================================

@app.get("/api/v1/workflows/saved")
def list_saved_workflows_endpoint(limit: int = 100):
    """List persistent saved workflows (SQLite WAL, no-store)."""
    items = get_default_workflow_store().list_workflows(limit=limit)
    return {"count": len(items), "workflows": items}


@app.post("/api/v1/workflows/saved")
def create_saved_workflow_endpoint(payload: dict[str, Any] = Body(...)):
    """Create or import a persistent saved workflow definition."""
    store = get_default_workflow_store()
    try:
        if isinstance(payload.get("raw_json"), str):
            return store.import_workflow_json(payload["raw_json"])
        return store.create_workflow(
            name=str(payload.get("name") or ""),
            description=str(payload.get("description") or ""),
            steps=payload.get("steps") or [],
            initial_sequence=payload.get("initial_sequence"),
            initial_id=str(payload.get("initial_id") or "WORKFLOW_SEQ"),
        )
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/workflows/saved/{wf_id}/duplicate")
def duplicate_saved_workflow_endpoint(wf_id: str):
    """Duplicate an existing saved workflow."""
    dup = get_default_workflow_store().duplicate_workflow(wf_id)
    if dup is None:
        raise HTTPException(status_code=404, detail=f"Saved workflow '{wf_id}' not found.")
    return dup


@app.put("/api/v1/workflows/saved/{wf_id}")
def update_saved_workflow_endpoint(wf_id: str, payload: dict[str, Any] = Body(...)):
    """Update a saved workflow's metadata or step definitions."""
    try:
        updated = get_default_workflow_store().update_workflow(
            wf_id,
            name=payload.get("name"),
            description=payload.get("description"),
            steps=payload.get("steps"),
            initial_sequence=payload.get("initial_sequence"),
            initial_id=payload.get("initial_id"),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Saved workflow '{wf_id}' not found.")
    return updated


@app.delete("/api/v1/workflows/saved/{wf_id}")
def delete_saved_workflow_endpoint(wf_id: str):
    """Delete a saved workflow by ID."""
    ok = get_default_workflow_store().delete_workflow(wf_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Saved workflow '{wf_id}' not found.")
    return {"deleted": True, "wf_id": wf_id}


@app.post("/api/v1/workflows/saved/{wf_id}/rerun")
def rerun_saved_workflow_endpoint(wf_id: str):
    """Re-execute a saved workflow and record updated run_count/last_run_at."""
    try:
        return get_default_workflow_store().rerun_workflow(wf_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/learning/scenarios")
def learning_scenarios_endpoint():
    """Return curated 'What Happens If?' scenarios derived from real SŪTRA engines."""
    return Response(content=_cached_learning_scenarios_bytes(), media_type="application/json")


@app.get("/api/v1/learning/quiz")
def learning_quiz_endpoint():
    """Return deterministic self-check quiz items derived from real SŪTRA reference tables."""
    return Response(content=_cached_learning_quiz_bytes(), media_type="application/json")


# Serve SVG favicon at /favicon.ico ahead of static mount to avoid 404
frontend_path = Path(__file__).resolve().parent.parent / "frontend"


@app.get("/favicon.ico", include_in_schema=False)
def favicon_endpoint() -> FileResponse:
    """Serve frontend/icon.svg for browser /favicon.ico requests."""
    return FileResponse(
        path=str(frontend_path / "icon.svg"),
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-cache"},
    )


# Mount static frontend files at root (index.html, app.js, sw.js, etc.)
if frontend_path.is_dir():
    app.mount("/", StaticFiles(directory=str(frontend_path), html=True), name="frontend")


