"""Pure-Python conceptual biological process animation timelines.

Zero FastAPI/Starlette/Uvicorn/UI dependencies. Generates structured,
step-by-step teaching timelines keyed to biological entities (DNA/RNA bases,
the 20 standard amino acids, disulfide bridges, metal ions, water, and
ligands). Every timeline carries ``evidence_type="conceptual_animation"`` so
callers can clearly distinguish educational diagrams from experimental
trajectories or molecular dynamics simulations.
"""

from __future__ import annotations

from typing import Any, Optional

EVIDENCE_TYPE = "conceptual_animation"
CONCEPTUAL_DISCLAIMER = (
    "Conceptual teaching animation illustrating textbook molecular mechanisms. "
    "It is NOT an experimentally recorded trajectory or a real molecular dynamics (MD) simulation."
)

_DNA_BASES: dict[str, dict[str, Any]] = {
    "A": {
        "name": "Adenine",
        "class": "Purine (double ring)",
        "color": "#22c55e",
        "pair_dna": "T",
        "pair_dna_name": "Thymine",
        "pair_rna": "U",
        "pair_rna_name": "Uracil",
        "h_bonds": 2,
    },
    "T": {
        "name": "Thymine",
        "class": "Pyrimidine (single ring)",
        "color": "#ef4444",
        "pair_dna": "A",
        "pair_dna_name": "Adenine",
        "pair_rna": "A",
        "pair_rna_name": "Adenine",
        "h_bonds": 2,
    },
    "G": {
        "name": "Guanine",
        "class": "Purine (double ring)",
        "color": "#eab308",
        "pair_dna": "C",
        "pair_dna_name": "Cytosine",
        "pair_rna": "C",
        "pair_rna_name": "Cytosine",
        "h_bonds": 3,
    },
    "C": {
        "name": "Cytosine",
        "class": "Pyrimidine (single ring)",
        "color": "#3b82f6",
        "pair_dna": "G",
        "pair_dna_name": "Guanine",
        "pair_rna": "G",
        "pair_rna_name": "Guanine",
        "h_bonds": 3,
    },
}

_RNA_BASES: dict[str, dict[str, Any]] = {
    "A": {
        "name": "Adenine",
        "class": "Purine (double ring)",
        "color": "#22c55e",
        "pair_rna": "U",
        "pair_rna_name": "Uracil",
        "h_bonds": 2,
        "example_codon": "AUG",
        "example_anticodon": "UAC",
        "example_aa": "Met (Start)",
    },
    "U": {
        "name": "Uracil",
        "class": "Pyrimidine (single ring, replaces T in RNA)",
        "color": "#f97316",
        "pair_rna": "A",
        "pair_rna_name": "Adenine",
        "h_bonds": 2,
        "example_codon": "UUU",
        "example_anticodon": "AAA",
        "example_aa": "Phe",
    },
    "G": {
        "name": "Guanine",
        "class": "Purine (double ring)",
        "color": "#eab308",
        "pair_rna": "C",
        "pair_rna_name": "Cytosine",
        "h_bonds": 3,
        "example_codon": "GGU",
        "example_anticodon": "CCA",
        "example_aa": "Gly",
    },
    "C": {
        "name": "Cytosine",
        "class": "Pyrimidine (single ring)",
        "color": "#3b82f6",
        "pair_rna": "G",
        "pair_rna_name": "Guanine",
        "h_bonds": 3,
        "example_codon": "CGU",
        "example_anticodon": "GCA",
        "example_aa": "Arg",
    },
}

