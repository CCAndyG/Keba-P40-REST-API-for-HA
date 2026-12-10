"""Button-Entitäten für Lade-Steuerung, 0-mA-Pause, Entriegelung und PV-Boost."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_PV_BOOST_DURATION, DOMAIN
from .coordinator import KebaP40Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Registriert alle Aktions-Buttons für die KEBA P40."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            KebaStartChargingButton(coordinator, entry),
            KebaStopChargingButton(coordinator, entry),
            KebaPauseChargingButton(coordinator, entry),
            KebaResumeChargingButton(coordinator, entry),
            KebaUnlockButton(coordinator, entry),
            KebaPvBoostButton(coordinator, entry),
        ]
    )


class BaseKebaButton(CoordinatorEntity[KebaP40Coordinator], ButtonEntity):
    """Basisklasse für KEBA P40 Aktions-Buttons."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry

    @property
    def wallboxes(self) -> list[dict[str, Any]]:
        data = self.coordinator.data or {}
        return data.get("wallboxes") or []

    @property
    def serial(self) -> str | None:
        if not self.wallboxes:
            return None
        return self.wallboxes[0].get("serialNumber")

    @property
    def available(self) -> bool:
        return super().available and bool(self.serial)

    @property
    def device_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
        if self.serial:
            info["serial_number"] = str(self.serial)
        return info


class KebaStartChargingButton(BaseKebaButton):
    _attr_name = "Laden starten"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_start_charging"

    async def async_press(self) -> None:
        if self.serial:
            await self.coordinator.start_charging()


class KebaStopChargingButton(BaseKebaButton):
    _attr_name = "Laden stoppen"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_stop_charging"

    async def async_press(self) -> None:
        if self.serial:
            await self.coordinator.stop_charging()


class KebaPauseChargingButton(BaseKebaButton):
    """Unterbricht die Ladung durch Setzen von max_available_current auf 0 mA."""

    _attr_name = "Ladung unterbrechen (0 mA)"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_pause_charging"

    async def async_press(self) -> None:
        await self.coordinator.pause_charging()


class KebaResumeChargingButton(BaseKebaButton):
    """Hebt die 0-mA-Ladepause auf und stellt den vorigen Stromwert wieder her."""

    _attr_name = "Ladung fortsetzen"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_resume_charging"

    async def async_press(self) -> None:
        await self.coordinator.resume_charging()


class KebaUnlockButton(BaseKebaButton):
    """Entriegelt den Typ-2-Stecker über /v2/wallboxes/{serial}/unlock."""

    _attr_name = "Stecker entriegeln"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_unlock_connector"

    async def async_press(self) -> None:
        if self.serial:
            await self.coordinator.unlock_connector()


class KebaPvBoostButton(BaseKebaButton):
    """Aktiviert den KEBA PV-Boost für 30 Minuten."""

    _attr_name = "PV-Boost starten (30 min)"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_pv_boost"

    async def async_press(self) -> None:
        await self.coordinator.start_pv_boost(DEFAULT_PV_BOOST_DURATION)
