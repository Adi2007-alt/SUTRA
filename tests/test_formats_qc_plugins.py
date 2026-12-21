"""Comprehensive tests for v0.19.0 (M-FORMATS-QC-PLUGINS)."""

from __future__ import annotations

import gzip
import io
import tarfile
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.plugins import AnalysisPlugin, FormatPlugin, PluginRegistry, get_default_registry
from file_io.annotations import parse_bed, parse_gff
from file_io.fastq import FastqParseError, compute_fastq_qc, parse_fastq
from file_io.genbank_embl import parse_embl, parse_genbank
from file_io.plugins_builtin import parse_auto, register_builtin_plugins
from file_io.sam import parse_sam
from file_io.structured import (
    decompress_gzip_safe,
    extract_tar_gz_safe,
    parse_xml_safe,
    parse_yaml_safe,
)
from file_io.vcf import parse_vcf
from reporting.center import OptionalDependencyError, generate_report

client = TestClient(app)


def test_plugin_registry_priority_and_error_isolation():
    reg = PluginRegistry()

    def boom_detect(fn: str, hb: bytes) -> bool:
        raise RuntimeError("detector crashed")

    reg.register_format(FormatPlugin(
        name="bad_first", display_name="Bad", extensions=(".x",),
        description="Crashes", priority=1, detect=boom_detect, parse=lambda d: {},
    ))
    reg.register_format(FormatPlugin(
        name="good_second", display_name="Good", extensions=(".x",),
        description="Matches", priority=5, detect=lambda fn, hb: fn.endswith(".x"),
        parse=lambda d: {"ok": True},
    ))
    plugin, errs = reg.detect_format("demo.x", b"abc")
    assert plugin is not None and plugin.name == "good_second"
    assert any("bad_first" in e for e in errs)

    reg.register_analysis(AnalysisPlugin(
        name="failing_ana", display_name="Fail", category="test",
        description="boom", run=lambda: 1 / 0,
    ))
    res = reg.run_analysis("failing_ana")
    assert res["ok"] is False and "ZeroDivisionError" in res["error"]

    register_builtin_plugins()
    assert get_default_registry().get_format("fastq") is not None


def test_fastq_qc_math_hand_verified():
    # Read 1: ATGC (4 bp, GC=50%), quals "IIII" -> ASCII 73 - 33 = Q40
    # Read 2: ATGC (duplicate!), quals "5555" -> ASCII 53 - 33 = Q20
    # Read 3: GCNN (4 bp, GC=50%, N=50%), quals "!!!!" -> Q0
    fq = (
        "@r1\nATGC\n+\nIIII\n"
        "@r2\nATGC\n+\n5555\n"
        "@r3\nGCNN\n+\n!!!!\n"
    )
    qc = compute_fastq_qc(fq)
    s = qc["summary"]
    assert s["read_count"] == 3
    assert s["total_bases"] == 12
    assert s["min_length"] == 4 and s["max_length"] == 4 and s["median_length"] == 4.0
    assert s["gc_percent"] == pytest.approx(50.0)
    assert s["n_percent"] == pytest.approx(2 / 12 * 100.0, abs=0.05)
    assert s["mean_q"] == pytest.approx((4 * 40 + 4 * 20 + 4 * 0) / 12, abs=0.05)
    assert s["q20_percent"] == pytest.approx(8 / 12 * 100.0, abs=0.05)
    assert s["q30_percent"] == pytest.approx(4 / 12 * 100.0, abs=0.05)
    assert s["duplicate_reads"] == 1
    assert s["duplicate_rate_percent"] == pytest.approx(33.33, abs=0.05)
    assert qc["phred_offset"] == 33


def test_fastq_phred64_and_multiline_and_corrupt():
    # ASCII 'h' = 104, 'i' = 105 -> clearly Phred+64
    fq64 = "@r1\nAT\nGC\n+\nhi\nhi\n"
    parsed = parse_fastq(fq64)
    assert parsed["phred_offset"] == 64
    assert parsed["records"][0]["sequence"] == "ATGC"
    assert any("multi-line" in w for w in parsed["warnings"])

    with pytest.raises(FastqParseError):
        parse_fastq("@r1\nATGC\n+\nII\n")


