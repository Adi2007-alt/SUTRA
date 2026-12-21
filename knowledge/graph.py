"""Typed Biological Knowledge Graph with deterministic BFS Trace & search.

Pure Python, zero web-framework imports.
Never fabricates relationships; every node and edge carries ``evidence_type``.
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Optional

from knowledge.pathways import PATHWAYS

NODE_TYPES = frozenset({
    "organism", "cell", "organelle", "gene", "dna", "rna", "codon",
    "amino_acid", "protein", "structure", "ligand", "reaction",
    "pathway", "mutation", "damage", "repair", "evidence",
})


@dataclass
class KnowledgeNode:
    id: str
    node_type: str
    label: str
    summary: str = ""
    evidence_type: str = "curated_educational"
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class KnowledgeEdge:
    source: str
    target: str
    relation: str
    evidence_type: str = "curated_educational"

    def to_dict(self) -> dict:
        return asdict(self)


class BiologicalKnowledgeGraph:
    """In-memory directed/undirected-queryable typed biological knowledge graph."""

    def __init__(self) -> None:
        self.nodes: dict[str, KnowledgeNode] = {}
        self.edges: list[KnowledgeEdge] = []
        self._adj: dict[str, list[tuple[str, str, str]]] = {}

    def add_node(self, node: KnowledgeNode) -> None:
        if node.node_type not in NODE_TYPES:
            raise ValueError(f"Invalid node_type '{node.node_type}'.")
        self.nodes[node.id] = node
        self._adj.setdefault(node.id, [])

    def add_edge(self, source: str, target: str, relation: str, evidence_type: str = "curated_educational") -> None:
        if source not in self.nodes:
            raise ValueError(f"Dangling edge source node: '{source}'")
        if target not in self.nodes:
            raise ValueError(f"Dangling edge target node: '{target}'")
        edge = KnowledgeEdge(source=source, target=target, relation=relation, evidence_type=evidence_type)
        self.edges.append(edge)
        self._adj.setdefault(source, []).append((target, relation, evidence_type))
        self._adj.setdefault(target, []).append((source, f"inv:{relation}", evidence_type))

    def validate_integrity(self) -> bool:
        for e in self.edges:
            if e.source not in self.nodes or e.target not in self.nodes:
                return False
        return True

    def neighbors(self, node_id: str, depth: int = 1) -> dict:
        if node_id not in self.nodes:
            raise ValueError(f"Node '{node_id}' not found in knowledge graph.")
        max_d = max(1, min(3, int(depth)))
        visited = {node_id: 0}
        q = deque([(node_id, 0)])
        while q:
            cur, d = q.popleft()
            if d >= max_d:
                continue
            for nxt, _, _ in self._adj.get(cur, []):
                if nxt not in visited:
                    visited[nxt] = d + 1
                    q.append((nxt, d + 1))
        node_ids = set(visited.keys())
        sub_nodes = [self.nodes[nid].to_dict() for nid in sorted(node_ids)]
        sub_edges = [e.to_dict() for e in self.edges if e.source in node_ids and e.target in node_ids]
        return {"center": node_id, "depth": max_d, "nodes": sub_nodes, "edges": sub_edges}

    def trace_between(self, source_id: str, target_id: str) -> dict:
        if source_id not in self.nodes or target_id not in self.nodes:
            return {"found": False, "path": [], "edges": [], "reason": "One or both nodes do not exist in the graph."}
        if source_id == target_id:
            return {"found": True, "path": [self.nodes[source_id].to_dict()], "edges": []}

        prev: dict[str, tuple[str, str, str] | None] = {source_id: None}
        q = deque([source_id])
        while q:
            cur = q.popleft()
            if cur == target_id:
                break
            for nxt, rel, ev in self._adj.get(cur, []):
                if nxt not in prev:
                    prev[nxt] = (cur, rel, ev)
                    q.append(nxt)

        if target_id not in prev:
            return {"found": False, "path": [], "edges": [], "reason": "No path connects these nodes."}

        path_ids = []
        path_edges = []
        cur = target_id
        while cur is not None:
            path_ids.append(cur)
            step = prev[cur]
            if step is not None:
                p_node, rel, ev = step
                path_edges.append({"from": p_node, "to": cur, "relation": rel, "evidence_type": ev})
                cur = p_node
            else:
                cur = None
        path_ids.reverse()
        path_edges.reverse()
        return {
            "found": True,
            "path": [self.nodes[nid].to_dict() for nid in path_ids],
            "edges": path_edges,
        }

    def search(self, query: str, limit: int = 20) -> list[dict]:
        tokens = [t for t in (query or "").lower().split() if t]
        if not tokens:
            return [n.to_dict() for n in list(self.nodes.values())[:limit]]
        scored: list[tuple[int, KnowledgeNode]] = []
        for n in self.nodes.values():
            hay = f"{n.id} {n.node_type} {n.label} {n.summary} {n.metadata}".lower()
            score = sum(3 if t in n.label.lower() else (2 if t in n.node_type.lower() else (1 if t in hay else 0)) for t in tokens)
            if score > 0:
                scored.append((score, n))
        scored.sort(key=lambda x: (-x[0], x[1].label))
        return [n.to_dict() for _, n in scored[:limit]]

    def ingest_session_context(self, context: Optional[dict]) -> int:
        """Dynamically attach user session/library/analysis records with provenance."""
        if not context or not isinstance(context, dict):
            return 0
        added = 0
        seq_id = context.get("sequence_id")
        if seq_id:
            nid = f"session_dna:{seq_id}"
            if nid not in self.nodes:
                self.add_node(KnowledgeNode(
                    id=nid,
                    node_type="dna",
                    label=f"Session DNA: {seq_id}",
                    summary=f"User-supplied sequence ({context.get('length_nt', '?')} nt).",
                    evidence_type=str(context.get("evidence_type") or "computed"),
                    metadata={"sha256": context.get("input_sha256")},
                ))
                added += 1
            if "gene:INS" in self.nodes and "ins" in str(seq_id).lower():
                self.add_edge(nid, "gene:INS", "matches_reference_hint", "computed")
        prot_id = context.get("protein_id")
        if prot_id:
            pnid = f"session_protein:{prot_id}"
            if pnid not in self.nodes:
                self.add_node(KnowledgeNode(
                    id=pnid,
                    node_type="protein",
                    label=f"Session Protein: {prot_id}",
                    summary=f"User protein ({context.get('protein_length_aa', '?')} aa).",
                    evidence_type=str(context.get("evidence_type") or "computed"),
                ))
                added += 1
            if seq_id and f"session_dna:{seq_id}" in self.nodes:
                self.add_edge(f"session_dna:{seq_id}", pnid, "translates_to", "computed")
        return added

    def to_summary(self) -> dict:
        return {
            "node_count": len(self.nodes),
            "edge_count": len(self.edges),
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
        }


def build_default_knowledge_graph(session_context: Optional[dict] = None) -> BiologicalKnowledgeGraph:
    """Build curated starter Biological Knowledge Graph linking core SŪTRA concepts."""
    g = BiologicalKnowledgeGraph()
    seed_nodes = [
        KnowledgeNode("organism:human", "organism", "Homo sapiens", "Human model organism (Table 1 nuclear / Table 2 mito)."),
        KnowledgeNode("organism:mouse", "organism", "Mus musculus", "Mouse model organism used for comparative genomics (Ins2)."),
        KnowledgeNode("organism:ecoli", "organism", "Escherichia coli", "Bacterial model organism (Table 11, circular chromosome)."),
        KnowledgeNode("cell:animal", "cell", "Eukaryotic Animal Cell", "Nucleus, mitochondria, ER, Golgi, 80S ribosomes."),
        KnowledgeNode("cell:prokaryote", "cell", "Prokaryotic Cell", "Nucleoid, plasmid, 70S ribosomes."),
        KnowledgeNode("organelle:nucleus", "organelle", "Nucleus", "Site of DNA replication, transcription, splicing, and repair."),
        KnowledgeNode("organelle:mitochondrion", "organelle", "Mitochondrion", "ATP synthesis organelle carrying circular mtDNA (Table 2)."),
        KnowledgeNode("organelle:er", "organelle", "Rough ER", "Secretory protein translation and disulfide bond folding."),
        KnowledgeNode("organelle:granule", "organelle", "Secretory Granule", "Stores processed insulin hexamers with Zn2+."),
        KnowledgeNode("gene:INS", "gene", "INS (Human Insulin)", "RefSeq NM_000207.3 encoding preproinsulin."),
        KnowledgeNode("dna:NM_000207.3", "dna", "INS mRNA/cDNA (NM_000207.3)", "Bundled SŪTRA human insulin sample sequence."),
        KnowledgeNode("rna:INS_mRNA", "rna", "Mature INS mRNA", "Encodes 110-aa preproinsulin precursor."),
        KnowledgeNode("codon:AUG", "codon", "Start Codon AUG", "Encodes Methionine (M); initiates canonical translation."),
        KnowledgeNode("amino_acid:C", "amino_acid", "Cysteine (C)", "Polar thiol amino acid forming stabilizing disulfide bridges."),
        KnowledgeNode("amino_acid:R", "amino_acid", "Arginine (R)", "Positively charged basic amino acid."),
        KnowledgeNode("amino_acid:D", "amino_acid", "Aspartate (D)", "Negatively charged acidic amino acid."),
        KnowledgeNode("protein:P01308", "protein", "Human Insulin (P01308)", "Mature A & B chains linked by disulfide bonds."),
        KnowledgeNode("structure:4INS", "structure", "PDB 4INS (Insulin Hexamer)", "Experimental X-ray structure coordinated with Zn2+ ions.", "experimental"),
        KnowledgeNode("ligand:ZN", "ligand", "Zinc Ion (ZN / Zn2+)", "Coordinates histidine side chains to stabilize insulin hexamers."),
        KnowledgeNode("damage:uv", "damage", "UV Pyrimidine Dimer", "Physical dipyrimidine lesion (TT/TC/CT/CC).", "educational_simulation"),
        KnowledgeNode("damage:oxidation", "damage", "8-oxoG Oxidation", "Chemical guanine oxidation (G->T concept).", "educational_simulation"),
        KnowledgeNode("damage:dsb", "damage", "Double-Strand Break (DSB)", "Break across both DNA strands.", "educational_simulation"),
        KnowledgeNode("repair:BER", "repair", "Base Excision Repair (BER)", "High-fidelity repair for small base lesions.", "educational_simulation"),
        KnowledgeNode("repair:NER", "repair", "Nucleotide Excision Repair (NER)", "Excises bulky UV dimers and crosslinks.", "educational_simulation"),
        KnowledgeNode("repair:HR", "repair", "Homologous Recombination (HR)", "High-fidelity template-guided DSB repair.", "educational_simulation"),
        KnowledgeNode("repair:NHEJ", "repair", "NHEJ", "Error-prone template-independent DSB joining.", "educational_simulation"),
    ]
    for node in seed_nodes:
        g.add_node(node)

    # Pathways & Reactions
    for pid, pw in PATHWAYS.items():
        g.add_node(KnowledgeNode(f"pathway:{pid}", "pathway", pw["name"], pw["summary"], pw["evidence_type"]))
        for rxn in pw["reactions"]:
            rid = f"reaction:{rxn['id']}"
            g.add_node(KnowledgeNode(rid, "reaction", rxn["name"], f"Enzyme: {rxn['enzyme']} ({rxn['compartment']})", rxn["evidence_type"]))
            g.add_edge(f"pathway:{pid}", rid, "contains_reaction", pw["evidence_type"])

    seed_edges = [
        ("organism:human", "cell:animal", "composed_of"),
        ("organism:mouse", "cell:animal", "composed_of"),
        ("organism:ecoli", "cell:prokaryote", "composed_of"),
        ("cell:animal", "organelle:nucleus", "contains"),
        ("cell:animal", "organelle:mitochondrion", "contains"),
        ("cell:animal", "organelle:er", "contains"),
        ("cell:animal", "organelle:granule", "contains"),
        ("organism:human", "gene:INS", "encodes_gene"),
        ("gene:INS", "dna:NM_000207.3", "represented_by"),
        ("dna:NM_000207.3", "rna:INS_mRNA", "transcribed_to"),
        ("rna:INS_mRNA", "codon:AUG", "starts_with"),
        ("rna:INS_mRNA", "protein:P01308", "translated_to"),
        ("protein:P01308", "amino_acid:C", "contains_residue"),
        ("protein:P01308", "structure:4INS", "folds_into"),
        ("structure:4INS", "ligand:ZN", "coordinates"),
        ("organelle:er", "protein:P01308", "folds_precursor"),
        ("organelle:granule", "structure:4INS", "stores_hexamer"),
        ("protein:P01308", "pathway:insulin_synthesis_signaling", "participates_in"),
        ("dna:NM_000207.3", "pathway:central_dogma", "example_for"),
        ("organelle:nucleus", "pathway:dna_damage_response", "hosts"),
        ("damage:uv", "repair:NER", "repaired_by"),
        ("damage:oxidation", "repair:BER", "repaired_by"),
        ("damage:dsb", "repair:HR", "repaired_by"),
        ("damage:dsb", "repair:NHEJ", "repaired_by"),
        ("repair:BER", "pathway:dna_damage_response", "part_of"),
        ("repair:NER", "pathway:dna_damage_response", "part_of"),
        ("repair:HR", "pathway:dna_damage_response", "part_of"),
        ("repair:NHEJ", "pathway:dna_damage_response", "part_of"),
    ]
    for src, tgt, rel in seed_edges:
        g.add_edge(src, tgt, rel)

    g.ingest_session_context(session_context)
    return g
