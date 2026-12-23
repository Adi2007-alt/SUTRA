# Security Policy

## Local-First Design

**SŪTRA** is built as a local-first computational biology workbench:

- Analysis runs locally against the pure-Python engine; no hidden telemetry or bundled LLM sends sequence data to third-party servers.
- External database lookups (NCBI, UniProt, RCSB PDB, PubChem, ChEBI, Rhea) occur only when explicitly requested by the user and are cached locally in SQLite WAL mode.
- The `Ask SŪTRA` assistant defaults strictly to deterministic local retrieval (`local_grounded_retrieval`); any BYO-LLM provider interface is disabled by default.
- The Docker container runs as a non-root user (`sutra`).

## Built-In Security Guards

| Surface | Guard Implemented |
| --- | --- |
| Upload size & filenames | Bounded streaming reads (`SUTRA_MAX_UPLOAD_BYTES`, default `10 MB`, HTTP `413`); directory separators, traversal dots, null bytes, and control characters stripped (`_sanitize_upload_filename`). |
| ZIP imports (`.zip`, `.sutra.zip`) | Zip-Slip path traversal blocking, symlink rejection, file-count cap (`100`), per-file cap (`10 MB`), and total uncompressed size cap (`50 MB`) in `file_io/universal_import.py`. |
| Gzip / Tar-Gzip archives (`.gz`, `.tar.gz`) | Bomb/decompression ratio caps and Tar-Slip member path validation in `file_io/structured.py`. |
| XML parsing | XXE-guarded parsing rejecting external entities and DTD expansion. |
| YAML parsing | Safe subset parser (no arbitrary object deserialization via unsafe YAML constructors). |
| CSV / spreadsheet exports | Formula-injection sanitization on exported cell values and strict `allow_nan=False` JSON serialization. |
| Regex motif search | Bounded ReDoS-safe pattern checks in `dna/motifs.py`. |
| Frontend XSS hygiene | Dynamic HTML rendered via `escHtml()`; `sw.js` never caches `/api/` responses. |
| Static privacy audit | `scripts/audit_sutra.py` scans tracked files for absolute home paths, secret token patterns, and non-example email addresses. |

## Reporting a Vulnerability

If you discover a security issue in SŪTRA:

1. **Do not** open a public issue containing exploit details, credentials, or private biological data.
2. Report privately through the repository's **GitHub Security Advisories** ("Report a vulnerability") workflow or directly to the repository maintainers via a private channel.
3. Include a minimal reproduction, affected version (`GET /api/v1/health`), and impact summary. We will acknowledge and work on a fix promptly.
