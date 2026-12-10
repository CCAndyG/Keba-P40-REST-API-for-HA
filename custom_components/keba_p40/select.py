"""Phasenumschaltung und RFID-Token-Auswahl für die KEBA P40 Wallbox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import KebaP40Coordinator

OPTION_1_PHASE = "1-phasig"
OPTION_3_PHASE = "3-phasig"
OPTION_NO_RFID = "Ohne RFID"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Registriert Phasen- und RFID-Select-Steuerelemente."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            KebaPhaseSelect(coordinator, entry),
            KebaRfidSelect(coordinator, entry),
        ]
    )


class KebaPhaseSelect(CoordinatorEntity[KebaP40Coordinator], SelectEntity):
    """Auswahl zwischen 1-phasigem und 3-phasigem Laden (wie in v1.2.3)."""

    _attr_options = [OPTION_1_PHASE, OPTION_3_PHASE]

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_phase_select"
        self._attr_name = "Wallbox Phasen"
        # Wir starten standardmäßig mit der Anzeige "3-phasig"
        self._current_displayed_option: str = OPTION_3_PHASE

    @property
    def wallbox(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        wallboxes = data.get("wallboxes") or []
        return wallboxes[0] if wallboxes else {}

    @property
    def current_option(self) -> str:
        # Zeigt immer den lokal gespeicherten Zustand an
        return self._current_displayed_option

    async def async_select_option(self, option: str) -> None:
        # Erzwingt das Senden, selbst wenn die Option optisch bereits ausgewählt war
        if option == OPTION_1_PHASE:
            await self.coordinator.set_phases(1)
        elif option == OPTION_3_PHASE:
            await self.coordinator.set_phases(3)
        else:
            return

        # Zustand für die Anzeige aktualisieren
        self._current_displayed_option = option
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def device_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
        serial = self.wallbox.get("serialNumber")
        if serial:
            info["serial_number"] = str(serial)
        return info

    @property
    def current_option(self) -> str:
        detected = self._detect_phases_from_telemetry()
        if detected is not None:
            self._fallback_option = detected
            return detected
        return self._fallback_option

    async def async_select_option(self, option: str) -> None:
        if option == OPTION_1_PHASE:
            await self.coordinator.set_phases(1)
        elif option == OPTION_3_PHASE:
            await self.coordinator.set_phases(3)
        else:
            return

        self._fallback_option = option
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return super().available and bool(self.wallbox)

    @property
    def device_info(self) -> dict[str, Any]:
        info: dict[str, Any] = {
            "identifiers": {(DOMAIN, self.entry.entry_id)},
            "name": "KEBA P40 Wallbox",
            "manufacturer": "KEBA",
            "model": "KeContact P40",
        }
        serial = self.wallbox.get("serialNumber")
        if serial:
            info["serial_number"] = str(serial)
        return info


class KebaRfidSelect(
    CoordinatorEntity[KebaP40Coordinator], RestoreEntity, SelectEntity
):
    """Auswahl eines freigeschalteten RFID-Tokens aus /v2/rfids für den Ladestart."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_rfid_select"
        self._attr_name = "Wallbox RFID-Token"
        self._selected_label: str = OPTION_NO_RFID

    def _token_map(self) -> dict[str, str]:
        """Mappt Anzeigelabels ('Name (ID)' inkl. Privat/Dienstwagen) auf die echte RFID-ID."""
        mapping: dict[str, str] = {}
        seen_ids: set[str] = set()

        for token in (self.coordinator.data or {}).get("rfids") or []:
            token_id = str(token.get("id") or "").strip()
            if not token_id or token_id in seen_ids:
                continue
            seen_ids.add(token_id)
            label = self.coordinator.get_rfid_label(token_id) or token_id
            mapping[label] = token_id

        for token_id in self.coordinator.rfid_names:
            if not token_id or token_id in seen_ids:
                continue
            seen_ids.add(token_id)
            label = self.coordinator.get_rfid_label(token_id) or token_id
            mapping[label] = token_id

        return mapping

    @property
    def options(self) -> list[str]:
        opts = [OPTION_NO_RFID, *self._token_map().keys()]
        current = self.current_option
        if current not in opts:
            opts.append(current)
        return opts

    @property
    def current_option(self) -> str:
        active_id = self.coordinator.selected_rfid_tag
        if not active_id:
            return self._selected_label if self._selected_label == OPTION_NO_RFID else OPTION_NO_RFID
        return self.coordinator.get_rfid_label(active_id) or active_id

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state and last_state.state and last_state.state not in (
            "unknown",
            "unavailable",
        ):
            self._apply_selection(last_state.state)

    def _apply_selection(self, option: str) -> None:
        if option == OPTION_NO_RFID:
            self._selected_label = OPTION_NO_RFID
            self.coordinator.selected_rfid_tag = None
            return
        token_map = self._token_map()
        if option in token_map:
            self.coordinator.selected_rfid_tag = token_map[option]
        elif option.endswith(")") and "(" in option:
            self.coordinator.selected_rfid_tag = option.rsplit("(", 1)[-1].rstrip(")")
        else:
            self.coordinator.selected_rfid_tag = option
        self._selected_label = self.coordinator.get_rfid_label(
            self.coordinator.selected_rfid_tag
        ) or option

    async def async_select_option(self, option: str) -> None:
        self._apply_selection(option)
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
