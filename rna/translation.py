"""RNA -> protein translation and aligned codon-track construction.

Reuses protein.translator.translate_codon and
protein.codon_table.get_codon_info directly so there is a single
authoritative genetic code table across SUTRA (NCBI Translation Table 1).

DOCUMENTED POLICIES:
    - Only the standard genetic code (NCBI Translation Table 1) is used.
    - Reading frames 1, 2, or 3 map to offsets 0, 1, or 2 from the 5' end.
    - Trailing 1-2 leftover bases that do not form a complete triplet are
      excluded from translation and explicitly reported in `partial_codon`.
    - Codons containing any IUPAC ambiguous base translate to 'X'.
    - Stop codon policy:
        * When `stop_at_first_stop=True` (default), translation halts at
          the first stop codon (UAA, UAG, UGA). The '*' symbol is excluded
          when `include_stop=False` (default) and appended when
          `include_stop=True`.
        * When `stop_at_first_stop=False`, all complete codons are
          translated in full and stop codons are represented as '*' to
          preserve 1-to-1 codon-to-residue alignment.
"""

from itertools import product

from core.sequence import IUPAC_AMBIGUOUS_CODES
from protein.codon_table import get_amino_acid_info, get_codon_info
from protein.genetic_codes import get_genetic_code, get_genetic_code_label, translate_codon_with_table
from protein.translator import translate_codon
from rna.sequence import VALID_RNA_CHARACTERS, normalize_rna_string

GENETIC_CODE_LABEL = "NCBI Translation Table 1 (Standard)"

_IUPAC_RNA_EXPANSION: dict[str, str] = {
    "A": "A",
    "C": "C",
    "G": "G",
    "U": "U",
    "R": "AG",
    "Y": "CU",
    "S": "CG",
    "W": "AU",
    "K": "GU",
    "M": "AC",
    "B": "CGU",
    "D": "AGU",
    "H": "ACU",
    "V": "ACG",
    "N": "ACGU",
}


def resolve_ambiguous_rna_codon(codon: str, genetic_code: int = 1) -> dict:
    """Expand an ambiguous IUPAC RNA codon into all possible unambiguous codons & AAs."""
    cleaned = codon.upper().replace("T", "U")
    pools = [_IUPAC_RNA_EXPANSION.get(b, b) for b in cleaned]
    possible_codons = sorted("".join(chars) for chars in product(*pools))
    aa_codes_set: set[str] = set()
    for c in possible_codons:
        aa_codes_set.add(translate_rna_codon(c, genetic_code=genetic_code))
    possible_aas = sorted(aa_codes_set)
    possible_names: list[str] = []
    for code in possible_aas:
        if code == "*":
            possible_names.append("Stop")
        else:
            info = get_amino_acid_info(code)
            possible_names.append(info["name"] if info and info.get("name") else code)

    single = len(possible_aas) == 1
    resolved_aa = possible_aas[0] if single else None
    if single:
        note = f"All {len(possible_codons)} IUPAC expansions encode {resolved_aa} ({possible_names[0]})."
    else:
        pairs = ", ".join(f"{c} ({n})" for c, n in zip(possible_aas, possible_names))
        note = f"Ambiguous across {len(possible_codons)} possible codons: {pairs}."
    return {
        "rna_codon": cleaned,
        "dna_codon": cleaned.replace("U", "T"),
        "possible_codons": possible_codons,
        "possible_amino_acids": possible_aas,
        "possible_amino_acid_names": possible_names,
        "resolves_to_single_aa": single,
        "resolved_amino_acid": resolved_aa,
        "note": note,
    }


def translate_rna_codon(codon: str, genetic_code: int = 1) -> str:
    """Translate a single 3-base RNA codon via protein.translator / genetic_codes.

    Returns '*' for stop codons and 'X' for codons containing any IUPAC
    ambiguity code. Defaults to NCBI Table 1 (Standard).

    Raises:
        ValueError: If length != 3, invalid genetic code, or if any character
            is not a valid IUPAC RNA base (e.g. DNA 'T', digits, symbols).
    """
    get_genetic_code(genetic_code)
    cleaned = codon.upper()
    if len(cleaned) != 3:
        raise ValueError(
            f"RNA codon must be exactly 3 bases, got '{codon}' ({len(cleaned)} bases)."
        )

    invalid = sorted({b for b in cleaned if b not in VALID_RNA_CHARACTERS})
    if invalid:
        hint = " (Use 'U' instead of 'T' for RNA codons.)" if "T" in invalid else ""
        raise ValueError(
            f"Invalid RNA codon character(s) in '{codon}': {', '.join(invalid)}.{hint}"
        )

    dna_codon = cleaned.replace("U", "T")
    if genetic_code == 1:
        return translate_codon(dna_codon)
    return translate_codon_with_table(dna_codon, genetic_code=genetic_code)


