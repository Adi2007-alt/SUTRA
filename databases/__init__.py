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

from databases.registry import (
    EXCLUDED_PROVIDERS,
    DataFacet,
    ProviderRegistry,
    ProviderSpec,
    default_registry,
    fetch_from_provider,
    get_provider,
    get_provider_catalog,
    list_providers,
)
# Eagerly register all built-in providers in deterministic topological order
# so concurrent threads never trigger _ModuleLock deadlocks.
import databases.providers as _providers  # noqa: E402, F401

from databases.store import (
    DataStore,
    DatasetNotFoundError,
    DatasetTooLargeError,
    MAX_DATASET_BYTES,
    classify_uploaded_file,
    get_default_store,
)

from databases.universal_search import (
    PROVIDER_SEARCH_CAPABILITIES,
    classify_query,
    suggest_provider_for_invalid_query,
    universal_search,
    validate_universal_query,
)

__all__ = [
    "DatabaseCache",
    "get_default_cache",
    "DataStore",
    "get_default_store",
    "DatasetTooLargeError",
    "DatasetNotFoundError",
    "MAX_DATASET_BYTES",
    "classify_uploaded_file",
    "PROVIDER_SEARCH_CAPABILITIES",
    "classify_query",
    "suggest_provider_for_invalid_query",
    "universal_search",
    "validate_universal_query",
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
    "DataFacet",
    "ProviderSpec",
    "ProviderRegistry",
    "default_registry",
    "list_providers",
    "get_provider",
    "get_provider_catalog",
    "fetch_from_provider",
    "EXCLUDED_PROVIDERS",
]
