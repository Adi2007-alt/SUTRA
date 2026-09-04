"""SUTRA API layer.

This module contains ONLY thin request-handling logic. All actual
biological computation is delegated to the existing, unchanged SUTRA
engine (core/, dna/, protein/, comparison/, visualization/, reporting/).
No biological algorithm is implemented here.
"""

import tempfile
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from file_io.fasta import read_fasta, FastaParseError
from file_io.validation import validate_sequences
from core.batch import analyze_batch

app = FastAPI(title="SUTRA API", version="0.1.0")

# Allow requests from a local frontend dev server during development.
# This will be tightened once the frontend's actual origin is fixed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health_check() -> dict:
    """Simple endpoint to confirm the API is running."""
    return {"status": "ok", "service": "SUTRA API"}


@app.post("/api/v1/analyze")
async def analyze_fasta(file: UploadFile = File(...)) -> dict:
    """Accept a FASTA file upload and return full analysis results.

    This delegates entirely to the existing engine: file_io.fasta.read_fasta,
    file_io.validation.validate_sequences, and core.batch.analyze_batch.
    No analysis logic is duplicated here.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    contents = await file.read()

    # read_fasta expects a file path, so write the upload to a temp file
    # rather than changing the engine's interface to accept raw bytes.
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        try:
            sequences = read_fasta(tmp_path)
        except FastaParseError as exc:
            raise HTTPException(status_code=400, detail=f"FASTA parse error: {exc}")

        validation = validate_sequences(sequences)
        if validation.has_errors():
            raise HTTPException(
                status_code=400,
                detail=f"Validation failed: {validation.summary()}",
            )

        batch = analyze_batch(sequences)

        return {
            "sequence_count": len(sequences),
            "validation_warnings": validation.warnings,
            "results": batch.summary_table(),
        }
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/api/v1/analyze/detail")
async def analyze_fasta_detail(file: UploadFile = File(...), sequence_id: str = Form(default=None)) -> dict:
    """Return full per-sequence detail: ORFs, translation, codon usage,
    composition, and reverse complement -- for one sequence in the file.

    If sequence_id is not provided, returns detail for the first sequence.
    Delegates entirely to the existing engine; no analysis logic is
    duplicated here.
    """
    from dna.composition import gc_content, at_content, nucleotide_counts
    from dna.statistics import basic_stats, melting_temp_estimate
    from dna.reverse_complement import reverse_complement
    from dna.orf import six_frame_orfs, rank_orfs_by_length
    from protein.translator import translate
    from protein.codon_usage import codon_usage_table

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided.")

    contents = await file.read()

    with tempfile.NamedTemporaryFile(mode="wb", suffix=".fasta", delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        try:
            sequences = read_fasta(tmp_path)
        except FastaParseError as exc:
            raise HTTPException(status_code=400, detail=f"FASTA parse error: {exc}")

        if sequence_id:
            matching = [s for s in sequences if s.id == sequence_id]
            if not matching:
                raise HTTPException(status_code=404, detail=f"Sequence '{sequence_id}' not found in file.")
            seq = matching[0]
        else:
            seq = sequences[0]

        stats = basic_stats(seq)
        orfs = six_frame_orfs(seq.seq, min_length=1)
        ranked_orfs = rank_orfs_by_length(orfs)

        orf_list = [
            {
                "frame": orf.frame,
                "strand": orf.strand,
                "start": orf.start,
                "end": orf.end,
                "length": orf.length,
                "nt_sequence": orf.nt_sequence,
                "translation": translate(orf.nt_sequence),
            }
            for orf in ranked_orfs[:20]  # cap to top 20 to keep response manageable
        ]

        codon_usage = []
        if orfs:
            longest = ranked_orfs[0]
            codon_usage = codon_usage_table(longest.nt_sequence)

        return {
            "sequence_id": seq.id,
            "description": seq.description,
            "length": seq.length,
            "gc_percent": gc_content(seq),
            "at_percent": at_content(seq),
            "base_counts": stats["base_counts"],
            "ambiguous_base_count": stats["ambiguous_base_count"],
            "melting_temp_estimate": melting_temp_estimate(seq),
            "reverse_complement": reverse_complement(seq.seq),
            "orf_count": len(orfs),
            "orfs": orf_list,
            "codon_usage": codon_usage,
        }
    finally:
        tmp_path.unlink(missing_ok=True)