_AMINO_ACIDS: dict[str, dict[str, str]] = {
    "ALA": {"name": "Alanine", "code1": "A", "group": "hydrophobic_core", "label": "Hydrophobic (small)", "color": "#f59e0b", "role": "Packs neatly into hydrophobic interiors and strongly favors alpha-helix formation."},
    "VAL": {"name": "Valine", "code1": "V", "group": "hydrophobic_core", "label": "Hydrophobic (beta-branched)", "color": "#f59e0b", "role": "Buried in the nonpolar protein core and frequently stabilizes beta-sheets."},
    "ILE": {"name": "Isoleucine", "code1": "I", "group": "hydrophobic_core", "label": "Hydrophobic (aliphatic)", "color": "#f59e0b", "role": "Drives hydrophobic core packing alongside Leu and Val."},
    "LEU": {"name": "Leucine", "code1": "L", "group": "hydrophobic_core", "label": "Hydrophobic (aliphatic)", "color": "#f59e0b", "role": "Anchors folded hydrophobic cores and coiled-coil zippers."},
    "MET": {"name": "Methionine", "code1": "M", "group": "hydrophobic_core", "label": "Hydrophobic (thioether)", "color": "#d97706", "role": "Initiates eukaryotic translation (AUG) and packs flexibly inside nonpolar pockets."},
    "PHE": {"name": "Phenylalanine", "code1": "F", "group": "hydrophobic_core", "label": "Aromatic / Hydrophobic", "color": "#eab308", "role": "Stabilizes hydrophobic cores via nonpolar packing and aromatic stacking."},
    "TRP": {"name": "Tryptophan", "code1": "W", "group": "hydrophobic_core", "label": "Aromatic / Hydrophobic", "color": "#eab308", "role": "Bulky indole ring anchors hydrophobic cores and membrane interfaces."},
    "TYR": {"name": "Tyrosine", "code1": "Y", "group": "polar_surface", "label": "Aromatic / Polar", "color": "#14b8a6", "role": "Combines aromatic stacking with an –OH group for hydrogen bonding and phosphorylation."},
    "SER": {"name": "Serine", "code1": "S", "group": "polar_surface", "label": "Polar uncharged", "color": "#06b6d4", "role": "Forms surface hydrogen bonds and acts as a classic catalytic or phosphorylation site."},
    "THR": {"name": "Threonine", "code1": "T", "group": "polar_surface", "label": "Polar uncharged", "color": "#06b6d4", "role": "Solvent-exposed hydrogen-bond donor/acceptor and common modification site."},
    "ASN": {"name": "Asparagine", "code1": "N", "group": "polar_surface", "label": "Polar amide", "color": "#0ea5e9", "role": "Caps helices, participates in surface H-bonds, and anchors N-linked glycosylation motifs."},
    "GLN": {"name": "Glutamine", "code1": "Q", "group": "polar_surface", "label": "Polar amide", "color": "#0ea5e9", "role": "Stabilizes solvent-exposed loops via flexible polar amide hydrogen bonds."},
    "ASP": {"name": "Aspartate", "code1": "D", "group": "charged_salt_bridge", "label": "Negatively charged (acidic)", "color": "#ef4444", "role": "Forms electrostatic salt bridges with Lys/Arg and coordinates divalent metals like Mg2+/Ca2+."},
    "GLU": {"name": "Glutamate", "code1": "E", "group": "charged_salt_bridge", "label": "Negatively charged (acidic)", "color": "#ef4444", "role": "Pairs in salt bridges, improves solubility, and catalyzes proton transfer in active sites."},
    "LYS": {"name": "Lysine", "code1": "K", "group": "charged_salt_bridge", "label": "Positively charged (basic)", "color": "#3b82f6", "role": "Forms surface salt bridges with Asp/Glu and interacts with negatively charged DNA/RNA phosphates."},
    "ARG": {"name": "Arginine", "code1": "R", "group": "charged_salt_bridge", "label": "Positively charged (basic)", "color": "#2563eb", "role": "Creates bidentate salt bridges and strongly recognizes DNA/RNA backbone phosphates."},
    "HIS": {"name": "Histidine", "code1": "H", "group": "charged_salt_bridge", "label": "Ionizable / Metal-binding", "color": "#6366f1", "role": "Buffers near physiological pH, acts in acid-base catalysis, and coordinates Zn2+/Fe2+."},
    "GLY": {"name": "Glycine", "code1": "G", "group": "glycine_flexibility", "label": "Flexible (no side chain)", "color": "#94a3b8", "role": "Its single H side chain unlocks tight turns and wide backbone dihedral flexibility."},
    "PRO": {"name": "Proline", "code1": "P", "group": "proline_kink", "label": "Rigid cyclic imino acid", "color": "#a855f7", "role": "Its ring locks the backbone angle, introducing kinks in helices and stabilizing sharp turns."},
    "CYS": {"name": "Cysteine", "code1": "C", "group": "cysteine_disulfide", "label": "Thiol / Disulfide-forming", "color": "#f97316", "role": "Pairs with another Cys to form a covalent S–S disulfide bridge or coordinates metals like Zn2+."},
}

