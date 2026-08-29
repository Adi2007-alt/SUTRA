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

```
sutra/
    main.py                  (CLI entry point)
    core/
        sequence.py          (Sequence data model)
        batch.py             (Batch processing orchestration)
        version.py           (Version/environment metadata)
    file_io/
        fasta.py             (FASTA parsing)
        validation.py        (Content validation)
    dna/
        composition.py       (GC%/AT%/nucleotide counts)
        statistics.py        (Basic stats, Tm estimate)
        reverse_complement.py (IUPAC-aware reverse complement)
        orf.py               (Six-frame ORF detection)
    protein/
        translator.py        (DNA -> protein translation)
        codon_usage.py       (Codon frequency analysis)
    comparison/
        sequence_compare.py  (Basic two-sequence comparison)
    visualization/
        plots.py             (GC/composition/ORF/codon plots)
    reporting/
        report.py            (Report assembly)
    tests/                   (Full test suite, pytest)
    sample_data/             (Reference FASTA/GenBank files used in tests)
    docs/
        VISION.md            (Long-term project vision, not Phase 1 scope)
```

## Testing

```bash
python -m pytest tests/ -v
```

All 109 tests are run against both synthetic edge cases and real,
independently-verified biological reference data (human insulin,
NCBI RefSeq NM_000207.3, and mouse insulin, NM_008387.5), including
cross-checks against NCBI's own published annotations and protein
translations.

## Documented assumptions

- GC%/AT% exclude ambiguous IUPAC bases from the denominator.
- Melting temperature uses the Wallace rule (short-sequence estimate only).
- ORF detection uses an ATG-only start-codon policy.
- Only the standard genetic code (NCBI translation table 1) is supported.
- Trailing 1-2 leftover bases that don't form a complete codon are excluded
  from ORF scanning, translation, and codon usage.
- Frame labeling: +1/+2/+3 forward, -1/-2/-3 reverse; coordinates are
  1-based, relative to the original input sequence.
- Sequence comparison is a basic position-by-position match, not a true
  alignment (no insertion/deletion handling).

## Current limitations

This is a focused DNA/ORF/translation toolkit, not a full bioinformatics
platform. It does **not** currently support:

- Multiple/alternative genetic codes (only the standard code)
- True sequence alignment (only basic percent identity)
- Protein structure prediction or 3D visualization
- RNA-specific analysis (splicing, secondary structure, etc.)
- Mutation analysis or consequence prediction
- Database integration (NCBI/UniProt/PDB/etc. lookups)
- A graphical interface (command-line only)

These are intentionally out of scope for this phase. See `docs/VISION.md`
for the longer-term direction.

## License

TBD.
