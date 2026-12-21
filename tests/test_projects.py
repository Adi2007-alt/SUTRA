"""Tests for v0.21.0 (M-UNIFIED-UX-SYNC) Projects manager & archive round-trips."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.projects import ProjectStore

client = TestClient(app)


def test_project_crud_and_lossless_archives(tmp_path: Path):
    store = ProjectStore(db_path=tmp_path / "projects_test.sqlite")
    created = store.create_project(
        "Insulin Study",
        description="End-to-end demo",
        tags=["insulin", "human"],
        notes="Test note",
        raw_inputs={"demo.fasta": ">DEMO\nATGGCCCTGTAG\n"},
        snapshots=[{"type": "dna_analysis", "gc_percent": 58.3}],
    )
    pid = created["project_id"]
    assert store.get_project(pid)["name"] == "Insulin Study"
    assert len(store.list_projects()) == 1

    updated = store.update_project(pid, {"notes": "Updated note", "append_snapshot": {"type": "orf", "count": 2}})
    assert updated["notes"] == "Updated note"
    assert len(updated["snapshots"]) == 2

    # Round-trip .sutra.zip
    zbytes, zct, zname = store.export_project_archive(pid, fmt="sutra_zip")
    assert zct == "application/zip" and zname.endswith(".sutra.zip")
    restored = store.import_project_archive(zbytes, filename=zname)
    assert restored["valid"] is True
    assert restored["project"]["raw_inputs"]["demo.fasta"] == ">DEMO\nATGGCCCTGTAG\n"
    assert len(restored["project"]["snapshots"]) == 2

    # Round-trip .tar.gz
    tbytes, tct, tname = store.export_project_archive(pid, fmt="tar_gz")
    assert tct == "application/gzip" and tname.endswith(".tar.gz")
    restored_t = store.import_project_archive(tbytes, filename=tname)
    assert restored_t["valid"] is True
    assert restored_t["project"]["raw_inputs"]["demo.fasta"] == ">DEMO\nATGGCCCTGTAG\n"

    # Delete
    assert store.delete_project(pid) is True
    assert store.get_project(pid) is None


def test_project_import_rejects_zip_slip_and_corrupt(tmp_path: Path):
    store = ProjectStore(db_path=tmp_path / "projects_sec.sqlite")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", b"boom")
        zf.writestr("manifest.json", b"{}")
    with pytest.raises(ValueError, match="Zip-Slip"):
        store.import_project_archive(buf.getvalue(), filename="bad.sutra.zip")

    with pytest.raises(ValueError, match="Invalid or corrupt"):
        store.import_project_archive(b"not a zip at all", filename="bad.zip")


def test_projects_api_crud_and_export(tmp_path: Path, monkeypatch):
    from core import projects as proj_mod

    test_store = ProjectStore(db_path=tmp_path / "api_projects.sqlite")
    monkeypatch.setattr(proj_mod, "_DEFAULT_STORE", test_store)

    r_create = client.post("/api/v1/projects", json={
        "name": "API Project",
        "tags": ["api"],
        "raw_inputs": {"seq.fasta": ">S\nATGCCC\n"},
    })
    assert r_create.status_code == 200
    pid = r_create.json()["project_id"]

    assert client.get("/api/v1/projects").json()["project_count"] == 1
    assert client.get(f"/api/v1/projects/{pid}").status_code == 200
    assert client.patch(f"/api/v1/projects/{pid}", json={"notes": "patched"}).json()["notes"] == "patched"

    r_exp = client.get(f"/api/v1/projects/{pid}/export?format=sutra_zip")
    assert r_exp.status_code == 200
    r_imp = client.post(
        "/api/v1/projects/import",
        files={"file": ("api.sutra.zip", r_exp.content, "application/zip")},
    )
    assert r_imp.status_code == 200 and r_imp.json()["valid"] is True

    assert client.delete(f"/api/v1/projects/{pid}").status_code == 200
    assert client.get(f"/api/v1/projects/{pid}").status_code == 404