def translate_rna(
    rna_seq: str,
    reading_frame: int = 1,
    include_stop: bool = False,
    stop_at_first_stop: bool = True,
    genetic_code: int = 1,
) -> dict:
    """Translate an RNA sequence to protein with explicit codon accounting.

    Args:
        rna_seq: Input RNA sequence string (case-insensitive).
        reading_frame: 1, 2, or 3 (offset 0, 1, or 2 from 5' end).
        include_stop: If True and stop_at_first_stop=True, append '*' to
            the protein string when a stop codon terminates translation.
        stop_at_first_stop: If True (default), halt at the first stop
            codon. If False, continue translating through internal stop
            codons (emitting '*' to keep codon alignment intact).

    Returns:
        Dict with protein sequence, codon counts, stop metadata,
        leading skipped bases, and any trailing partial codon.
    """
    if reading_frame not in (1, 2, 3):
        raise ValueError(f"Reading frame must be 1, 2, or 3, got {reading_frame}.")
    code_label = get_genetic_code_label(genetic_code)

    normalized = normalize_rna_string(rna_seq)
    invalid = sorted({b for b in normalized if b not in VALID_RNA_CHARACTERS})
    if invalid:
        hint = " (RNA uses 'U' instead of 'T'.)" if "T" in invalid else ""
        raise ValueError(
            f"Invalid RNA character(s) for translation: {', '.join(invalid)}.{hint}"
        )

    offset = reading_frame - 1
    leading_skipped = normalized[:offset]
    usable = normalized[offset:]

    complete_triplet_count = len(usable) // 3
    usable_triplet_len = complete_triplet_count * 3
    partial_codon = usable[usable_triplet_len:]

    protein_chars: list[str] = []
    terminated_at_stop = False
    stop_codon_index: int | None = None
    stop_codon: str | None = None
    ambiguous_codon_count = 0
    ambiguous_codons: list[dict] = []
    codons_translated = 0

    for idx in range(complete_triplet_count):
        codon = usable[idx * 3:(idx * 3) + 3]
        aa = translate_rna_codon(codon, genetic_code=genetic_code)
        codons_translated += 1

        if any(b in IUPAC_AMBIGUOUS_CODES for b in codon):
            ambiguous_codon_count += 1
            resolved = resolve_ambiguous_rna_codon(codon, genetic_code=genetic_code)
            ambiguous_codons.append({
                "codon_index": idx + 1,
                "nt_start": offset + idx * 3 + 1,
                "nt_end": offset + idx * 3 + 3,
                **resolved,
            })

        if aa == "*":
            if not terminated_at_stop:
                terminated_at_stop = True
                stop_codon_index = idx + 1  # 1-based codon index
                stop_codon = codon
            if stop_at_first_stop:
                if include_stop:
                    protein_chars.append("*")
                break
            protein_chars.append("*")
        else:
            protein_chars.append(aa)

    protein_str = "".join(protein_chars)
    aa_length_excl_stop = sum(1 for ch in protein_str if ch != "*")

    return {
        "protein_sequence": protein_str,
        "amino_acid_length": aa_length_excl_stop,
        "reading_frame": reading_frame,
        "leading_skipped_bases": leading_skipped,
        "total_complete_codons": complete_triplet_count,
        "complete_codons_translated": codons_translated,
        "partial_codon": partial_codon,
        "partial_codon_length": len(partial_codon),
        "terminated_at_stop": terminated_at_stop,
        "stop_codon_index": stop_codon_index,
        "stop_codon": stop_codon,
        "ambiguous_codon_count": ambiguous_codon_count,
        "ambiguous_codons": ambiguous_codons,
        "include_stop": include_stop,
        "stop_at_first_stop": stop_at_first_stop,
        "genetic_code_id": genetic_code,
        "genetic_code": code_label,
    }


