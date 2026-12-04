"""Auswahl der Solakon-Modi je Funktion und für den manuellen Modus."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import AvocadoConfigEntry
from .entity import AvocadoEntity
from .roles import CHARGE, DISCHARGE, LABEL_TO_KEY, ROLES


async def async_setup_entry(
    hass: HomeAssistant, entry: AvocadoConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    c = entry.runtime_data
    async_add_entities(
        [
            RoleSelect(c, "discharge_role", "Solakon-Modus: Nulleinspeisung", "mdi:battery-arrow-down",
                       pi_only=True, direction=DISCHARGE),
            RoleSelect(c, "charge_role", "Solakon-Modus: Netzladen", "mdi:battery-arrow-up",
                       pi_only=True, direction=CHARGE),
            RoleSelect(c, "manual_role", "Solakon-Modus: manuell", "mdi:hand-pointing-right",
                       pi_only=False, direction=None, with_off=True),
        ]
    )


class RoleSelect(AvocadoEntity, SelectEntity):
    _domain = "select"

    def __init__(
        self, coordinator, key: str, name: str, icon: str, *, pi_only: bool,
        direction: str | None, with_off: bool = False,
    ) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_name = name
        self._attr_icon = icon
        roles = coordinator.available_roles(pi_only=pi_only, direction=direction)
        if with_off and "disabled" in coordinator.role_options:
            roles = ["disabled", *roles]
        self._roles = roles
        self._attr_options = [ROLES[r].label for r in roles]

    @property
    def current_option(self) -> str | None:
        wanted = getattr(self.coordinator.settings, self._key)
        if wanted in self._roles:
            return ROLES[wanted].label
        return self._attr_options[0] if self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        setattr(self.coordinator.settings, self._key, LABEL_TO_KEY[option])
        self.coordinator.async_save()
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
