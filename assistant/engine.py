"""Deterministic retrieval-grounded biology assistant for SŪTRA.

Pure Python, zero web-framework imports, zero network calls, zero LLM required.
Retrieves strictly from SŪTRA's curated modules (knowledge graph, pathways,
organisms, cells, damage/repair catalog, codon table, restriction enzymes) and
caller-supplied session context. Explicitly refuses ungrounded questions with
``Not found in current SŪTRA data/session``.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from assistant.provider import OptionalLLMProvider
from biology.cells import get_cell_type, list_cell_types
from biology.organisms import list_organisms
from core.sequence import Sequence
from damage.models import list_damage_catalog
from dna.composition import gc_content
from dna.restriction import RESTRICTION_ENZYMES
from knowledge.graph import build_default_knowledge_graph
from knowledge.pathways import list_pathways
from knowledge.story import generate_biological_story
from rna.translation import translate_rna_codon

_CODON_RE = re.compile(r"\b([ACGTU]{3})\b", re.IGNORECASE)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def ask_sutra(
    question: str,
    *,
    session_context: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Answer a natural-language biology question strictly from grounded SŪTRA data."""
    q_raw = (question or "").strip()
    if not q_raw:
        raise ValueError("Question must not be empty.")
    q = _norm(q_raw)
    ctx = session_context if isinstance(session_context, dict) else {}
    provider = OptionalLLMProvider()

    facts: list[dict[str, Any]] = []
    suggested_tabs: list[str] = []

    # 1. Active session sequence questions (GC%, length, stats)
    active_seq = str(ctx.get("active_sequence") or ctx.get("sequence") or "").strip().upper()
    if active_seq and any(w in q for w in ("gc", "length", "base", "active sequence", "my sequence", "how long")):
        clean = "".join(ch for ch in active_seq if ch.isalpha())
        if clean:
            seq_obj = Sequence(id=str(ctx.get("sequence_id") or "ACTIVE_SEQ"), description="active session sequence", seq=clean.replace("U", "T"))
            gc = gc_content(seq_obj)
            facts.append({
                "statement": f"Active sequence '{seq_obj.id}' is {len(seq_obj.seq)} nt with GC content {gc:.2f}%.",
                "source": "session_context + dna.composition.gc_content",
                "provenance_tag": "computed",
            })
            suggested_tabs.append("analysis")

    # 2. Codon questions (e.g. "codon ATG", "what does AUG encode")
    if any(w in q for w in ("codon", "encode", "translate", "mutation changes")):
        for m in _CODON_RE.finditer(q_raw.upper()):
            raw_c = m.group(1)
            rna_c = raw_c.replace("T", "U")
            if set(rna_c) <= {"A", "C", "G", "U"}:
                aa = translate_rna_codon(rna_c, genetic_code=1)
                facts.append({
                    "statement": f"RNA codon {rna_c} (DNA {rna_c.replace('U', 'T')}) encodes '{aa}' under NCBI Standard Genetic Code (Table 1).",
                    "source": "rna.translation.translate_rna_codon (Table 1)",
                    "provenance_tag": "computed",
                })
                suggested_tabs.append("codons")

    # 3. DNA damage & repair pathway questions
    if any(w in q for w in ("repair", "damage", "uv", "dimer", "ber", "ner", "mmr", "dsb", "8-oxo", "deamin", "break", "mismatch")):
        for item in list_damage_catalog():
            text_blob = f"{item.get('id', '')} {item.get('label', '')} {item.get('description', '')} {item.get('repair_pathway', '')}".lower()
            if any(tok in text_blob for tok in q.split() if len(tok) >= 3) or ("repair" in q and "uv" in q and "uv" in text_blob):
                facts.append({
                    "statement": (
                        f"{item.get('label', item.get('id'))}: mapped to {item.get('repair_pathway', 'N/A')} pathway — "
                        f"{item.get('description', '')}"
                    ),
                    "source": f"damage.models.catalog:{item.get('id')}",
                    "provenance_tag": item.get("evidence_type", "educational_simulation"),
                })
                if "damage" not in suggested_tabs:
                    suggested_tabs.append("damage")
                if len(facts) >= 6:
                    break

    # 4. Trace / Biological Story queries (e.g. "trace insulin from organism to pathway")
    if "trace" in q or "story" in q or ("insulin" in q and any(w in q for w in ("organism", "pathway", "cell", "gene"))):
        focus = "insulin" if "insulin" in q else ("dna" if "dna" in q else "insulin")
        try:
            story = generate_biological_story(entity_query=focus, session_context=ctx)
            summary = story.get("summary") or story.get("title") or ""
            steps = story.get("steps") or story.get("narrative") or []
            if isinstance(steps, list) and steps:
                first_txt = str(steps[0].get("summary") or steps[0].get("detail") or steps[0]) if isinstance(steps[0], dict) else str(steps[0])
                facts.append({
                    "statement": f"Biological Story ({focus}): {summary} Start step: {first_txt[:220]}",
                    "source": f"knowledge.story:{focus}",
                    "provenance_tag": story.get("evidence_type", "curated_educational"),
                })
                suggested_tabs.append("pathways")
        except Exception:
            pass

    # 5. Pathways & reactions
    if any(w in q for w in ("pathway", "reaction", "glycolysis", "insulin", "central dogma", "signaling", "enzyme")):
        for pw in list_pathways():
            blob = f"{pw.get('id','')} {pw.get('name','')} {pw.get('summary','')}".lower()
            if any(tok in blob for tok in q.split() if len(tok) >= 4):
                facts.append({
                    "statement": f"Pathway '{pw.get('name')}': {pw.get('summary', '')} ({pw.get('reaction_count', len(pw.get('reactions', [])))} reactions).",
                    "source": f"knowledge.pathways:{pw.get('id')}",
                    "provenance_tag": "curated_educational",
                })
                if "pathways" not in suggested_tabs:
                    suggested_tabs.append("pathways")

    # 6. Restriction enzymes
    for enz_name, info in RESTRICTION_ENZYMES.items():
        if enz_name.lower() in q:
            facts.append({
                "statement": f"Restriction enzyme {enz_name} recognizes {info['site']} (cut offset {info['cut_top']}/{info['cut_bot']}, {info['overhang']}). Caveat: {info['methylation']}",
                "source": f"dna.restriction:{enz_name}",
                "provenance_tag": "computed",
            })
            if "analysis" not in suggested_tabs:
                suggested_tabs.append("analysis")

    # 7. Organisms & cells
    if any(w in q for w in ("organism", "human", "mouse", "coli", "yeast", "arabidopsis", "sapiens", "musculus", "compare")):
        for org in list_organisms():
            blob = f"{org.get('id','')} {org.get('common_name','')} {org.get('scientific_name','')}".lower()
            if any(tok in blob for tok in q.split() if len(tok) >= 4) or "compare" in q and any(k in blob for k in ("human", "mouse")):
                facts.append({
                    "statement": f"{org.get('common_name')} ({org.get('scientific_name')}): {org.get('cell_type', '')} cell, genetic code table {org.get('genetic_code_table', 1)}.",
                    "source": f"biology.organisms:{org.get('id')}",
                    "provenance_tag": "curated_educational",
                })
                if "biology" not in suggested_tabs:
                    suggested_tabs.append("biology")

    if any(w in q for w in ("organelle", "nucleus", "mitochondri", "ribosome", "chloroplast", "cell")):
        for ct in list_cell_types():
            try:
                cell = get_cell_type(ct["id"])
                for org_el in cell.get("organelles", []):
                    oname = str(org_el.get("name", "")).lower()
                    if oname and any(tok in oname for tok in q.split() if len(tok) >= 4):
                        facts.append({
                            "statement": f"{org_el['name']} ({cell.get('label', ct['id'])}): {org_el.get('role', org_el.get('summary', ''))}",
                            "source": f"biology.cells:{ct['id']}:{org_el.get('id', oname)}",
                            "provenance_tag": "curated_educational",
                        })
                        if "biology" not in suggested_tabs:
                            suggested_tabs.append("biology")
                        if len(facts) >= 8:
                            break
            except Exception:
                continue

    # 8. Knowledge graph fallback keyword search
    if len(facts) < 3:
        kg = build_default_knowledge_graph(session_context=ctx)
        keywords = [t for t in re.findall(r"[a-z0-9_-]+", q) if len(t) >= 4 and t not in ("what", "which", "does", "with", "from", "that", "this", "about", "explain", "compare", "happens")]
        for kw in keywords[:3]:
            hits = kg.search(kw) if hasattr(kg, "search") else []
            for n in hits[:2]:
                label = n.get("label", n.get("id", "")) if isinstance(n, dict) else str(n)
                ntype = n.get("node_type", n.get("type", "node")) if isinstance(n, dict) else "node"
                facts.append({
                    "statement": f"Knowledge Graph node [{ntype}] {label}.",
                    "source": f"knowledge.graph:{label}",
                    "provenance_tag": "curated_educational",
                })
                if "pathways" not in suggested_tabs:
                    suggested_tabs.append("pathways")

    # Deduplicate facts by statement
    seen: set[str] = set()
    uniq_facts: list[dict[str, Any]] = []
    for f in facts:
        if f["statement"] not in seen:
            seen.add(f["statement"])
            uniq_facts.append(f)

    if not uniq_facts:
        return {
            "question": q_raw,
            "grounded": False,
            "mode": "local_grounded_retrieval",
            "provider_status": provider.status().to_dict(),
            "answer": "Not found in current SŪTRA data/session. Try asking about an active sequence GC%, a DNA/RNA codon (e.g., ATG), a DNA damage/repair pathway (UV, BER, NER, MMR, DSB), a restriction enzyme (EcoRI), an organism/organelle, or a curated pathway (insulin, glycolysis, central dogma).",
            "facts": [],
            "suggested_tabs": ["pathways", "biology", "damage"],
            "honesty_note": "Deterministic local retrieval — SŪTRA refuses to invent biology not present in its loaded modules or session.",
        }

    answer_lines = [f"- {f['statement']} [{f['source']} | {f['provenance_tag']}]" for f in uniq_facts[:8]]
    return {
        "question": q_raw,
        "grounded": True,
        "mode": "local_grounded_retrieval",
        "provider_status": provider.status().to_dict(),
        "answer": "\n".join(answer_lines),
        "facts": uniq_facts[:8],
        "suggested_tabs": list(dict.fromkeys(suggested_tabs)),
        "honesty_note": (
            "100% deterministic local retrieval grounded in SŪTRA modules/session. "
            "No external LLM or network call was made."
        ),
    }