def align_central_dogma_codons(
    dna_coding_seq: str,
    rna_seq: str,
    reading_frame: int = 1,
    stop_at_first_stop: bool = True,
    genetic_code: int = 1,
) -> list[dict]:
    """Build codon-by-codon aligned DNA -> mRNA -> Protein records.

    Coordinates `nt_start` and `nt_end` are 1-based inclusive relative
    to the 5'->3' coding DNA / mRNA sequence supplied to this function.

    Reuses protein.codon_table.get_codon_info() for biochemical metadata
    on unambiguous codons, and marks ambiguous codons explicitly as 'X'.
    """
    if reading_frame not in (1, 2, 3):
        raise ValueError(f"Reading frame must be 1, 2, or 3, got {reading_frame}.")
    code_label = get_genetic_code_label(genetic_code)

    dna_clean = "".join(dna_coding_seq.upper().split())
    rna_clean = normalize_rna_string(rna_seq)

    if len(dna_clean) != len(rna_clean):
        raise ValueError(
            f"Coding DNA length ({len(dna_clean)}) must equal mRNA length ({len(rna_clean)})."
        )

    offset = reading_frame - 1
    aligned: list[dict] = []
    seen_stop = False

    for idx, pos in enumerate(range(offset, len(rna_clean) - 2, 3)):
        dna_codon = dna_clean[pos:pos + 3]
        rna_codon = rna_clean[pos:pos + 3]
        is_ambiguous = any(b in IUPAC_AMBIGUOUS_CODES for b in rna_codon)

        possible_codons: list[str] | None = None
        possible_amino_acids: list[str] | None = None
        possible_amino_acid_names: list[str] | None = None
        resolves_to_single_aa = False
        resolved_amino_acid: str | None = None

        if is_ambiguous:
            resolved = resolve_ambiguous_rna_codon(rna_codon, genetic_code=genetic_code)
            possible_codons = resolved["possible_codons"]
            possible_amino_acids = resolved["possible_amino_acids"]
            possible_amino_acid_names = resolved["possible_amino_acid_names"]
            resolves_to_single_aa = resolved["resolves_to_single_aa"]
            resolved_amino_acid = resolved["resolved_amino_acid"]
            aa_code = "X"
            aa_code3 = "Unk"
            if resolves_to_single_aa and resolved_amino_acid:
                aa_name = f"Ambiguous (possible: {resolved_amino_acid} / {possible_amino_acid_names[0]})"
            else:
                aa_name = f"Ambiguous (possible: {', '.join(possible_amino_acids)})"
            chem_group = "ambiguous"
            chem_label = "Ambiguous IUPAC Base"
            is_start = False
            is_stop = False
            stop_name = None
            degeneracy = 0
        else:
            info = get_codon_info(rna_codon)
            if info is None:
                aa_code = "X"
                aa_code3 = "Unk"
                aa_name = "Unknown"
                chem_group = "ambiguous"
                chem_label = "Unknown"
                is_start = False
                is_stop = False
                stop_name = None
                degeneracy = 0
            else:
                tbl = get_genetic_code(genetic_code)
                if genetic_code != 1:
                    dna_c = rna_codon.replace("U", "T")
                    aa_code = translate_codon_with_table(dna_c, genetic_code=genetic_code)
                    if aa_code == "*":
                        aa_code3 = "Stop"
                        aa_name = "Stop"
                        chem_group = "stop"
                        chem_label = "Termination Signal"
                        is_start = False
                        is_stop = True
                        stop_name = f"Stop (Table {genetic_code})"
                        degeneracy = sum(1 for v in tbl.codon_map.values() if v == "*")
                    else:
                        aa_info = get_amino_acid_info(aa_code) or {}
                        aa_code3 = aa_info.get("code_3", aa_code)
                        aa_name = aa_info.get("name", aa_code)
                        chem_group = aa_info.get("chemical_group", "nonpolar_aliphatic")
                        chem_label = aa_info.get("chemical_group_label", "")
                        is_start = dna_c in tbl.start_codons
                        is_stop = False
                        stop_name = None
                        degeneracy = sum(1 for v in tbl.codon_map.values() if v == aa_code)
                else:
                    aa_code = info["amino_acid_code"]
                    aa_code3 = info["amino_acid_code3"]
                    aa_name = info["amino_acid_name"]
                    chem_group = info["chemical_group"]
                    chem_label = info["chemical_group_label"]
                    is_start = info["is_start"]
                    is_stop = info["is_stop"]
                    stop_name = info["stop_name"]
                    degeneracy = info["degeneracy"]

        beyond_stop = seen_stop and stop_at_first_stop
        if is_stop and not seen_stop:
            seen_stop = True

        aligned.append({
            "codon_index": idx + 1,
            "nt_start": pos + 1,      # 1-based inclusive
            "nt_end": pos + 3,        # 1-based inclusive
            "dna_codon": dna_codon,
            "rna_codon": rna_codon,
            "amino_acid_code": aa_code,
            "amino_acid_code3": aa_code3,
            "amino_acid_name": aa_name,
            "chemical_group": chem_group,
            "chemical_group_label": chem_label,
            "is_start": is_start,
            "is_stop": is_stop,
            "stop_name": stop_name,
            "degeneracy": degeneracy,
            "is_ambiguous": is_ambiguous,
            "possible_codons": possible_codons,
            "possible_amino_acids": possible_amino_acids,
            "possible_amino_acid_names": possible_amino_acid_names,
            "resolves_to_single_aa": resolves_to_single_aa,
            "resolved_amino_acid": resolved_amino_acid,
            "beyond_stop": beyond_stop,
        })

    return aligned
