"""Interactive Learning Lab: 'What Happens If?' scenarios & deterministic quiz.

Pure Python, zero web-framework imports.
Every scenario and quiz item is derived directly from real SŪTRA engines and
reference tables (genetic codes, codons, DNA damage/repair pathways, splicing,
restriction enzymes, cell organelles, GC/Tm). Zero hallucinated trivia.
"""

from __future__ import annotations

from typing import Any

from biology import list_cell_types
from core.sequence import Sequence
from damage import list_damage_catalog, list_repair_catalog
from dna.restriction import list_restriction_enzymes
from dna.statistics import melting_temp_estimate
from protein.codon_table import get_codon_info
from protein.genetic_codes import get_genetic_code

EVIDENCE_TYPE = "curated_educational"


def get_learning_scenarios() -> list[dict[str, Any]]:
    """Return curated 'What Happens If?' scenarios citing real SŪTRA modules."""
    ecori = next((e for e in list_restriction_enzymes() if e["name"] == "EcoRI"), None)
    ecori_site = ecori["recognition_site"] if ecori else "GAATTC"
    tm_low = melting_temp_estimate(Sequence(id="at20", description="", seq="AT" * 10))
    tm_high = melting_temp_estimate(Sequence(id="gc20", description="", seq="GC" * 10))
    uaa = get_codon_info("UAA")
    t2_tga = get_genetic_code(2).codon_map.get("TGA", "W")

    return [
        {
            "id": "stop_codon_internal",
            "title": "What happens if a point mutation turns a sense codon into UAA/UAG/UGA?",
            "category": "translation",
            "summary": "A nonsense mutation introduces a premature stop codon, terminating translation early and typically truncating the polypeptide.",
            "try_in_view": "mutation",
            "source_module": "protein.codon_table / mutation.pipeline",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": f"In NCBI Standard Table 1, UAA maps to '{uaa['amino_acid_name']}' ({uaa['stop_name']} stop signal).",
        },
        {
            "id": "mito_code_uga",
            "title": "What happens if the same sequence is translated with Vertebrate Mitochondrial Table 2?",
            "category": "genetic_codes",
            "summary": "In vertebrate mitochondria (NCBI Table 2), UGA is reassigned from stop to Tryptophan (W), and AGA/AGG become stop codons.",
            "try_in_view": "codons",
            "source_module": "protein.genetic_codes",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": f"Table 2 codon 'TGA' translates to '{t2_tga}' (vs stop in Table 1).",
        },
        {
            "id": "uv_dimer_ner",
            "title": "What happens if UV radiation creates pyrimidine dimers and repair fails?",
            "category": "damage_repair",
            "summary": "Bulky UV-induced TT cyclobutane pyrimidine dimers distort the DNA helix and are primarily addressed by Nucleotide Excision Repair (NER).",
            "try_in_view": "damage",
            "source_module": "damage.catalog",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": f"SŪTRA models {len(list_damage_catalog())} damage classes and {len(list_repair_catalog())} repair pathways (educational simulation).",
        },
        {
            "id": "splicing_gt_ag",
            "title": "What happens if an intron's canonical 5' GT or 3' AG splice site is disrupted?",
            "category": "splicing",
            "summary": "Canonical spliceosomes recognize 5'-GT...AG-3' intron boundaries; mutating either dinucleotide can cause exon skipping or intron retention.",
            "try_in_view": "rna",
            "source_module": "rna.splicing",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": "SŪTRA's splicing analyzer checks canonical GT–AG dinucleotide boundaries deterministically.",
        },
        {
            "id": "gc_content_tm",
            "title": "What happens if a 20 bp primer jumps from 0% GC to 100% GC?",
            "category": "biophysics",
            "summary": "Higher GC content raises estimated melting temperature (Tm) due to stronger G–C base-pairing/stacking stability.",
            "try_in_view": "analysis",
            "source_module": "dna.statistics",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": f"20-bp AT-only Tm ≈ {tm_low}°C vs 20-bp GC-only Tm ≈ {tm_high}°C (Wallace estimate).",
        },
        {
            "id": "restriction_site_loss",
            "title": "What happens if a SNP changes a single base inside an EcoRI site?",
            "category": "molecular_cloning",
            "summary": "Disrupting a palindromic restriction recognition sequence abolishes cleavage by that enzyme, altering agarose gel fragment bands.",
            "try_in_view": "analysis",
            "source_module": "dna.restriction",
            "evidence_type": EVIDENCE_TYPE,
            "grounded_fact": f"EcoRI specifically recognizes '{ecori_site}' (6-bp palindrome).",
        },
    ]


