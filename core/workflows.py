"""Declarative JSON workflow builder & runner with preset templates.

Pure Python, zero web-framework imports.
Chains real SŪTRA pure-Python engines with step-by-step provenance logging.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from comparison.msa import compute_star_msa
from core.sequence import Sequence
from core.version import SUTRA_VERSION
from damage import run_damage_repair_pipeline
from databases.cache import resolve_default_cache_path
from dna.composition import gc_content, nucleotide_counts
from file_io.fasta import read_fasta
from knowledge import generate_biological_story
from protein.properties import analyze_protein_properties
from rna.transcription import transcribe_dna_to_rna
from rna.translation import translate_rna

_REPO_ROOT = Path(__file__).resolve().parent.parent

VALID_STEPS = frozenset({
    "fasta_load",
    "dna_stats",
    "damage_sim",
    "repair_sim",
    "rna_translate",
    "protein_analyze",
    "knowledge_story",
    "msa_compare",
})

WORKFLOW_TEMPLATES: dict[str, dict] = {
    "insulin_full_thread": {
        "id": "insulin_full_thread",
        "name": "Insulin Full Thread",
        "description": "Load human INS sample -> DNA stats -> Transcription/Translation -> Protein properties -> Grounded Biological Story.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "dna_stats", "params": {}},
            {"step": "rna_translate", "params": {"genetic_code": 1}},
            {"step": "protein_analyze", "params": {}},
            {"step": "knowledge_story", "params": {"query": "insulin"}},
        ],
    },
    "mutation_damage_audit": {
        "id": "mutation_damage_audit",
        "name": "Mutation & Damage Audit",
        "description": "Load human INS CDS -> Simulate oxidation damage -> Conceptual BER repair -> Protein property check.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "damage_sim", "params": {"damage_type": "oxidation", "intensity": "medium", "seed": 42}},
            {"step": "repair_sim", "params": {"pathway": "BER", "seed": 42}},
            {"step": "rna_translate", "params": {"genetic_code": 1}},
            {"step": "protein_analyze", "params": {}},
        ],
    },
    "human_mouse_comparative": {
        "id": "human_mouse_comparative",
        "name": "Human vs Mouse Comparative Report",
        "description": "Load bundled human INS and mouse Ins2 FASTAs -> DNA stats -> Lightweight star MSA conservation.",
        "steps": [
            {"step": "fasta_load", "params": {"sample": "insulin_NM_000207.fasta"}},
            {"step": "dna_stats", "params": {}},
            {"step": "msa_compare", "params": {"compare_sample": "mouse_insulin_NM_008387.fasta"}},
        ],
    },
}


def list_workflow_templates() -> list[dict]:
    return [dict(v) for v in WORKFLOW_TEMPLATES.values()]


def _load_sample_seq(filename: str) -> tuple[str, str]:
    safe = Path(filename).name
    target = _REPO_ROOT / "sample_data" / safe
    if not target.is_file():
        raise ValueError(f"Bundled sample file not found: {safe}")
    seqs = read_fasta(target)
    if not seqs:
        raise ValueError(f"No sequences found in sample file: {safe}")
    return seqs[0].id, seqs[0].seq


def run_workflow(
    steps: list[dict],
    initial_sequence: Optional[str] = None,
    initial_id: str = "WORKFLOW_SEQ",
    workflow_name: str = "Custom Workflow",
    progress_cb: Optional[Callable[[int, int, Optional[dict]], None]] = None,
    is_cancelled_cb: Optional[Callable[[], bool]] = None,
) -> dict:
    """Validate and execute a declarative workflow step sequence."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("Workflow must define at least one step.")
    for s in steps:
        sname = str(s.get("step") or "")
        if sname not in VALID_STEPS:
            raise ValueError(f"Unknown workflow step '{sname}'. Valid steps: {', '.join(sorted(VALID_STEPS))}.")

    state: dict = {
        "sequence_id": initial_id,
        "dna_sequence": "".join((initial_sequence or "").upper().split()) or None,
        "protein_sequence": None,
        "last_damage": None,
    }
    outputs: dict = {}
    provenance_log: list[dict] = []
    total = len(steps)

    for idx, entry in enumerate(steps, start=1):
        if is_cancelled_cb and is_cancelled_cb():
            return {
                "workflow_name": workflow_name,
                "status": "cancelled",
                "completed_steps": idx - 1,
                "total_steps": total,
                "provenance_log": provenance_log,
                "outputs": outputs,
            }
        sname = str(entry["step"])
        params = entry.get("params") or {}
        step_result: dict = {}

        if sname == "fasta_load":
            if state["dna_sequence"] and not params.get("sample"):
                step_result = {"sequence_id": state["sequence_id"], "length_nt": len(state["dna_sequence"]), "source": "provided_input"}
            else:
                sample = str(params.get("sample") or "insulin_NM_000207.fasta")
                sid, seq = _load_sample_seq(sample)
                state["sequence_id"] = sid
                state["dna_sequence"] = seq
                step_result = {"sequence_id": sid, "length_nt": len(seq), "source": f"sample_data/{Path(sample).name}"}

        elif sname == "dna_stats":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("dna_stats requires a DNA sequence (run fasta_load or pass initial_sequence).")
            seq_obj = Sequence(id=state["sequence_id"], description="", seq=seq)
            step_result = {
                "sequence_id": state["sequence_id"],
                "length_nt": len(seq),
                "gc_percent": round(gc_content(seq_obj), 2),
                "base_counts": nucleotide_counts(seq_obj),
                "sha256": hashlib.sha256(seq.encode("utf-8")).hexdigest(),
            }

        elif sname == "damage_sim":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("damage_sim requires a DNA sequence.")
            dmg_type = str(params.get("damage_type") or "oxidation")
            intensity = str(params.get("intensity") or "medium")
            seed = int(params.get("seed", 42))
            res = run_damage_repair_pipeline(seq, damage_type=dmg_type, intensity=intensity, seed=seed, sequence_id=state["sequence_id"])
            state["last_damage"] = res
            step_result = {
                "damage_type": dmg_type,
                "lesion_count": res["damage"]["lesion_count"],
                "unrepaired_consequence": res["unrepaired_consequence"]["consequence_class"],
                "evidence_type": res["evidence_type"],
            }

        elif sname == "repair_sim":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("repair_sim requires a DNA sequence.")
            pw = str(params.get("pathway") or "BER")
            seed = int(params.get("seed", 42))
            if state["last_damage"]:
                d = state["last_damage"]["damage"]
                res = run_damage_repair_pipeline(
                    d["original_sequence"],
                    damage_type=d["parameters"]["damage_type"],
                    intensity=d["parameters"]["intensity"],
                    seed=seed,
                    repair_pathway=pw,
                    sequence_id=state["sequence_id"],
                )
            else:
                res = run_damage_repair_pipeline(seq, damage_type="oxidation", seed=seed, repair_pathway=pw, sequence_id=state["sequence_id"])
            state["last_damage"] = res
            step_result = {
                "pathway": res["repair"]["pathway"],
                "fidelity_status": res["repair"]["fidelity_status"],
                "final_consequence": res["final_consequence"]["consequence_class"],
            }

        elif sname == "rna_translate":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("rna_translate requires a DNA sequence.")
            gc_id = int(params.get("genetic_code", 1))
            mrna = transcribe_dna_to_rna(seq, strand="coding")
            start = mrna.find("AUG")
            orf = mrna[start:] if start >= 0 else mrna
            tr = translate_rna(orf, genetic_code=gc_id, stop_at_first_stop=True, include_stop=False)
            state["protein_sequence"] = tr["protein_sequence"]
            step_result = {
                "mrna_length_nt": len(mrna),
                "protein_length_aa": tr["amino_acid_length"],
                "protein_preview": tr["protein_sequence"][:60],
                "genetic_code": gc_id,
            }

        elif sname == "protein_analyze":
            aa = state["protein_sequence"]
            if not aa:
                raise ValueError("protein_analyze requires a translated protein (run rna_translate first).")
            props = analyze_protein_properties(aa, sequence_id=state["sequence_id"], source="workflow")
            step_result = {
                "length": props["length"],
                "molecular_weight_da": props["molecular_weight"]["average_da"],
                "isoelectric_point": props["isoelectric_point"],
                "gravy": props["gravy"],
            }

        elif sname == "knowledge_story":
            query = str(params.get("query") or state["sequence_id"])
            story = generate_biological_story(query)
            step_result = {
                "query": query,
                "found": story["found"],
                "linked_stage_count": story.get("linked_stage_count", 0),
                "missing_links": story.get("missing_links", []),
            }

        elif sname == "msa_compare":
            seq = state["dna_sequence"]
            if not seq:
                raise ValueError("msa_compare requires a primary DNA sequence.")
            other_file = str(params.get("compare_sample") or "mouse_insulin_NM_008387.fasta")
            oid, oseq = _load_sample_seq(other_file)
            msa = compute_star_msa([
                {"id": state["sequence_id"], "sequence": seq},
                {"id": oid, "sequence": oseq},
            ])
            step_result = {
                "sequence_count": msa["sequence_count"],
                "alignment_length": msa["alignment_length"],
                "mean_conservation": msa["mean_conservation"],
                "conserved_region_count": len(msa["conserved_regions"]),
                "method": msa["method"],
            }

        outputs[sname] = step_result
        provenance_log.append({
            "step_index": idx,
            "step": sname,
            "params": params,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "status": "completed",
        })
        if progress_cb:
            progress_cb(idx, total, {"last_step": sname, "completed": idx, "total": total})

    return {
        "schema_version": "1.0",
        "workflow_name": workflow_name,
        "sutra_version": SUTRA_VERSION,
        "status": "completed",
        "completed_steps": total,
        "total_steps": total,
        "provenance_log": provenance_log,
        "outputs": outputs,
    }