_METAL_IONS: dict[str, dict[str, str]] = {
    "ZN": {"name": "Zinc (Zn2+)", "color": "#64748b", "geometry": "Tetrahedral", "ligands": "HIS, CYS, ASP, GLU", "role": "Stabilizes structural motifs (e.g., zinc fingers, insulin hexamers) and polarizes water in enzyme catalysis."},
    "MG": {"name": "Magnesium (Mg2+)", "color": "#22c55e", "geometry": "Octahedral", "ligands": "ASP, GLU, phosphates, H2O", "role": "Neutralizes negative RNA/DNA/ATP phosphate charges and guides phosphoryl-transfer enzymes."},
    "CA": {"name": "Calcium (Ca2+)", "color": "#10b981", "geometry": "6–7 coordinate", "ligands": "ASP, GLU, backbone O, H2O", "role": "Triggers conformational signaling switches (e.g., EF-hands) and stabilizes extracellular loops."},
    "FE": {"name": "Iron (Fe2+/Fe3+)", "color": "#ea580c", "geometry": "Octahedral", "ligands": "HIS, CYS, heme porphyrin", "role": "Carries oxygen in heme proteins and mediates electron transfer in redox enzymes."},
    "MN": {"name": "Manganese (Mn2+)", "color": "#a855f7", "geometry": "Octahedral", "ligands": "HIS, ASP, GLU, H2O", "role": "Acts as a Lewis-acid cofactor in redox and nucleic-acid processing enzymes."},
    "CU": {"name": "Copper (Cu+/Cu2+)", "color": "#d97706", "geometry": "Square planar / distorted", "ligands": "HIS, CYS, MET", "role": "Drives electron-transfer and oxidase chemistry via redox cycling."},
    "NA": {"name": "Sodium (Na+)", "color": "#8b5cf6", "geometry": "Solvated monovalent", "ligands": "H2O, backbone O", "role": "Maintains ionic strength and electrostatic screening around biomolecular surfaces."},
    "K": {"name": "Potassium (K+)", "color": "#a855f7", "geometry": "8-coordinate solvated", "ligands": "H2O, backbone O", "role": "Stabilizes folded RNA structures (such as G-quadruplexes) and intracellular ionic balance."},
    "CL": {"name": "Chloride (Cl-)", "color": "#16a34a", "geometry": "Anionic solvated", "ligands": "H2O, positively charged NH", "role": "Balances positive surface charges in solution and crystal lattices."},
}


