"""Deterministic molecular mutation consequence classification.

Reuses protein.codon_table (NCBI Translation Table 1 & amino acid
chemical property classes) and core.sequence.IUPAC_AMBIGUOUS_CODES.

Consequence labels returned:
    - no_change
    - synonymous
    - missense
    - nonsense
    - start_loss
    - stop_loss
    - in_frame_insertion
    - in_frame_deletion
    - frameshift
    - ambiguous_or_indeterminate
"""

from typing import Optional

from core.sequence import IUPAC_AMBIGUOUS_CODES
from mutation.edits import EditSpec
from protein.codon_table import get_amino_acid_info, get_codon_info
from protein.genetic_codes import get_genetic_code, translate_codon_with_table

CONSEQUENCE_LABELS = {
    "no_change": "No Change",
    "synonymous": "Synonymous (Silent)",
    "missense": "Missense",
    "nonsense": "Nonsense (Premature Stop)",
    "start_loss": "Start Loss",
    "stop_loss": "Stop Loss (Readthrough)",
    "in_frame_insertion": "In-Frame Insertion",
    "in_frame_deletion": "In-Frame Deletion",
    "frameshift": "Frameshift",
    "ambiguous_or_indeterminate": "Ambiguous / Indeterminate",
}

_SIMPLE_PROPERTY_MAP = {
    "nonpolar_aliphatic": "nonpolar",
    "aromatic": "aromatic (hydrophobic)",
    "polar_uncharged": "polar",
    "basic": "basic (+)",
    "acidic": "acidic (-)",
    "stop": "stop",
}


def _aa_code3(code1: str) -> str:
    if code1 == "*":
        return "Ter"
    if code1 == "X":
        return "Xaa"
    info = get_amino_acid_info(code1)
    return info["code_3"] if info else code1


def _simple_property_class(code1: str) -> tuple[str, str]:
    """Return (chemical_group_label, simplified_class) for an amino acid code."""
    if code1 == "*":
        return ("Termination Signal", "stop")
    if code1 == "X":
        return ("Ambiguous / Unknown", "unknown")
    info = get_amino_acid_info(code1)
    if not info:
        return ("Unknown", "unknown")
    return (
        info["chemical_group_label"],
        _SIMPLE_PROPERTY_MAP.get(info["chemical_group"], info["chemical_group"]),
    )


def _has_ambiguous(seq: str) -> bool:
    return any(b in IUPAC_AMBIGUOUS_CODES for b in seq)


def _codon_slice(seq: str, offset: int) -> list[str]:
    usable = seq[offset:]
    return [usable[i:i + 3] for i in range(0, len(usable) - 2, 3)]


def _code3_from_codon(codon: str, genetic_code: int = 1) -> tuple[str, str]:
    if len(codon) != 3 or _has_ambiguous(codon):
        return ("X", "Xaa")
    if genetic_code != 1:
        aa1 = translate_codon_with_table(codon, genetic_code=genetic_code)
        if aa1 == "*":
            return ("*", "Ter")
        info = get_amino_acid_info(aa1)
        return (aa1, info["code_3"] if info else aa1)
    info = get_codon_info(codon)
    if not info:
        return ("X", "Xaa")
    aa1 = info["amino_acid_code"]
    aa3 = "Ter" if aa1 == "*" else info["amino_acid_code3"]
    return (aa1, aa3)


