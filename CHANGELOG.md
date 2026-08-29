# Changelog

All notable changes to this project are documented here.

## v0.1.0 — Phase 1 Complete

Initial working release of the DNA Sequence Analysis Toolkit.

### Added
- `Sequence` data model with IUPAC-aware validation helpers
- FASTA parser supporting multi-line and multi-sequence files
- Content validation (duplicate IDs, invalid characters, empty
  sequences, ambiguous-base warnings)
- Nucleotide composition, GC%/AT%/ratio calculations
- Basic sequence statistics and Wallace-rule Tm estimate
- IUPAC-aware reverse complement
- Six-frame ORF detection with explicit start-codon and
  partial-codon policies, ranking, and longest-ORF lookup
- DNA-to-protein translation using a self-implemented standard
  codon table
- Codon usage frequency analysis
- Basic two-sequence comparison (percent identity)
- Batch processing across multiple sequences in one file
- Visualization: GC content, nucleotide composition, ORF length
  distribution, and codon usage plots
- Text report generator with documented assumptions, limitations,
  source tags, and version metadata
- CLI (`main.py`) with single and batch mode, proper error handling
  and exit codes
- Full test suite (109 tests) verified against real reference data:
  human insulin (NCBI NM_000207.3) and mouse insulin (NM_008387.5),
  cross-checked against NCBI's own annotated CDS coordinates and
  published protein translations

### Known limitations (see README for full list)
- Standard genetic code only
- Basic (non-alignment) sequence comparison only
- No RNA, protein-structure, mutation, or database-integration features
