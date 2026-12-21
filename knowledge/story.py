"""Deterministic Biological Story generator grounded strictly in the knowledge graph.

Zero hallucination: reports only real graph nodes, provenance tags, and explicit
gap markers whenever a stage is not linked in the current knowledge graph.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from core.version import SUTRA_VERSION
from knowledge.graph import BiologicalKnowledgeGraph, build_default_knowledge_graph

THREAD_ORDER = [
    ("organism", "Organism"),
    ("cell", "Cell"),
    ("organelle", "Organelle"),
    ("gene", "Gene"),
    ("dna", "DNA"),
    ("rna", "RNA"),
    ("protein", "Protein"),
    ("structure", "Structure"),
    ("reaction", "Reaction"),
    ("pathway", "Pathway"),
]


def generate_biological_story(
    entity_query: str,
    session_context: Optional[dict] = None,
    graph: Optional[BiologicalKnowledgeGraph] = None,
) -> dict:
    """Build a provenance-tagged step-by-step Biological Story dossier."""
    g = graph if graph is not None else build_default_knowledge_graph(session_context=session_context)
    matches = g.search(entity_query, limit=5)

    if not matches:
        return {
            "schema_version": "1.0",
            "module": "knowledge.story",
            "sutra_version": SUTRA_VERSION,
            "evidence_type": "curated_educational",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "query": entity_query,
            "found": False,
            "anchor_node": None,
            "stages": [
                {
                    "stage_type": st,
                    "stage_label": lbl,
                    "status": "missing",
                    "node": None,
                    "note": "No matching entity found in the current SŪTRA knowledge graph (no facts fabricated).",
                }
                for st, lbl in THREAD_ORDER
            ],
            "missing_links": [lbl for _, lbl in THREAD_ORDER],
            "disclaimer": "Deterministic graph-grounded dossier only. Absent links are marked missing rather than invented.",
        }

    anchor = matches[0]
    neighborhood = g.neighbors(anchor["id"], depth=3)
    by_type: dict[str, dict] = {}
    for node in neighborhood["nodes"]:
        by_type.setdefault(node["node_type"], node)

    stages = []
    missing_links = []
    for stype, slabel in THREAD_ORDER:
        node = by_type.get(stype)
        if node:
            stages.append({
                "stage_type": stype,
                "stage_label": slabel,
                "status": "linked",
                "node": node,
                "evidence_type": node.get("evidence_type", "curated_educational"),
                "note": node.get("summary") or node.get("label"),
            })
        else:
            missing_links.append(slabel)
            stages.append({
                "stage_type": stype,
                "stage_label": slabel,
                "status": "missing",
                "node": None,
                "evidence_type": "missing_link",
                "note": f"Not linked within 3 hops of '{anchor['label']}' in current graph.",
            })

    return {
        "schema_version": "1.0",
        "module": "knowledge.story",
        "sutra_version": SUTRA_VERSION,
        "evidence_type": "curated_educational",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "query": entity_query,
        "found": True,
        "anchor_node": anchor,
        "linked_stage_count": len(THREAD_ORDER) - len(missing_links),
        "total_stages": len(THREAD_ORDER),
        "stages": stages,
        "missing_links": missing_links,
        "disclaimer": (
            "Deterministic Biological Story assembled exclusively from SŪTRA graph nodes and "
            "session evidence. Missing links are stated honestly rather than guessed or hallucinated."
        ),
    }
