"""Built-in biological database providers registered into ``default_registry``."""

from databases.providers.alphafold import ALPHAFOLD_SPEC
from databases.providers.chebi import CHEBI_SPEC
from databases.providers.ena import ENA_SPEC
from databases.providers.ensembl import ENSEMBL_SPEC
from databases.providers.europepmc import EUROPEPMC_SPEC
from databases.providers.interpro import INTERPRO_SPEC
from databases.providers.ncbi import NCBI_SPEC
from databases.providers.pubchem import PUBCHEM_SPEC
from databases.providers.rcsb import RCSB_SPEC
from databases.providers.reactome import REACTOME_SPEC
from databases.providers.rhea import RHEA_SPEC
from databases.providers.uniprot import UNIPROT_SPEC
from databases.registry import default_registry

ALL_PROVIDER_SPECS = (
    NCBI_SPEC,
    UNIPROT_SPEC,
    RCSB_SPEC,
    ENA_SPEC,
    ALPHAFOLD_SPEC,
    ENSEMBL_SPEC,
    REACTOME_SPEC,
    RHEA_SPEC,
    CHEBI_SPEC,
    PUBCHEM_SPEC,
    INTERPRO_SPEC,
    EUROPEPMC_SPEC,
)

for _spec in ALL_PROVIDER_SPECS:
    default_registry.register(_spec)

__all__ = ["ALL_PROVIDER_SPECS"]
