"""SUTRA API layer.

This module contains ONLY thin request-handling logic. All actual
biological computation is delegated to the existing, unchanged SUTRA
engine (core/, dna/, protein/, comparison/, visualization/, reporting/).
No biological algorithm is implemented here.
"""

import tempfile
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException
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


@app.get("/health")
def health_check() -> dict:
    """Simple endpoint to confirm the API is running."""
    return {"status": "ok", "service": "SUTRA API"}


@app.post("/analyze")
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
