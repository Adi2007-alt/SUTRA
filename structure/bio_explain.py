"""Pure-Python biological role & "What if removed?" explainer for Structure 3D.

Zero FastAPI or UI dependencies. Combines three explicitly labeled tiers of
evidence when explaining a clicked atom, residue, base, ion, cofactor, ligand,
or water molecule:

1. ``"curated_annotation"`` — matching UniProtKB features (active site,
   binding site, disulfide bond, domain, region, etc.) supplied by the caller.
2. ``"structure_derived"`` — concrete relationships parsed or measured from the
   loaded coordinate file (SSBOND / geometry-inferred disulfides, coordinating
   neighbors within ~3.0 Å, or neighboring unmodeled residue gaps).
3. ``"general_biochemistry"`` — textbook properties and typical structural
   roles for the 20 standard amino acids, DNA/RNA nucleotides, common ions &
   cofactors, water, and unknown ligands.

All "what if removed / altered" explanations use calibrated language
("typically", "may", "can") and always include an explicit disclaimer
distinguishing general/local previews from proven disease outcomes or full
folding prediction.
"""

from __future__ import annotations

import math
from typing import Any, Optional

DEFAULT_DISCLAIMER = (
    "Educational & exploratory context only: general biochemistry descriptions "
    "and non-destructive local coordinate removals illustrate typical structural "
    "roles — they do not predict complete 3D protein folding, binding free "
    "energy, or prove clinical disease causation."
)

COORDINATION_DISTANCE_ANGSTROM = 3.2

WATER_RESNAMES = frozenset({"HOH", "WAT", "H2O", "DOD", "TIP", "SOL"})

