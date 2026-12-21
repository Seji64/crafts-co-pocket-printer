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
  - `crafts_co_pocket_printer.print_test` — optional `density`
  - `crafts_co_pocket_printer.get_info` — returns model/version/serial/battery/density/status

All services accept an optional `address` when more than one printer is
configured.

## Notes

- Paper: 56 mm thermal rolls; label/sticker mode uses gap detection.
- Protocol reverse-engineered from the Luck Jingle app (see
  [ChiaraCannolee/thermal-pocket-printer-basic](https://github.com/ChiaraCannolee/thermal-pocket-printer-basic)).
- If the printer is unreachable, check that a connectable Bluetooth proxy
  (ESPHome `bluetooth_proxy` with active connections) can see it.
