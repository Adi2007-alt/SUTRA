"""SUTRA Dataset abstraction module.

Represents a named, identifiable collection of biological Sequence objects
with provenance metadata (source file, creation timestamp, checksums).
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from core.sequence import Sequence


@dataclass
class Dataset:
    """A collection of biological Sequence objects with provenance metadata.

    Attributes:
        id: Unique identifier for this dataset.
        name: Human-readable name (e.g. filename or user-assigned label).
        sequences: List of Sequence objects contained in this dataset.
        created_at: ISO 8601 UTC timestamp of creation.
        source: Provenance origin (e.g. filepath, URL, accession).
        metadata: Arbitrary provenance attributes (checksums, file size, user notes).
    """

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    sequences: list[Sequence] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.sequences)

    @property
    def sequence_count(self) -> int:
        """Return the number of sequences in the dataset."""
        return len(self.sequences)

    @property
    def total_length(self) -> int:
        """Return the sum of lengths of all sequences in the dataset."""
        return sum(seq.length for seq in self.sequences)

    @property
    def sequence_ids(self) -> list[str]:
        """Return a list of all sequence IDs in order."""
        return [seq.id for seq in self.sequences]

    def get_sequence(self, sequence_id: str) -> Optional[Sequence]:
        """Look up a sequence by its stable ID."""
        for s in self.sequences:
            if s.id == sequence_id:
                return s
        return None

    def add_sequence(self, seq: Sequence) -> None:
        """Append a sequence to the dataset."""
        self.sequences.append(seq)

    def to_dict(self) -> dict[str, Any]:
        """Serialize dataset metadata and sequence summary to a dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at,
            "source": self.source,
            "sequence_count": self.sequence_count,
            "total_length": self.total_length,
            "sequence_ids": self.sequence_ids,
            "metadata": self.metadata,
        }

    @classmethod
    def from_sequences(
        cls,
        sequences: list[Sequence],
        name: str = "",
        source: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> "Dataset":
        """Factory method to construct a Dataset from a list of Sequence instances."""
        ds_name = name or (source if source else "Unnamed Dataset")
        return cls(
            name=ds_name,
            sequences=list(sequences),
            source=source,
            metadata=dict(metadata or {}),
        )
