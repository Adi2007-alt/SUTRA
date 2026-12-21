"""Non-coding RNA (ncRNA) conceptual reference catalog and sequence heuristic analyzer.

Pure-Python module with zero web-framework imports.
Stem-loop hairpin scanning checks exact Watson-Crick (A-U, G-C) and wobble (G-U)
pairing and is explicitly labeled ``"heuristic_hairpin_scan"`` — NOT
thermodynamic MFE folding (e.g., ViennaRNA/RNAfold).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from protein.genetic_codes import get_genetic_code_label, translate_codon_with_table

EVIDENCE_TYPE = "heuristic_hairpin_scan"

_VALID_RNA_PAIRS = frozenset({
    ("A", "U"), ("U", "A"),
    ("G", "C"), ("C", "G"),
    ("G", "U"), ("U", "G"),  # wobble pair
})
_WC_COMP = {"A": "U", "U": "A", "G": "C", "C": "G"}

NCRNA_CATALOG: list[dict] = [
    {
        "id": "mRNA",
        "name": "Messenger RNA (mRNA)",
        "category": "coding",
        "typical_length": "hundreds to tens of thousands nt",
        "role": "Carries protein-coding instructions from DNA to ribosomes for translation.",
        "example_note": "Processed with 5' cap, spliced exons, and 3' poly-A tail in eukaryotes.",
        "evidence_type": "curated_educational",
    },
    {
        "id": "tRNA",
        "name": "Transfer RNA (tRNA)",
        "category": "non_coding",
        "typical_length": "73–93 nt",
        "role": "Adaptor molecule pairing a 3-nt anticodon to mRNA codons while delivering its cognate amino acid.",
        "example_note": "Classic cloverleaf secondary structure and L-shaped 3D fold (e.g., PDB 1EHZ).",
        "evidence_type": "curated_educational",
    },
    {
        "id": "rRNA",
        "name": "Ribosomal RNA (rRNA)",
        "category": "non_coding",
        "typical_length": "120–5,000 nt",
        "role": "Forms the structural scaffold and catalytic peptidyl-transferase core of ribosomes (70S / 80S).",
        "example_note": "Makes up ~80% of total cellular RNA by mass.",
        "evidence_type": "curated_educational",
    },
    {
        "id": "miRNA",
        "name": "MicroRNA (miRNA)",
        "category": "non_coding",
        "typical_length": "~20–24 nt (mature)",
        "role": "Short regulatory RNA processed from a hairpin precursor that guides RISC to modulate target mRNA stability/translation.",
        "example_note": "Partial complementarity (seed region) directs post-transcriptional regulation.",
        "evidence_type": "curated_educational",
    },
    {
        "id": "lncRNA",
        "name": "Long Non-Coding RNA (lncRNA)",
        "category": "non_coding",
        "typical_length": ">200 nt",
        "role": "Diverse regulatory transcripts involved in chromatin remodeling, transcription, nuclear bodies, and splicing.",
        "example_note": "Often capped, spliced, and polyadenylated like mRNAs but without a canonical long ORF.",
        "evidence_type": "curated_educational",
    },
    {
        "id": "snRNA",
        "name": "Small Nuclear RNA (snRNA)",
        "category": "non_coding",
        "typical_length": "~100–200 nt",
        "role": "Core RNA components (U1, U2, U4, U5, U6) of the spliceosome recognizing splice junctions.",
        "example_note": "U1 snRNA base-pairs conceptually with the 5' GU donor region.",
        "evidence_type": "curated_educational",
    },
    {
        "id": "snoRNA",
        "name": "Small Nucleolar RNA (snoRNA)",
        "category": "non_coding",
        "typical_length": "~60–300 nt",
        "role": "Guides chemical modifications (2'-O-methylation, pseudouridylation) of rRNA and other RNAs in the nucleolus.",
        "example_note": "Box C/D and Box H/ACA structural classes.",
        "evidence_type": "curated_educational",
    },
]


def list_ncrna_catalog() -> list[dict]:
    return [dict(item) for item in NCRNA_CATALOG]


def _normalize_rna(raw: str) -> str:
    cleaned = "".join((raw or "").upper().split())
    if cleaned.startswith(">"):
        lines = [ln.strip() for ln in (raw or "").splitlines() if ln.strip()]
        cleaned = "".join(ln.upper() for ln in lines[1:] if not ln.startswith(">"))
    if not cleaned:
        raise ValueError("RNA sequence is empty.")
    # Convert DNA T -> U if user pastes DNA
    converted = False
    if "T" in cleaned:
        cleaned = cleaned.replace("T", "U")
        converted = True
    invalid = sorted({b for b in cleaned if b not in {"A", "U", "G", "C", "N"}})
    if invalid:
        raise ValueError(f"Invalid RNA base(s): {', '.join(invalid)}. Allowed: A, U, G, C, N (DNA T is converted to U).")
    return cleaned


def scan_hairpin_candidates(
    rna_seq: str,
    min_stem: int = 4,
    min_loop: int = 3,
    max_loop: int = 12,
) -> list[dict]:
    """Find candidate stem-loop hairpins using Watson-Crick + G-U wobble pairing."""
    n = len(rna_seq)
    candidates: list[dict] = []
    seen_spans: set[tuple[int, int]] = set()

    for left_end in range(min_stem - 1, n - min_loop - min_stem):
        for loop_len in range(min_loop, max_loop + 1):
            right_start = left_end + 1 + loop_len
            if right_start + min_stem > n:
                break
            stem_len = 0
            wobbles = 0
            while (
                left_end - stem_len >= 0
                and right_start + stem_len < n
                and (rna_seq[left_end - stem_len], rna_seq[right_start + stem_len]) in _VALID_RNA_PAIRS
            ):
                pair = (rna_seq[left_end - stem_len], rna_seq[right_start + stem_len])
                if pair in (("G", "U"), ("U", "G")):
                    wobbles += 1
                stem_len += 1
            if stem_len >= min_stem:
                s = left_end - stem_len + 1
                e = right_start + stem_len - 1
                span = (s, e)
                if span in seen_spans:
                    continue
                seen_spans.add(span)
                candidates.append({
                    "start_1based": s + 1,
                    "end_1based": e + 1,
                    "stem_length": stem_len,
                    "loop_length": loop_len,
                    "wobble_gu_pairs": wobbles,
                    "stem_left_5to3": rna_seq[s : left_end + 1],
                    "loop_seq": rna_seq[left_end + 1 : right_start],
                    "stem_right_5to3": rna_seq[right_start : e + 1],
                    "dot_bracket": "(" * stem_len + "." * loop_len + ")" * stem_len,
                })

    candidates.sort(key=lambda c: (-c["stem_length"], c["wobble_gu_pairs"], c["start_1based"]))
    return candidates[:15]


def lookup_trna_anticodon(anticodon_5to3: str, genetic_code: int = 1) -> dict:
    """Resolve a 5'->3' tRNA anticodon to its antiparallel Watson-Crick mRNA codon."""
    ac = "".join((anticodon_5to3 or "").upper().split()).replace("T", "U")
    if len(ac) != 3 or any(b not in _WC_COMP for b in ac):
        raise ValueError("Anticodon must be exactly 3 bases (A, U, G, C).")
    # Antiparallel reverse complement: 5'-anticodon-3' pairs with 5'-codon-3'
    codon_rna = "".join(_WC_COMP[b] for b in ac[::-1])
    codon_dna = codon_rna.replace("U", "T")
    aa = translate_codon_with_table(codon_dna, genetic_code=genetic_code)
    return {
        "anticodon_5to3": ac,
        "anticodon_3to5": ac[::-1],
        "matched_mrna_codon_5to3": codon_rna,
        "matched_dna_codon_5to3": codon_dna,
        "amino_acid": aa,
        "genetic_code": genetic_code,
        "genetic_code_label": get_genetic_code_label(genetic_code),
        "note": "Exact Watson-Crick antiparallel match (does not enumerate modified bases such as inosine/wobble positions).",
    }


def analyze_ncrna(
    rna_sequence: str,
    anticodon: Optional[str] = None,
    genetic_code: int = 1,
    min_stem: int = 4,
    sequence_id: str = "NCRNA_SEQ",
) -> dict:
    """Run sequence composition, heuristic hairpin/wobble scan, and optional tRNA anticodon lookup."""
    rna = _normalize_rna(rna_sequence)
    n = len(rna)
    counts = {b: rna.count(b) for b in ("A", "U", "G", "C", "N")}
    unambig = n - counts["N"]
    gc_pct = round(((counts["G"] + counts["C"]) / unambig) * 100.0, 2) if unambig else 0.0
    hairpins = scan_hairpin_candidates(rna, min_stem=max(3, min(12, int(min_stem))))

    ac_info = None
    if anticodon and anticodon.strip():
        ac_info = lookup_trna_anticodon(anticodon, genetic_code=genetic_code)

    return {
        "schema_version": "1.0",
        "module": "rna.ncrna",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": EVIDENCE_TYPE,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "sequence_id": sequence_id,
        "input_sha256": hashlib.sha256(rna.encode("utf-8")).hexdigest(),
        "sequence": rna,
        "length_nt": n,
        "base_counts": counts,
        "gc_percent": gc_pct,
        "hairpin_count": len(hairpins),
        "hairpin_candidates": hairpins,
        "trna_anticodon_lookup": ac_info,
        "catalog_summary": [c["id"] for c in NCRNA_CATALOG],
        "disclaimer": (
            "heuristic_hairpin_scan — not thermodynamic MFE folding. Uses exact Watson-Crick "
            "(A-U, G-C) and G-U wobble pairing heuristics; no nearest-neighbor ΔG energies or ViennaRNA."
        ),
    }
