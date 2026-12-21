"""Tests for v1.4.0: Persistent Workflow CRUD, Learning Lab & Accessibility checks."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.workflows import WorkflowStore
from knowledge.learning import get_learning_quiz, get_learning_scenarios

client = TestClient(app)
ROOT = Path(__file__).resolve().parent.parent


def test_workflow_store_crud_and_wal(tmp_path: Path):
    db_file = tmp_path / "wf.sqlite3"
    store = WorkflowStore(db_path=db_file)
    wf = store.create_workflow(
        name="Insulin Check",
        description="Test workflow",
        steps=[
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "dna_stats", "params": {}},
        ],
    )
    wf_id = wf["wf_id"]
    with sqlite3.connect(str(db_file)) as conn:
        assert conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() == "wal"

    assert len(store.list_workflows()) == 1
    assert store.get_workflow(wf_id)["name"] == "Insulin Check"

    upd = store.update_workflow(wf_id, name="Insulin Check v2", description="Updated")
    assert upd["name"] == "Insulin Check v2"

    dup = store.duplicate_workflow(wf_id)
    assert dup["wf_id"] != wf_id
    assert "(Copy)" in dup["name"]

    rerun = store.rerun_workflow(wf_id)
    assert rerun["status"] == "completed"
    assert store.get_workflow(wf_id)["run_count"] == 1

    # Schema validation rejects unknown step
    with pytest.raises(ValueError):
        store.create_workflow(name="Bad", steps=[{"step": "nonexistent_step"}])

    # Import JSON validates and creates
    imp = store.import_workflow_json(
        '{"name":"Imported","steps":[{"step":"fasta_load","params":{"sample":"insulin_NM_000207.fasta"}}]}'
    )
    assert imp["name"] == "Imported"

    assert store.delete_workflow(dup["wf_id"]) is True
    assert store.get_workflow(dup["wf_id"]) is None


def test_workflow_crud_api_and_no_store(monkeypatch, tmp_path: Path):
    store = WorkflowStore(db_path=tmp_path / "api_wf.sqlite3")
    monkeypatch.setattr("api.main.get_default_workflow_store", lambda: store)

    r_create = client.post(
        "/api/v1/workflows/saved",
        json={
            "name": "API WF",
            "steps": [
                {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
                {"step": "dna_stats", "params": {}},
            ],
        },
    )
    assert r_create.status_code == 200
    assert "no-store" in r_create.headers.get("cache-control", "")
    wf_id = r_create.json()["wf_id"]

    r_list = client.get("/api/v1/workflows/saved")
    assert r_list.status_code == 200
    assert "no-store" in r_list.headers.get("cache-control", "")
    assert r_list.json()["count"] == 1

    r_upd = client.put(f"/api/v1/workflows/saved/{wf_id}", json={"name": "API WF Edited"})
    assert r_upd.status_code == 200
    assert r_upd.json()["name"] == "API WF Edited"

    r_dup = client.post(f"/api/v1/workflows/saved/{wf_id}/duplicate")
    assert r_dup.status_code == 200
    dup_id = r_dup.json()["wf_id"]

    r_rr = client.post(f"/api/v1/workflows/saved/{wf_id}/rerun")
    assert r_rr.status_code == 200
    assert r_rr.json()["status"] == "completed"

    r_del = client.delete(f"/api/v1/workflows/saved/{dup_id}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True


def test_learning_scenarios_quiz_grounded_and_cached():
    scenarios = get_learning_scenarios()
    quiz = get_learning_quiz()
    assert len(scenarios) >= 6
    assert len(quiz) >= 6
    for s in scenarios:
        assert s["source_module"]
        assert s["evidence_type"] == "curated_educational"
    for q in quiz:
        assert 0 <= q["correct_index"] < len(q["options"])
        assert q["source_module"]

    for ep in ("/api/v1/learning/scenarios", "/api/v1/learning/quiz"):
        r = client.get(ep)
        assert r.status_code == 200
        assert "max-age=3600" in r.headers.get("cache-control", "")


def test_v140_accessibility_and_learning_mode_markup():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

    assert "sr-skip-link" in html
    assert 'id="learningLabCard"' in html
    assert 'class="card method-card-learn" id="learningLabCard"' in html
    assert 'aria-label="Close Universal Biological Inspector"' in html
    assert 'aria-label="Close Quick Jump Palette"' in html
    assert 'aria-label="Close Dataset Preview Modal"' in html
    assert "lastFocusBeforeOverlay" in js
    assert 'ev.key === "Escape"' in js
