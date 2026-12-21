"""Standalone tests for templates.py — no Home Assistant needed."""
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


printer = _load("printer_under_test_tpl", "printer.py")
templates = _load("templates_under_test", "templates.py")


def _assert_image(img):
    assert isinstance(img, Image.Image), type(img)
    assert img.width == 384, img.size
    assert img.height > 0
    # At least some black pixels (content, not a blank sheet)
    assert sum(1 for px in img.getdata() if px < 128) > 20


def test_shopping_list():
    img = templates.render_template(
        "shopping_list", {"title": "Einkauf", "items": ["Milch", "Brot", "Eier"]}
    )
    _assert_image(img)


def test_shopping_list_string_items():
    img = templates.render_template("shopping_list", {"items": "Milch\nBrot"})
    _assert_image(img)


def test_shopping_list_empty_raises():
    try:
        templates.render_template("shopping_list", {"items": []})
    except ValueError:
        return
    raise AssertionError("empty shopping list should raise")


def test_wifi():
    img = templates.render_template(
        "wifi", {"ssid": "TestNet", "password": "secret123"}
    )
    _assert_image(img)
    assert img.height > 260  # QR + text


def test_wifi_missing_ssid_raises():
    try:
        templates.render_template("wifi", {"password": "x"})
    except ValueError:
        return
    raise AssertionError("missing ssid should raise")


def test_url():
    img = templates.render_template(
        "url", {"title": "Beispiel", "url": "https://example.org"}
    )
    _assert_image(img)


def test_price_tag_with_barcode():
    img = templates.render_template(
        "price_tag",
        {"name": "Kaffee", "price": "4,99 €", "unit": "500 g", "barcode": "401234567890"},
    )
    _assert_image(img)
    assert img.height > 200


def test_name_tag():
    img = templates.render_template(
        "name_tag", {"name": "Tim", "subtitle": "Esslingen"}
    )
    _assert_image(img)


def test_shipping():
    img = templates.render_template(
        "shipping",
        {
            "name": "Tim Spaeth",
            "address": "Altenbergweg 18\n73730 Esslingen",
            "qr": "https://example.org/paket/42",
        },
    )
    _assert_image(img)


def test_unknown_template_raises():
    try:
        templates.render_template("nope", {})
    except ValueError:
        return
    raise AssertionError("unknown template should raise")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("all template tests passed")
