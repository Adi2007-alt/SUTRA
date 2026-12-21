"""Tests for M-UNIVERSAL-IMPORT: format sniffing, website JSON, and safe bulk ZIP import."""

from __future__ import annotations

import io
import json
import stat
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from file_io.universal_import import (
    extract_and_inspect_zip,
    inspect_single_file,
    process_upload_payload,
)

client = TestClient(api_main.app)


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "sutra_uni_import.sqlite3"
    monkeypatch.setenv("SUTRA_DB_CACHE_PATH", str(db_file))
    return db_file


def test_sequence_and_genomics_formats():
    fa = inspect_single_file("x.fasta", b">INS\nATGGCCCTGTGG\n")
    assert fa["detected_format"] == "fasta" and fa["data_type"] == "dna"

    fq_bytes = b"@r1\nACGTACGT\n+\nIIIIIIII\n@r2\nACGTACGT\n+\nHHHHHHHH\n"
    fq = inspect_single_file("reads.fq", fq_bytes)
    assert fq["detected_format"] == "fastq"
    assert fq["extra_meta"]["read_count"] == 2
    assert fq["extra_meta"]["mean_length"] == 8.0
    assert fq["extra_meta"]["mean_phred"] > 38

    gb = inspect_single_file("a.gbk", b"LOCUS   NM_000207 400 bp mRNA\nFEATURES\nORIGIN\n//\n")
    assert gb["detected_format"] == "genbank" and gb["data_type"] == "dna"

    embl = inspect_single_file("a.embl", b"ID   V00565; SV 1; linear.\nSQ   Sequence 10 BP;\n//\n")
    assert embl["detected_format"] == "embl" and embl["data_type"] == "dna"

    gff = inspect_single_file("ann.gff3", b"##gff-version 3\nchr1\t.\tgene\t1\t100\t.\t+\t.\tID=g1\n")
    assert gff["detected_format"] == "gff" and "1 feature" in gff["summary"]

    bed = inspect_single_file("peaks.bed", b"track name=p\nchr1\t10\t50\tp1\nchr1\t60\t90\tp2\n")
    assert bed["detected_format"] == "bed" and "2 interval" in bed["summary"]

    vcf = inspect_single_file("vars.vcf", b"##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\nchr1\t100\trs1\tA\tG\n")
    assert vcf["detected_format"] == "vcf" and vcf["data_type"] == "variant"
    assert vcf["extra_meta"]["variant_count"] == 1


def test_structure_and_chemistry_formats():
    assert inspect_single_file("a.txt", b"HEADER TEST\nATOM      1  CA  ALA A   1       0.000   0.000   0.000\n")["detected_format"] == "pdb"
    assert inspect_single_file("a.unknown", b"data_1CRN\n_atom_site.id 1\n")["detected_format"] == "mmcif"
    assert inspect_single_file("m.sdf", b"water\n  SUTRA\n\n  1 0 0 0 0 0 0 0 0 0999 V2000\n$$$$\n")["detected_format"] == "sdf"
    assert inspect_single_file("m.mol", b"water\n  SUTRA\n\n  1 0 0 0 0 0 0 0 0 0999 V2000\nM  END\n")["detected_format"] == "mol"
    assert inspect_single_file("m.mol2", b"@<TRIPOS>MOLECULE\nmethane\n@<TRIPOS>ATOM\n1 C1 0 0 0 C.3\n")["detected_format"] == "mol2"
    assert inspect_single_file("m.xyz", b"2\ndihydrogen\nH 0 0 0\nH 0.74 0 0\n")["detected_format"] == "xyz"


def test_txt_content_sniffing_and_tables_xml():
    assert inspect_single_file("raw1.txt", b"ATGGCCCTGTGGATGCGC")["detected_format"] == "txt:raw_dna"
    assert inspect_single_file("raw2.txt", b"AUGGCCCUGUGGAUGCGC")["detected_format"] == "txt:raw_rna"
    assert inspect_single_file("raw3.txt", b"MALWMRLLPLLALLALWGPDPAAA")["detected_format"] == "txt:raw_protein"
    assert inspect_single_file("notes.txt", b"Observed crystal growth at 4C.")["detected_format"] == "txt"

    csv_r = inspect_single_file("v.csv", b"rsid,gene,consequence\nrs1,INS,missense\n")
    assert csv_r["detected_format"] == "csv" and csv_r["data_type"] == "variant"

    tsv_r = inspect_single_file("r.tsv", b"rhea-id\tequation\n10000\tA=B\n")
    assert tsv_r["detected_format"] == "tsv" and tsv_r["data_type"] == "reaction"

    xml_r = inspect_single_file("doc.xml", b"<?xml version='1.0'?><Entry id='1'/>")
    assert xml_r["detected_format"] == "xml" and xml_r["status"] == "imported"


