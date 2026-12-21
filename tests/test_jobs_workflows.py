"""Tests for v0.18.0 core.jobs and core.workflows."""

import time

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.jobs import JobManager
from core.workflows import WORKFLOW_TEMPLATES, run_workflow

client = TestClient(app)


def test_job_manager_progress_eta_and_cancel(tmp_path):
    mgr = JobManager(db_path=tmp_path / "jobs.sqlite3")
    job = mgr.create_job("Test Job", "test", total_steps=4)
    assert job["status"] == "queued"
    assert job["eta_display"] == "Calculating..."

    t0 = time.monotonic()
    mgr.update_progress(job["job_id"], 0, 4, t0, {"step": "init"})
    j0 = mgr.get_job(job["job_id"])
    assert j0["eta_display"] == "Calculating..."

    time.sleep(0.05)
    mgr.update_progress(job["job_id"], 2, 4, t0, {"step": "half"})
    j2 = mgr.get_job(job["job_id"])
    assert j2["progress_percent"] == 50.0
    assert j2["eta_seconds"] is not None
    assert "remaining" in j2["eta_display"]

    cancelled = mgr.request_cancel(job["job_id"])
    assert cancelled["status"] == "cancelled"
    assert mgr.is_cancelled(job["job_id"]) is True


@pytest.mark.parametrize("template_id", list(WORKFLOW_TEMPLATES.keys()))
def test_all_workflow_templates_execute_cleanly(template_id):
    tpl = WORKFLOW_TEMPLATES[template_id]
    res = run_workflow(tpl["steps"], workflow_name=tpl["name"])
    assert res["status"] == "completed"
    assert res["completed_steps"] == len(tpl["steps"])
    assert len(res["provenance_log"]) == len(tpl["steps"])


def test_workflows_and_jobs_api_endpoints():
    r_tpl = client.get("/api/v1/workflows/templates")
    assert r_tpl.status_code == 200
    assert len(r_tpl.json()["templates"]) == 3

    r_run = client.post("/api/v1/workflows/run", json={"template_id": "insulin_full_thread"})
    assert r_run.status_code == 200
    assert r_run.json()["status"] == "completed"

    r_job = client.post("/api/v1/jobs", json={"template_id": "insulin_full_thread"})
    assert r_job.status_code == 200
    jid = r_job.json()["job_id"]
    for _ in range(25):
        st = client.get(f"/api/v1/jobs/{jid}").json()
        if st["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert st["status"] == "completed"
    assert st["progress_percent"] == 100.0
    assert client.get("/api/v1/jobs/nonexistent_job").status_code == 404
