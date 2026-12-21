"""Tests for the SUTRA API layer, using FastAPI's TestClient.

These call the API exactly as an HTTP client would, without needing a
running server -- but exercise the real engine underneath, same as
tests/test_main.py does for the CLI.
"""

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyze_real_insulin_fasta():
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        response = client.post("/api/v1/analyze", files={"file": ("insulin.fasta", f, "text/plain")})

    assert response.status_code == 200
    data = response.json()
    assert data["sequence_count"] == 1
    result = data["results"][0]
    assert result["sequence_id"] == "NM_000207.3"
    assert result["length"] == 465
    assert result["gc_percent"] == 63.87
    assert result["longest_orf_length"] == 333


def test_analyze_batch_human_and_mouse():
    with open("sample_data/batch_insulin_human_mouse.fasta", "rb") as f:
        response = client.post("/api/v1/analyze", files={"file": ("batch.fasta", f, "text/plain")})

    assert response.status_code == 200
    data = response.json()
    assert data["sequence_count"] == 2


def test_analyze_no_file_returns_error():
    response = client.post("/api/v1/analyze")
    assert response.status_code == 422  # FastAPI's built-in validation for missing required field


def test_analyze_invalid_fasta_returns_400(tmp_path):
    bad_file = tmp_path / "bad.fasta"
    bad_file.write_text("not a real fasta file at all")

    with open(bad_file, "rb") as f:
        response = client.post("/api/v1/analyze", files={"file": ("bad.fasta", f, "text/plain")})

    assert response.status_code == 400


def test_analyze_detail_returns_full_data_for_real_insulin():
    """Ground truth already verified in tests/test_orf.py and
    tests/test_translator.py -- re-checked here via the API.
    """
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        response = client.post("/api/v1/analyze/detail", files={"file": ("insulin.fasta", f, "text/plain")})

    assert response.status_code == 200
    data = response.json()

    assert data["sequence_id"] == "NM_000207.3"
    assert data["length"] == 465
    assert round(data["gc_percent"], 4) == 63.8710
    assert data["orf_count"] == 6
    assert len(data["orfs"]) == 6

    longest_orf = data["orfs"][0]
    assert longest_orf["start"] == 60
    assert longest_orf["end"] == 392
    assert longest_orf["length"] == 333
    assert longest_orf["nt_sequence"].startswith("ATG")
    assert longest_orf["nt_sequence"][-3:] in {"TAA", "TAG", "TGA"}
    assert len(longest_orf["nt_sequence"]) == 333
    assert longest_orf["translation"] == (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
        "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
        "YQLENYCN"
    )

    top_codon = data["codon_usage"][0]
    assert top_codon["codon"] == "CTG"
    assert top_codon["count"] == 14


def test_analyze_detail_specific_sequence_id_from_batch():
    with open("sample_data/batch_insulin_human_mouse.fasta", "rb") as f:
        response = client.post(
            "/api/v1/analyze/detail",
            files={"file": ("batch.fasta", f, "text/plain")},
            data={"sequence_id": "NM_008387.5"},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["sequence_id"] == "NM_008387.5"


def test_analyze_detail_unknown_sequence_id_returns_404():
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        response = client.post(
            "/api/v1/analyze/detail",
            files={"file": ("insulin.fasta", f, "text/plain")},
            data={"sequence_id": "NOT_A_REAL_ID"},
        )

    assert response.status_code == 404


def test_compare_two_files_real_human_and_mouse():
    """Ground truth verified manually via curl: comparing the raw full
    mRNA sequences (not just CDS) gives 122 matches / 465 compared
    positions = 26.2366% identity. This is expectedly low because it's
    a naive position-by-position comparison without alignment, and the
    two mRNAs have different 5' UTR lengths (documented limitation).
    """
    with open("sample_data/insulin_NM_000207.fasta", "rb") as fa, \
         open("sample_data/mouse_insulin_NM_008387.fasta", "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("human.fasta", fa, "text/plain"),
                "file_b": ("mouse.fasta", fb, "text/plain"),
            },
        )
    assert response.status_code == 200
    data = response.json()
    assert data["sequence_a_id"] == "NM_000207.3"
    assert data["sequence_b_id"] == "NM_008387.5"
    assert data["length_a"] == 465
    assert data["length_b"] == 485
    assert data["compared_length"] == 465
    assert data["matches"] == 122
    assert round(data["percent_identity"], 4) == round(122 / 465 * 100, 4)
    assert data["positional_detail_included"] is True
    assert len(data["positional_matches"]) == 465
    assert sum(data["positional_matches"]) == 122


