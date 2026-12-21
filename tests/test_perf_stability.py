"""Performance, stability, concurrency, compression, caching, and SQLite WAL tests for v1.0.1."""

from __future__ import annotations

import ast
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.jobs import JobManager
from core.projects import ProjectStore
from core.version import SUTRA_VERSION
from databases.cache import DatabaseCache
from databases.store import DataStore

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_cold_start_concurrent_no_deadlock():
    """Fresh Python subprocess firing >=12 concurrent requests must return 0 HTTP 500s / _DeadlockError."""
    script = r"""
import concurrent.futures, json
from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware
import api.main

captured = []
class CatchMW(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        try:
            return await call_next(request)
        except Exception as exc:
            captured.append(f"{type(exc).__module__}.{type(exc).__name__}: {exc}")
            raise

api.main.app.add_middleware(CatchMW)
tc = TestClient(api.main.app, raise_server_exceptions=False)
endpoints = [
    "/api/v1/db/providers",
    "/api/v1/history?limit=100",
    "/api/v1/library?limit=100",
    "/api/v1/db/cache/stats",
    "/api/v1/rna/ncrna/catalog",
    "/api/v1/codons",
    "/api/v1/amino-acids",
] * 4

with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
    results = list(ex.map(lambda ep: (ep, tc.get(ep).status_code), endpoints))

bad = [r for r in results if r[1] != 200]
print(json.dumps({"total": len(results), "bad": bad, "captured": captured}))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Subprocess failed: {proc.stderr}"
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["total"] >= 12
    assert payload["bad"] == [], f"Non-200 responses under concurrency: {payload['bad']}"
    assert payload["captured"] == [], f"Exceptions under concurrency: {payload['captured']}"


def test_api_main_has_no_function_local_imports():
    """Prevent reintroduction of lazy function-local imports that cause _ModuleLock deadlocks."""
    tree = ast.parse((ROOT / "api" / "main.py").read_text(encoding="utf-8"))
    local_imports = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(node):
                if isinstance(sub, (ast.Import, ast.ImportFrom)):
                    local_imports.append((node.name, sub.lineno))
    assert local_imports == [], f"Unexpected function-local imports in api/main.py: {local_imports}"


def test_gzip_compression_for_app_js_and_large_json():
    """GZipMiddleware compresses app.js and large JSON payloads when Accept-Encoding: gzip is sent."""
    headers = {"Accept-Encoding": "gzip"}
    js_resp = client.get("/app.js", headers=headers)
    assert js_resp.status_code == 200
    assert js_resp.headers.get("content-encoding") == "gzip"
    # Verify decoded content is real JS and wire response is gzip-compressed
    assert len(js_resp.text) > 100_000
    assert js_resp.headers.get("content-encoding") == "gzip"
    assert "vary" in js_resp.headers and "accept-encoding" in js_resp.headers["vary"].lower()
    raw_len = len(js_resp.content)
    # Streaming check to confirm compressed wire bytes < 30% of decoded bytes
    with client.stream("GET", "/app.js", headers=headers) as sresp:
        assert sresp.headers.get("content-encoding") == "gzip"
        wire_bytes = b"".join(sresp.iter_raw())
    assert 0 < len(wire_bytes) < raw_len * 0.35

    codons_resp = client.get("/api/v1/codons", headers=headers)
    assert codons_resp.status_code == 200
    assert codons_resp.headers.get("content-encoding") == "gzip"
    codons_cl = int(codons_resp.headers.get("content-length", "0"))
    assert 0 < codons_cl < len(codons_resp.content)
    assert codons_resp.json()["total_codons"] == 64


def test_cache_control_and_process_time_headers():
    """Verify Cache-Control policy and numeric X-Process-Time-Ms header across static & dynamic routes."""
    immutable_paths = [
        "/api/v1/codons",
        "/api/v1/amino-acids",
        "/api/v1/damage/catalog",
        "/api/v1/rna/ncrna/catalog",
        "/api/v1/dna/restriction/enzymes",
        "/api/v1/biology/cells",
        "/api/v1/biology/cells/prokaryote",
        "/api/v1/biology/organisms",
        "/api/v1/knowledge/pathways",
        "/api/v1/knowledge/pathways/central_dogma",
        "/api/v1/db/providers",
        "/api/v1/structure/process/G?molecule_type=rna",
    ]
    for path in immutable_paths:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        cc = resp.headers.get("cache-control", "")
        assert "max-age=" in cc and "public" in cc, f"Unexpected Cache-Control on {path}: {cc}"
        pt = resp.headers.get("x-process-time-ms")
        assert pt is not None and float(pt) >= 0.0

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("cache-control") == "no-cache"
    assert float(sw_resp.headers["x-process-time-ms"]) >= 0.0

    for dynamic_path in ("/api/v1/history", "/api/v1/library", "/api/v1/projects", "/api/v1/jobs", "/api/v1/db/cache/stats"):
        resp = client.get(dynamic_path)
        assert resp.status_code == 200, f"{dynamic_path} returned {resp.status_code}"
        cc = resp.headers.get("cache-control", "")
        assert "no-store" in cc, f"Dynamic route {dynamic_path} should be no-store, got: {cc}"
        assert float(resp.headers["x-process-time-ms"]) >= 0.0


def test_sqlite_wal_mode_enabled_on_all_stores(tmp_path: Path):
    """DataStore, DatabaseCache, JobManager, and ProjectStore must enable SQLite WAL mode."""
    store = DataStore(db_path=tmp_path / "store.sqlite3")
    store.record_history(provider="ncbi", accession_or_query="NM_000207.3", status="ok")
    with sqlite3.connect(str(tmp_path / "store.sqlite3")) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"

    cache = DatabaseCache(db_path=tmp_path / "cache.sqlite3")
    cache.set("test", "k1", {"ok": True})
    with sqlite3.connect(str(tmp_path / "cache.sqlite3")) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"

    jm = JobManager(db_path=tmp_path / "jobs.sqlite3")
    jm.list_jobs()
    with sqlite3.connect(str(tmp_path / "jobs.sqlite3")) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"

    ps = ProjectStore(db_path=tmp_path / "projects.sqlite3")
    ps.list_projects()
    with sqlite3.connect(str(tmp_path / "projects.sqlite3")) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"


def test_sw_and_app_js_static_perf_sanity():
    """Confirm no blind controllerchange reload loop, client memoization helpers, and v1.0.1/v30 versions."""
    sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")

    assert tuple(int(x) for x in SUTRA_VERSION.split(".")) >= (1, 0, 1)
    m = re.search(r"sutra-app-shell-v(\d+)", sw)
    assert m and int(m.group(1)) >= 30
    assert "location.reload" not in sw
    assert "controllerchange" not in js
    assert "controllerchange" not in html
    assert "location.reload" not in js
    assert "location.reload" not in html
    assert "fetchJsonCached(" in js
    assert "_structExplainCache" in js
    assert "AbortController" in js
    assert "debounce(" in js
    assert "/api/" in sw
