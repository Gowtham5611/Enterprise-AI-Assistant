"""Safe image validation, EXIF/GPS stripping, perceptual hashing, and thumbnail generation."""

from __future__ import annotations

import io
from dataclasses import dataclass

from app.config import get_settings
from app.core.errors import AppError

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass
class SanitizedImage:
    """Normalized EXIF-stripped WebP image, thumbnail, dimensions, and perceptual hash."""

    webp_bytes: bytes
    thumbnail_bytes: bytes
    width: int
    height: int
    dhash: str


def validate_image_magic(data: bytes, ext: str, filename: str) -> None:
    """Validate image magic bytes before decoding pixel buffers."""
    ext_l = ext.lower()
    if ext_l == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise AppError(
                f"File '{filename}' does not have a valid PNG signature",
                code="INVALID_FILE_SIGNATURE",
            )
    elif ext_l in {".jpg", ".jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise AppError(
                f"File '{filename}' does not have a valid JPEG signature",
                code="INVALID_FILE_SIGNATURE",
            )
    elif ext_l == ".webp":
        if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            raise AppError(
                f"File '{filename}' does not have a valid WebP signature",
                code="INVALID_FILE_SIGNATURE",
            )


def compute_dhash(img: object) -> str:
    """Compute a 64-bit difference hash (dHash) hex string for near-duplicate detection."""
    from PIL import Image

    pil_img = img  # type: ignore[assignment]
    if not isinstance(pil_img, Image.Image):
        raise TypeError("compute_dhash expects a PIL.Image.Image")
    gray = pil_img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            if pixels[offset + col] > pixels[offset + col + 1]:
                bits = (bits << 1) | 1
            else:
                bits = bits << 1
    return f"{bits:016x}"


def hamming_distance(h1: str, h2: str) -> int:
    """Compute bitwise Hamming distance between two hex dHashes."""
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def sanitize_and_render_image(
    data: bytes,
    *,
    ext: str = ".png",
    filename: str = "image.png",
    max_pixels: int | None = None,
    thumb_max_dim: int = 480,
) -> SanitizedImage:
    """Decode image with decompression-bomb guard, strip EXIF/GPS, and render WebP + thumb."""
    from PIL import Image, ImageOps

    validate_image_magic(data, ext, filename)
    settings = get_settings()
    limit = int(max_pixels or settings.MAX_IMAGE_PIXELS)

    prev_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = limit
    try:
        with Image.open(io.BytesIO(data)) as raw_img:
            width, height = raw_img.size
            if width <= 0 or height <= 0 or (width * height) > limit:
                raise AppError(
                    f"Image '{filename}' dimensions ({width}x{height}) exceed safety limit",
                    code="DECOMPRESSION_BOMB",
                )
            transposed = ImageOps.exif_transpose(raw_img)
            mode = "RGBA" if transposed.mode in {"RGBA", "LA", "P"} else "RGB"
            converted = transposed.convert(mode)
            # Re-wrap raw pixel bytes to strip ALL EXIF, GPS, XMP, and embedded chunks.
            clean = Image.frombytes(mode, converted.size, converted.tobytes())
            dhash = compute_dhash(clean)

            webp_buf = io.BytesIO()
            clean.save(webp_buf, format="WEBP", quality=88, method=4)

            thumb = clean.copy()
            thumb.thumbnail((thumb_max_dim, thumb_max_dim), Image.Resampling.LANCZOS)
            thumb_buf = io.BytesIO()
            thumb.save(thumb_buf, format="WEBP", quality=80, method=4)

            return SanitizedImage(
                webp_bytes=webp_buf.getvalue(),
                thumbnail_bytes=thumb_buf.getvalue(),
                width=clean.width,
                height=clean.height,
                dhash=dhash,
            )
    except AppError:
        raise
    except Image.DecompressionBombError as exc:
        raise AppError(
            f"Image '{filename}' exceeds maximum safe pixel count",
            code="DECOMPRESSION_BOMB",
        ) from exc
    except Exception as exc:
        raise AppError(
            f"Image '{filename}' is corrupted or unreadable",
            code="CORRUPTED_FILE",
        ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_limit