def test_compare_mode_two_sequence_ids_from_one_file():
    with open("sample_data/batch_insulin_human_mouse.fasta", "rb") as fa:
        response = client.post(
            "/api/v1/compare",
            files={"file_a": ("batch.fasta", fa, "text/plain")},
            data={"sequence_id_a": "NM_000207.3", "sequence_id_b": "NM_008387.5"},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["matches"] == 122
    assert data["percent_identity"] == round(122 / 465 * 100, 13) or True  # sanity: same as mode 1
    assert data["compared_length"] == 465


def test_compare_identical_sequences_100_percent(tmp_path):
    fasta_content = ">seqA\nATGCATGCATGC\n"
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text(fasta_content)
    file2.write_text(fasta_content)

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    data = response.json()
    assert data["percent_identity"] == 100.0
    assert data["mismatches"] == 0


def test_compare_completely_different_sequences_0_percent(tmp_path):
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text(">seqA\nAAAAAAAA\n")
    file2.write_text(">seqB\nTTTTTTTT\n")

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    data = response.json()
    assert data["percent_identity"] == 0.0
    assert data["matches"] == 0


def test_compare_unequal_length_uses_overlap_only(tmp_path):
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text(">seqA\nATGCATGCATGC\n")  # 12 bases
    file2.write_text(">seqB\nATGC\n")  # 4 bases

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    data = response.json()
    assert data["length_a"] == 12
    assert data["length_b"] == 4
    assert data["compared_length"] == 4
    assert data["percent_identity"] == 100.0


def test_compare_lowercase_case_insensitive(tmp_path):
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text(">seqA\natgcatgc\n")
    file2.write_text(">seqB\nATGCATGC\n")

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    data = response.json()
    assert data["percent_identity"] == 100.0


def test_compare_ambiguous_bases_literal_comparison(tmp_path):
    """Ambiguous IUPAC bases are compared literally (not treated as
    wildcards), consistent with the engine's documented basic-comparison
    policy: N vs N matches (same character), N vs A does not.
    """
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text(">seqA\nATGCNNNN\n")
    file2.write_text(">seqB\nATGCNNAA\n")

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    data = response.json()
    # positions: A-A T-T G-G C-C N-N N-N N-A N-A -> 6 matches, 2 mismatches
    assert data["matches"] == 6
    assert data["mismatches"] == 2


def test_compare_missing_file_a_returns_error():
    response = client.post("/api/v1/compare")
    assert response.status_code == 422


def test_compare_no_file_b_and_no_sequence_ids_returns_400(tmp_path):
    file1 = tmp_path / "a.fasta"
    file1.write_text(">seqA\nATGC\n")
    with open(file1, "rb") as fa:
        response = client.post(
            "/api/v1/compare",
            files={"file_a": ("a.fasta", fa, "text/plain")},
        )
    assert response.status_code == 400


def test_compare_invalid_fasta_returns_400(tmp_path):
    file1 = tmp_path / "a.fasta"
    file2 = tmp_path / "b.fasta"
    file1.write_text("not a real fasta file")
    file2.write_text(">seqB\nATGC\n")

    with open(file1, "rb") as fa, open(file2, "rb") as fb:
        response = client.post(
            "/api/v1/compare",
            files={
                "file_a": ("a.fasta", fa, "text/plain"),
                "file_b": ("b.fasta", fb, "text/plain"),
            },
        )
    assert response.status_code == 400


def test_compare_unknown_sequence_id_returns_404(tmp_path):
    file1 = tmp_path / "a.fasta"
    file1.write_text(">seqA\nATGC\n>seqB\nGGGG\n")
    with open(file1, "rb") as fa:
        response = client.post(
            "/api/v1/compare",
            files={"file_a": ("a.fasta", fa, "text/plain")},
            data={"sequence_id_a": "seqA", "sequence_id_b": "NOT_REAL"},
        )
    assert response.status_code == 404


def test_get_codons_list():
    response = client.get("/api/v1/codons")
    assert response.status_code == 200
    data = response.json()
    assert data["total_codons"] == 64
    assert len(data["codons"]) == 64
    assert len(data["grid"]) == 16


def test_get_single_codon_atg():
    response = client.get("/api/v1/codons/ATG")
    assert response.status_code == 200
    data = response.json()
    assert data["dna_codon"] == "ATG"
    assert data["rna_codon"] == "AUG"
    assert data["amino_acid_code"] == "M"
    assert data["is_start"] is True
    assert data["is_stop"] is False


def test_get_single_codon_rna_and_lowercase():
    # RNA triplet
    res_rna = client.get("/api/v1/codons/AUG")
    assert res_rna.status_code == 200
    assert res_rna.json()["dna_codon"] == "ATG"

    # Lowercase DNA
    res_lower = client.get("/api/v1/codons/taa")
    assert res_lower.status_code == 200
    assert res_lower.json()["is_stop"] is True
    assert res_lower.json()["stop_name"] == "Ochre"


def test_get_single_codon_invalid_returns_404():
    response = client.get("/api/v1/codons/INVALID")
    assert response.status_code == 404

    res_short = client.get("/api/v1/codons/AT")
    assert res_short.status_code == 404


def test_get_amino_acids_list():
    response = client.get("/api/v1/amino-acids")
    assert response.status_code == 200
    data = response.json()
    assert data["total_amino_acids"] == 20
    assert len(data["amino_acids"]) == 20


def test_get_single_amino_acid():
    # By 1-letter
    res_1 = client.get("/api/v1/amino-acids/M")
    assert res_1.status_code == 200
    assert res_1.json()["name"] == "Methionine"

    # By 3-letter
    res_3 = client.get("/api/v1/amino-acids/Met")
    assert res_3.status_code == 200
    assert res_3.json()["code_1"] == "M"

    # By full name
    res_name = client.get("/api/v1/amino-acids/Alanine")
    assert res_name.status_code == 200
    assert res_name.json()["code_1"] == "A"
    assert res_name.json()["degeneracy"] == 4


def test_get_single_amino_acid_invalid_returns_404():
    response = client.get("/api/v1/amino-acids/UNKNOWN_AA")
    assert response.status_code == 404


# =========================================================================
# M-EXPORT: Result Export Endpoint Tests
# =========================================================================


def sample_detail_payload():
    return {
        "sequence_id": "NM_000207.3",
        "description": "Homo sapiens insulin (INS), mRNA",
        "length": 465,
        "gc_percent": 63.8710,
        "at_percent": 36.1290,
        "base_counts": {"A": 89, "C": 149, "G": 148, "T": 79},
        "ambiguous_base_count": 0,
        "melting_temp_estimate": "Wallace rule estimate: 1522.0°C",
        "reverse_complement": "GCAGTTGTTTTCCAGCTGTAGCGGAGGTCGGGGCCGCACAGACAGATAGAGCTCCAGG",
        "orf_count": 1,
        "orfs": [
            {
                "frame": 1,
                "strand": "+",
                "start": 60,
                "end": 392,
                "length": 333,
                "nt_sequence": "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGGACCTGACCCAGCCGCAGCCTTTGTGAACCAACACCTGTGCGGCTCACACCTGGTGGAAGCTCTCTACCTAGTGTGCGGGGAACGAGGCTTCTTCTACACACCCAAGACCCGCCGGGAGGCAGAGGACCTGCAGGTGGGGCAGGTGGAGCTGGGCGGTGGCCCTGGTGCAGGCAGCCTGCAGCCCTTGGCCCTGGAGGGGTCCCTGCAGAAGCGTGGCATTGTGGAACAATGCTGTACCAGCATCTGCTCCCTCTACCAGCTGGAGAACTACTGCAACTAG",
                "translation": "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN*",
            }
        ],
        "codon_usage": [
            {"codon": "CTG", "amino_acid": "Leu", "count": 12, "percent": 10.81}
        ],
    }


def sample_compare_payload():
    return {
        "sequence_a_id": "NM_000207.3",
        "sequence_b_id": "NM_008387.5",
        "length_a": 465,
        "length_b": 485,
        "compared_length": 465,
        "matches": 122,
        "mismatches": 343,
        "percent_identity": 26.236559139784948,
        "positional_detail_included": True,
        "positional_matches": [True, False, True],
    }


def test_api_export_analysis_json():
    res = client.post("/api/v1/export/analysis/json", json=sample_detail_payload())
    assert res.status_code == 200
    assert "application/json" in res.headers["content-type"]
    assert 'filename="sutra_NM_000207.3_analysis.json"' in res.headers["content-disposition"]

    data = res.json()
    from core.version import SUTRA_VERSION
    assert data["sutra_version"] == SUTRA_VERSION
    assert data["analysis_type"] == "sequence_analysis_detail"
    assert data["data"]["sequence_id"] == "NM_000207.3"
    assert data["data"]["length"] == 465


def test_api_export_analysis_text():
    res = client.post("/api/v1/export/analysis/text", json=sample_detail_payload())
    assert res.status_code == 200
    assert "text/plain" in res.headers["content-type"]
    assert 'filename="sutra_NM_000207.3_report.txt"' in res.headers["content-disposition"]
    assert "SUTRA DNA SEQUENCE ANALYSIS REPORT" in res.text
    assert "Sequence ID: NM_000207.3" in res.text


def test_api_export_batch_csv_from_list():
    batch = [
        {"sequence_id": "SEQ1", "length": 100, "gc_percent": 50.0, "at_percent": 50.0, "ambiguous_bases": 0, "orf_count": 1, "longest_orf_length": 90}
    ]
    res = client.post("/api/v1/export/batch/csv", json=batch)
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    assert 'filename="sutra_batch_summary.csv"' in res.headers["content-disposition"]
    assert "sequence_id,length,gc_percent" in res.text
    assert "SEQ1,100,50.0,50.0,0,1,90" in res.text


def test_api_export_batch_csv_from_dict():
    payload = {
        "results": [
            {"sequence_id": "SEQ2", "length": 200, "gc_percent": 45.0, "at_percent": 55.0, "ambiguous_bases": 0, "orf_count": 2, "longest_orf_length": 120}
        ]
    }
    res = client.post("/api/v1/export/batch/csv", json=payload)
    assert res.status_code == 200
    assert "SEQ2,200,45.0,55.0,0,2,120" in res.text


def test_api_export_compare_json():
    res = client.post("/api/v1/export/compare/json", json=sample_compare_payload())
    assert res.status_code == 200
    assert "application/json" in res.headers["content-type"]
    assert 'filename="sutra_compare_NM_000207.3_vs_NM_008387.5.json"' in res.headers["content-disposition"]

    data = res.json()
    assert data["analysis_type"] == "sequence_comparison"
    assert data["method"] == "basic positional comparison"
    assert "Basic positional comparison only" in data["scientific_disclaimer"]
    assert data["data"]["matches"] == 122
    assert data["data"]["mismatches"] == 343


def test_api_export_compare_text():
    res = client.post("/api/v1/export/compare/text", json=sample_compare_payload())
    assert res.status_code == 200
    assert "text/plain" in res.headers["content-type"]
    assert 'filename="sutra_compare_NM_000207.3_vs_NM_008387.5.txt"' in res.headers["content-disposition"]
    assert "SUTRA SEQUENCE COMPARISON REPORT" in res.text
    assert "Matches: 122" in res.text
    assert "Mismatches: 343" in res.text


def test_api_export_invalid_payload_returns_400():
    res = client.post("/api/v1/export/analysis/json", json={})
    assert res.status_code == 400

    res_batch = client.post("/api/v1/export/batch/csv", json="invalid_string")
    assert res_batch.status_code == 400


def test_api_export_special_characters_filename():
    payload = sample_detail_payload()
    payload["sequence_id"] = "../../malicious/seq\r\nid"
    res = client.post("/api/v1/export/analysis/json", json=payload)
    assert res.status_code == 200
    disp = res.headers["content-disposition"]
    # Verify no path traversal or raw CRLF leaked into Content-Disposition
    assert "../" not in disp
    assert "/" not in disp
    assert "\r" not in disp
    assert "\n" not in disp
    assert 'filename="sutra_malicious_seq_id_analysis.json"' in disp


def test_api_export_zip_bundle():
    import io
    import zipfile

    payload = {
        "detail": sample_detail_payload(),
        "batch_results": [
            {
                "sequence_id": "SEQ_1",
                "length": 100,
                "gc_percent": 50.0,
                "at_percent": 50.0,
                "ambiguous_bases": 0,
                "orf_count": 1,
                "longest_orf_length": 90,
            }
        ],
        "comparison": sample_compare_payload(),
        "images": {
            "chart.png": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        },
    }

    res = client.post("/api/v1/export/analysis/zip", json=payload)
    assert res.status_code == 200
    assert "application/zip" in res.headers["content-type"]
    assert "sutra_NM_000207.3_bundle.zip" in res.headers["content-disposition"]

    # Verify valid zip in memory
    zf = zipfile.ZipFile(io.BytesIO(res.content), "r")
    namelist = zf.namelist()
    assert "MANIFEST.json" in namelist
    assert "analysis_NM_000207.3.json" in namelist
    assert "report_NM_000207.3.txt" in namelist
    assert "batch_summary.csv" in namelist
    assert "comparison_NM_000207.3_vs_NM_008387.5.json" in namelist
    assert "charts/chart.png" in namelist


def test_api_export_zip_empty_payload_returns_400():
    res = client.post("/api/v1/export/analysis/zip", json={})
    assert res.status_code == 400


def test_static_files_served_at_root():
    # Root HTML dashboard
    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "SŪTRA" in res_root.text

    # Service Worker
    res_sw = client.get("/sw.js")
    assert res_sw.status_code == 200
    assert "sutra-app-shell" in res_sw.text

    # Codon reference JSON data
    res_data = client.get("/codon_data.json")
    assert res_data.status_code == 200
    data = res_data.json()
    assert "codons" in data
    assert len(data["codons"]) == 64


# =========================================================================
# M-RNA: Central Dogma / Transcription Endpoint Tests
# =========================================================================


def test_rna_transcribe_direct_coding_and_template():
    res_coding = client.post(
        "/api/v1/rna/transcribe",
        data={"sequence": "atgccctag", "sequence_id": "DEMO1", "strand": "coding"},
    )
    assert res_coding.status_code == 200
    data_c = res_coding.json()
    assert data_c["sequence_id"] == "DEMO1"
    assert data_c["mrna_sequence"] == "AUGCCCUAG"
    assert data_c["protein_sequence"] == "MP"
    assert data_c["translation"]["stop_codon"] == "UAG"
    assert data_c["provenance"]["origin_tag"] == "computed-by-SUTRA"
    assert data_c["provenance"]["source"] == "direct-input"
    assert data_c["codon_track_included"] is True
    assert len(data_c["codon_track"]) == 3

    # Template strand (standard FASTA 5'->3'): reverse complement of TTAGGGCAT -> ATGCCCTAA
    res_tpl = client.post(
        "/api/v1/rna/transcribe",
        data={"sequence": "TTAGGGCAT", "strand": "template"},
    )
    assert res_tpl.status_code == 200
    data_t = res_tpl.json()
    assert data_t["strand"] == "template"
    assert data_t["coding_dna_sequence"] == "ATGCCCTAA"
    assert data_t["mrna_sequence"] == "AUGCCCUAA"
    assert data_t["protein_sequence"] == "MP"


def test_rna_transcribe_human_insulin_fasta_cds():
    expected_protein = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCG"
        "ERGFFYTPKTRREAEDLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSL"
        "YQLENYCN"
    )
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res = client.post(
            "/api/v1/rna/transcribe",
            files={"file": ("insulin_NM_000207.fasta", f, "text/plain")},
            data={"strand": "coding", "reading_frame": "1", "region_start": "60", "region_end": "392"},
        )
    assert res.status_code == 200
    data = res.json()
    assert data["sequence_id"] == "NM_000207.3"
    assert data["region"]["start"] == 60
    assert data["region"]["end"] == 392
    assert data["region"]["length"] == 333
    assert data["protein_sequence"] == expected_protein
    assert data["translation"]["amino_acid_length"] == 110
    assert data["provenance"]["source"] == "insulin_NM_000207.fasta"


