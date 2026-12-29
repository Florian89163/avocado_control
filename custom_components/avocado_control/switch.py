"""Schalter: Regler aktiv, Simulation und je ein Schalter pro Funktion."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity

# (Halter, Schlüssel, Name, Icon)  –  Halter: "c" = Coordinator, "s" = Settings
SWITCHES = (
    ("c", "enabled", "Regler aktiv", "mdi:power"),
    ("c", "dry_run", "Simulation (nicht schreiben)", "mdi:flask-outline"),
    ("s", "zero_export_on", "Nulleinspeisung", "mdi:transmission-tower-off"),
    ("s", "battery_priority_on", "Akku zuerst (alles in den Akku)", "mdi:battery-arrow-up-outline"),
    ("s", "grid_charge_on", "Netzladen", "mdi:transmission-tower-import"),
    ("s", "winter_on", "Winter-Modus", "mdi:snowflake"),
    ("s", "winter_grid_charge_on", "Winter: Netzladen im Zeitfenster", "mdi:weather-night"),
    ("s", "frost_on", "Frostschutz", "mdi:snowflake-alert"),
    ("s", "manual_on", "Manueller Modus (überschreibt alles)", "mdi:hand-pointing-right"),
    ("s", "soc_reserve_on", "SoC-Reserve beachten", "mdi:battery-lock"),
    ("s", "max_soc_on", "Lade-Softstop (Max. SoC)", "mdi:battery-arrow-up"),
    ("s", "max_soc_device_on", "Softstop zusätzlich als Geräte-Ladelimit", "mdi:battery-sync"),
    ("s", "deadband_on", "Totband verwenden", "mdi:arrow-collapse-horizontal"),
    ("s", "rate_limit_on", "Änderungsbegrenzung pro Zyklus", "mdi:speedometer-slow"),
    ("s", "idle_release_on", "Fernsteuerung im Leerlauf freigeben", "mdi:hand-back-left"),
    ("s", "wallbox_exclude_on", "Wallbox nicht aus dem Akku laden", "mdi:car-electric"),
    ("s", "wallbox_battery_first_on", "Wallbox: Solarstrom erst in den Akku", "mdi:battery-charging-high"),
    ("s", "surplus_on", "Überschuss laden (AC)", "mdi:solar-power-variant"),
    ("s", "pv_reserve_on", "PV-Reserve (Akku schonen)", "mdi:solar-power"),
    ("s", "hoymiles_on", "Hoymiles-Limit (Ahoy)", "mdi:solar-panel-large"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(AvocadoSwitch(c, *s) for s in SWITCHES)


class AvocadoSwitch(AvocadoEntity, SwitchEntity):
    _domain = "switch"

    def __init__(self, coordinator, holder: str, key: str, name: str, icon: str) -> None:
        super().__init__(coordinator, key)
        self._target = coordinator if holder == "c" else coordinator.settings
        self._key = key
        self._attr_name = name
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return bool(getattr(self._target, self._key))

    @property
    def extra_state_attributes(self) -> dict | None:
        c = self.coordinator
        if self._key == "wallbox_exclude_on":
            return {
                "wallbox_entitaet": c.wallbox_entity,
                "wallbox_leistung_w": c.wallbox_w,
                "pv_an_wallbox_w": c.controller.wallbox_pv_w,
                "akku_voll": c.controller.battery_full,
            }
        if self._key == "surplus_on":
            return {
                "ist_leistung_entitaet": c.actual_entity,
                "automatisch_erkannt": c.actual_auto,
                "ist_leistung_w": c.actual_w,
            }
        if self._key == "pv_reserve_on":
            cycle = c.controller.pv_cycle
            return {
                "pv_entitaet": c.pv_entity,
                "automatisch_erkannt": c.pv_auto,
                "pv_leistung_w": c.pv_w,
                "entladezyklus": None if cycle is None else ("voll" if cycle else "nur PV"),
            }
        if self._key == "frost_on":
            return {
                "temperatur_entitaet": c.temp_entity,
                "automatisch_erkannt": c.temp_auto,
                "zelltemperatur_c": c.temp_c,
            }
        if self._key == "hoymiles_on":
            return {
                "mqtt_topic": c.hoy_topic or None,
                "limit_w": c.controller.hoy_limit_w,
                "zuletzt_gesendet_w": c.hoy_last_w,
            }
        if self._key != "max_soc_device_on":
            return None
        return {
            "geraete_entitaet": c.device_max_soc_entity,
            "automatisch_erkannt": c.device_max_soc_auto,
            "originalwert_gemerkt": c._orig_max_soc,
        }

    async def _set(self, value: bool) -> None:
        setattr(self._target, self._key, value)
        if self._key == "dry_run" and value:
            # Beim Wechsel in die Simulation das Gerät freigeben
            await self.coordinator.async_release()
        if self._key == "enabled" and not value:
            self.coordinator.controller.reset()
        self.coordinator.async_save()
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
