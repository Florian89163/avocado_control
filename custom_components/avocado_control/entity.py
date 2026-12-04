"""Basisklasse für alle Entitäten."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AvocadoCoordinator


class AvocadoEntity(CoordinatorEntity[AvocadoCoordinator]):
    _attr_has_entity_name = True
    _domain: str  # Plattform, z. B. "number" – ergibt feste IDs wie number.avocado_kp

    def __init__(self, coordinator: AvocadoCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self.entity_id = f"{self._domain}.avocado_{key}"
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Avocado 22 Pro Regler",
            manufacturer="Eigenbau",
            model="Regler für Avocado 22 Pro / Solakon ONE",
        )
