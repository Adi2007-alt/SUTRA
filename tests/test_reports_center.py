"""Tests for v0.18.0 reporting.center (all formats, XSS, CSV injection, Zip-Slip)."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from api.main import app
from reporting.center import OptionalDependencyError, SUPPORTED_FORMATS, generate_report, import_sutra_zip

client = TestClient(app)

SAMPLE_BUNDLE = {
    "dna_stats": {
        "length_nt": 465,
        "gc_percent": 62.1,
        "base_counts": {"A": 80, "T": 76, "G": 152, "C": 157},
    },
    "xss_probe": {
        "label": "<script>alert('xss')</script>",
        "formula": "=CMD|' /C calc'!A0",
    },
}


@pytest.mark.parametrize("fmt", SUPPORTED_FORMATS)
def test_all_report_formats_emit_valid_bytes(fmt):
    if fmt == "xlsx":
        try:
            __import__("openpyxl")
        except ImportError:
            with pytest.raises(OptionalDependencyError, match="openpyxl"):
                generate_report(SAMPLE_BUNDLE, fmt=fmt, title="Insulin QA Report")
            return
    data, ct, fn = generate_report(SAMPLE_BUNDLE, fmt=fmt, title="Insulin QA Report")
    assert len(data) > 50
    assert fn
    if fmt == "pdf":
        assert data.startswith(b"%PDF-")
        assert ct == "application/pdf"
    elif fmt == "json":
        parsed = json.loads(data.decode("utf-8"))
        assert parsed["metadata"]["schema_version"] == "1.0"
        assert "bundle_sha256" in parsed["metadata"]
    elif fmt == "html":
        text = data.decode("utf-8")
        assert "<script>alert(" not in text
        assert "&lt;script&gt;" in text
        assert "<svg " in text
    elif fmt in ("csv", "tsv"):
        text = data.decode("utf-8")
        assert "'=CMD|" in text
    elif fmt == "r_script":
        assert "ggplot" in data.decode("utf-8")
        assert "NOT installed" in data.decode("utf-8") or "detected" in data.decode("utf-8")
    elif fmt == "sutra_zip":
        imp = import_sutra_zip(data)
        assert imp["valid"] is True
        assert imp["file_count"] == 8
        assert imp["bundle"]["dna_stats"]["length_nt"] == 465


def test_import_zip_blocks_zip_slip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", b"boom")
        zf.writestr("manifest.json", b"{}")
    with pytest.raises(ValueError, match="Zip-Slip"):
        import_sutra_zip(buf.getvalue())


def test_reports_api_endpoints():
    r = client.post(
        "/api/v1/reports/generate",
        json={"format": "pdf", "title": "API PDF", "bundle": SAMPLE_BUNDLE},
    )
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-")
    assert "attachment;" in r.headers.get("Content-Disposition", "")

    r_zip = client.post(
        "/api/v1/reports/generate",
        json={"format": "sutra_zip", "title": "API Bundle", "bundle": SAMPLE_BUNDLE},
    )
    assert r_zip.status_code == 200
    r_imp = client.post(
        "/api/v1/reports/import-zip",
        files={"file": ("bundle.sutra.zip", r_zip.content, "application/zip")},
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["valid"] is True

    assert client.post("/api/v1/reports/generate", json={"format": "exe", "bundle": {}}).status_code == 400
