"""Lightweight star/progressive multi-sequence alignment & conservation analyzer.

Pure Python, zero web-framework imports.
Anchored on the chosen or longest reference sequence using ``comparison.alignment.align_sequences``.
Explicitly labeled ``"lightweight_star_alignment"`` (NOT ClustalW/MAFFT/MUSCLE).
"""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from comparison.alignment import align_sequences
from core.version import SUTRA_VERSION

EVIDENCE_TYPE = "lightweight_star_alignment"
MIN_MSA_SEQS = 2
MAX_MSA_SEQS = 20
MAX_MSA_LEN = 2500


def _merge_pairwise_into_msa(
    ref_gapped_rows: list[str],
    new_ref_aligned: str,
    new_seq_aligned: str,
) -> tuple[list[str], str]:
    """Project an existing gapped MSA + a new pairwise alignment to the same reference onto a shared column grid."""
    num_existing = len(ref_gapped_rows)
    out_existing = [[] for _ in range(num_existing)]
    out_new: list[str] = []

    i = 0  # index into existing MSA (row 0 is reference)
    j = 0  # index into new pairwise alignment
    existing_ref = ref_gapped_rows[0]

    while i < len(existing_ref) or j < len(new_ref_aligned):
        if i < len(existing_ref) and existing_ref[i] == "-":
            for r in range(num_existing):
                out_existing[r].append(ref_gapped_rows[r][i])
            out_new.append("-")
            i += 1
        elif j < len(new_ref_aligned) and new_ref_aligned[j] == "-":
            for r in range(num_existing):
                out_existing[r].append("-")
            out_new.append(new_seq_aligned[j])
            j += 1
        else:
            if i < len(existing_ref):
                for r in range(num_existing):
                    out_existing[r].append(ref_gapped_rows[r][i])
                i += 1
            else:
                for r in range(num_existing):
                    out_existing[r].append("-")
            if j < len(new_ref_aligned):
                out_new.append(new_seq_aligned[j])
                j += 1
            else:
                out_new.append("-")

    return ["".join(chars) for chars in out_existing], "".join(out_new)


def compute_star_msa(
    sequences: list[dict],
    reference_id: Optional[str] = None,
) -> dict:
    """Compute a bounded lightweight star alignment (2-20 sequences) and conservation metrics.

    Each item in ``sequences`` must be ``{"id": str, "sequence": str}``.
    """
    if not isinstance(sequences, list) or len(sequences) < MIN_MSA_SEQS:
        raise ValueError(f"At least {MIN_MSA_SEQS} sequences are required for MSA conservation.")
    if len(sequences) > MAX_MSA_SEQS:
        raise ValueError(f"MSA guard limit exceeded: maximum {MAX_MSA_SEQS} sequences allowed (got {len(sequences)}).")

    cleaned: list[tuple[str, str]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(sequences, start=1):
        sid = str(item.get("id") or f"SEQ_{idx}").strip()
        if sid in seen_ids:
            sid = f"{sid}_{idx}"
        seen_ids.add(sid)
        seq = "".join(str(item.get("sequence") or "").upper().split())
        if not seq:
            raise ValueError(f"Sequence '{sid}' is empty.")
        if len(seq) > MAX_MSA_LEN:
            raise ValueError(f"Sequence '{sid}' length ({len(seq)}) exceeds MSA limit ({MAX_MSA_LEN}).")
        cleaned.append((sid, seq))

    # Pick reference sequence (explicitly requested or longest)
    if reference_id:
        ref_idx = next((i for i, (sid, _) in enumerate(cleaned) if sid == reference_id), None)
        if ref_idx is None:
            raise ValueError(f"reference_id '{reference_id}' not found in supplied sequences.")
    else:
        ref_idx = max(range(len(cleaned)), key=lambda i: len(cleaned[i][1]))

    ref_id, ref_seq = cleaned[ref_idx]
    others = [cleaned[i] for i in range(len(cleaned)) if i != ref_idx]

    ordered_ids = [ref_id]
    msa_rows = [ref_seq]
    pairwise_identities = []

    for sid, seq in others:
        aln = align_sequences(ref_seq, seq, mode="global", max_length=MAX_MSA_LEN, sequence_a_id=ref_id, sequence_b_id=sid)
        a_ref = aln["aligned_a"]
        a_seq = aln["aligned_b"]
        msa_rows, new_row = _merge_pairwise_into_msa(msa_rows, a_ref, a_seq)
        msa_rows.append(new_row)
        ordered_ids.append(sid)
        pairwise_identities.append({
            "id": sid,
            "identity_percent": aln.get("identity_percent"),
            "score": aln.get("score"),
        })

    aln_len = len(msa_rows[0])
    n_seqs = len(msa_rows)
    consensus_chars: list[str] = []
    conservation_scores: list[float] = []
    gap_fractions: list[float] = []

    for col in range(aln_len):
        chars = [row[col] for row in msa_rows]
        gaps = chars.count("-")
        gap_frac = round(gaps / n_seqs, 4)
        non_gap = [c for c in chars if c != "-"]
        if not non_gap:
            consensus_chars.append("-")
            conservation_scores.append(0.0)
        else:
            top_char, top_count = Counter(non_gap).most_common(1)[0]
            consensus_chars.append(top_char)
            conservation_scores.append(round(top_count / n_seqs, 4))
        gap_fractions.append(gap_frac)

    # Identify conserved spans (score >= 0.8, length >= 3)
    conserved_regions: list[dict] = []
    start = None
    for i, sc in enumerate(conservation_scores):
        if sc >= 0.8 and start is None:
            start = i
        elif sc < 0.8 and start is not None:
            if i - start >= 3:
                conserved_regions.append({
                    "start_1based": start + 1,
                    "end_1based": i,
                    "length": i - start,
                    "consensus": "".join(consensus_chars[start:i]),
                    "mean_conservation": round(sum(conservation_scores[start:i]) / (i - start), 4),
                })
            start = None
    if start is not None and aln_len - start >= 3:
        conserved_regions.append({
            "start_1based": start + 1,
            "end_1based": aln_len,
            "length": aln_len - start,
            "consensus": "".join(consensus_chars[start:aln_len]),
            "mean_conservation": round(sum(conservation_scores[start:aln_len]) / (aln_len - start), 4),
        })

    mean_cons = round(sum(conservation_scores) / aln_len, 4) if aln_len else 0.0
    sha = hashlib.sha256("\n".join(f"{sid}:{seq}" for sid, seq in cleaned).encode("utf-8")).hexdigest()

    return {
        "schema_version": "1.0",
        "module": "comparison.msa",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "method": "lightweight_star_alignment",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "input_sha256": sha,
        "reference_id": ref_id,
        "sequence_count": n_seqs,
        "alignment_length": aln_len,
        "mean_conservation": mean_cons,
        "consensus": "".join(consensus_chars),
        "aligned_sequences": [
            {"id": sid, "aligned": row} for sid, row in zip(ordered_ids, msa_rows)
        ],
        "conservation_scores": conservation_scores,
        "gap_fractions": gap_fractions,
        "conserved_regions": conserved_regions,
        "pairwise_vs_reference": pairwise_identities,
        "disclaimer": (
            "lightweight_star_alignment anchored on the reference sequence via pairwise "
            "Needleman-Wunsch — NOT full progressive/iterative MSA (ClustalW, MAFFT, or MUSCLE)."
        ),
    }
