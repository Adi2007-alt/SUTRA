"""Regression tests for M-AUDIT-HARDENING security and edge-case fixes."""

import io
import math

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.main import app, _sanitize_upload_filename
from comparison.alignment import align_sequences
from core.sequence import Sequence
from file_io.fasta import FastaParseError, read_fasta
from file_io.validation import validate_sequences
from protein.properties import analyze_protein_properties, net_charge_at_ph

client = TestClient(app)


def test_fasta_rejects_invalid_utf8(tmp_path):
    bad = tmp_path / "binary.fasta"
    bad.write_bytes(b">seq1\n\xff\xfe\xfdATGC\n")
    with pytest.raises(FastaParseError, match="UTF-8"):
        read_fasta(bad)


def test_fasta_rejects_null_bytes(tmp_path):
    bad = tmp_path / "null.fasta"
    bad.write_bytes(b">seq1\nATG\x00C\n")
    with pytest.raises(FastaParseError, match="null bytes"):
        read_fasta(bad)


def test_fasta_accepts_utf8_bom(tmp_path):
    good = tmp_path / "bom.fasta"
    good.write_bytes(">seq1\nATGCATGC\n".encode("utf-8-sig"))
    seqs = read_fasta(good)
    assert len(seqs) == 1
    assert seqs[0].id == "seq1"
    assert seqs[0].seq == "ATGCATGC"


def test_fasta_whitespace_only_raises(tmp_path):
    ws = tmp_path / "ws.fasta"
    ws.write_text("   \n\t\n  ")
    with pytest.raises(FastaParseError, match="empty"):
        read_fasta(ws)


def test_validation_catches_duplicate_empty_ids():
    seqs = [
        Sequence(id="dup_empty", description="", seq=""),
        Sequence(id="dup_empty", description="", seq=""),
    ]
    report = validate_sequences(seqs)
    assert report.has_errors()
    assert any("duplicate" in e.lower() for e in report.errors)
    assert any("empty" in e.lower() for e in report.errors)


def test_sanitize_upload_filename_prevents_traversal_and_control_chars():
    assert _sanitize_upload_filename("../../etc/passwd") == "passwd"
    assert _sanitize_upload_filename(r"C:\secret\dir\sample.fasta") == "sample.fasta"
    assert "\x00" not in _sanitize_upload_filename("evil\x00.fasta")
    assert "\r" not in _sanitize_upload_filename("evil\r\nheader.fasta")
    assert _sanitize_upload_filename("...") == "upload"
    assert _sanitize_upload_filename(None) == "upload"


def test_api_upload_size_limit_returns_413(monkeypatch):
    monkeypatch.setattr(api_main, "MAX_UPLOAD_BYTES", 64)
    big_content = b">seq1\n" + (b"ATGC" * 40)
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("big.fasta", io.BytesIO(big_content), "text/plain")},
    )
    assert resp.status_code == 413
    assert "exceeds maximum" in resp.json()["detail"].lower()


def test_api_analyze_binary_file_returns_400():
    resp = client.post(
        "/api/v1/analyze",
        files={"file": ("bad.bin", io.BytesIO(b"\x89PNG\r\n\x1a\n\x00\x00"), "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_api_analyze_detail_invalid_chars_returns_400():
    bad_fasta = b">bad\nATGXYZ123\n"
    resp = client.post(
        "/api/v1/analyze/detail",
        files={"file": ("bad.fasta", io.BytesIO(bad_fasta), "text/plain")},
    )
    assert resp.status_code == 400
    assert "invalid character" in resp.json()["detail"].lower()


def test_api_analyze_detail_empty_seq_returns_400():
    empty_fasta = b">empty\n\n"
    resp = client.post(
        "/api/v1/analyze/detail",
        files={"file": ("empty.fasta", io.BytesIO(empty_fasta), "text/plain")},
    )
    assert resp.status_code == 400
    assert "empty" in resp.json()["detail"].lower()


def test_api_rna_sanitizes_uploaded_filename_in_provenance():
    fasta = b">seq1\nATGAAATAA\n"
    resp = client.post(
        "/api/v1/rna/transcribe",
        files={"file": ("../../evil\x00test.fasta", io.BytesIO(fasta), "text/plain")},
    )
    assert resp.status_code == 200
    source = resp.json()["provenance"]["source"]
    assert ".." not in source
    assert "/" not in source
    assert "\x00" not in source


def test_alignment_rejects_non_finite_scores():
    for bad_val in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="finite"):
            align_sequences("ATGC", "ATGC", match_score=bad_val)

    resp = client.post(
        "/api/v1/align",
        data={"sequence_a": "ATGC", "sequence_b": "ATGC", "match_score": "inf"},
    )
    assert resp.status_code == 400
    assert "finite" in resp.json()["detail"].lower()


def test_protein_rejects_non_finite_ph():
    for bad_ph in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="finite"):
            net_charge_at_ph("ACDEF", ph=bad_ph)
        with pytest.raises(ValueError, match="finite"):
            analyze_protein_properties("ACDEF", ph=bad_ph)

    resp = client.post(
        "/api/v1/protein/analyze",
        data={"sequence": "ACDEF", "ph": "nan"},
    )
    assert resp.status_code == 400
    assert "finite" in resp.json()["detail"].lower()


def test_export_rejects_nan_infinity_json():
    resp = client.post(
        "/api/v1/export/analysis/json",
        content='{"sequence_id":"x","gc_percent":NaN}',
        headers={"Content-Type": "application/json"},
    )
    # FastAPI/json rejects NaN either at parse or inside _safe_json_dumps (400 or 422)
    assert resp.status_code in (400, 422)


def test_api_routes_registered_before_static_mount():
    route_paths = [getattr(r, "path", "") for r in app.routes]
    static_indices = [i for i, p in enumerate(route_paths) if p == ""]
    if not static_indices:
        # Starlette Mount("/") may appear as path == "" or name == "frontend"
        static_indices = [i for i, r in enumerate(app.routes) if getattr(r, "name", "") == "frontend"]
    assert static_indices, "Expected frontend static mount"
    mount_idx = static_indices[0]
    api_indices = [i for i, p in enumerate(route_paths) if p.startswith("/api/v1/")]
    assert api_indices
    assert max(api_indices) < mount_idx
