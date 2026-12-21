"""SŪTRA file_io package exposing parsers and built-in format plugin registration."""

from file_io.plugins_builtin import parse_auto, register_builtin_plugins

register_builtin_plugins()

__all__ = ["parse_auto", "register_builtin_plugins"]
