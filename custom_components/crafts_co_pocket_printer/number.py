"""Auto-shutdown timeout setting for the DP-L1S thermal pocket printer."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DpL1sPrinter
from .const import CONF_ADDRESS, CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    printer_obj: DpL1sPrinter = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([DpL1sAutoShutdownNumber(printer_obj, entry.data[CONF_NAME])])


class DpL1sAutoShutdownNumber(NumberEntity):
    """Auto-shutdown timeout in minutes (0 = never shut down)."""

    _attr_has_entity_name = True
    _attr_translation_key = "auto_shutdown"
    _attr_mode = NumberMode.SLIDER
    _attr_min_value = 0
    _attr_max_value = 480
    _attr_step = 1
    _attr_native_unit_of_measurement = "min"

    def __init__(self, printer_obj: DpL1sPrinter, name: str) -> None:
        self._printer = printer_obj
        self._attr_unique_id = f"{printer_obj.address}_auto_shutdown"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, printer_obj.address)},
            "manufacturer": "Xiamen Print Future Technology",
            "model": printer_obj.info.get("model") or "DP-L1S",
            "name": name,
        }
        self.async_register = printer_obj.async_add_listener(self._handle_update)

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        self._unregister = self.async_register

    async def async_will_remove_from_hass(self) -> None:
        self._unregister()

    @property
    def native_value(self) -> int | None:
        return self._printer.info.get("shutdown")

    @property
    def available(self) -> bool:
        return self._printer.info.get("shutdown") is not None

    async def async_set_native_value(self, value: float) -> None:
        await self._printer.async_set_auto_shutdown(int(value))
