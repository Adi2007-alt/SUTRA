"""Pure-Python protein physicochemical property analysis engine.

Zero FastAPI or UI dependencies. Calculates sequence validation,
amino acid composition, side-chain class breakdown, molecular weight,
theoretical isoelectric point (pI) and net charge via Henderson-Hasselbalch
equations, GRAVY score, sliding-window Kyte-Doolittle hydropathy profile,
aromaticity, and Pace et al. (1995) molar extinction coefficients at 280 nm.
"""

import math
from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from protein.chemistry import (
    AMINO_ACID_CHEMISTRY,
    C_TERM_PKA,
    EXTENDED_AA_CODES,
    EXTENDED_AA_METADATA,
    EXTINCTION_CYSTINE_280,
    EXTINCTION_TRP_280,
    EXTINCTION_TYR_280,
    N_TERM_PKA,
    PKA_SCALE_NAME,
    SIDE_CHAIN_CLASSES,
    STANDARD_AA_CODES,
    STANDARD_AA_ORDER,
    WATER_AVERAGE_MASS,
    WATER_MONOISOTOPIC_MASS,
    get_residue_display_info,
)

PROTEIN_PROPERTIES_ASSUMPTIONS: list[str] = [
    "Molecular weight uses IUPAC average residue masses (dehydrated amino acids "
    "within peptide bonds) plus one terminal H2O molecule (18.01528 Da). "
    "Monoisotopic molecular weight is also reported using 18.0105647 Da for H2O.",
    "Extended/ambiguous residues: B (Asx) and Z (Glx) use the mean residue mass "
    "of D/N and E/Q respectively; U (Sec) and O (Pyl) use standard IUPAC residue "
    "masses; X (unknown) is excluded from molecular weight, hydropathy, charge/pI, "
    "and extinction denominators and explicitly counted in ambiguous_counts.",
    "Net charge and theoretical isoelectric point (pI) are computed using the "
    f"Henderson-Hasselbalch equation with {PKA_SCALE_NAME} pKa constants "
    "(N-term=8.6, C-term=3.6, D=3.9, E=4.1, H=6.5, C=8.5, Y=10.1, K=10.8, R=12.5). "
    "pI is found by bisection on pH [0.0, 14.0] to tolerance 1e-4.",
    "GRAVY is the arithmetic mean of Kyte-Doolittle (1982) hydropathy indices over "
    "all standard residues (ambiguous X excluded). Sliding-window hydropathy uses "
    "mean Kyte-Doolittle over each contiguous window of valid residues.",
    "Aromaticity is calculated as (F + W + Y) / standard_residue_count.",
    "Theoretical molar extinction coefficient at 280 nm follows Pace et al. (1995): "
    "reduced = 5500*W + 1490*Y; oxidized (assuming maximal Cys-Cys disulfide pairing) "
    "= 5500*W + 1490*Y + 125*(C // 2) [M^-1 cm^-1].",
    "Computational estimates only; does not model post-translational modifications "
    "(e.g. signal peptide cleavage, glycosylation, phosphorylation), disulfide "
    "bonding state in vivo, or folded-state pKa shifts.",
]

PROTEIN_PROPERTIES_LIMITATIONS: str = (
    "Sequence-based physicochemical estimates assuming an unmodified, linear "
    "polypeptide. Experimental mass spectrometry, pI, or UV absorbance may differ "
    "due to signal peptide cleavage, disulfide state, PTMs, or buffer conditions."
)


def validate_protein_sequence(
    sequence: str,
    allow_ambiguous: bool = True,
    strip_trailing_stop: bool = True,
) -> dict:
    """Validate and normalize a protein sequence string.

    Whitespace is stripped and input is uppercased. Optionally strips a
    single trailing stop symbol ('*').

    Raises:
        ValueError: If sequence is empty (after cleaning) or contains
            disallowed characters.
    """
    if sequence is None:
        raise ValueError("Protein sequence cannot be None.")

    cleaned = "".join(sequence.split()).upper()
    stop_stripped = False
    if strip_trailing_stop and cleaned.endswith("*"):
        cleaned = cleaned[:-1]
        stop_stripped = True

    if not cleaned:
        raise ValueError("Protein sequence is empty.")

    allowed = STANDARD_AA_CODES | (EXTENDED_AA_CODES if allow_ambiguous else frozenset())
    invalid = sorted({ch for ch in cleaned if ch not in allowed})
    if invalid:
        hint = " (Internal '*' stop symbols are not allowed.)" if "*" in invalid else ""
        raise ValueError(
            f"Invalid protein character(s): {', '.join(invalid)}.{hint}"
        )

    ambiguous_chars = sorted({ch for ch in cleaned if ch in EXTENDED_AA_CODES})
    ambiguous_counts = {ch: cleaned.count(ch) for ch in ambiguous_chars}

    return {
        "sequence": cleaned,
        "length": len(cleaned),
        "stop_stripped": stop_stripped,
        "has_ambiguous": bool(ambiguous_chars),
        "ambiguous_counts": ambiguous_counts,
        "total_ambiguous": sum(ambiguous_counts.values()),
    }