def test_genbank_and_embl_parsers():
    gb = (
        "LOCUS       DEMO_GB          12 bp    DNA     linear   UNK 01-JAN-2026\n"
        "DEFINITION  Demo sequence.\n"
        "ACCESSION   DM0001\n"
        "ORGANISM    Homo sapiens\n"
        "FEATURES             Location/Qualifiers\n"
        "     CDS             1..12\n"
        "                     /gene=\"INS\"\n"
        "ORIGIN\n"
        "        1 atggccctgt gg\n"
        "//\n"
    )
    out_gb = parse_genbank(gb)
    assert out_gb["record_count"] == 1
    rec = out_gb["records"][0]
    assert rec["accession"] == "DM0001"
    assert rec["organism"] == "Homo sapiens"
    assert rec["sequence"] == "ATGGCCCTGTGG"
    assert rec["features"][0]["qualifiers"]["gene"] == "INS"

    embl = (
        "ID   DEMO_EMBL; SV 1; linear; DNA;\n"
        "AC   EM0001;\n"
        "DE   Demo EMBL entry.\n"
        "OS   Mus musculus.\n"
        "FT   CDS             1..9\n"
        "FT                   /gene=\"Ins1\"\n"
        "SQ   Sequence 9 BP;\n"
        "     atggccctg\n"
        "//\n"
    )
    out_em = parse_embl(embl)
    assert out_em["records"][0]["accession"] == "EM0001"
    assert out_em["records"][0]["sequence"] == "ATGGCCCTG"


def test_gff3_gtf_and_bed_coordinate_normalization():
    gff3 = "##gff-version 3\nchr1\tSRC\texon\t10\t20\t.\t+\t.\tID=ex1;Parent=g1\n"
    out_g = parse_gff(gff3)
    assert out_g["format"] == "gff3"
    assert out_g["features"][0]["start_1based"] == 10
    assert out_g["features"][0]["end_1based"] == 20
    assert out_g["features"][0]["length"] == 11

    gtf = 'chr1\tSRC\texon\t1\t9\t.\t-\t.\tgene_id "G1"; transcript_id "T1";\n'
    out_gtf = parse_gff(gtf)
    assert out_gtf["format"] == "gtf"
    assert out_gtf["features"][0]["attributes"]["gene_id"] == "G1"

    bed = "chr1\t0\t10\tregionA\t100\t+\n"
    out_b = parse_bed(bed)
    assert out_b["features"][0]["raw_start_0based"] == 0
    assert out_b["features"][0]["start_1based"] == 1
    assert out_b["features"][0]["end_1based"] == 10
    assert out_b["features"][0]["length"] == 10


def test_vcf_and_mutation_lab_handoff():
    vcf = (
        "##fileformat=VCFv4.2\n"
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
        "chr1\t4\trs1\tG\tA\t99\tPASS\tDP=50\n"
        "chr1\t8\trs2\tC\tCT\t80\tPASS\tDP=40\n"
        "chr1\t12\trs3\tAG\tA\t70\tPASS\tDP=30\n"
    )
    out = parse_vcf(vcf)
    assert out["variant_count"] == 3
    assert out["type_counts"]["snp"] == 1
    assert out["type_counts"]["insertion"] == 1
    assert out["type_counts"]["deletion"] == 1
    assert out["variants"][0]["mutation_lab_handoff"]["mutation_type"] == "substitution"
    assert out["variants"][1]["mutation_lab_handoff"]["mutation_type"] == "insertion"
    assert out["variants"][2]["mutation_lab_handoff"]["mutation_type"] == "deletion"


def test_sam_parser():
    sam = (
        "@HD\tVN:1.6\n"
        "@SQ\tSN:ref1\tLN:100\n"
        "r1\t0\tref1\t1\t60\t10M2I5M\t*\t0\t0\tATGCATGCATGCATGCA\t*\n"
        "r2\t4\t*\t0\t0\t*\t*\t0\t0\tNNNNN\t*\n"
    )
    out = parse_sam(sam)
    assert out["alignment_count"] == 2
    assert out["mapped_count"] == 1
    assert out["unmapped_count"] == 1
    assert out["cigar_summary"]["match_M_eq_X"] == 15
    assert out["cigar_summary"]["insertions_I"] == 2
    assert "pysam" in out["note"]


