"""DP-L1S thermal pocket printer integration.

Prints over BLE via Home Assistant's Bluetooth stack, so active GATT
connections are routed through ESPHome Bluetooth proxies (e.g. an Echo
Dot or a dedicated BLEProxy) instead of needing a local adapter.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from typing import Any

import voluptuous as vol
from bleak import BleakClient
from PIL import Image

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import aiohttp_client

from . import printer as printer_lib
from . import server_templates as server_templates_lib
from . import templates as templates_lib
from .const import CONF_ADDRESS, CONF_NAME, DOMAIN, PLATFORMS

_LOGGER = logging.getLogger(__name__)

DENSITY_SCHEMA = vol.All(vol.Coerce(int), vol.Range(min=0, max=2))
_ADDRESS_SCHEMA = vol.All(vol.Coerce(str), vol.Length(min=17, max=17))


class DpL1sPrinter:
    """One printer, serializing all BLE sessions through a lock."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self.hass = hass
        self.address = address.upper()
        self.lock = asyncio.Lock()
        self.last_seen: datetime | None = None
        self.info: dict[str, Any] = {}
        self._listeners: list[callback] = []

    @callback
    def async_add_listener(self, update_callback: callback) -> callable:
        self._listeners.append(update_callback)

        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    @callback
    def async_update_listeners(self) -> None:
        for update_callback in list(self._listeners):
            update_callback()

    async def _resolve_device(self) -> Any:
        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            # Give AUTO scanners a chance to see a printer that only
            # advertises sporadically, then try once more.
            try:
                await bluetooth.async_request_active_scan(self.hass, duration=10)
            except Exception:  # noqa: BLE001 - scan request is best effort
                _LOGGER.debug("Active scan request failed", exc_info=True)
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
        if device is None:
            reason = bluetooth.async_address_reachability_diagnostics(
                self.hass,
                self.address,
                bluetooth.BluetoothReachabilityIntent.CONNECTION,
            )
            raise HomeAssistantError(f"Printer {self.address} not reachable: {reason}")
        return device

    @asynccontextmanager
    async def _session(self):
        """Open a proxy-aware BLE session and start notifications."""
        device = await self._resolve_device()
        session = printer_lib.PrinterSession()
        try:
            async with BleakClient(device, timeout=15.0) as client:
                await client.start_notify(
                    printer_lib.NOTIFY_CHAR_UUID, session._handler
                )
                try:
                    await asyncio.sleep(0.3)
                    yield client, session
                finally:
                    with suppress(Exception):
                        await client.stop_notify(printer_lib.NOTIFY_CHAR_UUID)
        except Exception as exc:  # noqa: BLE001 - surface BLE failures as HA errors
            if isinstance(exc, HomeAssistantError):
                raise
            raise HomeAssistantError(
                f"Could not connect to printer {self.address}: {exc} — "
                "is it switched on and awake (press its button)?"
            ) from exc

    async def async_refresh_info(self) -> dict[str, Any]:
        async with self.lock:
            async with self._session() as (client, session):
                self.info = await printer_lib.query_info(client, session)
        self.async_update_listeners()
        return self.info

    async def async_set_auto_shutdown(self, minutes: int) -> int:
        async with self.lock:
            async with self._session() as (client, _session):
                await printer_lib.set_auto_shutdown(client, minutes)
        # Verify with a fresh read instead of trusting the write; fall
        # back to the requested value if the printer is gone by then.
        try:
            await self.async_refresh_info()
        except Exception:  # noqa: BLE001 - best effort verification
            self.info["shutdown"] = int(minutes)
            self.async_update_listeners()
        return self.info.get("shutdown", int(minutes))

    async def async_print_template(
        self, name: str, fields: dict[str, Any] | None = None, *,
        density: int | None = None, copies: int = 1, label_mode: bool = False,
    ) -> dict[str, Any]:
        try:
            img = templates_lib.render_template(name, fields)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        return await self.async_print_image(
            img, density=density, copies=copies, label_mode=label_mode
        )

    async def async_print_server_template(
        self, template_id: str, fields: dict[str, Any] | None = None, *,
        density: int | None = None, copies: int = 1,
        label_mode: bool | None = None, preview: bool = False,
    ) -> dict[str, Any]:
        session = aiohttp_client.async_get_clientsession(self.hass)
        try:
            template = await server_templates_lib.fetch_template(session, template_id)
        except Exception as exc:  # noqa: BLE001 - surface fetch failures as HA errors
            raise HomeAssistantError(f"Could not fetch server template {template_id}: {exc}") from exc
        if preview:
            try:
                img = await server_templates_lib.fetch_preview_image(
                    session, template.get("preview_url") or ""
                )
            except Exception as exc:  # noqa: BLE001 - surface fetch failures as HA errors
                raise HomeAssistantError(f"Could not fetch preview for template {template_id}: {exc}") from exc
            img = printer_lib.prepare_image(img)
        else:
            async def _get_bytes(url: str) -> bytes:
                async with session.get(url) as resp:
                    resp.raise_for_status()
                    return await resp.read()

            try:
                img = await server_templates_lib.render_server_template(
                    template, fields, _get_bytes
                )
            except ValueError as exc:
                raise HomeAssistantError(str(exc)) from exc
        # Label mode is opt-in only: a "gap" payload marks label-designed
        # templates, but this printer is fed with continuous roll paper.
        if label_mode is None:
            label_mode = False
        return await self.async_print_image(
            img, density=density, copies=copies, label_mode=label_mode
        )

    async def async_print_image(
        self, img: Image.Image, *, density: int | None = None, copies: int = 1,
        label_mode: bool = False, feed: int = printer_lib.DEFAULT_FEED,
    ) -> dict[str, Any]:
        async with self.lock:
            async with self._session() as (client, _session):
                return await printer_lib.print_image_to_client(
                    client, img, density=density, copies=copies,
                    label_mode=label_mode, feed=feed,
                )

    async def async_print_text(
        self, text: str, *, density: int | None = None, copies: int = 1,
        label_mode: bool = False, font_size: int = 48,
    ) -> None:
        img = printer_lib.create_text_image(text, font_size=font_size)
        await self.async_print_image(
            img, density=density, copies=copies, label_mode=label_mode
        )

    async def async_print_test(self, *, density: int | None = None) -> dict[str, Any]:
        return await self.async_print_image(
            printer_lib.create_test_image(), density=density
        )


