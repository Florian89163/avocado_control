"""Diagnose-Sensoren: Sollleistung und Status."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .roles import ROLES
from .controller import CHARGE, DISCHARGE
from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(
        [
            SetpointSensor(c),
            StatusSensor(c),
            ErrorSensor(c),
            CommandSensor(c),
            ActiveModeSensor(c),
            WallboxExcludedSensor(c),
            SurplusHeadroomSensor(c),
            HoymilesLimitSensor(c),
            GridChargeEnergySensor(c),
        ]
    )


class SetpointSensor(AvocadoEntity, SensorEntity):
    _domain = "sensor"
    _attr_name = "Sollleistung Batterie"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "setpoint")

    @property
    def native_value(self) -> float | None:
        d = self.coordinator.data
        if d is None:
            return None
        # Vorzeichen wie beim Netz: Laden positiv, Entladen negativ
        if d.command == CHARGE:
            return d.power_w
        if d.command == DISCHARGE:
            return -d.power_w
        return 0.0

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.data
        return {"command": d.command if d else None, "simulation": self.coordinator.dry_run}


class StatusSensor(AvocadoEntity, SensorEntity):
    _domain = "sensor"
    _attr_name = "Status"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "status")

    @property
    def native_value(self) -> str | None:
        d = self.coordinator.data
        if d is None:
            return None
        prefix = "[Simulation] " if self.coordinator.dry_run and self.coordinator.enabled else ""
        return f"{prefix}{d.reason}"[:255]


class ErrorSensor(AvocadoEntity, SensorEntity):
    _domain = "sensor"
    _attr_name = "Regelabweichung"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "error")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.error_w


class CommandSensor(AvocadoEntity, SensorEntity):
    _domain = "sensor"
    _attr_name = "Befehl"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["idle", "charge", "discharge"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "command")

    @property
    def native_value(self) -> str | None:
        d = self.coordinator.data
        return d.command if d else None


class ActiveModeSensor(AvocadoEntity, SensorEntity):
    _domain = "sensor"
    _attr_name = "Aktiver Solakon-Modus"
    _attr_icon = "mdi:swap-horizontal-bold"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "active_mode")

    @property
    def native_value(self) -> str:
        role = self.coordinator.active_role
        return ROLES[role].label if role else "Aus (Gerät autonom)"

    @property
    def extra_state_attributes(self) -> dict:
        role = self.coordinator.active_role
        return {
            "solakon_option": self.coordinator.role_options.get(role) if role else None,
            "simulation": self.coordinator.dry_run,
        }


class WallboxExcludedSensor(AvocadoEntity, SensorEntity):
    """Wallbox-Leistung, die der Regler gerade aus dem Netzbezug herausrechnet (nicht aus dem Akku)."""

    _domain = "sensor"
    _attr_name = "Wallbox ausgenommen"
    _attr_icon = "mdi:car-electric"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "wallbox_excluded")

    @property
    def native_value(self) -> float | None:
        c = self.coordinator
        if not c.wallbox_entity:
            return None
        if not c.enabled or c.settings.manual_on:
            return 0.0
        return round(c.controller.wallbox_share(c.settings, c.wallbox_w), 1)

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {"wallbox_entitaet": c.wallbox_entity, "wallbox_leistung_w": c.wallbox_w}


class SurplusHeadroomSensor(AvocadoEntity, SensorEntity):
    """Wie viel Überschuss der Akku gerade noch zusätzlich aufnehmen könnte (0 = voll/aus).

    Gedacht für andere Regler (z. B. Hoymiles-Drosselung in Node-RED): erst drosseln, wenn hier 0 steht.
    """

    _domain = "sensor"
    _attr_name = "Überschuss: freie Ladeleistung"
    _attr_icon = "mdi:battery-plus-outline"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "surplus_headroom")

    @property
    def native_value(self) -> float:
        c = self.coordinator
        if not c.enabled or c.dry_run or c.settings.manual_on:
            return 0.0
        return c.controller.surplus_headroom_w

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {"ist_leistung_w": c.actual_w, "laedt": c.controller.surplus_active}


class HoymilesLimitSensor(AvocadoEntity, SensorEntity):
    """Gewünschtes Hoymiles-Limit (leer = Funktion aus). Gesendet wird nur außerhalb der Simulation."""

    _domain = "sensor"
    _attr_name = "Hoymiles-Limit"
    _attr_icon = "mdi:solar-panel-large"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hoymiles_limit")

    @property
    def native_value(self) -> float | None:
        c = self.coordinator
        return c.controller.hoy_limit_w if c.settings.hoymiles_on else None

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {
            "mqtt_topic": c.hoy_topic or None,
            "zuletzt_gesendet_w": c.hoy_last_w,
            "akku_voll": c.controller.battery_full,
            "simulation": c.dry_run,
        }


class GridChargeEnergySensor(AvocadoEntity, SensorEntity):
    """Energie aus gezieltem Netzladen (ohne Überschussladen), bleibt über Neustarts erhalten."""

    _domain = "sensor"
    _attr_name = "Netzladen: Energie"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "grid_charge_energy")

    @property
    def native_value(self) -> float | None:
        c = self.coordinator
        return c.grid_charge_kwh if c.energy_entity else None

    @property
    def extra_state_attributes(self) -> dict:
        return {"quelle": self.coordinator.energy_entity}
