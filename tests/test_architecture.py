"""Architectural boundary and frontend integrity tests for SŪTRA."""

import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from api.main import app

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_PACKAGES = (
    "core",
    "file_io",
    "dna",
    "rna",
    "mutation",
    "damage",
    "biology",
    "knowledge",
    "protein",
    "comparison",
    "structure",
    "databases",
    "visualization",
    "reporting",
    "assistant",
    "stats",
)
FORBIDDEN_IMPORTS = {"fastapi", "starlette", "uvicorn"}


def test_engine_packages_have_no_web_framework_imports():
    violations: list[str] = []
    for pkg in ENGINE_PACKAGES:
        pkg_dir = REPO_ROOT / pkg
        assert pkg_dir.is_dir(), f"Expected package directory: {pkg}"
        for py_file in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top in FORBIDDEN_IMPORTS:
                            violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    if top in FORBIDDEN_IMPORTS:
                        violations.append(
                            f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}: from {node.module} import ..."
                        )
    assert not violations, "Web framework leaked into engine layer:\n" + "\n".join(violations)


def test_all_api_v1_routes_registered_before_static_mounts():
    mount_indices = [
        i for i, r in enumerate(app.routes)
        if getattr(r, "name", "") == "frontend" or type(r).__name__ == "Mount"
    ]
    assert mount_indices, "Expected frontend static mount in FastAPI app"
    first_mount = min(mount_indices)

    api_indices = [
        i for i, r in enumerate(app.routes)
        if getattr(r, "path", "").startswith("/api/v1/")
    ]
    assert len(api_indices) >= 20, f"Expected full /api/v1/ surface, found {len(api_indices)}"
    assert max(api_indices) < first_mount, "An /api/v1/ route is shadowed behind static mount!"


def test_frontend_manifest_sw_and_js_syntax():
    frontend = REPO_ROOT / "frontend"
    manifest_path = frontend / "manifest.json"
    sw_path = frontend / "sw.js"
    app_js = frontend / "app.js"

    # Valid manifest JSON
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest.get("name")
    assert manifest.get("start_url")
    for icon in manifest.get("icons", []):
        assert (frontend / icon["src"]).is_file(), f"Missing manifest icon: {icon['src']}"

    # Service worker excludes /api/ and references only existing local assets
    sw_text = sw_path.read_text(encoding="utf-8")
    assert "/api/" in sw_text, "sw.js must explicitly exclude /api/ from caching"
    shell_match = re.search(r"APP_SHELL_FILES\s*=\s*\[([^\]]+)\]", sw_text, re.DOTALL)
    assert shell_match, "Expected APP_SHELL_FILES array in sw.js"
    assets = re.findall(r'["\']([^"\']+)["\']', shell_match.group(1))
    assert assets, "APP_SHELL_FILES should not be empty"
    for rel in assets:
        clean = rel.lstrip("./")
        assert (frontend / clean).is_file(), f"sw.js references missing asset: {rel}"

    # Verify JS syntax with node if available
    if shutil.which("node"):
        proc = subprocess.run(
            ["node", "--check", str(app_js)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"node --check failed:\n{proc.stderr}"
    else:  # pragma: no cover
        pytest.skip("node not installed in environment")
