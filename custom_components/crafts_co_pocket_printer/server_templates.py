"""Server-side Fichero/Luck Jingle templates.

The app's template catalog lives on the vendor backend
(``https://api.fichero.luckjingle.com/api/apis/``), not in the APK.
This module fetches it live instead of copying it:

- ``GET public/template_categories?labelKind=1`` — category tree
- ``GET app/flutter/public/template_list`` — paged template summaries
- ``GET app/flutter/public/template/{id}`` — full editor document
  (``payload.elements``: text, image, shape, qrcode, barcode, time,
  table)

Rendering maps the editor canvas (fixed 600 units wide) onto the
384 px print width and draws elements in z-order. ``fields`` can
override element content by element index (``"0"``, ``"1"``, ...) or
by element id.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any, Awaitable, Callable
from urllib.parse import urlencode

from PIL import Image, ImageDraw, ImageFont

try:
    from .printer import DEFAULT_WIDTH, _load_font, prepare_image
    from .templates import _barcode_image, _qr_image
except ImportError:  # standalone tests load modules by file path
    from printer import DEFAULT_WIDTH, _load_font, prepare_image  # type: ignore[no-redef]
    from templates import _barcode_image, _qr_image  # type: ignore[no-redef]

_LOGGER = logging.getLogger(__name__)

API_BASE = "https://api.fichero.luckjingle.com/api/apis"
CANVAS_WIDTH = 600.0
_SCALE = DEFAULT_WIDTH / CANVAS_WIDTH  # 0.64 px per editor unit

GetBytes = Callable[[str], Awaitable[bytes]]


async def _fetch_json(session: Any, url: str) -> dict[str, Any]:
    async with session.get(url) as resp:
        resp.raise_for_status()
        payload = await resp.json()
    if payload.get("code") not in (200, None):
        raise ValueError(f"Template API error {payload.get('code')}: {payload.get('msg') or payload.get('message')}")
    return payload


async def fetch_categories(session: Any, label_kind: str = "0") -> list[dict[str, Any]]:
    payload = await _fetch_json(
        session,
        f"{API_BASE}/public/template_categories?{urlencode({'labelKind': label_kind})}",
    )
    return (payload.get("data") or {}).get("categories", [])


async def fetch_template_list(
    session: Any,
    *,
    page: int = 1,
    per_page: int = 24,
    template_id: str | None = None,
    name: str | None = None,
    label_kind: str = "0",
    width: int | None = None,
    height: int | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {"page": page, "per_page": per_page, "labelKind": label_kind}
    if template_id:
        params["template_id"] = template_id
    if name:
        params["name"] = name
    if width is not None:
        params["width"] = width
    if height is not None:
        params["height"] = height
    payload = await _fetch_json(
        session, f"{API_BASE}/app/flutter/public/template_list?{urlencode(params)}"
    )
    templates = []
    for item in payload.get("data", []):
        templates.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "template_id": item.get("template_id"),
                "width_mm": item.get("width"),
                "height_mm": item.get("height"),
                "preview_url": item.get("preview_url"),
                "created_at": item.get("created_at"),
            }
        )
    return {"total": payload.get("total", len(templates)), "templates": templates}


async def fetch_material_categories(session: Any) -> list[dict[str, Any]]:
    """Sticker category tree from ``public/material`` (e.g. Other/Mood)."""
    payload = await _fetch_json(session, f"{API_BASE}/public/material")
    return payload.get("data", [])


async def fetch_material_list(
    session: Any,
    *,
    page: int = 1,
    per_page: int = 24,
    material_id: str | None = None,
) -> dict[str, Any]:
    """Sticker images for a material category (print via print_image)."""
    params: dict[str, Any] = {"page": page, "per_page": per_page}
    if material_id:
        params["materialId"] = material_id
    payload = await _fetch_json(
        session, f"{API_BASE}/public/v1/material_list?{urlencode(params)}"
    )
    materials = []
    for item in payload.get("data", []):
        materials.append(
            {
                "id": item.get("id"),
                "image": item.get("image"),
                "cover": (item.get("media") or {}).get("cover"),
            }
        )
    return {"total": payload.get("total", len(materials)), "materials": materials}


async def fetch_template(session: Any, template_id: str) -> dict[str, Any]:
    payload = await _fetch_json(
        session, f"{API_BASE}/app/flutter/public/template/{template_id}"
    )
    return payload["data"]


async def fetch_preview_image(session: Any, url: str) -> Image.Image:
    async with session.get(url) as resp:
        resp.raise_for_status()
        return Image.open(BytesIO(await resp.read()))


# ------------------------------------------------------------------ rendering


def _font(size_px: float) -> ImageFont.ImageFont:
    return _load_font(max(8, int(round(size_px))))


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_w: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if draw.textbbox((0, 0), candidate, font=font)[2] <= max_w or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _draw_text(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    el: dict[str, Any],
    content: str,
    sx: float,
    sy: float,
    sw: float,
    sh: float,
) -> None:
    font = _font(float(el.get("fontSize", 32)) * _SCALE)
    lines = _wrap(draw, content, font, int(sw))
    align = el.get("textAlign", 1)
    if el.get("rotation"):
        # Draw on a patch first, then rotate the whole block once.
        patch = Image.new("L", (int(sw) + 8, int(sh) + 8), 255)
        pdraw = ImageDraw.Draw(patch)
        py = 4
        for line in lines:
            box = pdraw.textbbox((0, 0), line, font=font)
            if align == 0:
                px = 4
            elif align == 2:
                px = 4 + sw - (box[2] - box[0])
            else:
                px = 4 + (sw - (box[2] - box[0])) / 2
            pdraw.text((px, py - box[1]), line, fill=0, font=font)
            py += (box[3] - box[1]) + max(2, int(4 * _SCALE))
        rotated = patch.rotate(-float(el["rotation"]), expand=True, resample=Image.BICUBIC)
        img.paste(rotated, (int(sx) - (rotated.width - patch.width) // 2, int(sy) - (rotated.height - patch.height) // 2))
        return
    y = sy
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        if align == 0:
            x = sx
        elif align == 2:
            x = sx + sw - (box[2] - box[0])
        else:
            x = sx + (sw - (box[2] - box[0])) / 2
        draw.text((x, y - box[1]), line, fill=0, font=font)
        y += (box[3] - box[1]) + max(2, int(4 * _SCALE))


def _format_time(el: dict[str, Any]) -> str:
    fmt = str(el.get("dateFormat") or "yyyy.MM.dd").replace("yyyy", "%Y").replace(
        "MM", "%m"
    ).replace("dd", "%d").replace("HH", "%H").replace("mm", "%M").replace("ss", "%S")
    when = datetime.now() + timedelta(
        days=int(el.get("dayDelta", 0) or 0),
        hours=int(el.get("hourDelta", 0) or 0),
        minutes=int(el.get("minuteDelta", 0) or 0),
        seconds=int(el.get("secondDelta", 0) or 0),
    )
    # year/month deltas via manual adjustment (timedelta has neither)
    if el.get("yearDelta") or el.get("monthDelta"):
        month = when.month - 1 + int(el.get("monthDelta", 0) or 0)
        when = when.replace(
            year=when.year + int(el.get("yearDelta", 0) or 0) + month // 12,
            month=month % 12 + 1,
        )
    return when.strftime(fmt)


async def _draw_image(
    img: Image.Image, el: dict[str, Any], get_bytes: GetBytes, sx: float, sy: float, sw: float, sh: float
) -> None:
    url = el.get("imagePath")
    if not url:
        return
    try:
        raw = await get_bytes(url)
        tile = Image.open(BytesIO(raw))
        if tile.mode in ("RGBA", "LA", "P"):
            tile = tile.convert("RGBA")
            background = Image.new("RGBA", tile.size, (255, 255, 255, 255))
            tile = Image.alpha_composite(background, tile).convert("L")
        else:
            tile = tile.convert("L")
    except Exception:  # noqa: BLE001 - broken template images must not kill the job
        _LOGGER.warning("Server template image failed: %s", url, exc_info=True)
        return
    if el.get("keepAspectRatio"):
        tile.thumbnail((int(sw), int(sh)), Image.LANCZOS)
        img.paste(tile, (int(sx + (sw - tile.width) / 2), int(sy + (sh - tile.height) / 2)))
    else:
        img.paste(tile.resize((int(sw), int(sh)), Image.LANCZOS), (int(sx), int(sy)))


def _draw_shape(
    draw: ImageDraw.ImageDraw, el: dict[str, Any], sx: float, sy: float, sw: float, sh: float
) -> None:
    kind = el.get("shapeType", "rect")
    width = max(1, int(float(el.get("strokeWidth", 2)) * _SCALE))
    fill = 0 if el.get("fillMode") == "fill" else None
    if kind == "ellipse":
        draw.ellipse([sx, sy, sx + sw, sy + sh], fill=fill, outline=0, width=width)
    elif kind == "line":
        draw.line([(sx, sy + sh / 2), (sx + sw, sy + sh / 2)], fill=0, width=width)
    else:
        radius = int(float(el.get("cornerRadius", 0)) * _SCALE)
        draw.rounded_rectangle(
            [sx, sy, sx + sw, sy + sh], radius=radius, fill=fill, outline=0, width=width
        )


def _draw_table(
    draw: ImageDraw.ImageDraw, el: dict[str, Any], sx: float, sy: float, sw: float, sh: float
) -> None:
    cols = int(el.get("tableCols", 1))
    rows = int(el.get("tableRows", 1))
    cw = sw / max(1, cols)
    ch = sh / max(1, rows)
    width = max(1, int(float(el.get("tableBorderWidth", 2)) * _SCALE))
    for r in range(rows + 1):
        draw.line([(sx, sy + r * ch), (sx + sw, sy + r * ch)], fill=0, width=width)
    for c in range(cols + 1):
        draw.line([(sx + c * cw, sy), (sx + c * cw, sy + sh)], fill=0, width=width)
    contents = el.get("tableCellContents") or []
    font = _font(float(el.get("fontSize", 24)) * _SCALE)
    for r in range(min(rows, len(contents))):
        for c, text in enumerate(contents[r][:cols]):
            if text:
                box = draw.textbbox((0, 0), str(text), font=font)
                draw.text((sx + c * cw + 4, sy + r * ch + 2 - box[1]), str(text), fill=0, font=font)


async def render_server_template(
    template: dict[str, Any],
    fields: dict[str, Any] | None,
    get_bytes: GetBytes,
) -> Image.Image:
    """Render a fetched server template document to a print image."""
    payload = template.get("payload") or {}
    elements = sorted(payload.get("elements", []), key=lambda e: e.get("zIndex", 0))
    if not elements:
        raise ValueError(f"Server template {template.get('id')} has no elements")

    def _content(el: dict[str, Any], index: int) -> str | None:
        if fields:
            if str(index) in fields:
                return str(fields[str(index)])
            if el.get("id") in fields:
                return str(fields[el["id"]])
        return None

    # The editor canvas (600 units wide) is only a viewport: elements can
    # extend beyond it (or start at negative coordinates). Render the
    # bounding box of all elements, then prepare_image() scales to 384 px.
    min_x = min(float(e.get("x", 0)) for e in elements)
    min_y = min(float(e.get("y", 0)) for e in elements)
    max_x = max(float(e.get("x", 0)) + float(e.get("width", 0)) for e in elements)
    max_y = max(float(e.get("y", 0)) + float(e.get("height", 0)) for e in elements)
    img = Image.new(
        "L",
        (
            max(1, int((max_x - min_x) * _SCALE) + 8),
            max(1, int((max_y - min_y) * _SCALE) + 8),
        ),
        255,
    )
    draw = ImageDraw.Draw(img)
    for index, el in enumerate(elements):
        sx = (float(el.get("x", 0)) - min_x) * _SCALE
        sy = (float(el.get("y", 0)) - min_y) * _SCALE
        sw = max(1.0, float(el.get("width", 0)) * _SCALE)
        sh = max(1.0, float(el.get("height", 0)) * _SCALE)
        kind = el.get("type")
        override = _content(el, index)
        if kind == "text":
            _draw_text(img, draw, el, override if override is not None else str(el.get("content") or ""), sx, sy, sw, sh)
        elif kind == "time":
            content = str(el.get("content") or "")
            _draw_text(img, draw, el, override if override is not None else (content or _format_time(el)), sx, sy, sw, sh)
        elif kind == "image":
            await _draw_image(img, el, get_bytes, sx, sy, sw, sh)
        elif kind == "shape":
            _draw_shape(draw, el, sx, sy, sw, sh)
        elif kind == "qrcode":
            content = override if override is not None else str(el.get("content") or "")
            if content:
                tile = _qr_image(content, size=int(min(sw, sh)))
                img.paste(tile, (int(sx), int(sy)))
        elif kind == "barcode":
            content = override if override is not None else str(el.get("content") or "")
            if content:
                tile = _barcode_image(content, width=int(sw))
                img.paste(tile, (int(sx), int(sy)))
        elif kind == "table":
            _draw_table(draw, el, sx, sy, sw, sh)
    return prepare_image(img)
