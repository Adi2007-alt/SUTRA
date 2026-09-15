"""Standard genetic code and amino acid reference data.

Provides comprehensive, verified biological reference data for all 64 codons
and 20 standard proteinogenic amino acids based on NCBI Translation Table 1
and IUPAC-IUBMB biochemical nomenclature standards.

This module serves as the foundational biological reference layer for codon
exploration, physicochemical protein analysis, and mutation classification.
"""

from dataclasses import dataclass, asdict
from typing import Optional

from protein.translator import _CODON_TABLE, STANDARD_BASES


@dataclass(frozen=True)
class AminoAcidInfo:
    """Biochemical reference metadata for a standard amino acid."""

    code_1: str
    code_3: str
    name: str
    chemical_group: str
    chemical_group_label: str
    molecular_weight: float  # g/mol (average monoisotopic)
    hydropathy: float       # Kyte-Doolittle hydropathy index
    codons: tuple[str, ...]
    degeneracy: int
    notes: str


# Authoritative reference table for the 20 standard amino acids.
# Molecular weights and hydropathy values follow IUPAC / Kyte-Doolittle (1982) standards.
_AMINO_ACID_DATA: dict[str, AminoAcidInfo] = {
    "A": AminoAcidInfo(
        code_1="A",
        code_3="Ala",
        name="Alanine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Non-polar Aliphatic",
        molecular_weight=89.09,
        hydropathy=1.8,
        codons=("GCT", "GCC", "GCA", "GCG"),
        degeneracy=4,
        notes="Hydrophobic methyl side chain; common in alpha helices.",
    ),
    "R": AminoAcidInfo(
        code_1="R",
        code_3="Arg",
        name="Arginine",
        chemical_group="basic",
        chemical_group_label="Positively Charged (Basic)",
        molecular_weight=174.20,
        hydropathy=-4.5,
        codons=("CGT", "CGC", "CGA", "CGG", "AGA", "AGG"),
        degeneracy=6,
        notes="Positively charged guanidinium group; highly hydrophilic.",
    ),
    "N": AminoAcidInfo(
        code_1="N",
        code_3="Asn",
        name="Asparagine",
        chemical_group="polar_uncharged",
        chemical_group_label="Polar Uncharged",
        molecular_weight=132.12,
        hydropathy=-3.5,
        codons=("AAT", "AAC"),
        degeneracy=2,
        notes="Amide derivative of aspartate; key site for N-linked glycosylation.",
    ),
    "D": AminoAcidInfo(
        code_1="D",
        code_3="Asp",
        name="Aspartate",
        chemical_group="acidic",
        chemical_group_label="Negatively Charged (Acidic)",
        molecular_weight=133.10,
        hydropathy=-3.5,
        codons=("GAT", "GAC"),
        degeneracy=2,
        notes="Carboxylate side chain; negatively charged at physiological pH.",
    ),
    "C": AminoAcidInfo(
        code_1="C",
        code_3="Cys",
        name="Cysteine",
        chemical_group="polar_uncharged",
        chemical_group_label="Polar Uncharged (Thiol)",
        molecular_weight=121.16,
        hydropathy=2.5,
        codons=("TGT", "TGC"),
        degeneracy=2,
        notes="Reactive thiol group (-SH); forms covalent disulfide bridges (cystine).",
    ),
    "E": AminoAcidInfo(
        code_1="E",
        code_3="Glu",
        name="Glutamate",
        chemical_group="acidic",
        chemical_group_label="Negatively Charged (Acidic)",
        molecular_weight=147.13,
        hydropathy=-3.5,
        codons=("GAA", "GAG"),
        degeneracy=2,
        notes="Carboxylate side chain with extra methylene; major excitatory neurotransmitter precursor.",
    ),
    "Q": AminoAcidInfo(
        code_1="Q",
        code_3="Gln",
        name="Glutamine",
        chemical_group="polar_uncharged",
        chemical_group_label="Polar Uncharged",
        molecular_weight=146.15,
        hydropathy=-3.5,
        codons=("CAA", "CAG"),
        degeneracy=2,
        notes="Amide derivative of glutamate; primary vehicle for ammonia transport in blood.",
    ),
    "G": AminoAcidInfo(
        code_1="G",
        code_3="Gly",
        name="Glycine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Small / Flexible (Achiral)",
        molecular_weight=75.07,
        hydropathy=-0.4,
        codons=("GGT", "GGC", "GGA", "GGG"),
        degeneracy=4,
        notes="Smallest amino acid (hydrogen atom side chain); confers exceptional conformational flexibility.",
    ),
    "H": AminoAcidInfo(
        code_1="H",
        code_3="His",
        name="Histidine",
        chemical_group="basic",
        chemical_group_label="Positively Charged (Aromatic / Basic)",
        molecular_weight=155.16,
        hydropathy=-3.2,
        codons=("CAT", "CAC"),
        degeneracy=2,
        notes="Imidazole side chain (pKa ~6.0); acts as critical general acid/base catalyst in enzyme active sites.",
    ),
    "I": AminoAcidInfo(
        code_1="I",
        code_3="Ile",
        name="Isoleucine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Non-polar Aliphatic",
        molecular_weight=131.17,
        hydropathy=4.5,
        codons=("ATT", "ATC", "ATA"),
        degeneracy=3,
        notes="Branched aliphatic side chain; two chiral centers; strongly hydrophobic.",
    ),
    "L": AminoAcidInfo(
        code_1="L",
        code_3="Leu",
        name="Leucine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Non-polar Aliphatic",
        molecular_weight=131.17,
        hydropathy=3.8,
        codons=("TTA", "TTG", "CTT", "CTC", "CTA", "CTG"),
        degeneracy=6,
        notes="Branched hydrocarbon chain; most abundant amino acid in proteins; essential for leucine zippers.",
    ),
    "K": AminoAcidInfo(
        code_1="K",
        code_3="Lys",
        name="Lysine",
        chemical_group="basic",
        chemical_group_label="Positively Charged (Basic)",
        molecular_weight=146.19,
        hydropathy=-3.9,
        codons=("AAA", "AAG"),
        degeneracy=2,
        notes="Flexible aliphatic chain terminating in protonated epsilon-amino group; target of ubiquitination.",
    ),
    "M": AminoAcidInfo(
        code_1="M",
        code_3="Met",
        name="Methionine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Non-polar Aliphatic (Thioether)",
        molecular_weight=149.21,
        hydropathy=1.9,
        codons=("ATG",),
        degeneracy=1,
        notes="Non-polar thioether side chain; encoded by universal initiation/start codon (ATG).",
    ),
    "F": AminoAcidInfo(
        code_1="F",
        code_3="Phe",
        name="Phenylalanine",
        chemical_group="aromatic",
        chemical_group_label="Aromatic",
        molecular_weight=165.19,
        hydropathy=2.8,
        codons=("TTT", "TTC"),
        degeneracy=2,
        notes="Bulky hydrophobic benzyl side chain; strongly absorbs UV light at 260 nm.",
    ),
    "P": AminoAcidInfo(
        code_1="P",
        code_3="Pro",
        name="Proline",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Conformationally Rigid (Imino)",
        molecular_weight=115.13,
        hydropathy=-1.6,
        codons=("CCT", "CCC", "CCA", "CCG"),
        degeneracy=4,
        notes="Secondary cyclic amine (imino acid); introduces kinks and terminates alpha helices.",
    ),
    "S": AminoAcidInfo(
        code_1="S",
        code_3="Ser",
        name="Serine",
        chemical_group="polar_uncharged",
        chemical_group_label="Polar Uncharged",
        molecular_weight=105.09,
        hydropathy=-0.8,
        codons=("TCT", "TCC", "TCA", "TCG", "AGT", "AGC"),
        degeneracy=6,
        notes="Hydroxyl side chain; nucleophile in serine proteases; frequent phosphorylation target.",
    ),
    "T": AminoAcidInfo(
        code_1="T",
        code_3="Thr",
        name="Threonine",
        chemical_group="polar_uncharged",
        chemical_group_label="Polar Uncharged",
        molecular_weight=119.12,
        hydropathy=-0.7,
        codons=("ACT", "ACC", "ACA", "ACG"),
        degeneracy=4,
        notes="Secondary alcohol with two chiral centers; common phosphorylation and O-glycosylation site.",
    ),
    "W": AminoAcidInfo(
        code_1="W",
        code_3="Trp",
        name="Tryptophan",
        chemical_group="aromatic",
        chemical_group_label="Aromatic",
        molecular_weight=204.23,
        hydropathy=-0.9,
        codons=("TGG",),
        degeneracy=1,
        notes="Largest amino acid; indole ring; major contributor to protein fluorescence at 280 nm.",
    ),
    "Y": AminoAcidInfo(
        code_1="Y",
        code_3="Tyr",
        name="Tyrosine",
        chemical_group="aromatic",
        chemical_group_label="Aromatic (Phenolic)",
        molecular_weight=181.19,
        hydropathy=-1.3,
        codons=("TAT", "TAC"),
        degeneracy=2,
        notes="Phenolic hydroxyl group; precursor of catecholamines; key target of tyrosine receptor kinases.",
    ),
    "V": AminoAcidInfo(
        code_1="V",
        code_3="Val",
        name="Valine",
        chemical_group="nonpolar_aliphatic",
        chemical_group_label="Non-polar Aliphatic",
        molecular_weight=117.15,
        hydropathy=4.2,
        codons=("GTT", "GTC", "GTA", "GTG"),
        degeneracy=4,
        notes="Branched-chain hydrophobic residue; crucial component of hydrophobic protein cores.",
    ),
}

