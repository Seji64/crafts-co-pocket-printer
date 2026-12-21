"""Buttons for the DP-L1S thermal pocket printer."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DpL1sPrinter
from .const import CONF_ADDRESS, CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    printer_obj: DpL1sPrinter = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            DpL1sPrintTestButton(printer_obj, entry.data[CONF_NAME]),
            DpL1sRefreshButton(printer_obj, entry.data[CONF_NAME]),
        ]
    )


class _BaseButton(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, printer_obj: DpL1sPrinter, name: str) -> None:
        self._printer = printer_obj
        self._attr_unique_id = f"{printer_obj.address}_{self._attr_translation_key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, printer_obj.address)},
            "manufacturer": "Xiamen Print Future Technology",
            "model": printer_obj.info.get("model") or "DP-L1S",
            "name": name,
        }


class DpL1sPrintTestButton(_BaseButton):
    _attr_translation_key = "print_test"

    async def async_press(self) -> None:
        await self._printer.async_print_test()


class DpL1sRefreshButton(_BaseButton):
    _attr_translation_key = "refresh_info"

    async def async_press(self) -> None:
        await self._printer.async_refresh_info()
