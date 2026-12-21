"""Tests for bounded pure-Python PNG-to-GIF export (M-STRUCT-MOTION-EXPORT)."""

from __future__ import annotations

import base64
import builtins
import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api.main import app
from structure.gif_export import (
    MAX_GIF_DIMENSION,
    MAX_GIF_FRAMES,
    MAX_GIF_PAYLOAD_BYTES,
    GifExportError,
    GifExportUnavailableError,
    GifPayloadTooLargeError,
    assemble_gif_from_data_urls,
    is_pillow_available,
)

client = TestClient(app)


def _make_png_data_url(width: int = 32, height: int = 24, color: tuple[int, int, int] = (56, 189, 248)) -> str:
    img = Image.new("RGBA", (width, height), (*color, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def test_pillow_is_available_in_venv():
    assert is_pillow_available() is True


def test_assemble_valid_multiframe_gif():
    frames = [
        _make_png_data_url(32, 24, (250, 204, 21)),
        _make_png_data_url(32, 24, (56, 189, 248)),
        _make_png_data_url(32, 24, (34, 197, 94)),
    ]
    gif_bytes = assemble_gif_from_data_urls(frames, duration_ms=100, loop=0)
    assert gif_bytes[:6] in (b"GIF89a", b"GIF87a")
    with Image.open(io.BytesIO(gif_bytes)) as im:
        assert im.format == "GIF"
        assert im.size == (32, 24)
        assert getattr(im, "n_frames", 1) == 3


def test_reject_empty_and_over_max_frames():
    with pytest.raises(GifExportError, match="at least 1"):
        assemble_gif_from_data_urls([])

    one = _make_png_data_url(8, 8)
    with pytest.raises(GifExportError, match="Too many frames"):
        assemble_gif_from_data_urls([one] * (MAX_GIF_FRAMES + 1))


def test_reject_oversized_dimensions():
    big = _make_png_data_url(MAX_GIF_DIMENSION + 1, 16)
    with pytest.raises(GifExportError, match="dimensions"):
        assemble_gif_from_data_urls([big])


def test_reject_invalid_data_urls_and_corrupt_png():
    with pytest.raises(GifExportError, match="data:image/png;base64"):
        assemble_gif_from_data_urls(["data:image/jpeg;base64,AAAA"])
    with pytest.raises(GifExportError, match="invalid base64"):
        assemble_gif_from_data_urls(["data:image/png;base64,!!!not-base64!!!"])
    # Valid base64 but not PNG bytes
    fake = base64.b64encode(b"not a png image at all").decode("ascii")
    with pytest.raises(GifExportError):
        assemble_gif_from_data_urls([f"data:image/png;base64,{fake}"])


def test_payload_size_guard_raises_413_error():
    oversized_frame = "data:image/png;base64," + ("A" * (MAX_GIF_PAYLOAD_BYTES + 10))
    with pytest.raises(GifPayloadTooLargeError):
        assemble_gif_from_data_urls([oversized_frame])


def test_pillow_unavailable_raises_501(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("mocked missing Pillow")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(GifExportUnavailableError):
        assemble_gif_from_data_urls([_make_png_data_url(8, 8)])

    resp = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": [_make_png_data_url(8, 8)], "duration_ms": 100},
    )
    assert resp.status_code == 501
    assert "Pillow" in resp.json()["detail"]


def test_api_export_gif_valid_and_guards():
    frames = [
        _make_png_data_url(24, 24, (239, 68, 68)),
        _make_png_data_url(24, 24, (59, 130, 246)),
    ]
    resp = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": frames, "duration_ms": 120, "filename": "1BNA_spin.gif"},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/gif"
    assert "1BNA_spin.gif" in resp.headers.get("content-disposition", "")
    assert resp.content[:6] in (b"GIF89a", b"GIF87a")

    # Frame cap via API -> 400
    too_many = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": [frames[0]] * (MAX_GIF_FRAMES + 1)},
    )
    assert too_many.status_code == 400

    # Invalid data URL via API -> 400
    bad_url = client.post(
        "/api/v1/structure/export-gif",
        json={"frames": ["http://example.com/nope.png"]},
    )
    assert bad_url.status_code == 400

    # Oversized body via API -> 413
    huge_payload = json.dumps({"frames": ["data:image/png;base64," + ("A" * (MAX_GIF_PAYLOAD_BYTES + 100))]})
    huge_resp = client.post(
        "/api/v1/structure/export-gif",
        content=huge_payload,
        headers={"Content-Type": "application/json"},
    )
    assert huge_resp.status_code == 413


def test_frontend_motion_and_export_controls_present():
    html = (Path(__file__).resolve().parent.parent / "frontend" / "index.html").read_text(encoding="utf-8")
    for elem_id in (
        "structMotionBar",
        "structSpinToggleBtn",
        "structTourToggleBtn",
        "structMotionSpeedSelect",
        "structExportWebmBtn",
        "structExportGifBtn",
        "structMotionCaption",
    ):
        assert f'id="{elem_id}"' in html, f"Missing motion control {elem_id}"
    assert "not a real molecular dynamics simulation" in html
