"""Curated model organism explorer with verified repo sample links and live ID hints."""

from __future__ import annotations

from pathlib import Path

EVIDENCE_TYPE = "curated_educational"
_REPO_ROOT = Path(__file__).resolve().parent.parent

MODEL_ORGANISMS: dict[str, dict] = {
    "ecoli": {
        "id": "ecoli",
        "scientific_name": "Escherichia coli",
        "common_name": "E. coli (K-12 model)",
        "taxonomy": "Bacteria > Proteobacteria > Enterobacterales",
        "cell_type": "prokaryote",
        "default_genetic_code": 11,
        "genetic_code_label": "NCBI Table 11 (Bacterial/Archaeal/Plant Plastid)",
        "genome_note": "Single circular chromosome (~4.6 Mb) with operons and no introns in typical protein-coding genes.",
        "sample_links": [
            {
                "label": "E. coli lacZ (V00296.1 — live NCBI fetch)",
                "kind": "live_ncbi",
                "identifier": "V00296.1",
                "bundled": False,
                "target_tab": "databases",
            }
        ],
        "evidence_type": EVIDENCE_TYPE,
    },
    "yeast": {
        "id": "yeast",
        "scientific_name": "Saccharomyces cerevisiae",
        "common_name": "Baker's yeast",
        "taxonomy": "Eukaryota > Fungi > Ascomycota",
        "cell_type": "animal",
        "default_genetic_code": 1,
        "genetic_code_label": "NCBI Table 1 (Standard Nuclear; yeast mito uses Table 3)",
        "genome_note": "Compact eukaryotic genome (~12 Mb across 16 linear chromosomes); classic model for cell cycle and DNA repair.",
        "sample_links": [
            {
                "label": "Yeast Phe-tRNA (PDB 1EHZ — live RCSB fetch)",
                "kind": "live_pdb",
                "identifier": "1EHZ",
                "bundled": False,
                "target_tab": "structure",
            }
        ],
        "evidence_type": EVIDENCE_TYPE,
    },
    "arabidopsis": {
        "id": "arabidopsis",
        "scientific_name": "Arabidopsis thaliana",
        "common_name": "Thale cress",
        "taxonomy": "Eukaryota > Viridiplantae > Brassicaceae",
        "cell_type": "plant",
        "default_genetic_code": 1,
        "genetic_code_label": "NCBI Table 1 (Nuclear) / Table 11 (Chloroplast)",
        "genome_note": "Small flowering-plant genome (~135 Mb, 5 chromosomes); model for plant genetics, splicing, and photosynthesis.",
        "sample_links": [
            {
                "label": "Chloroplast context -> Table 11 in RNA Lab",
                "kind": "module_link",
                "identifier": "table_11",
                "bundled": False,
                "target_tab": "rna",
            }
        ],
        "evidence_type": EVIDENCE_TYPE,
    },
    "mouse": {
        "id": "mouse",
        "scientific_name": "Mus musculus",
        "common_name": "House mouse",
        "taxonomy": "Eukaryota > Chordata > Mammalia > Rodentia",
        "cell_type": "animal",
        "default_genetic_code": 1,
        "genetic_code_label": "NCBI Table 1 (Nuclear) / Table 2 (Mitochondria)",
        "genome_note": "Mammalian genome (~2.7 Gb, 20 chromosome pairs); widely used for comparative genomics with human.",
        "sample_links": [
            {
                "label": "Mouse Ins2 mRNA (NM_008387.5 — bundled)",
                "kind": "bundled_file",
                "identifier": "NM_008387.5",
                "path": "sample_data/mouse_insulin_NM_008387.fasta",
                "bundled": (_REPO_ROOT / "sample_data" / "mouse_insulin_NM_008387.fasta").is_file(),
                "target_tab": "compare",
            }
        ],
        "evidence_type": EVIDENCE_TYPE,
    },
    "human": {
        "id": "human",
        "scientific_name": "Homo sapiens",
        "common_name": "Human",
        "taxonomy": "Eukaryota > Chordata > Mammalia > Primates",
        "cell_type": "animal",
        "default_genetic_code": 1,
        "genetic_code_label": "NCBI Table 1 (Nuclear) / Table 2 (Mitochondria)",
        "genome_note": "Diploid nuclear genome (~3.1 Gb haploid, 23 chromosome pairs) plus circular 16.6 kb mitochondrial genome.",
        "sample_links": [
            {
                "label": "Human INS mRNA (NM_000207.3 — bundled)",
                "kind": "bundled_file",
                "identifier": "NM_000207.3",
                "path": "sample_data/insulin_NM_000207.fasta",
                "bundled": (_REPO_ROOT / "sample_data" / "insulin_NM_000207.fasta").is_file(),
                "target_tab": "analysis",
            },
            {
                "label": "Mini Insulin B-Chain PDB (bundled)",
                "kind": "bundled_file",
                "identifier": "sample_insulin_b_chain_mini.pdb",
                "path": "sample_data/sample_insulin_b_chain_mini.pdb",
                "bundled": (_REPO_ROOT / "sample_data" / "sample_insulin_b_chain_mini.pdb").is_file(),
                "target_tab": "structure",
            },
            {
                "label": "Human Insulin Hexamer (PDB 4INS — live RCSB)",
                "kind": "live_pdb",
                "identifier": "4INS",
                "bundled": False,
                "target_tab": "structure",
            },
        ],
        "evidence_type": EVIDENCE_TYPE,
    },
}


def list_organisms() -> list[dict]:
    return [dict(o) for o in MODEL_ORGANISMS.values()]


def get_organism(organism_id: str) -> dict:
    key = (organism_id or "").strip().lower()
    if key not in MODEL_ORGANISMS:
        raise ValueError(f"Unknown organism_id '{organism_id}'. Valid IDs: {', '.join(MODEL_ORGANISMS.keys())}.")
    return dict(MODEL_ORGANISMS[key])
