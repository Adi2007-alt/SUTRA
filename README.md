# SUTRA — DNA Sequence Analysis Toolkit (Phase 1)

A command-line Python toolkit for analyzing DNA sequences: FASTA parsing,
composition and GC content, six-frame ORF detection, DNA-to-protein
translation, codon usage analysis, basic sequence comparison, batch
processing, visualization, and report generation.

This is Phase 1 of a longer-term project (see `docs/VISION.md` for the
full long-term roadmap). Phase 1 is a complete, working, independently
tested tool on its own — it does not depend on anything from later phases.

## Features

- **FASTA parsing** — handles multi-line sequences, multiple sequences
  per file, lowercase-masked regions, and IUPAC ambiguous bases
  (N, R, Y, S, W, K, M, B, D, H, V).
- **Validation** — reports duplicate IDs, invalid characters, empty
  sequences, and other issues clearly, distinguishing errors from warnings.
- **Composition & statistics** — nucleotide counts, GC%/AT%/GC-AT ratio,
  a Wallace-rule melting temperature estimate, reverse complement
  (IUPAC-aware).
- **ORF detection** — full six-frame scan (+1/+2/+3/-1/-2/-3), with
  correct biological coordinate conventions, ranking, and longest-ORF
  identification.
- **Translation** — DNA to protein using the standard genetic code,
  implemented directly (not via a third-party codon table).
- **Codon usage** — frequency analysis per codon, with amino acid mapping.
- **Sequence comparison** — basic position-by-position percent identity
  between two sequences.
- **Batch processing** — analyze every sequence in a multi-FASTA file in
  one run, with a combined summary table.
- **Visualization** — GC content, nucleotide composition, ORF length
  distribution, and codon usage plots (matplotlib).
- **Reports** — a complete text report per sequence, including every
  assumption and parameter used, explicitly source-tagged.

## Installation

```bash
git clone <your-repo-url>
cd sutra
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Requires Python 3.9+ (developed and tested on Python 3.14).

## Usage

Single sequence:

```bash
python main.py --input sample_data/insulin_NM_000207.fasta --output report.txt
```

Batch mode (multiple sequences in one FASTA file):

```bash
python main.py --input sample_data/batch_insulin_human_mouse.fasta --output report.txt
```

This produces one report file per sequence and prints a summary table
to the console.

Optional flag:

```bash
--min-orf-length N   # minimum ORF length in nt, including stop codon (default: 1)
```

## Project structure
cat > CHANGELOG.md << 'EOF'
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
