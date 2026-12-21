"""Pure-Python heuristic protein motif, hydropathy/TM, low-complexity & signal scan.

Reuses SŪTRA's canonical Kyte-Doolittle hydropathy values from ``protein.chemistry``.
Every finding is explicitly labeled as a heuristic sequence scan — never functional
validation, TMHMM prediction, or SignalP cleavage prediction.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Optional

from protein.chemistry import AMINO_ACID_CHEMISTRY, EXTENDED_AA_METADATA
from protein.properties import validate_protein_sequence

MAX_PROTEIN_LENGTH = 50_000
MAX_HITS_PER_MOTIF = 200
TM_MEAN_KD_THRESHOLD = 1.6
TM_WINDOW_SIZE = 19

MOTIF_EVIDENCE_TAG = "heuristic_pattern_match — not functional validation"
TM_EVIDENCE_TAG = "heuristic_window_not_TMHMM"

# Lightweight PROSITE-style presets compiled to safe regexes.
PROTEIN_MOTIF_PRESETS: list[dict[str, Any]] = [
    {
        "id": "n_glycosylation",
        "name": "N-glycosylation site",
        "prosite": "N-{P}-[ST]-{P}",
        "regex": r"N[^P][ST][^P]",
        "category": "ptm",
        "description": "Canonical eukaryotic N-linked glycosylation sequon.",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "pkc_phospho",
        "name": "PKC phosphorylation site",
        "prosite": "[ST]-x-[RK]",
        "regex": r"[ST].[RK]",
        "category": "ptm",
        "description": "Short protein kinase C consensus motif (high false-positive rate).",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "ck2_phospho",
        "name": "CK2 phosphorylation site",
        "prosite": "[ST]-x(2)-[DE]",
        "regex": r"[ST]..[DE]",
        "category": "ptm",
        "description": "Short casein kinase II consensus motif (high false-positive rate).",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "rgd",
        "name": "RGD cell-attachment",
        "prosite": "R-G-D",
        "regex": r"RGD",
        "category": "adhesion",
        "description": "Tripeptide integrin-binding motif candidate.",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "p_loop",
        "name": "ATP/GTP-binding P-loop",
        "prosite": "[AG]-x(4)-G-K-[ST]",
        "regex": r"[AG]....GK[ST]",
        "category": "binding",
        "description": "Walker A / P-loop nucleotide-binding signature candidate.",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "leucine_zipper",
        "name": "Leucine-zipper motif",
        "prosite": "L-x(6)-L-x(6)-L-x(6)-L",
        "regex": r"L.{6}L.{6}L.{6}L",
        "category": "structural_motif",
        "description": "Heptad-repeat leucine spacing suggestive of coiled-coil dimerization.",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
    {
        "id": "zinc_finger_c2h2",
        "name": "C2H2 zinc-finger motif",
        "prosite": "C-x(2,4)-C-x(3)-[LIVMFYWC]-x(8)-H-x(3,5)-H",
        "regex": r"C.{2,4}C...[LIVMFYWC].{8}H.{3,5}H",
        "category": "structural_motif",
        "description": "Classical C2H2 zinc-finger motif pattern candidate.",
        "evidence_type": MOTIF_EVIDENCE_TAG,
    },
]

_PRESET_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in PROTEIN_MOTIF_PRESETS}


def get_protein_motif_presets() -> list[dict[str, Any]]:
    """Return curated PROSITE-style lightweight motif presets."""
    return [dict(p) for p in PROTEIN_MOTIF_PRESETS]


def _kd_value(aa: str) -> Optional[float]:
    info = AMINO_ACID_CHEMISTRY.get(aa)
    if info is not None:
        return info.hydropathy
    ext = EXTENDED_AA_METADATA.get(aa)
    if ext is not None:
        return ext.get("hydropathy")
    return None


def _compute_hydropathy_profile(sequence: str, window_size: int) -> list[dict[str, Any]]:
    n = len(sequence)
    w = max(1, min(51, int(window_size)))
    if w % 2 == 0:
        w += 1
    if n < w:
        w = n if n % 2 == 1 else max(1, n - 1)
    if w <= 0 or n == 0:
        return []
    half = w // 2
    profile: list[dict[str, Any]] = []
    for i in range(0, n - w + 1):
        vals = [v for aa in sequence[i : i + w] if (v := _kd_value(aa)) is not None]
        if not vals:
            continue
        score = round(sum(vals) / len(vals), 3)
        center_1 = i + half + 1
        profile.append({
            "position": center_1,
            "start": i + 1,
            "end": i + w,
            "score": score,
        })
    return profile


def _scan_putative_tm_windows(
    sequence: str,
    window_size: int = TM_WINDOW_SIZE,
    threshold: float = TM_MEAN_KD_THRESHOLD,
) -> list[dict[str, Any]]:
    """Flag merged contiguous stretches with mean Kyte-Doolittle >= 1.6 over 19 aa."""
    n = len(sequence)
    w = max(7, min(35, int(window_size)))
    if n < w:
        return []

    passing: list[tuple[int, int, float]] = []
    for i in range(0, n - w + 1):
        vals = [v for aa in sequence[i : i + w] if (v := _kd_value(aa)) is not None]
        if len(vals) < w - 1:
            continue
        mean_kd = sum(vals) / len(vals)
        if mean_kd >= threshold:
            passing.append((i + 1, i + w, mean_kd))

    if not passing:
        return []

    merged: list[dict[str, Any]] = []
    cur_s, cur_e, peak = passing[0]
    for s, e, score in passing[1:]:
        if s <= cur_e + 1:
            cur_e = max(cur_e, e)
            peak = max(peak, score)
        else:
            seg = sequence[cur_s - 1 : cur_e]
            vals = [v for aa in seg if (v := _kd_value(aa)) is not None]
            merged.append({
                "start": cur_s,
                "end": cur_e,
                "length": cur_e - cur_s + 1,
                "peak_window_kd": round(peak, 3),
                "mean_region_kd": round(sum(vals) / len(vals), 3) if vals else 0.0,
                "method": TM_EVIDENCE_TAG,
            })
            cur_s, cur_e, peak = s, e, score

    seg = sequence[cur_s - 1 : cur_e]
    vals = [v for aa in seg if (v := _kd_value(aa)) is not None]
    merged.append({
        "start": cur_s,
        "end": cur_e,
        "length": cur_e - cur_s + 1,
        "peak_window_kd": round(peak, 3),
        "mean_region_kd": round(sum(vals) / len(vals), 3) if vals else 0.0,
        "method": TM_EVIDENCE_TAG,
    })
    return merged


def _scan_low_complexity(
    sequence: str,
    window_size: int = 12,
    entropy_threshold: float = 2.2,
    dominance_threshold: float = 0.50,
) -> list[dict[str, Any]]:
    """Flag composition-biased / low-complexity windows by Shannon entropy or dominance."""
    n = len(sequence)
    w = max(6, min(30, int(window_size)))
    if n < w:
        return []

    passing: list[tuple[int, int, str, float]] = []
    for i in range(0, n - w + 1):
        sub = sequence[i : i + w]
        counts = Counter(sub)
        top_aa, top_cnt = counts.most_common(1)[0]
        dom = top_cnt / w
        entropy = -sum((c / w) * math.log2(c / w) for c in counts.values())
        if entropy <= entropy_threshold or dom >= dominance_threshold:
            passing.append((i + 1, i + w, top_aa, entropy))

    if not passing:
        return []

    merged: list[dict[str, Any]] = []
    cur_s, cur_e, _, min_ent = passing[0]
    for s, e, _, ent in passing[1:]:
        if s <= cur_e + 1:
            cur_e = max(cur_e, e)
            min_ent = min(min_ent, ent)
        else:
            seg = sequence[cur_s - 1 : cur_e]
            top_aa, top_cnt = Counter(seg).most_common(1)[0]
            merged.append({
                "start": cur_s,
                "end": cur_e,
                "length": cur_e - cur_s + 1,
                "dominant_residue": top_aa,
                "dominant_fraction": round(top_cnt / len(seg), 3),
                "min_window_entropy_bits": round(min_ent, 3),
                "sequence": seg,
                "method": "heuristic_shannon_entropy",
            })
            cur_s, cur_e, min_ent = s, e, ent

    seg = sequence[cur_s - 1 : cur_e]
    top_aa, top_cnt = Counter(seg).most_common(1)[0]
    merged.append({
        "start": cur_s,
        "end": cur_e,
        "length": cur_e - cur_s + 1,
        "dominant_residue": top_aa,
        "dominant_fraction": round(top_cnt / len(seg), 3),
        "min_window_entropy_bits": round(min_ent, 3),
        "sequence": seg,
        "method": "heuristic_shannon_entropy",
    })
    return merged


def _scan_signal_region_hint(sequence: str) -> dict[str, Any]:
    """Basic N-terminal hydrophobic signal-region hint (residues 1..30, window 8 aa)."""
    prefix = sequence[:30]
    best_score = -99.0
    best_range: Optional[tuple[int, int]] = None
    win = 8
    if len(prefix) >= win:
        for i in range(0, len(prefix) - win + 1):
            vals = [v for aa in prefix[i : i + win] if (v := _kd_value(aa)) is not None]
            if not vals:
                continue
            mean_kd = sum(vals) / len(vals)
            if mean_kd > best_score:
                best_score = mean_kd
                best_range = (i + 1, i + win)

    detected = bool(best_range and best_score >= TM_MEAN_KD_THRESHOLD)
    return {
        "detected": detected,
        "best_window_start": best_range[0] if best_range else None,
        "best_window_end": best_range[1] if best_range else None,
        "best_window_mean_kd": round(best_score, 3) if best_range else None,
        "threshold": TM_MEAN_KD_THRESHOLD,
        "evidence_type": "heuristic_signal_hint_not_SignalP",
        "note": (
            "Checks for an N-terminal hydrophobic stretch (8 aa, mean KD >= 1.6 within residues 1-30). "
            "Not a SignalP prediction or cleavage-site determination."
        ),
    }


def scan_protein_motifs(
    sequence: str,
    preset_ids: Optional[list[str]] = None,
    hydropathy_window: int = 9,
    tm_window: int = TM_WINDOW_SIZE,
    tm_threshold: float = TM_MEAN_KD_THRESHOLD,
) -> dict[str, Any]:
    """Scan protein sequence for PROSITE-style motifs, hydropathy, TM windows, low-complexity & signal hint."""
    validated = validate_protein_sequence(sequence, allow_ambiguous=True, strip_trailing_stop=True)
    seq = validated["sequence"]
    if len(seq) > MAX_PROTEIN_LENGTH:
        raise ValueError(f"Protein sequence exceeds maximum length ({MAX_PROTEIN_LENGTH:,} aa).")

    selected = PROTEIN_MOTIF_PRESETS if not preset_ids else []
    if preset_ids:
        for pid in preset_ids:
            p = _PRESET_BY_ID.get(pid)
            if not p:
                raise ValueError(f"Unknown protein motif preset '{pid}'.")
            selected.append(p)

    hits: list[dict[str, Any]] = []
    motif_summary: list[dict[str, Any]] = []
    for preset in selected:
        compiled = re.compile(f"(?=({preset['regex']}))")
        found = 0
        for m in compiled.finditer(seq):
            if found >= MAX_HITS_PER_MOTIF:
                break
            matched = m.group(1)
            hits.append({
                "preset_id": preset["id"],
                "name": preset["name"],
                "category": preset["category"],
                "prosite": preset["prosite"],
                "start": m.start() + 1,
                "end": m.start() + len(matched),
                "length": len(matched),
                "matched_sequence": matched,
                "evidence_type": MOTIF_EVIDENCE_TAG,
            })
            found += 1
        motif_summary.append({
            "preset_id": preset["id"],
            "name": preset["name"],
            "prosite": preset["prosite"],
            "category": preset["category"],
            "hit_count": found,
        })

    hits.sort(key=lambda h: (h["start"], h["preset_id"]))

    profile = _compute_hydropathy_profile(seq, window_size=hydropathy_window)
    tm_windows = _scan_putative_tm_windows(seq, window_size=tm_window, threshold=tm_threshold)
    low_complexity = _scan_low_complexity(seq)
    signal_hint = _scan_signal_region_hint(seq)

    return {
        "schema_version": "1.0",
        "evidence_type": MOTIF_EVIDENCE_TAG,
        "tm_method": TM_EVIDENCE_TAG,
        "disclaimer": (
            "All motif hits are heuristic pattern matches — not functional validation. "
            "Transmembrane flags use a simple Kyte-Doolittle sliding window (mean >= 1.6 over 19 aa) — not TMHMM. "
            "Signal-region hint is not SignalP."
        ),
        "sequence_length": len(seq),
        "hydropathy_window": hydropathy_window,
        "tm_threshold": tm_threshold,
        "motif_summary": motif_summary,
        "hits": hits,
        "hit_count": len(hits),
        "hydropathy_profile": profile,
        "putative_tm_windows": tm_windows,
        "low_complexity_regions": low_complexity,
        "signal_region_hint": signal_hint,
    }