async def _async_print_image_service(call: ServiceCall) -> None:
    hass = call.hass
    printer_obj = _printer_for_call(hass, call)
    if call.data.get("image_data"):
        raw = base64.b64decode(call.data["image_data"])
        img = Image.open(io.BytesIO(raw))
    elif call.data.get("url"):
        session = aiohttp_client.async_get_clientsession(hass)
        async with session.get(call.data["url"]) as resp:
            resp.raise_for_status()
            img = Image.open(io.BytesIO(await resp.read()))
    else:
        raise HomeAssistantError("Either 'url' or 'image_data' is required")
    img = printer_lib.prepare_image(
        img, invert=bool(call.data.get("invert", False))
    )
    await printer_obj.async_print_image(
        img,
        density=call.data.get("density"),
        copies=call.data.get("copies", 1),
        label_mode=bool(call.data.get("label", False)),
    )


def _printer_for_call(hass: HomeAssistant, call: ServiceCall) -> DpL1sPrinter:
    address = (call.data.get(CONF_ADDRESS) or "").upper()
    if address:
        for entry_data in hass.data.get(DOMAIN, {}).values():
            if isinstance(entry_data, DpL1sPrinter) and entry_data.address == address:
                return entry_data
        return DpL1sPrinter(hass, address)
    entries = [
        entry_data
        for entry_data in hass.data.get(DOMAIN, {}).values()
        if isinstance(entry_data, DpL1sPrinter)
    ]
    if len(entries) == 1:
        return entries[0]
    raise HomeAssistantError(
        "Specify 'address' when more than one printer is configured"
    )


async def _async_setup_services(hass: HomeAssistant) -> None:
    # async_register replaces any previous registration, so this is safe
    # to run on every setup (including reloads after Marketplace updates).
    hass.services.async_register(
        DOMAIN,
        "print_text",
        lambda call: _handle_print_text(hass, call),
        schema=vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA,
                vol.Required("text"): str,
                vol.Optional("density"): DENSITY_SCHEMA,
                vol.Optional("copies", default=1): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=10)
                ),
                vol.Optional("label", default=False): bool,
                vol.Optional("font_size", default=48): vol.All(
                    vol.Coerce(int), vol.Range(min=16, max=96)
                ),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "print_image",
        _async_print_image_service,
        schema=vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA,
                vol.Optional("url"): str,
                vol.Optional("image_data"): str,
                vol.Optional("density"): DENSITY_SCHEMA,
                vol.Optional("copies", default=1): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=10)
                ),
                vol.Optional("label", default=False): bool,
                vol.Optional("invert", default=False): bool,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        "print_test",
        _handle_print_test,
        schema=vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA,
                vol.Optional("density"): DENSITY_SCHEMA,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "print_template",
        _handle_print_template,
        schema=vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA,
                vol.Required("template"): str,
                vol.Optional("fields", default={}): dict,
                vol.Optional("density"): DENSITY_SCHEMA,
                vol.Optional("copies", default=1): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=10)
                ),
                vol.Optional("label", default=False): bool,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "print_server_template",
        _handle_print_server_template,
        schema=vol.Schema(
            {
                vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA,
                vol.Required("template"): str,
                vol.Optional("fields", default={}): dict,
                vol.Optional("density"): DENSITY_SCHEMA,
                vol.Optional("copies", default=1): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=10)
                ),
                vol.Optional("label"): bool,
                vol.Optional("preview", default=False): bool,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "list_server_templates",
        _handle_list_server_templates,
        schema=vol.Schema(
            {
                vol.Optional("page", default=1): vol.All(vol.Coerce(int), vol.Range(min=1)),
                vol.Optional("per_page", default=20): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=50)
                ),
                vol.Optional("template_id"): str,
                vol.Optional("name"): str,
                vol.Optional("label_kind", default="0"): str,
                vol.Optional("width"): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
                vol.Optional("height"): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
                vol.Optional("categories", default=False): bool,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "list_materials",
        _handle_list_materials,
        schema=vol.Schema(
            {
                vol.Optional("page", default=1): vol.All(vol.Coerce(int), vol.Range(min=1)),
                vol.Optional("per_page", default=24): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=50)
                ),
                vol.Optional("material_id"): str,
                vol.Optional("categories", default=False): bool,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "get_info",
        _handle_get_info,
        schema=vol.Schema({vol.Optional(CONF_ADDRESS): _ADDRESS_SCHEMA}),
        supports_response=SupportsResponse.OPTIONAL,
    )


