# Crafts & Co Pocket Printer — Home Assistant

Print from Home Assistant to a **DP-L1S** thermal pocket printer (sold as
**Crafts & Co 3128 / Mini Pocket Printer**, LuckPrinter-SDK family) over
Bluetooth — no Luck Jingle app, no cloud.

Connections go through Home Assistant's Bluetooth stack, so active GATT
sessions are routed through ESPHome **Bluetooth proxies** (e.g. an Echo
Dot or a dedicated BLEProxy). A local Bluetooth adapter on the HA host is
not required.

## Install

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Seji64&repository=crafts-co-pocket-printer&category=integration)

Then add the integration in Home Assistant. Keep the printer switched on
near a Bluetooth proxy; it is discovered automatically, or enter its
Bluetooth address manually.

## Usage

- Buttons: **Print test pattern**, **Refresh info**
- Sensors: **Battery**, **Model**
- Services:
  - `crafts_co_pocket_printer.print_text` — `text`, optional `density` (0–2), `copies`, `label`, `font_size`
  - `crafts_co_pocket_printer.print_image` — `url` or base64 `image_data`, optional `density`, `copies`, `label`, `invert`
  - `crafts_co_pocket_printer.print_template` — `template` + `fields` (built-in label templates, see below), optional `density`, `copies`, `label` (gap-label mode)
  - `crafts_co_pocket_printer.print_server_template` — `template` (server ID, e.g. `B1132`), optional `fields` (override element content by index or element id), `density`, `copies`, `label` (auto: on for `paper: gap`), `preview` (print the server preview image instead of rendering elements)
  - `crafts_co_pocket_printer.list_server_templates` — fetch the live catalog from the Fichero server (`page`, `per_page`, `template_id`, `name`, `label_kind`, `categories`); returns `total`, `templates` and optionally `categories`
  - `crafts_co_pocket_printer.print_test` — optional `density`
  - `crafts_co_pocket_printer.get_info` — returns model/version/serial/battery/density/status

All services accept an optional `address` when more than one printer is
configured.

**Label mode:** `print_text`, `print_image`, `print_template` and
`print_server_template` accept `label: true` for gap-fed label rolls
(sends the label start / next-label / end commands instead of a paper
feed). `print_server_template` defaults to label mode when the
template's paper is `gap`.

## Server templates

`print_server_template` and `list_server_templates` fetch the catalog
live from `api.fichero.luckjingle.com` (the same public API the Fichero
app uses) instead of copying it: categories, template summaries and the
full editor document (`payload.elements`) are retrieved on demand and
rendered locally (text, image, shape, QR code, barcode, time, table).
`fields` replaces element content by index (`"0"`, `"1"`, ...) or by
element id. Templates are mostly vendor-authored with Chinese text;
without a CJK font on the HA host those glyphs render as boxes —
Latin templates print cleanly. Use `preview: true` to print the
server's preview image verbatim instead of rendering the elements.

`print_template` renders a built-in label like the ones in the Fichero /
Luck Jingle app editor (text, QR code, barcode). The app's own catalog is
served from the vendor backend, so these are local equivalents:

| Template | Fields |
|---|---|
| `shopping_list` | `title` (default “Einkauf”), `items` (list or newline-separated string) |
| `wifi` | `ssid`, `password`, `security` (`WPA`/`WEP`/`NOPASS`) — QR code in `WIFI:` format |
| `url` | `url`, optional `title` — QR code + text |
| `price_tag` | `name`, `price`, optional `unit`, optional `barcode` (Code 128) |
| `name_tag` | `name`, optional `subtitle` |
| `shipping` | `name`, optional `address` (multiline), optional `qr` |

Example:

```yaml
service: crafts_co_pocket_printer.print_template
data:
  template: wifi
  fields:
    ssid: WLAN-Test
    password: geheim123
```

## Notes

- Paper: 56 mm thermal rolls; label/sticker mode uses gap detection.
- Protocol reverse-engineered from the Luck Jingle app (see
  [ChiaraCannolee/thermal-pocket-printer-basic](https://github.com/ChiaraCannolee/thermal-pocket-printer-basic)).
- If the printer is unreachable, check that a connectable Bluetooth proxy
  (ESPHome `bluetooth_proxy` with active connections) can see it.
