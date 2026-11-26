"""
Rasterizado de imágenes para tickets ESC/POS (PrintNode / impresoras térmicas).
"""

from __future__ import annotations

import base64
from io import BytesIO

from ewoa.core.models.configuracion_general import ConfiguracionGeneral

ESC_POS_DPI = 203


def _ancho_logo_px() -> int:
    ancho_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
    return max(200, int(ancho_util_mm * ESC_POS_DPI / 25.4))


def _alto_logo_px() -> int:
    # ~15 mm de alto máximo (similar a precuenta PDF).
    return max(80, int(15 * ESC_POS_DPI / 25.4))


def escpos_qr_max_px() -> int:
    """Tamaño cuadrado del QR en tirilla (~83 % del ancho útil del rollo)."""
    ancho_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
    ancho_px = int(ancho_util_mm * ESC_POS_DPI / 25.4)
    px = int(ancho_px * 0.83)
    # Sin tope fijo bajo: en 80 mm 75 % y 86 % quedaban iguales (ambos en 320 px).
    return max(170, min(px, ancho_px))


def escpos_raster_from_base64(
    logo_base64: str,
    *,
    mime_type: str = "image/png",
    max_width_px: int | None = None,
    max_height_px: int | None = None,
    allow_upscale: bool = False,
) -> bytes | None:
    """
    Convierte logo base64 a comando GS v 0 (raster bit image) centrado.

    Retorna None si no hay imagen válida o no se puede rasterizar (p. ej. SVG).
    """
    raw = (logo_base64 or "").strip()
    if not raw:
        return None

    mime = (mime_type or "image/png").lower().strip()
    if mime == "image/svg+xml" or mime.endswith("+svg"):
        return None

    try:
        image_data = base64.b64decode(raw, validate=True)
    except (ValueError, TypeError):
        return None

    if not image_data:
        return None

    return escpos_raster_from_bytes(
        image_data,
        max_width_px=max_width_px or _ancho_logo_px(),
        max_height_px=max_height_px or _alto_logo_px(),
        allow_upscale=allow_upscale,
    )


def escpos_raster_from_bytes(
    image_data: bytes,
    *,
    max_width_px: int,
    max_height_px: int,
    allow_upscale: bool = False,
) -> bytes | None:
    """Rasteriza bytes de imagen a ESC/POS GS v 0."""
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        img = Image.open(BytesIO(image_data))
        img.load()
    except Exception:
        return None

    if img.width < 16 or img.height < 16:
        return None

    if img.mode in ("RGBA", "LA", "P"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        alpha = img.split()[-1] if img.mode in ("RGBA", "LA") else None
        background.paste(img, mask=alpha)
        img = background
    else:
        img = img.convert("RGB")

    width, height = img.size
    scale = min(max_width_px / width, max_height_px / height)
    if not allow_upscale:
        scale = min(scale, 1.0)
    else:
        scale = min(scale, 4.0)
    if abs(scale - 1.0) > 0.01:
        new_w = max(1, int(width * scale))
        new_h = max(1, int(height * scale))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    img = img.convert("L").point(lambda px: 0 if px < 180 else 255, mode="1")
    width, height = img.size
    if width < 16 or height < 16:
        return None

    width_bytes = (width + 7) // 8
    if width % 8 != 0:
        padded = Image.new("1", (width_bytes * 8, height), 1)
        padded.paste(img, (0, 0))
        img = padded
        width = img.size[0]

    pixels = img.load()
    raster = bytearray()
    for y in range(height):
        for x_byte in range(width_bytes):
            value = 0
            for bit in range(8):
                x = x_byte * 8 + bit
                if x < width and pixels[x, y] == 0:
                    value |= 0x80 >> bit
            raster.append(value)

    esc = b"\x1b"
    gs = b"\x1d"
    buf = bytearray()
    buf.extend(esc + b"a\x01")
    buf.extend(
        gs
        + b"v0\x00"
        + bytes(
            [
                width_bytes % 256,
                width_bytes // 256,
                height % 256,
                height // 256,
            ]
        )
        + bytes(raster)
    )
    buf.extend(esc + b"a\x00")
    buf.extend(b"\n")
    return bytes(buf)