AMINO_ACID_INFO: dict[str, dict[str, str]] = {
    "ALA": {
        "name": "Alanine (Ala / A)",
        "property": "small, nonpolar aliphatic",
        "role": "Ala has a compact methyl side chain that packs easily inside alpha-helices and hydrophobic interiors without introducing steric strain or polarity.",
        "what_if": "Removing or substituting Ala typically causes minimal disruption on exposed loops, though replacing it with a bulky or charged residue inside a tight core can destabilize local packing.",
    },
    "ARG": {
        "name": "Arginine (Arg / R)",
        "property": "positively charged (basic), guanidinium",
        "role": "Arg carries a resonance-stabilized positive charge at physiological pH. It frequently forms salt bridges, stabilizes protein–DNA/RNA complexes via phosphate contacts, and participates in active sites or substrate recognition.",
        "what_if": "Removing or neutralizing Arg can weaken salt bridges, disrupt electrostatic binding to DNA/RNA phosphates or negatively charged ligands, and may lower stability or catalytic efficiency.",
    },
    "ASN": {
        "name": "Asparagine (Asn / N)",
        "property": "polar uncharged, amide",
        "role": "Asn contributes versatile hydrogen-bond donor/acceptor groups on protein surfaces, commonly caps helices/turns, and serves as a motif site for N-linked glycosylation (Asn-X-Ser/Thr).",
        "what_if": "Removing Asn may eliminate local hydrogen bonds, helix-capping contacts, or a glycosylation attachment site, which can affect folding stability or surface recognition.",
    },
    "ASP": {
        "name": "Aspartate (Asp / D)",
        "property": "negatively charged (acidic), carboxylate",
        "role": "Asp is negatively charged at physiological pH and often forms salt bridges, coordinates divalent metal ions (such as Mg²⁺ or Ca²⁺), or acts as a general acid/base in enzyme active sites.",
        "what_if": "Removing Asp can break salt bridges, weaken metal-ion coordination, or abolish catalytic proton transfer if it lies within an active site.",
    },
    "CYS": {
        "name": "Cysteine (Cys / C)",
        "property": "polar thiol (sulfhydryl)",
        "role": "Cys contains a reactive thiol (-SH) group that can covalently cross-link to another Cys as a disulfide bond (S–S), coordinate catalytic/structural metal ions (like Zn²⁺), or act as a nucleophile in redox and protease reactions.",
        "what_if": "Removing or mutating Cys typically prevents disulfide-bond formation (which can destabilize secreted or extracellular proteins), disrupts metal coordination, or alters redox/catalytic chemistry.",
    },
    "GLN": {
        "name": "Glutamine (Gln / Q)",
        "property": "polar uncharged, amide",
        "role": "Gln is a flexible polar residue whose longer amide side chain forms hydrogen-bond networks on surfaces, bridges protein interfaces, and helps stabilize polar cavities.",
        "what_if": "Removing Gln typically disrupts local hydrogen-bond networks or interface contacts, though surface-exposed Gln residues may be more tolerant than buried ones.",
    },
    "GLU": {
        "name": "Glutamate (Glu / E)",
        "property": "negatively charged (acidic), carboxylate",
        "role": "Glu is negatively charged at physiological pH and commonly favors alpha-helices, forms stabilizing salt bridges, chelates metal cofactors (such as Mg²⁺/Ca²⁺/Zn²⁺), and acts as a catalytic acid/base.",
        "what_if": "Removing Glu can disrupt ionic salt bridges, reduce metal-ion affinity, or alter catalytic activity and solubility when located in a functional pocket or interface.",
    },
    "GLY": {
        "name": "Glycine (Gly / G)",
        "property": "achiral, smallest side chain (-H)",
        "role": "Gly provides exceptional backbone flexibility, enabling tight beta-turns, sharp loops, and close helix–helix packing where any larger side chain would sterically clash.",
        "what_if": "Replacing or removing Gly typically restricts backbone torsion angles and can cause steric clashes in tightly packed turns or membrane-helix crossings.",
    },
    "HIS": {
        "name": "Histidine (His / H)",
        "property": "aromatic imidazole, ionizable near pH 6–7",
        "role": "His can switch easily between neutral and protonated states near physiological pH, making it a classic catalytic acid/base, proton shuttle, and ligand-coordinating residue for Zn²⁺, Fe²⁺/³⁺ (e.g., heme), and Cu²⁺.",
        "what_if": "Removing His may weaken metal-ion coordination, perturb pH-dependent conformational switches, or drastically reduce catalysis if it serves as an active-site proton shuttle.",
    },
    "ILE": {
        "name": "Isoleucine (Ile / I)",
        "property": "beta-branched, nonpolar aliphatic (hydrophobic)",
        "role": "Ile is strongly hydrophobic and beta-branched; it preferentially stabilizes beta-sheets and packs tightly into the water-excluding hydrophobic core of proteins.",
        "what_if": "Removing a buried Ile can create a destabilizing cavity in the hydrophobic core, which may lower thermal stability or perturb nearby beta-sheet packing.",
    },
    "LEU": {
        "name": "Leucine (Leu / L)",
        "property": "nonpolar aliphatic (hydrophobic)",
        "role": "Leu is one of the most common core-packing residues. It stabilizes alpha-helices, hydrophobic cores, and coiled-coil / leucine-zipper dimerization interfaces.",
        "what_if": "Removing Leu typically leaves a void in the hydrophobic core or weakens nonpolar dimer interfaces, which can decrease structural stability.",
    },
    "LYS": {
        "name": "Lysine (Lys / K)",
        "property": "positively charged (basic), primary amine",
        "role": "Lys carries a flexible positively charged ε-amino group that forms salt bridges, binds negatively charged nucleic acids or cofactors (like ATP/PLP), and undergoes key post-translational modifications (acetylation, ubiquitination, methylation).",
        "what_if": "Removing Lys can break electrostatic interactions with DNA/RNA/substrates, disrupt catalytic Schiff-base or oxyanion stabilization, or abolish regulatory modification sites.",
    },
    "MET": {
        "name": "Methionine (Met / M)",
        "property": "nonpolar thioether",
        "role": "Met is a hydrophobic, flexible residue whose sulfur-containing side chain packs in nonpolar cores and interacts favorably with aromatic rings; it is also the canonical initiator residue at translation start sites.",
        "what_if": "Removing an internal Met may slightly weaken hydrophobic core packing, while altering the initiator Met can prevent proper translation initiation.",
    },
    "PHE": {
        "name": "Phenylalanine (Phe / F)",
        "property": "bulky aromatic, nonpolar (hydrophobic)",
        "role": "Phe provides a rigid hydrophobic phenyl ring that stabilizes protein cores and binding pockets via hydrophobic packing and aromatic pi–pi stacking interactions.",
        "what_if": "Removing Phe can open a large cavity in the core or abolish aromatic stacking contacts that orient ligands, bases, or neighboring domains.",
    },
    "PRO": {
        "name": "Proline (Pro / P)",
        "property": "cyclic imino acid, conformationally rigid",
        "role": "Pro locks the backbone phi angle and lacks a backbone amide H-bond donor. It frequently introduces kinks in alpha-helices, stabilizes tight turns, and defines protein–protein recognition motifs.",
        "what_if": "Removing Pro typically relieves a backbone rigidity constraint or helical kink, which can destabilize turns or alter the local orientation of adjacent secondary-structure elements.",
    },
    "SER": {
        "name": "Serine (Ser / S)",
        "property": "polar uncharged, hydroxyl (-OH)",
        "role": "Ser forms short hydrogen bonds (including helix caps), acts as a catalytic nucleophile in serine proteases/lipases, and is a major site for regulatory phosphorylation and O-linked glycosylation.",
        "what_if": "Removing Ser can disrupt local hydrogen bonding, abolish catalytic nucleophilicity if part of a catalytic triad, or eliminate a phosphorylation-controlled signaling switch.",
    },
    "THR": {
        "name": "Threonine (Thr / T)",
        "property": "beta-branched polar, hydroxyl (-OH)",
        "role": "Thr combines hydrogen-bonding polarity with beta-branched bulk, favoring beta-sheets, turn stabilization, active-site H-bond networks, and phosphorylation/glycosylation regulation.",
        "what_if": "Removing Thr may disrupt local hydrogen bonds or beta-sheet geometry, and can block post-translational phosphorylation if it sits in a kinase motif.",
    },
    "TRP": {
        "name": "Tryptophan (Trp / W)",
        "property": "largest aromatic, indole ring (amphipathic)",
        "role": "Trp is a bulky aromatic anchor common in hydrophobic cores, aromatic cages, DNA/ligand intercalation sites, and membrane-protein headgroup interfaces. It also contributes most of a protein's UV absorbance at 280 nm.",
        "what_if": "Removing Trp typically creates a significant packing cavity or disrupts pi-stacking / cation–pi recognition, which can strongly impact local fold stability or ligand binding.",
    },
    "TYR": {
        "name": "Tyrosine (Tyr / Y)",
        "property": "aromatic with phenolic hydroxyl (-OH)",
        "role": "Tyr pairs a rigid aromatic ring for hydrophobic/pi stacking with a hydrogen-bonding phenolic -OH. It is also a key regulatory phosphorylation site in receptor tyrosine kinases and signaling cascades.",
        "what_if": "Removing Tyr can weaken aromatic stacking and specific hydrogen bonds, or eliminate a critical tyrosine phosphorylation switch in signaling proteins.",
    },
    "VAL": {
        "name": "Valine (Val / V)",
        "property": "beta-branched, nonpolar aliphatic (hydrophobic)",
        "role": "Val is compact, hydrophobic, and beta-branched; it preferentially stabilizes beta-strands and contributes to tight nonpolar packing inside the protein core.",
        "what_if": "Removing Val may modestly loosen core packing or destabilize a beta-strand, depending on how tightly buried the side chain is.",
    },
}

