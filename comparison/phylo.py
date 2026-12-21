"""Lightweight distance-based phylogenetic tree builder (UPGMA & Neighbor-Joining).

Pure Python, zero web-framework imports.
Honestly tagged ``lightweight_distance_tree`` — NOT a replacement for
RAxML, IQ-TREE, MrBayes, or BEAST.
"""

from __future__ import annotations

import math
from typing import Any

from comparison.msa import compute_star_msa


def _clean_newick_label(label: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("_", "-", ".") else "_" for ch in (label or "seq"))[:40]


def _p_distance(seq_a: str, seq_b: str) -> tuple[float, int]:
    """Compute pairwise p-distance over non-double-gap aligned columns."""
    mismatches = 0
    compared = 0
    for a, b in zip(seq_a, seq_b):
        if a == "-" and b == "-":
            continue
        compared += 1
        if a != b:
            mismatches += 1
    if compared == 0:
        return 0.0, 0
    return mismatches / compared, compared


def _jukes_cantor(p: float) -> tuple[float, bool]:
    """Apply Jukes-Cantor correction with saturation guard when p >= 0.75."""
    if p >= 0.75:
        return 3.0, True  # Saturated; capped honestly with warning flag
    val = -0.75 * math.log(max(1e-12, 1.0 - (4.0 / 3.0) * p))
    return max(0.0, val), False


def _to_newick(node: dict[str, Any]) -> str:
    if not node.get("children"):
        return f"{_clean_newick_label(node['name'])}:{node.get('branch_length', 0.0):.5f}"
    inner = ",".join(_to_newick(c) for c in node["children"])
    bl = node.get("branch_length")
    if bl is None:
        return f"({inner});"
    return f"({inner}):{bl:.5f}"


def _build_upgma(labels: list[str], dist: list[list[float]]) -> dict[str, Any]:
    clusters: list[dict[str, Any]] = [
        {"name": lbl, "height": 0.0, "size": 1, "children": [], "branch_length": 0.0}
        for lbl in labels
    ]
    d: dict[tuple[int, int], float] = {}
    active = list(range(len(labels)))
    nodes: dict[int, dict[str, Any]] = {i: clusters[i] for i in active}
    next_id = len(labels)

    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            d[(i, j)] = dist[i][j]

    def get_d(a: int, b: int) -> float:
        return d[(min(a, b), max(a, b))]

    while len(active) > 1:
        best_pair = (active[0], active[1])
        best_val = get_d(active[0], active[1])
        for idx_i in range(len(active)):
            for idx_j in range(idx_i + 1, len(active)):
                a, b = active[idx_i], active[idx_j]
                val = get_d(a, b)
                if val < best_val:
                    best_val = val
                    best_pair = (a, b)
        a, b = best_pair
        na, nb = nodes[a], nodes[b]
        new_h = best_val / 2.0
        na["branch_length"] = round(max(0.0, new_h - na["height"]), 5)
        nb["branch_length"] = round(max(0.0, new_h - nb["height"]), 5)
        parent = {
            "name": f"N{next_id}",
            "height": new_h,
            "size": na["size"] + nb["size"],
            "children": [na, nb],
            "branch_length": None,
        }
        nodes[next_id] = parent
        new_active = [x for x in active if x not in (a, b)]
        for x in new_active:
            wx = (get_d(a, x) * na["size"] + get_d(b, x) * nb["size"]) / (na["size"] + nb["size"])
            d[(min(x, next_id), max(x, next_id))] = wx
        new_active.append(next_id)
        active = new_active
        next_id += 1

    root = nodes[active[0]]
    root["branch_length"] = None
    return root


