"""PDB and mmCIF structure parser for SŪTRA.

Pure-Python parser extracting metadata, chains, residues, CA coordinates,
missing-residue numbering gaps, HETATM ligands/ions, water counts, and
disulfide bonds (from explicit SSBOND / struct_conn records and optional
SG-SG geometry inference <= 2.3 Å).

Every annotation explicitly distinguishes file-parsed data
(``"parsed_from_file"`` / ``"SSBOND_record"``) from inferred geometry
(``"geometry_inferred"``).
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from core.version import SUTRA_VERSION

MAX_STRUCTURE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_STRUCTURE_ATOMS = 150_000
DISULFIDE_MAX_SG_DIST = 2.3  # Angstroms

AA_3_TO_1: dict[str, str] = {
    "ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C",
    "GLN": "Q", "GLU": "E", "GLY": "G", "HIS": "H", "ILE": "I",
    "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P",
    "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y", "VAL": "V",
    # Common modified / non-standard amino acids
    "MSE": "M", "SEC": "U", "PYL": "O", "ASX": "B", "GLX": "Z",
    "HYP": "P", "SEP": "S", "TPO": "T", "PTR": "Y", "UNK": "X",
}

NUCLEIC_3_TO_1: dict[str, str] = {
    "A": "A", "C": "C", "G": "G", "T": "T", "U": "U",
    "DA": "A", "DC": "C", "DG": "G", "DT": "T", "DU": "U",
    "ADE": "A", "CYT": "C", "GUA": "G", "THY": "T", "URA": "U",
}

WATER_RESNAMES = frozenset({"HOH", "WAT", "H2O", "DOD", "TIP", "SOL"})
COMMON_IONS = frozenset({
    "ZN", "CA", "MG", "NA", "CL", "K", "FE", "FE2", "MN", "CU", "CU1",
    "CO", "NI", "HG", "CD", "BR", "IOD", "SR", "BA", "CS", "LI", "RB",
})

BACKBONE_ATOMS = frozenset({"N", "CA", "C", "O"})
FULL_BACKBONE_THRESHOLD = 0.8  # >= 80% of protein residues have N, CA, C, O

STRUCTURE_ASSUMPTIONS = [
    "Only the first MODEL is parsed when a multi-model file (e.g., NMR ensemble) is provided.",
    "Alternate location indicators (altloc) keep the primary conformer (blank or 'A').",
    "Missing-residue gaps are detected strictly from integer jumps (>1) in author residue "
    "numbering within the same chain; insertion codes are preserved in labels.",
    "Disulfide bonds from SSBOND (PDB) or struct_conn disulf (mmCIF) records are tagged "
    "'SSBOND_record'. Additional CYS-CYS pairs with SG-SG distance <= 2.3 A are tagged "
    "'geometry_inferred'.",
    "HETATM water molecules (HOH/WAT/etc.) are summarized as water_count rather than "
    "listed individually as ligands.",
]


class StructureParseError(ValueError):
    """Raised when PDB or mmCIF input is empty, oversized, or malformed."""


@dataclass
class ResidueInfo:
    chain_id: str
    seq_index: int
    pdb_resseq: int
    icode: str
    res_label: str
    resname: str
    code_1: str
    molecule_type: str
    atom_count: int
    has_ca: bool
    ca_coords: Optional[tuple[float, float, float]] = None
    sg_coords: Optional[tuple[float, float, float]] = None


@dataclass
class ChainInfo:
    chain_id: str
    molecule_type: str
    sequence: str
    length: int
    residues: list[ResidueInfo] = field(default_factory=list)
    gaps: list[dict] = field(default_factory=list)
    has_full_backbone: bool = False
    render_hint: str = "stick"
    backbone_coverage_fraction: float = 0.0


@dataclass
class LigandInfo:
    name: str
    chain_id: str
    resseq: int
    icode: str
    atom_count: int
    is_ion: bool


@dataclass
class DisulfideBond:
    chain_1: str
    res_1: int
    icode_1: str
    res_1_label: str
    chain_2: str
    res_2: int
    icode_2: str
    res_2_label: str
    distance_angstrom: Optional[float]
    source: str  # "SSBOND_record" or "geometry_inferred"


@dataclass
class StructureInfo:
    format: str
    pdb_id: Optional[str]
    title: Optional[str]
    classification: Optional[str]
    experimental_method: Optional[str]
    resolution_angstrom: Optional[float]
    atom_count: int
    hetatm_count: int
    water_count: int
    chains: list[ChainInfo] = field(default_factory=list)
    ligands: list[LigandInfo] = field(default_factory=list)
    disulfide_bonds: list[DisulfideBond] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    has_full_backbone: bool = False
    render_hint: str = "stick"

    def to_dict(self) -> dict:
        data = asdict(self)
        # Omit raw sg_coords from serialized API response to keep payload compact
        for ch in data["chains"]:
            for res in ch["residues"]:
                res.pop("sg_coords", None)
        return data


def _format_res_label(resseq: int, icode: str) -> str:
    return f"{resseq}{icode}" if icode else str(resseq)


def _euclidean(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _detect_format(text: str) -> str:
    for raw_line in text.splitlines()[:200]:
        s = raw_line.strip()
        if not s:
            continue
        if s.startswith("data_") or s.startswith("_atom_site.") or s == "loop_":
            return "mmcif"
        if s.startswith(("HEADER", "TITLE ", "ATOM  ", "HETATM", "REMARK", "EXPDTA", "MODEL ")):
            return "pdb"
    if "_atom_site." in text:
        return "mmcif"
    return "pdb"


def _classify_residue(resname: str) -> tuple[str, str]:
    rn = resname.upper()
    if rn in AA_3_TO_1:
        return AA_3_TO_1[rn], "protein"
    if rn in NUCLEIC_3_TO_1:
        return NUCLEIC_3_TO_1[rn], "nucleic"
    return "X", "other"


def _finalize_structure(
    fmt: str,
    pdb_id: Optional[str],
    title: Optional[str],
    classification: Optional[str],
    experimental_method: Optional[str],
    resolution_angstrom: Optional[float],
    atom_count: int,
    hetatm_count: int,
    water_keys: set[tuple[str, int, str]],
    residue_buckets: dict[str, dict[tuple[int, str], dict]],
    ligand_buckets: dict[tuple[str, str, int, str], int],
    ssbond_records: list[DisulfideBond],
    warnings: list[str],
    source_label: str,
    infer_disulfides: bool,
) -> StructureInfo:
    if atom_count == 0:
        raise StructureParseError(
            f"No ATOM coordinate records found in {fmt.upper()} input. "
            "Check that the file is a valid PDB or mmCIF structure."
        )

    chains: list[ChainInfo] = []
    cys_sg_lookup: dict[tuple[str, int, str], tuple[float, float, float]] = {}

    for chain_id, res_map in residue_buckets.items():
        residues: list[ResidueInfo] = []
        gaps: list[dict] = []
        type_counts = {"protein": 0, "nucleic": 0, "other": 0}
        prev_res: Optional[ResidueInfo] = None

        for seq_idx, ((resseq, icode), info) in enumerate(res_map.items(), start=1):
            code_1, mol_type = _classify_residue(info["resname"])
            type_counts[mol_type] += 1
            res_label = _format_res_label(resseq, icode)
            res = ResidueInfo(
                chain_id=chain_id,
                seq_index=seq_idx,
                pdb_resseq=resseq,
                icode=icode,
                res_label=res_label,
                resname=info["resname"],
                code_1=code_1,
                molecule_type=mol_type,
                atom_count=info["atom_count"],
                has_ca=info["ca_coords"] is not None,
                ca_coords=info["ca_coords"],
                sg_coords=info["sg_coords"],
            )
            residues.append(res)

            if info["resname"].upper() == "CYS" and info["sg_coords"] is not None:
                cys_sg_lookup[(chain_id, resseq, icode)] = info["sg_coords"]

            if prev_res is not None and resseq > prev_res.pdb_resseq + 1:
                gaps.append({
                    "after_res_label": prev_res.res_label,
                    "before_res_label": res_label,
                    "after_resseq": prev_res.pdb_resseq,
                    "before_resseq": resseq,
                    "missing_estimate": resseq - prev_res.pdb_resseq - 1,
                })
            prev_res = res

        # Majority chain molecule type
        chain_mol_type = max(type_counts.items(), key=lambda kv: kv[1])[0]
        seq_str = "".join(r.code_1 for r in residues)

        # Detect peptide backbone completeness (N, CA, C, O)
        chain_has_full_bb = False
        chain_bb_fraction = 0.0
        if chain_mol_type == "protein" and residues:
            prot_entries = [
                info for info in res_map.values()
                if _classify_residue(info["resname"])[1] == "protein"
            ]
            if prot_entries:
                full_cnt = sum(
                    1 for info in prot_entries
                    if BACKBONE_ATOMS.issubset(info.get("backbone_atoms", ()))
                )
                chain_bb_fraction = round(full_cnt / len(prot_entries), 3)
                chain_has_full_bb = chain_bb_fraction >= FULL_BACKBONE_THRESHOLD
            if chain_has_full_bb:
                chain_render_hint = "cartoon"
            else:
                max_atoms = max((r.atom_count for r in residues), default=0)
                chain_render_hint = "sphere" if max_atoms <= 1 else "stick"
        else:
            max_atoms = max((r.atom_count for r in residues), default=0)
            chain_render_hint = "stick" if max_atoms > 1 else "sphere"

        chains.append(
            ChainInfo(
                chain_id=chain_id,
                molecule_type=chain_mol_type,
                sequence=seq_str,
                length=len(residues),
                residues=residues,
                gaps=gaps,
                has_full_backbone=chain_has_full_bb,
                render_hint=chain_render_hint,
                backbone_coverage_fraction=chain_bb_fraction,
            )
        )

    ligands = [
        LigandInfo(
            name=name,
            chain_id=chain_id,
            resseq=resseq,
            icode=icode,
            atom_count=cnt,
            is_ion=name.upper() in COMMON_IONS,
        )
        for (name, chain_id, resseq, icode), cnt in ligand_buckets.items()
    ]

    # Annotate distances on SSBOND records & avoid duplicating in geometry inference
    disulfides: list[DisulfideBond] = []
    seen_pairs: set[frozenset[tuple[str, int, str]]] = set()
    for bond in ssbond_records:
        k1 = (bond.chain_1, bond.res_1, bond.icode_1)
        k2 = (bond.chain_2, bond.res_2, bond.icode_2)
        pair_key = frozenset((k1, k2))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        dist = None
        if k1 in cys_sg_lookup and k2 in cys_sg_lookup:
            dist = round(_euclidean(cys_sg_lookup[k1], cys_sg_lookup[k2]), 3)
        disulfides.append(
            DisulfideBond(
                chain_1=bond.chain_1,
                res_1=bond.res_1,
                icode_1=bond.icode_1,
                res_1_label=bond.res_1_label,
                chain_2=bond.chain_2,
                res_2=bond.res_2,
                icode_2=bond.icode_2,
                res_2_label=bond.res_2_label,
                distance_angstrom=dist,
                source="SSBOND_record",
            )
        )

    if infer_disulfides and len(cys_sg_lookup) >= 2:
        cys_keys = list(cys_sg_lookup.keys())
        for i in range(len(cys_keys)):
            k1 = cys_keys[i]
            c1 = cys_sg_lookup[k1]
            for j in range(i + 1, len(cys_keys)):
                k2 = cys_keys[j]
                pair_key = frozenset((k1, k2))
                if pair_key in seen_pairs:
                    continue
                dist = _euclidean(c1, cys_sg_lookup[k2])
                if dist <= DISULFIDE_MAX_SG_DIST:
                    seen_pairs.add(pair_key)
                    disulfides.append(
                        DisulfideBond(
                            chain_1=k1[0],
                            res_1=k1[1],
                            icode_1=k1[2],
                            res_1_label=_format_res_label(k1[1], k1[2]),
                            chain_2=k2[0],
                            res_2=k2[1],
                            icode_2=k2[2],
                            res_2_label=_format_res_label(k2[1], k2[2]),
                            distance_angstrom=round(dist, 3),
                            source="geometry_inferred",
                        )
                    )

    protein_chains = [ch for ch in chains if ch.molecule_type == "protein"]
    if protein_chains:
        struct_has_full_backbone = all(ch.has_full_backbone for ch in protein_chains)
        if struct_has_full_backbone:
            struct_render_hint = "cartoon"
        else:
            incomplete_ids = [ch.chain_id for ch in protein_chains if not ch.has_full_backbone]
            max_prot_atoms = max(
                (r.atom_count for ch in protein_chains for r in ch.residues),
                default=0,
            )
            struct_render_hint = "sphere" if max_prot_atoms <= 1 else "stick"
            warnings.append(
                f"Incomplete peptide backbone (missing N/CA/C/O atoms) in chain(s) "
                f"{', '.join(incomplete_ids)}; Cartoon ribbon rendering is unavailable — "
                f"defaulting to '{struct_render_hint}' representation."
            )
    else:
        struct_has_full_backbone = False
        struct_render_hint = "stick" if any(
            r.atom_count > 1 for ch in chains for r in ch.residues
        ) else "sphere"

    if any(ch.gaps for ch in chains):
        total_gaps = sum(len(ch.gaps) for ch in chains)
        warnings.append(
            f"Detected {total_gaps} residue numbering gap(s); missing loops or unmodeled regions may be present."
        )

    provenance = {
        "source_type": "parsed_from_file",
        "origin_tag": "parsed_from_file",
        "source": source_label,
        "format": fmt,
        "pdb_id": pdb_id,
        "parser": f"SUTRA v{SUTRA_VERSION} structure.parser",
        "parsed_at_utc": datetime.now(timezone.utc).isoformat(),
        "has_full_backbone": struct_has_full_backbone,
        "render_hint": struct_render_hint,
        "disulfide_geometry_cutoff_angstrom": DISULFIDE_MAX_SG_DIST if infer_disulfides else None,
        "assumptions": list(STRUCTURE_ASSUMPTIONS),
        "limitations": (
            "Parses atomic coordinates and metadata only; does not perform energy minimization, "
            "hydrogen placement, secondary structure prediction, or force-field validation."
        ),
    }

    return StructureInfo(
        format=fmt,
        pdb_id=pdb_id,
        title=title,
        classification=classification,
        experimental_method=experimental_method,
        resolution_angstrom=resolution_angstrom,
        atom_count=atom_count,
        hetatm_count=hetatm_count,
        water_count=len(water_keys),
        chains=chains,
        ligands=ligands,
        disulfide_bonds=disulfides,
        warnings=warnings,
        provenance=provenance,
        has_full_backbone=struct_has_full_backbone,
        render_hint=struct_render_hint,
    )


def _parse_pdb(text: str, source_label: str, infer_disulfides: bool) -> StructureInfo:
    pdb_id: Optional[str] = None
    classification: Optional[str] = None
    title_parts: list[str] = []
    method_parts: list[str] = []
    resolution: Optional[float] = None
    warnings: list[str] = []

    residue_buckets: dict[str, dict[tuple[int, str], dict]] = {}
    ligand_buckets: dict[tuple[str, str, int, str], int] = {}
    water_keys: set[tuple[str, int, str]] = set()
    ssbond_records: list[DisulfideBond] = []

    atom_count = 0
    hetatm_count = 0
    model_count = 0
    stop_atoms = False

    for line in text.splitlines():
        rec = line[:6]
        if rec == "HEADER":
            cls = line[10:50].strip()
            if cls:
                classification = cls
            pid = line[62:66].strip()
            if pid:
                pdb_id = pid.upper()
        elif rec == "TITLE ":
            part = line[10:80].strip()
            if part:
                title_parts.append(part)
        elif rec == "EXPDTA":
            part = line[10:79].strip()
            if part:
                method_parts.append(part)
        elif rec == "REMARK" and line[6:10].strip() == "2":
            m = re.search(r"RESOLUTION\.\s*([0-9]+(?:\.[0-9]+)?)\s*ANGSTROM", line, re.IGNORECASE)
            if m and resolution is None:
                resolution = float(m.group(1))
        elif rec == "SSBOND":
            try:
                c1 = (line[15:16].strip() or "A")
                r1 = int(line[17:21].strip())
                i1 = line[21:22].strip()
                c2 = (line[29:30].strip() or "A")
                r2 = int(line[31:35].strip())
                i2 = line[35:36].strip()
                ssbond_records.append(
                    DisulfideBond(
                        chain_1=c1, res_1=r1, icode_1=i1, res_1_label=_format_res_label(r1, i1),
                        chain_2=c2, res_2=r2, icode_2=i2, res_2_label=_format_res_label(r2, i2),
                        distance_angstrom=None,
                        source="SSBOND_record",
                    )
                )
            except (ValueError, IndexError):
                warnings.append("Skipped malformed SSBOND record.")
        elif rec == "MODEL ":
            model_count += 1
            if model_count > 1:
                stop_atoms = True
        elif rec == "ENDMDL":
            if model_count >= 1:
                stop_atoms = True
        elif rec in ("ATOM  ", "HETATM") and not stop_atoms:
            if len(line) < 54:
                continue
            altloc = line[16:17].strip()
            if altloc not in ("", "A"):
                continue
            try:
                x = float(line[30:38].strip())
                y = float(line[38:46].strip())
                z = float(line[46:54].strip())
                resseq = int(line[22:26].strip())
            except ValueError as exc:
                raise StructureParseError(f"Malformed coordinate line in PDB: {line.strip()}") from exc

            if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                raise StructureParseError(f"Non-finite atomic coordinate in PDB: {line.strip()}")

            atom_name = line[12:16].strip().upper()
            resname = line[17:20].strip().upper() or "UNK"
            chain_id = line[21:22].strip() or "A"
            icode = line[26:27].strip()

            if rec == "ATOM  ":
                atom_count += 1
                if atom_count > MAX_STRUCTURE_ATOMS:
                    raise StructureParseError(
                        f"Structure exceeds maximum allowed atom count ({MAX_STRUCTURE_ATOMS:,})."
                    )
                chain_map = residue_buckets.setdefault(chain_id, {})
                res_entry = chain_map.setdefault(
                    (resseq, icode),
                    {
                        "resname": resname,
                        "atom_count": 0,
                        "ca_coords": None,
                        "sg_coords": None,
                        "backbone_atoms": set(),
                    },
                )
                res_entry["atom_count"] += 1
                if atom_name in BACKBONE_ATOMS:
                    res_entry["backbone_atoms"].add(atom_name)
                if atom_name == "CA" and res_entry["ca_coords"] is None:
                    res_entry["ca_coords"] = (x, y, z)
                elif atom_name == "SG" and res_entry["sg_coords"] is None:
                    res_entry["sg_coords"] = (x, y, z)
            else:
                hetatm_count += 1
                if resname in WATER_RESNAMES:
                    water_keys.add((chain_id, resseq, icode))
                else:
                    lkey = (resname, chain_id, resseq, icode)
                    ligand_buckets[lkey] = ligand_buckets.get(lkey, 0) + 1

    if model_count > 1:
        warnings.append(f"Multi-model PDB detected ({model_count} models); parsed MODEL 1 only.")

    title = " ".join(title_parts).strip() or None
    method = " ".join(method_parts).strip() or None
    return _finalize_structure(
        fmt="pdb",
        pdb_id=pdb_id,
        title=title,
        classification=classification,
        experimental_method=method,
        resolution_angstrom=resolution,
        atom_count=atom_count,
        hetatm_count=hetatm_count,
        water_keys=water_keys,
        residue_buckets=residue_buckets,
        ligand_buckets=ligand_buckets,
        ssbond_records=ssbond_records,
        warnings=warnings,
        source_label=source_label,
        infer_disulfides=infer_disulfides,
    )


def _tokenize_mmcif(text: str) -> list[str]:
    """Tokenize mmCIF content handling comments, quotes, and semicolon text blocks."""
    tokens: list[str] = []
    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line.startswith(";"):
            block = [line[1:]]
            i += 1
            while i < n and not lines[i].startswith(";"):
                block.append(lines[i])
                i += 1
            tokens.append("\n".join(block).strip())
            i += 1
            continue
        pos = 0
        ln = len(line)
        while pos < ln:
            ch = line[pos]
            if ch in " \t\r":
                pos += 1
                continue
            if ch == "#":
                break
            if ch in ("'", '"'):
                quote = ch
                pos += 1
                start = pos
                while pos < ln:
                    if line[pos] == quote and (pos + 1 == ln or line[pos + 1] in " \t\r"):
                        break
                    pos += 1
                tokens.append(line[start:pos])
                pos += 1
            else:
                start = pos
                while pos < ln and line[pos] not in " \t\r":
                    pos += 1
                tokens.append(line[start:pos])
        i += 1
    return tokens


def _cif_clean(val: Optional[str]) -> Optional[str]:
    if val is None or val in (".", "?", ""):
        return None
    return val.strip()


def _parse_mmcif(text: str, source_label: str, infer_disulfides: bool) -> StructureInfo:
    tokens = _tokenize_mmcif(text)
    if not tokens:
        raise StructureParseError("Empty mmCIF content.")

    kv: dict[str, str] = {}
    loops: list[tuple[list[str], list[list[str]]]] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "loop_":
            i += 1
            headers: list[str] = []
            while i < n and tokens[i].startswith("_"):
                headers.append(tokens[i])
                i += 1
            if not headers:
                continue
            rows: list[list[str]] = []
            ncols = len(headers)
            while i < n and tokens[i] != "loop_" and not tokens[i].startswith("_") and not tokens[i].startswith("data_"):
                if i + ncols > n:
                    break
                rows.append(tokens[i:i + ncols])
                i += ncols
            loops.append((headers, rows))
        elif tok.startswith("_") and i + 1 < n:
            kv[tok] = tokens[i + 1]
            i += 2
        else:
            i += 1

    pdb_id = _cif_clean(kv.get("_entry.id"))
    if pdb_id:
        pdb_id = pdb_id.upper()
    title = _cif_clean(kv.get("_struct.title"))
    classification = _cif_clean(kv.get("_struct_keywords.pdbx_keywords"))
    experimental_method = _cif_clean(kv.get("_exptl.method"))
    res_raw = _cif_clean(kv.get("_refine.ls_d_res_high"))
    resolution = None
    if res_raw:
        try:
            rval = float(res_raw)
            if math.isfinite(rval):
                resolution = rval
        except ValueError:
            pass

    residue_buckets: dict[str, dict[tuple[int, str], dict]] = {}
    ligand_buckets: dict[tuple[str, str, int, str], int] = {}
    water_keys: set[tuple[str, int, str]] = set()
    ssbond_records: list[DisulfideBond] = []
    warnings: list[str] = []
    atom_count = 0
    hetatm_count = 0
    first_model: Optional[str] = None
    seen_models: set[str] = set()

    for headers, rows in loops:
        if any(h.startswith("_struct_conn.") for h in headers):
            idx = {h: j for j, h in enumerate(headers)}
            type_i = idx.get("_struct_conn.conn_type_id")
            if type_i is None:
                continue
            for row in rows:
                if row[type_i].lower() != "disulf":
                    continue
                try:
                    c1 = _cif_clean(row[idx["_struct_conn.ptnr1_auth_asym_id"]]) if "_struct_conn.ptnr1_auth_asym_id" in idx else _cif_clean(row[idx["_struct_conn.ptnr1_label_asym_id"]])
                    r1_raw = _cif_clean(row[idx["_struct_conn.ptnr1_auth_seq_id"]]) if "_struct_conn.ptnr1_auth_seq_id" in idx else _cif_clean(row[idx["_struct_conn.ptnr1_label_seq_id"]])
                    i1 = (_cif_clean(row[idx.get("_struct_conn.pdbx_ptnr1_PDB_ins_code", -1)]) if "_struct_conn.pdbx_ptnr1_PDB_ins_code" in idx else None) or ""
                    c2 = _cif_clean(row[idx["_struct_conn.ptnr2_auth_asym_id"]]) if "_struct_conn.ptnr2_auth_asym_id" in idx else _cif_clean(row[idx["_struct_conn.ptnr2_label_asym_id"]])
                    r2_raw = _cif_clean(row[idx["_struct_conn.ptnr2_auth_seq_id"]]) if "_struct_conn.ptnr2_auth_seq_id" in idx else _cif_clean(row[idx["_struct_conn.ptnr2_label_seq_id"]])
                    i2 = (_cif_clean(row[idx.get("_struct_conn.pdbx_ptnr2_PDB_ins_code", -1)]) if "_struct_conn.pdbx_ptnr2_PDB_ins_code" in idx else None) or ""
                    if c1 and r1_raw and c2 and r2_raw:
                        r1, r2 = int(r1_raw), int(r2_raw)
                        ssbond_records.append(
                            DisulfideBond(
                                chain_1=c1, res_1=r1, icode_1=i1, res_1_label=_format_res_label(r1, i1),
                                chain_2=c2, res_2=r2, icode_2=i2, res_2_label=_format_res_label(r2, i2),
                                distance_angstrom=None,
                                source="SSBOND_record",
                            )
                        )
                except (KeyError, ValueError):
                    warnings.append("Skipped malformed _struct_conn disulfide entry.")

        if any(h.startswith("_atom_site.") for h in headers):
            idx = {h: j for j, h in enumerate(headers)}
            def _col(row: list[str], *keys: str) -> Optional[str]:
                for k in keys:
                    if k in idx:
                        return _cif_clean(row[idx[k]])
                return None

            for row in rows:
                group = (_col(row, "_atom_site.group_PDB") or "ATOM").upper()
                model = _col(row, "_atom_site.pdbx_PDB_model_num")
                if model:
                    seen_models.add(model)
                    if first_model is None:
                        first_model = model
                    elif model != first_model:
                        continue
                alt = _col(row, "_atom_site.label_alt_id")
                if alt not in (None, "A"):
                    continue
                x_raw = _col(row, "_atom_site.Cartn_x")
                y_raw = _col(row, "_atom_site.Cartn_y")
                z_raw = _col(row, "_atom_site.Cartn_z")
                r_raw = _col(row, "_atom_site.auth_seq_id", "_atom_site.label_seq_id")
                if not (x_raw and y_raw and z_raw and r_raw):
                    continue
                try:
                    x, y, z = float(x_raw), float(y_raw), float(z_raw)
                    resseq = int(r_raw)
                except ValueError as exc:
                    raise StructureParseError(f"Malformed mmCIF _atom_site row: {row}") from exc
                if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                    raise StructureParseError("Non-finite atomic coordinate in mmCIF.")

                atom_name = (_col(row, "_atom_site.auth_atom_id", "_atom_site.label_atom_id") or "").upper()
                resname = (_col(row, "_atom_site.auth_comp_id", "_atom_site.label_comp_id") or "UNK").upper()
                chain_id = _col(row, "_atom_site.auth_asym_id", "_atom_site.label_asym_id") or "A"
                icode = _col(row, "_atom_site.pdbx_PDB_ins_code") or ""

                if group == "ATOM":
                    atom_count += 1
                    if atom_count > MAX_STRUCTURE_ATOMS:
                        raise StructureParseError(
                            f"Structure exceeds maximum allowed atom count ({MAX_STRUCTURE_ATOMS:,})."
                        )
                    chain_map = residue_buckets.setdefault(chain_id, {})
                    res_entry = chain_map.setdefault(
                        (resseq, icode),
                        {
                            "resname": resname,
                            "atom_count": 0,
                            "ca_coords": None,
                            "sg_coords": None,
                            "backbone_atoms": set(),
                        },
                    )
                    res_entry["atom_count"] += 1
                    if atom_name in BACKBONE_ATOMS:
                        res_entry["backbone_atoms"].add(atom_name)
                    if atom_name == "CA" and res_entry["ca_coords"] is None:
                        res_entry["ca_coords"] = (x, y, z)
                    elif atom_name == "SG" and res_entry["sg_coords"] is None:
                        res_entry["sg_coords"] = (x, y, z)
                else:
                    hetatm_count += 1
                    if resname in WATER_RESNAMES:
                        water_keys.add((chain_id, resseq, icode))
                    else:
                        lkey = (resname, chain_id, resseq, icode)
                        ligand_buckets[lkey] = ligand_buckets.get(lkey, 0) + 1

    if len(seen_models) > 1:
        warnings.append(f"Multi-model mmCIF detected ({len(seen_models)} models); parsed model {first_model} only.")

    return _finalize_structure(
        fmt="mmcif",
        pdb_id=pdb_id,
        title=title,
        classification=classification,
        experimental_method=experimental_method,
        resolution_angstrom=resolution,
        atom_count=atom_count,
        hetatm_count=hetatm_count,
        water_keys=water_keys,
        residue_buckets=residue_buckets,
        ligand_buckets=ligand_buckets,
        ssbond_records=ssbond_records,
        warnings=warnings,
        source_label=source_label,
        infer_disulfides=infer_disulfides,
    )


def parse_structure(
    text: str,
    fmt: Optional[str] = None,
    source_label: str = "direct-input",
    infer_disulfides: bool = True,
) -> StructureInfo:
    """Parse PDB or mmCIF structure text into a ``StructureInfo`` object."""
    if text is None or not isinstance(text, str):
        raise StructureParseError("Structure content must be a non-empty string.")
    if "\x00" in text:
        raise StructureParseError("Structure content contains null bytes.")
    raw_bytes = text.encode("utf-8")
    if len(raw_bytes) > MAX_STRUCTURE_BYTES:
        raise StructureParseError(
            f"Structure exceeds maximum allowed size ({MAX_STRUCTURE_BYTES / (1024 * 1024):.1f} MB)."
        )
    if not text.strip():
        raise StructureParseError("Structure content is empty.")

    detected = (fmt or "").strip().lower()
    if not detected or detected == "auto":
        detected = _detect_format(text)
    if detected in ("cif", "mmcif"):
        return _parse_mmcif(text, source_label=source_label, infer_disulfides=infer_disulfides)
    if detected in ("pdb", "ent"):
        return _parse_pdb(text, source_label=source_label, infer_disulfides=infer_disulfides)
    raise StructureParseError(f"Unsupported structure format '{fmt}'. Expected 'pdb' or 'mmcif'.")


def parse_structure_file(
    filepath: str | Path,
    fmt: Optional[str] = None,
    infer_disulfides: bool = True,
) -> StructureInfo:
    """Read and parse a PDB or mmCIF file from disk."""
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"Structure file not found: {path}")
    raw = path.read_bytes()
    if len(raw) > MAX_STRUCTURE_BYTES:
        raise StructureParseError(
            f"Structure file exceeds maximum allowed size ({MAX_STRUCTURE_BYTES / (1024 * 1024):.1f} MB)."
        )
    if b"\x00" in raw:
        raise StructureParseError(f"Structure file contains null bytes: {path}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StructureParseError(f"Structure file is not valid UTF-8: {path}") from exc
    if not fmt:
        suffix = path.suffix.lower()
        if suffix in (".cif", ".mmcif"):
            fmt = "mmcif"
        elif suffix in (".pdb", ".ent"):
            fmt = "pdb"
    return parse_structure(text, fmt=fmt, source_label=path.name, infer_disulfides=infer_disulfides)