DNA_BASE_INFO: dict[str, dict[str, str]] = {
    "A": {
        "name": "Deoxyadenosine (dA / A)",
        "role": "Purine DNA nucleotide paired with thymine (T) through two Watson–Crick hydrogen bonds. Its deoxyribose-phosphate backbone forms the negatively charged outer rail of the DNA double helix.",
        "what_if": "Removing or substituting dA typically breaks its A:T base pair (2 H-bonds), disrupts base-stacking energy, and may alter sequence-specific protein recognition (e.g., transcription factor binding).",
    },
    "T": {
        "name": "Deoxythymidine (dT / T)",
        "role": "Pyrimidine DNA nucleotide paired with adenine (A) through two Watson–Crick hydrogen bonds. Its C5 methyl group projects into the major groove, aiding DNA-binding protein specificity and protecting against deamination misreads.",
        "what_if": "Removing or substituting dT can break its A:T base pair, alter major-groove hydrophobic contacts for bound proteins, and locally distort helix geometry.",
    },
    "G": {
        "name": "Deoxyguanosine (dG / G)",
        "role": "Purine DNA nucleotide paired with cytosine (C) through three Watson–Crick hydrogen bonds, providing higher thermal stability and strong base stacking along the double helix.",
        "what_if": "Removing or substituting dG typically disrupts a strong G:C base pair (3 H-bonds), weakens local duplex thermal stability, and can disrupt major-groove hydrogen-bond readouts.",
    },
    "C": {
        "name": "Deoxycytidine (dC / C)",
        "role": "Pyrimidine DNA nucleotide paired with guanine (C:G, three Watson–Crick hydrogen bonds). CpG cytosines are also key targets for epigenetic 5-methylcytosine modification.",
        "what_if": "Removing or substituting dC can break a strong G:C pair (3 H-bonds), destabilize local duplex melting temperature, and may alter epigenetic methylation motifs.",
    },
    "I": {
        "name": "Deoxyinosine (dI)",
        "role": "Modified purine nucleotide that can form wobble base pairs with C, A, or T in DNA structures.",
        "what_if": "Removing dI may alter local base-pairing hydrogen bonds and stacking stability.",
    },
}

RNA_BASE_INFO: dict[str, dict[str, str]] = {
    "A": {
        "name": "Adenosine (rA / A)",
        "role": "Purine RNA nucleotide pairing with uracil (U) via two hydrogen bonds. RNA's 2'-hydroxyl (-OH) group promotes A-form helices and diverse tertiary hydrogen-bond networks (such as A-minor motifs).",
        "what_if": "Removing rA can break stem base pairs, destabilize RNA base stacking, or disrupt tertiary contacts that fold structured RNAs (like tRNA or ribozymes).",
    },
    "U": {
        "name": "Uridine (rU / U)",
        "role": "Pyrimidine RNA nucleotide pairing with adenine (A, two H-bonds) or forming G:U wobble pairs that introduce characteristic geometry and flexibility in RNA secondary structure.",
        "what_if": "Removing rU typically disrupts A:U or G:U wobble pairing and may destabilize hairpin stems, anticodon loops, or RNA–protein contacts.",
    },
    "G": {
        "name": "Guanosine (rG / G)",
        "role": "Purine RNA nucleotide pairing strongly with cytosine (G:C, three H-bonds) or flexibly with uracil (G:U wobble). Frequently anchors catalytic sites and tertiary turns in structured RNAs.",
        "what_if": "Removing rG can weaken strong G:C base pairs, disrupt wobble geometry, or perturb tertiary RNA folding.",
    },
    "C": {
        "name": "Cytidine (rC / C)",
        "role": "Pyrimidine RNA nucleotide pairing with guanine (G:C, three H-bonds) to stabilize double-stranded stems and complex tertiary folds.",
        "what_if": "Removing rC typically breaks a three-H-bond G:C pair and can reduce stem stability or alter binding recognition.",
    },
    "T": {
        "name": "Ribothymidine / Thymine-like RNA base",
        "role": "Modified uridine-like base (e.g., 5-methyluridine / T-loop motif) often found in tRNA TΨC loops to stabilize tertiary L-shaped folding.",
        "what_if": "Removing it may weaken loop-loop tertiary stabilization in structured RNA.",
    },
}

