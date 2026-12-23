"""Regression tests for SŪTRA v1.8.1 (M-QA-BUGFIX-CI-V181)."""

from __future__ import annotations

import configparser
import gzip
import io
import re
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from core.version import SUTRA_VERSION
from file_io.structured import decompress_gzip_safe, extract_tar_gz_safe

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "frontend" / "index.html"
CSS_PATH = ROOT / "frontend" / "styles.css"
JS_PATH = ROOT / "frontend" / "app.js"
GFX_PATH = ROOT / "frontend" / "ui_gfx.js"
SW_PATH = ROOT / "frontend" / "sw.js"
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
PYTEST_INI_PATH = ROOT / "pytest.ini"

client = TestClient(app)


def _make_truncated_gz(payload: bytes) -> bytes:
    compressed = gzip.compress(payload)
    return compressed[: max(4, len(compressed) // 2)]


def test_v181_version_sw_v42_and_query_params():
    assert SUTRA_VERSION == "1.8.1"
    sw = SW_PATH.read_text(encoding="utf-8")
    m = re.search(r'CACHE_NAME\s*=\s*"sutra-app-shell-v(\d+)"', sw)
    assert m and int(m.group(1)) >= 42
    assert "location.reload" not in sw

    html = HTML_PATH.read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/styles.css?v=1.8.1">' in html
    assert '<script src="/app.js?v=1.8.1"></script>' in html
    assert '<script src="/ui_gfx.js?v=1.8.1" defer></script>' in html


def test_v181_corrupt_gz_and_targz_return_400_not_500():
    bad_gz_magic = b"\x1f\x8bnotrealgzip"
    non_gz_bytes = b"plain text pretending to be gzip"
    trunc_gz = _make_truncated_gz(b">s1\nATGCGTACGTAGCTAGCTAG\n")
    valid_gz_bad_tar = gzip.compress(b"this is definitely not a valid tar stream")

    for name, blob in (
        ("bad_magic.gz", bad_gz_magic),
        ("fake.gz", non_gz_bytes),
        ("trunc.gz", trunc_gz),
        ("bad.tar.gz", bad_gz_magic),
        ("badtar.tar.gz", valid_gz_bad_tar),
    ):
        resp = client.post(
            "/api/v1/io/parse",
            files={"file": (name, io.BytesIO(blob), "application/octet-stream")},
        )
        assert resp.status_code == 400, f"{name} returned {resp.status_code}: {resp.text}"
        assert "/tmp/" not in resp.text

    for name, blob in (
        ("bad.fastq.gz", bad_gz_magic),
        ("fake.fastq.gz", non_gz_bytes),
        ("trunc.fastq.gz", trunc_gz),
    ):
        resp = client.post(
            "/api/v1/qc/fastq",
            files={"file": (name, io.BytesIO(blob), "application/gzip")},
        )
        assert resp.status_code == 400, f"qc/fastq {name} returned {resp.status_code}: {resp.text}"
        assert "/tmp/" not in resp.text

    # Direct unit-level helper contract
    for fn, payload in (
        (decompress_gzip_safe, bad_gz_magic),
        (decompress_gzip_safe, non_gz_bytes),
        (decompress_gzip_safe, trunc_gz),
        (extract_tar_gz_safe, valid_gz_bad_tar),
        (extract_tar_gz_safe, bad_gz_magic),
    ):
        try:
            fn(payload)
            raise AssertionError(f"{fn.__name__} should have raised ValueError")
        except ValueError as exc:
            assert "gzip/tar.gz" in str(exc).lower()


def test_v181_empty_fasta_400_no_tmp_path_leak():
    for endpoint, field in (
        ("/api/v1/analyze", "file"),
        ("/api/v1/analyze/detail", "file"),
        ("/api/v1/rna/transcribe", "file"),
        ("/api/v1/protein/analyze", "file"),
    ):
        resp = client.post(
            endpoint,
            files={field: ("empty_sample.fasta", io.BytesIO(b""), "text/plain")},
        )
        assert resp.status_code == 400, f"{endpoint} returned {resp.status_code}"
        detail = resp.json().get("detail", "")
        assert "/tmp/" not in detail, f"Temp path leaked by {endpoint}: {detail}"
        assert "empty_sample.fasta" in detail, f"Expected sanitized filename in {endpoint}: {detail}"


def test_v181_favicon_and_explicit_cache_control_headers():
    html = HTML_PATH.read_text(encoding="utf-8")
    assert '<link rel="icon" type="image/svg+xml" href="/icon.svg">' in html

    fav = client.get("/favicon.ico")
    assert fav.status_code == 200
    assert "image/svg+xml" in fav.headers.get("content-type", "")
    assert fav.headers.get("cache-control") == "no-cache"

    for path in (
        "/manifest.json",
        "/codon_data.json",
        "/icon.svg",
        "/icon-maskable.svg",
        "/favicon.ico",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"
        assert resp.headers.get("cache-control") == "no-cache", (
            f"{path} missing Cache-Control: no-cache (got {resp.headers.get('cache-control')!r})"
        )


def test_v181_dark_mode_css_hero_stacking_toast_and_db_polish():
    css = CSS_PATH.read_text(encoding="utf-8")
    assert css.count("{") == css.count("}")

    for sel in (
        'html[data-theme="dark"] .method-card-learn',
        'html[data-theme="dark"] .sutra-cmd-group',
        'html[data-theme="dark"] .prot-hydro-canvas-wrap',
    ):
        assert sel in css, f"Missing dark-mode override: {sel}"

    # Verify hydropathy canvas drawing is theme-aware (not hardcoded #0f172a in dark mode)
    js = JS_PATH.read_text(encoding="utf-8")
    assert 'getAttribute("data-theme") === "dark"' in js

    # Verify Hero stacks cleanly on <=720px (un-overlaid #sutraHeroCanvas & .studio-hero-gfx)
    m_hero = re.search(
        r"v1\.8\.1.*@media\s*\(max-width:\s*720px\)\s*\{(.+?)\n\}",
        css,
        re.DOTALL,
    )
    assert m_hero, "Missing v1.8.1 @media (max-width: 720px) hero stacking block"
    hero_block = m_hero.group(1)
    assert "#sutraHeroCanvas" in hero_block
    assert "position: relative !important;" in hero_block
    assert ".studio-hero-gfx" in hero_block
    assert "grid-row: 2;" in hero_block
    assert "display: flex !important;" in hero_block
    assert "background: transparent !important;" in hero_block

    # Verify toast clears sticky topbar
    m_toast = re.search(r"\.sutra-toast-container\s*\{([^}]+)\}", css[css.index("v1.8.1") :])
    assert m_toast, "Missing v1.8.1 toast repositioning rule"
    toast_body = m_toast.group(1)
    assert "bottom: 20px !important;" in toast_body

    # Verify Databases badge nowrap & strictly 4 boxes preserved
    assert ".db-box-header .prov-badge" in css
    assert "white-space: nowrap;" in css
    html = HTML_PATH.read_text(encoding="utf-8")
    db_start = html.index('id="viewDatabases"')
    db_end = html.index('id="viewHistory"')
    db_boxes = re.findall(
        r'<section[^>]*class="[^"]*db-box[^"]*"[^>]*id="([^"]+)"',
        html[db_start:db_end],
    )
    assert db_boxes == ["dbBoxNcbi", "dbBoxUniprot", "dbBoxRcsb", "universalSearchBox"]

    # Verify ui_gfx.js uses canvas rect when stacked on <=720px
    gfx = GFX_PATH.read_text(encoding="utf-8")
    assert "(max-width: 720px)" in gfx
    assert "canvas.getBoundingClientRect()" in gfx


def test_v181_pytest_ini_and_ci_workflow_config():
    assert PYTEST_INI_PATH.is_file()
    cfg = configparser.ConfigParser()
    cfg.read(PYTEST_INI_PATH, encoding="utf-8")
    assert cfg.get("pytest", "pythonpath") == "."
    assert cfg.get("pytest", "testpaths") == "tests"

    ci = CI_PATH.read_text(encoding="utf-8")
    assert "MPLBACKEND: Agg" in ci
    assert "python -m pytest tests/ -v" in ci
    assert "node --check frontend/app.js" in ci
    assert "node --check frontend/ui_gfx.js" in ci
    assert "python scripts/audit_sutra.py" in ci
