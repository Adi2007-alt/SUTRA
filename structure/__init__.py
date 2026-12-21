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
from structure.small_molecule import (
    SmallMoleculeParseError,
    detect_structure_format,
    parse_small_molecule,
)
from structure.editor import (
    LOCAL_EDIT_NOTICE,
    StructureEditError,
    apply_structure_edits,
    calculate_angle,
    calculate_distance,
)
from structure.bio_explain import (
    DEFAULT_DISCLAIMER,
    explain_structure_part,
)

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
    "SmallMoleculeParseError",
    "detect_structure_format",
    "parse_small_molecule",
    "LOCAL_EDIT_NOTICE",
    "StructureEditError",
    "apply_structure_edits",
    "calculate_angle",
    "calculate_distance",
    "DEFAULT_DISCLAIMER",
    "explain_structure_part",
]