# Stop codon historical nomenclature
_STOP_CODON_NAMES = {
    "TAA": "Ochre",
    "TAG": "Amber",
    "TGA": "Opal",
}


@dataclass(frozen=True)
class CodonInfo:
    """Biochemical and genetic reference metadata for a single codon."""

    dna_codon: str
    rna_codon: str
    amino_acid_code: str
    amino_acid_name: str
    amino_acid_code3: str
    chemical_group: str
    chemical_group_label: str
    is_start: bool
    is_stop: bool
    stop_name: Optional[str]
    synonymous_codons: tuple[str, ...]
    degeneracy: int


def _build_codon_database() -> dict[str, CodonInfo]:
    """Compile the complete 64-codon reference database."""
    db: dict[str, CodonInfo] = {}

    for dna_codon, aa_code in _CODON_TABLE.items():
        rna_codon = dna_codon.replace("T", "U")
        is_start = (dna_codon == "ATG")
        is_stop = (aa_code == "*")
        stop_name = _STOP_CODON_NAMES.get(dna_codon)

        if is_stop:
            aa_name = "Stop"
            aa_code3 = "Stop"
            chem_group = "stop"
            chem_label = "Termination Signal"
            synonymous = ("TAA", "TAG", "TGA")
            degeneracy = 3
        else:
            aa_info = _AMINO_ACID_DATA[aa_code]
            aa_name = aa_info.name
            aa_code3 = aa_info.code_3
            chem_group = aa_info.chemical_group
            chem_label = aa_info.chemical_group_label
            synonymous = aa_info.codons
            degeneracy = aa_info.degeneracy

        db[dna_codon] = CodonInfo(
            dna_codon=dna_codon,
            rna_codon=rna_codon,
            amino_acid_code=aa_code,
            amino_acid_name=aa_name,
            amino_acid_code3=aa_code3,
            chemical_group=chem_group,
            chemical_group_label=chem_label,
            is_start=is_start,
            is_stop=is_stop,
            stop_name=stop_name,
            synonymous_codons=synonymous,
            degeneracy=degeneracy,
        )

    return db


