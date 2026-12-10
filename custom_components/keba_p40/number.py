"""Steuerung von Ladestrom (inkl. 0 mA Pause) und LED-Helligkeit der KEBA P40."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PAUSE_CURRENT_MA
from .coordinator import KebaP40Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Registriert Strom- und LED-Helligkeitsregler."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            KebaMaxCurrentNumber(coordinator, entry),
            KebaLedBrightnessNumber(coordinator, entry),
        ]
    )


class KebaMaxCurrentNumber(CoordinatorEntity[KebaP40Coordinator], NumberEntity):
    """Number-Entity zum Einstellen von max_available_current (0–32000 mA)."""

    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = float(PAUSE_CURRENT_MA)
    _attr_native_step = 500
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.MILLIAMPERE

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_max_current"
        self._attr_name = "Wallbox Maximalstrom"

    @property
    def configs(self) -> list[dict[str, Any]]:
        data = self.coordinator.data or {}
        return data.get("configs") or []

    @property
    def native_max_value(self) -> float:
        wallboxes = (self.coordinator.data or {}).get("wallboxes") or []
        if wallboxes:
            hw_max = wallboxes[0].get("maxCurrent")
            if isinstance(hw_max, (int, float)) and hw_max >= 6000:
                return float(max(hw_max, self.coordinator.max_current_limit))
        return float(self.coordinator.max_current_limit)

    @property
    def native_value(self) -> float | None:
        val = self.coordinator.get_current_limit_ma()
        return float(val) if val is not None else None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.set_max_current(int(value))

    @property
    def available(self) -> bool:
        return super().available and bool(self.configs)

    @property
    def device_info(self) -> dict[str, Any]:
        return {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }


class KebaLedBrightnessNumber(CoordinatorEntity[KebaP40Coordinator], NumberEntity):
    """Regelt die Wallbox-LED-Helligkeit (0–100 %) über /v2/configs/hmi."""

    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = 0.0
    _attr_native_max_value = 100.0
    _attr_native_step = 5.0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_led_brightness"
        self._attr_name = "Wallbox LED-Helligkeit"

    @property
    def native_value(self) -> float | None:
        raw = self.coordinator.get_hmi_value("hmi_light_intensity")
        try:
            return float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.set_hmi_brightness(int(value))

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.get_hmi_value("hmi_light_intensity") is not None

    @property
    def device_info(self) -> dict[str, Any]:
        return {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
