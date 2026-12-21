"""Standalone tests for server_templates.py — no Home Assistant needed."""
import asyncio
import importlib.util
import sys
from pathlib import Path

from PIL import Image  # noqa: E402

BASE = Path(__file__).resolve().parents[1] / "custom_components/crafts_co_pocket_printer"
sys.path.insert(0, str(BASE))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, BASE / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


server_templates = _load("server_templates_under_test", "server_templates.py")


def _template(elements, paper="gap"):
    return {
        "id": "TEST1",
        "payload": {
            "width": 40,
            "height": 20,
            "paper": paper,
            "elements": elements,
        },
    }


def _text_el(content="Hello", x=10, y=10, w=300, h=60, size=40):
    return {
        "type": "text", "x": x, "y": y, "width": w, "height": h,
        "content": content, "fontSize": size, "textAlign": 0,
        "zIndex": 1, "id": "text-1",
    }


def test_text_renders_384_wide():
    img = asyncio.run(
        server_templates.render_server_template(_template([_text_el()]), {}, _no_fetch)
    )
    assert img.width == 384 and img.height > 0
    assert sum(1 for px in img.getdata() if px < 128) > 20


def test_field_override_by_index_and_id():
    template = _template([_text_el("Original")])
    for fields in ({"0": "Changed"}, {"text-1": "Changed"}):
        img = asyncio.run(
            server_templates.render_server_template(template, fields, _no_fetch)
        )
        assert img.width == 384


def test_time_element_generates_date():
    el = {
        "type": "time", "x": 10, "y": 10, "width": 300, "height": 50,
        "content": "", "dateFormat": "yyyy.MM.dd", "fontSize": 30,
        "textAlign": 0, "zIndex": 1, "id": "time-1",
    }
    img = asyncio.run(
        server_templates.render_server_template(_template([el]), {}, _no_fetch)
    )
    assert sum(1 for px in img.getdata() if px < 128) > 5


def test_qrcode_and_barcode():
    template = _template(
        [
            {"type": "qrcode", "x": 10, "y": 10, "width": 150, "height": 150,
             "content": "https://example.org", "zIndex": 1, "id": "qr"},
            {"type": "barcode", "x": 180, "y": 10, "width": 300, "height": 80,
             "content": "123456", "zIndex": 1, "id": "bc"},
        ]
    )
    img = asyncio.run(
        server_templates.render_server_template(template, {}, _no_fetch)
    )
    assert sum(1 for px in img.getdata() if px < 128) > 100


def test_shape_and_table():
    template = _template(
        [
            {"type": "shape", "shapeType": "rect", "x": 5, "y": 5,
             "width": 400, "height": 100, "strokeWidth": 4,
             "fillMode": "none", "cornerRadius": 0, "zIndex": 0, "id": "box"},
            {"type": "table", "x": 10, "y": 120, "width": 400, "height": 100,
             "tableCols": 2, "tableRows": 2, "tableBorderWidth": 3,
             "fontSize": 24, "tableCellContents": [["A", "B"], ["C", "D"]],
             "zIndex": 1, "id": "tbl"},
        ]
    )
    img = asyncio.run(
        server_templates.render_server_template(template, {}, _no_fetch)
    )
    assert sum(1 for px in img.getdata() if px < 128) > 50


def test_image_composited_on_white():
    async def fake_fetch(url):
        tile = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        for x in range(10, 30):
            for y in range(10, 30):
                tile.putpixel((x, y), (0, 0, 0, 255))
        from io import BytesIO
        buf = BytesIO()
        tile.save(buf, format="PNG")
        return buf.getvalue()

    el = {
        "type": "image", "x": 10, "y": 10, "width": 100, "height": 100,
        "imagePath": "https://example.invalid/tile.png",
        "keepAspectRatio": False, "zIndex": 1, "id": "img",
    }
    img = asyncio.run(
        server_templates.render_server_template(_template([el]), {}, fake_fetch)
    )
    # Transparent area must stay white (255), not become black
    assert img.getpixel((0, 0)) == 255
    assert sum(1 for px in img.getdata() if px < 128) > 10


def test_empty_elements_raises():
    try:
        asyncio.run(
            server_templates.render_server_template(_template([]), {}, _no_fetch)
        )
    except ValueError:
        return
    raise AssertionError("empty elements should raise")


async def _no_fetch(url):  # pragma: no cover - tests without images
    raise AssertionError(f"unexpected fetch: {url}")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all server template tests passed")