def _dna_base_process(base: str) -> dict[str, Any]:
    info = _DNA_BASES[base]
    p_dna = info["pair_dna"]
    p_rna = info["pair_rna"]
    hb = info["h_bonds"]
    return {
        "entity_key": f"DNA_{base}",
        "canonical_key": base,
        "category": "DNA BASE",
        "title": f"{info['name']} ({base}) — Base Pairing, Replication & Transcription",
        "subtitle": f"{info['class']} • Pairs with {info['pair_dna_name']} ({p_dna}) via {hb} H-bonds",
        "diagram_type": "dna_pair",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {
            "base": base,
            "base_name": info["name"],
            "color": info["color"],
            "pair_dna": p_dna,
            "pair_dna_name": info["pair_dna_name"],
            "pair_rna": p_rna,
            "pair_rna_name": info["pair_rna_name"],
            "h_bonds": hb,
        },
        "steps": [
            {
                "step_number": 1,
                "phase": "Structure",
                "title": "Antiparallel Double-Helix Context",
                "caption": (
                    f"{info['name']} ({base}) sits on one sugar-phosphate strand running 5'→3', "
                    f"facing the opposite antiparallel strand running 3'→5'."
                ),
                "visual_state": "antiparallel",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Base Pairing",
                "title": f"Watson–Crick Pairing: {base} ↔ {p_dna} ({hb} H-bonds)",
                "caption": (
                    f"{base} pairs specifically with {info['pair_dna_name']} ({p_dna}), forming "
                    f"{hb} hydrogen bonds between complementary donor and acceptor groups."
                ),
                "visual_state": "hbond_form",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "Replication",
                "title": f"DNA Replication Copies {base} → DNA {p_dna}",
                "caption": (
                    f"After the helix unzips, DNA polymerase reads template {base} and inserts "
                    f"complementary deoxyribonucleotide {p_dna} into the new 5'→3' daughter strand."
                ),
                "visual_state": "replication",
                "duration_ms": 2200,
            },
            {
                "step_number": 4,
                "phase": "Transcription",
                "title": f"Transcription Copies {base} → RNA {p_rna}",
                "caption": (
                    f"RNA polymerase reads template DNA {base} and synthesizes complementary "
                    f"mRNA base {info['pair_rna_name']} ({p_rna})"
                    + (" — using Uracil (U) instead of Thymine (T)." if p_rna == "U" else ".")
                ),
                "visual_state": "transcription",
                "duration_ms": 2200,
            },
        ],
    }


def _rna_base_process(base: str) -> dict[str, Any]:
    info = _RNA_BASES[base]
    partner = info["pair_rna"]
    return {
        "entity_key": f"RNA_{base}",
        "canonical_key": base,
        "category": "RNA BASE",
        "title": f"RNA {info['name']} ({base}) — Codon Role & Translation",
        "subtitle": f"{info['class']} • Pairs with {info['pair_rna_name']} ({partner}) via {info['h_bonds']} H-bonds",
        "diagram_type": "rna_translation",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {
            "base": base,
            "base_name": info["name"],
            "color": info["color"],
            "pair_rna": partner,
            "h_bonds": info["h_bonds"],
            "example_codon": info["example_codon"],
            "example_anticodon": info["example_anticodon"],
            "example_aa": info["example_aa"],
        },
        "steps": [
            {
                "step_number": 1,
                "phase": "mRNA Strand",
                "title": f"RNA Backbone Carrying {info['name']} ({base})",
                "caption": (
                    f"Single-stranded mRNA contains ribose sugar and uses Uracil (U) in place of "
                    f"DNA's Thymine (T). Here {base} appears inside codon {info['example_codon']}."
                ),
                "visual_state": "mrna",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Ribosome Binding",
                "title": "Ribosome Reads the 3-Base Codon",
                "caption": (
                    f"The ribosome frames mRNA in triplets (5'→3'), positioning codon "
                    f"{info['example_codon']} inside the decoding center."
                ),
                "visual_state": "ribosome",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "tRNA Pairing",
                "title": f"tRNA Anticodon {info['example_anticodon']} Matches ({base} ↔ {partner})",
                "caption": (
                    f"A complementary tRNA enters carrying anticodon {info['example_anticodon']} "
                    f"({base} pairs with {partner} via {info['h_bonds']} H-bonds) and amino acid {info['example_aa']}."
                ),
                "visual_state": "trna_pair",
                "duration_ms": 2200,
            },
            {
                "step_number": 4,
                "phase": "Polypeptide Growth",
                "title": f"Amino Acid {info['example_aa']} Joins the Chain",
                "caption": (
                    f"The ribosome catalyzes a peptide bond, adding {info['example_aa']} to the "
                    f"growing protein chain before translocating to the next codon."
                ),
                "visual_state": "chain_grow",
                "duration_ms": 2200,
            },
        ],
    }


