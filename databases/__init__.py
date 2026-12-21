"""Provenance-first biological database integration layer for SŪTRA.

Zero FastAPI or UI dependencies. Wraps authoritative public REST APIs
(NCBI E-utilities, UniProt REST, RCSB PDB) with strict accession validation,
timeouts, response caps, SQLite TTL caching, and mandatory provenance tags
explicitly distinguishing ``"database_retrieved"`` records from computed
or predicted data.
"""

from databases.cache import DatabaseCache, get_default_cache
from databases.clients import (
    DatabaseError,
    DatabaseLookupError,
    DatabaseNotFoundError,
    DatabaseRateLimitError,
    DatabaseTimeoutError,
    DatabaseValidationError,
    fetch_ncbi_fasta,
    fetch_rcsb_entry,
    fetch_rcsb_structure,
    fetch_uniprot_entry,
    validate_ncbi_accession,
    validate_pdb_id,
    validate_uniprot_accession,
)

__all__ = [
    "DatabaseCache",
    "get_default_cache",
    "DatabaseError",
    "DatabaseValidationError",
    "DatabaseNotFoundError",
    "DatabaseRateLimitError",
    "DatabaseTimeoutError",
    "DatabaseLookupError",
    "validate_ncbi_accession",
    "validate_uniprot_accession",
    "validate_pdb_id",
    "fetch_ncbi_fasta",
    "fetch_uniprot_entry",
    "fetch_rcsb_entry",
    "fetch_rcsb_structure",
]
