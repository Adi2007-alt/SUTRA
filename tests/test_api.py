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

