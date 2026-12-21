"""DP-L1S (LuckPrinter-SDK) thermal pocket printer — pure protocol logic.

No Home Assistant imports on purpose: the BLE transport is injected, so
this module is unit-testable with a fake client. The protocol was
reverse-engineered from the Luck Jingle app; see
https://github.com/ChiaraCannolee/thermal-pocket-printer-basic

The printer advertises as e.g. ``C&Co 3128_BLE`` (no service UUIDs), uses
service ``ff00``, write characteristic ``ff02`` and notify ``ff01``.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw, ImageFont

_LOGGER = logging.getLogger(__name__)

WRITE_CHAR_UUID = "0000ff02-0000-1000-8000-00805f9b34fb"
NOTIFY_CHAR_UUID = "0000ff01-0000-1000-8000-00805f9b34fb"

DEFAULT_WIDTH = 384
DEFAULT_FEED = 80

# Advertisement names seen for this hardware family (also used by the
# upstream CLI's name scan). Matching is case-insensitive substring.
SCAN_KEYWORDS = ("C&CO", "3128", "L1S", "LUCK", "LJ", "DP-", "CRAFTS", "_BLE")

# Info queries: (label, command)
INFO_QUERIES: tuple[tuple[str, bytes], ...] = (
    ("model", bytes([0x10, 0xFF, 0x20, 0xF0])),
    ("version", bytes([0x10, 0xFF, 0x20, 0xF1])),
    ("serial", bytes([0x10, 0xFF, 0x20, 0xF2])),
    ("battery", bytes([0x10, 0xFF, 0x50, 0xF1])),
    ("density", bytes([0x10, 0xFF, 0x11])),
    ("status", bytes([0x10, 0xFF, 0x40])),
    ("shutdown", bytes([0x10, 0xFF, 0x13])),
)

STATUS_FLAGS = (
    (0x01, "printing"),
    (0x02, "cover_open"),
    (0x04, "no_paper"),
    (0x08, "low_battery"),
    (0x20, "charging"),
    (0x50, "overheating"),
)


def is_printer_name(name: str | None) -> bool:
    """Return True if an advertisement name looks like this printer."""
    if not name:
        return False
    upper = name.upper()
    return any(keyword in upper for keyword in SCAN_KEYWORDS)


def build_gs_v0(bitmap_data: bytes, width_bytes: int, height_px: int, mode: int = 0) -> bytes:
    """Build an ESC/POS ``GS v 0`` raster image command."""
    header = bytes(
        [
            0x1D,
            0x76,
            0x30,
            mode & 0x03,
            width_bytes % 256,
            width_bytes // 256,
            height_px % 256,
            height_px // 256,
        ]
    )
    return header + bitmap_data


def image_to_bitmap(img: Image.Image, width_px: int = DEFAULT_WIDTH) -> tuple[bytes, int, int]:
    """Convert a grayscale image to 1-bit MSB-first bitmap bytes.

    Returns ``(bitmap_bytes, width_bytes, height_px)``.
    """
    width_bytes = (width_px + 7) // 8
    height_px = img.height
    if hasattr(img, "get_flattened_data"):
        pixels = list(img.get_flattened_data())
    else:  # Pillow < 12
        pixels = list(img.getdata())

    bitmap = bytearray(width_bytes * height_px)
    for y in range(height_px):
        row = y * width_px
        for xb in range(width_bytes):
            byte_val = 0
            for bit in range(8):
                x = xb * 8 + bit
                if x < width_px and pixels[row + x] < 128:
                    byte_val |= 128 >> bit
            bitmap[y * width_bytes + xb] = byte_val
    return bytes(bitmap), width_bytes, height_px


def prepare_image(img: Image.Image, width_px: int = DEFAULT_WIDTH, invert: bool = False) -> Image.Image:
    """Convert to grayscale, resize to print width, optionally invert."""
    img = img.convert("L")
    if img.width != width_px:
        ratio = width_px / img.width
        img = img.resize((width_px, int(img.height * ratio)), Image.LANCZOS)
    if invert:
        img = Image.eval(img, lambda v: 255 - v)
    return img


def _load_font(size: int) -> ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def create_text_image(text: str, width_px: int = DEFAULT_WIDTH, font_size: int = 48) -> Image.Image:
    """Render (possibly multi-line) text as a white-on-black-print image."""
    font = _load_font(font_size)
    lines = text.splitlines() or [""]
    dummy = ImageDraw.Draw(Image.new("L", (1, 1)))
    boxes = [dummy.textbbox((0, 0), line, font=font) for line in lines]
    heights = [box[3] - box[1] for box in boxes]
    padding = 20
    line_gap = 8
    img_height = sum(heights) + line_gap * (len(lines) - 1) + padding * 2
    img = Image.new("L", (width_px, img_height), 255)
    draw = ImageDraw.Draw(img)
    y = padding
    for line, box, height in zip(lines, boxes, heights):
        draw.text(((width_px - (box[2] - box[0])) // 2, y - box[1]), line, fill=0, font=font)
        y += height + line_gap
    return img


def create_test_image(width_px: int = DEFAULT_WIDTH) -> Image.Image:
    """Generate a bordered test pattern."""
    height = 200
    img = Image.new("L", (width_px, height), 255)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, width_px - 1, height - 1], outline=0, width=2)
    font = _load_font(36)
    font_sm = _load_font(18)
    draw.text((width_px // 2, 25), "TEST PRINT", anchor="mt", fill=0, font=font)
    draw.text((width_px // 2, 75), f"{width_px}px wide", anchor="mt", fill=0, font=font)
    for x in range(20, width_px - 20):
        grey = int((x - 20) / max(1, width_px - 40) * 255)
        draw.line([(x, 120), (x, 150)], fill=grey)
    draw.text((width_px // 2, 155), "gradient", anchor="mt", fill=0, font=font_sm)
    return img


@dataclass
class PrinterSession:
    """Collects notification payloads while a BleakClient session is open."""

    responses: list[bytes] = field(default_factory=list)

    def _handler(self, _sender: Any, data: bytearray | bytes) -> None:
        self.responses.append(bytes(data))

    @property
    def last(self) -> bytes | None:
        return self.responses[-1] if self.responses else None

    @property
    def first(self) -> bytes | None:
        return self.responses[0] if self.responses else None

    def clear(self) -> None:
        self.responses.clear()


async def _write(client: Any, data: bytes, response: bool = False) -> None:
    await client.write_gatt_char(WRITE_CHAR_UUID, data, response=response)


async def _command(client: Any, cmd: bytes, wait: float = 0.3) -> None:
    await _write(client, cmd)
    await asyncio.sleep(wait)


async def _write_chunked(client: Any, data: bytes) -> int:
    """Write data in chunks no larger than the negotiated ATT MTU.

    Respect the reported ``max_write_without_response_size`` even when it
    is still the ATT minimum (20): oversized write-without-response
    packets are dropped by BlueZ/ESPHome proxies instead of being
    trimmed, which looks like a successful print that never happens.

    Returns the chunk size used.
    """
    chunk_size = 244
    try:
        char = client.services.get_characteristic(WRITE_CHAR_UUID)
    except Exception:  # services not (yet) available on some backends
        char = None
    if char is not None:
        # Services may be populated before MTU negotiation finishes;
        # wait briefly for a real value, but never send above it.
        for _ in range(20):
            if char.max_write_without_response_size > 0:
                break
            await asyncio.sleep(0.1)
        if char.max_write_without_response_size > 0:
            chunk_size = min(
                chunk_size, char.max_write_without_response_size
            )
    _LOGGER.debug(
        "Writing %d bytes in %d-byte chunks (max_write_without_response_size=%s)",
        len(data),
        chunk_size,
        getattr(char, "max_write_without_response_size", None) if char else None,
    )
    sent = 0
    while sent < len(data):
        await _write(client, data[sent : sent + chunk_size])
        sent += chunk_size
        await asyncio.sleep(0.05)
    _LOGGER.debug("Write complete: %d bytes sent", sent)
    return chunk_size


def _decode_text(raw: bytes) -> str | None:
    try:
        text = raw.decode("ascii", errors="ignore").strip("\x00")
    except Exception:
        return None
    return text if text and text.isprintable() else None


def parse_status(raw: bytes) -> list[str]:
    """Decode the printer status bitfield into flag names."""
    if not raw:
        return []
    return [name for mask, name in STATUS_FLAGS if raw[0] & mask]


async def query_info(client: Any, session: PrinterSession) -> dict[str, Any]:
    """Query model/version/serial/battery/density/status. Printer must be connected."""
    info: dict[str, Any] = {}
    for label, cmd in INFO_QUERIES:
        session.clear()
        await _command(client, cmd, wait=1.2)
        # First response belongs to this query; later packets may be
        # delayed leftovers from previous queries.
        raw = session.first
        _LOGGER.debug(
            "Info query %s cmd=%s -> %d response(s): %s",
            label,
            cmd.hex(),
            len(session.responses),
            [r.hex() for r in session.responses],
        )
        if raw is None:
            info[label] = None
            continue
        if label == "battery" and len(raw) >= 2:
            info[label] = raw[1]
            continue
        if label == "density" and raw:
            info[label] = raw[0]
            continue
        if label == "status":
            info[label] = parse_status(raw)
        elif label == "shutdown":
            # 1-2 bytes, big-endian minutes (0 = never shut down).
            info[label] = (raw[0] << 8 | raw[1]) if len(raw) >= 2 else (raw[0] if raw else None)
        else:
            info[label] = _decode_text(raw) or raw.hex()
    return info


async def set_auto_shutdown(client: Any, minutes: int) -> None:
    """Set the printer's auto-shutdown timeout in minutes (0 = never)."""
    minutes = max(0, min(65535, int(minutes)))
    await _command(client, bytes([0x10, 0xFF, 0x12, minutes >> 8, minutes & 0xFF]), wait=0.5)


