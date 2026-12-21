"""Persistent SQLite-backed Fetch History and Unified Data Library for SŪTRA.

Reuses the configured ``SUTRA_DB_CACHE_PATH`` SQLite file (ignored by Git).
Tables are created lazily on first access so importing this module never
creates stray runtime files on disk.
Zero FastAPI / Starlette / uvicorn dependencies.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from core.version import SUTRA_VERSION
from databases.cache import resolve_default_cache_path

MAX_DATASET_BYTES = 10 * 1024 * 1024  # 10 MB per stored dataset
MAX_CONTENT_PREVIEW_CHARS = 4000

VALID_DATA_TYPES = frozenset({
    "dna",
    "rna",
    "protein",
    "structure",
    "pathway",
    "reaction",
    "chemical",
    "variant",
    "literature",
    "other",
})

VALID_SOURCES = frozenset({
    "upload",
    "database_retrieved",
    "computed",
})

_SAFE_ZIP_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class DatasetTooLargeError(ValueError):
    """Raised when a dataset payload exceeds MAX_DATASET_BYTES."""


class DatasetNotFoundError(KeyError):
    """Raised when a requested dataset or history entry does not exist."""


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_zip_stem(name: str, fallback: str = "dataset") -> str:
    stem = _SAFE_ZIP_NAME_RE.sub("_", (name or "").strip()).strip("._")
    return (stem or fallback)[:80]


def _classify_fasta_sequence(text: str) -> tuple[str, str]:
    """Return (data_type, file_format) for FASTA text."""
    seq_lines = [ln.strip().upper() for ln in text.splitlines() if ln.strip() and not ln.startswith(">")]
    sample = "".join(seq_lines)[:5000]
    if not sample:
        return "dna", "fasta"
    dna_chars = set("ACGTRYSWKMBDHVN-")
    rna_chars = set("ACGURYSWKMBDHVN-")
    letters = set(sample)
    if "U" in letters and "T" not in letters and letters.issubset(rna_chars):
        return "rna", "fasta"
    if letters.issubset(dna_chars):
        return "dna", "fasta"
    return "protein", "fasta"


def classify_uploaded_file(filename: str, text: str) -> tuple[str, str, list[str]]:
    """Automatically classify an uploaded file into ``(data_type, format, tags)``."""
    lower_name = (filename or "").lower()
    ext = Path(lower_name).suffix
    stripped = (text or "").lstrip()
    head = stripped[:2000]
    tags: list[str] = ["uploaded"]

    # Structure formats
    if ext in (".pdb", ".ent") or head.startswith(("HEADER ", "ATOM  ", "HETATM", "MODEL ")):
        tags.append("structure")
        return "structure", "pdb", tags
    if ext in (".cif", ".mmcif") or head.startswith("data_") or "_atom_site." in head:
        tags.append("structure")
        return "structure", "mmcif", tags

    # Chemical SDF
    if ext in (".sdf", ".mol") or "$$$$" in text[:20000] or "V2000" in head or "V3000" in head:
        tags.append("chemical")
        return "chemical", "sdf", tags

    # GenBank
    if ext in (".gb", ".gbk", ".genbank") or (head.startswith("LOCUS ") and "FEATURES" in text[:10000]):
        tags.append("genbank")
        dtype = "protein" if " aa " in head[:200].lower() else "dna"
        return dtype, "genbank", tags

    # FASTA
    if ext in (".fasta", ".fa", ".fna", ".ffn", ".faa", ".frn") or head.startswith(">"):
        dtype, fmt = _classify_fasta_sequence(stripped)
        tags.append(fmt)
        if ext in (".faa",):
            dtype = "protein"
        elif ext in (".fna", ".ffn"):
            dtype = "dna"
        return dtype, fmt, tags

    # JSON
    if ext == ".json" or head.startswith(("{", "[")):
        tags.append("json")
        low = head.lower()
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                dt = str(parsed.get("data_type") or "").lower()
                if dt in VALID_DATA_TYPES:
                    return dt, "json", tags
                if any(k in parsed for k in ("pathway", "stId", "contained_events")):
                    return "pathway", "json", tags
                if any(k in parsed for k in ("reactions", "rhea-id", "equation")):
                    return "reaction", "json", tags
                if any(k in parsed for k in ("smiles", "molecular_formula", "inchi", "chebi_id", "cid")):
                    return "chemical", "json", tags
                if any(k in parsed for k in ("clinvar_summary", "variations", "mutation")):
                    return "variant", "json", tags
                if any(k in parsed for k in ("articles", "pmid", "pmcid")):
                    return "literature", "json", tags
        except (ValueError, TypeError):
            pass
        if "pathway" in low:
            return "pathway", "json", tags
        return "other", "json", tags

    # CSV / TSV
    if ext in (".csv", ".tsv"):
        fmt = "tsv" if ext == ".tsv" else "csv"
        tags.append(fmt)
        first_line = head.splitlines()[0].lower() if head else ""
        if any(k in first_line for k in ("rsid", "variant", "clinvar", "mutation", "consequence")):
            return "variant", fmt, tags
        if any(k in first_line for k in ("rhea", "equation", "reaction")):
            return "reaction", fmt, tags
        if any(k in first_line for k in ("smiles", "inchi", "formula", "chebi", "pubchem")):
            return "chemical", fmt, tags
        return "other", fmt, tags

    tags.append("text")
    return "other", "txt", tags


def _ext_for_format(fmt: str, data_type: str) -> str:
    f = (fmt or "").lower()
    mapping = {
        "fasta": ".fasta",
        "genbank": ".gb",
        "embl": ".embl",
        "pdb": ".pdb",
        "mmcif": ".cif",
        "sdf": ".sdf",
        "json": ".json",
        "csv": ".csv",
        "tsv": ".tsv",
        "xml": ".xml",
        "txt": ".txt",
    }
    if f in mapping:
        return mapping[f]
    if data_type == "structure":
        return ".pdb"
    if data_type in ("dna", "rna", "protein"):
        return ".fasta"
    return ".json"


class DataStore:
    """Thread-safe SQLite store for Fetch History and Unified Data Library."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else resolve_default_cache_path()
        self._lock = threading.Lock()
        self._initialized = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        if not self._initialized:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS fetch_history (
                    id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    accession_or_query TEXT NOT NULL,
                    facets_json TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    cache_hit INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    record_title TEXT,
                    dataset_id TEXT,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS datasets (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    data_type TEXT NOT NULL,
                    source TEXT NOT NULL,
                    provider TEXT,
                    accession TEXT,
                    content_text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_created ON fetch_history(created_at_utc DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_history_provider ON fetch_history(provider)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_datasets_created ON datasets(created_at_utc DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_datasets_data_type ON datasets(data_type)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_datasets_provider ON datasets(provider)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_datasets_source ON datasets(source)"
            )
            conn.commit()
            self._initialized = True
        return conn

    # ------------------------------------------------------------------
    # Fetch History
    # ------------------------------------------------------------------

    def record_history(
        self,
        provider: str,
        accession_or_query: str,
        facets: Optional[list[str]] = None,
        source_type: str = "database_retrieved",
        status: str = "ok",
        cache_hit: bool = False,
        error_message: Optional[str] = None,
        record_title: Optional[str] = None,
        dataset_id: Optional[str] = None,
    ) -> dict[str, Any]:
        entry_id = uuid.uuid4().hex[:16]
        created = _utc_now()
        facets_list = list(facets or [])
        facets_json = json.dumps(facets_list, allow_nan=False)
        norm_status = "ok" if status == "ok" else "error"
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO fetch_history (
                        id, provider, accession_or_query, facets_json, source_type,
                        status, cache_hit, error_message, record_title, dataset_id, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry_id,
                        provider.lower(),
                        accession_or_query,
                        facets_json,
                        source_type,
                        norm_status,
                        1 if cache_hit else 0,
                        error_message,
                        record_title,
                        dataset_id,
                        created,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "id": entry_id,
            "provider": provider.lower(),
            "accession_or_query": accession_or_query,
            "facets": facets_list,
            "source_type": source_type,
            "status": norm_status,
            "cache_hit": bool(cache_hit),
            "error_message": error_message,
            "record_title": record_title,
            "dataset_id": dataset_id,
            "created_at_utc": created,
        }

    def list_history(
        self,
        provider: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(200, int(limit)))
        offset = max(0, int(offset))
        with self._lock:
            if not self._db_path.exists():
                return {"items": [], "total": 0, "limit": limit, "offset": offset}
            conn = self._connect()
            try:
                clauses: list[str] = []
                params: list[Any] = []
                if provider:
                    clauses.append("LOWER(provider) = ?")
                    params.append(provider.strip().lower())
                if status:
                    clauses.append("LOWER(status) = ?")
                    params.append(status.strip().lower())
                if search:
                    like = f"%{search.strip().lower()}%"
                    clauses.append(
                        "(LOWER(accession_or_query) LIKE ? OR LOWER(COALESCE(record_title, '')) LIKE ? OR LOWER(provider) LIKE ?)"
                    )
                    params.extend([like, like, like])
                where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                total = conn.execute(
                    f"SELECT COUNT(*) FROM fetch_history {where}", params
                ).fetchone()[0]
                rows = conn.execute(
                    f"SELECT * FROM fetch_history {where} ORDER BY created_at_utc DESC, rowid DESC LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
                items = [
                    {
                        "id": r["id"],
                        "provider": r["provider"],
                        "accession_or_query": r["accession_or_query"],
                        "facets": json.loads(r["facets_json"]),
                        "source_type": r["source_type"],
                        "status": r["status"],
                        "cache_hit": bool(r["cache_hit"]),
                        "error_message": r["error_message"],
                        "record_title": r["record_title"],
                        "dataset_id": r["dataset_id"],
                        "created_at_utc": r["created_at_utc"],
                    }
                    for r in rows
                ]
                return {"items": items, "total": total, "limit": limit, "offset": offset}
            finally:
                conn.close()

    def delete_history_entry(self, history_id: str) -> bool:
        with self._lock:
            if not self._db_path.exists():
                return False
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM fetch_history WHERE id = ?", (history_id,))
                conn.commit()
                return (cur.rowcount or 0) > 0
            finally:
                conn.close()

    def clear_history(self) -> int:
        with self._lock:
            if not self._db_path.exists():
                return 0
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM fetch_history")
                conn.commit()
                return cur.rowcount or 0
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # Unified Data Library (datasets)
    # ------------------------------------------------------------------

    def save_dataset(
        self,
        label: str,
        content_text: str,
        data_type: str = "other",
        source: str = "upload",
        provider: Optional[str] = None,
        accession: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        tags: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        raw_bytes = content_text.encode("utf-8")
        size_bytes = len(raw_bytes)
        if size_bytes > MAX_DATASET_BYTES:
            raise DatasetTooLargeError(
                f"Dataset '{label}' ({size_bytes / (1024 * 1024):.2f} MB) exceeds maximum allowed size "
                f"({MAX_DATASET_BYTES / (1024 * 1024):.1f} MB)."
            )
        norm_type = (data_type or "other").strip().lower()
        if norm_type not in VALID_DATA_TYPES:
            norm_type = "other"
        norm_source = (source or "upload").strip().lower()
        if norm_source not in VALID_SOURCES:
            norm_source = "upload"
        ds_id = uuid.uuid4().hex[:16]
        created = _utc_now()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        meta_obj = dict(metadata or {})
        tags_list = sorted({str(t).strip().lower() for t in (tags or []) if str(t).strip()})
        meta_json = json.dumps(meta_obj, allow_nan=False)
        tags_json = json.dumps(tags_list, allow_nan=False)

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO datasets (
                        id, label, data_type, source, provider, accession,
                        content_text, metadata_json, tags_json, size_bytes, sha256, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ds_id,
                        (label or "Untitled Dataset").strip()[:200],
                        norm_type,
                        norm_source,
                        provider.lower() if provider else None,
                        accession,
                        content_text,
                        meta_json,
                        tags_json,
                        size_bytes,
                        digest,
                        created,
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "id": ds_id,
            "label": (label or "Untitled Dataset").strip()[:200],
            "data_type": norm_type,
            "source": norm_source,
            "provider": provider.lower() if provider else None,
            "accession": accession,
            "metadata": meta_obj,
            "tags": tags_list,
            "size_bytes": size_bytes,
            "sha256": digest,
            "created_at_utc": created,
            "preview": content_text[:MAX_CONTENT_PREVIEW_CHARS],
        }

    def list_datasets(
        self,
        data_type: Optional[str] = None,
        tag: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        limit = max(1, min(200, int(limit)))
        offset = max(0, int(offset))
        with self._lock:
            if not self._db_path.exists():
                return {"items": [], "total": 0, "limit": limit, "offset": offset}
            conn = self._connect()
            try:
                clauses: list[str] = []
                params: list[Any] = []
                if data_type:
                    clauses.append("LOWER(data_type) = ?")
                    params.append(data_type.strip().lower())
                if tag:
                    clauses.append("LOWER(tags_json) LIKE ?")
                    params.append(f'%"{tag.strip().lower()}"%')
                if search:
                    like = f"%{search.strip().lower()}%"
                    clauses.append(
                        "(LOWER(label) LIKE ? OR LOWER(COALESCE(accession, '')) LIKE ? OR LOWER(COALESCE(provider, '')) LIKE ?)"
                    )
                    params.extend([like, like, like])
                where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
                total = conn.execute(
                    f"SELECT COUNT(*) FROM datasets {where}", params
                ).fetchone()[0]
                rows = conn.execute(
                    f"""
                    SELECT id, label, data_type, source, provider, accession,
                           metadata_json, tags_json, size_bytes, sha256, created_at_utc
                    FROM datasets {where}
                    ORDER BY created_at_utc DESC, rowid DESC
                    LIMIT ? OFFSET ?
                    """,
                    params + [limit, offset],
                ).fetchall()
                items = [
                    {
                        "id": r["id"],
                        "label": r["label"],
                        "data_type": r["data_type"],
                        "source": r["source"],
                        "provider": r["provider"],
                        "accession": r["accession"],
                        "metadata": json.loads(r["metadata_json"]),
                        "tags": json.loads(r["tags_json"]),
                        "size_bytes": r["size_bytes"],
                        "sha256": r["sha256"],
                        "created_at_utc": r["created_at_utc"],
                    }
                    for r in rows
                ]
                return {"items": items, "total": total, "limit": limit, "offset": offset}
            finally:
                conn.close()

    def get_dataset(self, dataset_id: str) -> dict[str, Any]:
        with self._lock:
            if not self._db_path.exists():
                raise DatasetNotFoundError(f"Dataset '{dataset_id}' not found.")
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM datasets WHERE id = ?", (dataset_id,)
                ).fetchone()
                if row is None:
                    raise DatasetNotFoundError(f"Dataset '{dataset_id}' not found.")
                return {
                    "id": row["id"],
                    "label": row["label"],
                    "data_type": row["data_type"],
                    "source": row["source"],
                    "provider": row["provider"],
                    "accession": row["accession"],
                    "content_text": row["content_text"],
                    "metadata": json.loads(row["metadata_json"]),
                    "tags": json.loads(row["tags_json"]),
                    "size_bytes": row["size_bytes"],
                    "sha256": row["sha256"],
                    "created_at_utc": row["created_at_utc"],
                }
            finally:
                conn.close()

    def delete_dataset(self, dataset_id: str) -> bool:
        with self._lock:
            if not self._db_path.exists():
                return False
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
                conn.commit()
                return (cur.rowcount or 0) > 0
            finally:
                conn.close()

    def build_export_zip(self, dataset_ids: list[str]) -> tuple[bytes, dict[str, Any]]:
        """Package selected datasets + MANIFEST.json (with SHA-256 checksums) into a ZIP."""
        if not dataset_ids:
            raise ValueError("No dataset IDs provided for ZIP export.")
        records: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for did in dataset_ids:
            if did in seen_ids:
                continue
            seen_ids.add(did)
            records.append(self.get_dataset(did))

        buf = io.BytesIO()
        manifest_entries: list[dict[str, Any]] = []
        used_names: set[str] = set()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rec in records:
                meta = rec.get("metadata") or {}
                fmt = str(meta.get("format") or "")
                ext = _ext_for_format(fmt, rec["data_type"])
                stem = _sanitize_zip_stem(rec["label"] or rec["accession"] or rec["id"])
                arc_name = f"datasets/{stem}_{rec['id'][:6]}{ext}"
                if arc_name in used_names:
                    arc_name = f"datasets/{rec['id']}{ext}"
                used_names.add(arc_name)
                zf.writestr(arc_name, rec["content_text"].encode("utf-8"))
                manifest_entries.append({
                    "dataset_id": rec["id"],
                    "archive_path": arc_name,
                    "label": rec["label"],
                    "data_type": rec["data_type"],
                    "source": rec["source"],
                    "provider": rec["provider"],
                    "accession": rec["accession"],
                    "tags": rec["tags"],
                    "size_bytes": rec["size_bytes"],
                    "sha256": rec["sha256"],
                    "created_at_utc": rec["created_at_utc"],
                    "provenance": meta.get("provenance"),
                })

            manifest = {
                "bundle_type": "sutra_data_library_export",
                "sutra_version": SUTRA_VERSION,
                "exported_at_utc": _utc_now(),
                "dataset_count": len(manifest_entries),
                "entries": manifest_entries,
            }
            zf.writestr("MANIFEST.json", json.dumps(manifest, indent=2, allow_nan=False))

        return buf.getvalue(), manifest


_DEFAULT_STORE: Optional[DataStore] = None
_DEFAULT_STORE_LOCK = threading.Lock()


def get_default_store() -> DataStore:
    """Return the process-wide default DataStore reusing SUTRA_DB_CACHE_PATH."""
    global _DEFAULT_STORE
    with _DEFAULT_STORE_LOCK:
        target = resolve_default_cache_path()
        if _DEFAULT_STORE is None or _DEFAULT_STORE.db_path != target:
            _DEFAULT_STORE = DataStore(db_path=target)
        return _DEFAULT_STORE
