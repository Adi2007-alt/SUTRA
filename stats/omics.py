"""Pure-Python + NumPy/Pandas exploratory expression-matrix & omics engine.

Provides CPM/log2(x+1) normalization, exact SVD-based PCA, deterministic k-means
clustering, lightweight hierarchical average-linkage clustering JSON, exploratory
two-group differential expression with EXACT Benjamini-Hochberg FDR (q-values),
volcano-plot points, and top-N heatmap matrix.

Explicitly tagged ``exploratory_statistics`` — NOT DESeq2/edgeR/limma.
"""

from __future__ import annotations

import io
import math
from typing import Any, Optional

import numpy as np
import pandas as pd

MAX_MATRIX_FEATURES = 2_000
MAX_MATRIX_SAMPLES = 200
MAX_CSV_CHARS = 2 * 1024 * 1024

EXPLORATORY_DISCLAIMER = (
    "exploratory_statistics — NOT DESeq2/edgeR/limma; consult validated "
    "Bioconductor workflows for publication RNA-seq. P-values use normal "
    "approximation (scipy absent) with exact Benjamini-Hochberg FDR."
)


def benjamini_hochberg_fdr(p_values: list[float]) -> list[float]:
    """Exact Benjamini-Hochberg step-up FDR adjustment (q-values in [0, 1])."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda kv: kv[1])
    q_sorted = [0.0] * m
    running_min = 1.0
    for rank_rev in range(m - 1, -1, -1):
        rank = rank_rev + 1
        p = max(0.0, min(1.0, float(indexed[rank_rev][1])))
        q_raw = (p * m) / rank
        running_min = min(running_min, q_raw)
        q_sorted[rank_rev] = min(1.0, running_min)
    q_out = [0.0] * m
    for pos, (orig_idx, _) in enumerate(indexed):
        q_out[orig_idx] = round(q_sorted[pos], 8)
    return q_out


def _normal_two_sided_p(z: float) -> float:
    return float(max(0.0, min(1.0, math.erfc(abs(z) / math.sqrt(2.0)))))


def _parse_expression_matrix(csv_text: str, delimiter: Optional[str] = None) -> pd.DataFrame:
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("Expression matrix text cannot be empty.")
    if len(csv_text) > MAX_CSV_CHARS:
        raise ValueError(f"Expression matrix exceeds maximum size ({MAX_CSV_CHARS // 1024} KB).")
    if "\x00" in csv_text:
        raise ValueError("Expression matrix contains null bytes.")

    first_line = csv_text.strip().splitlines()[0]
    sep = delimiter
    if not sep:
        sep = "\t" if first_line.count("\t") > first_line.count(",") else ","
    df = pd.read_csv(io.StringIO(csv_text.strip()), sep=sep, index_col=0)
    if df.shape[0] < 2 or df.shape[1] < 2:
        raise ValueError("Matrix must have at least 2 features (rows) and 2 samples (columns).")
    if df.shape[0] > MAX_MATRIX_FEATURES:
        raise ValueError(f"Matrix exceeds feature cap ({MAX_MATRIX_FEATURES} rows).")
    if df.shape[1] > MAX_MATRIX_SAMPLES:
        raise ValueError(f"Matrix exceeds sample cap ({MAX_MATRIX_SAMPLES} columns).")
    df = df.apply(pd.to_numeric, errors="coerce")
    df.index = df.index.astype(str)
    df.columns = df.columns.astype(str)
    return df


def _normalize(df: pd.DataFrame, method: str) -> pd.DataFrame:
    m = (method or "log2_cpm").strip().lower()
    filled = df.fillna(0.0).clip(lower=0.0)
    if m == "none":
        return filled
    if m == "log2":
        return np.log2(filled + 1.0)
    if m == "cpm":
        col_sums = filled.sum(axis=0).replace(0.0, 1.0)
        return (filled.div(col_sums, axis=1)) * 1_000_000.0
    if m == "log2_cpm":
        col_sums = filled.sum(axis=0).replace(0.0, 1.0)
        cpm = (filled.div(col_sums, axis=1)) * 1_000_000.0
        return np.log2(cpm + 1.0)
    raise ValueError("normalization must be 'log2_cpm', 'log2', 'cpm', or 'none'.")


def _deterministic_kmeans(X: np.ndarray, k: int, max_iter: int = 50) -> list[int]:
    """Deterministic k-means using farthest-point style initial seeds."""
    n = X.shape[0]
    k_eff = max(1, min(k, n))
    if k_eff == 1:
        return [0] * n
    # Deterministic initialization: index 0, then iteratively pick farthest sample
    centers_idx = [0]
    while len(centers_idx) < k_eff:
        dists = np.min(
            np.stack([np.sum((X - X[ci]) ** 2, axis=1) for ci in centers_idx], axis=1),
            axis=1,
        )
        next_idx = int(np.argmax(dists))
        if next_idx in centers_idx:
            for j in range(n):
                if j not in centers_idx:
                    next_idx = j
                    break
        centers_idx.append(next_idx)

    centers = X[centers_idx].copy()
    labels = np.zeros(n, dtype=int)
    for _ in range(max_iter):
        d2 = np.sum((X[:, None, :] - centers[None, :, :]) ** 2, axis=2)
        new_labels = np.argmin(d2, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for c in range(k_eff):
            members = X[labels == c]
            if members.shape[0] > 0:
                centers[c] = np.mean(members, axis=0)
    return [int(v) for v in labels.tolist()]


def _average_linkage_tree(sample_names: list[str], X: np.ndarray) -> dict[str, Any]:
    """Lightweight average-linkage hierarchical clustering tree over samples."""
    n = len(sample_names)
    if n == 0:
        return {}
    if n == 1:
        return {"name": sample_names[0], "height": 0.0}
    # Build pairwise Euclidean distance matrix
    diff = X[:, None, :] - X[None, :, :]
    dmat = np.sqrt(np.sum(diff * diff, axis=2))
    clusters: list[dict[str, Any]] = [
        {"indices": [i], "node": {"name": sample_names[i], "height": 0.0}} for i in range(n)
    ]
    while len(clusters) > 1:
        best_i, best_j, best_d = 0, 1, float("inf")
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                sub = dmat[np.ix_(clusters[i]["indices"], clusters[j]["indices"])]
                avg_d = float(np.mean(sub))
                if avg_d < best_d:
                    best_d = avg_d
                    best_i, best_j = i, j
        c1, c2 = clusters[best_i], clusters[best_j]
        merged = {
            "indices": c1["indices"] + c2["indices"],
            "node": {
                "name": f"cluster_{len(clusters)}",
                "height": round(best_d, 4),
                "children": [c1["node"], c2["node"]],
            },
        }
        clusters.pop(best_j)
        clusters[best_i] = merged
    return clusters[0]["node"]


def explore_expression_matrix(
    csv_text: str,
    *,
    groups: Optional[dict[str, str]] = None,
    group_a: Optional[str] = None,
    group_b: Optional[str] = None,
    normalization: str = "log2_cpm",
    k_clusters: int = 2,
    top_heatmap_n: int = 25,
    delimiter: Optional[str] = None,
) -> dict[str, Any]:
    """Run normalization, SVD PCA, k-means + average-linkage clustering, and exploratory DE."""
    raw_df = _parse_expression_matrix(csv_text, delimiter=delimiter)
    missing_count = int(raw_df.isna().sum().sum())
    norm_df = _normalize(raw_df, normalization)

    sample_names = list(norm_df.columns)
    feature_names = list(norm_df.index)
    # Samples x Features matrix for PCA
    X_samples = norm_df.to_numpy(dtype=np.float64).T
    col_means = np.mean(X_samples, axis=0, keepdims=True)
    X_centered = X_samples - col_means

    # Exact SVD PCA
    U, S, Vt = np.linalg.svd(X_centered, full_matrices=False)
    denom = float(np.sum(S ** 2))
    explained_var = ((S ** 2) / denom).tolist() if denom > 0 else [0.0] * len(S)
    scores = U * S
    n_pcs = min(3, scores.shape[1])

    pca_scores = []
    for idx, sname in enumerate(sample_names):
        row_obj: dict[str, Any] = {
            "sample": sname,
            "group": (groups or {}).get(sname, "unassigned"),
        }
        for pc_i in range(n_pcs):
            row_obj[f"pc{pc_i + 1}"] = round(float(scores[idx, pc_i]), 5)
        pca_scores.append(row_obj)

    top_loadings: list[dict[str, Any]] = []
    if Vt.shape[0] >= 1:
        abs_l1 = np.abs(Vt[0])
        top_idx = np.argsort(-abs_l1)[: min(15, len(feature_names))]
        for fi in top_idx.tolist():
            entry: dict[str, Any] = {
                "feature": feature_names[fi],
                "pc1": round(float(Vt[0, fi]), 5),
            }
            if Vt.shape[0] >= 2:
                entry["pc2"] = round(float(Vt[1, fi]), 5)
            top_loadings.append(entry)

    # Clustering on centered sample matrix (deterministic k-means + average-linkage tree)
    k_eff = max(1, min(int(k_clusters), len(sample_names)))
    cluster_labels = _deterministic_kmeans(X_centered, k=k_eff)
    sample_clusters = [
        {"sample": sname, "cluster": cluster_labels[i]} for i, sname in enumerate(sample_names)
    ]
    dendrogram = _average_linkage_tree(sample_names, X_centered)

    # Exploratory differential expression if two groups provided (or auto-inferred if exactly 2 groups)
    eff_groups = dict(groups or {})
    unique_groups = sorted({v for v in eff_groups.values() if v})
    ga_label, gb_label = group_a, group_b
    if (not ga_label or not gb_label) and len(unique_groups) == 2:
        ga_label, gb_label = unique_groups[0], unique_groups[1]

    de_results: list[dict[str, Any]] = []
    volcano_points: list[dict[str, Any]] = []
    if ga_label and gb_label and ga_label != gb_label:
        idx_a = [i for i, s in enumerate(sample_names) if eff_groups.get(s) == ga_label]
        idx_b = [i for i, s in enumerate(sample_names) if eff_groups.get(s) == gb_label]
        if len(idx_a) >= 2 and len(idx_b) >= 2:
            mat = norm_df.to_numpy(dtype=np.float64)
            p_vals: list[float] = []
            temp_rows: list[dict[str, Any]] = []
            for fi, fname in enumerate(feature_names):
                va = mat[fi, idx_a]
                vb = mat[fi, idx_b]
                ma, mb = float(np.mean(va)), float(np.mean(vb))
                sa2, sb2 = float(np.var(va, ddof=1)), float(np.var(vb, ddof=1))
                # If already log-scaled, difference approximates log2FC
                if normalization in ("log2_cpm", "log2"):
                    log2fc = mb - ma
                else:
                    log2fc = math.log2((mb + 1.0) / (ma + 1.0))
                se2 = sa2 / len(idx_a) + sb2 / len(idx_b)
                if se2 > 0:
                    t_stat = (mb - ma) / math.sqrt(se2)
                else:
                    t_stat = 0.0 if ma == mb else math.copysign(1e3, mb - ma)
                p = _normal_two_sided_p(t_stat)
                p_vals.append(p)
                temp_rows.append({
                    "feature": fname,
                    "mean_a": round(ma, 4),
                    "mean_b": round(mb, 4),
                    "log2_fold_change": round(log2fc, 4),
                    "t_statistic": round(t_stat, 4),
                    "p_value_approx": round(p, 8),
                })
            q_vals = benjamini_hochberg_fdr(p_vals)
            for row, q in zip(temp_rows, q_vals):
                row["fdr_q_value"] = q
                row["neg_log10_fdr"] = round(-math.log10(max(q, 1e-12)), 4)
                de_results.append(row)
            de_results.sort(key=lambda r: (r["fdr_q_value"], -abs(r["log2_fold_change"])))
            volcano_points = de_results[: min(500, len(de_results))]

    # Top-N heatmap features (ranked by DE if available, else variance)
    top_n = max(2, min(60, int(top_heatmap_n), len(feature_names)))
    if de_results:
        chosen_features = [r["feature"] for r in de_results[:top_n]]
    else:
        variances = norm_df.var(axis=1)
        chosen_features = list(variances.sort_values(ascending=False).index[:top_n])
    hm_df = norm_df.loc[chosen_features]
    # Z-score per row for visual contrast
    row_means = hm_df.mean(axis=1)
    row_stds = hm_df.std(axis=1).replace(0.0, 1.0)
    z_df = hm_df.sub(row_means, axis=0).div(row_stds, axis=0).fillna(0.0)
    heatmap = {
        "features": chosen_features,
        "samples": sample_names,
        "values": [[round(float(v), 3) for v in row] for row in z_df.to_numpy(dtype=np.float64)],
        "scale": "row_zscore",
    }

    return {
        "schema_version": "1.0",
        "evidence_type": "exploratory_statistics",
        "disclaimer": EXPLORATORY_DISCLAIMER,
        "normalization": normalization,
        "n_features": len(feature_names),
        "n_samples": len(sample_names),
        "missing_values_imputed_zero": missing_count,
        "pca": {
            "scores": pca_scores,
            "explained_variance_ratio": [round(float(v), 6) for v in explained_var[: min(6, len(explained_var))]],
            "total_explained_ratio_sum": round(float(sum(explained_var)), 6),
            "top_loadings": top_loadings,
        },
        "clustering": {
            "k": k_eff,
            "sample_clusters": sample_clusters,
            "dendrogram": dendrogram,
        },
        "differential_expression": {
            "performed": bool(de_results),
            "group_a": ga_label,
            "group_b": gb_label,
            "method": "welch_t_normal_approx_bh_fdr",
            "significant_fdr_0_05": sum(1 for r in de_results if r["fdr_q_value"] < 0.05),
            "results": de_results[:200],
            "volcano_points": volcano_points,
        },
        "heatmap": heatmap,
    }
