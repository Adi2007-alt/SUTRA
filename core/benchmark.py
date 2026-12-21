"""Bounded scientific runtime and peak Python memory benchmark engine.

Pure Python, zero web-framework imports.
Uses ``time.perf_counter`` and ``tracemalloc`` on deterministic synthetic DNA
sequences and reports real measured metrics plus honest hardware/Python caveats.
"""

from __future__ import annotations

import platform
import time
import tracemalloc
from typing import Any

from core.sequence import Sequence
from dna.composition import gc_content
from dna.orf import six_frame_orfs
from dna.restriction import digest_dna

PRESETS: dict[str, dict[str, list[int]]] = {
    "small": {"lengths": [500, 2000], "batches": [1, 10]},
    "standard": {"lengths": [500, 5000, 25000], "batches": [1, 10, 50]},
    "large": {"lengths": [500, 5000, 50000], "batches": [1, 10, 50]},
}

_MOTIF = "ATGGCCCTGTGGATGCGCCTCCTGCCCCTGCTGGCGCTGCTGGCCCTCTGGGAATTCGGATCCTAG"


def _synthetic_dna(length: int) -> str:
    reps = (length // len(_MOTIF)) + 1
    return (_MOTIF * reps)[:length]


def run_benchmark(
    *,
    preset: str = "small",
    lengths: list[int] | None = None,
    batch_sizes: list[int] | None = None,
) -> dict[str, Any]:
    """Measure real wall-clock time and peak Python allocations across sequence workloads."""
    p_key = (preset or "small").strip().lower()
    cfg = PRESETS.get(p_key, PRESETS["small"])

    raw_lengths = lengths if isinstance(lengths, list) and lengths else cfg["lengths"]
    raw_batches = batch_sizes if isinstance(batch_sizes, list) and batch_sizes else cfg["batches"]

    # Bounded caps keep API/CLI runs safe and responsive
    safe_lengths = [max(100, min(50_000, int(x))) for x in raw_lengths[:4]]
    safe_batches = [max(1, min(50, int(x))) for x in raw_batches[:4]]

    results: list[dict[str, Any]] = []
    tracemalloc.start()
    try:
        for L in safe_lengths:
            raw_seq = _synthetic_dna(L)
            seq_obj = Sequence(id=f"BENCH_{L}", description="synthetic benchmark", seq=raw_seq)
            for b in safe_batches:
                tracemalloc.reset_peak()
                t0 = time.perf_counter()
                last_gc = 0.0
                last_orfs = 0
                last_cuts = 0
                for _ in range(b):
                    last_gc = gc_content(seq_obj)
                    if L <= 25_000 or b <= 10:
                        last_orfs = len(six_frame_orfs(raw_seq, min_length=60))
                    last_cuts = digest_dna(raw_seq, enzymes=["EcoRI", "BamHI"])["total_cuts"]
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                _, peak_bytes = tracemalloc.get_traced_memory()
                results.append({
                    "length_bp": L,
                    "batch_size": b,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "peak_memory_kb": round(peak_bytes / 1024.0, 2),
                    "sample_gc_percent": round(last_gc, 2),
                    "sample_orf_count": last_orfs,
                    "sample_restriction_cuts": last_cuts,
                })
    finally:
        tracemalloc.stop()

    return {
        "provenance_tag": "computed",
        "preset": p_key,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "cpu_note": "Single-threaded pure-Python benchmark on current host hardware.",
        "results": results,
        "caveat": (
            "Measured using time.perf_counter and tracemalloc on synthetic DNA. "
            "Results vary across CPU, OS, Python version, and background load; tracemalloc "
            "tracks Python heap allocations, not total C/OS RSS."
        ),
    }
