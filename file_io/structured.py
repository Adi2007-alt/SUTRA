"""Safe XML, YAML subset, GZIP, and TAR.GZ parsers with security guards.

Pure Python, zero web-framework imports.
Security protections:
- XML rejects <!DOCTYPE and <!ENTITY declarations to block XXE / Billion Laughs bombs.
- GZIP enforces strict uncompressed byte limit (gzip-bomb guard).
- TAR.GZ rejects absolute paths, parent traversal ('..'), symlinks, hardlinks,
  FIFOs, and device entries (Tar-Slip guard) plus total uncompressed size caps.
- YAML uses PyYAML if installed; otherwise a documented safe nested subset parser.
"""

from __future__ import annotations

import gzip
import io
import os
import re
import tarfile
import xml.etree.ElementTree as ET
import zlib
from typing import Any

MAX_DECOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_TAR_ENTRIES = 200
_UNSAFE_XML_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


def parse_xml_safe(text: str, *, max_nodes: int = 2_000) -> dict[str, Any]:
    """Parse XML strictly rejecting <!DOCTYPE / <!ENTITY declarations."""
    if _UNSAFE_XML_RE.search(text):
        raise ValueError("Unsafe XML rejected: <!DOCTYPE and <!ENTITY declarations are disallowed (XXE/entity-expansion guard).")

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML: {exc}") from exc

    node_count = 0
    truncated = False

    def _to_obj(elem: ET.Element, depth: int = 0) -> dict[str, Any]:
        nonlocal node_count, truncated
        node_count += 1
        if node_count > max_nodes:
            truncated = True
            return {"tag": elem.tag, "truncated": True}
        children = []
        if depth < 12:
            for ch in list(elem):
                if node_count >= max_nodes:
                    truncated = True
                    break
                children.append(_to_obj(ch, depth + 1))
        obj: dict[str, Any] = {"tag": elem.tag}
        if elem.attrib:
            obj["attributes"] = dict(elem.attrib)
        txt = (elem.text or "").strip()
        if txt:
            obj["text"] = txt[:500]
        if children:
            obj["children"] = children
        return obj

    tree_preview = _to_obj(root)
    return {
        "format": "xml",
        "provenance_tag": "computed",
        "root_tag": root.tag,
        "node_count": min(node_count, max_nodes),
        "truncated": truncated,
        "tree": tree_preview,
        "security_note": "Parsed via stdlib xml.etree.ElementTree with <!DOCTYPE/<!ENTITY pre-rejection guard.",
    }


def _coerce_yaml_scalar(val: str) -> Any:
    s = val.strip()
    if s == "" or s.lower() in ("null", "~"):
        return None
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [_coerce_yaml_scalar(x) for x in inner.split(",")] if inner else []
    return s


def _parse_yaml_subset(text: str) -> Any:
    """Parse a clean, safe subset of YAML (nested dicts, lists, scalars, comments)."""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.strip() in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))

    if not lines:
        return {}

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if lines[idx][1].startswith("- "):
            arr: list[Any] = []
            while idx < len(lines) and lines[idx][0] == min_indent and lines[idx][1].startswith("- "):
                item_str = lines[idx][1][2:].strip()
                idx += 1
                if item_str == "" and idx < len(lines) and lines[idx][0] > min_indent:
                    val, idx = _parse_block(idx, lines[idx][0])
                    arr.append(val)
                elif ":" in item_str and not (item_str.startswith('"') or item_str.startswith("'")):
                    k, v = item_str.split(":", 1)
                    d = {k.strip(): _coerce_yaml_scalar(v)}
                    while idx < len(lines) and lines[idx][0] > min_indent and not lines[idx][1].startswith("- "):
                        ck, cv = lines[idx][1].split(":", 1) if ":" in lines[idx][1] else (lines[idx][1], "")
                        d[ck.strip()] = _coerce_yaml_scalar(cv)
                        idx += 1
                    arr.append(d)
                else:
                    arr.append(_coerce_yaml_scalar(item_str))
            return arr, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines) and lines[idx][0] == min_indent:
            content = lines[idx][1]
            if content.startswith("- ") or ":" not in content:
                break
            k, v = content.split(":", 1)
            k = k.strip()
            v = v.strip()
            idx += 1
            if v == "" and idx < len(lines) and lines[idx][0] > min_indent:
                sub_val, idx = _parse_block(idx, lines[idx][0])
                mapping[k] = sub_val
            else:
                mapping[k] = _coerce_yaml_scalar(v)
        return mapping, idx

    data, _ = _parse_block(0, lines[0][0])
    return data


