"""Diagnose-Binärsensoren (Hilfsentitäten)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .controller import CHARGE, in_window
from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(
        [
            Flag(c, "remote_active", "Fernsteuerung aktiv", "mdi:remote", lambda c: c.remote_active),
            Flag(
                c, "charging", "Netzladen läuft", "mdi:battery-charging",
                lambda c: c.data is not None and c.data.command == CHARGE and not c.controller.surplus_active,
            ),
            Flag(c, "surplus_active", "Überschuss laden läuft", "mdi:solar-power-variant",
                 lambda c: c.data is not None and c.controller.surplus_active),
            Flag(c, "soc_reserve_active", "SoC-Reserve greift", "mdi:battery-lock",
                 lambda c: c.controller.soc_blocked),
            Flag(c, "pv_reserve_active", "PV-Reserve begrenzt (nur PV)", "mdi:solar-power",
                 lambda c: c.data is not None and c.controller.pv_reserve_limited),
            Flag(c, "max_soc_active", "Softstop erreicht (Laden gesperrt)", "mdi:battery-high",
                 lambda c: c.controller.max_blocked),
            Flag(c, "grid_charge_done", "Ziel-SoC beim Netzladen erreicht", "mdi:battery-check",
                 lambda c: c.controller.grid_done),
            Flag(c, "frost_active", "Frostschutz greift", "mdi:snowflake-alert",
                 lambda c: c.enabled and c.controller.frost_active),
            Flag(
                c, "winter_window_active", "Winter-Zeitfenster aktiv", "mdi:clock-check-outline",
                lambda c: c.settings.winter_on
                and in_window(
                    dt_util.now().time().replace(microsecond=0),
                    c.settings.winter_window_start,
                    c.settings.winter_window_end,
                ),
            ),
        ]
    )


class Flag(AvocadoEntity, BinarySensorEntity):
    _domain = "binary_sensor"

    def __init__(self, coordinator, key: str, name: str, icon: str, getter) -> None:
        super().__init__(coordinator, key)
        self._attr_name = name
        self._attr_icon = icon
        self._getter = getter

    @property
    def is_on(self) -> bool:
        return bool(self._getter(self.coordinator))
