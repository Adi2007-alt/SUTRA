"""SUTRA Workspace session management module.

Manages active datasets, sequence analysis records, comparison records,
and provenance audit history in a clean, reproducible in-memory structure.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from core.dataset import Dataset
from core.version import SUTRA_VERSION


@dataclass
class Workspace:
    """An active SŪTRA session managing datasets, results, and provenance.

    Attributes:
        id: Unique workspace identifier.
        name: Human-readable workspace name.
        created_at: ISO 8601 UTC timestamp of creation.
        datasets: Map of dataset_id -> Dataset instance.
        active_dataset_id: Currently active/selected dataset ID.
        analysis_results: Map of sequence_id -> analysis result object or dict.
        comparison_results: List of comparison result dictionaries.
        history: Audit trail of session actions with timestamps.
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "Default Workspace"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    datasets: dict[str, Dataset] = field(default_factory=dict)
    active_dataset_id: Optional[str] = None
    analysis_results: dict[str, Any] = field(default_factory=dict)
    comparison_results: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.history:
            self.log_event("workspace_created", {"workspace_name": self.name})

    def log_event(self, action: str, details: Optional[dict[str, Any]] = None) -> None:
        """Append an event to the provenance audit log."""
        self.history.append({
            "action": action,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "details": dict(details or {}),
        })

    def add_dataset(self, dataset: Dataset, set_active: bool = True) -> None:
        """Register a dataset in the workspace."""
        self.datasets[dataset.id] = dataset
        self.log_event("dataset_added", {"dataset_id": dataset.id, "dataset_name": dataset.name, "sequence_count": dataset.sequence_count})
        if set_active or self.active_dataset_id is None:
            self.active_dataset_id = dataset.id

    def get_dataset(self, dataset_id: str) -> Optional[Dataset]:
        """Look up a dataset by its ID."""
        return self.datasets.get(dataset_id)

    def get_active_dataset(self) -> Optional[Dataset]:
        """Return the currently active Dataset, if one is selected."""
        if self.active_dataset_id and self.active_dataset_id in self.datasets:
            return self.datasets[self.active_dataset_id]
        return None

    def set_active_dataset(self, dataset_id: str) -> None:
        """Set the active dataset by ID."""
        if dataset_id not in self.datasets:
            raise KeyError(f"Dataset '{dataset_id}' not found in workspace.")
        self.active_dataset_id = dataset_id
        self.log_event("active_dataset_changed", {"dataset_id": dataset_id})

    def record_analysis(self, sequence_id: str, result: Any) -> None:
        """Store an analysis result for a sequence ID."""
        self.analysis_results[sequence_id] = result
        self.log_event("analysis_recorded", {"sequence_id": sequence_id})

    def record_comparison(self, result: dict[str, Any]) -> None:
        """Store a sequence comparison result."""
        self.comparison_results.append(result)
        seq_a = result.get("sequence_a_id", "A")
        seq_b = result.get("sequence_b_id", "B")
        self.log_event("comparison_recorded", {"sequence_a_id": seq_a, "sequence_b_id": seq_b})

    def summary(self) -> dict[str, Any]:
        """Return a high-level summary of workspace contents."""
        total_sequences = sum(ds.sequence_count for ds in self.datasets.values())
        return {
            "id": self.id,
            "name": self.name,
            "sutra_version": SUTRA_VERSION,
            "created_at": self.created_at,
            "dataset_count": len(self.datasets),
            "total_sequences": total_sequences,
            "analysis_count": len(self.analysis_results),
            "comparison_count": len(self.comparison_results),
            "history_event_count": len(self.history),
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize complete workspace state including datasets and history."""
        return {
            "id": self.id,
            "name": self.name,
            "sutra_version": SUTRA_VERSION,
            "created_at": self.created_at,
            "active_dataset_id": self.active_dataset_id,
            "datasets": {ds_id: ds.to_dict() for ds_id, ds in self.datasets.items()},
            "analysis_results": self.analysis_results,
            "comparison_results": self.comparison_results,
            "history": self.history,
        }
