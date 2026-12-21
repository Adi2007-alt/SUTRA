"""Pure-Python bounded pairwise dot-plot matrix generator for DNA or protein.

Supports sliding-window match stringency on the forward strand and optional
reverse-complement strand (for DNA), emitting compact coordinate pairs and
explicit downsampling notices when inputs exceed ``max_dim``.
"""

from __future__ import annotations

import math
import re
from typing import Any

from dna.reverse_complement import reverse_complement

MAX_SEQUENCE_INPUT = 25_000
DEFAULT_MAX_DIM = 400
MAX_DOTS = 6_000


def _clean_seq(seq: str, seq_type: str) -> str:
    if not isinstance(seq, str):
        raise ValueError("Sequence must be a string.")
    lines = [ln.strip() for ln in seq.splitlines() if ln.strip() and not ln.strip().startswith(">")]
    cleaned = re.sub(r"\s+", "", "".join(lines)).upper()
    if not cleaned:
        raise ValueError("Sequence cannot be empty.")
    if len(cleaned) > MAX_SEQUENCE_INPUT:
        raise ValueError(f"Sequence exceeds maximum dot-plot input length ({MAX_SEQUENCE_INPUT:,}).")
    if seq_type == "dna":
        cleaned = cleaned.replace("U", "T")
    return cleaned


def _downsample(seq: str, max_dim: int) -> tuple[str, int]:
    if len(seq) <= max_dim:
        return seq, 1
    stride = int(math.ceil(len(seq) / max_dim))
    return seq[::stride], stride


def compute_dotplot(
    seq_a: str,
    seq_b: str,
    *,
    seq_type: str = "dna",
    window_size: int = 5,
    stringency: int = 4,
    include_reverse_complement: bool = True,
    max_dim: int = DEFAULT_MAX_DIM,
    max_dots: int = MAX_DOTS,
) -> dict[str, Any]:
    """Compute forward (and optional DNA revcomp) windowed dot-plot match points."""
    norm_type = (seq_type or "dna").strip().lower()
    if norm_type not in ("dna", "protein", "rna"):
        raise ValueError("seq_type must be 'dna', 'rna', or 'protein'.")
    a_raw = _clean_seq(seq_a, "dna" if norm_type == "dna" else norm_type)
    b_raw = _clean_seq(seq_b, "dna" if norm_type == "dna" else norm_type)

    eff_max_dim = max(40, min(800, int(max_dim)))
    a_seq, stride_a = _downsample(a_raw, eff_max_dim)
    b_seq, stride_b = _downsample(b_raw, eff_max_dim)
    downsampled = stride_a > 1 or stride_b > 1

    win = max(1, min(50, int(window_size)))
    if win > len(a_seq) or win > len(b_seq):
        win = max(1, min(len(a_seq), len(b_seq)))
    thresh = max(1, min(win, int(stringency)))
    cap = max(100, min(20_000, int(max_dots)))

    # Index k-mers when exact match (thresh == win) for O(n+m) fast path
    def _find_matches(s1: str, s2: str, is_rev: bool) -> tuple[list[list[int]], bool]:
        pts: list[list[int]] = []
        trunc = False
        n1, n2 = len(s1), len(s2)
        if thresh == win:
            idx_map: dict[str, list[int]] = {}
            for j in range(0, n2 - win + 1):
                sub = s2[j : j + win]
                idx_map.setdefault(sub, []).append(j)
            for i in range(0, n1 - win + 1):
                sub = s1[i : i + win]
                hits = idx_map.get(sub)
                if not hits:
                    continue
                for j in hits:
                    if len(pts) >= cap:
                        trunc = True
                        return pts, trunc
                    x1 = i * stride_a + 1
                    y1 = (n2 - 1 - j) * stride_b + 1 if is_rev else j * stride_b + 1
                    pts.append([x1, y1])
        else:
            # Seed-less sliding window comparison bounded by max_dim
            for i in range(0, n1 - win + 1):
                sub1 = s1[i : i + win]
                for j in range(0, n2 - win + 1):
                    sub2 = s2[j : j + win]
                    matches = sum(1 for c1, c2 in zip(sub1, sub2) if c1 == c2)
                    if matches >= thresh:
                        if len(pts) >= cap:
                            trunc = True
                            return pts, trunc
                        x1 = i * stride_a + 1
                        y1 = (n2 - 1 - j) * stride_b + 1 if is_rev else j * stride_b + 1
                        pts.append([x1, y1])
        return pts, trunc

    fwd_pts, fwd_trunc = _find_matches(a_seq, b_seq, is_rev=False)
    rev_pts: list[list[int]] = []
    rev_trunc = False
    rev_allowed = norm_type == "dna" and bool(include_reverse_complement)
    if rev_allowed:
        b_rc = reverse_complement(re.sub(r"[^ACGT]", "N", b_seq))
        rev_pts, rev_trunc = _find_matches(a_seq, b_rc, is_rev=True)

    return {
        "schema_version": "1.0",
        "evidence_type": "computed",
        "seq_type": norm_type,
        "length_a": len(a_raw),
        "length_b": len(b_raw),
        "window_size": win,
        "stringency": thresh,
        "include_reverse_complement": rev_allowed,
        "downsampled": downsampled,
        "stride_a": stride_a,
        "stride_b": stride_b,
        "downsample_note": (
            f"Sequences exceeded {eff_max_dim} residues; downsampled by stride (A={stride_a}, B={stride_b}) to stay bounded."
            if downsampled
            else None
        ),
        "forward_points": fwd_pts,
        "reverse_points": rev_pts,
        "forward_count": len(fwd_pts),
        "reverse_count": len(rev_pts),
        "truncated": fwd_trunc or rev_trunc,
    }
