"""Einstiegspunkt der KEBA P40 REST API Integration für Home Assistant."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import (
    DEFAULT_PV_BOOST_DURATION,
    DOMAIN,
    MAX_CURRENT_LIMIT_22KW,
    MIN_CURRENT_MA,
    PLATFORMS,
    SERVICE_PAUSE_CHARGING,
    SERVICE_PV_BOOST,
    SERVICE_RESUME_CHARGING,
    SERVICE_START_CHARGING,
    SERVICE_STOP_CHARGING,
    SERVICE_UNLOCK_CONNECTOR,
)
from .coordinator import KebaP40Coordinator
from .migrations import async_run_migrations

SERVICE_SCHEMA_BASE = vol.Schema(
    {
        vol.Optional("entry_id"): cv.string,
    }
)

SERVICE_SCHEMA_START = SERVICE_SCHEMA_BASE.extend(
    {
        vol.Optional("rfid_tag"): cv.string,
    }
)

SERVICE_SCHEMA_RESUME = SERVICE_SCHEMA_BASE.extend(
    {
        vol.Optional("current_ma"): vol.All(
            int, vol.Range(min=MIN_CURRENT_MA, max=MAX_CURRENT_LIMIT_22KW)
        ),
    }
)

SERVICE_SCHEMA_BOOST = SERVICE_SCHEMA_BASE.extend(
    {
        vol.Optional("duration", default=DEFAULT_PV_BOOST_DURATION): vol.All(
            int, vol.Range(min=0, max=43200)
        ),
    }
)


def _resolve_coordinator(hass: HomeAssistant, entry_id: str | None) -> KebaP40Coordinator:
    """Findet den passenden Coordinator anhand entry_id oder nimmt den ersten aktiven."""
    entries: dict[str, KebaP40Coordinator] = hass.data.get(DOMAIN, {})
    if not entries:
        raise HomeAssistantError("Keine aktive KEBA P40 Wallbox konfiguriert")
    if entry_id:
        if entry_id not in entries:
            raise HomeAssistantError(f"KEBA P40 Config Entry '{entry_id}' nicht gefunden")
        return entries[entry_id]
    return next(iter(entries.values()))


def _async_register_services(hass: HomeAssistant) -> None:
    """Registriert die Domain-Services einmalig in Home Assistant."""
    if hass.services.has_service(DOMAIN, SERVICE_START_CHARGING):
        return

    async def _handle_start(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.start_charging(rfid_tag=call.data.get("rfid_tag"))

    async def _handle_stop(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.stop_charging()

    async def _handle_pause(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.pause_charging()

    async def _handle_resume(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.resume_charging(target_ma=call.data.get("current_ma"))

    async def _handle_boost(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.start_pv_boost(duration_seconds=call.data["duration"])

    async def _handle_unlock(call: ServiceCall) -> None:
        coordinator = _resolve_coordinator(hass, call.data.get("entry_id"))
        await coordinator.unlock_connector()

    hass.services.async_register(
        DOMAIN, SERVICE_START_CHARGING, _handle_start, schema=SERVICE_SCHEMA_START
    )
    hass.services.async_register(
        DOMAIN, SERVICE_STOP_CHARGING, _handle_stop, schema=SERVICE_SCHEMA_BASE
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PAUSE_CHARGING, _handle_pause, schema=SERVICE_SCHEMA_BASE
    )
    hass.services.async_register(
        DOMAIN, SERVICE_RESUME_CHARGING, _handle_resume, schema=SERVICE_SCHEMA_RESUME
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PV_BOOST, _handle_boost, schema=SERVICE_SCHEMA_BOOST
    )
    hass.services.async_register(
        DOMAIN, SERVICE_UNLOCK_CONNECTOR, _handle_unlock, schema=SERVICE_SCHEMA_BASE
    )


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Initialisiert die Domain und registriert die Wallbox-Services."""
    _async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Richtet einen KEBA P40 Config Entry ein."""
    _async_register_services(hass)
    async_run_migrations(hass, entry)

    coordinator = KebaP40Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Lädt den Config Entry bei Optionsänderungen sauber neu."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Entlädt alle Plattformen und bereinigt Timer."""
    coordinator: KebaP40Coordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        coordinator.async_cleanup()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