def test_website_json_auto_detection():
    samples = [
        ("u.json", {"primaryAccession": "P01308", "uniProtkbId": "INS_HUMAN"}, "json:uniprot", "protein"),
        ("p.json", {"rcsb_id": "4INS", "struct": {"title": "Insulin"}}, "json:rcsb_pdb", "structure"),
        ("a.json", [{"uniprotAccession": "P01308", "globalMetricValue": 91.2}], "json:alphafold", "structure"),
        ("r.json", {"stId": "R-HSA-74751", "schemaClass": "Pathway", "displayName": "Insulin"}, "json:reactome", "pathway"),
        ("c.json", {"PropertyTable": {"Properties": [{"CID": 2244}]}}, "json:pubchem", "chemical"),
        ("ch.json", {"chebi_accession": "CHEBI:15377", "name": "water"}, "json:chebi", "chemical"),
        ("s.json", {"sutra_export_type": "protein_analysis", "sequence": "MALW"}, "json:sutra_export", "protein"),
    ]
    for name, payload, exp_fmt, exp_dt in samples:
        res = inspect_single_file(name, json.dumps(payload).encode("utf-8"))
        assert res["detected_format"] == exp_fmt, f"{name}: got {res['detected_format']}"
        assert res["data_type"] == exp_dt, f"{name}: got {res['data_type']}"


def test_safe_zip_bulk_import_and_security_guards():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sequences/ins.fasta", ">INS\nATGGCCCTGTGG\n")
        zf.writestr("structures/mini.xyz", "2\nH2\nH 0 0 0\nH 0.74 0 0\n")
        zf.writestr("__MACOSX/._ins.fasta", b"junk")
        zf.writestr(".DS_Store", b"junk")
        zf.writestr("../evil.txt", "should be blocked")
        zf.writestr("/abs/evil.txt", "should be blocked")
        # Symlink entry
        sym = zipfile.ZipInfo("link.txt")
        sym.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(sym, "/etc/passwd")

    descs, sec = process_upload_payload("bundle.zip", buf.getvalue())
    assert sec is not None
    assert sec["skipped_junk"] == 2
    assert sec["blocked_entries"] == 3
    statuses = {d["filename"]: d["status"] for d in descs}
    assert statuses["ins.fasta"] == "imported"
    assert statuses["mini.xyz"] == "imported"
    assert statuses["bundle.zip:../evil.txt"] == "skipped"
    assert statuses["bundle.zip:/abs/evil.txt"] == "skipped"
    assert statuses["bundle.zip:link.txt"] == "skipped"


def test_zip_bomb_and_file_count_limits():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big1.txt", "A" * 5000)
        zf.writestr("big2.txt", "A" * 5000)

    descs, sec = extract_and_inspect_zip("bomb.zip", buf.getvalue(), max_single_bytes=3000)
    assert sec["blocked_entries"] >= 1
    assert all(d["status"] == "skipped" for d in descs)

    buf_total = io.BytesIO()
    with zipfile.ZipFile(buf_total, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.txt", "A" * 2000)
        zf.writestr("b.txt", "A" * 2000)
    descs2, sec2 = extract_and_inspect_zip("total.zip", buf_total.getvalue(), max_single_bytes=3000, max_total_bytes=3000)
    assert sec2["blocked_entries"] == 1
    assert any(d["detected_format"] == "zip_bomb_blocked" for d in descs2)


def test_corrupt_files_degrade_cleanly_via_api(isolated_db):
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("ok.fasta", ">S1\nATGGCC\n")
        zf.writestr("bad.json", "{not valid json")
        zf.writestr("../escape.txt", "blocked")

    resp = client.post(
        "/api/v1/library/import",
        files=[
            ("files", ("batch.zip", io.BytesIO(zbuf.getvalue()), "application/zip")),
            ("files", ("broken.zip", io.BytesIO(b"not-a-zip"), "application/zip")),
            ("files", ("bin.dat", io.BytesIO(b"\x00\x01\x02binary"), "application/octet-stream")),
        ],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["imported_count"] == 1
    assert body["skipped_count"] >= 4
    assert len(body["report"]) >= 5
    assert body["zip_security"]
    assert client.get("/api/v1/library").json()["total"] == 1