MAX_WORKFLOW_JSON_BYTES = 128 * 1024
MAX_WORKFLOW_STEPS = 25


def validate_workflow_steps(steps: Any) -> list[dict[str, Any]]:
    """Validate declarative workflow step definitions strictly."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("Workflow must define at least one step.")
    if len(steps) > MAX_WORKFLOW_STEPS:
        raise ValueError(f"Workflow exceeds maximum step count ({MAX_WORKFLOW_STEPS}).")
    normalized: list[dict[str, Any]] = []
    for idx, entry in enumerate(steps, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Step {idx} must be an object.")
        sname = str(entry.get("step") or "").strip()
        if sname not in VALID_STEPS:
            raise ValueError(
                f"Unknown workflow step '{sname}' at index {idx}. Valid steps: {', '.join(sorted(VALID_STEPS))}."
            )
        params = entry.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise ValueError(f"Step {idx} params must be an object.")
        normalized.append({"step": sname, "params": params})
    return normalized


class WorkflowStore:
    """Thread-safe SQLite WAL repository for persistent saved SŪTRA workflows."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        self._explicit_path = Path(db_path) if db_path else None
        self._lock = threading.Lock()
        self._initialized_paths: set[str] = set()

    def _path(self) -> Path:
        return self._explicit_path if self._explicit_path is not None else resolve_default_cache_path()

    def _connect(self) -> sqlite3.Connection:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        key = str(path.resolve())
        if key not in self._initialized_paths:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_workflows (
                    wf_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    steps_json TEXT NOT NULL,
                    initial_sequence TEXT,
                    initial_id TEXT NOT NULL DEFAULT 'WORKFLOW_SEQ',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    run_count INTEGER NOT NULL DEFAULT 0,
                    last_run_at TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_wf_updated ON saved_workflows (updated_at DESC)")
            conn.commit()
            self._initialized_paths.add(key)
        return conn

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "wf_id": row["wf_id"],
            "name": row["name"],
            "description": row["description"] or "",
            "steps": json.loads(row["steps_json"] or "[]"),
            "initial_sequence": row["initial_sequence"],
            "initial_id": row["initial_id"] or "WORKFLOW_SEQ",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "run_count": int(row["run_count"] or 0),
            "last_run_at": row["last_run_at"],
            "schema_version": "1.0",
        }

    def create_workflow(
        self,
        *,
        name: str,
        steps: list[dict[str, Any]],
        description: str = "",
        initial_sequence: Optional[str] = None,
        initial_id: str = "WORKFLOW_SEQ",
    ) -> dict[str, Any]:
        clean_name = str(name or "").strip()[:160]
        if not clean_name:
            raise ValueError("Workflow name cannot be empty.")
        clean_steps = validate_workflow_steps(steps)
        steps_json = json.dumps(clean_steps, separators=(",", ":"), ensure_ascii=False)
        if len(steps_json.encode("utf-8")) > MAX_WORKFLOW_JSON_BYTES:
            raise ValueError("Workflow definition exceeds maximum allowed size.")
        wf_id = uuid.uuid4().hex[:16]
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO saved_workflows (
                        wf_id, name, description, steps_json, initial_sequence, initial_id,
                        created_at, updated_at, run_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        wf_id,
                        clean_name,
                        str(description or "")[:2000],
                        steps_json,
                        str(initial_sequence).strip() if initial_sequence else None,
                        str(initial_id or "WORKFLOW_SEQ").strip()[:80],
                        now,
                        now,
                    ),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM saved_workflows WHERE wf_id = ?", (wf_id,)).fetchone()
                return self._row_to_dict(row)

    def list_workflows(self, limit: int = 100) -> list[dict[str, Any]]:
        eff_limit = max(1, min(500, int(limit)))
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM saved_workflows ORDER BY updated_at DESC LIMIT ?",
                    (eff_limit,),
                ).fetchall()
                return [self._row_to_dict(r) for r in rows]

    def get_workflow(self, wf_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM saved_workflows WHERE wf_id = ?", (wf_id,)).fetchone()
                return self._row_to_dict(row) if row is not None else None

    def update_workflow(
        self,
        wf_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        steps: Optional[list[dict[str, Any]]] = None,
        initial_sequence: Optional[str] = None,
        initial_id: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        existing = self.get_workflow(wf_id)
        if existing is None:
            return None
        new_name = str(name).strip()[:160] if name is not None else existing["name"]
        if not new_name:
            raise ValueError("Workflow name cannot be empty.")
        new_desc = str(description)[:2000] if description is not None else existing["description"]
        new_steps = validate_workflow_steps(steps) if steps is not None else existing["steps"]
        new_seq = (str(initial_sequence).strip() or None) if initial_sequence is not None else existing["initial_sequence"]
        new_init_id = str(initial_id).strip()[:80] if initial_id is not None else existing["initial_id"]
        steps_json = json.dumps(new_steps, separators=(",", ":"), ensure_ascii=False)
        if len(steps_json.encode("utf-8")) > MAX_WORKFLOW_JSON_BYTES:
            raise ValueError("Workflow definition exceeds maximum allowed size.")
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE saved_workflows
                    SET name = ?, description = ?, steps_json = ?, initial_sequence = ?, initial_id = ?, updated_at = ?
                    WHERE wf_id = ?
                    """,
                    (new_name, new_desc, steps_json, new_seq, new_init_id, now, wf_id),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM saved_workflows WHERE wf_id = ?", (wf_id,)).fetchone()
                return self._row_to_dict(row) if row is not None else None

    def duplicate_workflow(self, wf_id: str) -> Optional[dict[str, Any]]:
        existing = self.get_workflow(wf_id)
        if existing is None:
            return None
        return self.create_workflow(
            name=f"{existing['name']} (Copy)",
            description=existing["description"],
            steps=existing["steps"],
            initial_sequence=existing["initial_sequence"],
            initial_id=existing["initial_id"],
        )

    def delete_workflow(self, wf_id: str) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM saved_workflows WHERE wf_id = ?", (wf_id,))
                conn.commit()
                return cur.rowcount > 0

    def rerun_workflow(self, wf_id: str) -> dict[str, Any]:
        wf = self.get_workflow(wf_id)
        if wf is None:
            raise KeyError(f"Saved workflow '{wf_id}' not found.")
        res = run_workflow(
            steps=wf["steps"],
            initial_sequence=wf["initial_sequence"],
            initial_id=wf["initial_id"],
            workflow_name=wf["name"],
        )
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "UPDATE saved_workflows SET run_count = run_count + 1, last_run_at = ?, updated_at = ? WHERE wf_id = ?",
                    (now, now, wf_id),
                )
                conn.commit()
        res["wf_id"] = wf_id
        res["rerun_at"] = now
        return res

    def import_workflow_json(self, raw_json: str) -> dict[str, Any]:
        if not isinstance(raw_json, str) or not raw_json.strip():
            raise ValueError("Workflow JSON payload cannot be empty.")
        if len(raw_json.encode("utf-8")) > MAX_WORKFLOW_JSON_BYTES:
            raise ValueError(f"Workflow JSON exceeds maximum size ({MAX_WORKFLOW_JSON_BYTES // 1024} KB).")
        obj = json.loads(raw_json)
        if not isinstance(obj, dict):
            raise ValueError("Workflow JSON root must be an object.")
        return self.create_workflow(
            name=str(obj.get("name") or obj.get("workflow_name") or "Imported Workflow"),
            description=str(obj.get("description") or ""),
            steps=obj.get("steps") or [],
            initial_sequence=obj.get("initial_sequence"),
            initial_id=str(obj.get("initial_id") or "WORKFLOW_SEQ"),
        )


_DEFAULT_WORKFLOW_STORE = WorkflowStore()


def get_default_workflow_store() -> WorkflowStore:
    return _DEFAULT_WORKFLOW_STORE