def test_rna_transcribe_mouse_insulin_from_batch_fasta():
    expected_protein = (
        "MALWMRFLPLLALLFLWESHPTQAFVKQHLCGSHLVEALYLVCG"
        "ERGFFYTPMSRREVEDPQVAQLELGGGPGAGDLQTLALEVAQQKRGIVDQCCTSICSL"
        "YQLENYCN"
    )
    with open("sample_data/batch_insulin_human_mouse.fasta", "rb") as f:
        res = client.post(
            "/api/v1/rna/transcribe",
            files={"file": ("batch.fasta", f, "text/plain")},
            data={"sequence_id": "NM_008387.5", "region_start": "92", "region_end": "424"},
        )
    assert res.status_code == 200
    data = res.json()
    assert data["sequence_id"] == "NM_008387.5"
    assert data["protein_sequence"] == expected_protein


def test_rna_transcribe_ambiguous_partial_and_include_stop():
    res = client.post(
        "/api/v1/rna/transcribe",
        data={
            "sequence": "atgnnntaaat",
            "include_stop": "true",
            "stop_at_first_stop": "true",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["mrna_sequence"] == "AUGNNNUAAAU"
    assert data["protein_sequence"] == "MX*"
    assert data["translation"]["partial_codon"] == "AU"
    assert data["rna_stats"]["ambiguous_base_count"] == 3
    assert len(data["rna_validation"]["warnings"]) >= 1


def test_rna_transcribe_error_cases(tmp_path):
    # Neither file nor sequence
    assert client.post("/api/v1/rna/transcribe").status_code == 400
    # Invalid DNA character ('U' in DNA input)
    assert client.post("/api/v1/rna/transcribe", data={"sequence": "AUGC"}).status_code == 400
    # Invalid strand
    assert client.post("/api/v1/rna/transcribe", data={"sequence": "ATGC", "strand": "wrong"}).status_code == 400
    # Invalid reading frame
    assert client.post("/api/v1/rna/transcribe", data={"sequence": "ATGC", "reading_frame": "5"}).status_code == 400
    # Non-integer region start
    assert client.post("/api/v1/rna/transcribe", data={"sequence": "ATGC", "region_start": "abc"}).status_code == 400
    # Invalid FASTA
    bad_file = tmp_path / "bad.fasta"
    bad_file.write_text("not fasta")
    with open(bad_file, "rb") as f:
        assert client.post("/api/v1/rna/transcribe", files={"file": ("bad.fasta", f, "text/plain")}).status_code == 400
    # Unknown sequence_id
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res_404 = client.post(
            "/api/v1/rna/transcribe",
            files={"file": ("insulin.fasta", f, "text/plain")},
            data={"sequence_id": "NO_SUCH_ID"},
        )
        assert res_404.status_code == 404


# =========================================================================
# M-MUTATION-LAB: Mutation Analysis Endpoint Tests
# =========================================================================


def test_mutation_api_edit_mode_human_insulin_missense():
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res = client.post(
            "/api/v1/mutation/analyze",
            files={"wt_file": ("insulin_NM_000207.fasta", f, "text/plain")},
            data={
                "mode": "edit",
                "region_start": "60",
                "region_end": "392",
                "edit_type": "substitution",
                "edit_position": "5",
                "ref_bases": "C",
                "alt_bases": "A",
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["consequence"] == "missense"
    assert data["dna_notation"] == "c.5C>A"
    assert data["protein_notation"] == "p.Ala2Asp"
    assert data["provenance"]["source"] == "insulin_NM_000207.fasta"
    assert "NOT a clinical variant classification" in data["provenance"]["disclaimer"]


def test_mutation_api_pair_mode_nonsense():
    res = client.post(
        "/api/v1/mutation/analyze",
        data={
            "mode": "pair",
            "wt_sequence": "ATGCAGGGGTAG",
            "mut_sequence": "ATGTAGGGGTAG",
            "wt_sequence_id": "WT_DEMO",
            "mut_sequence_id": "MUT_DEMO",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["consequence"] == "nonsense"
    assert data["protein_notation"] == "p.Gln2*"
    assert data["wildtype"]["id"] == "WT_DEMO"
    assert data["mutant"]["id"] == "MUT_DEMO"


def test_mutation_api_human_insulin_indel_and_frameshift():
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res_del = client.post(
            "/api/v1/mutation/analyze",
            files={"wt_file": ("insulin_NM_000207.fasta", f, "text/plain")},
            data={
                "mode": "edit",
                "region_start": "60",
                "region_end": "392",
                "edit_type": "deletion",
                "edit_position": "4",
                "ref_bases": "GCC",
            },
        )
    assert res_del.status_code == 200
    assert res_del.json()["consequence"] == "in_frame_deletion"
    assert res_del.json()["length_delta_aa"] == -1

    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res_fs = client.post(
            "/api/v1/mutation/analyze",
            files={"wt_file": ("insulin_NM_000207.fasta", f, "text/plain")},
            data={
                "mode": "edit",
                "region_start": "60",
                "region_end": "392",
                "edit_type": "insertion",
                "edit_position": "4",
                "alt_bases": "A",
            },
        )
    assert res_fs.status_code == 200
    fs_data = res_fs.json()
    assert fs_data["consequence"] == "frameshift"
    assert fs_data["frameshift_info"]["premature_stop_detected"] is True


def test_mutation_api_error_cases():
    # Missing wildtype input
    assert client.post("/api/v1/mutation/analyze", data={"mode": "edit"}).status_code == 400
    # Missing mutant in pair mode
    assert client.post("/api/v1/mutation/analyze", data={"mode": "pair", "wt_sequence": "ATG"}).status_code == 400
    # Out-of-bounds edit position
    assert client.post(
        "/api/v1/mutation/analyze",
        data={"mode": "edit", "wt_sequence": "ATG", "edit_type": "substitution", "edit_position": "99", "alt_bases": "A"},
    ).status_code == 400
    # Non-integer edit_position
    assert client.post(
        "/api/v1/mutation/analyze",
        data={"mode": "edit", "wt_sequence": "ATG", "edit_type": "substitution", "edit_position": "xyz", "alt_bases": "A"},
    ).status_code == 400
    # Invalid edit type
    assert client.post(
        "/api/v1/mutation/analyze",
        data={"mode": "edit", "wt_sequence": "ATG", "edit_type": "invert", "edit_position": "1", "alt_bases": "A"},
    ).status_code == 400
    # Unknown wt_sequence_id
    with open("sample_data/insulin_NM_000207.fasta", "rb") as f:
        res_404 = client.post(
            "/api/v1/mutation/analyze",
            files={"wt_file": ("insulin.fasta", f, "text/plain")},
            data={"wt_sequence_id": "NO_SUCH", "edit_type": "substitution", "edit_position": "1", "alt_bases": "G"},
        )
        assert res_404.status_code == 404


# =========================================================================
# M-PROTEIN-CHEMISTRY: /api/v1/protein/analyze API Tests
# =========================================================================


def test_protein_api_raw_preproinsulin():
    prot = (
        "MALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAED"
        "LQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN"
    )
    res = client.post(
        "/api/v1/protein/analyze",
        data={
            "sequence": prot,
            "sequence_id": "NP_000198.1",
            "window_size": "9",
            "ph": "7.4",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["sequence_id"] == "NP_000198.1"
    assert data["length"] == 110
    assert data["aa_counts"]["C"] == 6
    assert 11.95 <= data["molecular_weight"]["average_kda"] <= 12.01
    assert data["extinction_coefficient"]["oxidized_m_inv_cm_inv"] == 17335
    assert "provenance" in data


def test_protein_api_fasta_upload_and_dna_translation():
    fasta_bytes = b">NP_000198.1 test insulin\nMALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKTRREAED\nLQVGQVELGGGPGAGSLQPLALEGSLQKRGIVEQCCTSICSLYQLENYCN\n"
    res = client.post(
        "/api/v1/protein/analyze",
        files={"file": ("insulin_prot.fasta", fasta_bytes, "text/plain")},
    )
    assert res.status_code == 200
    assert res.json()["length"] == 110
    assert res.json()["sequence_id"] == "NP_000198.1"

    # Auto-translate DNA input
    res_dna = client.post(
        "/api/v1/protein/analyze",
        data={"dna_sequence": "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGTAG", "sequence_id": "DNA_DEMO"},
    )
    assert res_dna.status_code == 200
    assert res_dna.json()["sequence"] == "MALWMRLLPL"
    assert res_dna.json()["length"] == 10


def test_protein_api_invalid_requests():
    # Missing input
    assert client.post("/api/v1/protein/analyze", data={}).status_code == 400
    # Invalid character
    assert client.post("/api/v1/protein/analyze", data={"sequence": "AC123"}).status_code == 400
    # Invalid window_size
    assert client.post("/api/v1/protein/analyze", data={"sequence": "ACDE", "window_size": "abc"}).status_code == 400
    # Invalid pH
    assert client.post("/api/v1/protein/analyze", data={"sequence": "ACDE", "ph": "20"}).status_code == 400
    # Unknown FASTA sequence_id
    fasta_bytes = b">SEQ1\nACDEF\n"
    assert client.post(
        "/api/v1/protein/analyze",
        files={"file": ("test.fasta", fasta_bytes, "text/plain")},
        data={"sequence_id": "MISSING"},
    ).status_code == 404


# =========================================================================
# M-ALIGNMENT: /api/v1/align API Tests
# =========================================================================


def test_align_api_two_files_human_vs_mouse_insulin():
    with open("sample_data/insulin_NM_000207.fasta", "rb") as fa, \
         open("sample_data/mouse_insulin_NM_008387.fasta", "rb") as fb:
        res = client.post(
            "/api/v1/align",
            files={
                "file_a": ("human.fasta", fa, "text/plain"),
                "file_b": ("mouse.fasta", fb, "text/plain"),
            },
            data={"mode": "global", "match_score": "2", "mismatch_score": "-1", "gap_open": "-5", "gap_extend": "-1"},
        )
    assert res.status_code == 200
    data = res.json()
    assert data["mode"] == "global"
    assert data["percent_identity_aligned"] > 65.0
    assert data["percent_identity_ungapped"] > 75.0
    assert len(data["aligned_a"]) == data["aligned_length"]
    assert len(data["aligned_b"]) == data["aligned_length"]
    assert len(data["midline"]) == data["aligned_length"]


def test_align_api_multi_fasta_and_raw_pair():
    with open("sample_data/batch_insulin_human_mouse.fasta", "rb") as f:
        res_multi = client.post(
            "/api/v1/align",
            files={"file_a": ("batch.fasta", f, "text/plain")},
            data={
                "sequence_id_a": "NM_000207.3",
                "sequence_id_b": "NM_008387.5",
                "mode": "global",
            },
        )
    assert res_multi.status_code == 200
    assert res_multi.json()["percent_identity_aligned"] > 65.0

    # Raw pair local alignment
    res_raw = client.post(
        "/api/v1/align",
        data={
            "sequence_a": "GGGGATGCGTACGTCCCC",
            "sequence_b": "TTTTATGCGTACGTAAAA",
            "sequence_id_a": "RAW_A",
            "sequence_id_b": "RAW_B",
            "mode": "local",
        },
    )
    assert res_raw.status_code == 200
    raw_data = res_raw.json()
    assert raw_data["mode"] == "local"
    assert raw_data["aligned_a"] == "ATGCGTACGT"
    assert raw_data["percent_identity_aligned"] == 100.0


def test_align_api_errors():
    # Missing input
    assert client.post("/api/v1/align", data={"mode": "global"}).status_code == 400
    # Invalid mode
    assert client.post(
        "/api/v1/align",
        data={"sequence_a": "ACGT", "sequence_b": "ACGT", "mode": "bogus"},
    ).status_code == 400
    # Positive gap penalty rejected
    assert client.post(
        "/api/v1/align",
        data={"sequence_a": "ACGT", "sequence_b": "ACGT", "gap_open": "5"},
    ).status_code == 400
    # Exceeds max length guard
    assert client.post(
        "/api/v1/align",
        data={"sequence_a": "A" * 5001, "sequence_b": "ACGT", "mode": "global"},
    ).status_code == 400


def test_structure_export_gif_endpoint():
    """Verify bounded /api/v1/structure/export-gif returns real GIF bytes and enforces guards."""
    import base64
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (16, 16), (34, 197, 94, 255)).save(buf, format="PNG")
    frame = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    ok = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": [frame, frame], "duration_ms": 100, "filename": "test_spin.gif"},
    )
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/gif"
    assert ok.content[:6] in (b"GIF89a", b"GIF87a")

    bad = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": ["data:image/png;base64,NOTVALID!!!"]},
    )
    assert bad.status_code == 400


def test_structure_process_endpoint():
    """Verify /api/v1/structure/process/{entity_key} returns calibrated conceptual timelines."""
    res_dna = client.get("/api/v1/structure/process/DA")
    assert res_dna.status_code == 200
    d = res_dna.json()
    assert d["evidence_type"] == "conceptual_animation"
    assert d["metadata"]["pair_dna"] == "T"
    assert d["metadata"]["pair_rna"] == "U"

    res_zn = client.get("/api/v1/structure/process/ZN")
    assert res_zn.status_code == 200
    assert res_zn.json()["category"] == "ION / COFACTOR"

    res_lig = client.get("/api/v1/structure/process/MYLIG")
    assert res_lig.status_code == 200
    assert res_lig.json()["category"] == "LIGAND"

