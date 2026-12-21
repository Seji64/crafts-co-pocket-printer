"""Local print templates for the DP-L1S pocket printer.

The Fichero/Luck Jingle app ships server-driven label templates (editor
documents with text, QR, barcode, image, table and line elements). The
catalog lives on the vendor backend, so it cannot be copied offline.
These templates recreate the same element set locally: every template
renders a 384 px grayscale image that goes through the regular print
path, so they work with the same BLE session as text and images.

Each template is a function ``fields: dict -> PIL.Image``. ``fields``
values come straight from the ``print_template`` service call.
"""
from __future__ import annotations

from io import BytesIO
from typing import Any, Callable

from PIL import Image, ImageDraw

try:
    from .printer import DEFAULT_WIDTH, _load_font, prepare_image
except ImportError:  # standalone tests load this module by file path
    from printer import DEFAULT_WIDTH, _load_font, prepare_image  # type: ignore[no-redef]

# Layout constants (384 px print width)
_MARGIN = 20
_QR_SIZE = 220


def _canvas(height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("L", (DEFAULT_WIDTH, int(height)), 255)
    return img, ImageDraw.Draw(img)


def _text_height(font: Any, lines: list[str]) -> int:
    dummy = ImageDraw.Draw(Image.new("L", (1, 1)))
    return int(
        sum(
            (box := dummy.textbbox((0, 0), line, font=font))[3] - box[1]
            for line in lines
        )
    )


def _wrap(text: str, font: Any, max_width: int) -> list[str]:
    """Wrap text to max_width pixels, preserving explicit newlines."""
    dummy = ImageDraw.Draw(Image.new("L", (1, 1)))
    out: list[str] = []
    for paragraph in str(text).splitlines() or [""]:
        words = paragraph.split()
        if not words:
            out.append("")
            continue
        line = words[0]
        for word in words[1:]:
            candidate = f"{line} {word}"
            if dummy.textbbox((0, 0), candidate, font=font)[2] <= max_width:
                line = candidate
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def _draw_centered(
    draw: ImageDraw.ImageDraw, y: int, text: str, font: Any, fill: int = 0
) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    draw.text(
        ((DEFAULT_WIDTH - (box[2] - box[0])) // 2, y - box[1]),
        text,
        fill=fill,
        font=font,
    )
    return int(y + (box[3] - box[1]))


def _draw_left(
    draw: ImageDraw.ImageDraw, y: int, text: str, font: Any, fill: int = 0
) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    draw.text((_MARGIN, y - box[1]), text, fill=fill, font=font)
    return int(y + (box[3] - box[1]))


def _divider(draw: ImageDraw.ImageDraw, y: int) -> int:
    draw.line(
        [(_MARGIN, y), (DEFAULT_WIDTH - _MARGIN, y)], fill=0, width=2
    )
    return y + 16


def _qr_image(content: str, size: int = _QR_SIZE) -> Image.Image:
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=2,
    )
    qr.add_data(content)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("L")
    return img.resize((size, size), Image.NEAREST)


def _barcode_image(content: str, width: int = DEFAULT_WIDTH - 2 * _MARGIN) -> Image.Image:
    from barcode import Code128
    from barcode.writer import ImageWriter

    code = Code128(str(content), writer=ImageWriter())
    code.writer.set_options(
        {
            "module_width": 0.8,
            "module_height": 12.0,
            "quiet_zone": 2,
            "font_size": 14,
            "text_distance": 3.0,
            "write_text": True,
        }
    )
    buffer = BytesIO()
    code.write(buffer)
    buffer.seek(0)
    img = Image.open(buffer).convert("L")
    if img.width > width:
        ratio = width / img.width
        img = img.resize((width, int(img.height * ratio)), Image.LANCZOS)
    return img


def _require(fields: dict[str, Any], *names: str) -> None:
    missing = [name for name in names if not fields.get(name)]
    if missing:
        raise ValueError(f"Template field(s) missing: {', '.join(missing)}")


# ---------------------------------------------------------------- templates


def _shopping_list(fields: dict[str, Any]) -> Image.Image:
    title = str(fields.get("title") or "Einkauf")
    raw = fields.get("items")
    if isinstance(raw, list):
        items = [str(item) for item in raw]
    else:
        items = [line for line in str(raw or "").splitlines() if line.strip()]
    if not items:
        raise ValueError("Shopping list needs at least one item")

    font_title = _load_font(40)
    font = _load_font(32)
    lines = [f"- {item}" for item in items]
    height = (
        2 * _MARGIN
        + (box := ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), title, font=font_title))[3] - box[1]
        + 16
        + _text_height(font, lines)
        + 8 * len(lines)
    )
    img, draw = _canvas(height)
    y = _MARGIN
    y = _draw_centered(draw, y, title, font_title)
    y += 16
    for line in lines:
        y = _draw_left(draw, y, line, font)
        y += 8
    return img


