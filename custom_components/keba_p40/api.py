"""Asynchroner REST-API-Client für die KEBA KeContact P40 (OpenAPI v2.4.1)."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import json
import logging
import random
import time
from typing import Any

import aiohttp

from .const import (
    DEFAULT_PORT,
    DEFAULT_REQUEST_TIMEOUT,
    MAX_RETRIES,
    RETRY_BACKOFF_BASE,
    TOKEN_REFRESH_BUFFER,
)

_LOGGER = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})


class KebaApiError(Exception):
    """Allgemeiner API-Fehler der KEBA P40."""


class KebaAuthError(KebaApiError):
    """Ungültige Zugangsdaten oder fehlgeschlagene Authentifizierung."""


class KebaConnectionError(KebaApiError):
    """Netzwerk- oder Timeout-Fehler bei der Kommunikation mit der Wallbox."""


def _extract_jwt_ttl_seconds(token: str) -> float | None:
    """Liest die Restlaufzeit aus dem JWT-exp-Claim ohne externe Pakete."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        exp = payload.get("exp")
        if isinstance(exp, (int, float)):
            ttl = float(exp) - time.time()
            if ttl > 0:
                return ttl
    except Exception:
        return None
    return None


def _validate_accept_status(data: Any, path: str) -> None:
    """Prüft V2ResponseMessage.acceptStatus auf Ablehnung durch die Wallbox."""
    if not isinstance(data, dict):
        return
    accept_status = data.get("acceptStatus")
    if accept_status and str(accept_status).upper() != "ACCEPTED":
        msg = data.get("msg") or f"Status {accept_status}"
        raise KebaApiError(f"Wallbox lehnte {path} ab ({accept_status}): {msg}")


