"""Tests for v0.18.0 comparison.msa (lightweight star alignment & conservation)."""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from comparison.msa import MAX_MSA_SEQS, compute_star_msa

client = TestClient(app)


def test_star_msa_consensus_and_conservation():
    seqs = [
        {"id": "S1", "sequence": "ATGGCCCTGTGGATG"},
        {"id": "S2", "sequence": "ATGGCCCTATGGATG"},
        {"id": "S3", "sequence": "ATGGCCCTGTGGATG"},
    ]
    res = compute_star_msa(seqs)
    assert res["method"] == "lightweight_star_alignment"
    assert res["sequence_count"] == 3
    assert len(res["consensus"]) == res["alignment_length"]
    assert res["mean_conservation"] > 0.9
    assert len(res["conserved_regions"]) >= 1
    assert "NOT full progressive/iterative MSA" in res["disclaimer"]


def test_star_msa_guard_limits():
    with pytest.raises(ValueError, match="At least 2"):
        compute_star_msa([{"id": "ONLY_ONE", "sequence": "ATGC"}])
    too_many = [{"id": f"S{i}", "sequence": "ATGCAT"} for i in range(MAX_MSA_SEQS + 1)]
    with pytest.raises(ValueError, match="guard limit"):
        compute_star_msa(too_many)


def test_msa_api_endpoint():
    r = client.post(
        "/api/v1/compare/msa",
        json={
            "sequences": [
                {"id": "A", "sequence": "ATGGCCCTGTGG"},
                {"id": "B", "sequence": "ATGGCCCTATGG"},
            ]
        },
    )
    assert r.status_code == 200
    assert r.json()["method"] == "lightweight_star_alignment"
    assert client.post("/api/v1/compare/msa", json={"sequences": [{"id": "A", "sequence": "ATG"}]}).status_code == 400
