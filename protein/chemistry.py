"""Standard proteinogenic amino acid chemistry reference table.

Pure-Python reference layer with zero FastAPI/UI dependencies.
Provides residue-level chemical formulas, average and monoisotopic residue
masses (i.e. dehydrated mass within a polypeptide chain), side-chain
chemical classes, ionizable pKa values (EMBOSS-compatible constants used
for Henderson-Hasselbalch charge/pI calculations), and Kyte-Doolittle (1982)
hydropathy indices.

Mass convention:
    - ``avg_residue_mass`` and ``monoisotopic_residue_mass`` represent the
      mass of the amino acid *residue* incorporated into a peptide bond
      (free amino acid minus H2O: 18.01528 Da average, 18.0105647 Da
      monoisotopic).
    - Free polypeptide molecular weight is therefore:
      ``sum(residue_masses) + H2O_mass``.
"""

from dataclasses import asdict, dataclass
from typing import Optional

# Mass of one water molecule (H2O), added once for the intact peptide termini.
WATER_AVERAGE_MASS: float = 18.01528
WATER_MONOISOTOPIC_MASS: float = 18.0105647

# Standard polypeptide terminal pKa values (EMBOSS scale, Rice et al. 2000).
N_TERM_PKA: float = 8.6
C_TERM_PKA: float = 3.6
PKA_SCALE_NAME: str = "EMBOSS (Rice et al., 2000)"

# Pace et al. (1995) molar extinction coefficients at 280 nm (M^-1 cm^-1).
EXTINCTION_TRP_280: int = 5500
EXTINCTION_TYR_280: int = 1490
EXTINCTION_CYSTINE_280: int = 125  # per disulfide bond (two Cys residues)

SIDE_CHAIN_CLASSES: tuple[str, ...] = (
    "nonpolar",
    "polar",
    "acidic",
    "basic",
    "aromatic",
)


@dataclass(frozen=True)
class AminoAcidChemistry:
    """Reference chemistry properties for a standard amino acid residue."""

    code_1: str
    code_3: str
    name: str
    formula_free: str
    formula_residue: str
    avg_residue_mass: float
    monoisotopic_residue_mass: float
    side_chain_class: str  # nonpolar | polar | acidic | basic | aromatic
    pka_alpha_cooh: float
    pka_alpha_nh3: float
    pka_side_chain: Optional[float]
    hydropathy: float  # Kyte-Doolittle (1982)
    charge_polarity: str  # negative | positive | neutral

    def to_dict(self) -> dict:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


