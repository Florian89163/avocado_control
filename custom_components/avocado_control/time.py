"""Zeitfenster für das Netzladen im Winter-Modus."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity

TIMES = (
    ("winter_window_start", "Winter: Netzladen von"),
    ("winter_window_end", "Winter: Netzladen bis"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(AvocadoTime(c, k, n) for k, n in TIMES)


class AvocadoTime(AvocadoEntity, TimeEntity):
    _domain = "time"
    def __init__(self, coordinator, key: str, name: str) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_name = name

    @property
    def native_value(self) -> time:
        return getattr(self.coordinator.settings, self._key)

    async def async_set_value(self, value: time) -> None:
        setattr(self.coordinator.settings, self._key, value.replace(second=0, microsecond=0))
        self.coordinator.async_save()
        self.async_write_ha_state()
