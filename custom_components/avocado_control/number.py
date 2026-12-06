"""Einstellbare Parameter als Number-Entitäten."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity

W = UnitOfPower.WATT


@dataclass(frozen=True)
class Spec:
    key: str
    name: str
    min: float
    max: float
    step: float
    unit: str | None


SPECS = (
    Spec("manual_power_w", "Manuelle Leistung", 0, 1200, 10, W),
    # Nulleinspeisung
    Spec("target_grid_w", "Ziel-Netzwert (negativ = Einspeisung)", -200, 200, 5, W),
    Spec("deadband_w", "Totband", 0, 100, 1, W),
    Spec("kp", "Regler Kp (P-Anteil)", 0.0, 1.5, 0.05, None),
    Spec("ki", "Regler Ki (I-Anteil, 1/s)", 0.01, 0.5, 0.01, None),
    Spec("max_step_w", "Max. Änderung pro Zyklus", 50, 1200, 10, W),
    Spec("max_discharge_w", "Max. Entladeleistung", 0, 1200, 10, W),
    Spec("start_import_w", "Start-Schwelle Netzbezug", 0, 300, 5, W),
    Spec("idle_cycles", "Leerlauf nach Zyklen", 1, 60, 1, None),
    Spec("min_soc", "Min. SoC (Entladen)", 5, 50, 1, PERCENTAGE),
    Spec("max_soc", "Softstop: Max. SoC (Laden)", 50, 100, 1, PERCENTAGE),
    Spec("soc_hysteresis", "SoC-Hysterese", 1, 10, 1, PERCENTAGE),
    Spec("wallbox_battery_w", "Wallbox: erlaubter Akku-Anteil", 0, 1200, 10, W),
    # PV-Reserve
    Spec("pv_reserve_soc", "PV-Reserve: voll entladen ab SoC", 15, 100, 1, PERCENTAGE),
    Spec("pv_reserve_w", "PV-Reserve: Ladereserve", 0, 500, 10, W),
    # Netzladen
    Spec("grid_charge_target_soc", "Netzladen: Ziel-SoC", 10, 100, 1, PERCENTAGE),
    Spec("grid_charge_power_w", "Netzladen: Ladeleistung", 50, 1200, 10, W),
    Spec("max_charge_w", "Max. Ladeleistung", 50, 1200, 10, W),
    # Überschuss laden (AC)
    Spec("surplus_max_w", "Überschuss: max. Ladeleistung", 50, 1200, 10, W),
    Spec("surplus_offset_w", "Überschuss: Ziel-Netzwert", -200, 50, 5, W),
    Spec("surplus_hysteresis_w", "Überschuss: Hysterese", 10, 200, 5, W),
    Spec("surplus_min_w", "Überschuss: Mindestleistung", 0, 300, 10, W),
    # Hoymiles-Limit (Ahoy)
    Spec("hoy_max_w", "Hoymiles: volles Limit", 100, 2000, 10, W),
    Spec("hoy_base_w", "Hoymiles: Festwert bei vollem Akku", 0, 600, 10, W),
    Spec("hoy_step_w", "Hoymiles: Schrittweite", 10, 200, 10, W),
    Spec("hoy_interval_cycles", "Hoymiles: Abstand zwischen Änderungen (Zyklen)", 1, 10, 1, None),
    Spec("hoy_retry_cycles", "Hoymiles: Rückweg-Probe nach (Zyklen)", 10, 300, 10, None),
    Spec("hoy_export_w", "Hoymiles: Einspeise-Toleranz", 0, 300, 10, W),
    Spec("hoy_export_cycles", "Hoymiles: max. Einspeisedauer (Zyklen)", 1, 30, 1, None),
    # Winter
    Spec("winter_min_soc", "Winter: Min. SoC", 5, 80, 1, PERCENTAGE),
    Spec("winter_target_soc", "Winter: Ziel-SoC (Netzladen)", 10, 100, 1, PERCENTAGE),
    Spec("winter_max_discharge_w", "Winter: Max. Entladeleistung", 0, 1200, 10, W),
    # Reihenfolge (1 = zuerst)
    Spec("prio_grid_charge", "Priorität: Netzladen", 1, 4, 1, None),
    Spec("prio_winter", "Priorität: Winter-Netzladen", 1, 4, 1, None),
    Spec("prio_surplus", "Priorität: Überschuss laden", 1, 4, 1, None),
    Spec("prio_zero_export", "Priorität: Nulleinspeisung", 1, 4, 1, None),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(AvocadoNumber(c, s) for s in SPECS)


class AvocadoNumber(AvocadoEntity, NumberEntity):
    _domain = "number"
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, spec: Spec) -> None:
        super().__init__(coordinator, spec.key)
        self._spec = spec
        self._attr_name = spec.name
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit

    @property
    def native_value(self) -> float:
        return float(getattr(self.coordinator.settings, self._spec.key))

    async def async_set_native_value(self, value: float) -> None:
        setattr(self.coordinator.settings, self._spec.key, value)
        self.coordinator.async_save()
        self.async_write_ha_state()