def _wifi(fields: dict[str, Any]) -> Image.Image:
    _require(fields, "ssid")
    ssid = str(fields["ssid"])
    password = str(fields.get("password") or "")
    security = str(fields.get("security") or "WPA").upper()
    if security not in ("WPA", "WEP", "NOPASS"):
        security = "WPA"
    payload = f"WIFI:T:{security};S:{ssid};"
    if password and security != "NOPASS":
        payload += f"P:{password};"
    payload += ";"

    font = _load_font(30)
    font_sm = _load_font(22)
    height = 2 * _MARGIN + _QR_SIZE + 16 + _text_height(font, [ssid]) + 8 + _text_height(font_sm, [f"Passwort: {password}"]) if password else 2 * _MARGIN + _QR_SIZE + 16 + _text_height(font, [ssid]) + 8
    img, draw = _canvas(height)
    img.paste(_qr_image(payload), ((DEFAULT_WIDTH - _QR_SIZE) // 2, _MARGIN))
    y = _MARGIN + _QR_SIZE + 16
    y = _draw_centered(draw, y, ssid, font)
    if password:
        _draw_centered(draw, y + 8, f"Passwort: {password}", font_sm)
    return img


def _url(fields: dict[str, Any]) -> Image.Image:
    _require(fields, "url")
    url = str(fields["url"])
    title = str(fields.get("title") or url)
    font = _load_font(28)
    font_sm = _load_font(20)
    height = 2 * _MARGIN + _QR_SIZE + 16 + _text_height(font, _wrap(title, font, DEFAULT_WIDTH - 2 * _MARGIN)) + 8 + _text_height(font_sm, _wrap(url, font_sm, DEFAULT_WIDTH - 2 * _MARGIN))
    img, draw = _canvas(height)
    img.paste(_qr_image(url), ((DEFAULT_WIDTH - _QR_SIZE) // 2, _MARGIN))
    y = _MARGIN + _QR_SIZE + 16
    for line in _wrap(title, font, DEFAULT_WIDTH - 2 * _MARGIN):
        y = _draw_centered(draw, y, line, font)
    y += 8
    for line in _wrap(url, font_sm, DEFAULT_WIDTH - 2 * _MARGIN):
        _draw_centered(draw, y, line, font_sm)
        y += 24
    return img


def _price_tag(fields: dict[str, Any]) -> Image.Image:
    _require(fields, "name", "price")
    name = str(fields["name"])
    price = str(fields["price"])
    unit = str(fields.get("unit") or "")
    code = str(fields.get("barcode") or "")
    font_name = _load_font(34)
    font_price = _load_font(64)
    font_unit = _load_font(24)
    lines = _wrap(name, font_name, DEFAULT_WIDTH - 2 * _MARGIN)
    height = (
        2 * _MARGIN
        + _text_height(font_name, lines)
        + 12
        + (box := ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), price, font=font_price))[3] - box[1]
        + (12 + _text_height(font_unit, [unit]) if unit else 0)
    )
    barcode_img: Image.Image | None = None
    if code:
        barcode_img = _barcode_image(code)
        height += 12 + barcode_img.height
    img, draw = _canvas(height)
    y = _MARGIN
    for line in lines:
        y = _draw_centered(draw, y, line, font_name)
    y += 12
    y = _draw_centered(draw, y, price, font_price)
    if unit:
        y += 12
        y = _draw_centered(draw, y, unit, font_unit)
    if barcode_img is not None:
        y += 12
        img.paste(barcode_img, ((DEFAULT_WIDTH - barcode_img.width) // 2, y))
    return img


def _name_tag(fields: dict[str, Any]) -> Image.Image:
    _require(fields, "name")
    name = str(fields["name"])
    subtitle = str(fields.get("subtitle") or "")
    font_name = _load_font(44)
    font_sub = _load_font(26)
    height = 2 * _MARGIN + 8 + _text_height(font_name, [name]) + (12 + _text_height(font_sub, [subtitle]) if subtitle else 0) + 8
    img, draw = _canvas(height)
    draw.rectangle([4, 4, DEFAULT_WIDTH - 5, height - 5], outline=0, width=3)
    y = _MARGIN + 8
    y = _draw_centered(draw, y, name, font_name)
    if subtitle:
        _draw_centered(draw, y + 12, subtitle, font_sub)
    return img


def _shipping(fields: dict[str, Any]) -> Image.Image:
    _require(fields, "name")
    name = str(fields["name"])
    address_lines = [
        line for line in str(fields.get("address") or "").splitlines() if line.strip()
    ]
    content = str(fields.get("qr") or "")
    font_name = _load_font(38)
    font = _load_font(28)
    height = 2 * _MARGIN + _text_height(font_name, [name]) + 12
    for line in address_lines:
        height += _text_height(font, [line]) + 6
    if content:
        height += 16 + _QR_SIZE
    img, draw = _canvas(height)
    y = _MARGIN
    y = _draw_left(draw, y, name, font_name)
    y += 12
    for line in address_lines:
        y = _draw_left(draw, y, line, font)
        y += 6
    if content:
        y += 16
        img.paste(_qr_image(content), ((DEFAULT_WIDTH - _QR_SIZE) // 2, y))
    return img


TEMPLATES: dict[str, Callable[[dict[str, Any]], Image.Image]] = {
    "shopping_list": _shopping_list,
    "wifi": _wifi,
    "url": _url,
    "price_tag": _price_tag,
    "name_tag": _name_tag,
    "shipping": _shipping,
}


def render_template(name: str, fields: dict[str, Any] | None = None) -> Image.Image:
    """Render a named template to a 384 px grayscale image."""
    try:
        builder = TEMPLATES[name]
    except KeyError:
        raise ValueError(
            f"Unknown template {name!r}. Available: {', '.join(sorted(TEMPLATES))}"
        ) from None
    img = builder(fields or {})
    return prepare_image(img)
