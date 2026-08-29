"""End-to-end CLI tests using subprocess, exercising main.py exactly as a real user would."""

import subprocess
import sys
from pathlib import Path


def run_cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "main.py"] + args,
        capture_output=True,
        text=True,
    )


def test_cli_single_sequence_success(tmp_path):
    output = tmp_path / "report.txt"
    result = run_cli([
        "--input", "sample_data/insulin_NM_000207.fasta",
        "--output", str(output),
    ])
    assert result.returncode == 0
    assert output.exists()
    assert "NM_000207.3" in output.read_text()


def test_cli_batch_mode_creates_multiple_reports(tmp_path):
    output_prefix = tmp_path / "batch.txt"
    result = run_cli([
        "--input", "sample_data/batch_insulin_human_mouse.fasta",
        "--output", str(output_prefix),
    ])
    assert result.returncode == 0
    assert "Batch mode: 2 sequences detected" in result.stdout
    assert (tmp_path / "batch_NM_000207.3.txt").exists()
    assert (tmp_path / "batch_NM_008387.5.txt").exists()


def test_cli_missing_file_returns_error_exit_code(tmp_path):
    result = run_cli([
        "--input", "sample_data/does_not_exist.fasta",
        "--output", str(tmp_path / "out.txt"),
    ])
    assert result.returncode == 1
    assert "not found" in result.stderr.lower()


def test_cli_auto_creates_output_directory(tmp_path):
    nested_output = tmp_path / "does" / "not" / "exist" / "report.txt"
    result = run_cli([
        "--input", "sample_data/insulin_NM_000207.fasta",
        "--output", str(nested_output),
    ])
    assert result.returncode == 0
    assert nested_output.exists()
