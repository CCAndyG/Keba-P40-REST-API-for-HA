"""Adaptiver DataUpdateCoordinator für die KEBA P40 Integration."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import KebaApiError, KebaAuthError, KebaConnectionError, KebaP40ApiClient
from .const import (
    ACTIVE_CHARGING_STATES,
    CONF_DEFAULT_RFID,
    CONF_MAX_CURRENT_LIMIT,
    CONF_PORT,
    CONF_REQUEST_TIMEOUT,
    CONF_RFID_NAMES,
    CONF_SCAN_INTERVAL_ACTIVE,
    CONF_SCAN_INTERVAL_IDLE,
    DEFAULT_BURST_DURATION,
    DEFAULT_BURST_INTERVAL,
    DEFAULT_MAX_CURRENT_LIMIT,
    DEFAULT_PORT,
    DEFAULT_PV_BOOST_DURATION,
    DEFAULT_REQUEST_TIMEOUT,
    DEFAULT_SCAN_INTERVAL_ACTIVE,
    DEFAULT_SCAN_INTERVAL_CONNECTED,
    DEFAULT_SCAN_INTERVAL_IDLE,
    DOMAIN,
    MIN_CURRENT_MA,
    PAUSE_CURRENT_MA,
)

_LOGGER = logging.getLogger(__name__)


def parse_rfid_names(raw: str | dict[str, Any] | None) -> dict[str, str]:
    """Parst Zuordnungen wie 'A2D80F8E=Dienstwagen BMW i4, F91C4201=Privat VW ID.3'."""
    if not raw:
        return {}
    if isinstance(raw, dict):
        return {
            str(k).strip(): str(v).strip()
            for k, v in raw.items()
            if str(k).strip() and str(v).strip()
        }
    mapping: dict[str, str] = {}
    normalized = str(raw).replace(";", "\n").replace(",", "\n")
    for line in normalized.splitlines():
        entry = line.strip()
        if not entry:
            continue
        sep = "=" if "=" in entry else (":" if ":" in entry else None)
        if sep is None:
            continue
        token_id, label = entry.split(sep, 1)
        clean_id = token_id.strip()
        clean_label = label.strip()
        if clean_id and clean_label:
            mapping[clean_id] = clean_label
    return mapping


class KebaP40Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Koordiniert Echtzeit-Updates und Steuerbefehle für die KEBA P40."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._command_lock = asyncio.Lock()
        self._burst_until: float = 0.0
        self._follow_up_unsub: Any = None
        self.consecutive_failures: int = 0
        self.last_error: str | None = None

        self.selected_rfid_tag: str | None = None
        self.custom_rfid_tag: str | None = None
        self._saved_resume_current_ma: int | None = None

        session = async_get_clientsession(hass, verify_ssl=False)
        self.api = KebaP40ApiClient(
            session=session,
            host=entry.data[CONF_HOST],
            username=entry.data[CONF_USERNAME],
            password=entry.data[CONF_PASSWORD],
            port=self.port,
            request_timeout=self.request_timeout,
        )

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=self.scan_interval_idle),
        )

    @property
    def port(self) -> int:
        return int(
            self.entry.options.get(
                CONF_PORT, self.entry.data.get(CONF_PORT, DEFAULT_PORT)
            )
        )

    @property
    def request_timeout(self) -> float:
        return float(
            self.entry.options.get(CONF_REQUEST_TIMEOUT, DEFAULT_REQUEST_TIMEOUT)
        )

    @property
    def scan_interval_active(self) -> int:
        return int(
            self.entry.options.get(
                CONF_SCAN_INTERVAL_ACTIVE, DEFAULT_SCAN_INTERVAL_ACTIVE
            )
        )

    @property
    def scan_interval_idle(self) -> int:
        return int(
            self.entry.options.get(
                CONF_SCAN_INTERVAL_IDLE, DEFAULT_SCAN_INTERVAL_IDLE
            )
        )

    @property
    def max_current_limit(self) -> int:
        return int(
            self.entry.options.get(
                CONF_MAX_CURRENT_LIMIT, DEFAULT_MAX_CURRENT_LIMIT
            )
        )

    @property
    def default_rfid(self) -> str | None:
        raw = self.entry.options.get(CONF_DEFAULT_RFID)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        return None

    @property
    def rfid_names(self) -> dict[str, str]:
        """Liefert das kombinierte Mapping RFID-ID -> Fahrzeug-/Kategoriename."""
        mapping: dict[str, str] = {}
        for token in (self.data or {}).get("rfids") or []:
            token_id = str(token.get("id") or "").strip()
            token_name = str(token.get("name") or "").strip()
            if token_id and token_name:
                mapping[token_id] = token_name
        # Lokale Home-Assistant-Namen ergänzen oder überschreiben Wallbox-Namen
        local_map = parse_rfid_names(self.entry.options.get(CONF_RFID_NAMES))
        mapping.update(local_map)
        return mapping

    def get_rfid_display_name(self, token_id: str | None) -> str | None:
        """Gibt den hinterlegten Klartextnamen (z. B. 'Dienstwagen BMW i4') zurück."""
        if not token_id:
            return None
        clean = str(token_id).strip()
        if not clean:
            return None
        return self.rfid_names.get(clean)

    def get_rfid_label(self, token_id: str | None) -> str | None:
        """Formatiert 'Name (ID)' falls benannt, sonst nur 'ID'."""
        if not token_id:
            return None
        clean = str(token_id).strip()
        name = self.get_rfid_display_name(clean)
        return f"{name} ({clean})" if name else clean

    @property
    def current_polling_seconds(self) -> int:
        if self.update_interval is None:
            return self.scan_interval_idle
        return int(self.update_interval.total_seconds())

    def resolve_rfid_tag(self, explicit_rfid: str | None = None) -> str | None:
        """Löst das zu sendende RFID-Token anhand der Prioritätenliste auf."""
        for candidate in (
            explicit_rfid,
            self.custom_rfid_tag,
            self.selected_rfid_tag,
            self.default_rfid,
        ):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None

    def get_lmgmt_value(self, key: str) -> Any:
        """Liest einen Konfigurationswert aus /v2/configs/lmgmt."""
        for item in (self.data or {}).get("configs") or []:
            if item.get("key") == key:
                return item.get("value")
        return None

    def get_hmi_value(self, key: str) -> Any:
        """Liest einen Konfigurationswert aus /v2/configs/hmi."""
        for item in (self.data or {}).get("hmi") or []:
            if item.get("key") == key:
                return item.get("value")
        return None

    def get_current_limit_ma(self) -> int | None:
        """Gibt das aktuell aktive max_available_current in mA zurück."""
        raw = self.get_lmgmt_value("max_available_current")
        try:
            return int(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    def get_latest_session(self) -> dict[str, Any]:
        """Liefert die neueste Ladesession passend zur Wallbox-Seriennummer."""
        sessions = (self.data or {}).get("sessions") or []
        if not sessions:
            return {}
        wallboxes = (self.data or {}).get("wallboxes") or []
        serial = str(wallboxes[0].get("serialNumber")) if wallboxes else None
        if serial:
            for session in sessions:
                if str(session.get("wallboxSerialNumber")) == serial:
                    return session
        return sessions[0]

    def _calculate_next_interval(self, data: dict[str, Any]) -> timedelta:
        """Berechnet das optimale Polling-Intervall abhängig vom Ladezustand."""
        now = time.monotonic()
        if now < self._burst_until:
            return timedelta(seconds=DEFAULT_BURST_INTERVAL)

        wallboxes = data.get("wallboxes") or []
        if not wallboxes:
            return timedelta(seconds=self.scan_interval_idle)

        wb = wallboxes[0]
        state = str(wb.get("state") or "").upper()
        meter = wb.get("meter") or {}
        active_power_mw = meter.get("totalActivePower") or 0
        vehicle_plugged = bool(wb.get("vehiclePlugged"))

        if state in ACTIVE_CHARGING_STATES or active_power_mw > 50_000:
            return timedelta(seconds=self.scan_interval_active)

        if vehicle_plugged:
            connected_interval = min(
                self.scan_interval_idle,
                max(self.scan_interval_active * 2, DEFAULT_SCAN_INTERVAL_CONNECTED),
            )
            return timedelta(seconds=connected_interval)

        return timedelta(seconds=self.scan_interval_idle)

    async def _async_update_data(self) -> dict[str, Any]:
        """Ruft aktuelle Wallbox-Daten ab und passt das Polling-Intervall an."""
        try:
            data = await self.api.async_fetch_all_data(self.data)
        except KebaAuthError as err:
            self.consecutive_failures += 1
            self.last_error = str(err)
            raise ConfigEntryAuthFailed(
                "KEBA P40 Anmeldung fehlgeschlagen. Zugangsdaten prüfen."
            ) from err
        except (KebaConnectionError, KebaApiError) as err:
            self.consecutive_failures += 1
            self.last_error = str(err)
            self.update_interval = timedelta(
                seconds=max(self.scan_interval_active, 10)
            )
            raise UpdateFailed(f"KEBA P40 Update fehlgeschlagen: {err}") from err

        self.consecutive_failures = 0
        self.last_error = None

        # Merke den letzten nicht-null Stromwert für sauberes Fortsetzen nach 0-mA-Pause
        for item in data.get("configs") or []:
            if item.get("key") == "max_available_current":
                try:
                    val = int(item.get("value"))
                    if val >= MIN_CURRENT_MA:
                        self._saved_resume_current_ma = val
                except (TypeError, ValueError):
                    pass
                break

        next_interval = self._calculate_next_interval(data)
        if self.update_interval != next_interval:
            _LOGGER.debug(
                "Passe Polling-Intervall dynamisch an: %ss -> %ss",
                self.current_polling_seconds,
                int(next_interval.total_seconds()),
            )
            self.update_interval = next_interval

        meta = data.setdefault("meta", {})
        meta["polling_interval_s"] = int(next_interval.total_seconds())
        meta["burst_active"] = time.monotonic() < self._burst_until
        return data

    def _activate_burst(self, duration: int = DEFAULT_BURST_DURATION) -> None:
        """Aktiviert kurzzeitiges 2s-Echtzeit-Polling nach einem Steuerbefehl."""
        self._burst_until = max(self._burst_until, time.monotonic() + duration)
        self.update_interval = timedelta(seconds=DEFAULT_BURST_INTERVAL)

        if self._follow_up_unsub is not None:
            self._follow_up_unsub()
            self._follow_up_unsub = None

        @callback
        def _schedule_followup(_now: Any) -> None:
            self._follow_up_unsub = None
            self.hass.async_create_task(self.async_request_refresh())

        self._follow_up_unsub = async_call_later(self.hass, 1.5, _schedule_followup)

    def async_cleanup(self) -> None:
        """Bereinigt geplante Follow-up-Timer beim Entladen."""
        if self._follow_up_unsub is not None:
            self._follow_up_unsub()
            self._follow_up_unsub = None

    def _get_primary_serial(self) -> str:
        wallboxes = (self.data or {}).get("wallboxes") or []
        if not wallboxes or not wallboxes[0].get("serialNumber"):
            raise HomeAssistantError("Keine KEBA P40 Wallbox-Seriennummer verfügbar")
        return str(wallboxes[0]["serialNumber"])

    async def set_phases(self, phases: int) -> None:
        """Schaltet die Ladephasen (1 oder 3) um und aktiviert Echtzeit-Burst."""
        async with self._command_lock:
            serial = self._get_primary_serial()
            try:
                await self.api.async_set_phases(serial, phases)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Phasenumschaltung fehlgeschlagen: {err}"
                ) from err
            self._activate_burst()
            await self.async_request_refresh()

    async def set_max_current(self, current_ma: int) -> None:
        """Setzt den Maximalstrom in mA (0 mA = Ladung unterbrechen)."""
        async with self._command_lock:
            current_val = int(current_ma)
            if current_val >= MIN_CURRENT_MA:
                self._saved_resume_current_ma = current_val
            try:
                await self.api.async_set_max_current(current_val)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Stromlimit setzen fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=12)
            await self.async_request_refresh()

    async def pause_charging(self) -> None:
        """Unterbricht die Ladung weich durch Setzen des Stromlimits auf 0 mA."""
        async with self._command_lock:
            current = self.get_current_limit_ma()
            if current is not None and current >= MIN_CURRENT_MA:
                self._saved_resume_current_ma = current
            try:
                await self.api.async_set_max_current(PAUSE_CURRENT_MA)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Ladepause (0 mA) fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=16)
            await self.async_request_refresh()

    async def resume_charging(self, target_ma: int | None = None) -> None:
        """Hebt die 0-mA-Ladepause wieder auf und stellt den vorigen Strom her."""
        async with self._command_lock:
            restore_ma = (
                int(target_ma)
                if target_ma is not None and target_ma >= MIN_CURRENT_MA
                else (self._saved_resume_current_ma or MIN_CURRENT_MA)
            )
            try:
                await self.api.async_set_max_current(restore_ma)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Ladung fortsetzen fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=16)
            await self.async_request_refresh()

    async def start_charging(self, rfid_tag: str | None = None) -> None:
        """Startet den Ladevorgang (optional mit RFID-Token-ID) und aktiviert Burst."""
        async with self._command_lock:
            serial = self._get_primary_serial()
            resolved_rfid = self.resolve_rfid_tag(rfid_tag)
            try:
                await self.api.async_start_charging(serial, rfid_tag=resolved_rfid)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Ladevorgang starten fehlgeschlagen: {err}"
                ) from err
            self._activate_burst()
            await self.async_request_refresh()

    async def stop_charging(self) -> None:
        """Stoppt den Ladevorgang und aktiviert Echtzeit-Burst."""
        async with self._command_lock:
            serial = self._get_primary_serial()
            try:
                await self.api.async_stop_charging(serial)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Ladevorgang stoppen fehlgeschlagen: {err}"
                ) from err
            self._activate_burst()
            await self.async_request_refresh()

    async def unlock_connector(self) -> None:
        """Entriegelt das Ladekabel der Wallbox."""
        async with self._command_lock:
            serial = self._get_primary_serial()
            try:
                await self.api.async_unlock_connector(serial)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Stecker entriegeln fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=12)
            await self.async_request_refresh()

    async def set_permanently_locked(self, locked: bool) -> None:
        """Aktiviert oder deaktiviert die dauerhafte Steckerverriegelung."""
        async with self._command_lock:
            serial = self._get_primary_serial()
            try:
                await self.api.async_set_permanently_locked(serial, locked)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"Dauerverriegelung ändern fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=10)
            await self.async_request_refresh()

    async def set_pv_enable(self, enabled: bool) -> None:
        """Schaltet das interne PV-Überschussladen (pv_enable) ein oder aus."""
        async with self._command_lock:
            try:
                await self.api.async_set_pv_enable(enabled)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"PV-Modus umschalten fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=12)
            await self.async_request_refresh()

    async def start_pv_boost(self, duration_seconds: int = DEFAULT_PV_BOOST_DURATION) -> None:
        """Startet oder stoppt (duration <= 0) den PV-Boost."""
        async with self._command_lock:
            try:
                if duration_seconds <= 0:
                    await self.api.async_stop_pv_boost()
                else:
                    await self.api.async_start_pv_boost(duration_seconds)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"PV-Boost-Befehl fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=15)
            await self.async_request_refresh()

    async def set_hmi_brightness(self, percent: int) -> None:
        """Setzt die LED-Helligkeit der Wallbox (0–100 %)."""
        async with self._command_lock:
            try:
                await self.api.async_set_hmi_brightness(percent)
            except KebaApiError as err:
                raise HomeAssistantError(
                    f"LED-Helligkeit setzen fehlgeschlagen: {err}"
                ) from err
            self._activate_burst(duration=8)
            await self.async_request_refresh()