def _amino_acid_process(code3: str) -> dict[str, Any]:
    info = _AMINO_ACIDS[code3]
    group = info["group"]
    fold_caption = info["role"]
    return {
        "entity_key": code3,
        "canonical_key": code3,
        "category": "AMINO ACID",
        "title": f"{info['name']} ({code3} / {info['code1']}) — Peptide Link & Folding Role",
        "subtitle": info["label"],
        "diagram_type": "amino_acid",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {
            "resname": code3,
            "name": info["name"],
            "code1": info["code1"],
            "group": group,
            "label": info["label"],
            "color": info["color"],
        },
        "steps": [
            {
                "step_number": 1,
                "phase": "Side-Chain Chemistry",
                "title": f"{info['name']} Classified as {info['label']}",
                "caption": (
                    f"Every amino acid shares a central N–Cα–C=O backbone; {code3}'s unique "
                    f"R-group gives it {info['label'].lower()} chemical behavior."
                ),
                "visual_state": "sidechain",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Peptide Bond",
                "title": "Linking into the Polypeptide Backbone",
                "caption": (
                    "During translation, the carboxyl carbon (C=O) links to the next amino group "
                    "(N–H) via a planar peptide bond, releasing one water molecule."
                ),
                "visual_state": "peptide_bond",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "Folding Contribution",
                "title": "Typical 3D Folding Behavior",
                "caption": fold_caption,
                "visual_state": group,
                "duration_ms": 2400,
            },
            {
                "step_number": 4,
                "phase": "Context Caveat",
                "title": "Local Environment Matters",
                "caption": (
                    f"Real functional impact of {code3} depends on neighbors, solvent exposure, "
                    "pH, and whether it lies in an active or binding site."
                ),
                "visual_state": "context",
                "duration_ms": 2000,
            },
        ],
    }


def _disulfide_process() -> dict[str, Any]:
    return {
        "entity_key": "DISULFIDE",
        "canonical_key": "DISULFIDE",
        "category": "DISULFIDE",
        "title": "Disulfide Bond (CYS S–S) — Covalent Cross-Link",
        "subtitle": "Two cysteine thiols oxidize to lock tertiary/quaternary structure",
        "diagram_type": "disulfide",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {"bond_length_angstrom": 2.05, "color": "#f97316"},
        "steps": [
            {
                "step_number": 1,
                "phase": "Folding Proximity",
                "title": "Two Cysteine Side Chains Approach",
                "caption": "Chain folding brings two CYS thiol (–SH) groups close together (~2 Å apart).",
                "visual_state": "approach",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Oxidation",
                "title": "Thiol Oxidation Removes 2H",
                "caption": "In oxidizing environments (like the ER or extracellular space), the two –SH groups oxidize.",
                "visual_state": "oxidize",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "Covalent Lock",
                "title": "S–S Disulfide Bridge (~2.05 Å) Forms",
                "caption": "A strong covalent sulfur–sulfur bond locks the folded loops or separate protein chains together.",
                "visual_state": "bonded",
                "duration_ms": 2200,
            },
            {
                "step_number": 4,
                "phase": "Stabilization",
                "title": "Resists Unfolding & Denaturation",
                "caption": "Disulfide bridges restrict conformational entropy and protect secreted proteins like insulin.",
                "visual_state": "stabilized",
                "duration_ms": 2000,
            },
        ],
    }


