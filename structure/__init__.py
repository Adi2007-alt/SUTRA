"""Pure-Python macromolecular structure parsing and sequence mapping.

Zero FastAPI or UI dependencies. Supports PDB and mmCIF formats with
explicit provenance distinguishing parsed file records from
geometry-inferred annotations.
"""

from structure.parser import (
    ChainInfo,
    DisulfideBond,
    LigandInfo,
    ResidueInfo,
    StructureInfo,
    StructureParseError,
    parse_structure,
    parse_structure_file,
)
from structure.mapping import map_sequence_to_chain

__all__ = [
    "ChainInfo",
    "DisulfideBond",
    "LigandInfo",
    "ResidueInfo",
    "StructureInfo",
    "StructureParseError",
    "parse_structure",
    "parse_structure_file",
    "map_sequence_to_chain",
]