def net_charge_at_ph(sequence: str, ph: float = 7.4) -> float:
    """Compute theoretical net charge of a polypeptide at the given pH.

    Uses standard Henderson-Hasselbalch equations with EMBOSS pKa constants.
    """
    if not math.isfinite(ph) or ph < 0.0 or ph > 14.0:
        raise ValueError(f"ph must be a finite number between 0.0 and 14.0, got {ph}.")
    if not sequence:
        return 0.0

    # N-terminus (positive) and C-terminus (negative)
    charge = 1.0 / (1.0 + 10.0 ** (ph - N_TERM_PKA))
    charge -= 1.0 / (1.0 + 10.0 ** (C_TERM_PKA - ph))

    for ch in sequence:
        aa = AMINO_ACID_CHEMISTRY.get(ch)
        if aa is None or aa.pka_side_chain is None:
            continue
        if aa.charge_polarity == "positive":
            charge += 1.0 / (1.0 + 10.0 ** (ph - aa.pka_side_chain))
        else:
            # Acidic (D, E) and ionizable neutral-at-low-pH (C, Y) donate H+
            charge -= 1.0 / (1.0 + 10.0 ** (aa.pka_side_chain - ph))

    return charge


def calculate_isoelectric_point(
    sequence: str,
    tolerance: float = 1e-4,
    max_iterations: int = 100,
) -> float:
    """Compute theoretical isoelectric point (pI) via bisection on [0.0, 14.0]."""
    if not sequence:
        return 0.0

    low = 0.0
    high = 14.0
    mid = 7.0

    for _ in range(max_iterations):
        mid = (low + high) / 2.0
        charge = net_charge_at_ph(sequence, mid)
        if abs(charge) <= tolerance or (high - low) <= tolerance:
            break
        if charge > 0.0:
            low = mid
        else:
            high = mid

    return round(mid, 4)


def calculate_molecular_weight(sequence: str) -> dict:
    """Compute average and monoisotopic molecular weight (Da and kDa).

    Accounts for peptide bond water loss by summing residue masses and
    adding one terminal H2O molecule. 'X' residues are excluded from
    the mass sum and explicitly counted in ``excluded_unknown_count``.
    """
    avg_total = 0.0
    mono_total = 0.0
    included = 0
    excluded_x = 0
    extended_used: dict[str, int] = {}

    for ch in sequence:
        aa = AMINO_ACID_CHEMISTRY.get(ch)
        if aa is not None:
            avg_total += aa.avg_residue_mass
            mono_total += aa.monoisotopic_residue_mass
            included += 1
        elif ch in EXTENDED_AA_METADATA:
            meta = EXTENDED_AA_METADATA[ch]
            if meta["avg_residue_mass"] is not None:
                avg_total += meta["avg_residue_mass"]
                mono_total += meta["monoisotopic_residue_mass"]
                included += 1
                extended_used[ch] = extended_used.get(ch, 0) + 1
            else:
                excluded_x += 1

    if included > 0:
        avg_total += WATER_AVERAGE_MASS
        mono_total += WATER_MONOISOTOPIC_MASS

    return {
        "average_da": round(avg_total, 2),
        "average_kda": round(avg_total / 1000.0, 4),
        "monoisotopic_da": round(mono_total, 4),
        "monoisotopic_kda": round(mono_total / 1000.0, 6),
        "water_mass_average_da": WATER_AVERAGE_MASS,
        "included_residue_count": included,
        "excluded_unknown_count": excluded_x,
        "extended_residues_used": extended_used,
        "convention": (
            "Average residue masses (dehydrated amino acids) + terminal H2O "
            "(18.01528 Da). Ambiguous 'X' excluded; B/Z use D/N and E/Q means."
        ),
    }