# Values follow IUPAC average atomic weights (residue = free AA - H2O)
# and Kyte & Doolittle (1982) J. Mol. Biol. 157:105-132.
# Side-chain classes group the 20 standard AAs into the 5 canonical buckets:
#   nonpolar: A, G, I, L, M, P, V
#   aromatic: F, W, Y
#   polar:    C, N, Q, S, T
#   acidic:   D, E
#   basic:    H, K, R
AMINO_ACID_CHEMISTRY: dict[str, AminoAcidChemistry] = {
    "A": AminoAcidChemistry(
        code_1="A", code_3="Ala", name="Alanine",
        formula_free="C3H7NO2", formula_residue="C3H5NO",
        avg_residue_mass=71.0788, monoisotopic_residue_mass=71.03711,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.34, pka_alpha_nh3=9.69, pka_side_chain=None,
        hydropathy=1.8, charge_polarity="neutral",
    ),
    "R": AminoAcidChemistry(
        code_1="R", code_3="Arg", name="Arginine",
        formula_free="C6H14N4O2", formula_residue="C6H12N4O",
        avg_residue_mass=156.1875, monoisotopic_residue_mass=156.10111,
        side_chain_class="basic",
        pka_alpha_cooh=2.17, pka_alpha_nh3=9.04, pka_side_chain=12.5,
        hydropathy=-4.5, charge_polarity="positive",
    ),
    "N": AminoAcidChemistry(
        code_1="N", code_3="Asn", name="Asparagine",
        formula_free="C4H8N2O3", formula_residue="C4H6N2O2",
        avg_residue_mass=114.1038, monoisotopic_residue_mass=114.04293,
        side_chain_class="polar",
        pka_alpha_cooh=2.02, pka_alpha_nh3=8.80, pka_side_chain=None,
        hydropathy=-3.5, charge_polarity="neutral",
    ),
    "D": AminoAcidChemistry(
        code_1="D", code_3="Asp", name="Aspartate",
        formula_free="C4H7NO4", formula_residue="C4H5NO3",
        avg_residue_mass=115.0886, monoisotopic_residue_mass=115.02694,
        side_chain_class="acidic",
        pka_alpha_cooh=1.88, pka_alpha_nh3=9.60, pka_side_chain=3.9,
        hydropathy=-3.5, charge_polarity="negative",
    ),
    "C": AminoAcidChemistry(
        code_1="C", code_3="Cys", name="Cysteine",
        formula_free="C3H7NO2S", formula_residue="C3H5NOS",
        avg_residue_mass=103.1388, monoisotopic_residue_mass=103.00919,
        side_chain_class="polar",
        pka_alpha_cooh=1.96, pka_alpha_nh3=10.28, pka_side_chain=8.5,
        hydropathy=2.5, charge_polarity="neutral",
    ),
    "E": AminoAcidChemistry(
        code_1="E", code_3="Glu", name="Glutamate",
        formula_free="C5H9NO4", formula_residue="C5H7NO3",
        avg_residue_mass=129.1155, monoisotopic_residue_mass=129.04259,
        side_chain_class="acidic",
        pka_alpha_cooh=2.19, pka_alpha_nh3=9.67, pka_side_chain=4.1,
        hydropathy=-3.5, charge_polarity="negative",
    ),
    "Q": AminoAcidChemistry(
        code_1="Q", code_3="Gln", name="Glutamine",
        formula_free="C5H10N2O3", formula_residue="C5H8N2O2",
        avg_residue_mass=128.1307, monoisotopic_residue_mass=128.05858,
        side_chain_class="polar",
        pka_alpha_cooh=2.17, pka_alpha_nh3=9.13, pka_side_chain=None,
        hydropathy=-3.5, charge_polarity="neutral",
    ),
    "G": AminoAcidChemistry(
        code_1="G", code_3="Gly", name="Glycine",
        formula_free="C2H5NO2", formula_residue="C2H3NO",
        avg_residue_mass=57.0519, monoisotopic_residue_mass=57.02146,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.34, pka_alpha_nh3=9.60, pka_side_chain=None,
        hydropathy=-0.4, charge_polarity="neutral",
    ),
    "H": AminoAcidChemistry(
        code_1="H", code_3="His", name="Histidine",
        formula_free="C6H9N3O2", formula_residue="C6H7N3O",
        avg_residue_mass=137.1411, monoisotopic_residue_mass=137.05891,
        side_chain_class="basic",
        pka_alpha_cooh=1.82, pka_alpha_nh3=9.17, pka_side_chain=6.5,
        hydropathy=-3.2, charge_polarity="positive",
    ),
    "I": AminoAcidChemistry(
        code_1="I", code_3="Ile", name="Isoleucine",
        formula_free="C6H13NO2", formula_residue="C6H11NO",
        avg_residue_mass=113.1594, monoisotopic_residue_mass=113.08406,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.36, pka_alpha_nh3=9.60, pka_side_chain=None,
        hydropathy=4.5, charge_polarity="neutral",
    ),
    "L": AminoAcidChemistry(
        code_1="L", code_3="Leu", name="Leucine",
        formula_free="C6H13NO2", formula_residue="C6H11NO",
        avg_residue_mass=113.1594, monoisotopic_residue_mass=113.08406,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.36, pka_alpha_nh3=9.60, pka_side_chain=None,
        hydropathy=3.8, charge_polarity="neutral",
    ),
    "K": AminoAcidChemistry(
        code_1="K", code_3="Lys", name="Lysine",
        formula_free="C6H14N2O2", formula_residue="C6H12N2O",
        avg_residue_mass=128.1741, monoisotopic_residue_mass=128.09496,
        side_chain_class="basic",
        pka_alpha_cooh=2.18, pka_alpha_nh3=8.95, pka_side_chain=10.8,
        hydropathy=-3.9, charge_polarity="positive",
    ),
    "M": AminoAcidChemistry(
        code_1="M", code_3="Met", name="Methionine",
        formula_free="C5H11NO2S", formula_residue="C5H9NOS",
        avg_residue_mass=131.1926, monoisotopic_residue_mass=131.04049,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.28, pka_alpha_nh3=9.21, pka_side_chain=None,
        hydropathy=1.9, charge_polarity="neutral",
    ),
    "F": AminoAcidChemistry(
        code_1="F", code_3="Phe", name="Phenylalanine",
        formula_free="C9H11NO2", formula_residue="C9H9NO",
        avg_residue_mass=147.1766, monoisotopic_residue_mass=147.06841,
        side_chain_class="aromatic",
        pka_alpha_cooh=1.83, pka_alpha_nh3=9.13, pka_side_chain=None,
        hydropathy=2.8, charge_polarity="neutral",
    ),
    "P": AminoAcidChemistry(
        code_1="P", code_3="Pro", name="Proline",
        formula_free="C5H9NO2", formula_residue="C5H7NO",
        avg_residue_mass=97.1167, monoisotopic_residue_mass=97.05276,
        side_chain_class="nonpolar",
        pka_alpha_cooh=1.99, pka_alpha_nh3=10.60, pka_side_chain=None,
        hydropathy=-1.6, charge_polarity="neutral",
    ),
    "S": AminoAcidChemistry(
        code_1="S", code_3="Ser", name="Serine",
        formula_free="C3H7NO3", formula_residue="C3H5NO2",
        avg_residue_mass=87.0782, monoisotopic_residue_mass=87.03203,
        side_chain_class="polar",
        pka_alpha_cooh=2.21, pka_alpha_nh3=9.15, pka_side_chain=None,
        hydropathy=-0.8, charge_polarity="neutral",
    ),
    "T": AminoAcidChemistry(
        code_1="T", code_3="Thr", name="Threonine",
        formula_free="C4H9NO3", formula_residue="C4H7NO2",
        avg_residue_mass=101.1051, monoisotopic_residue_mass=101.04768,
        side_chain_class="polar",
        pka_alpha_cooh=2.09, pka_alpha_nh3=9.10, pka_side_chain=None,
        hydropathy=-0.7, charge_polarity="neutral",
    ),
    "W": AminoAcidChemistry(
        code_1="W", code_3="Trp", name="Tryptophan",
        formula_free="C11H12N2O2", formula_residue="C11H10N2O",
        avg_residue_mass=186.2132, monoisotopic_residue_mass=186.07931,
        side_chain_class="aromatic",
        pka_alpha_cooh=2.83, pka_alpha_nh3=9.39, pka_side_chain=None,
        hydropathy=-0.9, charge_polarity="neutral",
    ),
    "Y": AminoAcidChemistry(
        code_1="Y", code_3="Tyr", name="Tyrosine",
        formula_free="C9H11NO3", formula_residue="C9H9NO2",
        avg_residue_mass=163.1760, monoisotopic_residue_mass=163.06333,
        side_chain_class="aromatic",
        pka_alpha_cooh=2.20, pka_alpha_nh3=9.11, pka_side_chain=10.1,
        hydropathy=-1.3, charge_polarity="neutral",
    ),
    "V": AminoAcidChemistry(
        code_1="V", code_3="Val", name="Valine",
        formula_free="C5H11NO2", formula_residue="C5H9NO",
        avg_residue_mass=99.1326, monoisotopic_residue_mass=99.06841,
        side_chain_class="nonpolar",
        pka_alpha_cooh=2.32, pka_alpha_nh3=9.62, pka_side_chain=None,
        hydropathy=4.2, charge_polarity="neutral",
    ),
}

