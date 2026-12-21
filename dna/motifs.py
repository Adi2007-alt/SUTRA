"""Pure-Python DNA motif, CpG island, and tandem repeat scanner for SŪTRA.

Supports exact, IUPAC-degenerate, and bounded regex pattern search on both
strands with 1-based inclusive forward-strand coordinates.

All motif presets and heuristics carry explicit scientific honesty labels
(``curated_educational``, ``gardiner_garden_style_heuristic``, ``heuristic``)
and never claim experimental promoter/regulatory validation.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from dna.reverse_complement import reverse_complement

MAX_DNA_LENGTH = 250_000
MAX_PATTERN_LENGTH = 128
MAX_MATCHES_PER_QUERY = 500
MAX_QUANTIFIER_BOUND = 50

IUPAC_TO_REGEX: dict[str, str] = {
    "A": "A",
    "C": "C",
    "G": "G",
    "T": "T",
    "U": "T",
    "R": "[AG]",
    "Y": "[CT]",
    "S": "[GC]",
    "W": "[AT]",
    "K": "[GT]",
    "M": "[AC]",
    "B": "[CGT]",
    "D": "[AGT]",
    "H": "[ACT]",
    "V": "[ACG]",
    "N": "[ACGTN]",
}

DNA_MOTIF_PRESETS: list[dict[str, Any]] = [
    {
        "id": "tata_box",
        "name": "TATA-box candidate",
        "pattern": "TATAWAW",
        "mode": "iupac",
        "category": "promoter_element",
        "evidence_type": "curated_educational",
        "description": "Core eukaryotic RNA Pol II promoter consensus candidate (TATA[AT]A[AT]).",
        "note": "Short motif appears frequently by chance; positional context (~25-35 bp upstream of TSS) is required for functional annotation.",
    },
    {
        "id": "caat_box",
        "name": "CAAT box",
        "pattern": "CCAAT",
        "mode": "iupac",
        "category": "promoter_element",
        "evidence_type": "curated_educational",
        "description": "Common upstream promoter element candidate (short core CCAAT).",
        "note": "Heuristic sequence match only; does not confirm transcription factor binding.",
    },
    {
        "id": "kozak",
        "name": "Kozak consensus",
        "pattern": "RCCATGG",
        "mode": "iupac",
        "category": "translation_initiation",
        "evidence_type": "curated_educational",
        "description": "Simplified vertebrate translation initiation consensus ([AG]CCATGG).",
        "note": "Match represents consensus sequence similarity, not verified ribosomal initiation.",
    },
    {
        "id": "poly_a_canonical",
        "name": "Poly-A signal (AATAAA/ATTAAA)",
        "pattern": "AWTAAA",
        "mode": "iupac",
        "category": "rna_processing",
        "evidence_type": "curated_educational",
        "description": "Canonical and primary variant cleavage/polyadenylation signal hexamers (AATAAA / ATTAAA).",
        "note": "Requires downstream GU/U-rich context in mRNA for functional polyadenylation.",
    },
    {
        "id": "shine_dalgarno",
        "name": "Shine-Dalgarno heuristic",
        "pattern": "AGGAGG",
        "mode": "iupac",
        "category": "translation_initiation",
        "evidence_type": "curated_educational",
        "description": "Canonical bacterial ribosome binding site (RBS) core hexamer.",
        "note": "Heuristic match only; functional RBS depends on spacing (~5-9 nt upstream of start codon).",
    },
]

_PRESET_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in DNA_MOTIF_PRESETS}

# Reject lookarounds, backreferences, inline flags, and nested quantifiers (ReDoS protection).
_DISALLOWED_REGEX_TOKENS = re.compile(r"\(\?[=!:<a-zA-Z]|\\[1-9]")
_NESTED_QUANTIFIER_RE = re.compile(
    r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*(?:[+*]|\{\d)"
    r"|\((?:[^()\\]|\\.)*\{\d+(?:,\d*)?\}(?:[^()\\]|\\.)*\)\s*(?:[+*]|\{\d)"
    r"|(?:[+*]|\})\s*[+*]"
)
_BRACE_QUANTIFIER_RE = re.compile(r"\{(\d+)(?:,(\d*))?\}")
_ALLOWED_REGEX_CHARS = re.compile(r"^[ACGTURYKMSWBDHVNacgturykmswbdhvn\[\]\(\)\|\.\+\*\?\{\},\^\$0-9-]+$")


def get_dna_motif_presets() -> list[dict[str, Any]]:
    """Return a deep-ish copy of curated educational DNA motif presets."""
    return [dict(p) for p in DNA_MOTIF_PRESETS]


def _normalize_dna(sequence: str) -> str:
    if not isinstance(sequence, str):
        raise ValueError("DNA sequence must be a string.")
    lines = [ln.strip() for ln in sequence.splitlines() if ln.strip() and not ln.strip().startswith(">")]
    cleaned = re.sub(r"\s+", "", "".join(lines)).upper().replace("U", "T")
    if not cleaned:
        raise ValueError("DNA sequence is empty.")
    if len(cleaned) > MAX_DNA_LENGTH:
        raise ValueError(
            f"DNA sequence exceeds maximum allowed length ({MAX_DNA_LENGTH:,} bp)."
        )
    invalid = sorted({ch for ch in cleaned if ch not in IUPAC_TO_REGEX and ch != "N"})
    if invalid:
        raise ValueError(f"Invalid DNA/IUPAC character(s): {', '.join(invalid)}")
    return cleaned


def _compile_pattern(pattern: str, mode: str) -> tuple[re.Pattern[str], str]:
    raw = (pattern or "").strip()
    if not raw:
        raise ValueError("Motif pattern cannot be empty.")
    if len(raw) > MAX_PATTERN_LENGTH:
        raise ValueError(
            f"Motif pattern exceeds maximum length ({MAX_PATTERN_LENGTH} chars)."
        )
    norm_mode = (mode or "iupac").strip().lower()
    if norm_mode not in ("exact", "iupac", "regex"):
        raise ValueError("Pattern mode must be 'exact', 'iupac', or 'regex'.")

    if norm_mode == "exact":
        up = raw.upper().replace("U", "T")
        if not re.fullmatch(r"[ACGTRYSWKMBDHVN]+", up):
            raise ValueError("Exact pattern may only contain DNA letters (A/C/G/T/N).")
        expr = re.escape(up)
        return re.compile(f"(?=({expr}))"), expr

    if norm_mode == "iupac":
        up = raw.upper().replace("U", "T")
        parts: list[str] = []
        for ch in up:
            if ch not in IUPAC_TO_REGEX:
                raise ValueError(f"Unsupported IUPAC character '{ch}' in pattern.")
            parts.append(IUPAC_TO_REGEX[ch])
        expr = "".join(parts)
        return re.compile(f"(?=({expr}))"), expr

    # Bounded regex mode with strict ReDoS safety checks
    if _DISALLOWED_REGEX_TOKENS.search(raw):
        raise ValueError(
            "Unsafe regex construct rejected (lookarounds, backreferences, and inline flags are disallowed)."
        )
    if not _ALLOWED_REGEX_CHARS.fullmatch(raw):
        raise ValueError(
            "Regex contains disallowed characters. Allowed: DNA/IUPAC letters, [] () | . + * ? {m,n} - ^ $."
        )
    if _NESTED_QUANTIFIER_RE.search(raw):
        raise ValueError(
            "Potentially exponential nested quantifier rejected (ReDoS protection)."
        )
    for m in _BRACE_QUANTIFIER_RE.finditer(raw):
        low = int(m.group(1))
        high_str = m.group(2)
        if low > MAX_QUANTIFIER_BOUND:
            raise ValueError(
                f"Quantifier lower bound {low} exceeds maximum allowed ({MAX_QUANTIFIER_BOUND})."
            )
        if high_str is None:
            continue
        if high_str == "":
            raise ValueError(
                f"Unbounded quantifier '{{{low},}}' is disallowed; specify an upper bound <= {MAX_QUANTIFIER_BOUND}."
            )
        high = int(high_str)
        if high < low or high > MAX_QUANTIFIER_BOUND:
            raise ValueError(
                f"Quantifier upper bound {high} must be between {low} and {MAX_QUANTIFIER_BOUND}."
            )
    try:
        # Validate raw regex compilation first, then wrap in lookahead for overlapping hits
        re.compile(raw.upper())
        # Anchor-containing regexes cannot be trivially wrapped with (?=(...)) for overlaps reliably
        if "^" in raw or "$" in raw:
            return re.compile(raw.upper()), raw.upper()
        return re.compile(f"(?=({raw.upper()}))"), raw.upper()
    except re.error as exc:
        raise ValueError(f"Invalid motif regex: {exc}") from exc


def _search_strand(
    seq: str,
    compiled: re.Pattern[str],
    strand: str,
    total_len: int,
    label: str,
    preset_id: Optional[str],
    max_hits: int,
) -> tuple[list[dict[str, Any]], bool]:
    hits: list[dict[str, Any]] = []
    truncated = False
    has_group = compiled.groups >= 1
    for m in compiled.finditer(seq):
        if len(hits) >= max_hits:
            truncated = True
            break
        matched_text = m.group(1) if has_group else m.group(0)
        if not matched_text:
            continue
        s0 = m.start()
        e0 = s0 + len(matched_text)
        if strand == "+":
            start_1 = s0 + 1
            end_1 = e0
        else:
            start_1 = total_len - e0 + 1
            end_1 = total_len - s0
        hits.append({
            "label": label,
            "preset_id": preset_id,
            "strand": strand,
            "start": start_1,
            "end": end_1,
            "length": len(matched_text),
            "matched_sequence": matched_text,
        })
    return hits, truncated


def scan_cpg_islands(
    sequence: str,
    window_size: int = 200,
    min_gc: float = 0.50,
    min_obs_exp: float = 0.60,
    step: int = 10,
) -> list[dict[str, Any]]:
    """Scan DNA sequence for putative CpG islands using Gardiner-Garden-style criteria.

    Honestly labeled ``gardiner_garden_style_heuristic`` — not methylation proof.
    """
    seq = sequence
    w = max(50, min(2000, int(window_size)))
    st = max(1, min(100, int(step)))
    if len(seq) < w:
        return []

    raw_windows: list[tuple[int, int, float, float]] = []
    for i in range(0, len(seq) - w + 1, st):
        sub = seq[i : i + w]
        c_cnt = sub.count("C")
        g_cnt = sub.count("G")
        gc_frac = (c_cnt + g_cnt) / w
        if gc_frac < min_gc:
            continue
        cg_cnt = sub.count("CG")
        denom = c_cnt * g_cnt
        obs_exp = (cg_cnt * w) / denom if denom > 0 else 0.0
        if obs_exp >= min_obs_exp:
            raw_windows.append((i, i + w, gc_frac, obs_exp))

    if not raw_windows:
        return []

    # Merge overlapping/adjacent passing windows
    merged: list[dict[str, Any]] = []
    cur_s, cur_e, _, _ = raw_windows[0]
    for s, e, _, _ in raw_windows[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            seg = seq[cur_s:cur_e]
            seg_len = len(seg)
            c_cnt = seg.count("C")
            g_cnt = seg.count("G")
            gc_pct = round(100.0 * (c_cnt + g_cnt) / seg_len, 2)
            cg_cnt = seg.count("CG")
            oe = round((cg_cnt * seg_len) / (c_cnt * g_cnt), 3) if (c_cnt * g_cnt) > 0 else 0.0
            merged.append({
                "start": cur_s + 1,
                "end": cur_e,
                "length": seg_len,
                "gc_percent": gc_pct,
                "obs_exp_cpg": oe,
                "cpg_dinucleotides": cg_cnt,
                "method": "gardiner_garden_style_heuristic",
            })
            cur_s, cur_e = s, e

    seg = seq[cur_s:cur_e]
    seg_len = len(seg)
    c_cnt = seg.count("C")
    g_cnt = seg.count("G")
    gc_pct = round(100.0 * (c_cnt + g_cnt) / seg_len, 2)
    cg_cnt = seg.count("CG")
    oe = round((cg_cnt * seg_len) / (c_cnt * g_cnt), 3) if (c_cnt * g_cnt) > 0 else 0.0
    merged.append({
        "start": cur_s + 1,
        "end": cur_e,
        "length": seg_len,
        "gc_percent": gc_pct,
        "obs_exp_cpg": oe,
        "cpg_dinucleotides": cg_cnt,
        "method": "gardiner_garden_style_heuristic",
    })
    return merged


def scan_tandem_repeats(
    sequence: str,
    min_homopolymer: int = 5,
    min_repeat_units: int = 3,
    max_results: int = 200,
) -> list[dict[str, Any]]:
    """Detect homopolymers and simple tandem repeats (period 2-4 bp)."""
    results: list[dict[str, Any]] = []
    min_hp = max(4, min(30, int(min_homopolymer)))
    min_units = max(2, min(20, int(min_repeat_units)))
    n = len(sequence)

    # Homopolymers
    hp_re = re.compile(rf"([ACGT])\1{{{min_hp - 1},}}")
    for m in hp_re.finditer(sequence):
        if len(results) >= max_results:
            return results
        results.append({
            "type": "homopolymer",
            "unit": m.group(1),
            "period": 1,
            "copies": len(m.group(0)),
            "start": m.start() + 1,
            "end": m.end(),
            "length": len(m.group(0)),
            "sequence": m.group(0),
        })

    # Simple tandem repeats (period 2..4), skipping pure homopolymers
    i = 0
    while i < n and len(results) < max_results:
        best: Optional[dict[str, Any]] = None
        for period in (2, 3, 4):
            if i + period * min_units > n:
                continue
            unit = sequence[i : i + period]
            if "N" in unit or len(set(unit)) == 1:
                continue
            copies = 1
            while i + (copies + 1) * period <= n and sequence[i + copies * period : i + (copies + 1) * period] == unit:
                copies += 1
            if copies >= min_units:
                span = copies * period
                if best is None or span > best["length"]:
                    best = {
                        "type": f"str_{period}mer",
                        "unit": unit,
                        "period": period,
                        "copies": copies,
                        "start": i + 1,
                        "end": i + span,
                        "length": span,
                        "sequence": sequence[i : i + span],
                    }
        if best is not None:
            results.append(best)
            i += best["length"]
        else:
            i += 1

    results.sort(key=lambda r: (r["start"], -r["length"]))
    return results[:max_results]


def scan_dna_motifs(
    sequence: str,
    pattern: Optional[str] = None,
    mode: str = "iupac",
    preset_ids: Optional[list[str]] = None,
    include_reverse_strand: bool = True,
    include_cpg: bool = True,
    include_repeats: bool = True,
    cpg_window: int = 200,
    min_homopolymer: int = 5,
    max_matches_per_query: int = MAX_MATCHES_PER_QUERY,
) -> dict[str, Any]:
    """Run DNA Motif Laboratory scan across custom query, presets, CpG islands, and repeats."""
    seq = _normalize_dna(sequence)
    total_len = len(seq)
    rc_seq = reverse_complement(seq) if include_reverse_strand else ""
    max_hits = max(1, min(MAX_MATCHES_PER_QUERY, int(max_matches_per_query)))

    queries: list[tuple[str, Optional[str], str, str]] = []
    if pattern and pattern.strip():
        queries.append((pattern.strip(), None, pattern.strip(), mode))
    for pid in (preset_ids or []):
        preset = _PRESET_BY_ID.get(pid)
        if not preset:
            raise ValueError(f"Unknown DNA motif preset '{pid}'.")
        queries.append((preset["name"], preset["id"], preset["pattern"], preset["mode"]))

    if not queries and not include_cpg and not include_repeats:
        raise ValueError("Provide a motif pattern, preset_ids, or enable CpG/repeat scans.")

    all_hits: list[dict[str, Any]] = []
    query_summaries: list[dict[str, Any]] = []
    any_truncated = False

    for label, pid, pat, qmode in queries:
        compiled, regex_used = _compile_pattern(pat, qmode)
        fwd_hits, fwd_trunc = _search_strand(seq, compiled, "+", total_len, label, pid, max_hits)
        rev_hits: list[dict[str, Any]] = []
        rev_trunc = False
        if include_reverse_strand:
            remaining = max(0, max_hits - len(fwd_hits))
            if remaining > 0:
                rev_hits, rev_trunc = _search_strand(rc_seq, compiled, "-", total_len, label, pid, remaining)
            else:
                rev_trunc = True
        combined = fwd_hits + rev_hits
        combined.sort(key=lambda h: (h["start"], h["strand"]))
        all_hits.extend(combined)
        trunc = fwd_trunc or rev_trunc
        if trunc:
            any_truncated = True
        query_summaries.append({
            "label": label,
            "preset_id": pid,
            "pattern": pat,
            "mode": qmode,
            "regex_used": regex_used,
            "forward_count": len(fwd_hits),
            "reverse_count": len(rev_hits),
            "total_count": len(combined),
            "truncated": trunc,
        })

    all_hits.sort(key=lambda h: (h["start"], h["strand"], h["label"]))

    cpg_islands = scan_cpg_islands(seq, window_size=cpg_window) if include_cpg else []
    repeats = scan_tandem_repeats(seq, min_homopolymer=min_homopolymer) if include_repeats else []

    return {
        "schema_version": "1.0",
        "evidence_type": "curated_educational",
        "cpg_method": "gardiner_garden_style_heuristic",
        "disclaimer": (
            "Sequence-pattern and heuristic window matches only. "
            "Not experimental evidence of promoter activity, TF binding, methylation, or translation initiation."
        ),
        "sequence_length": total_len,
        "include_reverse_strand": include_reverse_strand,
        "query_summaries": query_summaries,
        "hits": all_hits,
        "hit_count": len(all_hits),
        "truncated": any_truncated,
        "cpg_islands": cpg_islands,
        "cpg_island_count": len(cpg_islands),
        "tandem_repeats": repeats,
        "repeat_count": len(repeats),
    }
