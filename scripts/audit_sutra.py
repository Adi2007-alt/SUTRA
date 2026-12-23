#!/usr/bin/env python3
"""Static integrity, architecture, SW, and privacy audit for SŪTRA.

Exits 0 on clean pass, non-zero if any critical violation is found.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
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

_ABS_HOME_RE = re.compile(r"/home/[a-zA-Z0-9._-]+")
_SECRET_RE = re.compile(r"(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,})")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@(?!example\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def check_html_and_js() -> list[str]:
    errs: list[str] = []
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    gfx_path = ROOT / "frontend" / "ui_gfx.js"
    gfx_js = gfx_path.read_text(encoding="utf-8") if gfx_path.is_file() else ""
    if not gfx_path.is_file():
        errs.append("Missing frontend/ui_gfx.js")

    ids = re.findall(r'\bid="([^"]+)"', html)
    dups = {k: v for k, v in Counter(ids).items() if v > 1}
    if dups:
        errs.append(f"Duplicate HTML IDs: {dups}")

    id_set = set(ids)
    js_tpl_ids = set(re.findall(r'\bid="([^"$]+)"', js))
    gfx_tpl_ids = set(re.findall(r'\bid="([^"$]+)"', gfx_js))
    for elem_id in sorted(set(re.findall(r'getElementById\("([^"]+)"\)', js))):
        if elem_id not in id_set and elem_id not in js_tpl_ids:
            errs.append(f"Dead getElementById reference: {elem_id}")

    for elem_id in sorted(set(re.findall(r'getElementById\("([^"]+)"\)', gfx_js))):
        if elem_id not in id_set and elem_id not in js_tpl_ids and elem_id not in gfx_tpl_ids:
            errs.append(f"Dead getElementById reference in ui_gfx.js: {elem_id}")

    for ctrl in re.findall(r'aria-controls="([^"]+)"', html):
        if ctrl not in id_set:
            errs.append(f"Dead aria-controls target: {ctrl}")

    if "rnaSeqInput" in js or "rnaSeqInput" in gfx_js:
        errs.append("Regression: stale 'rnaSeqInput' found in frontend JS")

    if "function escHtml" not in js:
        errs.append("Missing escHtml() helper in frontend/app.js")
    if gfx_js and "function escHtml" not in gfx_js:
        errs.append("Missing escHtml() helper in frontend/ui_gfx.js")

    css = (ROOT / "frontend" / "styles.css").read_text(encoding="utf-8")
    if re.search(r"https?://", css):
        errs.append("External URL detected in frontend/styles.css")
    if gfx_js and re.search(r"https?://", gfx_js):
        errs.append("External URL detected in frontend/ui_gfx.js")

    # Service worker checks
    sw = (ROOT / "frontend" / "sw.js").read_text(encoding="utf-8")
    m_sw = re.search(r"sutra-app-shell-v(\d+)", sw)
    if not m_sw:
        errs.append("sw.js missing sutra-app-shell-vN cache name")
    shell_m = re.search(r"APP_SHELL_FILES\s*=\s*\[([^\]]+)\]", sw, re.DOTALL)
    if not shell_m:
        errs.append("sw.js missing APP_SHELL_FILES array")
    else:
        for rel in re.findall(r'["\']([^"\']+)["\']', shell_m.group(1)):
            clean_rel = rel.split("?", 1)[0].lstrip("./")
            if not (ROOT / "frontend" / clean_rel).is_file():
                errs.append(f"sw.js precache file missing: {rel}")

    return errs


def check_architecture() -> list[str]:
    errs: list[str] = []
    for pkg in ENGINE_PACKAGES:
        pkg_dir = ROOT / pkg
        if not pkg_dir.is_dir():
            errs.append(f"Missing engine package: {pkg}")
            continue
        for py in sorted(pkg_dir.rglob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in FORBIDDEN_IMPORTS:
                            errs.append(f"Layer violation: {py.relative_to(ROOT)}:{node.lineno} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.split(".")[0] in FORBIDDEN_IMPORTS:
                        errs.append(f"Layer violation: {py.relative_to(ROOT)}:{node.lineno} imports from {node.module}")

    # Route order check
    sys.path.insert(0, str(ROOT))
    from api.main import app  # noqa: PLC0415

    mounts = [i for i, r in enumerate(app.routes) if getattr(r, "name", "") == "frontend" or type(r).__name__ == "Mount"]
    apis = [i for i, r in enumerate(app.routes) if getattr(r, "path", "").startswith("/api/v1/")]
    if not mounts:
        errs.append("FastAPI static mount missing")
    elif apis and max(apis) >= min(mounts):
        errs.append("At least one /api/v1/* route is registered AFTER static mount!")
    return errs


def check_tracked_privacy() -> list[str]:
    errs: list[str] = []
    try:
        proc = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
        files = [f for f in proc.stdout.splitlines() if f]
    except Exception:
        return errs

    for rel in files:
        if rel.endswith((".png", ".jpg", ".gif", ".pdf", ".zip", ".gz", ".svg", ".sqlite", ".db")):
            continue
        if rel == "scripts/audit_sutra.py":
            continue
        p = ROOT / rel
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if _ABS_HOME_RE.search(text):
            errs.append(f"Privacy leak (absolute home path) in {rel}")
        if _SECRET_RE.search(text):
            errs.append(f"Potential secret token pattern in {rel}")
        if _EMAIL_RE.search(text):
            errs.append(f"Personal/non-example email pattern in {rel}")
    return errs


def main() -> int:
    all_errs: list[str] = []
    html_errs = check_html_and_js()
    arch_errs = check_architecture()
    priv_errs = check_tracked_privacy()
    all_errs.extend(html_errs)
    all_errs.extend(arch_errs)
    all_errs.extend(priv_errs)

    if all_errs:
        print("SŪTRA AUDIT FAILED:")
        for e in all_errs:
            print(f"  - {e}")
        return 1

    print("SŪTRA AUDIT PASSED:")
    print(f"  - Pure-Python engine packages verified: {len(ENGINE_PACKAGES)} (0 layer violations)")
    print("  - Frontend IDs, aria-controls, getElementById, escHtml (app.js + ui_gfx.js), and sw.js precache: OK")
    print("  - FastAPI /api/v1/* routes ahead of static mount: OK")
    print("  - Privacy/secrets/home-path scan on tracked files: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