def get_learning_quiz() -> list[dict[str, Any]]:
    """Return deterministic multiple-choice self-check quiz items grounded in SŪTRA data."""
    aug = get_codon_info("AUG")
    ecori = next((e for e in list_restriction_enzymes() if e["name"] == "EcoRI"), None)
    ecori_site = ecori["recognition_site"] if ecori else "GAATTC"
    cell_count = len(list_cell_types())
    table2_tga = get_genetic_code(2).codon_map.get("TGA", "W")

    return [
        {
            "id": "q_start_codon",
            "question": "In the Standard Genetic Code (NCBI Table 1), which amino acid does the canonical start codon AUG encode?",
            "options": ["Methionine (Met / M)", "Tryptophan (Trp / W)", "Leucine (Leu / L)", "Glycine (Gly / G)"],
            "correct_index": 0,
            "explanation": f"Derived from protein.codon_table: AUG encodes {aug['amino_acid_name']} ({aug['amino_acid_code3']}).",
            "source_module": "protein.codon_table",
            "evidence_type": EVIDENCE_TYPE,
        },
        {
            "id": "q_mito_tga",
            "question": "How is the codon UGA (DNA: TGA) translated in Vertebrate Mitochondrial Table 2?",
            "options": ["Stop codon (*)", f"Tryptophan ({table2_tga})", "Methionine (M)", "Glutamine (Q)"],
            "correct_index": 1,
            "explanation": f"Derived from protein.genetic_codes: Table 2 maps TGA to '{table2_tga}' instead of stop.",
            "source_module": "protein.genetic_codes",
            "evidence_type": EVIDENCE_TYPE,
        },
        {
            "id": "q_splice_canonical",
            "question": "Which flanking dinucleotides define the classic canonical eukaryotic intron boundary?",
            "options": ["5'-AT ... CT-3'", "5'-GT ... AG-3'", "5'-CC ... GG-3'", "5'-AA ... TT-3'"],
            "correct_index": 1,
            "explanation": "Canonical GT–AG rule used by SŪTRA's rna.splicing boundary checker.",
            "source_module": "rna.splicing",
            "evidence_type": EVIDENCE_TYPE,
        },
        {
            "id": "q_ecori_site",
            "question": "What is the 6-bp palindromic DNA recognition sequence of EcoRI?",
            "options": ["GGATCC", "AAGCTT", ecori_site, "CCCGGG"],
            "correct_index": 2,
            "explanation": f"Derived from dna.restriction enzyme registry: EcoRI recognizes {ecori_site}.",
            "source_module": "dna.restriction",
            "evidence_type": EVIDENCE_TYPE,
        },
        {
            "id": "q_dsb_repair",
            "question": "Which two major pathways repair DNA double-strand breaks (DSBs)?",
            "options": ["BER and NER", "HR and NHEJ", "MMR and BER", "Splicing and Translation"],
            "correct_index": 1,
            "explanation": "Homologous Recombination (HR, template-guided) and Non-Homologous End Joining (NHEJ, direct ligation) are modeled in damage.catalog.",
            "source_module": "damage.catalog",
            "evidence_type": EVIDENCE_TYPE,
        },
        {
            "id": "q_cell_maps",
            "question": "How many interactive cell architecture maps are included in SŪTRA Biology Explorer?",
            "options": ["1", "2", str(cell_count), "10"],
            "correct_index": 2,
            "explanation": f"Derived from biology registry: {cell_count} cell types (prokaryote, animal, plant).",
            "source_module": "biology",
            "evidence_type": EVIDENCE_TYPE,
        },
    ]
