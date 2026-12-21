"""Optional, disabled-by-default BYO-LLM provider interface for SŪTRA.

Pure Python, zero web-framework imports.
SŪTRA never bundles API keys, never calls external LLM endpoints by default,
and only activates an adapter if the user explicitly opts in via environment
variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ProviderStatus:
    """Transparency metadata describing the active assistant execution mode."""

    enabled: bool = False
    mode: str = "local_grounded_retrieval"
    provider_name: str = "none"
    note: str = (
        "Local deterministic retrieval-grounded assistant active. "
        "Zero external LLM calls, zero API keys required."
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "provider_name": self.provider_name,
            "note": self.note,
        }


class OptionalLLMProvider:
    """Pluggable BYO-LLM interface kept strictly disabled unless opted in."""

    def __init__(self) -> None:
        self._opt_in = os.environ.get("SUTRA_ENABLE_BYO_LLM", "").strip().lower() in ("1", "true", "yes")
        self._api_key_present = bool(os.environ.get("SUTRA_BYO_LLM_API_KEY", "").strip())
        self._provider_name = os.environ.get("SUTRA_BYO_LLM_PROVIDER", "").strip() or "none"

    def status(self) -> ProviderStatus:
        if self._opt_in and self._api_key_present and self._provider_name != "none":
            return ProviderStatus(
                enabled=False,  # Transport intentionally unimplemented offline; keeps local mode honest
                mode="local_grounded_retrieval",
                provider_name=self._provider_name,
                note=(
                    "Opt-in BYO-LLM flag detected, but no outbound network transport is bundled "
                    "in this local build; responding via deterministic local grounded retrieval."
                ),
            )
        return ProviderStatus()

    def generate(self, prompt: str, grounded_facts: list[dict[str, Any]]) -> Optional[str]:
        """Return None so the caller always stays on deterministic grounded facts."""
        return None
