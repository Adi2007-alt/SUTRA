"""Git-like immutable experiment run versioning (v1 -> v2 -> v3) for SŪTRA.

Pure Python, zero web-framework imports.
Uses SQLite WAL mode, synchronous=NORMAL, busy_timeout=5000, and indexes.
Reuses ``databases.cache.resolve_default_cache_path()`` by default.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from core.version import SUTRA_VERSION
from databases.cache import resolve_default_cache_path

MAX_JSON_FIELD_BYTES = 256 * 1024


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _compute_input_hash(module: str, parameters: dict[str, Any], result_summary: dict[str, Any]) -> str:
    payload = _canonical_json({"module": module, "parameters": parameters, "summary": result_summary})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _check_size(encoded: str, field_name: str) -> None:
    if len(encoded.encode("utf-8")) > MAX_JSON_FIELD_BYTES:
        raise ValueError(f"{field_name} exceeds maximum size ({MAX_JSON_FIELD_BYTES // 1024} KB).")


def _row_to_run(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "run_id": row["run_id"],
        "root_id": row["root_id"],
        "parent_run_id": row["parent_run_id"],
        "project_id": row["project_id"],
        "version_num": int(row["version_num"]),
        "version_tag": f"v{int(row['version_num'])}",
        "label": row["label"],
        "module": row["module"],
        "input_hash": row["input_hash"],
        "parameters": json.loads(row["parameters_json"] or "{}"),
        "metrics": json.loads(row["metrics_json"] or "{}"),
        "result_summary": json.loads(row["result_summary_json"] or "{}"),
        "notes": row["notes"] or "",
        "sutra_version": row["sutra_version"] or SUTRA_VERSION,
        "created_at": row["created_at"],
    }


def _flatten_dict(d: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten_dict(v, prefix=key))
        else:
            out[key] = v
    return out


def diff_runs(run_a: dict[str, Any], run_b: dict[str, Any]) -> dict[str, Any]:
    """Compute structured parameter diff, metric delta table, and result summary diff."""
    params_a = _flatten_dict(run_a.get("parameters") or {})
    params_b = _flatten_dict(run_b.get("parameters") or {})
    param_keys = sorted(set(params_a) | set(params_b))
    parameter_diff: list[dict[str, Any]] = []
    for k in param_keys:
        in_a = k in params_a
        in_b = k in params_b
        va = params_a.get(k)
        vb = params_b.get(k)
        if in_a and not in_b:
            status = "removed"
        elif in_b and not in_a:
            status = "added"
        elif va != vb:
            status = "changed"
        else:
            continue
        parameter_diff.append({"key": k, "status": status, "a": va, "b": vb})

    metrics_a = _flatten_dict(run_a.get("metrics") or {})
    metrics_b = _flatten_dict(run_b.get("metrics") or {})
    metric_keys = sorted(set(metrics_a) | set(metrics_b))
    metric_deltas: list[dict[str, Any]] = []
    for k in metric_keys:
        va = metrics_a.get(k)
        vb = metrics_b.get(k)
        delta: Optional[float] = None
        pct_change: Optional[float] = None
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and not isinstance(va, bool) and not isinstance(vb, bool):
            delta = round(float(vb) - float(va), 6)
            if va != 0:
                pct_change = round(((float(vb) - float(va)) / abs(float(va))) * 100.0, 2)
        metric_deltas.append({
            "metric": k,
            "a": va,
            "b": vb,
            "delta": delta,
            "pct_change": pct_change,
            "changed": va != vb,
        })

    sum_a = _flatten_dict(run_a.get("result_summary") or {})
    sum_b = _flatten_dict(run_b.get("result_summary") or {})
    result_diff: list[dict[str, Any]] = []
    for k in sorted(set(sum_a) | set(sum_b)):
        va = sum_a.get(k)
        vb = sum_b.get(k)
        if va != vb:
            result_diff.append({"field": k, "a": va, "b": vb})

    return {
        "schema_version": "1.0",
        "evidence_type": "computed",
        "run_a": {
            "run_id": run_a.get("run_id"),
            "root_id": run_a.get("root_id"),
            "version_num": run_a.get("version_num"),
            "version_tag": run_a.get("version_tag"),
            "label": run_a.get("label"),
            "module": run_a.get("module"),
            "input_hash": run_a.get("input_hash"),
            "created_at": run_a.get("created_at"),
        },
        "run_b": {
            "run_id": run_b.get("run_id"),
            "root_id": run_b.get("root_id"),
            "version_num": run_b.get("version_num"),
            "version_tag": run_b.get("version_tag"),
            "label": run_b.get("label"),
            "module": run_b.get("module"),
            "input_hash": run_b.get("input_hash"),
            "created_at": run_b.get("created_at"),
        },
        "same_lineage": bool(run_a.get("root_id") and run_a.get("root_id") == run_b.get("root_id")),
        "input_changed": run_a.get("input_hash") != run_b.get("input_hash"),
        "parameter_diff": parameter_diff,
        "parameter_change_count": len(parameter_diff),
        "metric_deltas": metric_deltas,
        "result_diff": result_diff,
    }


class RunVersionStore:
    """Thread-safe SQLite store for immutable versioned experiment runs."""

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
                CREATE TABLE IF NOT EXISTS analysis_runs (
                    run_id TEXT PRIMARY KEY,
                    root_id TEXT NOT NULL,
                    parent_run_id TEXT,
                    project_id TEXT,
                    version_num INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    module TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    parameters_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    result_summary_json TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    sutra_version TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_root ON analysis_runs (root_id, version_num)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_project ON analysis_runs (project_id, created_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_module ON analysis_runs (module, created_at DESC)")
            conn.commit()
            self._initialized_paths.add(key)
        return conn

    def save_run(
        self,
        *,
        label: str,
        module: str,
        parameters: Optional[dict[str, Any]] = None,
        metrics: Optional[dict[str, Any]] = None,
        result_summary: Optional[dict[str, Any]] = None,
        parent_run_id: Optional[str] = None,
        project_id: Optional[str] = None,
        input_hash: Optional[str] = None,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_label = str(label or "").strip()[:160]
        clean_module = str(module or "").strip()[:80]
        if not clean_label:
            raise ValueError("Run label cannot be empty.")
        if not clean_module:
            raise ValueError("Run module cannot be empty.")

        params_obj = parameters if isinstance(parameters, dict) else {}
        metrics_obj = metrics if isinstance(metrics, dict) else {}
        summary_obj = result_summary if isinstance(result_summary, dict) else {}
        params_json = _canonical_json(params_obj)
        metrics_json = _canonical_json(metrics_obj)
        summary_json = _canonical_json(summary_obj)
        _check_size(params_json, "parameters")
        _check_size(metrics_json, "metrics")
        _check_size(summary_json, "result_summary")

        run_id = uuid.uuid4().hex[:16]
        eff_hash = str(input_hash).strip()[:64] if input_hash else _compute_input_hash(clean_module, params_obj, summary_obj)
        clean_notes = str(notes or "")[:4000]
        clean_project = str(project_id).strip()[:64] if project_id else None
        clean_parent = str(parent_run_id).strip()[:64] if parent_run_id else None
        now = _utc_now()

        with self._lock:
            with self._connect() as conn:
                if clean_parent:
                    parent = conn.execute(
                        "SELECT root_id, project_id FROM analysis_runs WHERE run_id = ?",
                        (clean_parent,),
                    ).fetchone()
                    if parent is None:
                        raise ValueError(f"Parent run '{clean_parent}' not found.")
                    root_id = str(parent["root_id"])
                    if clean_project is None and parent["project_id"]:
                        clean_project = str(parent["project_id"])
                    max_ver = conn.execute(
                        "SELECT COALESCE(MAX(version_num), 0) FROM analysis_runs WHERE root_id = ?",
                        (root_id,),
                    ).fetchone()[0]
                    version_num = int(max_ver) + 1
                else:
                    root_id = run_id
                    version_num = 1

                conn.execute(
                    """
                    INSERT INTO analysis_runs (
                        run_id, root_id, parent_run_id, project_id, version_num,
                        label, module, input_hash, parameters_json, metrics_json,
                        result_summary_json, notes, sutra_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        root_id,
                        clean_parent,
                        clean_project,
                        version_num,
                        clean_label,
                        clean_module,
                        eff_hash,
                        params_json,
                        metrics_json,
                        summary_json,
                        clean_notes,
                        SUTRA_VERSION,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM analysis_runs WHERE run_id = ?", (run_id,)).fetchone()
                return _row_to_run(row)

    def get_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM analysis_runs WHERE run_id = ?", (run_id,)).fetchone()
                return _row_to_run(row) if row is not None else None

    def get_lineage(self, root_id: str) -> list[dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                # Allow caller to pass either a root_id or any child run_id
                found = conn.execute("SELECT root_id FROM analysis_runs WHERE run_id = ? OR root_id = ? LIMIT 1", (root_id, root_id)).fetchone()
                if found is None:
                    return []
                eff_root = str(found["root_id"])
                rows = conn.execute(
                    "SELECT * FROM analysis_runs WHERE root_id = ? ORDER BY version_num ASC, created_at ASC",
                    (eff_root,),
                ).fetchall()
                return [_row_to_run(r) for r in rows]

    def list_runs(
        self,
        *,
        project_id: Optional[str] = None,
        module: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        eff_limit = max(1, min(500, int(limit)))
        clauses: list[str] = []
        args: list[Any] = []
        if project_id:
            clauses.append("project_id = ?")
            args.append(project_id)
        if module:
            clauses.append("module = ?")
            args.append(module)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM analysis_runs {where} ORDER BY created_at DESC LIMIT ?"
        args.append(eff_limit)
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(sql, tuple(args)).fetchall()
                return [_row_to_run(r) for r in rows]


_DEFAULT_RUN_STORE = RunVersionStore()


def get_default_run_store() -> RunVersionStore:
    return _DEFAULT_RUN_STORE
