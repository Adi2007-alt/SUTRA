"""Restriction enzyme digest simulator and conceptual virtual agarose gel model.

Pure Python, zero web-framework imports.
Includes 24 classic Type II restriction enzymes with IUPAC-aware matching,
linear and circular topologies, methylation sensitivity caveats, and a
log-size virtual gel migration estimate honestly tagged
``conceptual_gel_estimate``.
"""

from __future__ import annotations

import math
import re
from typing import Any

IUPAC_REGEX = {
    "A": "A", "C": "C", "G": "G", "T": "T",
    "R": "[AG]", "Y": "[CT]", "S": "[GC]", "W": "[AT]",
    "K": "[GT]", "M": "[AC]", "B": "[CGT]", "D": "[AGT]",
    "H": "[ACT]", "V": "[ACG]", "N": "[ACGT]",
}

# Curated catalog: cut_top is offset from site start (5'->3' top strand),
# cut_bot is offset on top strand index where bottom strand is nicked.
RESTRICTION_ENZYMES: dict[str, dict[str, Any]] = {
    "EcoRI":   {"site": "GAATTC",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Blocked by overlapping CpG/Dam? No Dam; sensitive to some CpG/m6A in AATT."},
    "BamHI":   {"site": "GGATCC",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Not blocked by Dam/Dcm; sensitive to overlapping CpG at internal C."},
    "HindIII": {"site": "AAGCTT",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Sensitive to overlapping A-methylation (not standard Dam)."},
    "XbaI":    {"site": "TCTAGA",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Blocked by overlapping Dam methylation (GATC flanking TCTAGA)."},
    "SpeI":    {"site": "ACTAGT",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Generally insensitive to Dam/Dcm."},
    "PstI":    {"site": "CTGCAG",   "cut_top": 5, "cut_bot": 1, "overhang": "3' sticky", "methylation": "Sensitive to CpG methylation at C5; insensitive to Dam/Dcm."},
    "SalI":    {"site": "GTCGAC",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Blocked by CpG methylation (CG inside site)."},
    "KpnI":    {"site": "GGTACC",   "cut_top": 5, "cut_bot": 1, "overhang": "3' sticky", "methylation": "Insensitive to Dam/Dcm."},
    "SacI":    {"site": "GAGCTC",   "cut_top": 5, "cut_bot": 1, "overhang": "3' sticky", "methylation": "Insensitive to Dam/Dcm."},
    "NotI":    {"site": "GCGGCCGC", "cut_top": 2, "cut_bot": 6, "overhang": "5' sticky", "methylation": "Blocked by CpG methylation (two CpGs inside 8-bp site)."},
    "XhoI":    {"site": "CTCGAG",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Impaired by overlapping CpG methylation."},
    "NcoI":    {"site": "CCATGG",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Insensitive to Dam/Dcm; sensitive to overlapping m5C."},
    "NdeI":    {"site": "CATATG",   "cut_top": 2, "cut_bot": 4, "overhang": "5' sticky", "methylation": "Insensitive to Dam/Dcm."},
    "BglII":   {"site": "AGATCT",   "cut_top": 1, "cut_bot": 5, "overhang": "5' sticky", "methylation": "Insensitive to Dam/Dcm (unlike Sau3AI/BclI)."},
    "SmaI":    {"site": "CCCGGG",   "cut_top": 3, "cut_bot": 3, "overhang": "blunt",     "methylation": "Blocked by CpG methylation (use XmaI as isoschizomer)."},
    "EcoRV":   {"site": "GATATC",   "cut_top": 3, "cut_bot": 3, "overhang": "blunt",     "methylation": "Insensitive to Dam/Dcm."},
    "ClaI":    {"site": "ATCGAT",   "cut_top": 2, "cut_bot": 4, "overhang": "5' sticky", "methylation": "Blocked by overlapping Dam methylation and CpG methylation."},
    "PvuII":   {"site": "CAGCTG",   "cut_top": 3, "cut_bot": 3, "overhang": "blunt",     "methylation": "Sensitive to overlapping CpG methylation."},
    "HaeIII":  {"site": "GGCC",     "cut_top": 2, "cut_bot": 2, "overhang": "blunt",     "methylation": "Impaired by some m5C methylation patterns."},
    "TaqI":    {"site": "TCGA",     "cut_top": 1, "cut_bot": 3, "overhang": "5' sticky", "methylation": "Blocked by overlapping Dam methylation (not CpG)."},
    "MspI":    {"site": "CCGG",     "cut_top": 1, "cut_bot": 3, "overhang": "5' sticky", "methylation": "Insensitive to internal CpG methylation (unlike HpaII)."},
    "AluI":    {"site": "AGCT",     "cut_top": 2, "cut_bot": 2, "overhang": "blunt",     "methylation": "Sensitive to overlapping m5C methylation."},
    "HinfI":   {"site": "GANTC",    "cut_top": 1, "cut_bot": 4, "overhang": "5' sticky", "methylation": "IUPAC degenerate 'N' position; some overlapping CpG sensitivity."},
    "RsaI":    {"site": "GTAC",     "cut_top": 2, "cut_bot": 2, "overhang": "blunt",     "methylation": "Insensitive to Dam/Dcm."},
}

DEFAULT_LADDER_BP = [100, 250, 500, 750, 1000, 1500, 2000, 3000, 5000, 10000]


def _clean_dna(seq: str) -> str:
    clean = re.sub(r"\s+", "", (seq or "").upper()).replace("U", "T")
    if not clean:
        raise ValueError("DNA sequence is empty.")
    if re.search(r"[^ACGTRYSWKMBDHVN]", clean):
        raise ValueError("Sequence contains unsupported non-IUPAC DNA characters.")
    return clean


def _site_to_regex(site: str) -> re.Pattern[str]:
    pat = "".join(IUPAC_REGEX.get(ch, ch) for ch in site.upper())
    return re.compile(f"(?=({pat}))")


def list_restriction_enzymes() -> list[dict[str, Any]]:
    """Return the curated restriction enzyme catalog sorted alphabetically."""
    out = []
    for name in sorted(RESTRICTION_ENZYMES):
        info = RESTRICTION_ENZYMES[name]
        site = info["site"]
        display_site = f"{site[:info['cut_top']]}^{site[info['cut_top']:]}"
        out.append({
            "name": name,
            "recognition_site": site,
            "display_cut": display_site,
            "site_length": len(site),
            "cut_top": info["cut_top"],
            "cut_bot": info["cut_bot"],
            "overhang": info["overhang"],
            "methylation_note": info["methylation"],
        })
    return out


def _estimate_gel_migration(length_bp: int, gel_percent: float = 1.2) -> float:
    """Estimate relative agarose gel migration distance in [0.05, 0.95] (0=well, 1=bottom)."""
    bp = max(10, length_bp)
    # Simple log10 linear band migration model calibrated roughly to 100–10000 bp
    log_min, log_max = math.log10(50), math.log10(12000)
    frac = (log_max - math.log10(bp)) / (log_max - log_min)
    # Higher agarose % retards larger fragments slightly more (conceptual scaling)
    stiffness = 0.85 + 0.12 * max(0.5, min(3.0, gel_percent))
    mig = 0.08 + 0.84 * max(0.0, min(1.0, frac)) ** stiffness
    return round(mig, 4)


def digest_dna(
    sequence: str,
    enzymes: list[str] | None = None,
    *,
    circular: bool = False,
    gel_percent: float = 1.2,
) -> dict[str, Any]:
    """Simulate a single or multi-enzyme restriction digest and virtual agarose gel."""
    seq = _clean_dna(sequence)
    seq_len = len(seq)

    if not enzymes:
        selected = sorted(RESTRICTION_ENZYMES.keys())
    else:
        selected = []
        for e in enzymes:
            # Case-insensitive enzyme lookup
            match = next((k for k in RESTRICTION_ENZYMES if k.lower() == str(e).strip().lower()), None)
            if not match:
                raise ValueError(f"Unknown restriction enzyme '{e}'. Use GET /api/v1/dna/restriction/enzymes for supported list.")
            if match not in selected:
                selected.append(match)

    # Search extended string for circular topology so origin-spanning sites are found
    max_site_len = max(len(RESTRICTION_ENZYMES[e]["site"]) for e in selected)
    search_seq = (seq + seq[: max_site_len - 1]) if circular and seq_len >= max_site_len else seq

    cut_sites: list[dict[str, Any]] = []
    cut_positions_set: set[int] = set()
    enzyme_summary: dict[str, dict[str, Any]] = {}

    for enz in selected:
        info = RESTRICTION_ENZYMES[enz]
        pat = _site_to_regex(info["site"])
        hits = []
        for m in pat.finditer(search_seq):
            start0 = m.start()
            if start0 >= seq_len:
                continue
            cut0 = (start0 + info["cut_top"]) % seq_len if circular else (start0 + info["cut_top"])
            if not circular and (cut0 <= 0 or cut0 >= seq_len):
                continue
            cut_pos_1based = cut0 + 1 if circular else cut0 + 1
            hits.append(cut_pos_1based)
            cut_positions_set.add(cut0)
            cut_sites.append({
                "enzyme": enz,
                "recognition_site": info["site"],
                "site_start_1based": start0 + 1,
                "site_end_1based": ((start0 + len(info["site"]) - 1) % seq_len) + 1 if circular else min(seq_len, start0 + len(info["site"])),
                "cut_position_1based": cut_pos_1based,
                "cut_offset_0based": cut0,
                "overhang": info["overhang"],
                "methylation_note": info["methylation"],
            })
        enzyme_summary[enz] = {
            "cut_count": len(hits),
            "cut_positions_1based": sorted(hits),
            "overhang": info["overhang"],
            "recognition_site": info["site"],
        }

    cut_sites.sort(key=lambda c: (c["cut_offset_0based"], c["enzyme"]))
    cuts_sorted = sorted(cut_positions_set)

    fragments: list[dict[str, Any]] = []
    if not cuts_sorted:
        fragments.append({
            "index": 1,
            "start_1based": 1,
            "end_1based": seq_len,
            "length_bp": seq_len,
            "gel_migration": _estimate_gel_migration(seq_len, gel_percent),
            "wraps_origin": False,
        })
    elif not circular:
        pts = [0, *cuts_sorted, seq_len]
        for i in range(len(pts) - 1):
            st0, en0 = pts[i], pts[i + 1]
            if en0 > st0:
                L = en0 - st0
                fragments.append({
                    "index": len(fragments) + 1,
                    "start_1based": st0 + 1,
                    "end_1based": en0,
                    "length_bp": L,
                    "gel_migration": _estimate_gel_migration(L, gel_percent),
                    "wraps_origin": False,
                })
    else:
        k = len(cuts_sorted)
        for i in range(k):
            st0 = cuts_sorted[i]
            en0 = cuts_sorted[(i + 1) % k]
            if en0 > st0:
                L = en0 - st0
                wraps = False
            else:
                L = (seq_len - st0) + en0
                wraps = True
            fragments.append({
                "index": i + 1,
                "start_1based": st0 + 1,
                "end_1based": en0 if en0 > 0 else seq_len,
                "length_bp": L,
                "gel_migration": _estimate_gel_migration(L, gel_percent),
                "wraps_origin": wraps,
            })

    fragment_sizes_desc = sorted((f["length_bp"] for f in fragments), reverse=True)
    ladder = [
        {"length_bp": bp, "gel_migration": _estimate_gel_migration(bp, gel_percent)}
        for bp in DEFAULT_LADDER_BP
    ]

    return {
        "provenance_tag": "computed",
        "gel_model_tag": "conceptual_gel_estimate",
        "topology": "circular" if circular else "linear",
        "sequence_length_bp": seq_len,
        "enzymes_used": selected,
        "total_cuts": len(cut_sites),
        "unique_cut_positions": len(cuts_sorted),
        "cut_sites": cut_sites,
        "enzyme_summary": enzyme_summary,
        "fragment_count": len(fragments),
        "fragment_sizes_bp_desc": fragment_sizes_desc,
        "fragments": sorted(fragments, key=lambda f: f["length_bp"], reverse=True),
        "virtual_gel": {
            "agarose_percent": gel_percent,
            "ladder": ladder,
            "bands": [
                {"length_bp": f["length_bp"], "gel_migration": f["gel_migration"]}
                for f in sorted(fragments, key=lambda x: x["length_bp"], reverse=True)
            ],
            "note": (
                "Virtual agarose gel positions use a conceptual log10-size migration curve "
                "(conceptual_gel_estimate). Real gels depend on buffer, voltage, dye, supercoiling, "
                "and agarose lot."
            ),
        },
        "methylation_caveat": (
            "In-silico cut prediction assumes unmethylated DNA. Dam, Dcm, and CpG methylation "
            "can block or impair cleavage for sensitive enzymes."
        ),
    }