async def _handle_print_text(hass: HomeAssistant, call: ServiceCall) -> None:
    await _printer_for_call(hass, call).async_print_text(
        call.data["text"],
        density=call.data.get("density"),
        copies=call.data.get("copies", 1),
        label_mode=bool(call.data.get("label", False)),
        font_size=call.data.get("font_size", 48),
    )


async def _handle_print_test(call: ServiceCall) -> dict[str, Any]:
    return await _printer_for_call(call.hass, call).async_print_test(
        density=call.data.get("density")
    )


async def _handle_print_template(call: ServiceCall) -> dict[str, Any]:
    return await _printer_for_call(call.hass, call).async_print_template(
        call.data["template"],
        call.data.get("fields", {}),
        density=call.data.get("density"),
        copies=call.data.get("copies", 1),
        label_mode=bool(call.data.get("label", False)),
    )


async def _handle_print_server_template(call: ServiceCall) -> dict[str, Any]:
    return await _printer_for_call(call.hass, call).async_print_server_template(
        call.data["template"],
        call.data.get("fields", {}),
        density=call.data.get("density"),
        copies=call.data.get("copies", 1),
        label_mode=call.data.get("label"),
        preview=bool(call.data.get("preview", False)),
    )


async def _handle_list_server_templates(call: ServiceCall) -> dict[str, Any]:
    session = aiohttp_client.async_get_clientsession(call.hass)
    try:
        result = await server_templates_lib.fetch_template_list(
            session,
            page=call.data.get("page", 1),
            per_page=call.data.get("per_page", 24),
            template_id=call.data.get("template_id"),
            name=call.data.get("name"),
            label_kind=call.data.get("label_kind", "0"),
            width=call.data.get("width"),
            height=call.data.get("height"),
        )
        if call.data.get("categories"):
            result["categories"] = await server_templates_lib.fetch_categories(
                session, call.data.get("label_kind", "0")
            )
    except Exception as exc:  # noqa: BLE001 - surface fetch failures as HA errors
        raise HomeAssistantError(f"Could not list server templates: {exc}") from exc
    return result


async def _handle_list_materials(call: ServiceCall) -> dict[str, Any]:
    session = aiohttp_client.async_get_clientsession(call.hass)
    try:
        result = await server_templates_lib.fetch_material_list(
            session,
            page=call.data.get("page", 1),
            per_page=call.data.get("per_page", 24),
            material_id=call.data.get("material_id"),
        )
        if call.data.get("categories"):
            result["categories"] = await server_templates_lib.fetch_material_categories(session)
    except Exception as exc:  # noqa: BLE001 - surface fetch failures as HA errors
        raise HomeAssistantError(f"Could not list materials: {exc}") from exc
    return result


async def _handle_get_info(call: ServiceCall) -> dict[str, Any]:
    return await _printer_for_call(call.hass, call).async_refresh_info()


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a DP-L1S printer from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    printer_obj = DpL1sPrinter(hass, entry.data[CONF_ADDRESS])
    hass.data[DOMAIN][entry.entry_id] = printer_obj

    @callback
    def _on_advertisement(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        _change: bluetooth.BluetoothChange,
    ) -> None:
        printer_obj.last_seen = datetime.now()
        printer_obj.async_update_listeners()

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _on_advertisement,
            {"address": printer_obj.address, "connectable": False},
            bluetooth.BluetoothScanningMode.ACTIVE,
        )
    )

    await _async_setup_services(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        # Allow services to be re-registered on the next setup (e.g. after
        # a Marketplace update reloads the integration without a restart).
        hass.data[DOMAIN].pop("_services_registered", None)
    return unload_ok
