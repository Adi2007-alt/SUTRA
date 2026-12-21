"""Tests for v0.22.0 (M-ASSISTANT-R-CLI-SCALE): Assistant, R Bridge, CLI & Benchmarks."""

from __future__ import annotations

import gzip
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from assistant.engine import ask_sutra
from assistant.provider import OptionalLLMProvider
from core.benchmark import run_benchmark
from core.cli import EXIT_INVALID_INPUT, EXIT_OK, EXIT_VALIDATION_FAIL, run_cli
from core.r_bridge import generate_r_script, get_r_status

client = TestClient(app)


def test_grounded_assistant_and_refusal():
    # Active sequence GC%
    r_gc = ask_sutra(
        "What is the GC content of my active sequence?",
        session_context={"sequence_id": "DEMO", "active_sequence": "GGCCGGCC"},
    )
    assert r_gc["grounded"] is True
    assert r_gc["mode"] == "local_grounded_retrieval"
    assert "100.00%" in r_gc["answer"]

    # Codon ATG
    r_cod = ask_sutra("What does codon ATG encode?")
    assert r_cod["grounded"] is True and "M" in r_cod["answer"]

    # UV dimer repair
    r_uv = ask_sutra("Which repair pathway handles UV dimers?")
    assert r_uv["grounded"] is True and "NER" in r_uv["answer"]

    # Restriction enzyme
    r_enz = ask_sutra("Where does EcoRI cut?")
    assert r_enz["grounded"] is True and "GAATTC" in r_enz["answer"]

    # Ungrounded refusal
    r_bad = ask_sutra("What is the boiling point of liquid xylophoniuum on Mars?")
    assert r_bad["grounded"] is False
    assert "Not found in current SŪTRA data/session" in r_bad["answer"]

    # BYO provider disabled by default
    prov = OptionalLLMProvider()
    assert prov.status().enabled is False
    assert prov.status().mode == "local_grounded_retrieval"
    assert prov.generate("hi", []) is None


def test_r_bridge_status_and_scripts():
    st = get_r_status()
    assert "available" in st and "packages" in st
    sc = generate_r_script("sequence_stats", title="Demo R")
    assert "ggplot" in sc["script"]
    assert sc["filename"].endswith(".R")


def test_benchmark_engine():
    res = run_benchmark(preset="small")
    assert res["provenance_tag"] == "computed"
    assert len(res["results"]) >= 2
    assert res["results"][0]["elapsed_ms"] >= 0.0
    assert res["results"][0]["peak_memory_kb"] >= 0.0


def test_cli_subcommands_stdin_gz_and_exit_codes(tmp_path: Path, capsys, monkeypatch):
    fa = tmp_path / "demo.fasta"
    fa.write_text(">DEMO\nATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTAG\n", encoding="utf-8")
    gz_fa = tmp_path / "demo.fasta.gz"
    gz_fa.write_bytes(gzip.compress(fa.read_bytes()))
    fq = tmp_path / "reads.fastq"
    fq.write_text("@r1\nATGGCCCT\n+\nIIIIIIII\n", encoding="utf-8")
    bad_fa = tmp_path / "bad.fasta"
    bad_fa.write_text(">BAD\nATG123ZZZ\n", encoding="utf-8")
    rep_out = tmp_path / "out.md"

    # stats on .gz
    assert run_cli(["stats", str(gz_fa), "--json"]) == EXIT_OK
    stats_out = json.loads(capsys.readouterr().out)
    assert stats_out[0]["id"] == "DEMO"

    # validate valid & invalid (exit code 2)
    assert run_cli(["validate", str(fa), "--json"]) == EXIT_OK
    capsys.readouterr()
    assert run_cli(["validate", str(bad_fa), "--json"]) == EXIT_VALIDATION_FAIL
    capsys.readouterr()

    # analyze, orf, translate, restriction, fastq-qc, compare, report, benchmark
    for cmd in [
        ["analyze", str(fa), "--json"],
        ["orf", str(fa), "--min-orf-length", "9", "--json"],
        ["translate", str(fa), "--json"],
        ["restriction", str(fa), "--enzymes", "EcoRI,HaeIII", "--json"],
        ["fastq-qc", str(fq), "--json"],
        ["compare", "ATGGCCCT", "ATGGCGCT", "--json"],
        ["report", str(fa), "--format", "md", "--output", str(rep_out)],
        ["benchmark", "--preset", "small", "--json"],
    ]:
        rc = run_cli(cmd)
        assert rc == EXIT_OK, f"CLI command failed: {cmd}"
        capsys.readouterr()
    assert rep_out.is_file()

    # piped stdin
    monkeypatch.setattr("sys.stdin", io.StringIO(">PIPE\nATGGCC\n"))
    assert run_cli(["stats", "-", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)[0]["id"] == "PIPE"

    # missing file -> exit 1
    assert run_cli(["stats", str(tmp_path / "missing.fasta")]) == EXIT_INVALID_INPUT
    capsys.readouterr()


def test_v22_api_endpoints():
    r1 = client.post("/api/v1/assistant/ask", json={"question": "What does codon ATG encode?"})
    assert r1.status_code == 200 and r1.json()["grounded"] is True

    r2 = client.get("/api/v1/r/status")
    assert r2.status_code == 200 and "available" in r2.json()

    r3 = client.post("/api/v1/r/script", json={"template_id": "fastq_qc"})
    assert r3.status_code == 200 and "script" in r3.json()

    r4 = client.post("/api/v1/system/benchmark", json={"preset": "small"})
    assert r4.status_code == 200 and len(r4.json()["results"]) >= 2
