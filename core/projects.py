"""Persistent SQLite-backed Projects Manager with lossless archive export/import.

Pure Python, zero web-framework imports.
Reuses ``SUTRA_DB_CACHE_PATH`` via ``databases.cache.resolve_default_cache_path()``
(tables created lazily on first use).
Lossless archives preserve raw input files, results, reports, metadata, workflow
definitions, README.txt, and SHA-256 manifest.json, with Zip-Slip/Tar-Slip and
size-bomb guards on import.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import tarfile
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from core.version import SUTRA_VERSION
from databases.cache import resolve_default_cache_path
from file_io.structured import extract_tar_gz_safe
from reporting.center import generate_report

MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 200


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ProjectStore:
    """Thread-safe SQLite repository for named SŪTRA projects."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self._explicit_path = Path(db_path) if db_path else None
        self._lock = threading.Lock()
        self._initialized_paths: set[str] = set()

    def _path(self) -> Path:
        return self._explicit_path if self._explicit_path is not None else resolve_default_cache_path()

    def _connect(self) -> sqlite3.Connection:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        key = str(path.resolve())
        if key not in self._initialized_paths:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    linked_dataset_ids_json TEXT NOT NULL DEFAULT '[]',
                    snapshots_json TEXT NOT NULL DEFAULT '[]',
                    workflow_runs_json TEXT NOT NULL DEFAULT '[]',
                    raw_inputs_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_updated ON projects(updated_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at DESC)"
            )
            conn.commit()
            self._initialized_paths.add(key)
        return conn

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "project_id": row["project_id"],
            "name": row["name"],
            "description": row["description"],
            "tags": json.loads(row["tags_json"] or "[]"),
            "notes": row["notes"],
            "linked_dataset_ids": json.loads(row["linked_dataset_ids_json"] or "[]"),
            "snapshots": json.loads(row["snapshots_json"] or "[]"),
            "workflow_runs": json.loads(row["workflow_runs_json"] or "[]"),
            "raw_inputs": json.loads(row["raw_inputs_json"] or "{}"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_project(
        self,
        name: str,
        *,
        description: str = "",
        tags: Optional[list[str]] = None,
        notes: str = "",
        linked_dataset_ids: Optional[list[str]] = None,
        snapshots: Optional[list[dict[str, Any]]] = None,
        workflow_runs: Optional[list[dict[str, Any]]] = None,
        raw_inputs: Optional[dict[str, str]] = None,
        project_id: Optional[str] = None,
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Project name must not be empty.")
        pid = project_id or str(uuid.uuid4())
        now = _utc_now()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO projects (
                        project_id, name, description, tags_json, notes,
                        linked_dataset_ids_json, snapshots_json, workflow_runs_json,
                        raw_inputs_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid,
                        clean_name[:160],
                        (description or "")[:2000],
                        json.dumps(list(tags or [])[:30]),
                        (notes or "")[:10000],
                        json.dumps(list(linked_dataset_ids or [])[:200]),
                        json.dumps(list(snapshots or [])[:100], default=str),
                        json.dumps(list(workflow_runs or [])[:100], default=str),
                        json.dumps(dict(raw_inputs or {}), default=str),
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM projects WHERE project_id = ?", (pid,)).fetchone()
                return self._row_to_dict(row)
            finally:
                conn.close()

    def list_projects(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?",
                    (max(1, min(500, int(limit))),),
                ).fetchall()
                return [self._row_to_dict(r) for r in rows]
            finally:
                conn.close()

    def get_project(self, project_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT * FROM projects WHERE project_id = ?", (project_id,)).fetchone()
                return self._row_to_dict(row) if row else None
            finally:
                conn.close()

    def update_project(self, project_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_project(project_id)
        if not current:
            raise KeyError(f"Project '{project_id}' not found.")
        name = str(updates.get("name", current["name"])).strip()
        if not name:
            raise ValueError("Project name must not be empty.")
        desc = str(updates.get("description", current["description"]))[:2000]
        notes = str(updates.get("notes", current["notes"]))[:10000]
        tags = list(updates.get("tags", current["tags"]))[:30]
        linked = list(updates.get("linked_dataset_ids", current["linked_dataset_ids"]))[:200]
        snapshots = list(current["snapshots"])
        if "append_snapshot" in updates and isinstance(updates["append_snapshot"], dict):
            snap = dict(updates["append_snapshot"])
            snap.setdefault("recorded_at", _utc_now())
            snapshots.append(snap)
        elif "snapshots" in updates and isinstance(updates["snapshots"], list):
            snapshots = updates["snapshots"]
        wfs = list(current["workflow_runs"])
        if "append_workflow" in updates and isinstance(updates["append_workflow"], dict):
            wfs.append(updates["append_workflow"])
        elif "workflow_runs" in updates and isinstance(updates["workflow_runs"], list):
            wfs = updates["workflow_runs"]
        raw_inputs = dict(current["raw_inputs"])
        if "raw_inputs" in updates and isinstance(updates["raw_inputs"], dict):
            raw_inputs.update({str(k): str(v) for k, v in updates["raw_inputs"].items()})
        now = _utc_now()
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    UPDATE projects
                    SET name=?, description=?, tags_json=?, notes=?,
                        linked_dataset_ids_json=?, snapshots_json=?, workflow_runs_json=?,
                        raw_inputs_json=?, updated_at=?
                    WHERE project_id=?
                    """,
                    (
                        name[:160],
                        desc,
                        json.dumps(tags),
                        notes,
                        json.dumps(linked),
                        json.dumps(snapshots[-100:], default=str),
                        json.dumps(wfs[-100:], default=str),
                        json.dumps(raw_inputs, default=str),
                        now,
                        project_id,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM projects WHERE project_id = ?", (project_id,)).fetchone()
                return self._row_to_dict(row)
            finally:
                conn.close()

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM projects WHERE project_id = ?", (project_id,))
                conn.commit()
                return cur.rowcount > 0
            finally:
                conn.close()

    def export_project_archive(self, project_id: str, fmt: str = "sutra_zip") -> tuple[bytes, str, str]:
        """Export a named project as a lossless .sutra.zip or .tar.gz with SHA-256 manifest."""
        proj = self.get_project(project_id)
        if not proj:
            raise KeyError(f"Project '{project_id}' not found.")
        f = (fmt or "sutra_zip").strip().lower()
        if f not in ("sutra_zip", "zip", "tar_gz", "tgz"):
            raise ValueError("Archive format must be 'sutra_zip' or 'tar_gz'.")

        slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in proj["name"].lower()).strip("_") or "project"
        slug = slug[:48]
        bundle_summary = {
            "project_name": proj["name"],
            "description": proj["description"],
            "tags": proj["tags"],
            "snapshot_count": len(proj["snapshots"]),
            "workflow_run_count": len(proj["workflow_runs"]),
            "linked_dataset_count": len(proj["linked_dataset_ids"]),
            "notes": proj["notes"][:500],
        }
        md_bytes, _, _ = generate_report(bundle_summary, fmt="md", title=f"Project: {proj['name']}")
        html_bytes, _, _ = generate_report(bundle_summary, fmt="html", title=f"Project: {proj['name']}")

        files: dict[str, bytes] = {
            "README.txt": (
                f"SŪTRA Lossless Project Archive\n"
                f"Project: {proj['name']} ({proj['project_id']})\n"
                f"SŪTRA Version: {SUTRA_VERSION}\n"
                f"Updated UTC: {proj['updated_at']}\n\n"
                "Folders: input/, results/, reports/, metadata/, workflow/, manifest.json\n"
            ).encode("utf-8"),
            "metadata/project.json": json.dumps(proj, indent=2, default=str).encode("utf-8"),
            "results/snapshots.json": json.dumps(proj["snapshots"], indent=2, default=str).encode("utf-8"),
            "workflow/runs.json": json.dumps(proj["workflow_runs"], indent=2, default=str).encode("utf-8"),
            "reports/summary.md": md_bytes,
            "reports/summary.html": html_bytes,
        }
        for raw_name, raw_content in sorted((proj.get("raw_inputs") or {}).items()):
            safe_name = os.path.basename(raw_name.replace("\\", "/")) or "input.txt"
            files[f"input/{safe_name}"] = str(raw_content).encode("utf-8")

        manifest = {
            "schema_version": "1.0",
            "package_type": "sutra_project_archive",
            "sutra_version": SUTRA_VERSION,
            "project_id": proj["project_id"],
            "project_name": proj["name"],
            "exported_utc": _utc_now(),
            "files": {name: {"size_bytes": len(content), "sha256": _sha256(content)} for name, content in sorted(files.items())},
        }
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")

        if f in ("tar_gz", "tgz"):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tf:
                for name, content in [("manifest.json", manifest_bytes), *sorted(files.items())]:
                    ti = tarfile.TarInfo(name=name)
                    ti.size = len(content)
                    tf.addfile(ti, io.BytesIO(content))
            return buf.getvalue(), "application/gzip", f"{slug}.tar.gz"

        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", manifest_bytes)
            for name, content in sorted(files.items()):
                zf.writestr(name, content)
        return zbuf.getvalue(), "application/zip", f"{slug}.sutra.zip"

    def import_project_archive(self, archive_bytes: bytes, filename: str = "project.sutra.zip") -> dict[str, Any]:
        """Safely validate checksums & traversal guards and restore a project archive."""
        if len(archive_bytes) > MAX_ARCHIVE_BYTES:
            raise ValueError("Archive exceeds maximum allowed size (50 MB).")

        files: dict[str, bytes] = {}
        fn_low = (filename or "").lower()
        if fn_low.endswith((".tar.gz", ".tgz")) or archive_bytes[:2] == b"\x1f\x8b":
            files = extract_tar_gz_safe(archive_bytes, max_bytes=MAX_ARCHIVE_BYTES, max_entries=MAX_ARCHIVE_ENTRIES)
        else:
            try:
                with zipfile.ZipFile(io.BytesIO(archive_bytes), mode="r") as zf:
                    infos = zf.infolist()
                    if len(infos) > MAX_ARCHIVE_ENTRIES:
                        raise ValueError(f"ZIP contains too many entries ({len(infos)} > {MAX_ARCHIVE_ENTRIES}).")
                    total = 0
                    for info in infos:
                        name = info.filename.replace("\\", "/")
                        norm = os.path.normpath(name).replace("\\", "/")
                        if norm == ".." or norm.startswith("../") or "/../" in norm or norm.startswith("/") or ":" in norm:
                            raise ValueError(f"Unsafe path detected inside ZIP (Zip-Slip guard): {info.filename}")
                        total += info.file_size
                        if total > MAX_ARCHIVE_BYTES:
                            raise ValueError("ZIP uncompressed size exceeds safety guard (50 MB).")
                        if not info.is_dir():
                            files[norm] = zf.read(info.filename)
            except zipfile.BadZipFile as exc:
                raise ValueError("Invalid or corrupt archive file (expected .sutra.zip or .tar.gz).") from exc

        if "manifest.json" not in files:
            raise ValueError("Invalid project archive: missing manifest.json.")
        manifest = json.loads(files["manifest.json"].decode("utf-8"))
        for fname, meta in (manifest.get("files") or {}).items():
            if fname not in files:
                raise ValueError(f"Archive integrity error: missing file '{fname}'.")
            if _sha256(files[fname]) != meta.get("sha256"):
                raise ValueError(f"Archive integrity error: SHA-256 mismatch for '{fname}'.")

        proj_data: dict[str, Any] = {}
        if "metadata/project.json" in files:
            proj_data = json.loads(files["metadata/project.json"].decode("utf-8"))

        restored_inputs = {
            os.path.basename(k): v.decode("utf-8", errors="replace")
            for k, v in files.items()
            if k.startswith("input/")
        }
        if not restored_inputs and isinstance(proj_data.get("raw_inputs"), dict):
            restored_inputs = proj_data["raw_inputs"]

        created = self.create_project(
            name=str(proj_data.get("name") or manifest.get("project_name") or "Imported Project"),
            description=str(proj_data.get("description") or ""),
            tags=list(proj_data.get("tags") or []),
            notes=str(proj_data.get("notes") or ""),
            linked_dataset_ids=list(proj_data.get("linked_dataset_ids") or []),
            snapshots=list(proj_data.get("snapshots") or []),
            workflow_runs=list(proj_data.get("workflow_runs") or []),
            raw_inputs=restored_inputs,
        )
        return {
            "valid": True,
            "verified_file_count": len(manifest.get("files") or {}),
            "project": created,
        }


_DEFAULT_STORE = ProjectStore()


def get_default_project_store() -> ProjectStore:
    """Return the process-wide default ProjectStore instance."""
    return _DEFAULT_STORE
