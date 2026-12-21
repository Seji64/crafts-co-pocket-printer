"""Standalone tests for printer.py — no Home Assistant needed."""
import asyncio
import importlib.util
import sys
from pathlib import Path
from PIL import Image  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "printer_under_test",
    Path(__file__).resolve().parents[1]
    / "custom_components/crafts_co_pocket_printer/printer.py",
)
printer = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = printer
_spec.loader.exec_module(printer)


class FakeChar:
    max_write_without_response_size = 100


class FakeServices:
    def get_characteristic(self, _uuid):
        return FakeChar()


class FakeClient:
    """Records writes; replays canned notification responses."""

    def __init__(self, canned=None):
        self.writes = []
        self.services = FakeServices()
        self.canned = canned or {}
        self.notify_started = False

    async def write_gatt_char(self, uuid, data, response=False):
        self.writes.append((uuid, bytes(data)))

    async def start_notify(self, uuid, handler):
        self.notify_started = True
        self._handler = handler

    async def stop_notify(self, uuid):
        self.notify_started = False


def test_is_printer_name():
    assert printer.is_printer_name("C&Co 3128_BLE")
    assert printer.is_printer_name("C&Co 3128")
    assert printer.is_printer_name("LJ-Printer")
    assert not printer.is_printer_name("Echo Wohnzimmer")
    assert not printer.is_printer_name(None)
    assert not printer.is_printer_name("")


def test_build_gs_v0_header():
    cmd = printer.build_gs_v0(b"\xaa\xbb", 48, 200)
    assert cmd[:8] == bytes([0x1D, 0x76, 0x30, 0, 48, 0, 200, 0])
    assert cmd[8:] == b"\xaa\xbb"


def test_image_to_bitmap_black_white():
    img = Image.new("L", (8, 2), 255)
    img.putpixel((0, 0), 0)  # leftmost pixel black -> MSB set
    img.putpixel((7, 1), 0)  # rightmost pixel black -> LSB set
    bitmap, width_bytes, height = printer.image_to_bitmap(img, width_px=8)
    assert (width_bytes, height) == (1, 2)
    assert bitmap == bytes([0x80, 0x01])


def test_prepare_image_resize_and_invert():
    img = Image.new("L", (64, 8), 255)
    out = printer.prepare_image(img, width_px=384, invert=True)
    assert out.size == (384, 48)
    assert out.getpixel((0, 0)) == 0


def test_text_and_test_image_sizes():
    assert printer.create_text_image("Hallo\nWelt").size[0] == 384
    assert printer.create_test_image().size == (384, 200)


def test_parse_status():
    assert printer.parse_status(bytes([0x01 | 0x04])) == ["printing", "no_paper"]
    assert printer.parse_status(bytes([0x00])) == []
    assert printer.parse_status(b"") == []


async def _print_flow():
    client = FakeClient()
    img = Image.new("L", (384, 10), 255)
    await printer.print_image_to_client(client, img, density=1, copies=2)
    payloads = [data for _uuid, data in client.writes]
    assert all(uuid == printer.WRITE_CHAR_UUID for uuid, _ in client.writes)
    # density first, then enable + wake + GS v 0 + feed + stop, per copy
    assert payloads[0] == bytes([0x10, 0xFF, 0x10, 0x00, 1])
    assert payloads.count(bytes([0x10, 0xFF, 0xF1, 0x03])) == 2
    assert payloads.count(bytes([0x10, 0xFF, 0xF1, 0x45])) == 2
    assert payloads.count(bytes([0x1B, 0x4A, 80])) == 2
    assert any(data.startswith(b"\x1d\x76\x30") for data in payloads)


async def _info_flow():
    session = printer.PrinterSession()

    class InfoClient(FakeClient):
        async def write_gatt_char(self, uuid, data, response=False):
            await super().write_gatt_char(uuid, data, response=response)
            canned = {
                bytes([0x10, 0xFF, 0x20, 0xF0]): b"DP-L1S\x00",
                bytes([0x10, 0xFF, 0x50, 0xF1]): b"\x00\x63",  # battery 99
                bytes([0x10, 0xFF, 0x40]): b"\x00",
                bytes([0x10, 0xFF, 0x13]): b"\x00\x1e",  # shutdown 30 min
            }
            if bytes(data) in canned:
                self._handler(None, bytearray(canned[bytes(data)]))

    client = InfoClient()
    await client.start_notify(printer.NOTIFY_CHAR_UUID, session._handler)
    info = await printer.query_info(client, session)
    assert info["model"] == "DP-L1S"
    assert info["battery"] == 99
    assert info["status"] == []
    assert info["shutdown"] == 30
    assert info["version"] is None


def test_print_and_info_flow():
    asyncio.run(_print_flow())
    asyncio.run(_info_flow())


async def _chunk_respects_mtu():
    class Char20:
        max_write_without_response_size = 20

    class Services20:
        def get_characteristic(self, _uuid):
            return Char20()

    client = FakeClient()
    client.services = Services20()
    await printer._write_chunked(client, bytes(range(50)))
    assert [len(data) for _uuid, data in client.writes] == [20, 20, 10]


def test_chunk_respects_mtu_20():
    asyncio.run(_chunk_respects_mtu())


async def _info_density():
    session = printer.PrinterSession()

    class DensityClient(FakeClient):
        async def write_gatt_char(self, uuid, data, response=False):
            await super().write_gatt_char(uuid, data, response=response)
            if bytes(data) == bytes([0x10, 0xFF, 0x11]):
                self._handler(None, bytearray([1, 0, 0]))

    client = DensityClient()
    await client.start_notify(printer.NOTIFY_CHAR_UUID, session._handler)
    info = await printer.query_info(client, session)
    assert info["density"] == 1


def test_info_density_first_byte():
    asyncio.run(_info_density())


async def _set_auto_shutdown_bytes():
    client = FakeClient()
    await printer.set_auto_shutdown(client, 30)
    assert [data for _uuid, data in client.writes] == [bytes([0x10, 0xFF, 0x12, 0x00, 0x1E])]
    await printer.set_auto_shutdown(client, 0)
    assert client.writes[-1][1] == bytes([0x10, 0xFF, 0x12, 0x00, 0x00])
    # Clamped to the protocol's 16-bit range.
    await printer.set_auto_shutdown(client, 70000)
    assert client.writes[-1][1] == bytes([0x10, 0xFF, 0x12, 0xFF, 0xFF])


def test_set_auto_shutdown_command():
    asyncio.run(_set_auto_shutdown_bytes())


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all printer tests passed")