STANDARD_AA_CODES: frozenset[str] = frozenset(AMINO_ACID_CHEMISTRY.keys())
STANDARD_AA_ORDER: tuple[str, ...] = tuple(sorted(AMINO_ACID_CHEMISTRY.keys()))

# Optional ambiguity / extended amino acid symbols.
# Average residue masses for B (Asx: mean of D/N) and Z (Glx: mean of E/Q).
# X is excluded from exact mass/hydropathy calculations (documented policy)
# unless noted; U (Selenocysteine) and O (Pyrrolysine) use IUPAC residue masses.
EXTENDED_AA_CODES: frozenset[str] = frozenset({"X", "B", "Z", "U", "O"})
EXTENDED_AA_METADATA: dict[str, dict] = {
    "X": {
        "code_1": "X",
        "code_3": "Xaa",
        "name": "Unknown / Ambiguous",
        "formula_free": "N/A",
        "formula_residue": "N/A",
        "avg_residue_mass": None,
        "monoisotopic_residue_mass": None,
        "side_chain_class": "ambiguous",
        "hydropathy": None,
        "charge_polarity": "unknown",
    },
    "B": {
        "code_1": "B",
        "code_3": "Asx",
        "name": "Aspartate or Asparagine",
        "formula_free": "N/A",
        "formula_residue": "N/A",
        "avg_residue_mass": 114.5962,  # mean of D and N
        "monoisotopic_residue_mass": 114.53494,
        "side_chain_class": "ambiguous",
        "hydropathy": -3.5,
        "charge_polarity": "unknown",
    },
    "Z": {
        "code_1": "Z",
        "code_3": "Glx",
        "name": "Glutamate or Glutamine",
        "formula_free": "N/A",
        "formula_residue": "N/A",
        "avg_residue_mass": 128.6231,  # mean of E and Q
        "monoisotopic_residue_mass": 128.55059,
        "side_chain_class": "ambiguous",
        "hydropathy": -3.5,
        "charge_polarity": "unknown",
    },
    "U": {
        "code_1": "U",
        "code_3": "Sec",
        "name": "Selenocysteine",
        "formula_free": "C3H7NO2Se",
        "formula_residue": "C3H5NOSe",
        "avg_residue_mass": 150.0388,
        "monoisotopic_residue_mass": 150.95364,
        "side_chain_class": "polar",
        "hydropathy": 0.0,
        "charge_polarity": "neutral",
    },
    "O": {
        "code_1": "O",
        "code_3": "Pyl",
        "name": "Pyrrolysine",
        "formula_free": "C12H21N3O3",
        "formula_residue": "C12H19N3O2",
        "avg_residue_mass": 237.3018,
        "monoisotopic_residue_mass": 237.14773,
        "side_chain_class": "basic",
        "hydropathy": 0.0,
        "charge_polarity": "positive",
    },
}


def get_residue_chemistry(code: str) -> Optional[AminoAcidChemistry]:
    """Return AminoAcidChemistry for a standard 1-letter residue code."""
    if not code:
        return None
    return AMINO_ACID_CHEMISTRY.get(code.strip().upper())


def get_residue_display_info(code: str) -> Optional[dict]:
    """Return chemistry dict for standard or extended (X/B/Z/U/O) residue codes."""
    if not code:
        return None
    c = code.strip().upper()
    if c in AMINO_ACID_CHEMISTRY:
        return AMINO_ACID_CHEMISTRY[c].to_dict()
    return dict(EXTENDED_AA_METADATA[c]) if c in EXTENDED_AA_METADATA else None
