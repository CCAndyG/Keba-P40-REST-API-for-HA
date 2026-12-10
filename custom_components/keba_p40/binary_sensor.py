"""Binärsensoren für die KEBA P40 Wallbox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import KebaP40Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Registriert die Binärsensoren der KEBA P40."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            KebaPlugSensor(coordinator, entry),
            KebaChargingBinarySensor(coordinator, entry),
            KebaSessionActiveSensor(coordinator, entry),
            KebaX2InputSensor(coordinator, entry),
            KebaConnectivitySensor(coordinator, entry),
        ]
    )


class BaseBinarySensor(CoordinatorEntity[KebaP40Coordinator], BinarySensorEntity):
    """Basisklasse für KEBA P40 Binärsensoren."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry

    @property
    def wb(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        wallboxes = data.get("wallboxes") or []
        return wallboxes[0] if wallboxes else {}

    @property
    def available(self) -> bool:
        return super().available and bool(self.wb)

    @property
    def device_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
        serial = self.wb.get("serialNumber")
        if serial:
            info["serial_number"] = str(serial)
        return info


class KebaPlugSensor(BaseBinarySensor):
    _attr_device_class = BinarySensorDeviceClass.PLUG

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_plug"
        self._attr_name = "Fahrzeug verbunden"

    @property
    def is_on(self) -> bool:
        return bool(self.wb.get("vehiclePlugged", False))


class KebaChargingBinarySensor(BaseBinarySensor):
    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_charging"
        self._attr_name = "Wallbox lädt"

    @property
    def is_on(self) -> bool:
        state = str(self.wb.get("state") or "").upper()
        power_mw = (self.wb.get("meter") or {}).get("totalActivePower") or 0
        return state == "CHARGING" or power_mw > 50_000


class KebaSessionActiveSensor(BaseBinarySensor):
    """Meldet, ob aktuell eine offene Ladesitzung (auch während 0-mA-Pause) besteht."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_session_active"
        self._attr_name = "Ladesitzung aktiv"

    @property
    def is_on(self) -> bool:
        return bool(self.wb.get("sessionActive", False))


class KebaX2InputSensor(BaseBinarySensor):
    """Diagnose-Sensor für den Hardware-Freigabeeingang X2."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_x2_active"
        self._attr_name = "Wallbox X2-Kontakt aktiv"

    @property
    def is_on(self) -> bool:
        return bool(self.wb.get("x2active", False))


class KebaConnectivitySensor(BaseBinarySensor):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_connectivity"
        self._attr_name = "Wallbox API erreichbar"

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success and bool(self.wb)