def _metal_ion_process(symbol: str) -> dict[str, Any]:
    info = _METAL_IONS[symbol]
    return {
        "entity_key": symbol,
        "canonical_key": symbol,
        "category": "ION / COFACTOR",
        "title": f"{info['name']} — Coordination & Structural Role",
        "subtitle": f"{info['geometry']} coordination • Typical ligands: {info['ligands']}",
        "diagram_type": "metal_ion",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {
            "ion_symbol": symbol,
            "name": info["name"],
            "geometry": info["geometry"],
            "ligands": info["ligands"],
            "color": info["color"],
        },
        "steps": [
            {
                "step_number": 1,
                "phase": "Ion Entry",
                "title": f"{info['name']} Recognizes Negatively Charged / Donor Pocket",
                "caption": f"The ion approaches side-chain donors typically including {info['ligands']}.",
                "visual_state": "entry",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Coordination",
                "title": f"{info['geometry']} Coordinate Bonds Form",
                "caption": f"Electron lone pairs from surrounding N/O/S atoms coordinate {info['name']} in a {info['geometry'].lower()} shell.",
                "visual_state": "coordinate",
                "duration_ms": 2200,
            },
            {
                "step_number": 3,
                "phase": "Biological Role",
                "title": "Stabilization or Catalytic Action",
                "caption": info["role"],
                "visual_state": "active",
                "duration_ms": 2400,
            },
            {
                "step_number": 4,
                "phase": "Perturbation",
                "title": "Removing the Ion",
                "caption": f"Chelating or stripping {symbol} can destabilize the local fold, disrupt assembly, or halt catalysis.",
                "visual_state": "removed",
                "duration_ms": 2000,
            },
        ],
    }


def _water_process() -> dict[str, Any]:
    return {
        "entity_key": "HOH",
        "canonical_key": "HOH",
        "category": "WATER",
        "title": "Water (H2O / HOH) — Solvation & Hydrogen-Bond Bridging",
        "subtitle": "Polar solvent organizing biomolecular surfaces and cavities",
        "diagram_type": "water",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {"color": "#60a5fa"},
        "steps": [
            {
                "step_number": 1,
                "phase": "Dipole",
                "title": "Polar H–O–H Geometry",
                "caption": "Oxygen carries a partial negative charge (δ−) and each hydrogen carries partial positive charge (δ+).",
                "visual_state": "dipole",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "H-Bond Shell",
                "title": "Solvation Shell Forms Around Polar Atoms",
                "caption": "Water molecules orient to hydrogen-bond with backbone C=O, N–H, and charged surface groups.",
                "visual_state": "shell",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "Bridging",
                "title": "Ordered Structural Water Bridges",
                "caption": "Conserved cavity waters can bridge two residues or help position substrates and metal ions.",
                "visual_state": "bridge",
                "duration_ms": 2200,
            },
            {
                "step_number": 4,
                "phase": "Hydrophobic Effect",
                "title": "Driving Nonpolar Core Folding",
                "caption": "Excluding ordered water cages from nonpolar side chains drives hydrophobic cores to bury inward.",
                "visual_state": "hydrophobic",
                "duration_ms": 2000,
            },
        ],
    }