def format_dna_notation(
    wt_dna: str,
    mut_dna: str,
    edit_spec: Optional[EditSpec] = None,
) -> str:
    """Return simplified c.-style DNA change notation (1-based)."""
    if wt_dna == mut_dna:
        return "c.="

    if edit_spec is not None:
        if edit_spec.edit_type == "substitution":
            if len(edit_spec.ref_bases) == 1 and len(edit_spec.alt_bases) == 1:
                return f"c.{edit_spec.position}{edit_spec.ref_bases}>{edit_spec.alt_bases}"
            return f"c.{edit_spec.position}_{edit_spec.end_position}delins{edit_spec.alt_bases}"
        if edit_spec.edit_type == "insertion":
            if edit_spec.position == 1:
                return f"c.1_1ins{edit_spec.alt_bases}"
            return f"c.{edit_spec.position - 1}_{edit_spec.position}ins{edit_spec.alt_bases}"
        if edit_spec.edit_type == "deletion":
            if edit_spec.delete_length == 1:
                return f"c.{edit_spec.position}del{edit_spec.ref_bases}"
            return f"c.{edit_spec.position}_{edit_spec.end_position}del"

    # Pair mode: derive minimal differing span
    left = 0
    min_len = min(len(wt_dna), len(mut_dna))
    while left < min_len and wt_dna[left] == mut_dna[left]:
        left += 1

    wt_end = len(wt_dna)
    mut_end = len(mut_dna)
    while wt_end > left and mut_end > left and wt_dna[wt_end - 1] == mut_dna[mut_end - 1]:
        wt_end -= 1
        mut_end -= 1

    wt_span = wt_dna[left:wt_end]
    mut_span = mut_dna[left:mut_end]
    pos_1 = left + 1

    if len(wt_span) == 1 and len(mut_span) == 1:
        return f"c.{pos_1}{wt_span}>{mut_span}"
    if not wt_span and mut_span:
        if pos_1 == 1:
            return f"c.1_1ins{mut_span}"
        return f"c.{pos_1 - 1}_{pos_1}ins{mut_span}"
    if wt_span and not mut_span:
        if len(wt_span) == 1:
            return f"c.{pos_1}del{wt_span}"
        return f"c.{pos_1}_{wt_end}del"
    return f"c.{pos_1}_{wt_end}delins{mut_span}"


def build_property_change(wt_aa1: str, mut_aa1: str) -> dict:
    """Summarize biochemical property class transition for a missense change."""
    wt_label, wt_simple = _simple_property_class(wt_aa1)
    mut_label, mut_simple = _simple_property_class(mut_aa1)
    changed = wt_simple != mut_simple
    if changed:
        summary = f"{wt_simple} -> {mut_simple} ({wt_label} -> {mut_label})"
    else:
        summary = f"Same class: {wt_simple} ({wt_label})"
    return {
        "wt_amino_acid": _aa_code3(wt_aa1),
        "mut_amino_acid": _aa_code3(mut_aa1),
        "wt_group_label": wt_label,
        "mut_group_label": mut_label,
        "wt_simple_class": wt_simple,
        "mut_simple_class": mut_simple,
        "changed": changed,
        "summary": summary,
    }