def _build_nj(labels: list[str], dist: list[list[float]]) -> dict[str, Any]:
    active = list(range(len(labels)))
    nodes: dict[int, dict[str, Any]] = {
        i: {"name": labels[i], "children": [], "branch_length": 0.0}
        for i in active
    }
    d: dict[tuple[int, int], float] = {}
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            d[(i, j)] = dist[i][j]
    next_id = len(labels)

    def get_d(a: int, b: int) -> float:
        return 0.0 if a == b else d[(min(a, b), max(a, b))]

    while len(active) > 2:
        n = len(active)
        r = {u: sum(get_d(u, v) for v in active if v != u) for u in active}
        best_pair = (active[0], active[1])
        best_q = float("inf")
        for i_idx in range(n):
            for j_idx in range(i_idx + 1, n):
                u, v = active[i_idx], active[j_idx]
                q = (n - 2) * get_d(u, v) - r[u] - r[v]
                if q < best_q:
                    best_q = q
                    best_pair = (u, v)
        u, v = best_pair
        duv = get_d(u, v)
        bl_u = 0.5 * duv + (r[u] - r[v]) / (2 * (n - 2))
        bl_v = duv - bl_u
        nodes[u]["branch_length"] = round(max(0.0, bl_u), 5)
        nodes[v]["branch_length"] = round(max(0.0, bl_v), 5)
        parent = {
            "name": f"N{next_id}",
            "children": [nodes[u], nodes[v]],
            "branch_length": None,
        }
        nodes[next_id] = parent
        new_active = [x for x in active if x not in (u, v)]
        for x in new_active:
            d[(min(x, next_id), max(x, next_id))] = max(0.0, 0.5 * (get_d(u, x) + get_d(v, x) - duv))
        new_active.append(next_id)
        active = new_active
        next_id += 1

    u, v = active[0], active[1]
    duv = get_d(u, v)
    nodes[u]["branch_length"] = round(max(0.0, duv / 2.0), 5)
    nodes[v]["branch_length"] = round(max(0.0, duv / 2.0), 5)
    return {
        "name": f"ROOT",
        "children": [nodes[u], nodes[v]],
        "branch_length": None,
    }


def build_phylogenetic_tree(
    sequences: list[dict[str, str]],
    *,
    method: str = "upgma",
    distance_model: str = "p_distance",
) -> dict[str, Any]:
    """Build a lightweight UPGMA or Neighbor-Joining tree from 2–20 sequences."""
    if not isinstance(sequences, list) or len(sequences) < 2:
        raise ValueError("Provide at least 2 sequences to construct a phylogenetic tree.")
    if len(sequences) > 20:
        raise ValueError("Lightweight phylogeny supports up to 20 sequences per run.")

    m = (method or "upgma").strip().lower()
    if m not in ("upgma", "nj"):
        raise ValueError("method must be 'upgma' or 'nj'.")
    if m == "nj" and len(sequences) < 3:
        m = "upgma"
        nj_fallback = True
    else:
        nj_fallback = False

    dm = (distance_model or "p_distance").strip().lower()
    if dm not in ("p_distance", "jukes_cantor"):
        raise ValueError("distance_model must be 'p_distance' or 'jukes_cantor'.")

    # Align via lightweight star MSA so unequal lengths compare consistently
    msa = compute_star_msa(sequences)
    aligned = msa["aligned_sequences"]
    labels = [a["id"] for a in aligned]
    seqs = [a["aligned"] for a in aligned]
    n = len(labels)

    matrix = [[0.0] * n for _ in range(n)]
    saturated_pairs: list[str] = []

    for i in range(n):
        for j in range(i + 1, n):
            p, _ = _p_distance(seqs[i], seqs[j])
            if dm == "jukes_cantor":
                dist_val, sat = _jukes_cantor(p)
                if sat:
                    saturated_pairs.append(f"{labels[i]} vs {labels[j]} (p={p:.3f})")
            else:
                dist_val = p
            matrix[i][j] = round(dist_val, 5)
            matrix[j][i] = round(dist_val, 5)

    tree = _build_upgma(labels, matrix) if m == "upgma" else _build_nj(labels, matrix)
    newick = _to_newick(tree)

    warnings: list[str] = []
    if nj_fallback:
        warnings.append("Neighbor-Joining requires >=3 sequences; fell back to UPGMA for 2 sequences.")
    if saturated_pairs:
        warnings.append(
            f"Jukes-Cantor saturation guard triggered (p >= 0.75) for: {', '.join(saturated_pairs[:5])}. "
            "Values capped at 3.0; sequences may be too divergent for JC correction."
        )

    return {
        "provenance_tag": "lightweight_distance_tree",
        "method": m,
        "distance_model": dm,
        "sequence_count": n,
        "labels": labels,
        "distance_matrix": matrix,
        "newick": newick,
        "tree": tree,
        "warnings": warnings,
        "disclaimer": (
            "Lightweight distance-based tree (UPGMA/NJ over star alignment). Not a maximum-likelihood "
            "or Bayesian phylogeny (RAxML/IQ-TREE/BEAST) and does not compute bootstrap support."
        ),
    }