ION_COFACTOR_INFO: dict[str, dict[str, Any]] = {
    "ZN": {
        "title": "Zinc Ion (Zn²⁺)",
        "category": "ION / COFACTOR",
        "role": "Zn²⁺ is a redox-inactive divalent metal ion commonly coordinated tetrahedrally by His, Cys, Asp, or Glu side chains. It stabilizes structural motifs (such as zinc fingers and insulin hexamers) and acts as a Lewis acid catalyst in enzymes (e.g., carbonic anhydrase, metalloproteases).",
        "what_if": "Removing Zn²⁺ typically destabilizes metal-coordinated loops or oligomer interfaces (such as hexameric packing) and can abolish catalytic activity in zinc-dependent enzymes.",
    },
    "MG": {
        "title": "Magnesium Ion (Mg²⁺)",
        "category": "ION / COFACTOR",
        "role": "Mg²⁺ is a small, tightly hydrated divalent cation that neutralizes negatively charged phosphate backbones in DNA/RNA, stabilizes folded tRNA/ribozyme cores, and coordinates ATP/ADP/NTPs in kinases and polymerases.",
        "what_if": "Removing Mg²⁺ can weaken phosphate charge shielding, destabilize nucleic-acid tertiary folds, or prevent nucleotide-dependent catalysis.",
    },
    "CA": {
        "title": "Calcium Ion (Ca²⁺)",
        "category": "ION / COFACTOR",
        "role": "Ca²⁺ frequently acts as both a structural stabilizer (often coordinated by Asp/Glu oxygens in EF-hands or loop clamps) and a cellular signaling switch that shifts protein conformation upon binding.",
        "what_if": "Removing Ca²⁺ may destabilize loop structure, increase protease susceptibility, or lock a signaling protein into an inactive conformation.",
    },
    "FE": {
        "title": "Iron Ion (Fe²⁺ / Fe³⁺)",
        "category": "ION / COFACTOR",
        "role": "Iron participates in reversible oxygen binding (e.g., heme in hemoglobin/myoglobin) and electron-transfer/redox catalysis (e.g., cytochromes, iron-sulfur clusters).",
        "what_if": "Removing Fe typically abolishes oxygen transport or redox electron-transfer capability and can disrupt porphyrin or cluster geometry.",
    },
    "FE2": {
        "title": "Ferrous Iron Ion (Fe²⁺)",
        "category": "ION / COFACTOR",
        "role": "Reduced iron (Fe²⁺) coordinates oxygen, substrates, or electron carriers in redox-active metalloproteins and heme centers.",
        "what_if": "Removing Fe²⁺ typically halts catalytic oxidation/reduction or reversible ligand binding at the active center.",
    },
    "MN": {
        "title": "Manganese Ion (Mn²⁺)",
        "category": "ION / COFACTOR",
        "role": "Mn²⁺ acts as a catalytic cofactor in hydrolases, transferases, superoxide dismutases, and nucleic-acid processing enzymes.",
        "what_if": "Removing Mn²⁺ can markedly reduce enzyme turnover or destabilize phosphate/carboxylate coordination.",
    },
    "CU": {
        "title": "Copper Ion (Cu⁺ / Cu²⁺)",
        "category": "ION / COFACTOR",
        "role": "Copper cycles between Cu⁺ and Cu²⁺ to mediate electron transfer and oxidase chemistry (typically coordinated by His, Cys, or Met).",
        "what_if": "Removing Cu typically eliminates redox electron transfer or catalytic activity at the metal center.",
    },
    "CO": {
        "title": "Cobalt Ion (Co²⁺)",
        "category": "ION / COFACTOR",
        "role": "Cobalt serves as a metal cofactor in cobalamin (vitamin B12) and certain metalloenzymes, or acts as a crystallographic substitute for Zn²⁺/Mg²⁺.",
        "what_if": "Removing Co²⁺ may weaken coordination geometry or enzyme activity if it is catalytically essential.",
    },
    "NI": {
        "title": "Nickel Ion (Ni²⁺)",
        "category": "ION / COFACTOR",
        "role": "Nickel can be a catalytic cofactor (e.g., urease, hydrogenases) or a crystallization/purification ion bound to surface histidines.",
        "what_if": "Removing Ni²⁺ typically has little effect if it is a surface crystallization artifact, or disrupts catalysis if located in a native active site.",
    },
    "NA": {
        "title": "Sodium Ion (Na⁺)",
        "category": "ION / COFACTOR",
        "role": "Na⁺ is a monovalent counter-ion that balances surface charges and nucleic-acid phosphate repulsion, and can occasionally stabilize specific regulatory loops (as in thrombin).",
        "what_if": "Removing a solvent-exposed Na⁺ typically has minimal local impact in a preview, though specific allosteric Na⁺ sites can shift enzyme affinity.",
    },
    "K": {
        "title": "Potassium Ion (K⁺)",
        "category": "ION / COFACTOR",
        "role": "K⁺ is the major intracellular monovalent cation; it stabilizes G-quadruplexes, folded RNAs, ion-channel selectivity filters, and certain kinase/enzyme active sites.",
        "what_if": "Removing K⁺ from a structural site (like a G-quadruplex core or selectivity filter) can destabilize local coordination, whereas surface counter-ions are less critical.",
    },
    "CL": {
        "title": "Chloride Ion (Cl⁻)",
        "category": "ION / COFACTOR",
        "role": "Cl⁻ acts as a negatively charged counter-ion balancing positively charged surface patches (Arg/Lys) or occasionally serving as an allosteric/crystallization ion.",
        "what_if": "Removing Cl⁻ typically leaves the macromolecular backbone unchanged, though it may expose a positively charged local patch.",
    },
    "HEM": {
        "title": "Heme Prosthetic Group (HEM)",
        "category": "ION / COFACTOR",
        "role": "Heme is an iron-porphyrin cofactor essential for reversible O₂ binding (globins), electron transfer (cytochromes), and peroxide/oxidation catalysis.",
        "what_if": "Removing heme typically leaves a large hydrophobic pocket and eliminates oxygen-binding or redox function.",
    },
    "ATP": {
        "title": "Adenosine Triphosphate (ATP)",
        "category": "ION / COFACTOR",
        "role": "ATP supplies chemical energy and phosphoryl groups for kinases, motors, helicases, chaperones, and active transporters, usually coordinated alongside Mg²⁺.",
        "what_if": "Removing ATP leaves the nucleotide-binding pocket empty and illustrates the unbound (apo) state; kinases and motors cannot power their catalytic cycle without it.",
    },
    "ADP": {
        "title": "Adenosine Diphosphate (ADP)",
        "category": "ION / COFACTOR",
        "role": "ADP is the product/cofactor state of ATP hydrolysis, often stabilizing distinct conformational states of kinases, ATPases, and motor domains.",
        "what_if": "Removing ADP exposes the nucleotide-binding pocket; conformational states coupled to ADP binding may shift in vivo.",
    },
    "GTP": {
        "title": "Guanosine Triphosphate (GTP)",
        "category": "ION / COFACTOR",
        "role": "GTP acts as an energy source and conformational 'ON' switch in G-proteins, RAS family GTPases, and translation factors.",
        "what_if": "Removing GTP exposes the switch pocket; small GTPases generally lose their active signaling conformation without bound GTP.",
    },
    "GDP": {
        "title": "Guanosine Diphosphate (GDP)",
        "category": "ION / COFACTOR",
        "role": "GDP typically stabilizes the inactive ('OFF') conformation of GTPases and heterotrimeric G-proteins.",
        "what_if": "Removing GDP opens the P-loop / guanine-binding site, modeling a nucleotide-free intermediate state.",
    },
    "NAD": {
        "title": "Nicotinamide Adenine Dinucleotide (NAD⁺/NADH)",
        "category": "ION / COFACTOR",
        "role": "NAD is a central hydride-transfer redox cofactor used by dehydrogenases across glycolysis, the citric acid cycle, and sirtuin signaling.",
        "what_if": "Removing NAD typically prevents hydride transfer in dehydrogenase active sites while leaving the surrounding Rossmann-fold pocket intact.",
    },
    "NAP": {
        "title": "NADP⁺ / NADPH Cofactor",
        "category": "ION / COFACTOR",
        "role": "NADP(H) supplies reducing equivalents for anabolic biosynthesis and antioxidant defense pathways.",
        "what_if": "Removing NADP(H) eliminates electron/hydride transfer capacity in the catalytic cleft.",
    },
    "FAD": {
        "title": "Flavin Adenine Dinucleotide (FAD)",
        "category": "ION / COFACTOR",
        "role": "FAD is a tightly bound redox cofactor capable of both one-electron and two-electron transfers in flavoproteins and oxidoreductases.",
        "what_if": "Removing FAD leaves a deep cofactor pocket and typically abolishes redox catalysis.",
    },
    "SO4": {
        "title": "Sulfate Ion (SO₄²⁻)",
        "category": "LIGAND",
        "role": "Sulfate is a common crystallization precipitant ion that often mimics phosphate groups inside positively charged binding pockets.",
        "what_if": "Removing SO₄²⁻ typically has no native structural penalty if it originated from crystallization buffer, though it highlights an anion-binding site.",
    },
    "PO4": {
        "title": "Phosphate Ion (PO₄³⁻)",
        "category": "ION / COFACTOR",
        "role": "Phosphate may represent a native enzymatic substrate/product, a bound regulatory anion, or a crystallization buffer component mimicking nucleic-acid/phospho-ester groups.",
        "what_if": "Removing PO₄³⁻ clears the anion pocket; functional impact depends on whether it is a catalytic substrate or a buffer ion.",
    },
    "GOL": {
        "title": "Glycerol (GOL)",
        "category": "LIGAND",
        "role": "Glycerol is very commonly used as a cryoprotectant in X-ray crystallography rather than a native biological ligand.",
        "what_if": "Removing glycerol typically cleans up the visual preview without affecting native macromolecular structure.",
    },
    "EDO": {
        "title": "Ethylene Glycol (EDO)",
        "category": "LIGAND",
        "role": "Ethylene glycol is typically a cryoprotectant solvent molecule added during crystal freezing.",
        "what_if": "Removing EDO generally improves visual clarity with no expected effect on the native protein fold.",
    },
}

