"""Tests for v1.3.0: Statistics Engine, Exploratory Omics, Capabilities & R Templates."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core.r_bridge import generate_r_script
from stats.engine import (
    chi_square_contingency,
    compare_two_groups,
    correlation_matrix,
    describe_values,
    simple_linear_regression,
)
from stats.omics import benjamini_hochberg_fdr, explore_expression_matrix

client = TestClient(app)


def test_describe_correlation_regression_welch_chi2():
    desc = describe_values([2, 4, 4, 4, 5, 5, 7, 9], label="sample")
    assert desc["n"] == 8
    assert math.isclose(desc["mean"], 5.0, abs_tol=1e-6)
    assert math.isclose(desc["median"], 4.5, abs_tol=1e-6)
    assert math.isclose(desc["std"], math.sqrt(32 / 7), abs_tol=1e-5)
    assert math.isclose(desc["iqr"], 1.5, abs_tol=1e-5)

    corr = correlation_matrix({"a": [1, 2, 3, 4, 5], "b": [2, 4, 6, 8, 10]}, method="pearson")
    assert math.isclose(corr["matrix"][0][1], 1.0, abs_tol=1e-6)
    scorr = correlation_matrix({"a": [1, 2, 3, 4, 5], "b": [10, 20, 40, 80, 160]}, method="spearman")
    assert math.isclose(scorr["matrix"][0][1], 1.0, abs_tol=1e-6)

    reg = simple_linear_regression([1, 2, 3, 4, 5], [3, 5, 7, 9, 11])
    assert math.isclose(reg["slope"], 2.0, abs_tol=1e-6)
    assert math.isclose(reg["intercept"], 1.0, abs_tol=1e-6)
    assert math.isclose(reg["r_squared"], 1.0, abs_tol=1e-6)
    assert reg["p_value_method"] == "normal_approximation_no_scipy"

    cmp_res = compare_two_groups([10, 11, 12, 10.5], [20, 21, 22, 20.5], permutation_iters=200, seed=42)
    assert cmp_res["t_statistic"] < -10.0
    assert cmp_res["cohens_d"] < -5.0
    assert cmp_res["permutation_p_value"] is not None
    assert cmp_res["permutation_p_value"] <= 0.1

    chi = chi_square_contingency([[20, 10], [10, 20]])
    assert math.isclose(chi["chi_square"], 6.666667, abs_tol=1e-4)
    assert chi["df"] == 1


def test_benjamini_hochberg_fdr_exact():
    pvals = [0.001, 0.008, 0.039, 0.041, 0.50]
    qs = benjamini_hochberg_fdr(pvals)
    # m=5: q_5=0.50, q_4=min(0.50, 0.041*5/4)=0.05125, q_3=min(0.05125, 0.039*5/3)=0.05125, q_2=0.02, q_1=0.005
    assert math.isclose(qs[0], 0.005, abs_tol=1e-6)
    assert math.isclose(qs[1], 0.02, abs_tol=1e-6)
    assert math.isclose(qs[2], 0.05125, abs_tol=1e-6)
    assert math.isclose(qs[3], 0.05125, abs_tol=1e-6)
    assert math.isclose(qs[4], 0.50, abs_tol=1e-6)


def test_omics_pca_kmeans_and_spike_in_de():
    csv_text = "\n".join([
        "gene,c1,c2,c3,t1,t2,t3",
        "SPIKE_UP,10,11,9,1000,1050,980",
        "SPIKE_DN,1000,980,1020,10,12,8",
        "FLAT_1,500,505,495,502,498,500",
        "FLAT_2,300,305,295,301,299,302",
        "FLAT_3,200,195,205,198,202,200",
        "FLAT_4,700,705,695,700,702,698",
    ])
    groups = {"c1": "ctrl", "c2": "ctrl", "c3": "ctrl", "t1": "treat", "t2": "treat", "t3": "treat"}
    res = explore_expression_matrix(csv_text, groups=groups, normalization="log2_cpm", k_clusters=2)
    assert res["evidence_type"] == "exploratory_statistics"
    assert "NOT DESeq2" in res["disclaimer"]
    assert math.isclose(res["pca"]["total_explained_ratio_sum"], 1.0, abs_tol=1e-4)
    # Deterministic k-means separates ctrl vs treat cleanly
    c_labels = {x["sample"]: x["cluster"] for x in res["clustering"]["sample_clusters"]}
    assert len({c_labels["c1"], c_labels["c2"], c_labels["c3"]}) == 1
    assert len({c_labels["t1"], c_labels["t2"], c_labels["t3"]}) == 1
    assert c_labels["c1"] != c_labels["t1"]
    # Spike-in genes recovered in top 2 DE hits
    top2 = {r["feature"] for r in res["differential_expression"]["results"][:2]}
    assert top2 == {"SPIKE_UP", "SPIKE_DN"}


def test_omics_bounded_matrix_guard():
    # Exceed 2000 features -> ValueError
    rows = ["gene,s1,s2"] + [f"G{i},1,2" for i in range(2005)]
    with pytest.raises(ValueError):
        explore_expression_matrix("\n".join(rows))


def test_v130_api_endpoints_and_r_templates():
    r_cap = client.get("/api/v1/system/capabilities")
    assert r_cap.status_code == 200
    caps = r_cap.json()
    assert caps["python_packages"]["numpy"] is True
    assert caps["python_packages"]["pandas"] is True
    assert "omics_deseq2_pca" in caps["r_bridge"]["templates"]
    assert "descriptive_stats" in caps["r_bridge"]["templates"]

    r_tpl = generate_r_script("omics_deseq2_pca")
    assert "DESeq2" in r_tpl["script"]

    r_desc = client.post("/api/v1/stats/describe", json={"values": [1, 2, 3, 4, 5]})
    assert r_desc.status_code == 200
    assert math.isclose(r_desc.json()["mean"], 3.0, abs_tol=1e-6)

    r_cmp = client.post("/api/v1/stats/compare", json={"group_a": [1, 2, 3], "group_b": [10, 11, 12]})
    assert r_cmp.status_code == 200
    assert r_cmp.json()["mean_difference"] == -9.0

    r_reg = client.post("/api/v1/stats/regression", json={"x": [1, 2, 3, 4], "y": [2, 4, 6, 8]})
    assert r_reg.status_code == 200
    assert math.isclose(r_reg.json()["r_squared"], 1.0, abs_tol=1e-6)

    r_om = client.post(
        "/api/v1/omics/explore",
        json={
            "csv_text": "gene,a1,a2,b1,b2\nG1,10,12,100,110\nG2,50,52,51,49\nG3,200,190,20,18",
            "groups": {"a1": "A", "a2": "A", "b1": "B", "b2": "B"},
        },
    )
    assert r_om.status_code == 200
    assert r_om.json()["differential_expression"]["performed"] is True
