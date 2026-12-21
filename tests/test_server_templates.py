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


def test_overflow_elements_not_clipped():
    # Elements can extend beyond the 600-unit editor canvas (viewport only).
    # The render must fit the bounding box, then scale to 384 px wide.
    els = [
        _text_el(content="LEFT", x=-50, y=10, w=200, h=60),
        _text_el(content="RIGHT", x=500, y=10, w=200, h=60),
    ]
    img = asyncio.run(
        server_templates.render_server_template(_template(els), {}, _no_fetch)
    )
    assert img.width == 384
    # Both texts must be present: dark pixels near both edges.
    px = img.load()
    left_dark = any(px[x, y] < 128 for x in range(0, 40) for y in range(img.height))
    right_dark = any(px[x, y] < 128 for x in range(img.width - 40, img.width) for y in range(img.height))
    assert left_dark and right_dark


def test_empty_elements_raises():
    try:
        asyncio.run(
            server_templates.render_server_template(_template([]), {}, _no_fetch)
        )
    except ValueError:
        return
    raise AssertionError("empty elements should raise")


def test_fetch_template_list_url_encodes_name():
    class _Resp:
        def __init__(self, payload):
            self._payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        def raise_for_status(self):
            pass

        async def json(self):
            return self._payload

    class _Session:
        def __init__(self):
            self.url = None

        def get(self, url):
            self.url = url
            return _Resp({"code": 200, "total": 1, "data": [
                {"id": "X1", "name": "Me & Co", "template_id": 1052,
                 "width": 30.0, "height": 14.0, "preview_url": "https://x/p.png",
                 "created_at": "2026-01-01"}
            ]})

    session = _Session()
    result = asyncio.run(
        server_templates.fetch_template_list(session, page=2, per_page=5, name="Me & Co")
    )
    assert "name=Me+%26+Co" in session.url, session.url
    assert "page=2&per_page=5" in session.url
    assert result["total"] == 1
    assert result["templates"][0]["id"] == "X1"
    assert result["templates"][0]["width_mm"] == 30.0


async def _no_fetch(url):  # pragma: no cover - tests without images
    raise AssertionError(f"unexpected fetch: {url}")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all server template tests passed")
