"""Bounded, pure-Python PNG data-URL to animated GIF exporter.

Zero FastAPI/Starlette/Uvicorn dependencies. Requires Pillow (PIL) for
GIF encoding and enforces strict frame-count, dimension, and payload caps.
"""

from __future__ import annotations

import base64
import binascii
import io
from typing import Sequence

PNG_DATA_URL_PREFIX = "data:image/png;base64,"
MAX_GIF_FRAMES = 36
MAX_GIF_DIMENSION = 800
MAX_GIF_PAYLOAD_BYTES = 8 * 1024 * 1024  # 8 MB decoded / raw payload cap
MIN_FRAME_DURATION_MS = 40
MAX_FRAME_DURATION_MS = 2000
DEFAULT_BG_RGB = (15, 23, 42)  # #0f172a dark slate background


class GifExportError(ValueError):
    """Raised when GIF export input fails validation (HTTP 400)."""


class GifPayloadTooLargeError(GifExportError):
    """Raised when total frame payload exceeds MAX_GIF_PAYLOAD_BYTES (HTTP 413)."""


class GifExportUnavailableError(RuntimeError):
    """Raised when Pillow is not installed in the runtime environment (HTTP 501)."""


def is_pillow_available() -> bool:
    """Return True if Pillow (PIL.Image) can be imported."""
    try:
        from PIL import Image  # noqa: F401

        return True
    except ImportError:
        return False


def _decode_png_data_url(raw_item: object, index: int) -> bytes:
    if not isinstance(raw_item, str):
        raise GifExportError(f"Frame {index} must be a PNG data URL string.")
    if not raw_item.startswith(PNG_DATA_URL_PREFIX):
        raise GifExportError(
            f"Frame {index} must start with '{PNG_DATA_URL_PREFIX}'."
        )
    b64_part = raw_item[len(PNG_DATA_URL_PREFIX):].strip()
    if not b64_part:
        raise GifExportError(f"Frame {index} contains empty base64 data.")
    try:
        return base64.b64decode(b64_part, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise GifExportError(f"Frame {index} contains invalid base64 PNG data.") from exc


def assemble_gif_from_data_urls(
    frames: Sequence[str],
    duration_ms: int = 120,
    loop: int = 0,
    background_rgb: tuple[int, int, int] = DEFAULT_BG_RGB,
) -> bytes:
    """Validate and encode a sequence of PNG data-URLs into an animated GIF.

    Enforces:
    - 1..36 frames
    - Max frame dimensions 800x800 px
    - Max total raw/decoded payload size 8 MB
    - Duration clamped/validated to 40..2000 ms
    """
    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:
        raise GifExportUnavailableError(
            "GIF export requires Pillow (PIL), which is not installed in this environment."
        ) from exc

    if not isinstance(frames, (list, tuple)):
        raise GifExportError("Frames must be a list of PNG data URLs.")
    if len(frames) == 0:
        raise GifExportError("Provide at least 1 PNG frame to export a GIF.")
    if len(frames) > MAX_GIF_FRAMES:
        raise GifExportError(
            f"Too many frames ({len(frames)}). Maximum allowed is {MAX_GIF_FRAMES}."
        )

    if not isinstance(duration_ms, int) or isinstance(duration_ms, bool):
        raise GifExportError("duration_ms must be an integer.")
    if duration_ms < MIN_FRAME_DURATION_MS or duration_ms > MAX_FRAME_DURATION_MS:
        raise GifExportError(
            f"duration_ms must be between {MIN_FRAME_DURATION_MS} and {MAX_FRAME_DURATION_MS}."
        )
    if not isinstance(loop, int) or isinstance(loop, bool) or loop < 0 or loop > 1000:
        raise GifExportError("loop must be an integer between 0 and 1000.")

    total_encoded_bytes = 0
    total_decoded_bytes = 0
    decoded_images: list[Image.Image] = []
    target_size: tuple[int, int] | None = None

    for idx, item in enumerate(frames):
        if isinstance(item, str):
            total_encoded_bytes += len(item.encode("ascii", errors="ignore"))
            if total_encoded_bytes > MAX_GIF_PAYLOAD_BYTES:
                raise GifPayloadTooLargeError(
                    f"Frame payload exceeds {MAX_GIF_PAYLOAD_BYTES // (1024 * 1024)} MB limit."
                )
        raw_png = _decode_png_data_url(item, idx)
        total_decoded_bytes += len(raw_png)
        if total_decoded_bytes > MAX_GIF_PAYLOAD_BYTES:
            raise GifPayloadTooLargeError(
                f"Decoded frame payload exceeds {MAX_GIF_PAYLOAD_BYTES // (1024 * 1024)} MB limit."
            )
        try:
            with Image.open(io.BytesIO(raw_png)) as im:
                if (im.format or "").upper() != "PNG":
                    raise GifExportError(f"Frame {idx} is not a valid PNG image.")
                w, h = im.size
                if w < 1 or h < 1 or w > MAX_GIF_DIMENSION or h > MAX_GIF_DIMENSION:
                    raise GifExportError(
                        f"Frame {idx} dimensions ({w}x{h}) exceed max {MAX_GIF_DIMENSION}x{MAX_GIF_DIMENSION}."
                    )
                if target_size is None:
                    target_size = (w, h)
                rgba = im.convert("RGBA")
                if rgba.size != target_size:
                    canvas = Image.new("RGBA", target_size, (*background_rgb, 255))
                    rgba = rgba.resize(target_size, Image.Resampling.LANCZOS)
                    canvas.alpha_composite(rgba)
                    rgb = canvas.convert("RGB")
                else:
                    canvas = Image.new("RGBA", target_size, (*background_rgb, 255))
                    canvas.alpha_composite(rgba)
                    rgb = canvas.convert("RGB")
                paletted = rgb.convert("P", palette=Image.Palette.ADAPTIVE, colors=256)
                decoded_images.append(paletted)
        except GifExportError:
            raise
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise GifExportError(f"Frame {idx} could not be decoded as PNG: {exc}") from exc

    out_buf = io.BytesIO()
    first, rest = decoded_images[0], decoded_images[1:]
    first.save(
        out_buf,
        format="GIF",
        save_all=True,
        append_images=rest,
        duration=duration_ms,
        loop=loop,
        optimize=True,
        disposal=2,
    )
    return out_buf.getvalue()
