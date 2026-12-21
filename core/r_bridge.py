"""Optional external R / Bioconductor bridge for SŪTRA.

Pure Python, zero web-framework imports.
Detects ``Rscript`` honestly via ``shutil.which`` and checks optional packages.
Never claims R executed inside Python when ``Rscript`` is absent.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Any

TRACKED_R_PACKAGES = ("ggplot2", "dplyr", "readr", "Biostrings", "ShortRead", "DESeq2")

TEMPLATES: dict[str, dict[str, str]] = {
    "sequence_stats": {
        "title": "Sequence Composition & GC% Summary (R/ggplot2)",
        "code": """# SŪTRA External R Script: Sequence Stats
# Run locally: Rscript sequence_stats.R
library(readr)
library(dplyr)
library(ggplot2)

df <- read_csv("tables.csv", show_col_types = FALSE)
print(head(df, 20))

summary_tbl <- df %>%
  group_by(section) %>%
  summarise(n = n(), .groups = "drop")

p <- ggplot(summary_tbl, aes(x = reorder(section, n), y = n)) +
  geom_col(fill = "#2563eb") +
  coord_flip() +
  labs(title = "SŪTRA Sequence Analysis Summary", x = "Section", y = "Metric Count") +
  theme_minimal()

ggsave("sutra_sequence_stats.png", p, width = 7, height = 4.5, dpi = 150)
""",
    },
    "fastq_qc": {
        "title": "FASTQ Read QC Plot (R/ShortRead or CSV summary)",
        "code": """# SŪTRA External R Script: FASTQ Read QC
# Note: Requires Bioconductor package ShortRead for raw FASTQ parsing.
# Run locally: Rscript fastq_qc.R
if (requireNamespace("ShortRead", quietly = TRUE)) {
  library(ShortRead)
  qa <- qa("reads.fastq.gz")
  report(qa, dest = "sutra_shortread_qa")
} else {
  message("ShortRead not installed. Export SŪTRA QC metrics to CSV and plot with ggplot2.")
}
""",
    },
    "mutation_damage": {
        "title": "Mutation & Damage Pathway Summary (R/ggplot2)",
        "code": """# SŪTRA External R Script: Mutation / Damage Summary
library(readr)
library(ggplot2)

df <- read_csv("tables.csv", show_col_types = FALSE)
p <- ggplot(df, aes(x = section)) +
  geom_bar(fill = "#ea580c") +
  labs(title = "SŪTRA Damage & Mutation Metrics", x = "Category", y = "Count") +
  theme_minimal() +
  coord_flip()
ggsave("sutra_mutation_damage.png", p, width = 7, height = 4.5, dpi = 150)
""",
    },
    "conservation": {
        "title": "MSA Conservation Profile (R/ggplot2)",
        "code": """# SŪTRA External R Script: MSA Conservation Profile
library(ggplot2)

# Replace with conservation scores exported from SŪTRA JSON/CSV
scores <- c(1.0, 0.9, 1.0, 0.67, 1.0, 1.0, 0.85, 1.0)
df <- data.frame(position = seq_along(scores), conservation = scores)
p <- ggplot(df, aes(x = position, y = conservation)) +
  geom_line(color = "#0284c7", linewidth = 1) +
  geom_point(color = "#0f172a", size = 1.6) +
  ylim(0, 1.05) +
  labs(title = "SŪTRA Sequence Conservation Profile", x = "Aligned Column", y = "Conservation") +
  theme_minimal()
ggsave("sutra_conservation.png", p, width = 7, height = 3.8, dpi = 150)
""",
    },
}


def get_r_status() -> dict[str, Any]:
    """Detect whether external Rscript is available and inspect tracked packages."""
    rscript_path = shutil.which("Rscript")
    if not rscript_path:
        return {
            "available": False,
            "rscript_path": None,
            "version": None,
            "packages": {pkg: False for pkg in TRACKED_R_PACKAGES},
            "templates": list(TEMPLATES.keys()),
            "note": (
                "Rscript is NOT installed in this environment. SŪTRA can still generate "
                "runnable .R script templates for download and external execution."
            ),
        }

    version_str = None
    try:
        proc = subprocess.run([rscript_path, "--version"], capture_output=True, text=True, timeout=5, check=False)
        version_str = (proc.stderr or proc.stdout).strip().splitlines()[0] if (proc.stderr or proc.stdout) else None
    except Exception:
        version_str = None

    pkg_status = {pkg: False for pkg in TRACKED_R_PACKAGES}
    try:
        expr = "cat(paste(sapply(c(" + ",".join(f'"{p}"' for p in TRACKED_R_PACKAGES) + "), function(x) requireNamespace(x, quietly=TRUE)), collapse=','))"
        proc = subprocess.run([rscript_path, "-e", expr], capture_output=True, text=True, timeout=8, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            vals = proc.stdout.strip().split(",")
            for pkg, val in zip(TRACKED_R_PACKAGES, vals):
                pkg_status[pkg] = val.strip().upper() == "TRUE"
    except Exception:
        pass

    return {
        "available": True,
        "rscript_path": rscript_path,
        "version": version_str,
        "packages": pkg_status,
        "templates": list(TEMPLATES.keys()),
        "note": "External Rscript detected. Scripts execute outside Python as optional workflows.",
    }


def generate_r_script(template_id: str = "sequence_stats", *, title: str | None = None) -> dict[str, Any]:
    """Generate a downloadable .R analysis template without claiming execution."""
    key = (template_id or "sequence_stats").strip().lower()
    if key not in TEMPLATES:
        raise ValueError(f"Unknown R template '{template_id}'. Valid templates: {', '.join(TEMPLATES)}.")
    tpl = TEMPLATES[key]
    status = get_r_status()
    header = (
        f"# Title: {title or tpl['title']}\n"
        f"# Rscript available on host: {'YES' if status['available'] else 'NO (template only)'}\n"
    )
    return {
        "template_id": key,
        "title": title or tpl["title"],
        "filename": f"sutra_{key}.R",
        "rscript_available": status["available"],
        "script": header + tpl["code"],
        "note": status["note"],
    }
