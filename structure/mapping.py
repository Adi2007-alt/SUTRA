"""Sequence-to-structure residue mapping using pairwise global alignment.

Reuses ``comparison.alignment.align_sequences`` so Protein Explorer residue
positions link accurately to PDB/mmCIF author residue numbers even when
signal peptides, cloning tags, or missing loops introduce numbering offsets.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from comparison.alignment import align_sequences
from core.version import SUTRA_VERSION
from structure.parser import ChainInfo, StructureInfo


def _select_chain(structure: StructureInfo, chain_id: Optional[str]) -> ChainInfo:
    if not structure.chains:
        raise ValueError("Structure contains no chains.")
    if chain_id:
        for ch in structure.chains:
            if ch.chain_id == chain_id:
                return ch
        available = ", ".join(ch.chain_id for ch in structure.chains)
        raise ValueError(f"Chain '{chain_id}' not found in structure. Available chains: {available}.")
    # Prefer first protein chain, else first chain
    for ch in structure.chains:
        if ch.molecule_type == "protein":
            return ch
    return structure.chains[0]


def map_sequence_to_chain(
    protein_sequence: str,
    structure: StructureInfo,
    chain_id: Optional[str] = None,
    sequence_id: str = "QUERY",
) -> dict:
    """Align a query protein sequence onto a parsed structure chain.

    Returns a dictionary containing alignment metrics, detected N-terminal
    offset (e.g. cleaved signal peptide length), coverage metrics, and a
    per-residue mapping linking 1-based query positions to PDB author residue
    numbers, insertion codes, and CA coordinates.
    """
    if not protein_sequence or not isinstance(protein_sequence, str):
        raise ValueError("Query protein sequence is empty.")
    query = "".join(protein_sequence.split()).upper().rstrip("*")
    if not query:
        raise ValueError("Query protein sequence is empty after cleaning.")

    chain = _select_chain(structure, chain_id)
    if not chain.sequence:
        raise ValueError(f"Selected chain '{chain.chain_id}' has no residue sequence.")

    aln = align_sequences(
        seq_a=query,
        seq_b=chain.sequence,
        mode="global",
        match_score=2.0,
        mismatch_score=-1.0,
        gap_open=-5.0,
        gap_extend=-1.0,
        sequence_a_id=sequence_id,
        sequence_b_id=f"{structure.pdb_id or 'STRUCT'}:{chain.chain_id}",
    )

    aligned_q = aln["aligned_a"]
    aligned_s = aln["aligned_b"]

    mappings: list[dict] = []
    q_idx = 0
    s_idx = 0
    exact_matches = 0
    mismatches = 0
    first_mapped_q: Optional[int] = None
    first_mapped_res_label: Optional[str] = None

    for q_ch, s_ch in zip(aligned_q, aligned_s):
        has_q = q_ch != "-"
        has_s = s_ch != "-"
        if has_q:
            q_idx += 1
        if has_s:
            s_idx += 1
            res = chain.residues[s_idx - 1]
        else:
            res = None

        if has_q and has_s:
            if q_ch == s_ch:
                status = "exact"
                exact_matches += 1
            else:
                status = "mismatch"
                mismatches += 1
            if first_mapped_q is None:
                first_mapped_q = q_idx
                first_mapped_res_label = res.res_label if res else None
        elif has_q:
            status = "query_only"
        else:
            status = "structure_only"

        mappings.append({
            "query_index": q_idx if has_q else None,
            "query_aa": q_ch if has_q else None,
            "chain_seq_index": s_idx if has_s else None,
            "chain_aa": s_ch if has_s else None,
            "pdb_resseq": res.pdb_resseq if res else None,
            "icode": res.icode if res else None,
            "pdb_res_label": res.res_label if res else None,
            "pdb_resname": res.resname if res else None,
            "match_status": status,
            "has_ca": res.has_ca if res else False,
            "ca_coords": list(res.ca_coords) if (res and res.ca_coords) else None,
        })

    n_terminal_offset = (first_mapped_q - 1) if first_mapped_q is not None else 0
    aligned_pairs = exact_matches + mismatches
    query_coverage = (aligned_pairs / len(query) * 100.0) if query else 0.0
    structure_coverage = (aligned_pairs / chain.length * 100.0) if chain.length else 0.0

    return {
        "sequence_id": sequence_id,
        "chain_id": chain.chain_id,
        "pdb_id": structure.pdb_id,
        "query_length": len(query),
        "chain_length": chain.length,
        "n_terminal_offset": n_terminal_offset,
        "first_mapped_query_pos": first_mapped_q,
        "first_mapped_pdb_res_label": first_mapped_res_label,
        "alignment_score": aln["alignment_score"],
        "percent_identity_aligned": aln["percent_identity_aligned"],
        "percent_identity_ungapped": aln["percent_identity_ungapped"],
        "query_coverage_percent": round(query_coverage, 2),
        "structure_coverage_percent": round(structure_coverage, 2),
        "exact_matches": exact_matches,
        "mismatches": mismatches,
        "aligned_query": aligned_q,
        "aligned_chain": aligned_s,
        "midline": aln["midline"],
        "gaps_in_structure": chain.gaps,
        "mapping": mappings,
        "provenance": {
            "source_type": "computed-by-SUTRA",
            "origin_tag": "computed-by-SUTRA",
            "method": "Global Needleman-Wunsch alignment via comparison.alignment",
            "structure_source": structure.provenance.get("source", "unknown"),
            "sutra_version": SUTRA_VERSION,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "notes": (
                "Residue mapping aligns the query sequence to modeled ATOM coordinates "
                "in the selected chain. Leading unmapped query residues (n_terminal_offset) "
                "commonly correspond to cleaved signal peptides, propeptides, or unmodeled termini."
            ),
        },
    }