def parse_yaml_safe(text: str) -> dict[str, Any]:
    """Parse YAML via PyYAML if installed, else honest documented safe subset parser."""
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        parser_name = "pyyaml_safe_load"
        note = "Parsed with PyYAML yaml.safe_load()."
    except ImportError:
        data = _parse_yaml_subset(text)
        parser_name = "pure_python_yaml_subset"
        note = (
            "PyYAML is not installed; parsed using SŪTRA's safe subset parser "
            "(supports mappings, lists, scalars, comments; excludes anchors, multi-line blocks, and custom tags)."
        )

    return {
        "format": "yaml",
        "provenance_tag": "computed",
        "parser": parser_name,
        "data": data,
        "note": note,
    }


def decompress_gzip_safe(data: bytes, *, max_bytes: int = MAX_DECOMPRESSED_BYTES) -> bytes:
    """Decompress gzip bytes while enforcing a strict uncompressed size cap (gzip-bomb guard)."""
    out = bytearray()
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as gz:
            while True:
                chunk = gz.read(65536)
                if not chunk:
                    break
                if len(out) + len(chunk) > max_bytes:
                    raise ValueError(f"GZIP uncompressed payload exceeds safety cap ({max_bytes // (1024 * 1024)} MB).")
                out.extend(chunk)
    except ValueError:
        raise
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as exc:
        raise ValueError(f"Invalid or corrupted gzip/tar.gz archive: {type(exc).__name__}.") from exc
    return bytes(out)


def extract_tar_gz_safe(
    data: bytes,
    *,
    max_bytes: int = MAX_DECOMPRESSED_BYTES,
    max_entries: int = MAX_TAR_ENTRIES,
) -> dict[str, bytes]:
    """Safely extract files from a .tar.gz archive guarding against Tar-Slip, links, devices, and bombs."""
    raw_tar = decompress_gzip_safe(data, max_bytes=max_bytes)
    files: dict[str, bytes] = {}
    total_size = 0

    try:
        with tarfile.open(fileobj=io.BytesIO(raw_tar), mode="r:") as tf:
            members = tf.getmembers()
            if len(members) > max_entries:
                raise ValueError(f"TAR archive contains too many entries ({len(members)} > {max_entries}).")

            for m in members:
                if m.issym() or m.islnk() or m.ischr() or m.isblk() or m.isfifo() or m.isdev():
                    raise ValueError(f"Unsafe TAR entry rejected (link/device not allowed): {m.name}")
                if not m.isfile():
                    continue
                raw_name = m.name.replace("\\", "/")
                if raw_name.startswith("/") or ":" in raw_name:
                    raise ValueError(f"Unsafe TAR path rejected (absolute/drive path): {m.name}")
                norm = os.path.normpath(raw_name).replace("\\", "/")
                if norm == ".." or norm.startswith("../") or "/../" in norm or norm.startswith("/"):
                    raise ValueError(f"Unsafe TAR path rejected (Tar-Slip traversal): {m.name}")
                total_size += m.size
                if total_size > max_bytes:
                    raise ValueError(f"TAR uncompressed content exceeds safety cap ({max_bytes // (1024 * 1024)} MB).")
                extracted = tf.extractfile(m)
                if extracted is not None:
                    files[norm] = extracted.read()
    except ValueError:
        raise
    except (tarfile.TarError, EOFError, OSError, zlib.error) as exc:
        raise ValueError(f"Invalid or corrupted gzip/tar.gz archive: {type(exc).__name__}.") from exc

    return files
