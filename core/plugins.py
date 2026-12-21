"""Formal plugin registry for SŪTRA format parsers and analysis extensions.

Pure Python, zero web-framework imports.
Supports registration, discovery, priority ordering, format detection with
safe error isolation, and clean separation between built-in and third-party
plugins.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class FormatPlugin:
    """Descriptor and callbacks for a biological or structured data format parser."""

    name: str
    display_name: str
    extensions: tuple[str, ...]
    description: str
    detect: Callable[[str, bytes], bool]
    parse: Callable[..., dict[str, Any]]
    priority: int = 100
    builtin: bool = True
    version: str = "1.0.0"
    requires_external: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "format",
            "name": self.name,
            "display_name": self.display_name,
            "extensions": list(self.extensions),
            "description": self.description,
            "priority": self.priority,
            "builtin": self.builtin,
            "version": self.version,
            "requires_external": list(self.requires_external),
            "metadata": dict(self.metadata),
        }


@dataclass
class AnalysisPlugin:
    """Descriptor and callback for a pluggable computational analysis module."""

    name: str
    display_name: str
    category: str
    description: str
    run: Callable[..., dict[str, Any]]
    priority: int = 100
    builtin: bool = True
    version: str = "1.0.0"
    provenance_tag: str = "computed"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "analysis",
            "name": self.name,
            "display_name": self.display_name,
            "category": self.category,
            "description": self.description,
            "priority": self.priority,
            "builtin": self.builtin,
            "version": self.version,
            "provenance_tag": self.provenance_tag,
            "metadata": dict(self.metadata),
        }


class PluginRegistry:
    """Priority-ordered registry with safe error isolation during detection/execution."""

    def __init__(self) -> None:
        self._format_plugins: dict[str, FormatPlugin] = {}
        self._analysis_plugins: dict[str, AnalysisPlugin] = {}

    def register_format(self, plugin: FormatPlugin, *, replace: bool = True) -> None:
        key = plugin.name.strip().lower()
        if not key:
            raise ValueError("FormatPlugin name must not be empty.")
        if not replace and key in self._format_plugins:
            raise ValueError(f"FormatPlugin '{key}' is already registered.")
        self._format_plugins[key] = plugin

    def register_analysis(self, plugin: AnalysisPlugin, *, replace: bool = True) -> None:
        key = plugin.name.strip().lower()
        if not key:
            raise ValueError("AnalysisPlugin name must not be empty.")
        if not replace and key in self._analysis_plugins:
            raise ValueError(f"AnalysisPlugin '{key}' is already registered.")
        self._analysis_plugins[key] = plugin

    def unregister_format(self, name: str) -> bool:
        return self._format_plugins.pop(name.strip().lower(), None) is not None

    def unregister_analysis(self, name: str) -> bool:
        return self._analysis_plugins.pop(name.strip().lower(), None) is not None

    def get_format(self, name: str) -> Optional[FormatPlugin]:
        return self._format_plugins.get(name.strip().lower())

    def get_analysis(self, name: str) -> Optional[AnalysisPlugin]:
        return self._analysis_plugins.get(name.strip().lower())

    def list_format_plugins(self) -> list[FormatPlugin]:
        return sorted(self._format_plugins.values(), key=lambda p: (p.priority, p.name))

    def list_analysis_plugins(self) -> list[AnalysisPlugin]:
        return sorted(self._analysis_plugins.values(), key=lambda p: (p.priority, p.name))

    def detect_format(self, filename: str, head_bytes: bytes) -> tuple[Optional[FormatPlugin], list[str]]:
        """Return the highest-priority matching FormatPlugin and any isolated detector errors."""
        errors: list[str] = []
        for plugin in self.list_format_plugins():
            try:
                if plugin.detect(filename or "", head_bytes or b""):
                    return plugin, errors
            except Exception as exc:  # pragma: no cover - safety isolation
                errors.append(f"{plugin.name}: {type(exc).__name__}: {exc}")
        return None, errors

    def run_analysis(self, name: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Execute a registered AnalysisPlugin with safe error isolation."""
        plugin = self.get_analysis(name)
        if not plugin:
            return {"ok": False, "error": f"Analysis plugin '{name}' is not registered."}
        try:
            result = plugin.run(*args, **kwargs)
            return {"ok": True, "plugin": plugin.name, "provenance_tag": plugin.provenance_tag, "result": result}
        except Exception as exc:
            return {"ok": False, "plugin": plugin.name, "error": f"{type(exc).__name__}: {exc}"}

    def catalog(self) -> dict[str, Any]:
        fmt = [p.to_dict() for p in self.list_format_plugins()]
        ana = [p.to_dict() for p in self.list_analysis_plugins()]
        return {
            "format_plugins": fmt,
            "analysis_plugins": ana,
            "format_count": len(fmt),
            "analysis_count": len(ana),
            "total_count": len(fmt) + len(ana),
        }


_DEFAULT_REGISTRY = PluginRegistry()


def get_default_registry() -> PluginRegistry:
    """Return the process-wide default SŪTRA plugin registry."""
    return _DEFAULT_REGISTRY
