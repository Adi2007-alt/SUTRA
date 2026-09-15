"""Unit tests for core.dataset module."""

from core.dataset import Dataset
from core.sequence import Sequence


def test_dataset_creation_and_properties():
    seq1 = Sequence(id="seq1", description="test seq 1", seq="ATGC")
    seq2 = Sequence(id="seq2", description="test seq 2", seq="AATTGGCC")

    ds = Dataset.from_sequences([seq1, seq2], name="My Test Dataset", source="test.fasta", metadata={"experiment": "EXP-01"})

    assert ds.name == "My Test Dataset"
    assert ds.source == "test.fasta"
    assert ds.sequence_count == 2
    assert len(ds) == 2
    assert ds.total_length == 12
    assert ds.sequence_ids == ["seq1", "seq2"]
    assert ds.metadata["experiment"] == "EXP-01"
    assert ds.created_at is not None


def test_dataset_lookup_and_addition():
    seq1 = Sequence(id="alpha", description="first", seq="ATG")
    ds = Dataset(name="Alpha Set")
    assert len(ds) == 0

    ds.add_sequence(seq1)
    assert len(ds) == 1
    assert ds.get_sequence("alpha") == seq1
    assert ds.get_sequence("beta") is None


def test_dataset_serialization():
    seq = Sequence(id="beta", description="second", seq="CCGG")
    ds = Dataset(name="Beta Set", sequences=[seq], source="sample.fasta")

    d = ds.to_dict()
    assert d["id"] == ds.id
    assert d["name"] == "Beta Set"
    assert d["source"] == "sample.fasta"
    assert d["sequence_count"] == 1
    assert d["total_length"] == 4
    assert d["sequence_ids"] == ["beta"]