def test_xml_entity_bomb_and_yaml_and_tar_gz_guards():
    with pytest.raises(ValueError, match="DOCTYPE|ENTITY"):
        parse_xml_safe('<!DOCTYPE lolz [<!ENTITY lol "lol">]><root>&lol;</root>')

    xml_ok = parse_xml_safe('<root id="1"><item>ATGC</item></root>')
    assert xml_ok["root_tag"] == "root"

    yaml_out = parse_yaml_safe("name: sutra\nversion: 1\ntags:\n  - dna\n  - rna\n")
    assert yaml_out["data"]["name"] == "sutra"
    assert yaml_out["data"]["tags"] == ["dna", "rna"]

    # Gzip bomb guard (tiny cap)
    gz_big = gzip.compress(b"A" * 5000)
    with pytest.raises(ValueError, match="safety cap"):
        decompress_gzip_safe(gz_big, max_bytes=1024)

    # Tar-Slip guard
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        ti = tarfile.TarInfo(name="../../evil.txt")
        data = b"nope"
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    with pytest.raises(ValueError, match="Tar-Slip"):
        extract_tar_gz_safe(buf.getvalue())

    # Symlink guard
    sbuf = io.BytesIO()
    with tarfile.open(fileobj=sbuf, mode="w:gz") as tf:
        ti = tarfile.TarInfo(name="link.txt")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/etc/passwd"
        tf.addfile(ti)
    with pytest.raises(ValueError, match="link/device"):
        extract_tar_gz_safe(sbuf.getvalue())


def test_new_report_export_formats_and_xlsx_501():
    bundle = {
        "sequence_id": "DEMO_INS",
        "sequence": "ATGGCCCTGTGGATGCGCCTCCTG",
        "dna_stats": {"length_nt": 24, "gc_percent": 70.8, "base_counts": {"A": 2, "T": 5, "G": 9, "C": 8}},
        "orfs": [{"id": "orf1", "start": 1, "end": 24, "strand": "+"}],
    }
    for fmt in ("fasta", "genbank", "gff3", "xml", "svg", "tar_gz"):
        payload, ctype, fname = generate_report(bundle, fmt=fmt, title="Test Bundle")
        assert len(payload) > 20
        if fmt == "xml":
            ET.fromstring(payload)
        if fmt == "tar_gz":
            extracted = extract_tar_gz_safe(payload)
            assert "manifest.json" in extracted
            assert "README.txt" in extracted
            assert "input/sequence.fasta" in extracted
            assert "results/annotations.gff3" in extracted
            assert "figures/summary.svg" in extracted

    # XLSX returns 501 when openpyxl is absent
    with pytest.raises(OptionalDependencyError):
        generate_report(bundle, fmt="xlsx", title="Test")
    resp = client.post("/api/v1/reports/generate", json={"format": "xlsx", "title": "X", "bundle": bundle})
    assert resp.status_code == 501
    assert "csv" in resp.json()["recommended_formats"]


def test_v19_api_endpoints():
    r_pl = client.get("/api/v1/plugins")
    assert r_pl.status_code == 200
    names = [p["name"] for p in r_pl.json()["format_plugins"]]
    assert "fastq" in names and "vcf" in names and "gff" in names and "sam" in names

    fq = "@r1\nATGGCCCT\n+\nIIIIIIII\n"
    r_qc = client.post("/api/v1/qc/fastq", json={"text": fq})
    assert r_qc.status_code == 200
    assert r_qc.json()["summary"]["read_count"] == 1

    gz_fq = gzip.compress(fq.encode("utf-8"))
    r_gz = client.post(
        "/api/v1/qc/fastq",
        files={"file": ("reads.fastq.gz", gz_fq, "application/gzip")},
    )
    assert r_gz.status_code == 200
    assert r_gz.json()["summary"]["total_bases"] == 8

    r_io = client.post(
        "/api/v1/io/parse",
        json={"filename": "v.vcf", "text": "##fileformat=VCFv4.2\nchr1\t2\t.\tT\tG\t99\tPASS\t.\n"},
    )
    assert r_io.status_code == 200
    assert r_io.json()["format"] == "vcf"

    # Safe round-trip auto-parse on generated tar_gz
    tb, _, _ = generate_report({"sequence": "ATGGCC"}, fmt="tar_gz", title="Roundtrip")
    r_tar = client.post("/api/v1/io/parse", files={"file": ("bundle.tar.gz", tb, "application/gzip")})
    assert r_tar.status_code == 200
    assert r_tar.json()["format"] == "tar_gz"
    assert r_tar.json()["archive_entry_count"] >= 10
