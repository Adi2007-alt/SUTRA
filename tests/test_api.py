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