def calculate_hydropathy_profile(sequence: str, window_size: int = 9) -> dict:
    """Calculate GRAVY score and sliding-window Kyte-Doolittle hydropathy profile.

    Window size must be a positive odd integer (>= 1); if an even integer is
    supplied, ValueError is raised. If the sequence is shorter than
    ``window_size``, a single profile point covering the whole sequence is
    returned with ``window_effective`` set to the sequence length.
    """
    if window_size < 1:
        raise ValueError(f"window_size must be >= 1, got {window_size}.")

    kd_values: list[Optional[float]] = []
    valid_vals: list[float] = []
    for ch in sequence:
        aa = AMINO_ACID_CHEMISTRY.get(ch)
        if aa is not None:
            kd_values.append(aa.hydropathy)
            valid_vals.append(aa.hydropathy)
        elif ch in EXTENDED_AA_METADATA and ch != "X":
            val = EXTENDED_AA_METADATA[ch]["hydropathy"]
            kd_values.append(val)
            if val is not None:
                valid_vals.append(val)
        else:
            kd_values.append(None)

    gravy = round(sum(valid_vals) / len(valid_vals), 4) if valid_vals else 0.0
    n = len(sequence)

    if n == 0:
        return {
            "gravy": 0.0,
            "window_requested": window_size,
            "window_effective": 0,
            "profile": [],
        }

    eff_window = min(window_size, n)
    half = eff_window // 2
    profile: list[dict] = []

    for start in range(0, n - eff_window + 1):
        window_slice = [v for v in kd_values[start:start + eff_window] if v is not None]
        if not window_slice:
            score = None
        else:
            score = round(sum(window_slice) / len(window_slice), 4)
        center_pos = start + half + 1  # 1-based center residue coordinate
        profile.append({
            "position": center_pos,
            "window_start": start + 1,
            "window_end": start + eff_window,
            "residue": sequence[center_pos - 1],
            "score": score,
        })

    return {
        "gravy": gravy,
        "window_requested": window_size,
        "window_effective": eff_window,
        "profile": profile,
    }


def calculate_extinction_coefficient(sequence: str, molecular_weight_da: float) -> dict:
    """Calculate theoretical molar extinction coefficient at 280 nm (Pace et al., 1995)."""
    n_w = sequence.count("W")
    n_y = sequence.count("Y")
    n_c = sequence.count("C")
    max_disulfide_pairs = n_c // 2

    reduced = n_w * EXTINCTION_TRP_280 + n_y * EXTINCTION_TYR_280
    oxidized = reduced + max_disulfide_pairs * EXTINCTION_CYSTINE_280

    abs_01_reduced = round(reduced / molecular_weight_da, 4) if molecular_weight_da > 0 else 0.0
    abs_01_oxidized = round(oxidized / molecular_weight_da, 4) if molecular_weight_da > 0 else 0.0

    return {
        "wavelength_nm": 280,
        "reduced_m_inv_cm_inv": reduced,
        "oxidized_m_inv_cm_inv": oxidized,
        "abs_0_1_percent_reduced": abs_01_reduced,
        "abs_0_1_percent_oxidized": abs_01_oxidized,
        "trp_count": n_w,
        "tyr_count": n_y,
        "cys_count": n_c,
        "max_disulfide_bonds": max_disulfide_pairs,
        "formula": "Reduced = 5500*W + 1490*Y; Oxidized = 5500*W + 1490*Y + 125*(C//2)",
    }


