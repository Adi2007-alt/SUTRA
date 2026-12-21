"""Pure-Python Cell & Organism educational reference package.

Zero FastAPI/Starlette/Uvicorn imports. All entries are explicitly tagged
``evidence_type: "curated_educational"``.
"""

from biology.cells import CELL_TYPES, EVIDENCE_TYPE, get_cell_type, list_cell_types
from biology.organisms import MODEL_ORGANISMS, get_organism, list_organisms

__all__ = [
    "CELL_TYPES",
    "EVIDENCE_TYPE",
    "MODEL_ORGANISMS",
    "get_cell_type",
    "get_organism",
    "list_cell_types",
    "list_organisms",
]
