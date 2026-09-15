"""Unit tests for core.workspace module."""

import pytest
from core.dataset import Dataset
from core.sequence import Sequence
from core.workspace import Workspace


def test_workspace_initialization():
    ws = Workspace(name="Test Session")
    assert ws.name == "Test Session"
    assert ws.id is not None
    assert ws.created_at is not None
    assert len(ws.datasets) == 0
    assert ws.active_dataset_id is None
    assert len(ws.history) == 1
    assert ws.history[0]["action"] == "workspace_created"


def test_workspace_dataset_management():
    ws = Workspace()
    ds1 = Dataset.from_sequences([Sequence("s1", "desc", "ATG")], name="DS1")
    ds2 = Dataset.from_sequences([Sequence("s2", "desc", "TAA")], name="DS2")

    ws.add_dataset(ds1, set_active=True)
    assert ws.get_active_dataset() == ds1
    assert ws.get_dataset(ds1.id) == ds1

    ws.add_dataset(ds2, set_active=False)
    assert ws.get_active_dataset() == ds1  # Still ds1

    ws.set_active_dataset(ds2.id)
    assert ws.get_active_dataset() == ds2

    with pytest.raises(KeyError):
        ws.set_active_dataset("non-existent-id")


def test_workspace_results_and_history():
    ws = Workspace()
    ws.record_analysis("seqA", {"length": 100, "gc_percent": 50.0})
    assert "seqA" in ws.analysis_results
    assert ws.analysis_results["seqA"]["length"] == 100

    ws.record_comparison({"sequence_a_id": "seqA", "sequence_b_id": "seqB", "percent_identity": 90.0})
    assert len(ws.comparison_results) == 1

    summary = ws.summary()
    assert summary["name"] == "Default Workspace"
    assert summary["analysis_count"] == 1
    assert summary["comparison_count"] == 1

    full_dict = ws.to_dict()
    assert "datasets" in full_dict
    assert "analysis_results" in full_dict
    assert "comparison_results" in full_dict
    assert "history" in full_dict
    assert len(full_dict["history"]) >= 3  # created, analysis, comparison