COMMON_IONS = frozenset({
    "ZN", "MG", "CA", "FE", "FE2", "MN", "CU", "CU1", "CO", "NI",
    "NA", "CL", "K", "BR", "IOD", "SR", "BA", "CS", "LI", "RB", "CD", "HG",
})


def _euclidean(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _format_res_key(chain: str, resseq: Any, icode: str = "") -> str:
    return f"{chain}:{resseq}{icode or ''}"


def _parse_optional_int(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    try:
        return int(str(val).strip())
    except (ValueError, TypeError):
        return None


def _match_disulfides(
    chain: str,
    resname: str,
    resseq: Optional[int],
    icode: str,
    partner_disulfides: Optional[list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    if not partner_disulfides or resseq is None or resname.upper() != "CYS":
        return []
    hits: list[dict[str, Any]] = []
    target_label = f"{resseq}{icode or ''}"
    for ds in partner_disulfides:
        c1 = str(ds.get("chain_1") or "")
        c2 = str(ds.get("chain_2") or "")
        r1 = _parse_optional_int(ds.get("res_1"))
        r2 = _parse_optional_int(ds.get("res_2"))
        l1 = str(ds.get("res_1_label") or (f"{r1}{ds.get('icode_1') or ''}" if r1 is not None else ""))
        l2 = str(ds.get("res_2_label") or (f"{r2}{ds.get('icode_2') or ''}" if r2 is not None else ""))
        dist = ds.get("distance_angstrom")
        src = str(ds.get("source") or "parsed_from_file")
        if c1 == chain and (r1 == resseq or (l1 and l1 == target_label)):
            hits.append({
                "type": "disulfide_bond",
                "partner_chain": c2,
                "partner_resname": "CYS",
                "partner_res_label": l2 or str(r2 or ""),
                "distance_angstrom": dist,
                "source": src,
                "summary": (
                    f"Forms a disulfide bond with CYS {c2}:{l2 or r2}"
                    + (f" (SG–SG distance {dist} Å)" if dist is not None else "")
                    + f" [{src}]."
                ),
            })
        elif c2 == chain and (r2 == resseq or (l2 and l2 == target_label)):
            hits.append({
                "type": "disulfide_bond",
                "partner_chain": c1,
                "partner_resname": "CYS",
                "partner_res_label": l1 or str(r1 or ""),
                "distance_angstrom": dist,
                "source": src,
                "summary": (
                    f"Forms a disulfide bond with CYS {c1}:{l1 or r1}"
                    + (f" (SG–SG distance {dist} Å)" if dist is not None else "")
                    + f" [{src}]."
                ),
            })
    return hits


def _summarize_nearby_atoms(
    chain: str,
    resname: str,
    resseq: Optional[int],
    selected_xyz: Optional[tuple[float, float, float]],
    nearby_atoms: Optional[list[dict[str, Any]]],
    max_distance: float = COORDINATION_DISTANCE_ANGSTROM,
) -> list[dict[str, Any]]:
    if not nearby_atoms:
        return []
    by_residue: dict[tuple[str, str, str], dict[str, Any]] = {}
    for atom in nearby_atoms:
        ac = str(atom.get("chain") or "")
        arn = str(atom.get("resname") or atom.get("resn") or "").upper()
        ars = atom.get("resseq") if atom.get("resseq") is not None else atom.get("resi")
        a_icode = str(atom.get("icode") or "")
        a_label = f"{ars}{a_icode}" if ars is not None else ""
        # Skip self-residue atoms
        if ac == chain and arn == resname.upper() and str(ars) == str(resseq):
            continue
        dist_val = atom.get("distance_angstrom")
        if dist_val is None and selected_xyz is not None:
            try:
                ax, ay, az = float(atom["x"]), float(atom["y"]), float(atom["z"])
                dist_val = round(_euclidean(selected_xyz, (ax, ay, az)), 2)
            except (KeyError, TypeError, ValueError):
                dist_val = None
        if dist_val is not None:
            try:
                dist_f = float(dist_val)
            except (TypeError, ValueError):
                continue
            if dist_f > max_distance:
                continue
        else:
            dist_f = None
        aname = str(atom.get("name") or atom.get("atom") or "").strip()
        key = (ac, arn, a_label)
        existing = by_residue.get(key)
        if existing is None or (dist_f is not None and (existing["distance_angstrom"] is None or dist_f < existing["distance_angstrom"])):
            by_residue[key] = {
                "type": "coordination_or_contact",
                "partner_chain": ac,
                "partner_resname": arn,
                "partner_res_label": a_label,
                "partner_atom": aname,
                "distance_angstrom": round(dist_f, 2) if dist_f is not None else None,
                "summary": (
                    f"{arn} {ac}:{a_label}"
                    + (f" ({aname})" if aname else "")
                    + (f" — {dist_f:.2f} Å" if dist_f is not None else "")
                ),
            }
    ordered = sorted(
        by_residue.values(),
        key=lambda item: (item["distance_angstrom"] if item["distance_angstrom"] is not None else 999.0),
    )
    return ordered[:10]


def _match_uniprot_features(
    resseq: Optional[int],
    uniprot_features: Optional[list[dict[str, Any]]],
    sequence_offset: int = 0,
) -> list[dict[str, Any]]:
    if not uniprot_features or resseq is None:
        return []
    mapped_pos = resseq - sequence_offset
    matches: list[dict[str, Any]] = []
    for feat in uniprot_features:
        if not isinstance(feat, dict):
            continue
        ftype = str(feat.get("type") or "").strip()
        if not ftype:
            continue
        start = _parse_optional_int(feat.get("start"))
        end = _parse_optional_int(feat.get("end"))
        if start is None and end is None:
            continue
        if start is None:
            start = end
        if end is None:
            end = start
        assert start is not None and end is not None
        if start <= mapped_pos <= end:
            desc = str(feat.get("description") or "").strip()
            matches.append({
                "type": ftype,
                "start": start,
                "end": end,
                "description": desc,
                "summary": (
                    f"UniProt {ftype} ({start}" + (f"–{end}" if end != start else "") + ")"
                    + (f": {desc}" if desc else "")
                ),
            })
    return matches


def _classify_nucleic(resname: str) -> Optional[str]:
    rn = resname.upper()
    if rn in {"DA", "DT", "DG", "DC", "DI", "THY"}:
        return "dna"
    if rn in {"U", "DU", "URA", "PSU", "5MU", "H2U", "M2G", "OMG", "OMC", "OMU", "7MG", "1MA", "1MG", "2MG", "M7G", "BRU"}:
        return "rna"
    if rn in {"A", "C", "G", "ADE", "CYT", "GUA"}:
        return "rna_or_dna"
    return None


def _nucleic_base_key(resname: str) -> str:
    rn = resname.upper()
    mapping = {
        "DA": "A", "ADE": "A", "A": "A", "1MA": "A", "6MA": "A", "MIA": "A", "T6A": "A",
        "DT": "T", "THY": "T", "T": "T", "5MU": "T",
        "DU": "U", "URA": "U", "U": "U", "PSU": "U", "H2U": "U", "BRU": "U", "OMU": "U",
        "DG": "G", "GUA": "G", "G": "G", "M2G": "G", "OMG": "G", "7MG": "G", "2MG": "G", "1MG": "G", "M7G": "G",
        "DC": "C", "CYT": "C", "C": "C", "5MC": "C", "OMC": "C",
        "DI": "I", "I": "I",
    }
    return mapping.get(rn, "A")


def _atom_backbone_note(element: str, atom_name: str, is_nucleic: bool) -> str:
    an = (atom_name or "").upper().strip()
    if not an:
        return ""
    if is_nucleic:
        if an in {"P", "OP1", "OP2", "O1P", "O2P", "O5'", "O3'", "C3'", "C4'", "C5'", "O4'", "C1'", "C2'"}:
            return f" Clicked atom {an} ({element or '?'}) belongs to the sugar-phosphate backbone."
        if an == "O2'":
            return " Clicked atom O2' is the RNA-defining ribose hydroxyl group."
        return f" Clicked atom {an} ({element or '?'}) is part of the nucleobase involved in H-bonding/stacking."
    if an in {"N", "CA", "C", "O", "OXT"}:
        return f" Clicked atom {an} ({element or '?'}) lies on the polypeptide main-chain backbone."
    return f" Clicked atom {an} ({element or '?'}) belongs to the amino-acid side chain."


def explain_structure_part(
    resname: str,
    chain: str = "A",
    resseq: Optional[int] = None,
    icode: str = "",
    element: str = "",
    atom_name: str = "",
    record_type: str = "ATOM",
    molecule_type: Optional[str] = None,
    x: Optional[float] = None,
    y: Optional[float] = None,
    z: Optional[float] = None,
    partner_disulfides: Optional[list[dict[str, Any]]] = None,
    nearby_atoms: Optional[list[dict[str, Any]]] = None,
    neighbor_gap: Optional[dict[str, Any]] = None,
    uniprot_features: Optional[list[dict[str, Any]]] = None,
    sequence_offset: int = 0,
    uniprot_accession: Optional[str] = None,
) -> dict[str, Any]:
    """Build a structured, honest plain-English explanation for a selected part."""
    rn = (resname or "UNK").strip().upper()
    ch = (chain or "A").strip()
    rec = (record_type or "ATOM").strip().upper()
    el = (element or "").strip().upper()
    an = (atom_name or "").strip().upper()
    mtype_hint = (molecule_type or "").strip().lower()
    res_label = f"{resseq}{icode or ''}" if resseq is not None else "—"
    selected_xyz = (float(x), float(y), float(z)) if (x is not None and y is not None and z is not None) else None

    # 1. Base category & general biochemistry explanation
    is_water = rn in WATER_RESNAMES
    is_aa = rn in AMINO_ACID_INFO
    na_guess = _classify_nucleic(rn)
    if mtype_hint == "dna" and na_guess:
        na_kind = "dna"
    elif mtype_hint == "rna" and na_guess:
        na_kind = "rna"
    else:
        na_kind = na_guess

    suggested_actions: list[dict[str, str]] = []
    if is_water:
        category = "WATER"
        title = f"Water Molecule ({rn} {ch}:{res_label})"
        role = (
            "Crystallographic/solvent water molecule (HOH). Structural waters stabilize "
            "protein folds and binding pockets by bridging hydrogen bonds between polar "
            "side chains, backbone groups, DNA/RNA phosphates, or ligands."
        )
        what_if = (
            "Removing a bulk surface water typically has little effect on overall structure "
            "in a visual preview, while removing a tightly buried or catalytic water may "
            "break bridging hydrogen bonds or alter local binding specificity."
        )
        suggested_actions.append({
            "id": "remove_waters",
            "label": "Remove Waters from 3D Preview",
            "action_type": "remove_waters",
        })
    elif rn in ION_COFACTOR_INFO:
        info = ION_COFACTOR_INFO[rn]
        category = info["category"]
        title = f"{info['title']} — {ch}:{res_label}"
        role = info["role"]
        what_if = info["what_if"]
        suggested_actions.append({
            "id": "remove_ligand",
            "label": f"Remove {rn} from 3D Preview",
            "action_type": "remove_ligand",
        })
    elif rn in COMMON_IONS:
        category = "ION / COFACTOR"
        title = f"Metal / Inorganic Ion ({rn} {ch}:{res_label})"
        role = (
            f"{rn} is a bound inorganic ion that typically balances local electrostatic "
            "charges, stabilizes loop geometry, or supports catalytic coordination."
        )
        what_if = (
            f"Removing {rn} can weaken local electrostatic stabilization or metal-assisted "
            "coordination; impact depends on whether it is a functional cofactor or a buffer counter-ion."
        )
        suggested_actions.append({
            "id": "remove_ligand",
            "label": f"Remove {rn} from 3D Preview",
            "action_type": "remove_ligand",
        })
    elif is_aa:
        aa = AMINO_ACID_INFO[rn]
        category = "AMINO ACID"
        title = f"{aa['name']} — Chain {ch}:{res_label}"
        role = f"Side chain: {aa['property']}. {aa['role']}{_atom_backbone_note(el, an, is_nucleic=False)}"
        what_if = aa["what_if"]
        suggested_actions.extend([
            {"id": "send_mutation", "label": "Send to Mutation Lab", "action_type": "send_to_mutation_lab"},
            {"id": "inspect_protein", "label": "Inspect in Protein Explorer", "action_type": "inspect_protein"},
        ])
    elif na_kind is not None:
        base_letter = _nucleic_base_key(rn)
        if na_kind == "dna":
            category = "DNA BASE"
            binfo = DNA_BASE_INFO.get(base_letter, DNA_BASE_INFO["A"])
        else:
            category = "RNA BASE"
            binfo = RNA_BASE_INFO.get(base_letter, RNA_BASE_INFO["A"])
        title = f"{binfo['name']} — Chain {ch}:{res_label}"
        role = f"{binfo['role']}{_atom_backbone_note(el, an, is_nucleic=True)}"
        what_if = binfo["what_if"]
        suggested_actions.extend([
            {"id": "open_nucleic", "label": "Open DNA/RNA Sequence", "action_type": "open_nucleic_sequence"},
            {"id": "send_mutation", "label": "Send to Mutation Lab", "action_type": "send_to_mutation_lab"},
        ])
    else:
        category = "LIGAND"
        title = f"Ligand / Non-standard Residue ({rn} {ch}:{res_label})"
        role = (
            f"Non-standard or small-molecule {rec} entry ({rn}). Without a specific curated "
            "annotation, it may represent a bound drug/substrate, cofactor, modified residue, "
            "or crystallization additive."
        )
        what_if = (
            f"Removing {rn} from this local preview clears the pocket visually; actual biological "
            "consequences depend on whether {rn} is an essential functional ligand or an additive."
        ).format(rn=rn)
        suggested_actions.append({
            "id": "remove_ligand",
            "label": f"Remove {rn} from 3D Preview",
            "action_type": "remove_ligand",
        })

    # 2. Structure-derived context (disulfides, coordination, neighboring gaps)
    coordination_or_bonds: list[dict[str, Any]] = []
    evidence_sources: list[str] = ["general_biochemistry"]

    ds_hits = _match_disulfides(ch, rn, resseq, icode, partner_disulfides)
    if ds_hits:
        category = "DISULFIDE"
        coordination_or_bonds.extend(ds_hits)
        evidence_sources.append("structure_derived")
        partner_txt = ", ".join(
            f"CYS {h['partner_chain']}:{h['partner_res_label']}"
            + (f" ({h['distance_angstrom']} Å)" if h.get("distance_angstrom") is not None else "")
            + (f" [{h['source']}]" if h.get("source") else "")
            for h in ds_hits
        )
        role = f"{role} In this structure, it is disulfide-bonded to {partner_txt}."
        what_if = (
            f"Breaking or removing this CYS typically severs the covalent disulfide cross-link to "
            f"{partner_txt}, which can reduce local thermal stability or perturb extracellular/folded conformation."
        )

    nearby_hits = _summarize_nearby_atoms(ch, rn, resseq, selected_xyz, nearby_atoms)
    if nearby_hits:
        coordination_or_bonds.extend(nearby_hits)
        if "structure_derived" not in evidence_sources:
            evidence_sources.append("structure_derived")
        neighbor_summary = ", ".join(h["summary"] for h in nearby_hits[:6])
        if category in ("ION / COFACTOR", "LIGAND"):
            role = f"{role} Nearby coordinating/contact residues within {COORDINATION_DISTANCE_ANGSTROM:.1f} Å: {neighbor_summary}."
            what_if = (
                f"{what_if} Local contacts that may be affected include: {neighbor_summary}."
            )
        elif category == "WATER":
            role = f"{role} Within hydrogen-bonding range ({COORDINATION_DISTANCE_ANGSTROM:.1f} Å) of: {neighbor_summary}."

    if isinstance(neighbor_gap, dict) and neighbor_gap.get("after_res_label"):
        gap_msg = (
            f"Adjacent to unmodeled numbering gap between {neighbor_gap.get('after_res_label')} "
            f"and {neighbor_gap.get('before_res_label')} "
            f"(~{neighbor_gap.get('missing_estimate', '?')} missing residue(s))."
        )
        coordination_or_bonds.append({
            "type": "missing_gap",
            "summary": gap_msg,
        })
        if "structure_derived" not in evidence_sources:
            evidence_sources.append("structure_derived")
        role = f"{role} Note: {gap_msg}"

    # 3. Curated UniProt annotation merge
    uniprot_hits = _match_uniprot_features(resseq, uniprot_features, sequence_offset=sequence_offset)
    if uniprot_hits:
        evidence_sources.append("curated_annotation")
        uni_prefix = f"UniProt {uniprot_accession}: " if uniprot_accession else "UniProt: "
        uni_text = "; ".join(h["summary"] for h in uniprot_hits[:5])
        role = f"{role} Curated annotation ({uni_prefix}{uni_text})."
        coordination_or_bonds.extend({
            "type": "uniprot_feature",
            "feature_type": h["type"],
            "summary": h["summary"],
        } for h in uniprot_hits[:5])

    # Choose strongest honest evidence label
    if "curated_annotation" in evidence_sources:
        evidence_type = "curated_annotation"
    elif "structure_derived" in evidence_sources:
        evidence_type = "structure_derived"
    else:
        evidence_type = "general_biochemistry"

    return {
        "title": title,
        "category": category,
        "role": role,
        "what_if_removed": what_if,
        "evidence_type": evidence_type,
        "evidence_sources": evidence_sources,
        "coordination_or_bonds": coordination_or_bonds,
        "suggested_actions": suggested_actions,
        "disclaimer": DEFAULT_DISCLAIMER,
        "selection": {
            "chain": ch,
            "resname": rn,
            "resseq": resseq,
            "icode": icode,
            "element": el,
            "atom_name": an,
            "record_type": rec,
        },
    }
