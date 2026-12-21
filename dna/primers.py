"""PCR primer analyzer, binding-site scanner, and lightweight candidate designer.

Pure Python, zero web-framework imports.
Honestly documents Tm estimation formulas (basic salt-adjusted formula and
Wallace rule reference) vs. full SantaLucia nearest-neighbor thermodynamics.
"""

from __future__ import annotations

import math
import re
from typing import Any

from dna.reverse_complement import reverse_complement

IUPAC_REGEX = {
    "A": "A", "C": "C", "G": "G", "T": "T",
    "R": "[AG]", "Y": "[CT]", "S": "[GC]", "W": "[AT]",
    "K": "[GT]", "M": "[AC]", "B": "[CGT]", "D": "[AGT]",
    "H": "[ACT]", "V": "[ACG]", "N": "[ACGT]",
}
_COMP = str.maketrans("ACGT", "TGCA")


def _clean_dna(seq: str, label: str = "Sequence") -> str:
    clean = re.sub(r"\s+", "", (seq or "").upper()).replace("U", "T")
    if not clean:
        raise ValueError(f"{label} is empty.")
    if re.search(r"[^ACGTRYSWKMBDHVN]", clean):
        raise ValueError(f"{label} contains invalid non-IUPAC DNA characters.")
    return clean


def _wallace_tm(seq: str) -> float:
    a, t = seq.count("A"), seq.count("T")
    g, c = seq.count("G"), seq.count("C")
    return float(2 * (a + t) + 4 * (g + c))


def _salt_adjusted_tm(seq: str, na_mm: float = 50.0) -> float:
    """Basic salt-adjusted Tm estimate (Howley/Marmur-Doty style approximation)."""
    L = len(seq)
    if L == 0:
        return 0.0
    gc_frac = (seq.count("G") + seq.count("C")) / L
    if L < 14:
        return round(_wallace_tm(seq), 2)
    na_m = max(1e-4, na_mm / 1000.0)
    tm = 81.5 + 16.6 * math.log10(na_m) + 41.0 * gc_frac - (600.0 / L)
    return round(tm, 2)


def _max_homopolymer(seq: str) -> tuple[str, int]:
    best_ch, best_len = "", 0
    cur_ch, cur_len = "", 0
    for ch in seq:
        if ch == cur_ch:
            cur_len += 1
        else:
            cur_ch, cur_len = ch, 1
        if cur_len > best_len:
            best_ch, best_len = cur_ch, cur_len
    return best_ch, best_len


def _max_3prime_comp_run(seq_a: str, seq_b: str) -> int:
    """Heuristic 3' complementarity check (matches reverse-complement of seq_b tail against seq_a)."""
    # Align 3' end of A against reversed 3' end of B (antiparallel)
    a_tail = seq_a[-14:]
    b_rev_comp = reverse_complement(seq_b[-14:]) if len(seq_b) > 0 else ""
    best = 0
    # Slide over small offsets
    for shift in range(-8, 9):
        run = 0
        for i, ch in enumerate(a_tail):
            j = i + shift
            if 0 <= j < len(b_rev_comp) and ch in "ACGT" and ch == b_rev_comp[j]:
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
    return best


