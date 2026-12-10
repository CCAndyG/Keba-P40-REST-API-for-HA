"""Sensor-Entitäten für die KEBA P40 Wallbox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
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
    """Registriert alle KEBA P40 Sensoren."""
    coordinator: KebaP40Coordinator = hass.data[DOMAIN][entry.entry_id]

    async_add_entities(
        [
            KebaSerialNumSensor(coordinator, entry),
            KebaStateSensor(coordinator, entry),
            KebaPVState(coordinator, entry),
            KebaLeistungsfaktSensor(coordinator, entry),
            KebaPowerSensor(coordinator, entry),
            KebaEnergySensor(coordinator, entry),
            KebaTempSensor(coordinator, entry),
            KebaVoltageL1Sensor(coordinator, entry),
            KebaVoltageL2Sensor(coordinator, entry),
            KebaVoltageL3Sensor(coordinator, entry),
            KebaCurrentL1Sensor(coordinator, entry),
            KebaCurrentL2Sensor(coordinator, entry),
            KebaCurrentL3Sensor(coordinator, entry),
            KebaCurrentOfferedSensor(coordinator, entry),
            KebaSessionEnergySensor(coordinator, entry),
            KebaSessionDurationSensor(coordinator, entry),
            KebaSessionRfidSensor(coordinator, entry),
            KebaSessionRfidNameSensor(coordinator, entry),
            KebaErrorCodeSensor(coordinator, entry),
            KebaApiLatencySensor(coordinator, entry),
            KebaPollingIntervalSensor(coordinator, entry),
        ]
    )


class BaseSensor(CoordinatorEntity[KebaP40Coordinator], SensorEntity):
    """Basisklasse für alle KEBA P40 Sensoren."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self.entry = entry

    @property
    def wb(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        wallboxes = data.get("wallboxes") or []
        return wallboxes[0] if wallboxes else {}

    @property
    def meter(self) -> dict[str, Any]:
        return self.wb.get("meter") or {}

    @property
    def available(self) -> bool:
        return super().available and bool(self.wb)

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
        fw = self.wb.get("firmwareVersion") or self.wb.get("softwareVersion")
        if fw:
            info["sw_version"] = str(fw)
        return info

    def _get_line_data(self, phase_name: str) -> dict[str, Any]:
        """Extrahiert Spannungs- und Stromwerte einer Phase (L1, L2, L3)."""
        lines = self.meter.get("lines") or []
        for line in lines:
            if line.get("socketPhase") == phase_name:
                return line
        return {}


class KebaSerialNumSensor(BaseSensor):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_serialNumber"
        self._attr_name = "Wallbox Seriennummer"

    @property
    def native_value(self) -> str | None:
        return self.wb.get("serialNumber")


class KebaStateSensor(BaseSensor):
    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_state"
        self._attr_name = "Wallbox Status"

    @property
    def native_value(self) -> str | None:
        return self.wb.get("state")


class KebaPVState(BaseSensor):
    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_pv_status"
        self._attr_name = "Wallbox PV Status"

    @property
    def native_value(self) -> str | None:
        pvstatus = (self.coordinator.data or {}).get("pvstatus") or {}
        return pvstatus.get("pvStatus")


class KebaLeistungsfaktSensor(BaseSensor):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = SensorDeviceClass.POWER_FACTOR
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_totalPowerFactor"
        self._attr_name = "Wallbox Leistungsfaktor"

    @property
    def native_value(self) -> float | None:
        value = self.meter.get("totalPowerFactor")
        return round(value / 10, 1) if value is not None else None


class KebaPowerSensor(BaseSensor):
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_power"
        self._attr_name = "Wallbox Leistung"

    @property
    def native_value(self) -> float | None:
        value = self.meter.get("totalActivePower")
        return round(value / 1_000_000, 3) if value is not None else None


class KebaEnergySensor(BaseSensor):
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_energy"
        self._attr_name = "Wallbox Energie"

    @property
    def native_value(self) -> float | None:
        value = self.meter.get("meterValue")
        return round(value / 1_000_000, 3) if value is not None else None


class KebaTempSensor(BaseSensor):
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_temp"
        self._attr_name = "Wallbox Temperatur"

    @property
    def native_value(self) -> float | None:
        value = self.meter.get("temperature")
        return round(value / 100, 1) if value is not None else None


class BaseVoltageSensor(BaseSensor):
    _phase: str = "L1"
    _attr_native_unit_of_measurement = UnitOfElectricPotential.VOLT
    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> float | None:
        line = self._get_line_data(self._phase)
        return line.get("voltage")


class KebaVoltageL1Sensor(BaseVoltageSensor):
    _phase = "L1"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_voltage_l1"
        self._attr_name = "Wallbox Spannung L1"


class KebaVoltageL2Sensor(BaseVoltageSensor):
    _phase = "L2"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_voltage_l2"
        self._attr_name = "Wallbox Spannung L2"


class KebaVoltageL3Sensor(BaseVoltageSensor):
    _phase = "L3"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_voltage_l3"
        self._attr_name = "Wallbox Spannung L3"


class BaseCurrentSensor(BaseSensor):
    _phase: str = "L1"
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    @property
    def native_value(self) -> float | None:
        line = self._get_line_data(self._phase)
        value = line.get("current")
        return round(value / 1000, 2) if value is not None else None


class KebaCurrentL1Sensor(BaseCurrentSensor):
    _phase = "L1"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_current_l1"
        self._attr_name = "Wallbox Strom L1"


class KebaCurrentL2Sensor(BaseCurrentSensor):
    _phase = "L2"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_current_l2"
        self._attr_name = "Wallbox Strom L2"


class KebaCurrentL3Sensor(BaseCurrentSensor):
    _phase = "L3"

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_current_l3"
        self._attr_name = "Wallbox Strom L3"


class KebaCurrentOfferedSensor(BaseSensor):
    """PWM-Stromvorgabe der Wallbox ans Fahrzeug (zeigt bei 0 mA Pause 0 A)."""

    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_current_offered"
        self._attr_name = "Wallbox Stromvorgabe (PWM)"

    @property
    def native_value(self) -> float | None:
        value = self.meter.get("currentOffered")
        return round(value / 1000, 2) if value is not None else None


class KebaSessionEnergySensor(BaseSensor):
    """Geladene Energie der aktuellen bzw. letzten Ladesitzung (inkl. Live-Berechnung)."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_session_energy"
        self._attr_name = "Wallbox Session-Energie"

    @property
    def native_value(self) -> float | None:
        session = self.coordinator.get_latest_session()
        if not session:
            return None

        kwh = session.get("energyConsumedInKwh")
        mwh = session.get("energyConsumed")

        # 1. Direkt gemeldeter kWh-Wert der Session, sobald > 0
        if kwh is not None and float(kwh) > 0:
            return round(float(kwh), 3)

        # 2. Direkt gemeldeter mWh-Wert der Session, sobald > 0
        if mwh is not None and float(mwh) > 0:
            return round(float(mwh) / 1_000_000, 3)

        # 3. Live-Fallback während laufender Session: viele P40-Boxen füllen
        # energyConsumedInKwh erst bei Session-Ende (CLOSED). Der Gesamtzähler
        # meter.meterValue (mWh) abzüglich startingMeterValue (mWh) liefert Live-kWh!
        status = str(session.get("status") or "").upper()
        start_meter = session.get("startingMeterValue")
        if status != "CLOSED":
            live_meter = self.meter.get("meterValue")
            if (
                live_meter is not None
                and start_meter is not None
                and float(live_meter) >= float(start_meter)
            ):
                return round((float(live_meter) - float(start_meter)) / 1_000_000, 3)
        else:
            end_meter = session.get("endingMeterValue")
            if (
                end_meter is not None
                and start_meter is not None
                and float(end_meter) >= float(start_meter)
            ):
                return round((float(end_meter) - float(start_meter)) / 1_000_000, 3)

        if kwh is not None:
            return round(float(kwh), 3)
        if mwh is not None:
            return round(float(mwh) / 1_000_000, 3)
        return None


class KebaSessionDurationSensor(BaseSensor):
    """Dauer der aktuellen bzw. letzten Ladesitzung in Minuten."""

    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_session_duration"
        self._attr_name = "Wallbox Session-Dauer"

    @property
    def native_value(self) -> int | None:
        session = self.coordinator.get_latest_session()
        duration_ms = session.get("duration") if session else None
        if duration_ms is None:
            return None
        return round(float(duration_ms) / 60_000)


class KebaSessionRfidSensor(BaseSensor):
    """Zeigt die RFID-Token-ID der aktuellen oder letzten Ladesitzung."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_session_rfid"
        self._attr_name = "Wallbox Session-RFID"

    @property
    def native_value(self) -> str | None:
        session = self.coordinator.get_latest_session()
        token_id = session.get("tokenId") if session else None
        return str(token_id) if token_id else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        session = self.coordinator.get_latest_session()
        token_id = session.get("tokenId") if session else None
        return {
            "rfid_name": self.coordinator.get_rfid_display_name(token_id),
            "session_status": session.get("status") if session else None,
            "termination_reason": session.get("terminationReason") if session else None,
        }


class KebaSessionRfidNameSensor(BaseSensor):
    """Zeigt den Klartextnamen/Fahrzeugtyp (z. B. Privat / Dienstwagen) der Ladesitzung."""

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_session_rfid_name"
        self._attr_name = "Wallbox Session-Fahrzeug / Name"

    @property
    def native_value(self) -> str | None:
        session = self.coordinator.get_latest_session()
        token_id = session.get("tokenId") if session else None
        if not token_id:
            return None
        return self.coordinator.get_rfid_display_name(str(token_id)) or str(token_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        session = self.coordinator.get_latest_session()
        token_id = session.get("tokenId") if session else None
        return {"rfid_id": str(token_id) if token_id else None}


class KebaErrorCodeSensor(BaseSensor):
    """Diagnose-Sensor für Wallbox-Fehlercodes (errorCode)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_error_code"
        self._attr_name = "Wallbox Fehlercode"

    @property
    def native_value(self) -> str | None:
        code = self.wb.get("errorCode")
        return str(code) if code else "OK"


class KebaApiLatencySensor(BaseSensor):
    """Diagnose-Sensor für die Antwortzeit der letzten REST-Abfrage."""

    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_api_latency"
        self._attr_name = "Wallbox API-Latenz"

    @property
    def native_value(self) -> int | None:
        meta = (self.coordinator.data or {}).get("meta") or {}
        return meta.get("latency_ms")


class KebaPollingIntervalSensor(BaseSensor):
    """Diagnose-Sensor für das aktuell aktive adaptive Polling-Intervall."""

    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: KebaP40Coordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_polling_interval"
        self._attr_name = "Wallbox Polling-Intervall"

    @property
    def native_value(self) -> int:
        return self.coordinator.current_polling_seconds
