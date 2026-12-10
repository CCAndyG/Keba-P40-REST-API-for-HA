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


class KebaPhaseSelect(
    CoordinatorEntity[KebaP40Coordinator], RestoreEntity, SelectEntity
):
    """Auswahl zwischen 1-phasigem und 3-phasigem Laden."""

    _attr_options = [OPTION_1_PHASE, OPTION_3_PHASE]

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_phase_select"
        self._attr_name = "Wallbox Phasen"
        self._fallback_option: str = OPTION_3_PHASE

    async def async_added_to_hass(self) -> None:
        """Stellt die zuletzt gewählte Phasen-Option nach HA-Neustart wieder her."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state and last_state.state in self._attr_options:
            self._fallback_option = last_state.state

    @property
    def wallbox(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        wallboxes = data.get("wallboxes") or []
        return wallboxes[0] if wallboxes else {}

    def _detect_phases_from_telemetry(self) -> str | None:
        """Liest phaseUsed (OpenAPI v2Phase) oder L1/L2/L3-Phasenströme aus."""
        phase_used = str(self.wallbox.get("phaseUsed") or "").upper()
        if phase_used in ("L1", "L2", "L3"):
            return OPTION_1_PHASE
        if "_" in phase_used:
            return OPTION_3_PHASE

        state = str(self.wallbox.get("state") or "").upper()
        if state != "CHARGING":
            return None

        lines = (self.wallbox.get("meter") or {}).get("lines") or []
        currents = {
            line.get("socketPhase"): float(line.get("current") or 0)
            for line in lines
        }
        i_l1 = currents.get("L1", 0.0)
        i_l2 = currents.get("L2", 0.0)
        i_l3 = currents.get("L3", 0.0)

        if i_l1 > 500 and i_l2 < 100 and i_l3 < 100:
            return OPTION_1_PHASE
        if i_l1 > 500 and (i_l2 > 500 or i_l3 > 500):
            return OPTION_3_PHASE
        return None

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
