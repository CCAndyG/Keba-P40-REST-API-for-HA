"""Text-Entität für benutzerdefinierte RFID-Tag-IDs beim KEBA P40 Ladestart."""

from __future__ import annotations

from typing import Any

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import KebaP40Coordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Registriert das Freitextfeld für manuelle RFID-Tags."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([KebaCustomRfidText(coordinator, entry)])


class KebaCustomRfidText(
    CoordinatorEntity[KebaP40Coordinator], RestoreEntity, TextEntity
):
    """Freitextfeld für eine manuelle RFID-Tag-ID beim Ladestart."""

    _attr_native_max = 64

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_custom_rfid"
        self._attr_name = "Wallbox Benutzerdefinierte RFID-ID"
        self._value: str = ""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state and last_state.state not in ("unknown", "unavailable", None):
            self._value = last_state.state.strip()
            self.coordinator.custom_rfid_tag = self._value or None

    @property
    def native_value(self) -> str:
        return self._value

    async def async_set_value(self, value: str) -> None:
        clean = value.strip()
        self._value = clean
        self.coordinator.custom_rfid_tag = clean or None
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return super().available

    @property
    def device_info(self) -> dict[str, Any]:
        return {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
