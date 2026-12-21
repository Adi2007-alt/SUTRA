"""Curated educational cell & organelle reference maps (prokaryote, animal, plant)."""

from __future__ import annotations

from typing import Optional

EVIDENCE_TYPE = "curated_educational"


def _org(
    oid: str,
    name: str,
    role: str,
    processes: list[str],
    gc_table: Optional[int],
    gc_note: str,
    linked_modules: list[str],
    disruption_note: str,
    cx: int,
    cy: int,
    rx: int,
    ry: int,
    color: str,
) -> dict:
    return {
        "id": oid,
        "name": name,
        "role": role,
        "processes": processes,
        "genetic_code_table": gc_table,
        "genetic_code_note": gc_note,
        "linked_modules": linked_modules,
        "disruption_note": disruption_note,
        "svg_pos": {"cx": cx, "cy": cy, "rx": rx, "ry": ry, "color": color},
        "evidence_type": EVIDENCE_TYPE,
    }


CELL_TYPES: dict[str, dict] = {
    "prokaryote": {
        "id": "prokaryote",
        "name": "Prokaryotic Cell (Bacterial Model)",
        "summary": "Lacks a membrane-bound nucleus; DNA resides in the nucleoid alongside small accessory plasmids and 70S ribosomes.",
        "default_genetic_code": 11,
        "default_genetic_code_label": "NCBI Table 11 (Bacterial/Archaeal/Plant Plastid)",
        "evidence_type": EVIDENCE_TYPE,
        "organelles": [
            _org("cell_wall", "Cell Wall", "Rigid peptidoglycan outer layer providing shape and osmotic protection.", ["Osmotic defense", "Shape maintenance"], None, "No genome", ["structure"], "Weakening can cause osmotic lysis under hypotonic stress.", 280, 150, 225, 112, "#d1fae5"),
            _org("plasma_membrane", "Plasma Membrane", "Selective phospholipid bilayer housing nutrient transporters and respiratory enzymes.", ["Transport", "Electron transport"], None, "No genome", ["protein"], "Membrane disruption collapses ion gradients and ATP generation.", 280, 150, 210, 98, "#fef3c7"),
            _org("cytoplasm", "Cytoplasm", "Aqueous interior where glycolysis, transcription, and translation happen coupled together.", ["Metabolism", "Coupled transcription/translation"], 11, "Bacterial Table 11", ["rna", "analysis"], "pH or ionic imbalance disrupts enzyme catalysis.", 280, 150, 195, 86, "#f1f5f9"),
            _org("nucleoid", "Nucleoid", "Non-membrane-bound region containing the main supercoiled circular chromosome.", ["DNA replication", "Transcription", "Repair"], 11, "Uses NCBI Table 11", ["analysis", "rna", "damage"], "Unrepaired chromosome breaks block replication and cell division.", 230, 145, 72, 46, "#bfdbfe"),
            _org("plasmid", "Plasmid", "Small circular extrachromosomal DNA carrying accessory genes (e.g., metabolic or resistance markers).", ["Horizontal gene transfer", "Replication"], 11, "Uses NCBI Table 11", ["analysis", "mutation"], "Loss of an accessory plasmid removes specialized traits without necessarily killing the host.", 355, 118, 28, 20, "#ddd6fe"),
            _org("ribosome_70s", "70S Ribosome", "Ribonucleoprotein machine (30S + 50S subunits) translating mRNA into protein.", ["Translation", "Peptide bond formation"], 11, "Reads codons under Table 11", ["codons", "rna", "protein"], "Inhibition halts protein synthesis and cell growth.", 338, 175, 24, 15, "#fecaca"),
            _org("pilus", "Pilus / Fimbriae", "Hair-like surface filaments aiding adhesion and conjugation.", ["Adhesion", "DNA transfer"], None, "No genome", ["structure"], "Loss impairs surface attachment or conjugation efficiency.", 105, 72, 26, 8, "#cbd5e1"),
            _org("flagellum", "Flagellum", "Rotary helical filament driven by proton motive force for chemotaxis.", ["Motility"], None, "No genome", ["protein"], "Loss eliminates swimming motility while growth in mixed media persists.", 498, 150, 46, 12, "#94a3b8"),
        ],
    },
    "animal": {
        "id": "animal",
        "name": "Eukaryotic Animal Cell",
        "summary": "Compartmentalized cell with membrane-bound nucleus, mitochondria, endomembrane secretory system, and 80S ribosomes.",
        "default_genetic_code": 1,
        "default_genetic_code_label": "NCBI Table 1 (Standard Nuclear)",
        "evidence_type": EVIDENCE_TYPE,
        "organelles": [
            _org("plasma_membrane", "Plasma Membrane", "Selective phospholipid bilayer with receptors, channels, and adhesion proteins.", ["Signaling", "Transport"], None, "No genome", ["protein", "structure"], "Compromised signaling or permeability disturbs homeostasis.", 280, 150, 225, 118, "#fef3c7"),
            _org("cytoplasm", "Cytoplasm / Cytosol", "Fluid matrix hosting metabolic pathways (e.g., glycolysis) and soluble protein folding.", ["Glycolysis", "Signal transduction"], 1, "Translates nuclear mRNAs (Table 1)", ["rna", "pathways"], "Disrupted redox/ion balance impairs metabolic flux.", 280, 150, 210, 106, "#f8fafc"),
            _org("nucleus", "Nucleus", "Double-membrane organelle storing linear chromosomes; site of replication, transcription, splicing, and DNA repair.", ["Replication", "Transcription", "Splicing", "DNA repair"], 1, "NCBI Table 1 (Standard)", ["analysis", "rna", "mutation", "damage"], "Nuclear envelope or repair defects elevate genomic instability.", 215, 140, 68, 54, "#bfdbfe"),
            _org("nucleolus", "Nucleolus", "Sub-nuclear factory assembling ribosomal RNA (rRNA) and pre-ribosome subunits.", ["rRNA synthesis", "Ribosome assembly"], 1, "Nuclear genes (Table 1)", ["rna"], "Impaired nucleolar function reduces ribosome production and translation capacity.", 210, 138, 22, 18, "#93c5fd"),
            _org("mitochondrion", "Mitochondrion", "Double-membrane power organelle generating ATP via oxidative phosphorylation with its own circular mtDNA.", ["Oxidative phosphorylation", "TCA cycle", "Apoptosis signaling"], 2, "Uses NCBI Table 2 (Vertebrate Mito) — UGA encodes Trp", ["codons", "rna", "pathways"], "mtDNA variants or respiratory defects can lower cellular ATP supply (not diagnosed here).", 378, 122, 46, 24, "#fed7aa"),
            _org("rough_er", "Rough ER", "Ribosome-studded membranes folding and glycosylating secreted and membrane proteins (e.g., preproinsulin).", ["Secretory translation", "Protein folding", "Disulfide bonds"], 1, "Translates Table 1 mRNAs", ["protein", "structure"], "Accumulation of misfolded proteins triggers ER stress / unfolded protein response.", 275, 198, 48, 22, "#c7d2fe"),
            _org("smooth_er", "Smooth ER", "Tubular membrane network synthesizing lipids and storing calcium ions.", ["Lipid synthesis", "Detoxification", "Ca2+ storage"], None, "No genome", ["pathways"], "Disruption alters membrane lipid composition and calcium signaling.", 335, 210, 34, 18, "#e0e7ff"),
            _org("golgi", "Golgi Apparatus", "Stacked cisternae modifying, sorting, and packaging proteins into vesicles.", ["Post-translational modification", "Vesicle trafficking"], None, "No genome", ["protein", "pathways"], "Sorting defects mislocalize secreted proteins and enzymes.", 382, 184, 38, 20, "#fbcfe8"),
            _org("ribosome_80s", "80S Ribosome", "Cytosolic/ER translation complex (40S + 60S subunits) synthesizing polypeptides.", ["Translation"], 1, "NCBI Table 1", ["codons", "rna", "protein"], "Loss or inhibition halts proteome renewal.", 156, 208, 20, 13, "#fecaca"),
            _org("lysosome", "Lysosome", "Acidic recycling organelle containing hydrolytic enzymes for macromolecules and damaged organelles.", ["Autophagy", "Macromolecule degradation"], None, "No genome", ["protein"], "Enzyme deficiency can lead to undegraded substrate buildup.", 135, 112, 22, 18, "#fde68a"),
            _org("peroxisome", "Peroxisome", "Oxidative organelle breaking down very-long-chain fatty acids and detoxifying hydrogen peroxide.", ["H2O2 detoxification", "Fatty acid beta-oxidation"], None, "No genome", ["damage", "pathways"], "Elevated reactive oxygen species can increase oxidative DNA lesion risk.", 142, 165, 18, 14, "#bbf7d0"),
            _org("cytoskeleton", "Cytoskeleton", "Network of actin, microtubules, and intermediate filaments supporting shape and transport.", ["Structural support", "Intracellular transport", "Mitosis"], None, "No genome", ["structure"], "Disruption impairs cell polarity, vesicle motion, and chromosome segregation.", 280, 92, 52, 8, "#cbd5e1"),
        ],
    },
    "plant": {
        "id": "plant",
        "name": "Eukaryotic Plant Cell",
        "summary": "Eukaryotic cell featuring a rigid cellulose cell wall, large central vacuole, plasmodesmata, mitochondria, and photosynthetic chloroplasts.",
        "default_genetic_code": 1,
        "default_genetic_code_label": "NCBI Table 1 (Nuclear) / Table 11 (Chloroplast)",
        "evidence_type": EVIDENCE_TYPE,
        "organelles": [
            _org("cell_wall", "Cell Wall", "Cellulose/pectin extracellular wall providing turgor resistance and structural rigidity.", ["Turgor support", "Protection"], None, "No genome", ["structure"], "Impaired wall synthesis causes fragile or deformed plant tissues.", 280, 150, 232, 122, "#bbf7d0"),
            _org("plasmodesmata", "Plasmodesmata", "Microscopic channels connecting cytoplasm of neighboring plant cells.", ["Intercellular signaling", "Metabolite sharing"], None, "No genome", ["pathways"], "Blocked channels isolate cells from systemic nutrients and signals.", 505, 150, 18, 14, "#86efac"),
            _org("plasma_membrane", "Plasma Membrane", "Selective lipid bilayer inside the cell wall regulating ion/solute flux.", ["Transport", "Signaling"], None, "No genome", ["protein"], "Membrane leakiness destroys turgor pressure.", 280, 150, 214, 108, "#fef3c7"),
            _org("nucleus", "Nucleus", "Stores nuclear chromosomes and coordinates transcription, splicing, and DNA repair.", ["Replication", "Transcription", "Splicing", "Repair"], 1, "NCBI Table 1 (Standard)", ["analysis", "rna", "mutation", "damage"], "Repair defects raise mutation burden across dividing meristems.", 152, 120, 52, 42, "#bfdbfe"),
            _org("chloroplast", "Chloroplast", "Photosynthetic plastid converting light energy to chemical sugars; holds circular cpDNA.", ["Photosynthesis", "Carbon fixation", "Amino acid synthesis"], 11, "Uses NCBI Table 11 (Plastid/Bacterial)", ["codons", "rna", "pathways"], "Disruption halts photosynthesis and carbon assimilation.", 165, 206, 48, 26, "#4ade80"),
            _org("vacuole", "Large Central Vacuole", "Fluid-filled compartment maintaining turgor pressure and storing water, ions, and metabolites.", ["Turgor maintenance", "Storage", "Waste breakdown"], None, "No genome", ["pathways"], "Loss of vacuolar water causes wilting and osmotic imbalance.", 336, 155, 86, 62, "#bae6fd"),
            _org("mitochondrion", "Mitochondrion", "Generates ATP via cellular respiration alongside photosynthetic energy supply.", ["Cellular respiration", "ATP synthesis"], 1, "Plant mitochondria primarily use Table 1 (with RNA editing)", ["pathways"], "Compromised respiration impairs dark metabolism and root growth.", 242, 86, 36, 18, "#fed7aa"),
            _org("golgi", "Golgi Apparatus", "Packages cell-wall polysaccharides and secreted proteins into vesicles.", ["Polysaccharide assembly", "Secretion"], None, "No genome", ["protein"], "Impairs cell wall deposition and growth.", 248, 224, 34, 16, "#fbcfe8"),
            _org("ribosome_80s", "80S Ribosome", "Cytosolic translation machine producing nuclear-encoded proteins (chloroplasts keep 70S ribosomes).", ["Translation"], 1, "NCBI Table 1", ["codons", "rna"], "Translation defects stall growth and leaf development.", 116, 162, 18, 12, "#fecaca"),
        ],
    },
}


def list_cell_types() -> list[dict]:
    return [
        {
            "id": c["id"],
            "name": c["name"],
            "summary": c["summary"],
            "default_genetic_code": c["default_genetic_code"],
            "default_genetic_code_label": c["default_genetic_code_label"],
            "organelle_count": len(c["organelles"]),
            "evidence_type": c["evidence_type"],
        }
        for c in CELL_TYPES.values()
    ]


def get_cell_type(cell_type: str) -> dict:
    key = (cell_type or "").strip().lower()
    if key not in CELL_TYPES:
        raise ValueError(f"Unknown cell_type '{cell_type}'. Valid types: {', '.join(CELL_TYPES.keys())}.")
    return dict(CELL_TYPES[key])