def _hairpin_heuristic(seq: str) -> int:
    """Detect simple contiguous self-complementary stem (>=3 bp) separated by >=3 nt loop."""
    n = len(seq)
    best = 0
    for stem_len in range(min(8, n // 2), 2, -1):
        for i in range(0, n - 2 * stem_len - 2):
            stem = seq[i : i + stem_len]
            if any(ch not in "ACGT" for ch in stem):
                continue
            target_rc = reverse_complement(stem)
            tail = seq[i + stem_len + 3 :]
            if target_rc in tail:
                best = stem_len
                return best
    return best


def _find_binding_sites(template: str, primer: str) -> list[dict[str, Any]]:
    pat_fwd = re.compile("(?=(" + "".join(IUPAC_REGEX.get(c, c) for c in primer) + "))")
    rc_p = reverse_complement(primer)
    pat_rev = re.compile("(?=(" + "".join(IUPAC_REGEX.get(c, c) for c in rc_p) + "))")
    hits: list[dict[str, Any]] = []
    for m in pat_fwd.finditer(template):
        hits.append({"strand": "+", "start_1based": m.start() + 1, "end_1based": m.start() + len(primer)})
    for m in pat_rev.finditer(template):
        hits.append({"strand": "-", "start_1based": m.start() + 1, "end_1based": m.start() + len(primer)})
    return hits


def analyze_single_primer(primer: str, *, na_mm: float = 50.0, label: str = "Primer") -> dict[str, Any]:
    """Analyze a single DNA primer oligonucleotide with honest heuristic flags."""
    p = _clean_dna(primer, label=label)
    L = len(p)
    gc_count = p.count("G") + p.count("C")
    gc_pct = round(gc_count / L * 100.0, 2)
    tail5 = p[-5:]
    gc_clamp = tail5.count("G") + tail5.count("C")
    hp_base, hp_len = _max_homopolymer(p)
    self_dimer_run = _max_3prime_comp_run(p, p)
    hairpin_stem = _hairpin_heuristic(p)

    flags: list[str] = []
    if L < 18 or L > 30:
        flags.append(f"Length {L} nt is outside typical PCR range (18–30 nt).")
    if gc_pct < 40 or gc_pct > 60:
        flags.append(f"GC content {gc_pct}% is outside typical 40–60% window.")
    if gc_clamp == 0:
        flags.append("No G/C in 3' terminal 5 nt (weak 3' clamp).")
    elif gc_clamp > 3:
        flags.append(f"Strong 3' GC clamp ({gc_clamp}/5 G/C) may increase mispriming risk.")
    if hp_len >= 4:
        flags.append(f"Homopolymer run detected: {hp_base}×{hp_len}.")
    if self_dimer_run >= 4:
        flags.append(f"Potential 3' self-dimer complementarity ({self_dimer_run} bp run, heuristic).")
    if hairpin_stem >= 4:
        flags.append(f"Potential hairpin stem ({hairpin_stem} bp, heuristic).")

    return {
        "label": label,
        "sequence": p,
        "length_nt": L,
        "gc_percent": gc_pct,
        "tm_salt_adjusted_c": _salt_adjusted_tm(p, na_mm=na_mm),
        "tm_wallace_c": _wallace_tm(p),
        "na_mm": na_mm,
        "gc_clamp_3prime_5nt": gc_clamp,
        "max_homopolymer": {"base": hp_base, "length": hp_len},
        "self_dimer_max_run_bp": self_dimer_run,
        "hairpin_max_stem_bp": hairpin_stem,
        "flags": flags,
        "quality_status": "pass" if not flags else ("warn" if len(flags) <= 2 else "caution"),
    }


def analyze_primer_pair(
    forward_primer: str,
    reverse_primer: str | None = None,
    *,
    template: str | None = None,
    na_mm: float = 50.0,
) -> dict[str, Any]:
    """Analyze a forward primer, optional reverse primer pair, and optional template amplicon."""
    fwd = analyze_single_primer(forward_primer, na_mm=na_mm, label="Forward")
    out: dict[str, Any] = {
        "provenance_tag": "heuristic",
        "forward": fwd,
        "tm_method_note": (
            f"tm_salt_adjusted_c uses Tm = 81.5 + 16.6*log10([Na+]) + 41*(GC) - 600/L at [Na+]={na_mm} mM "
            "(falls back to Wallace 2(A+T)+4(G+C) for L<14 nt). This is an approximation — not full "
            "SantaLucia nearest-neighbor ΔH/ΔS thermodynamics or Primer3."
        ),
    }

    if reverse_primer and reverse_primer.strip():
        rev = analyze_single_primer(reverse_primer, na_mm=na_mm, label="Reverse")
        out["reverse"] = rev
        tm_diff = round(abs(fwd["tm_salt_adjusted_c"] - rev["tm_salt_adjusted_c"]), 2)
        hetero_run = _max_3prime_comp_run(fwd["sequence"], rev["sequence"])
        out["pair_metrics"] = {
            "tm_difference_c": tm_diff,
            "tm_balanced": tm_diff <= 5.0,
            "heterodimer_max_run_bp": hetero_run,
            "heterodimer_warning": hetero_run >= 4,
        }

    if template and template.strip():
        tpl = _clean_dna(template, label="Template")
        fwd_hits = _find_binding_sites(tpl, fwd["sequence"])
        binding: dict[str, Any] = {"template_length_bp": len(tpl), "forward_sites": fwd_hits}
        if "reverse" in out:
            rev_hits = _find_binding_sites(tpl, out["reverse"]["sequence"])
            binding["reverse_sites"] = rev_hits
            amplicons = []
            for fh in fwd_hits:
                for rh in rev_hits:
                    if fh["strand"] == "+" and rh["strand"] == "-" and rh["end_1based"] > fh["start_1based"]:
                        amplicons.append({
                            "start_1based": fh["start_1based"],
                            "end_1based": rh["end_1based"],
                            "size_bp": rh["end_1based"] - fh["start_1based"] + 1,
                        })
            binding["amplicons"] = amplicons
            binding["amplicon_count"] = len(amplicons)
        out["template_binding"] = binding

    return out


def design_primer_pairs(
    template: str,
    *,
    primer_len: int = 20,
    min_amplicon_bp: int = 60,
    max_amplicon_bp: int = 400,
    target_tm_c: float = 60.0,
    na_mm: float = 50.0,
    max_results: int = 5,
) -> dict[str, Any]:
    """Lightweight sliding-window PCR primer pair candidate designer."""
    tpl = _clean_dna(template, label="Template")
    L = max(14, min(30, int(primer_len)))
    if len(tpl) < max(L * 2 + 10, min_amplicon_bp):
        raise ValueError(f"Template ({len(tpl)} bp) is too short for requested primer length ({L}) and amplicon size ({min_amplicon_bp}).")

    # Collect scored forward & reverse candidates (stride for speed on long templates)
    stride = 1 if len(tpl) <= 400 else max(1, len(tpl) // 200)
    fwd_cands: list[tuple[float, int, dict[str, Any]]] = []
    rev_cands: list[tuple[float, int, dict[str, Any]]] = []

    for i in range(0, len(tpl) - L + 1, stride):
        fseq = tpl[i : i + L]
        if "N" in fseq:
            continue
        f_info = analyze_single_primer(fseq, na_mm=na_mm, label="Forward")
        score = abs(f_info["tm_salt_adjusted_c"] - target_tm_c) + len(f_info["flags"]) * 3.0
        fwd_cands.append((score, i, f_info))

        rseq = reverse_complement(tpl[i : i + L])
        r_info = analyze_single_primer(rseq, na_mm=na_mm, label="Reverse")
        rscore = abs(r_info["tm_salt_adjusted_c"] - target_tm_c) + len(r_info["flags"]) * 3.0
        rev_cands.append((rscore, i, r_info))

    fwd_cands.sort(key=lambda x: x[0])
    rev_cands.sort(key=lambda x: x[0])

    pairs: list[dict[str, Any]] = []
    seen_coords: set[tuple[int, int]] = set()
    for fs, fi, finfo in fwd_cands[:30]:
        for rs, ri, rinfo in rev_cands[:30]:
            amp_size = (ri + L) - fi
            if amp_size < min_amplicon_bp or amp_size > max_amplicon_bp:
                continue
            if (fi, ri) in seen_coords:
                continue
            tm_diff = abs(finfo["tm_salt_adjusted_c"] - rinfo["tm_salt_adjusted_c"])
            if tm_diff > 6.0:
                continue
            hetero = _max_3prime_comp_run(finfo["sequence"], rinfo["sequence"])
            pair_score = fs + rs + tm_diff * 1.5 + (4.0 if hetero >= 4 else 0.0)
            seen_coords.add((fi, ri))
            pairs.append({
                "rank": 0,
                "score": round(pair_score, 2),
                "amplicon_start_1based": fi + 1,
                "amplicon_end_1based": ri + L,
                "amplicon_size_bp": amp_size,
                "tm_difference_c": round(tm_diff, 2),
                "heterodimer_max_run_bp": hetero,
                "forward": finfo,
                "reverse": rinfo,
            })

    pairs.sort(key=lambda p: p["score"])
    top = pairs[: max(1, min(10, max_results))]
    for idx, p in enumerate(top, 1):
        p["rank"] = idx

    return {
        "provenance_tag": "heuristic",
        "method": "lightweight_sliding_window",
        "template_length_bp": len(tpl),
        "target_tm_c": target_tm_c,
        "na_mm": na_mm,
        "candidate_count": len(top),
        "candidates": top,
        "note": (
            "Educational/exploratory primer candidates scored by basic salt-adjusted Tm, GC%, "
            "3' clamp, and heuristic dimer checks. Always verify specificity (e.g., BLAST) and "
            "nearest-neighbor thermodynamics before wet-lab ordering."
        ),
    }