_CODON_DATABASE = _build_codon_database()


def get_all_codons() -> list[dict]:
    """Return reference metadata for all 64 codons, sorted by DNA codon alphabetically."""
    return [asdict(info) for _, info in sorted(_CODON_DATABASE.items())]


def get_codon_info(codon: str) -> Optional[dict]:
    """Look up comprehensive reference information for a single 3-base codon.

    Supports both DNA ('ATG') and RNA ('AUG') notation, case-insensitively.

    Args:
        codon: 3-character nucleotide triplet.

    Returns:
        Dictionary of CodonInfo fields, or None if codon is invalid.
    """
    if len(codon) != 3:
        return None
    normalized = codon.upper().replace("U", "T")
    if not all(b in STANDARD_BASES for b in normalized):
        return None

    info = _CODON_DATABASE.get(normalized)
    return asdict(info) if info else None


def get_all_amino_acids() -> list[dict]:
    """Return biochemical properties for all 20 standard amino acids, sorted by name."""
    return [
        asdict(info)
        for _, info in sorted(_AMINO_ACID_DATA.items(), key=lambda x: x[1].name)
    ]


def get_amino_acid_info(identifier: str) -> Optional[dict]:
    """Look up amino acid reference data by 1-letter code, 3-letter code, or full name.

    Args:
        identifier: e.g. 'M', 'Met', 'Methionine', case-insensitively.

    Returns:
        Dictionary of AminoAcidInfo fields, or None if not found.
    """
    cleaned = identifier.strip().upper()
    if len(cleaned) == 1 and cleaned in _AMINO_ACID_DATA:
        return asdict(_AMINO_ACID_DATA[cleaned])

    for info in _AMINO_ACID_DATA.values():
        if info.code_3.upper() == cleaned or info.name.upper() == cleaned:
            return asdict(info)

    return None


def get_genetic_code_grid() -> list[dict]:
    """Return standard 4x4 genetic code grid layout organized by 1st, 2nd, and 3rd base.

    Grid layout follows universal molecular biology conventions:
    - Rows: 1st Base (T, C, A, G)
    - Columns: 2nd Base (T, C, A, G)
    - Inner: 3rd Base (T, C, A, G)

    Returns:
        List of 16 cell records, each containing 1st_base, 2nd_base, and 4 codons.
    """
    bases = ("T", "C", "A", "G")
    cells = []
    for b1 in bases:
        for b2 in bases:
            codons_in_cell = [asdict(_CODON_DATABASE[f"{b1}{b2}{b3}"]) for b3 in bases]
            cells.append({
                "base_1": b1,
                "base_2": b2,
                "codons": codons_in_cell,
            })
    return cells
