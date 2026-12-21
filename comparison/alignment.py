"""True gapped pairwise sequence alignment (Needleman-Wunsch & Smith-Waterman).

Preserves ``comparison/sequence_compare.py`` untouched for backward
compatibility with existing positional overlap comparison.

Uses ``Bio.Align.PairwiseAligner`` when Biopython is installed (verified
affine-gap dynamic programming in C), with a strict max-length guard
(default 5,000 bp) to prevent excessive memory or CPU usage. Also includes
a pure-Python Gotoh/Needleman-Wunsch/Smith-Waterman fallback if Biopython
is ever unavailable.

DOCUMENTED IDENTITY METRICS:
    - ``percent_identity_aligned`` = matches / aligned_length * 100
      Includes gap columns in the denominator; reflects overall similarity
      including indels.
    - ``percent_identity_ungapped`` = matches / (matches + mismatches) * 100
      Excludes gap columns; reflects identity across aligned residue pairs
      only.
"""

import math
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION

try:
    from Bio.Align import PairwiseAligner  # type: ignore[import-untyped]
    _HAS_BIOPYTHON = True
except ImportError:  # pragma: no cover
    PairwiseAligner = None  # type: ignore[assignment]
    _HAS_BIOPYTHON = False

MAX_ALIGNMENT_LENGTH: int = 5000
VALID_ALIGNMENT_MODES: tuple[str, ...] = ("global", "local")


def _normalize_seq(seq: str, label: str) -> str:
    if seq is None:
        raise ValueError(f"{label} cannot be None.")
    cleaned = "".join(seq.split()).upper()
    if not cleaned:
        raise ValueError(f"{label} is empty.")
    return cleaned


def _build_midline(aligned_a: str, aligned_b: str) -> str:
    chars: list[str] = []
    for a, b in zip(aligned_a, aligned_b):
        if a == "-" or b == "-":
            chars.append(" ")
        elif a == b:
            chars.append("|")
        else:
            chars.append(".")
    return "".join(chars)


def _count_gap_opens(aligned_a: str, aligned_b: str) -> int:
    opens = 0
    prev_a_gap = False
    prev_b_gap = False
    for a, b in zip(aligned_a, aligned_b):
        a_gap = a == "-"
        b_gap = b == "-"
        if a_gap and not prev_a_gap:
            opens += 1
        if b_gap and not prev_b_gap:
            opens += 1
        prev_a_gap = a_gap
        prev_b_gap = b_gap
    return opens


def _pure_python_align(
    seq_a: str,
    seq_b: str,
    mode: str,
    match_score: float,
    mismatch_score: float,
    gap_open: float,
    gap_extend: float,
) -> tuple[str, str, float, int, int, int, int]:
    """Pure-Python affine-gap Needleman-Wunsch / Smith-Waterman fallback."""
    n, m = len(seq_a), len(seq_b)
    neg_inf = float("-inf")
    M = [[0.0] * (m + 1) for _ in range(n + 1)]
    X = [[neg_inf] * (m + 1) for _ in range(n + 1)]  # gap in seq_b (advance a)
    Y = [[neg_inf] * (m + 1) for _ in range(n + 1)]  # gap in seq_a (advance b)
    tb_m = [[0] * (m + 1) for _ in range(n + 1)]  # 0=stop,1=M,2=X,3=Y
    tb_x = [[0] * (m + 1) for _ in range(n + 1)]
    tb_y = [[0] * (m + 1) for _ in range(n + 1)]

    if mode == "global":
        for i in range(1, n + 1):
            X[i][0] = gap_open + (i - 1) * gap_extend
            M[i][0] = neg_inf
            Y[i][0] = neg_inf
            tb_x[i][0] = 2 if i > 1 else 1
        for j in range(1, m + 1):
            Y[0][j] = gap_open + (j - 1) * gap_extend
            M[0][j] = neg_inf
            X[0][j] = neg_inf
            tb_y[0][j] = 3 if j > 1 else 1

    best_score = neg_inf
    best_pos = (n, m, 1)

    for i in range(1, n + 1):
        ai = seq_a[i - 1]
        for j in range(1, m + 1):
            sub = match_score if ai == seq_b[j - 1] else mismatch_score

            # Gap in B (vertical move from i-1, j)
            x_from_m = M[i - 1][j] + gap_open
            x_from_x = X[i - 1][j] + gap_extend
            if x_from_m >= x_from_x:
                X[i][j] = x_from_m
                tb_x[i][j] = 1
            else:
                X[i][j] = x_from_x
                tb_x[i][j] = 2

            # Gap in A (horizontal move from i, j-1)
            y_from_m = M[i][j - 1] + gap_open
            y_from_y = Y[i][j - 1] + gap_extend
            if y_from_m >= y_from_y:
                Y[i][j] = y_from_m
                tb_y[i][j] = 1
            else:
                Y[i][j] = y_from_y
                tb_y[i][j] = 3

            # Match/mismatch
            cand = (M[i - 1][j - 1], X[i - 1][j - 1], Y[i - 1][j - 1])
            prev_best = max(cand)
            if cand[0] == prev_best:
                prev_state = 1
            elif cand[1] == prev_best:
                prev_state = 2
            else:
                prev_state = 3
            val = prev_best + sub
            if mode == "local" and val <= 0.0:
                M[i][j] = 0.0
                tb_m[i][j] = 0
                if X[i][j] < 0.0:
                    X[i][j] = 0.0
                    tb_x[i][j] = 0
                if Y[i][j] < 0.0:
                    Y[i][j] = 0.0
                    tb_y[i][j] = 0
            else:
                M[i][j] = val
                tb_m[i][j] = prev_state

            if mode == "local":
                for st, sc in ((1, M[i][j]), (2, X[i][j]), (3, Y[i][j])):
                    if sc > best_score:
                        best_score = sc
                        best_pos = (i, j, st)

    if mode == "global":
        end_cands = ((1, M[n][m]), (2, X[n][m]), (3, Y[n][m]))
        state, best_score = max(end_cands, key=lambda x: x[1])
        i, j = n, m
    else:
        i, j, state = best_pos
        if best_score <= 0.0:
            return "", "", 0.0, 0, 0, 0, 0

    end_a, end_b = i, j
    aln_a: list[str] = []
    aln_b: list[str] = []
    while (i > 0 or j > 0) and state != 0:
        if mode == "local":
            cur = M[i][j] if state == 1 else (X[i][j] if state == 2 else Y[i][j])
            if cur <= 0.0:
                break
        if state == 1:
            aln_a.append(seq_a[i - 1])
            aln_b.append(seq_b[j - 1])
            state = tb_m[i][j]
            i -= 1
            j -= 1
        elif state == 2:
            aln_a.append(seq_a[i - 1])
            aln_b.append("-")
            state = tb_x[i][j]
            i -= 1
        else:
            aln_a.append("-")
            aln_b.append(seq_b[j - 1])
            state = tb_y[i][j]
            j -= 1

    start_a = i + 1
    start_b = j + 1
    aln_a.reverse()
    aln_b.reverse()
    return "".join(aln_a), "".join(aln_b), float(best_score), start_a, end_a, start_b, end_b


