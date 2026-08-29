"""Tests for report generation."""

from reporting.report import generate_report
from file_io.fasta import read_fasta


def test_report_generates_file(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    assert output.exists()
    assert output.stat().st_size > 0


def test_report_contains_correct_real_insulin_values(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    content = output.read_text()

    assert "NM_000207.3" in content
    assert "465 bp" in content
    assert "63.8710%" in content
    assert "length 333 nt" in content
    assert "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG" in content
    assert "YQLENYCN" in content


def test_report_includes_assumptions_section(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    content = output.read_text()

    assert "DOCUMENTED ASSUMPTIONS" in content
    assert "Wallace rule" in content
    assert "ATG-only start-codon policy" in content


def test_report_includes_limitations_section(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    content = output.read_text()

    assert "LIMITATIONS" in content


def test_report_includes_source_tags(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    content = output.read_text()

    assert "Source: computed by SUTRA" in content


def test_report_includes_version_info(tmp_path):
    seqs = read_fasta("sample_data/insulin_NM_000207.fasta")
    output = tmp_path / "report.txt"
    generate_report(seqs[0], output)
    content = output.read_text()

    assert "SUTRA version:" in content
    assert "Python version:" in content
