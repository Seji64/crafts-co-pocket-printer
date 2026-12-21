"""Sensors for the DP-L1S thermal pocket printer."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DpL1sPrinter
from .const import CONF_ADDRESS, CONF_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    printer_obj: DpL1sPrinter = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            DpL1sBatterySensor(printer_obj, entry.data[CONF_NAME], refresh_on_add=True),
            DpL1sModelSensor(printer_obj, entry.data[CONF_NAME]),
            DpL1sFirmwareSensor(printer_obj, entry.data[CONF_NAME]),
            DpL1sSerialSensor(printer_obj, entry.data[CONF_NAME]),
        ]
    )


class _BaseSensor(SensorEntity):
    _attr_has_entity_name = True

    def __init__(
        self, printer_obj: DpL1sPrinter, name: str, refresh_on_add: bool = False
    ) -> None:
        self._printer = printer_obj
        self._refresh_on_add = refresh_on_add
        self._attr_unique_id = f"{printer_obj.address}_{self._attr_translation_key}"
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
        if not self._refresh_on_add:
            return
        # Best effort: populate once, without failing setup if printer is off.
        try:
            await self._printer.async_refresh_info()
        except Exception:  # noqa: BLE001 - printer may be powered off
            pass

    async def async_will_remove_from_hass(self) -> None:
        self._unregister()


class DpL1sBatterySensor(_BaseSensor):
    _attr_translation_key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = "%"

    @property
    def native_value(self) -> int | None:
        return self._printer.info.get("battery")

    @property
    def available(self) -> bool:
        return self._printer.info.get("battery") is not None


class DpL1sModelSensor(_BaseSensor):
    _attr_translation_key = "model"

    @property
    def native_value(self) -> str | None:
        return self._printer.info.get("model")

    @property
    def available(self) -> bool:
        return self._printer.info.get("model") is not None


class DpL1sFirmwareSensor(_BaseSensor):
    _attr_translation_key = "firmware"

    @property
    def native_value(self) -> str | None:
        return self._printer.info.get("version")

    @property
    def available(self) -> bool:
        return self._printer.info.get("version") is not None


class DpL1sSerialSensor(_BaseSensor):
    _attr_translation_key = "serial"

    @property
    def native_value(self) -> str | None:
        return self._printer.info.get("serial")

    @property
    def available(self) -> bool:
        return self._printer.info.get("serial") is not None
