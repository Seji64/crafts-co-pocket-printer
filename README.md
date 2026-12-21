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

## Template gallery

Browse the full Fichero catalog in the browser — no Home Assistant
dashboard or automation needed:

**https://seji64.github.io/crafts-co-pocket-printer/**

- **Templates** — the vendor catalog (categories, ~1,700 entries), with a
  live preview that updates as you edit the text fields
- **Materials** — sticker artwork, by group
- **Labels** — label templates filtered by paper size (e.g. 50×15 mm)

Every entry shows its **server ID** (e.g. `A90737`, `B1132`) — that ID is
what `print_server_template` takes. From the gallery you can print
directly through your Home Assistant instance (enter its URL and a
long-lived access token once), or copy a ready-to-paste YAML action.

## Usage

- Buttons: **Print test pattern**, **Refresh info**
- Sensors: **Battery**, **Model**, **Firmware version**, **Serial number**
- Number: **Auto shutdown** (minutes, 0 = never) — reads and writes the
  printer's idle power-off timeout
- Services:
  - `crafts_co_pocket_printer.print_text` — `text`, optional `density` (0–2), `copies`, `label`, `font_size`
  - `crafts_co_pocket_printer.print_image` — `url` or base64 `image_data`, optional `density`, `copies`, `label`, `invert`
  - `crafts_co_pocket_printer.print_template` — `template` + `fields` (built-in label templates, see below), optional `density`, `copies`, `label` (gap-label mode)
  - `crafts_co_pocket_printer.print_server_template` — `template` (server ID, e.g. `B1132`), optional `fields` (override element content by index or element id), `density`, `copies`, `label` (opt-in; off by default even for `paper: gap` templates), `preview` (print the server preview image instead of rendering elements)
  - `crafts_co_pocket_printer.list_server_templates` — fetch the live catalog from the Fichero server (`page`, `per_page`, `template_id`, `name`, `label_kind`, `width`, `height` for Etikettendruck sizes, `categories`); returns `total`, `templates` and optionally `categories`
  - `crafts_co_pocket_printer.list_materials` — sticker catalog (`material_id`, `categories`); print via `print_image` with the cover URL
  - `crafts_co_pocket_printer.print_test` — optional `density`
  - `crafts_co_pocket_printer.get_info` — returns model/version/serial/battery/density/shutdown/status

All services accept an optional `address` when more than one printer is
configured.

**Label mode:** `print_text`, `print_image`, `print_template` and
`print_server_template` accept `label: true` for gap-fed label rolls
(sends the label start / next-label / end commands instead of a paper
feed). Label mode is opt-in: pass `label: true` explicitly. A
`paper: gap` payload only marks label-designed templates and does
not enable label mode (the printer uses continuous roll paper).

## Server templates

`print_server_template` and `list_server_templates` fetch the catalog
live from `api.fichero.luckjingle.com` (the same public API the Fichero
app uses) instead of copying it: categories, template summaries and the
full editor document (`payload.elements`) are retrieved on demand and
rendered locally (text, image, shape, QR code, barcode, time, table).
Finding IDs by hand is fiddly — use the
[template gallery](https://seji64.github.io/crafts-co-pocket-printer/),
which lists every template with its ID and a live preview.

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

## Examples

All examples assume a single configured printer, so `address` can be
omitted. In the Home Assistant UI, use **Developer tools → Actions**,
pick the service, and paste the data block.

### Shopping list (text)

```yaml
service: crafts_co_pocket_printer.print_text
data:
  text: |
    Einkauf
    -------
    Milch
    Brot
    Eier (12)
    Kaffee
  density: 1
  copies: 1
```

### Built-in Wi-Fi label (QR code + password)

```yaml
service: crafts_co_pocket_printer.print_template
data:
  template: wifi
  fields:
    ssid: DeinWLAN
    password: geheim123
```

### Price tag with barcode

```yaml
service: crafts_co_pocket_printer.print_template
data:
  template: price_tag
  fields:
    name: Kaffee Bohnen
    price: "4,99 €"
    unit: 500 g
    barcode: "401234567890"
  label: true   # gap-fed label roll
```

### Print a template from the Fichero server

1. Browse the catalog (returns `total`, `templates`, and with
   `categories: true` the category tree):

```yaml
service: crafts_co_pocket_printer.list_server_templates
data:
  page: 1
  per_page: 20
  categories: true
```

Filter by a category child id (e.g. `1052` for “Others”) or by name:

```yaml
service: crafts_co_pocket_printer.list_server_templates
data:
  page: 1
  per_page: 20
  template_id: "1052"
```

2. Print one by its server id. Elements are rendered locally;
   Label mode stays off by default — set `label: true` only for
   gap-fed label rolls:

```yaml
service: crafts_co_pocket_printer.print_server_template
data:
  template: B1132
```

3. Override element content by index (elements are in z-order, starting
   at `"0"`) or by element id. Use `preview: true` to print the
   server's preview image instead of rendering the elements:

```yaml
service: crafts_co_pocket_printer.print_server_template
data:
  template: B1132
  fields:
    "1": "2026.12.24"   # the date element
    "3": "Kuchen"
```

### Print an image from a URL

```yaml
service: crafts_co_pocket_printer.print_image
data:
  url: "https://example.org/label.png"
  density: 2
```

### Automations

Print the shopping list when a to-do list changes (example with the
built-in `shopping_list` template):

```yaml
automation:
  - alias: "Print shopping list"
    trigger:
      - platform: state
        entity_id: todo.einkauf
    action:
      - service: crafts_co_pocket_printer.print_template
        data:
          template: shopping_list
          fields:
            title: Einkauf
            items: |
              {% for item in state_attr('todo.einkauf', 'items') %}{{ item.summary }}
              {% endfor %}
```

Print a Wi-Fi label once, when a label roll is inserted (button
example — trigger on a button press instead):

```yaml
automation:
  - alias: "Print Wi-Fi label"
    trigger:
      - platform: state
        entity_id: button.echo_wohnzimmer_action
        to: "on"
    action:
      - service: crafts_co_pocket_printer.print_template
        data:
          template: wifi
          fields:
            ssid: DeinWLAN
            password: geheim123
          label: true
```

## Notes

- Paper: 56 mm thermal rolls; label/sticker mode uses gap detection.
- Protocol reverse-engineered from the Luck Jingle app (see
  [ChiaraCannolee/thermal-pocket-printer-basic](https://github.com/ChiaraCannolee/thermal-pocket-printer-basic)).
- If the printer is unreachable, check that a connectable Bluetooth proxy
  (ESPHome `bluetooth_proxy` with active connections) can see it.
