"""Pure-Python DNA damage & repair educational simulation package.

Zero web-framework dependencies (no fastapi/starlette/uvicorn imports).
All outputs are explicitly labeled ``evidence_type: "educational_simulation"``
and model sequence-level biological concepts only — NOT real chemical reaction
kinetics, molecular dynamics, or clinical pathogenicity predictions.
"""

from damage.models import (
    DAMAGE_CATALOG,
    DAMAGE_DISCLAIMER,
    EVIDENCE_TYPE,
    list_damage_catalog,
    simulate_dna_damage,
)
from damage.repair import (
    REPAIR_CATALOG,
    list_repair_catalog,
    simulate_dna_repair,
)
from damage.pipeline import run_damage_repair_pipeline

__all__ = [
    "DAMAGE_CATALOG",
    "DAMAGE_DISCLAIMER",
    "EVIDENCE_TYPE",
    "REPAIR_CATALOG",
    "list_damage_catalog",
    "list_repair_catalog",
    "run_damage_repair_pipeline",
    "simulate_dna_damage",
    "simulate_dna_repair",
]