class KebaP40ApiClient:
    """Thread-sicherer, fehlertoleranter REST-API-Client für KEBA P40."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        *,
        port: int = DEFAULT_PORT,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
    ) -> None:
        self._session = session
        self._host = host.strip()
        self._port = port
        self._username = username
        self._password = password
        self._timeout = float(request_timeout)
        self._token: str | None = None
        self._refresh_token: str | None = None
        self._token_expiry: float = 0.0
        self._token_lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        """Basis-URL der KEBA REST API."""
        return f"https://{self._host}:{self._port}"

    def update_settings(self, *, port: int, request_timeout: float) -> None:
        """Aktualisiert dynamische Verbindungsparameter aus den Optionen."""
        self._port = port
        self._timeout = float(request_timeout)

    def _build_timeout(self) -> aiohttp.ClientTimeout:
        return aiohttp.ClientTimeout(
            total=self._timeout,
            connect=min(4.0, self._timeout),
            sock_read=self._timeout,
        )

    def _is_token_valid(self) -> bool:
        return bool(self._token) and time.monotonic() < self._token_expiry

    def _store_tokens(self, payload: dict[str, Any]) -> str:
        token = payload.get("accessToken")
        if not token:
            raise KebaApiError("Token-Antwort enthält kein accessToken")
        refresh = payload.get("refreshToken")
        if refresh:
            self._refresh_token = str(refresh)
        expires_in = float(
            payload.get("expiresIn")
            or _extract_jwt_ttl_seconds(str(token))
            or 900.0
        )
        refresh_buffer = min(float(TOKEN_REFRESH_BUFFER), expires_in * 0.25)
        self._token = str(token)
        self._token_expiry = time.monotonic() + max(10.0, expires_in - refresh_buffer)
        _LOGGER.debug(
            "KEBA JWT-Token aktiv (Restlaufzeit %.0fs, Refresh-Puffer %.0fs)",
            expires_in,
            refresh_buffer,
        )
        return self._token

    async def _post_token_refresh(self) -> dict[str, Any] | None:
        """Versucht ein neues accessToken über /v2/jwt/refresh zu beziehen."""
        if not self._refresh_token:
            return None
        url = f"{self.base_url}/v2/jwt/refresh"
        try:
            async with self._session.post(
                url,
                headers={"Authorization": f"Bearer {self._refresh_token}"},
                timeout=self._build_timeout(),
                ssl=False,
            ) as resp:
                if resp.status == 200:
                    return await resp.json(content_type=None)
                if resp.status in (401, 403):
                    self._refresh_token = None
                    return None
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return None
        return None

    async def async_ensure_token(self, *, force_refresh: bool = False) -> str:
        """Stellt ein gültiges JWT-Token bereit (Refresh-Token vor Login)."""
        if not force_refresh and self._is_token_valid():
            assert self._token is not None
            return self._token

        async with self._token_lock:
            if not force_refresh and self._is_token_valid():
                assert self._token is not None
                return self._token

            if self._refresh_token:
                refreshed = await self._post_token_refresh()
                if refreshed and refreshed.get("accessToken"):
                    return self._store_tokens(refreshed)

            url = f"{self.base_url}/v2/jwt/login"
            try:
                async with self._session.post(
                    url,
                    json={"username": self._username, "password": self._password},
                    timeout=self._build_timeout(),
                    ssl=False,
                ) as resp:
                    if resp.status in (401, 403):
                        self._token = None
                        self._refresh_token = None
                        self._token_expiry = 0.0
                        raise KebaAuthError(
                            f"Authentifizierung fehlgeschlagen (HTTP {resp.status})"
                        )
                    if resp.status != 200:
                        text = await resp.text()
                        raise KebaApiError(
                            f"Login fehlgeschlagen: HTTP {resp.status} {text[:160]}"
                        )
                    payload = await resp.json(content_type=None)
            except KebaApiError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise KebaConnectionError(
                    f"Verbindungsfehler beim Token-Abruf ({self.base_url}): {err}"
                ) from err
            except Exception as err:
                raise KebaApiError(f"Unerwarteter Token-Fehler: {err}") from err

            return self._store_tokens(payload)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        allow_empty: bool = False,
        check_accept: bool = False,
    ) -> Any:
        """Führt einen HTTP-Request mit Timeout, 401-Reauth und Backoff-Retry aus."""
        url = f"{self.base_url}{path}"
        retried_auth = False
        last_error: Exception | None = None

        for attempt in range(MAX_RETRIES + 1):
            token = await self.async_ensure_token()
            headers: dict[str, str] = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            }
            if json_body is not None:
                headers["Content-Type"] = "application/json"

            try:
                async with self._session.request(
                    method,
                    url,
                    headers=headers,
                    json=json_body,
                    params=params,
                    timeout=self._build_timeout(),
                    ssl=False,
                ) as resp:
                    if resp.status == 401:
                        if not retried_auth:
                            retried_auth = True
                            _LOGGER.debug("HTTP 401 auf %s, erneuere JWT-Token", path)
                            async with self._token_lock:
                                if self._token == token:
                                    self._token = None
                                    self._token_expiry = 0.0
                            await self.async_ensure_token(force_refresh=True)
                            continue
                        raise KebaAuthError(
                            f"Zugriff verweigert auf {path} (HTTP 401 nach Refresh)"
                        )

                    if resp.status == 403:
                        raise KebaAuthError(f"Fehlende Berechtigung auf {path} (HTTP 403)")

                    if resp.status in RETRYABLE_STATUS_CODES:
                        text = await resp.text()
                        last_error = KebaConnectionError(
                            f"HTTP {resp.status} von {path}: {text[:160]}"
                        )
                        if attempt < MAX_RETRIES:
                            delay = RETRY_BACKOFF_BASE * (2**attempt) + random.uniform(
                                0.05, 0.25
                            )
                            await asyncio.sleep(delay)
                            continue
                        raise last_error

                    if resp.status not in (200, 201, 204):
                        text = await resp.text()
                        raise KebaApiError(
                            f"API-Fehler HTTP {resp.status} auf {path}: {text[:200]}"
                        )

                    if resp.status == 204:
                        return {} if allow_empty else None

                    raw_text = await resp.text()
                    if not raw_text.strip():
                        return {} if allow_empty else None

                    try:
                        parsed = json.loads(raw_text)
                    except ValueError as err:
                        raise KebaApiError(
                            f"Ungültige JSON-Antwort von {path}: {err}"
                        ) from err

                    if check_accept:
                        _validate_accept_status(parsed, path)
                    return parsed

            except KebaAuthError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                last_error = KebaConnectionError(
                    f"Netzwerk-/Timeout-Fehler auf {path}: {err}"
                )
                if attempt < MAX_RETRIES:
                    delay = RETRY_BACKOFF_BASE * (2**attempt) + random.uniform(
                        0.05, 0.25
                    )
                    await asyncio.sleep(delay)
                    continue
                raise last_error from err

        if last_error is not None:
            raise last_error
        raise KebaConnectionError(f"Request {path} fehlgeschlagen")

    async def async_fetch_wallboxes(self) -> list[dict[str, Any]]:
        """Liest den Status aller Wallboxen."""
        data = await self._request("GET", "/v2/wallboxes", allow_empty=True)
        if not isinstance(data, dict):
            return []
        return data.get("wallboxes") or []

    async def async_fetch_all_data(
        self,
        previous_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Fragt Wallbox-, Lastmanagement-, PV-, RFID-, Session- und HMI-Daten parallel ab."""
        started = time.monotonic()
        await self.async_ensure_token()

        (
            wallboxes_res,
            configs_res,
            pv_res,
            rfids_res,
            sessions_res,
            hmi_res,
        ) = await asyncio.gather(
            self._request("GET", "/v2/wallboxes", allow_empty=True),
            self._request("GET", "/v2/configs/lmgmt", allow_empty=True),
            self._request("GET", "/v2/configs/lmgmt/pvstatus", allow_empty=True),
            self._request(
                "GET",
                "/v2/rfids",
                params={"filters": "STATUS=ACCEPTED", "limit": 50},
                allow_empty=True,
            ),
            self._request(
                "GET",
                "/v2/sessions",
                params={
                    "offset": 0,
                    "limit": 5,
                    "orderField": "SESSION_START_DATE",
                    "orderDir": "DESC",
                },
                allow_empty=True,
            ),
            self._request("GET", "/v2/configs/hmi", allow_empty=True),
            return_exceptions=True,
        )

        if isinstance(wallboxes_res, BaseException):
            raise wallboxes_res

        wallboxes = (
            wallboxes_res.get("wallboxes") or []
            if isinstance(wallboxes_res, dict)
            else []
        )

        prev = previous_data or {}

        if isinstance(configs_res, BaseException):
            if isinstance(configs_res, KebaAuthError):
                raise configs_res
            _LOGGER.warning("Nutze lmgmt-Cache wegen Teilfehler: %s", configs_res)
            configs = prev.get("configs") or []
        else:
            configs = (
                configs_res.get("configs") or []
                if isinstance(configs_res, dict)
                else []
            )

        if isinstance(pv_res, BaseException):
            if isinstance(pv_res, KebaAuthError):
                raise pv_res
            pvstatus = prev.get("pvstatus") or {}
        else:
            pvstatus = pv_res if isinstance(pv_res, dict) else {}

        if isinstance(rfids_res, BaseException):
            if isinstance(rfids_res, KebaAuthError):
                raise rfids_res
            rfids = prev.get("rfids") or []
        else:
            rfids = (
                rfids_res.get("tokens") or []
                if isinstance(rfids_res, dict)
                else []
            )

        if isinstance(sessions_res, BaseException):
            if isinstance(sessions_res, KebaAuthError):
                raise sessions_res
            sessions = prev.get("sessions") or []
        else:
            sessions = (
                sessions_res.get("sessions") or []
                if isinstance(sessions_res, dict)
                else []
            )

        if isinstance(hmi_res, BaseException):
            if isinstance(hmi_res, KebaAuthError):
                raise hmi_res
            hmi = prev.get("hmi") or []
        else:
            hmi = (
                hmi_res.get("configs") or []
                if isinstance(hmi_res, dict)
                else []
            )

        latency_ms = round((time.monotonic() - started) * 1000)
        return {
            "wallboxes": wallboxes,
            "configs": configs,
            "pvstatus": pvstatus,
            "rfids": rfids,
            "sessions": sessions,
            "hmi": hmi,
            "meta": {
                "latency_ms": latency_ms,
                "last_sync_utc": datetime.now(timezone.utc).isoformat(),
            },
        }

    async def async_set_phases(self, serial: str, phases: int) -> None:
        """Schaltet zwischen 1- und 3-phasigem Laden um (wie in v1.2.3)."""
        if phases not in (1, 3):
            raise ValueError("Nur 1 oder 3 Phasen erlaubt")

        url = f"{self.base_url}/v2/wallboxes/{serial}/phase-toggle?numberOfPhases={phases}"
        for retried_auth in (False, True):
            token = await self.async_ensure_token()
            headers = {
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            }
            try:
                async with self._session.post(
                    url,
                    headers=headers,
                    timeout=self._build_timeout(),
                    ssl=False,
                ) as resp:
                    if resp.status == 401 and not retried_auth:
                        async with self._token_lock:
                            if self._token == token:
                                self._token = None
                                self._token_expiry = 0.0
                        await self.async_ensure_token(force_refresh=True)
                        continue
                    if resp.status not in (200, 201, 204):
                        text = await resp.text()
                        raise KebaApiError(
                            f"Phasenumschaltung fehlgeschlagen: {resp.status} {text}"
                        )
                    return
            except KebaApiError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as err:
                raise KebaConnectionError(
                    f"Netzwerk-/Timeout-Fehler bei Phasenumschaltung: {err}"
                ) from err

    async def async_set_lmgmt_value(self, key: str, value: Any) -> None:
        """Schreibt ein Key-Value-Paar nach /v2/configs/lmgmt."""
        await self._request(
            "PUT",
            "/v2/configs/lmgmt",
            json_body={"configs": [{"key": key, "value": value}]},
            allow_empty=True,
            check_accept=True,
        )

    async def async_set_max_current(self, current_ma: int) -> None:
        """Setzt max_available_current in mA (0 mA unterbricht Ladung)."""
        await self.async_set_lmgmt_value("max_available_current", int(current_ma))

    async def async_set_pv_enable(self, enabled: bool) -> None:
        """Aktiviert oder deaktiviert das interne PV-Überschussladen."""
        await self.async_set_lmgmt_value("pv_enable", bool(enabled))

    async def async_start_charging(
        self,
        serial: str,
        rfid_tag: str | None = None,
    ) -> None:
        """Startet den Ladevorgang (optional mit RFID-Token-ID als ?id=...)."""
        clean_tag = rfid_tag.strip() if rfid_tag else ""
        params = {"id": clean_tag} if clean_tag else None
        await self._request(
            "POST",
            f"/v2/wallboxes/{serial}/start-charging",
            params=params,
            allow_empty=True,
            check_accept=True,
        )

    async def async_stop_charging(self, serial: str) -> None:
        """Stoppt den Ladevorgang auf der angegebenen Wallbox."""
        await self._request(
            "POST",
            f"/v2/wallboxes/{serial}/stop-charging",
            allow_empty=True,
            check_accept=True,
        )

    async def async_unlock_connector(self, serial: str) -> None:
        """Entriegelt das Ladekabel der Wallbox."""
        await self._request(
            "POST",
            f"/v2/wallboxes/{serial}/unlock",
            allow_empty=True,
            check_accept=True,
        )

    async def async_set_permanently_locked(self, serial: str, locked: bool) -> None:
        """Aktiviert oder deaktiviert die dauerhafte Steckerverriegelung."""
        if locked:
            await self._request(
                "POST",
                f"/v2/wallboxes/{serial}/permanently-lock",
                json_body={},
                allow_empty=True,
                check_accept=True,
            )
        else:
            await self._request(
                "DELETE",
                f"/v2/wallboxes/{serial}/permanently-lock",
                allow_empty=True,
                check_accept=True,
            )

    async def async_start_pv_boost(self, duration_seconds: int) -> None:
        """Startet den PV-Boost für die angegebene Dauer in Sekunden."""
        await self._request(
            "POST",
            "/v2/configs/lmgmt/boost",
            json_body={"duration": int(duration_seconds)},
            allow_empty=True,
            check_accept=True,
        )

    async def async_stop_pv_boost(self) -> None:
        """Beendet einen laufenden PV-Boost vorzeitig."""
        await self._request(
            "DELETE",
            "/v2/configs/lmgmt/boost",
            allow_empty=True,
            check_accept=True,
        )

    async def async_set_hmi_brightness(self, percent: int) -> None:
        """Setzt die LED-Helligkeit (0–100 %) über /v2/configs/hmi."""
        clamped = max(0, min(100, int(percent)))
        await self._request(
            "PUT",
            "/v2/configs/hmi",
            json_body={"configs": [{"key": "hmi_light_intensity", "value": clamped}]},
            allow_empty=True,
            check_accept=True,
        )
