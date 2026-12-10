"""Konstanten für die KEBA P40 REST API Integration."""

DOMAIN = "keba_p40"
PLATFORMS: list[str] = [
    "sensor",
    "binary_sensor",
    "select",
    "number",
    "button",
    "switch",
    "text",
]

# Netzwerk & Authentifizierung
DEFAULT_PORT = 8443
DEFAULT_REQUEST_TIMEOUT = 8
TOKEN_REFRESH_BUFFER = 90
MAX_RETRIES = 2
RETRY_BACKOFF_BASE = 0.6

# Adaptives Polling (Sekunden)
DEFAULT_SCAN_INTERVAL_ACTIVE = 5
DEFAULT_SCAN_INTERVAL_CONNECTED = 10
DEFAULT_SCAN_INTERVAL_IDLE = 20
DEFAULT_BURST_INTERVAL = 2
DEFAULT_BURST_DURATION = 20

# Hardware-Grenzwerte & Defaults (mA / s)
PAUSE_CURRENT_MA = 0
MIN_CURRENT_MA = 6000
DEFAULT_MAX_CURRENT_LIMIT = 16000
MAX_CURRENT_LIMIT_22KW = 32000
DEFAULT_PV_BOOST_DURATION = 1800

# Konfigurations- und Optionsschlüssel
CONF_PORT = "port"
CONF_SCAN_INTERVAL_ACTIVE = "scan_interval_active"
CONF_SCAN_INTERVAL_IDLE = "scan_interval_idle"
CONF_REQUEST_TIMEOUT = "request_timeout"
CONF_MAX_CURRENT_LIMIT = "max_current_limit"
CONF_DEFAULT_RFID = "default_rfid"
CONF_RFID_NAMES = "rfid_names"

# Service-Namen
SERVICE_START_CHARGING = "start_charging"
SERVICE_STOP_CHARGING = "stop_charging"
SERVICE_PAUSE_CHARGING = "pause_charging"
SERVICE_RESUME_CHARGING = "resume_charging"
SERVICE_PV_BOOST = "pv_boost"
SERVICE_UNLOCK_CONNECTOR = "unlock_connector"

# Exakte Wallbox-Zustände (OpenAPI v2Wbstate) für schnelles Polling
ACTIVE_CHARGING_STATES: frozenset[str] = frozenset({
    "CHARGING",
    "READY_FOR_CHARGING",
    "SUSPENDED",
    "RECOVER_FROM_ERROR",
})
