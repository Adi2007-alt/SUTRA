"""SŪTRA CLI entry point.

Supports legacy flags (``--input`` / ``--output``) and full subcommands
(``analyze``, ``validate``, ``stats``, ``translate``, ``orf``, ``compare``,
``fastq-qc``, ``restriction``, ``report``, ``benchmark``, ``serve``).
"""

import sys

from core.cli import run_cli


def main(argv: list[str] | None = None) -> int:
    return run_cli(argv)


if __name__ == "__main__":
    sys.exit(main())