def _ligand_fallback_process(raw_key: str) -> dict[str, Any]:
    clean = raw_key.strip()[:24] or "LIGAND"
    return {
        "entity_key": clean,
        "canonical_key": clean,
        "category": "LIGAND",
        "title": f"{clean} — Non-Covalent Binding Pocket Interaction",
        "subtitle": "Conceptual ligand recognition (general biochemistry)",
        "diagram_type": "ligand",
        "evidence_type": EVIDENCE_TYPE,
        "disclaimer": CONCEPTUAL_DISCLAIMER,
        "metadata": {"ligand_key": clean, "color": "#14b8a6"},
        "steps": [
            {
                "step_number": 1,
                "phase": "Approach",
                "title": f"{clean} Enters the Binding Cavity",
                "caption": "Diffusion guides the small molecule or cofactor toward a shape-complementary surface pocket.",
                "visual_state": "approach",
                "duration_ms": 1800,
            },
            {
                "step_number": 2,
                "phase": "Induced Fit",
                "title": "Pocket & Ligand Adjust Slightly",
                "caption": "Local side chains subtly reorient to improve steric and electrostatic complementarity.",
                "visual_state": "fit",
                "duration_ms": 2000,
            },
            {
                "step_number": 3,
                "phase": "Contacts",
                "title": "Hydrogen Bonds & Hydrophobic Contacts",
                "caption": "Non-covalent H-bonds, van der Waals packing, and charge complementarity stabilize the bound state.",
                "visual_state": "contacts",
                "duration_ms": 2200,
            },
            {
                "step_number": 4,
                "phase": "Caveat",
                "title": "Affinity Requires Real Assay / Docking",
                "caption": "This diagram illustrates general binding principles only — it does not compute binding energy (ΔG) or pose stability.",
                "visual_state": "caveat",
                "duration_ms": 2000,
            },
        ],
    }


def get_process_animation(entity_key: str, molecule_type: Optional[str] = None) -> dict[str, Any]:
    """Return a structured conceptual process timeline for a biological entity.

    Parameters
    ----------
    entity_key:
        Residue name (e.g. ``DA``, ``DT``, ``DG``, ``DC``, ``A``, ``U``, ``G``, ``C``,
        ``ALA``, ``CYS``, ``ZN``, ``HOH``), prefixed key (``DNA_C``, ``RNA_A``),
        ``DISULFIDE``, or any unknown ligand code.
    molecule_type:
        Optional disambiguator (``"dna"`` or ``"rna"``) for shared letters ``A``, ``G``, ``C``.
    """
    raw = str(entity_key or "").strip().upper()
    mtype = str(molecule_type or "").strip().lower()

    if raw in ("DISULFIDE", "SS", "SSBOND", "CYS_SS"):
        return _disulfide_process()
    if raw in ("HOH", "WAT", "DOD", "H2O", "WATER"):
        return _water_process()
    if raw in _METAL_IONS:
        return _metal_ion_process(raw)

    # Explicit DNA/RNA prefixes
    if raw.startswith("DNA_"):
        sub = raw[4:]
        if sub in _DNA_BASES:
            return _dna_base_process(sub)
    if raw.startswith("RNA_"):
        sub = raw[4:]
        if sub in _RNA_BASES:
            return _rna_base_process(sub)

    # Standard DNA 2/3-letter codes
    dna_aliases = {"DA": "A", "ADE": "A", "DT": "T", "THY": "T", "DG": "G", "GUA": "G", "DC": "C", "CYT": "C"}
    if raw in dna_aliases:
        return _dna_base_process(dna_aliases[raw])

    # Unambiguous RNA uracil aliases
    if raw in ("U", "DU", "URA", "PSU"):
        return _rna_base_process("U")

    # Unambiguous DNA thymine
    if raw == "T":
        return _dna_base_process("T")

    # Shared single-letter nucleic acid bases (A, G, C)
    if raw in ("A", "G", "C"):
        if mtype == "rna":
            return _rna_base_process(raw)
        return _dna_base_process(raw)

    # 20 standard amino acids
    if raw in _AMINO_ACIDS:
        return _amino_acid_process(raw)

    return _ligand_fallback_process(raw)


def list_supported_process_keys() -> dict[str, list[str]]:
    """Return catalog of built-in entity keys supported by the process animation engine."""
    return {
        "dna_bases": sorted(f"DNA_{b}" for b in _DNA_BASES),
        "rna_bases": sorted(f"RNA_{b}" for b in _RNA_BASES),
        "amino_acids": sorted(_AMINO_ACIDS),
        "metal_ions": sorted(_METAL_IONS),
        "special": ["DISULFIDE", "HOH"],
    }
