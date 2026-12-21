"""Multi-genetic-code reference module (NCBI Translation Tables 1, 2, 11).

Pure-Python module extending ``protein.translator.codon_table()`` without
modifying Table 1's existing behavior or outputs.

Supported tables:
    - 1:  The Standard Code (default across SUTRA)
    - 2:  The Vertebrate Mitochondrial Code
          (TGA -> W, AGA -> *, AGG -> *, ATA -> M; alt starts ATT/ATC/ATA/GTG)
    - 11: The Bacterial, Archaeal and Plant Plastid Code
          (standard codon mappings; alt starts TTG/CTG/ATT/ATC/ATA/GTG)
"""

from __future__ import annotations

from dataclasses import dataclass

from core.sequence import IUPAC_AMBIGUOUS_CODES
from protein.translator import STANDARD_BASES, codon_table as _standard_table


@dataclass(frozen=True)
class GeneticCodeTable:
    table_id: int
    name: str
    short_name: str
    codon_map: dict[str, str]
    start_codons: frozenset[str]
    alternative_start_codons: frozenset[str]
    stop_codons: frozenset[str]
    notes: str


_BASE_MAP = _standard_table()

_TABLE_2_MAP = dict(_BASE_MAP)
_TABLE_2_MAP.update({
    "TGA": "W",  # Trp instead of Stop
    "AGA": "*",  # Stop instead of Arg
    "AGG": "*",  # Stop instead of Arg
    "ATA": "M",  # Met instead of Ile
})

_TABLE_11_MAP = dict(_BASE_MAP)  # Identical residue mappings to Table 1

_TABLES: dict[int, GeneticCodeTable] = {
    1: GeneticCodeTable(
        table_id=1,
        name="NCBI Translation Table 1 (Standard)",
        short_name="Standard (1)",
        codon_map=_BASE_MAP,
        start_codons=frozenset({"ATG"}),
        alternative_start_codons=frozenset(),
        stop_codons=frozenset({"TAA", "TAG", "TGA"}),
        notes="Canonical nuclear eukaryotic and default reference translation table.",
    ),
    2: GeneticCodeTable(
        table_id=2,
        name="NCBI Translation Table 2 (Vertebrate Mitochondrial)",
        short_name="Vertebrate Mito (2)",
        codon_map=_TABLE_2_MAP,
        start_codons=frozenset({"ATG", "ATT", "ATC", "ATA", "GTG"}),
        alternative_start_codons=frozenset({"ATT", "ATC", "ATA", "GTG"}),
        stop_codons=frozenset({"TAA", "TAG", "AGA", "AGG"}),
        notes=(
            "Differs from Standard Code at 4 codons: TGA->W (Trp), ATA->M (Met), "
            "AGA->* (Stop), AGG->* (Stop). Alternative starts: ATT, ATC, ATA, GTG."
        ),
    ),
    11: GeneticCodeTable(
        table_id=11,
        name="NCBI Translation Table 11 (Bacterial, Archaeal & Plant Plastid)",
        short_name="Bacterial/Plastid (11)",
        codon_map=_TABLE_11_MAP,
        start_codons=frozenset({"ATG", "GTG", "TTG", "ATT", "ATC", "ATA", "CTG"}),
        alternative_start_codons=frozenset({"GTG", "TTG", "ATT", "ATC", "ATA", "CTG"}),
        stop_codons=frozenset({"TAA", "TAG", "TGA"}),
        notes=(
            "Identical codon-to-amino-acid mappings to Standard Code, with documented "
            "alternative initiation codons (commonly GTG and TTG; also ATT, ATC, ATA, CTG)."
        ),
    ),
}

SUPPORTED_GENETIC_CODES: tuple[int, ...] = tuple(sorted(_TABLES.keys()))


def get_genetic_code(table_id: int = 1) -> GeneticCodeTable:
    """Return the ``GeneticCodeTable`` for NCBI table ID 1, 2, or 11."""
    if isinstance(table_id, bool) or not isinstance(table_id, int) or table_id not in _TABLES:
        valid = ", ".join(str(k) for k in SUPPORTED_GENETIC_CODES)
        raise ValueError(
            f"Unsupported genetic code table '{table_id}'. Supported NCBI tables: {valid}."
        )
    return _TABLES[table_id]


def get_genetic_code_label(table_id: int = 1) -> str:
    return get_genetic_code(table_id).name


def get_stop_codons(table_id: int = 1, rna: bool = False) -> frozenset[str]:
    stops = get_genetic_code(table_id).stop_codons
    if rna:
        return frozenset(c.replace("T", "U") for c in stops)
    return stops


def get_start_codons(table_id: int = 1, rna: bool = False) -> frozenset[str]:
    starts = get_genetic_code(table_id).start_codons
    if rna:
        return frozenset(c.replace("T", "U") for c in starts)
    return starts


def list_genetic_codes() -> list[dict]:
    """Return JSON-serializable metadata for all supported NCBI genetic codes."""
    result: list[dict] = []
    for tid in SUPPORTED_GENETIC_CODES:
        tbl = _TABLES[tid]
        diffs: list[dict] = []
        for codon in sorted(_BASE_MAP.keys()):
            if tbl.codon_map[codon] != _BASE_MAP[codon]:
                diffs.append({
                    "dna_codon": codon,
                    "rna_codon": codon.replace("T", "U"),
                    "standard_aa": _BASE_MAP[codon],
                    "table_aa": tbl.codon_map[codon],
                })
        result.append({
            "table_id": tbl.table_id,
            "name": tbl.name,
            "short_name": tbl.short_name,
            "stop_codons_dna": sorted(tbl.stop_codons),
            "stop_codons_rna": sorted(c.replace("T", "U") for c in tbl.stop_codons),
            "alternative_start_codons_dna": sorted(tbl.alternative_start_codons),
            "differences_from_standard": diffs,
            "notes": tbl.notes,
        })
    return result


def translate_codon_with_table(codon: str, genetic_code: int = 1) -> str:
    """Translate a 3-base DNA or RNA codon using the specified NCBI table."""
    tbl = get_genetic_code(genetic_code)
    cleaned = (codon or "").upper().replace("U", "T")
    if len(cleaned) != 3:
        raise ValueError(f"Codon must be exactly 3 bases, got '{codon}' ({len(cleaned)} bases).")
    if any(b in IUPAC_AMBIGUOUS_CODES for b in cleaned) or not all(b in STANDARD_BASES for b in cleaned):
        return "X"
    return tbl.codon_map[cleaned]


def translate_dna_with_table(sequence: str, genetic_code: int = 1, include_stop: bool = False) -> str:
    """Translate a DNA sequence using the specified NCBI genetic code table."""
    get_genetic_code(genetic_code)  # validate upfront
    seq = (sequence or "").upper()
    protein_chars: list[str] = []
    for i in range(0, len(seq) - 2, 3):
        aa = translate_codon_with_table(seq[i:i + 3], genetic_code=genetic_code)
        if aa == "*":
            if include_stop:
                protein_chars.append("*")
            break
        protein_chars.append(aa)
    return "".join(protein_chars)
