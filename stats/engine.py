"""Pure-Python + NumPy/Pandas statistical engine for SŪTRA.

Computes descriptive stats, Pearson/Spearman correlation matrices, OLS simple
linear regression, Welch's two-sample t-test + deterministic permutation test +
Cohen's d, and chi-square contingency test.

When ``scipy`` is not installed, two-sided p-values use documented normal /
Wilson-Hilferty chi-square approximations via ``math.erfc``. Never claims exact
SciPy/R p-values when approximated.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np
import pandas as pd

MAX_VECTOR_LEN = 100_000
MAX_COLUMNS = 50
EVIDENCE_TYPE = "exploratory_statistics"


def _normal_two_sided_p(z: float) -> float:
    return float(max(0.0, min(1.0, math.erfc(abs(z) / math.sqrt(2.0)))))


def _chi2_upper_tail_approx(chi2: float, df: int) -> float:
    """Approximate P(X >= chi2) for chi-square(df) via Wilson-Hilferty cube-root transform."""
    if df <= 0:
        return 1.0
    if chi2 <= 0.0:
        return 1.0
    if df == 1:
        return _normal_two_sided_p(math.sqrt(chi2))
    # Wilson-Hilferty transform -> approximately standard normal
    z = ((chi2 / df) ** (1.0 / 3.0) - (1.0 - 2.0 / (9.0 * df))) / math.sqrt(2.0 / (9.0 * df))
    return float(max(0.0, min(1.0, 0.5 * math.erfc(z / math.sqrt(2.0)))))


def _clean_float_array(values: list[Any], name: str = "values") -> tuple[np.ndarray, int]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{name} must be a list of numbers.")
    if len(values) > MAX_VECTOR_LEN:
        raise ValueError(f"{name} exceeds maximum length ({MAX_VECTOR_LEN:,}).")
    clean: list[float] = []
    dropped = 0
    for v in values:
        if v is None or v == "":
            dropped += 1
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Non-numeric value '{v}' in {name}.") from exc
        if not math.isfinite(fv):
            dropped += 1
            continue
        clean.append(fv)
    if not clean:
        raise ValueError(f"{name} has no valid finite numeric values.")
    return np.asarray(clean, dtype=np.float64), dropped


def describe_values(values: list[Any], label: str = "series") -> dict[str, Any]:
    """Compute descriptive statistics for a numeric vector."""
    arr, dropped = _clean_float_array(values, name=label)
    n = int(arr.size)
    mean = float(np.mean(arr))
    median = float(np.median(arr))
    std = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    q1, q3 = (float(np.percentile(arr, 25)), float(np.percentile(arr, 75)))
    iqr = q3 - q1
    if n >= 3 and std > 0.0:
        m3 = float(np.mean((arr - mean) ** 3))
        pop_std = float(np.std(arr, ddof=0))
        skew = (m3 / (pop_std ** 3)) if pop_std > 0 else 0.0
    else:
        skew = 0.0

    return {
        "schema_version": "1.0",
        "evidence_type": EVIDENCE_TYPE,
        "label": label,
        "n": n,
        "missing_dropped": dropped,
        "mean": round(mean, 6),
        "median": round(median, 6),
        "std": round(std, 6),
        "q1": round(q1, 6),
        "q3": round(q3, 6),
        "iqr": round(iqr, 6),
        "min": round(float(np.min(arr)), 6),
        "max": round(float(np.max(arr)), 6),
        "skewness": round(skew, 6),
    }


def correlation_matrix(columns: dict[str, list[Any]], method: str = "pearson") -> dict[str, Any]:
    """Compute Pearson or Spearman correlation matrix using pandas."""
    if not isinstance(columns, dict) or len(columns) < 2:
        raise ValueError("Provide at least 2 numeric columns.")
    if len(columns) > MAX_COLUMNS:
        raise ValueError(f"Maximum {MAX_COLUMNS} columns supported.")
    m = (method or "pearson").strip().lower()
    if m not in ("pearson", "spearman"):
        raise ValueError("method must be 'pearson' or 'spearman'.")
    df = pd.DataFrame(columns).apply(pd.to_numeric, errors="coerce")
    if df.dropna().shape[0] < 2:
        raise ValueError("Need at least 2 complete rows to compute correlation.")
    corr = df.corr(method=m).fillna(0.0)
    names = list(corr.columns)
    matrix = [[round(float(corr.iloc[i, j]), 6) for j in range(len(names))] for i in range(len(names))]
    return {
        "schema_version": "1.0",
        "evidence_type": EVIDENCE_TYPE,
        "method": m,
        "columns": names,
        "matrix": matrix,
        "n_rows": int(df.shape[0]),
        "n_complete_rows": int(df.dropna().shape[0]),
    }


def simple_linear_regression(x: list[Any], y: list[Any]) -> dict[str, Any]:
    """Ordinary least squares simple linear regression y = slope * x + intercept."""
    if len(x) != len(y):
        raise ValueError("x and y must have the same length.")
    pairs: list[tuple[float, float]] = []
    for xi, yi in zip(x, y):
        if xi is None or yi is None:
            continue
        fx, fy = float(xi), float(yi)
        if math.isfinite(fx) and math.isfinite(fy):
            pairs.append((fx, fy))
    if len(pairs) < 3:
        raise ValueError("Need at least 3 finite (x, y) pairs for OLS regression.")
    if len(pairs) > MAX_VECTOR_LEN:
        raise ValueError(f"Input exceeds maximum length ({MAX_VECTOR_LEN:,}).")

    xv = np.asarray([p[0] for p in pairs], dtype=np.float64)
    yv = np.asarray([p[1] for p in pairs], dtype=np.float64)
    n = int(xv.size)
    x_mean = float(np.mean(xv))
    y_mean = float(np.mean(yv))
    sxx = float(np.sum((xv - x_mean) ** 2))
    if sxx == 0.0:
        raise ValueError("All x values are identical; slope is undefined.")
    sxy = float(np.sum((xv - x_mean) * (yv - y_mean)))
    slope = sxy / sxx
    intercept = y_mean - slope * x_mean
    y_hat = slope * xv + intercept
    residuals = yv - y_hat
    ss_res = float(np.sum(residuals ** 2))
    ss_tot = float(np.sum((yv - y_mean) ** 2))
    r_squared = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 1.0
    r_squared = max(0.0, min(1.0, r_squared))
    df = n - 2
    s2 = ss_res / df if df > 0 else 0.0
    se_slope = math.sqrt(s2 / sxx) if s2 >= 0 else 0.0
    t_stat = (slope / se_slope) if se_slope > 0 else (math.copysign(1e6, slope) if slope != 0 else 0.0)
    # Normal approximation noted honestly (scipy absent)
    p_approx = _normal_two_sided_p(t_stat)

    return {
        "schema_version": "1.0",
        "evidence_type": EVIDENCE_TYPE,
        "n": n,
        "slope": round(slope, 6),
        "intercept": round(intercept, 6),
        "r_squared": round(r_squared, 6),
        "pearson_r": round(math.copysign(math.sqrt(r_squared), slope), 6),
        "se_slope": round(se_slope, 6),
        "t_statistic": round(t_stat, 6),
        "df": df,
        "p_value_approx": round(p_approx, 8),
        "p_value_method": "normal_approximation_no_scipy",
        "residuals": [round(float(r), 6) for r in residuals[:500]],
        "residuals_truncated": n > 500,
        "points": [[round(float(xi), 6), round(float(yi), 6)] for xi, yi in zip(xv[:500], yv[:500])],
        "note": "Approximate two-sided p-value uses standard normal tail (scipy not installed). Consult R/SciPy for exact small-sample t-distribution p-values.",
    }


def compare_two_groups(
    group_a: list[Any],
    group_b: list[Any],
    *,
    label_a: str = "group_a",
    label_b: str = "group_b",
    permutation_iters: int = 0,
    seed: int = 42,
) -> dict[str, Any]:
    """Welch's two-sample t-test, Cohen's d, and optional deterministic permutation p-value."""
    a, drop_a = _clean_float_array(group_a, name=label_a)
    b, drop_b = _clean_float_array(group_b, name=label_b)
    na, nb = int(a.size), int(b.size)
    if na < 2 or nb < 2:
        raise ValueError("Each group must contain at least 2 finite observations.")

    ma, mb = float(np.mean(a)), float(np.mean(b))
    va, vb = float(np.var(a, ddof=1)), float(np.var(b, ddof=1))
    se2 = va / na + vb / nb
    if se2 > 0.0:
        t_stat = (ma - mb) / math.sqrt(se2)
        num = se2 ** 2
        den = ((va / na) ** 2) / (na - 1) + ((vb / nb) ** 2) / (nb - 1)
        df = num / den if den > 0 else float(na + nb - 2)
    else:
        t_stat = 0.0 if ma == mb else math.copysign(1e6, ma - mb)
        df = float(na + nb - 2)

    pooled_var = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
    cohens_d = (ma - mb) / math.sqrt(pooled_var) if pooled_var > 0 else 0.0
    p_approx = _normal_two_sided_p(t_stat)

    perm_p: Optional[float] = None
    iters = max(0, min(5000, int(permutation_iters)))
    if iters > 0:
        rng = np.random.default_rng(int(seed))
        combined = np.concatenate([a, b])
        obs_diff = abs(ma - mb)
        ge_count = 0
        for _ in range(iters):
            perm = rng.permutation(combined)
            if abs(float(np.mean(perm[:na])) - float(np.mean(perm[na:]))) >= obs_diff - 1e-12:
                ge_count += 1
        perm_p = round((ge_count + 1) / (iters + 1), 6)

    return {
        "schema_version": "1.0",
        "evidence_type": EVIDENCE_TYPE,
        "test": "welch_t_test",
        "group_a": {"label": label_a, "n": na, "missing_dropped": drop_a, "mean": round(ma, 6), "std": round(math.sqrt(va), 6)},
        "group_b": {"label": label_b, "n": nb, "missing_dropped": drop_b, "mean": round(mb, 6), "std": round(math.sqrt(vb), 6)},
        "mean_difference": round(ma - mb, 6),
        "t_statistic": round(t_stat, 6),
        "df": round(df, 4),
        "cohens_d": round(cohens_d, 6),
        "p_value_approx": round(p_approx, 8),
        "p_value_method": "normal_approximation_no_scipy",
        "permutation_p_value": perm_p,
        "permutation_iters": iters,
        "note": "Welch t-stat and Cohen's d are exact; asymptotic normal p-value approximates Student's t because scipy is absent. Enable permutation_iters for exact Monte Carlo resampling.",
    }


def chi_square_contingency(table: list[list[float]]) -> dict[str, Any]:
    """Pearson chi-square test of independence on a bounded contingency table."""
    if not isinstance(table, list) or len(table) < 2:
        raise ValueError("Contingency table must have at least 2 rows.")
    arr = np.asarray(table, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 2:
        raise ValueError("Contingency table must be rectangular with >= 2 columns.")
    if arr.shape[0] > 20 or arr.shape[1] > 20:
        raise ValueError("Contingency table dimensions capped at 20x20.")
    if np.any(arr < 0) or np.any(~np.isfinite(arr)):
        raise ValueError("Contingency counts must be finite and non-negative.")
    total = float(np.sum(arr))
    if total <= 0:
        raise ValueError("Contingency table total must be > 0.")

    row_sums = np.sum(arr, axis=1, keepdims=True)
    col_sums = np.sum(arr, axis=0, keepdims=True)
    expected = (row_sums @ col_sums) / total
    if np.any(expected <= 0):
        raise ValueError("Expected count is zero for at least one cell.")
    chi2 = float(np.sum(((arr - expected) ** 2) / expected))
    df = int((arr.shape[0] - 1) * (arr.shape[1] - 1))
    p_approx = _chi2_upper_tail_approx(chi2, df)
    fisher_note = (
        "Small expected count (< 5) detected; prefer Fisher's exact test in R/SciPy."
        if bool(np.any(expected < 5.0))
        else "All expected cell counts >= 5."
    )
    return {
        "schema_version": "1.0",
        "evidence_type": EVIDENCE_TYPE,
        "chi_square": round(chi2, 6),
        "df": df,
        "p_value_approx": round(p_approx, 8),
        "p_value_method": "wilson_hilferty_approximation_no_scipy",
        "expected": [[round(float(v), 4) for v in row] for row in expected],
        "fisher_note": fisher_note,
    }