def classify_consequence(
    wt_coding_dna: str,
    mut_coding_dna: str,
    wt_translation: dict,
    mut_translation: dict,
    reading_frame: int = 1,
    edit_spec: Optional[EditSpec] = None,
    genetic_code: int = 1,
) -> dict:
    """Deterministically classify the molecular consequence of WT -> MUT.

    Args:
        wt_coding_dna: 5'->3' wildtype coding DNA sequence.
        mut_coding_dna: 5'->3' mutant coding DNA sequence.
        wt_translation: Output dict from `rna.translation.translate_rna`.
        mut_translation: Output dict from `rna.translation.translate_rna`.
        reading_frame: 1, 2, or 3.
        edit_spec: Optional `EditSpec` when run in single-edit mode.

    Returns:
        Dict with consequence key, label, description, notations, affected
        codon range, property change (for missense), and frameshift info.
    """
    offset = reading_frame - 1
    start_codons = get_genetic_code(genetic_code).start_codons
    dna_notation = format_dna_notation(wt_coding_dna, mut_coding_dna, edit_spec=edit_spec)
    wt_prot = wt_translation["protein_sequence"]
    mut_prot = mut_translation["protein_sequence"]
    wt_aa_len = wt_translation["amino_acid_length"]
    mut_aa_len = mut_translation["amino_acid_length"]
    length_delta_nt = len(mut_coding_dna) - len(wt_coding_dna)
    length_delta_aa = mut_aa_len - wt_aa_len

    # 1. Exact DNA equality
    if wt_coding_dna == mut_coding_dna:
        return {
            "consequence": "no_change",
            "consequence_label": CONSEQUENCE_LABELS["no_change"],
            "description": "Wildtype and mutant coding DNA sequences are identical.",
            "dna_notation": "c.=",
            "protein_notation": "p.=",
            "affected_codon_range": None,
            "property_change": None,
            "frameshift_info": None,
            "affects_start_codon": False,
            "affects_stop_codon": False,
            "introduces_premature_stop": False,
            "length_delta_nt": 0,
            "length_delta_aa": 0,
        }

    wt_codons = _codon_slice(wt_coding_dna, offset)
    mut_codons = _codon_slice(mut_coding_dna, offset)
    wt_stop_idx = wt_translation["stop_codon_index"]  # 1-based codon index or None
    mut_stop_idx = mut_translation["stop_codon_index"]

    # 2. Length changed by non-multiple of 3 -> frameshift (unless ambiguous)
    if length_delta_nt % 3 != 0:
        min_codons = min(len(wt_codons), len(mut_codons))
        first_diff_codon = None
        for idx in range(min_codons):
            if wt_codons[idx] != mut_codons[idx]:
                first_diff_codon = idx + 1  # 1-based
                break
        if first_diff_codon is None:
            first_diff_codon = min_codons + 1

        # If change is strictly downstream of wildtype stop codon, protein is unchanged
        if wt_stop_idx is not None and first_diff_codon > wt_stop_idx:
            return {
                "consequence": "no_change",
                "consequence_label": CONSEQUENCE_LABELS["no_change"],
                "description": (
                    f"DNA indel ({length_delta_nt:+d} nt) occurs downstream of the wildtype "
                    f"stop codon (codon {wt_stop_idx}); translated protein sequence is unchanged."
                ),
                "dna_notation": dna_notation,
                "protein_notation": "p.=",
                "affected_codon_range": {"start_codon": first_diff_codon, "end_codon": first_diff_codon},
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": False,
                "affects_stop_codon": False,
                "introduces_premature_stop": False,
                "length_delta_nt": length_delta_nt,
                "length_delta_aa": length_delta_aa,
            }

        wt_ref_codon = wt_codons[first_diff_codon - 1] if first_diff_codon <= len(wt_codons) else ""
        mut_ref_codon = mut_codons[first_diff_codon - 1] if first_diff_codon <= len(mut_codons) else ""
        wt_aa1, wt_aa3 = _code3_from_codon(wt_ref_codon, genetic_code)
        is_ambig = _has_ambiguous(wt_ref_codon) or _has_ambiguous(mut_ref_codon)

        premature_stop = (
            mut_translation["terminated_at_stop"]
            and (wt_stop_idx is None or (mut_stop_idx is not None and mut_stop_idx < wt_stop_idx))
        )
        new_stop_found = mut_translation["terminated_at_stop"]
        affects_start = first_diff_codon == 1 and wt_ref_codon in start_codons and mut_ref_codon not in start_codons
        affects_stop = wt_stop_idx is not None and first_diff_codon == wt_stop_idx

        if is_ambig:
            return {
                "consequence": "ambiguous_or_indeterminate",
                "consequence_label": CONSEQUENCE_LABELS["ambiguous_or_indeterminate"],
                "description": (
                    f"Frameshifting change ({length_delta_nt:+d} nt) at codon {first_diff_codon} "
                    "involves IUPAC ambiguous base(s), preventing deterministic residue classification."
                ),
                "dna_notation": dna_notation,
                "protein_notation": f"p.{wt_aa3}{first_diff_codon}fs?",
                "affected_codon_range": {"start_codon": first_diff_codon, "end_codon": max(len(mut_codons), first_diff_codon)},
                "property_change": None,
                "frameshift_info": {
                    "length_delta_nt": length_delta_nt,
                    "premature_stop_detected": premature_stop,
                    "new_stop_found": new_stop_found,
                    "wt_stop_codon_index": wt_stop_idx,
                    "mut_stop_codon_index": mut_stop_idx,
                    "wt_stop_codon": wt_translation["stop_codon"],
                    "mut_stop_codon": mut_translation["stop_codon"],
                },
                "affects_start_codon": affects_start,
                "affects_stop_codon": affects_stop,
                "introduces_premature_stop": premature_stop,
                "length_delta_nt": length_delta_nt,
                "length_delta_aa": length_delta_aa,
            }

        prot_notation = f"p.{wt_aa3}{first_diff_codon}fs"
        if premature_stop:
            stop_note = (
                f"Introduces a premature stop codon ({mut_translation['stop_codon']}) "
                f"at mutant codon {mut_stop_idx} (protein length delta: {length_delta_aa:+d} aa)."
            )
        elif new_stop_found:
            stop_note = (
                f"Terminates at mutant stop codon ({mut_translation['stop_codon']}) "
                f"at codon {mut_stop_idx} (protein length delta: {length_delta_aa:+d} aa)."
            )
        else:
            stop_note = (
                f"No downstream stop codon detected within the provided sequence "
                f"(protein length delta: {length_delta_aa:+d} aa)."
            )

        return {
            "consequence": "frameshift",
            "consequence_label": CONSEQUENCE_LABELS["frameshift"],
            "description": (
                f"Reading-frame shift ({length_delta_nt:+d} nt) starting at codon {first_diff_codon} "
                f"({wt_aa3}{first_diff_codon}). {stop_note}"
            ),
            "dna_notation": dna_notation,
            "protein_notation": prot_notation,
            "affected_codon_range": {
                "start_codon": first_diff_codon,
                "end_codon": mut_stop_idx if mut_stop_idx is not None else len(mut_codons),
            },
            "property_change": None,
            "frameshift_info": {
                "length_delta_nt": length_delta_nt,
                "premature_stop_detected": premature_stop,
                "new_stop_found": new_stop_found,
                "wt_stop_codon_index": wt_stop_idx,
                "mut_stop_codon_index": mut_stop_idx,
                "wt_stop_codon": wt_translation["stop_codon"],
                "mut_stop_codon": mut_translation["stop_codon"],
            },
            "affects_start_codon": affects_start,
            "affects_stop_codon": affects_stop,
            "introduces_premature_stop": premature_stop,
            "length_delta_nt": length_delta_nt,
            "length_delta_aa": length_delta_aa,
        }

    # 3. In-frame insertion or deletion (length_delta_nt != 0 and % 3 == 0)
    if length_delta_nt != 0:
        is_ins = length_delta_nt > 0
        codon_delta = abs(length_delta_nt) // 3

        # Identify first differing DNA base and trailing matching bases
        left = 0
        min_len = min(len(wt_coding_dna), len(mut_coding_dna))
        while left < min_len and wt_coding_dna[left] == mut_coding_dna[left]:
            left += 1
        start_codon = max(1, (max(0, left - offset) // 3) + 1)
        end_codon = start_codon if is_ins else start_codon + codon_delta - 1

        # Extract inserted/deleted segment ambiguity check
        wt_end = len(wt_coding_dna)
        mut_end = len(mut_coding_dna)
        while wt_end > left and mut_end > left and wt_coding_dna[wt_end - 1] == mut_coding_dna[mut_end - 1]:
            wt_end -= 1
            mut_end -= 1
        changed_segment = mut_coding_dna[left:mut_end] if is_ins else wt_coding_dna[left:wt_end]

        affects_start = start_codon == 1 and bool(wt_codons[:1]) and wt_codons[0] in start_codons and (not mut_codons[:1] or mut_codons[0] not in start_codons)
        affects_stop = wt_stop_idx is not None and start_codon <= wt_stop_idx <= end_codon
        premature_stop = (
            mut_translation["terminated_at_stop"]
            and wt_stop_idx is not None
            and mut_stop_idx is not None
            and mut_stop_idx < wt_stop_idx + (codon_delta if is_ins else -codon_delta)
        )

        # If strictly beyond WT stop codon
        if wt_stop_idx is not None and start_codon > wt_stop_idx:
            return {
                "consequence": "no_change",
                "consequence_label": CONSEQUENCE_LABELS["no_change"],
                "description": (
                    f"In-frame {'insertion' if is_ins else 'deletion'} ({length_delta_nt:+d} nt) "
                    f"occurs downstream of the wildtype stop codon (codon {wt_stop_idx}); protein is unchanged."
                ),
                "dna_notation": dna_notation,
                "protein_notation": "p.=",
                "affected_codon_range": {"start_codon": start_codon, "end_codon": end_codon},
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": False,
                "affects_stop_codon": False,
                "introduces_premature_stop": False,
                "length_delta_nt": length_delta_nt,
                "length_delta_aa": length_delta_aa,
            }

        if _has_ambiguous(changed_segment):
            return {
                "consequence": "ambiguous_or_indeterminate",
                "consequence_label": CONSEQUENCE_LABELS["ambiguous_or_indeterminate"],
                "description": (
                    f"In-frame {'insertion' if is_ins else 'deletion'} ({length_delta_nt:+d} nt) "
                    "contains IUPAC ambiguous base(s), preventing deterministic codon classification."
                ),
                "dna_notation": dna_notation,
                "protein_notation": f"p.{start_codon}{'ins' if is_ins else 'del'}X",
                "affected_codon_range": {"start_codon": start_codon, "end_codon": end_codon},
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": affects_start,
                "affects_stop_codon": affects_stop,
                "introduces_premature_stop": premature_stop,
                "length_delta_nt": length_delta_nt,
                "length_delta_aa": length_delta_aa,
            }

        if is_ins:
            ins_codons = mut_codons[start_codon - 1:start_codon - 1 + codon_delta]
            ins_aa3 = "".join(_code3_from_codon(c, genetic_code)[1] for c in ins_codons)
            prev_aa3 = _code3_from_codon(wt_codons[start_codon - 2], genetic_code)[1] if start_codon > 1 and start_codon - 2 < len(wt_codons) else None
            curr_aa3 = _code3_from_codon(wt_codons[start_codon - 1], genetic_code)[1] if start_codon - 1 < len(wt_codons) else None
            if prev_aa3 and curr_aa3:
                prot_notation = f"p.{prev_aa3}{start_codon - 1}_{curr_aa3}{start_codon}ins{ins_aa3}"
            else:
                prot_notation = f"p.{start_codon}ins{ins_aa3}"
            return {
                "consequence": "in_frame_insertion",
                "consequence_label": CONSEQUENCE_LABELS["in_frame_insertion"],
                "description": (
                    f"In-frame insertion of {length_delta_nt} nt ({codon_delta} codon(s): {ins_aa3}) "
                    f"preserving the reading frame (protein length delta: {length_delta_aa:+d} aa)."
                ),
                "dna_notation": dna_notation,
                "protein_notation": prot_notation,
                "affected_codon_range": {"start_codon": start_codon, "end_codon": start_codon + codon_delta - 1},
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": affects_start,
                "affects_stop_codon": affects_stop,
                "introduces_premature_stop": premature_stop,
                "length_delta_nt": length_delta_nt,
                "length_delta_aa": length_delta_aa,
            }

        # In-frame deletion
        del_codons = wt_codons[start_codon - 1:start_codon - 1 + codon_delta]
        first_aa3 = _code3_from_codon(del_codons[0], genetic_code)[1] if del_codons else "Xaa"
        if codon_delta == 1:
            prot_notation = f"p.{first_aa3}{start_codon}del"
        else:
            last_aa3 = _code3_from_codon(del_codons[-1], genetic_code)[1] if del_codons else "Xaa"
            prot_notation = f"p.{first_aa3}{start_codon}_{last_aa3}{end_codon}del"
        return {
            "consequence": "in_frame_deletion",
            "consequence_label": CONSEQUENCE_LABELS["in_frame_deletion"],
            "description": (
                f"In-frame deletion of {abs(length_delta_nt)} nt ({codon_delta} codon(s)) "
                f"preserving the reading frame (protein length delta: {length_delta_aa:+d} aa)."
            ),
            "dna_notation": dna_notation,
            "protein_notation": prot_notation,
            "affected_codon_range": {"start_codon": start_codon, "end_codon": end_codon},
            "property_change": None,
            "frameshift_info": None,
            "affects_start_codon": affects_start,
            "affects_stop_codon": affects_stop,
            "introduces_premature_stop": premature_stop,
            "length_delta_nt": length_delta_nt,
            "length_delta_aa": length_delta_aa,
        }

    # 4. Equal-length substitution(s)
    changed_codons = []
    for idx in range(min(len(wt_codons), len(mut_codons))):
        if wt_codons[idx] != mut_codons[idx]:
            wt_c = wt_codons[idx]
            mut_c = mut_codons[idx]
            wt_aa1, wt_aa3 = _code3_from_codon(wt_c, genetic_code)
            mut_aa1, mut_aa3 = _code3_from_codon(mut_c, genetic_code)
            changed_codons.append({
                "codon_index": idx + 1,
                "wt_codon": wt_c,
                "mut_codon": mut_c,
                "wt_aa1": wt_aa1,
                "wt_aa3": wt_aa3,
                "mut_aa1": mut_aa1,
                "mut_aa3": mut_aa3,
                "is_ambig": _has_ambiguous(wt_c) or _has_ambiguous(mut_c),
            })

    if not changed_codons:
        # Difference occurred only in skipped leading bases or trailing partial codon
        return {
            "consequence": "no_change",
            "consequence_label": CONSEQUENCE_LABELS["no_change"],
            "description": (
                "DNA change lies outside complete codons in the selected reading frame "
                "(leading skipped base(s) or trailing partial codon)."
            ),
            "dna_notation": dna_notation,
            "protein_notation": "p.=",
            "affected_codon_range": None,
            "property_change": None,
            "frameshift_info": None,
            "affects_start_codon": False,
            "affects_stop_codon": False,
            "introduces_premature_stop": False,
            "length_delta_nt": 0,
            "length_delta_aa": 0,
        }

    first_chg = changed_codons[0]
    last_chg = changed_codons[-1]
    codon_range = {"start_codon": first_chg["codon_index"], "end_codon": last_chg["codon_index"]}

    # If all changed codons are strictly after the wildtype stop codon
    if wt_stop_idx is not None and first_chg["codon_index"] > wt_stop_idx:
        return {
            "consequence": "no_change",
            "consequence_label": CONSEQUENCE_LABELS["no_change"],
            "description": (
                f"Substitution occurs downstream of the wildtype stop codon (codon {wt_stop_idx}); "
                "translated protein sequence is unchanged."
            ),
            "dna_notation": dna_notation,
            "protein_notation": "p.=",
            "affected_codon_range": codon_range,
            "property_change": None,
            "frameshift_info": None,
            "affects_start_codon": False,
            "affects_stop_codon": False,
            "introduces_premature_stop": False,
            "length_delta_nt": 0,
            "length_delta_aa": 0,
        }

    # Check if any affected codon up to/including WT stop is ambiguous
    relevant_changes = [
        c for c in changed_codons
        if wt_stop_idx is None or c["codon_index"] <= wt_stop_idx
    ]
    if any(c["is_ambig"] for c in relevant_changes):
        primary = next(c for c in relevant_changes if c["is_ambig"])
        return {
            "consequence": "ambiguous_or_indeterminate",
            "consequence_label": CONSEQUENCE_LABELS["ambiguous_or_indeterminate"],
            "description": (
                f"Codon {primary['codon_index']} ({primary['wt_codon']} -> {primary['mut_codon']}) "
                "contains IUPAC ambiguous base(s), preventing deterministic amino acid classification."
            ),
            "dna_notation": dna_notation,
            "protein_notation": f"p.{primary['wt_aa3']}{primary['codon_index']}{primary['mut_aa3']}",
            "affected_codon_range": codon_range,
            "property_change": None,
            "frameshift_info": None,
            "affects_start_codon": any(c["codon_index"] == 1 and c["wt_codon"] in start_codons for c in relevant_changes),
            "affects_stop_codon": wt_stop_idx is not None and any(c["codon_index"] == wt_stop_idx for c in relevant_changes),
            "introduces_premature_stop": False,
            "length_delta_nt": 0,
            "length_delta_aa": length_delta_aa,
        }

    # Start loss: codon 1 initiation codon disrupted
    for c in relevant_changes:
        if c["codon_index"] == 1 and c["wt_codon"] in start_codons and c["mut_codon"] not in start_codons:
            return {
                "consequence": "start_loss",
                "consequence_label": CONSEQUENCE_LABELS["start_loss"],
                "description": (
                    f"Initiation codon ATG at codon 1 disrupted ({c['wt_codon']} -> {c['mut_codon']}, "
                    f"Met -> {c['mut_aa3']}). Translation initiation may be abolished or shifted downstream."
                ),
                "dna_notation": dna_notation,
                "protein_notation": f"p.Met1{c['mut_aa3']}",
                "affected_codon_range": codon_range,
                "property_change": build_property_change(c["wt_aa1"], c["mut_aa1"]) if c["mut_aa1"] != "*" else None,
                "frameshift_info": None,
                "affects_start_codon": True,
                "affects_stop_codon": False,
                "introduces_premature_stop": c["mut_aa1"] == "*",
                "length_delta_nt": 0,
                "length_delta_aa": length_delta_aa,
            }

    # Nonsense: premature stop codon introduced before WT stop
    for c in relevant_changes:
        if c["wt_aa1"] != "*" and c["mut_aa1"] == "*":
            return {
                "consequence": "nonsense",
                "consequence_label": CONSEQUENCE_LABELS["nonsense"],
                "description": (
                    f"Premature stop codon ({c['mut_codon']}) introduced at codon {c['codon_index']} "
                    f"replacing {c['wt_aa3']} (protein length delta: {length_delta_aa:+d} aa)."
                ),
                "dna_notation": dna_notation,
                "protein_notation": f"p.{c['wt_aa3']}{c['codon_index']}*",
                "affected_codon_range": codon_range,
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": False,
                "affects_stop_codon": False,
                "introduces_premature_stop": True,
                "length_delta_nt": 0,
                "length_delta_aa": length_delta_aa,
            }

    # Stop loss: terminal stop codon mutated to a sense codon
    for c in relevant_changes:
        if c["wt_aa1"] == "*" and c["mut_aa1"] != "*":
            return {
                "consequence": "stop_loss",
                "consequence_label": CONSEQUENCE_LABELS["stop_loss"],
                "description": (
                    f"Terminal stop codon {c['wt_codon']} at codon {c['codon_index']} changed to "
                    f"{c['mut_codon']} ({c['mut_aa3']}), causing translational readthrough "
                    f"(protein length delta: {length_delta_aa:+d} aa within input sequence)."
                ),
                "dna_notation": dna_notation,
                "protein_notation": f"p.Ter{c['codon_index']}{c['mut_aa3']}",
                "affected_codon_range": codon_range,
                "property_change": None,
                "frameshift_info": None,
                "affects_start_codon": False,
                "affects_stop_codon": True,
                "introduces_premature_stop": False,
                "length_delta_nt": 0,
                "length_delta_aa": length_delta_aa,
            }

    # Missense: one or more amino acids changed
    aa_changes = [c for c in relevant_changes if c["wt_aa1"] != c["mut_aa1"]]
    if aa_changes:
        primary = aa_changes[0]
        prop = build_property_change(primary["wt_aa1"], primary["mut_aa1"])
        if len(aa_changes) == 1:
            prot_notation = f"p.{primary['wt_aa3']}{primary['codon_index']}{primary['mut_aa3']}"
            desc = (
                f"Single amino acid substitution at codon {primary['codon_index']}: "
                f"{primary['wt_codon']} ({primary['wt_aa3']}) -> {primary['mut_codon']} ({primary['mut_aa3']}). "
                f"Property class: {prop['summary']}."
            )
        else:
            last_aa = aa_changes[-1]
            prot_notation = (
                f"p.[{primary['wt_aa3']}{primary['codon_index']}{primary['mut_aa3']};"
                f"{last_aa['wt_aa3']}{last_aa['codon_index']}{last_aa['mut_aa3']}]"
            )
            desc = (
                f"{len(aa_changes)} amino acid substitutions spanning codons "
                f"{primary['codon_index']}–{last_aa['codon_index']}. "
                f"First change property class: {prop['summary']}."
            )
        return {
            "consequence": "missense",
            "consequence_label": CONSEQUENCE_LABELS["missense"],
            "description": desc,
            "dna_notation": dna_notation,
            "protein_notation": prot_notation,
            "affected_codon_range": codon_range,
            "property_change": prop,
            "frameshift_info": None,
            "affects_start_codon": False,
            "affects_stop_codon": False,
            "introduces_premature_stop": False,
            "length_delta_nt": 0,
            "length_delta_aa": length_delta_aa,
        }

    # Synonymous (silent): DNA changed, all amino acids (or stop signal) unchanged
    primary = relevant_changes[0]
    prot_notation = f"p.{primary['wt_aa3']}{primary['codon_index']}="
    if primary["wt_aa1"] == "*":
        desc = (
            f"Synonymous stop-codon substitution at codon {primary['codon_index']}: "
            f"{primary['wt_codon']} -> {primary['mut_codon']} (both encode termination)."
        )
    else:
        desc = (
            f"Silent substitution at codon {primary['codon_index']}: "
            f"{primary['wt_codon']} -> {primary['mut_codon']} (both encode {primary['wt_aa3']})."
        )
    return {
        "consequence": "synonymous",
        "consequence_label": CONSEQUENCE_LABELS["synonymous"],
        "description": desc,
        "dna_notation": dna_notation,
        "protein_notation": prot_notation,
        "affected_codon_range": codon_range,
        "property_change": None,
        "frameshift_info": None,
        "affects_start_codon": False,
        "affects_stop_codon": wt_stop_idx is not None and primary["codon_index"] == wt_stop_idx,
        "introduces_premature_stop": False,
        "length_delta_nt": 0,
        "length_delta_aa": 0,
    }