def analyze_protein_properties(
    sequence: str,
    sequence_id: str = "PROTEIN",
    description: str = "",
    source: str = "direct-input",
    window_size: int = 9,
    ph: float = 7.4,
    allow_ambiguous: bool = True,
    strip_trailing_stop: bool = True,
) -> dict:
    """Run complete physicochemical property analysis on a protein sequence.

    Args:
        sequence: Raw amino acid sequence string.
        sequence_id: Identifier for provenance.
        description: Optional description.
        source: Source label (filename, 'direct-input', 'translated-dna', etc.).
        window_size: Kyte-Doolittle sliding-window size (default 9).
        ph: Target pH for net charge calculation (default 7.4).
        allow_ambiguous: Allow extended/ambiguous symbols X, B, Z, U, O.
        strip_trailing_stop: Strip a single trailing '*' if present.

    Returns:
        Structured JSON-serializable analysis dict with provenance metadata.
    """
    if window_size < 1:
        raise ValueError(f"window_size must be >= 1, got {window_size}.")
    if not math.isfinite(ph) or ph < 0.0 or ph > 14.0:
        raise ValueError(f"ph must be a finite number between 0.0 and 14.0, got {ph}.")

    validation = validate_protein_sequence(
        sequence,
        allow_ambiguous=allow_ambiguous,
        strip_trailing_stop=strip_trailing_stop,
    )
    seq = validation["sequence"]
    total_len = validation["length"]

    # Standard amino acid counts & percentages (out of total length)
    aa_counts: dict[str, int] = {code: seq.count(code) for code in STANDARD_AA_ORDER}
    standard_count = sum(aa_counts.values())

    composition: list[dict] = []
    class_counts: dict[str, int] = {cls: 0 for cls in SIDE_CHAIN_CLASSES}
    if validation["has_ambiguous"]:
        class_counts["ambiguous"] = 0

    for code in STANDARD_AA_ORDER:
        info = AMINO_ACID_CHEMISTRY[code]
        count = aa_counts[code]
        class_counts[info.side_chain_class] += count
        composition.append({
            "code_1": code,
            "code_3": info.code_3,
            "name": info.name,
            "count": count,
            "percent": round((count / total_len) * 100.0, 2) if total_len > 0 else 0.0,
            "side_chain_class": info.side_chain_class,
            "formula_residue": info.formula_residue,
            "avg_residue_mass": info.avg_residue_mass,
            "hydropathy": info.hydropathy,
        })

    for ch, cnt in validation["ambiguous_counts"].items():
        meta = EXTENDED_AA_METADATA[ch]
        cls = meta["side_chain_class"]
        class_counts[cls] = class_counts.get(cls, 0) + cnt

    class_breakdown: list[dict] = [
        {
            "side_chain_class": cls,
            "count": count,
            "percent": round((count / total_len) * 100.0, 2) if total_len > 0 else 0.0,
        }
        for cls, count in class_counts.items()
    ]

    mw = calculate_molecular_weight(seq)
    pi = calculate_isoelectric_point(seq)
    charge_at_ph = round(net_charge_at_ph(seq, ph), 4)
    charge_at_7_4 = round(net_charge_at_ph(seq, 7.4), 4)
    hydropathy = calculate_hydropathy_profile(seq, window_size=window_size)
    aromatic_count = aa_counts["F"] + aa_counts["W"] + aa_counts["Y"]
    aromaticity = round(aromatic_count / standard_count, 4) if standard_count > 0 else 0.0
    extinction = calculate_extinction_coefficient(seq, mw["average_da"])

    # Per-residue lookup table for the interactive Residue Inspector
    residue_reference: dict[str, dict] = {}
    for ch in sorted(set(seq)):
        ref = get_residue_display_info(ch)
        if ref is not None:
            residue_reference[ch] = ref

    return {
        "sequence_id": sequence_id,
        "description": description,
        "sequence": seq,
        "length": total_len,
        "standard_residue_count": standard_count,
        "validation": {
            "stop_stripped": validation["stop_stripped"],
            "has_ambiguous": validation["has_ambiguous"],
            "ambiguous_counts": validation["ambiguous_counts"],
            "total_ambiguous": validation["total_ambiguous"],
            "allow_ambiguous": allow_ambiguous,
        },
        "molecular_weight": mw,
        "isoelectric_point": pi,
        "pka_scale": PKA_SCALE_NAME,
        "ph": ph,
        "net_charge_at_ph": charge_at_ph,
        "net_charge_at_7_4": charge_at_7_4,
        "gravy": hydropathy["gravy"],
        "hydropathy": hydropathy,
        "aromaticity": aromaticity,
        "aromatic_count": aromatic_count,
        "extinction_coefficient": extinction,
        "aa_counts": aa_counts,
        "composition": composition,
        "class_breakdown": class_breakdown,
        "residue_reference": residue_reference,
        "provenance": {
            "id": sequence_id,
            "source": source,
            "computed_by": f"SUTRA v{SUTRA_VERSION} protein.properties",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "parameters": {
                "window_size": window_size,
                "ph": ph,
                "allow_ambiguous": allow_ambiguous,
                "strip_trailing_stop": strip_trailing_stop,
            },
            "assumptions": PROTEIN_PROPERTIES_ASSUMPTIONS,
            "limitations": PROTEIN_PROPERTIES_LIMITATIONS,
        },
    }