def align_sequences(
    seq_a: str,
    seq_b: str,
    mode: str = "global",
    match_score: float = 2.0,
    mismatch_score: float = -1.0,
    gap_open: float = -5.0,
    gap_extend: float = -1.0,
    max_length: int = MAX_ALIGNMENT_LENGTH,
    sequence_a_id: str = "SEQ_A",
    sequence_b_id: str = "SEQ_B",
) -> dict:
    """Perform true gapped pairwise sequence alignment.

    Args:
        seq_a: First nucleotide or protein sequence (case-insensitive).
        seq_b: Second nucleotide or protein sequence (case-insensitive).
        mode: ``"global"`` (Needleman-Wunsch) or ``"local"`` (Smith-Waterman).
        match_score: Score for identical aligned characters (default +2).
        mismatch_score: Score for differing aligned characters (default -1).
        gap_open: Penalty for the first gap position (must be <= 0, default -5).
        gap_extend: Penalty for each gap extension position (must be <= 0, default -1).
        max_length: Safety limit for either sequence length (default 5,000).
        sequence_a_id: Label for sequence A in metadata.
        sequence_b_id: Label for sequence B in metadata.

    Returns:
        Dictionary containing aligned strings, midline, score, coordinates,
        counts, both documented percent-identity metrics, and provenance.

    Raises:
        ValueError: On empty sequences, invalid mode, positive gap scores,
            or sequences exceeding ``max_length``.
    """
    norm_mode = (mode or "").strip().lower()
    if norm_mode not in VALID_ALIGNMENT_MODES:
        raise ValueError(
            f"Invalid alignment mode '{mode}'. Expected 'global' or 'local'."
        )

    for name, val in (
        ("match_score", match_score),
        ("mismatch_score", mismatch_score),
        ("gap_open", gap_open),
        ("gap_extend", gap_extend),
    ):
        if not math.isfinite(val):
            raise ValueError(f"{name} must be a finite number, got {val}.")

    if gap_open > 0:
        raise ValueError(f"gap_open must be <= 0 (penalty), got {gap_open}.")
    if gap_extend > 0:
        raise ValueError(f"gap_extend must be <= 0 (penalty), got {gap_extend}.")
    if max_length < 1:
        raise ValueError(f"max_length must be >= 1, got {max_length}.")

    a = _normalize_seq(seq_a, "seq_a")
    b = _normalize_seq(seq_b, "seq_b")

    if len(a) > max_length or len(b) > max_length:
        raise ValueError(
            f"Sequence length exceeds maximum alignment guard of {max_length:,} bp/aa "
            f"(got {len(a):,} and {len(b):,}). Use positional overlap comparison or "
            "trim the sequences to a region <= 5,000 bp."
        )

    if _HAS_BIOPYTHON:
        aligner = PairwiseAligner()
        aligner.mode = norm_mode
        aligner.match_score = float(match_score)
        aligner.mismatch_score = float(mismatch_score)
        aligner.open_gap_score = float(gap_open)
        aligner.extend_gap_score = float(gap_extend)

        alignments = aligner.align(a, b)
        aln = alignments[0]
        score = float(aln.score)
        aligned_a = str(aln[0])
        aligned_b = str(aln[1])

        if len(aligned_a) == 0:
            start_a = end_a = start_b = end_b = 0
        else:
            blocks_a = aln.aligned[0]
            blocks_b = aln.aligned[1]
            start_a = int(blocks_a[0][0]) + 1  # 1-based inclusive
            end_a = int(blocks_a[-1][1])
            start_b = int(blocks_b[0][0]) + 1
            end_b = int(blocks_b[-1][1])
        backend_name = "Bio.Align.PairwiseAligner"
    else:  # pragma: no cover
        aligned_a, aligned_b, score, start_a, end_a, start_b, end_b = _pure_python_align(
            a, b, norm_mode, float(match_score), float(mismatch_score),
            float(gap_open), float(gap_extend),
        )
        backend_name = "pure-python Gotoh DP"

    midline = _build_midline(aligned_a, aligned_b)
    aligned_length = len(aligned_a)
    matches = sum(1 for x, y in zip(aligned_a, aligned_b) if x == y and x != "-")
    mismatches = sum(1 for x, y in zip(aligned_a, aligned_b) if x != y and x != "-" and y != "-")
    gaps = sum(1 for x, y in zip(aligned_a, aligned_b) if x == "-" or y == "-")
    gap_opens = _count_gap_opens(aligned_a, aligned_b)

    ungapped_pairs = matches + mismatches
    percent_identity_aligned = (matches / aligned_length * 100.0) if aligned_length > 0 else 0.0
    percent_identity_ungapped = (matches / ungapped_pairs * 100.0) if ungapped_pairs > 0 else 0.0

    algorithm_label = (
        "Needleman-Wunsch (Global)" if norm_mode == "global" else "Smith-Waterman (Local)"
    )

    return {
        "sequence_a_id": sequence_a_id,
        "sequence_b_id": sequence_b_id,
        "mode": norm_mode,
        "algorithm": algorithm_label,
        "length_a": len(a),
        "length_b": len(b),
        "start_a": start_a,
        "end_a": end_a,
        "start_b": start_b,
        "end_b": end_b,
        "aligned_a": aligned_a,
        "aligned_b": aligned_b,
        "midline": midline,
        "alignment_score": round(score, 4),
        "aligned_length": aligned_length,
        "matches": matches,
        "mismatches": mismatches,
        "gaps": gaps,
        "gap_opens": gap_opens,
        "percent_identity_aligned": round(percent_identity_aligned, 2),
        "percent_identity_ungapped": round(percent_identity_ungapped, 2),
        "scoring": {
            "match_score": float(match_score),
            "mismatch_score": float(mismatch_score),
            "gap_open": float(gap_open),
            "gap_extend": float(gap_extend),
            "gap_model": (
                "Affine gap penalty: a gap of length k >= 1 incurs "
                "gap_open + (k - 1) * gap_extend."
            ),
        },
        "identity_definitions": {
            "percent_identity_aligned": "matches / aligned_length * 100 (includes gap columns in denominator)",
            "percent_identity_ungapped": "matches / (matches + mismatches) * 100 (excludes gap columns from denominator)",
        },
        "provenance": {
            "computed_by": f"SUTRA v{SUTRA_VERSION} comparison.alignment ({backend_name})",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "mode": norm_mode,
            "max_length_guard": max_length,
            "scoring_parameters": {
                "match_score": float(match_score),
                "mismatch_score": float(mismatch_score),
                "gap_open": float(gap_open),
                "gap_extend": float(gap_extend),
            },
            "assumptions": [
                "Exact character equality is used for match/mismatch scoring "
                "(case-insensitive; IUPAC ambiguous codes match literally only "
                "if identical).",
                "Affine gap scoring applies gap_open to the first gap character "
                "and gap_extend to each consecutive extension character.",
                "When multiple optimal alignments tie for the highest score, "
                "a single deterministic optimal alignment is returned.",
                "percent_identity_aligned uses total aligned columns (including gaps) "
                "as denominator; percent_identity_ungapped uses only aligned "
                "non-gap residue pairs (matches + mismatches).",
                f"Input sequences are capped at {max_length:,} characters to bound "
                "memory and runtime.",
            ],
        },
    }
