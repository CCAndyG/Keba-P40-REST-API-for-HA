"""Schalter-Entitäten für PV-Modus und dauerhafte Steckerverriegelung."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
    """Registriert die Schalter-Entitäten für die KEBA P40."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            KebaPvChargingSwitch(coordinator, entry),
            KebaPermanentLockSwitch(coordinator, entry),
        ]
    )


class BaseKebaSwitch(CoordinatorEntity[KebaP40Coordinator], SwitchEntity):
    """Basisklasse für KEBA P40 Schalter."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry

    @property
    def wb(self) -> dict[str, Any]:
        wallboxes = (self.coordinator.data or {}).get("wallboxes") or []
        return wallboxes[0] if wallboxes else {}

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


class KebaPvChargingSwitch(BaseKebaSwitch):
    """Aktiviert oder deaktiviert das integrierte PV-Überschussladen (pv_enable)."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_pv_enable"
        self._attr_name = "Wallbox PV-Überschussladen"

    @property
    def is_on(self) -> bool | None:
        raw = self.coordinator.get_lmgmt_value("pv_enable")
        if raw is None:
            return None
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("true", "1", "yes", "on")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.get_lmgmt_value("pv_enable") is not None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.set_pv_enable(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.set_pv_enable(False)


class KebaPermanentLockSwitch(BaseKebaSwitch):
    """Schaltet die dauerhafte Kabelverriegelung der Wallbox."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_permanently_locked"
        self._attr_name = "Wallbox Kabel dauerhaft verriegeln"

    @property
    def is_on(self) -> bool | None:
        if not self.wb:
            return None
        return bool(self.wb.get("permanentlyLocked", False))

    @property
    def available(self) -> bool:
        return super().available and bool(self.wb)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.set_permanently_locked(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.set_permanently_locked(False)