async def print_image_to_client(
    client: Any,
    img: Image.Image,
    *,
    width_px: int = DEFAULT_WIDTH,
    density: int | None = None,
    copies: int = 1,
    label_mode: bool = False,
    feed: int = DEFAULT_FEED,
) -> dict[str, Any]:
    """Print an image over an already-connected BleakClient.

    The caller owns connect/notify lifecycle; this only sends commands.
    Returns transfer diagnostics (chunk size, bytes, notifications seen).
    """
    started = asyncio.get_running_loop().time()
    bitmap_data, width_bytes, height_px = image_to_bitmap(img, width_px)
    gs_command = build_gs_v0(bitmap_data, width_bytes, height_px)
    _LOGGER.debug(
        "Print job: %dx%d px, %d bitmap bytes, density=%s copies=%d label=%s",
        width_px, height_px, len(bitmap_data), density, copies, label_mode,
    )
    copies = max(1, copies)
    if density is not None:
        await _command(client, bytes([0x10, 0xFF, 0x10, 0x00, max(0, min(2, density))]))
    for copy in range(copies):
        _LOGGER.debug("Print copy %d/%d: enable", copy + 1, copies)
        await _command(client, bytes([0x10, 0xFF, 0xF1, 0x03]))  # enable
        _LOGGER.debug("Print copy %d/%d: wake", copy + 1, copies)
        await _command(client, bytes(12))  # wake up
        _LOGGER.debug("Print copy %d/%d: sending bitmap", copy + 1, copies)
        if label_mode and copy == 0:
            await _command(client, bytes([0x1F, 0x11, 0x51]))
        chunk_size = await _write_chunked(client, gs_command)
        await asyncio.sleep(0.5)
        if label_mode:
            await _command(client, bytes([0x1D, 0x0C]))  # next label
            if copy == copies - 1:
                await _command(client, bytes([0x1F, 0x11, 0x50]))
        else:
            await _command(client, bytes([0x1B, 0x4A, max(0, min(255, feed))]))
        await _command(client, bytes([0x10, 0xFF, 0xF1, 0x45]), wait=2.0)  # stop job
    return {
        "chunk_size": chunk_size,
        "bitmap_bytes": len(bitmap_data),
        "total_bytes": len(gs_command),
        "copies": copies,
        "elapsed_s": round(asyncio.get_running_loop().time() - started, 1),
    }
