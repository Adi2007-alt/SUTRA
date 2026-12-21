"""Tests for v1.2.0: Experiment Run Versioning (SQLite WAL), Diff & Pairwise Dot-Plot."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from comparison.dotplot import compute_dotplot
from core.history_versions import RunVersionStore, diff_runs

client = TestClient(app)


def test_run_version_store_wal_and_lineage(tmp_path: Path):
    db_file = tmp_path / "runs.sqlite3"
    store = RunVersionStore(db_path=db_file)
    v1 = store.save_run(
        label="Insulin analysis",
        module="analysis",
        parameters={"min_orf": 30, "genetic_code": 1},
        metrics={"gc_percent": 61.2, "orf_count": 4},
        result_summary={"top_orf_len": 330},
    )
    assert v1["version_num"] == 1
    assert v1["version_tag"] == "v1"
    assert v1["root_id"] == v1["run_id"]

    with sqlite3.connect(str(db_file)) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"

    v2 = store.save_run(
        label="Insulin analysis (strict ORF)",
        module="analysis",
        parent_run_id=v1["run_id"],
        parameters={"min_orf": 60, "genetic_code": 1, "circular": False},
        metrics={"gc_percent": 61.2, "orf_count": 2},
        result_summary={"top_orf_len": 330},
    )
    v3 = store.save_run(
        label="Insulin analysis (mito code)",
        module="analysis",
        parent_run_id=v2["run_id"],
        parameters={"min_orf": 60, "genetic_code": 2},
        metrics={"gc_percent": 61.2, "orf_count": 3},
    )
    assert (v2["version_num"], v3["version_num"]) == (2, 3)
    assert v2["root_id"] == v1["root_id"] == v3["root_id"]

    lineage = store.get_lineage(v2["run_id"])
    assert [r["version_tag"] for r in lineage] == ["v1", "v2", "v3"]

    d = diff_runs(v1, v2)
    assert d["same_lineage"] is True
    assert d["input_changed"] is True
    p_by_key = {p["key"]: p for p in d["parameter_diff"]}
    assert p_by_key["min_orf"]["status"] == "changed"
    assert p_by_key["circular"]["status"] == "added"
    m_by_key = {m["metric"]: m for m in d["metric_deltas"]}
    assert m_by_key["orf_count"]["delta"] == -2.0
    assert m_by_key["orf_count"]["pct_change"] == -50.0


def test_dotplot_diagonal_revcomp_and_downsampling():
    # Identical non-repeating sequence produces exact main diagonal (x == y)
    seq = "ATGCGCATTTAAGGCCCGAT"
    dp = compute_dotplot(seq, seq, seq_type="dna", window_size=5, stringency=5, include_reverse_complement=False)
    assert dp["downsampled"] is False
    assert dp["forward_count"] == len(seq) - 5 + 1
    assert all(x == y for x, y in dp["forward_points"])

    # Inverted repeat / reverse complement produces anti-diagonal match
    a = "AAACGTTACG"
    b = "CGTAACGTTT"  # exact reverse complement of a
    dp_rc = compute_dotplot(a, b, seq_type="dna", window_size=5, stringency=5, include_reverse_complement=True)
    assert dp_rc["reverse_count"] >= 1
    # Check anti-diagonal: x1 + y1 == len(b) + 1 == 11 (since y1 marks 3'→5' reverse coord in b)
    assert all(x + y == len(b) + 1 for x, y in dp_rc["reverse_points"])

    # Downsampling guard for large sequence
    big = "ACGT" * 250  # 1000 bp
    dp_big = compute_dotplot(big, big, seq_type="dna", window_size=4, stringency=4, max_dim=100, max_dots=500)
    assert dp_big["downsampled"] is True
    assert dp_big["stride_a"] > 1
    assert dp_big["downsample_note"] is not None
    assert dp_big["forward_count"] <= 500


def test_v120_api_endpoints_and_no_store(monkeypatch, tmp_path: Path):
    test_store = RunVersionStore(db_path=tmp_path / "api_runs.sqlite3")
    monkeypatch.setattr("api.main.get_default_run_store", lambda: test_store)

    r1 = client.post(
        "/api/v1/runs",
        json={"label": "Run 1", "module": "analysis", "parameters": {"w": 9}, "metrics": {"score": 1.0}},
    )
    assert r1.status_code == 200
    assert "no-store" in r1.headers.get("cache-control", "")
    id1 = r1.json()["run_id"]

    r2 = client.post(
        "/api/v1/runs",
        json={"label": "Run 2", "module": "analysis", "parent_run_id": id1, "parameters": {"w": 19}, "metrics": {"score": 2.5}},
    )
    assert r2.status_code == 200
    id2 = r2.json()["run_id"]
    assert r2.json()["version_num"] == 2

    r_list = client.get("/api/v1/runs")
    assert r_list.status_code == 200
    assert "no-store" in r_list.headers.get("cache-control", "")
    assert r_list.json()["count"] == 2

    r_lin = client.get(f"/api/v1/runs/lineage/{id1}")
    assert r_lin.status_code == 200
    assert r_lin.json()["version_count"] == 2

    r_diff = client.post("/api/v1/runs/diff", json={"run_id_a": id1, "run_id_b": id2})
    assert r_diff.status_code == 200
    assert r_diff.json()["parameter_change_count"] == 1

    r_get = client.get(f"/api/v1/runs/{id1}")
    assert r_get.status_code == 200
    assert r_get.json()["version_tag"] == "v1"

    r_dp = client.post(
        "/api/v1/compare/dotplot",
        json={"seq_a": "ATGCGTACGT", "seq_b": "ATGCGTACGT", "window_size": 4, "stringency": 4},
    )
    assert r_dp.status_code == 200
    assert r_dp.json()["forward_count"] == 7
