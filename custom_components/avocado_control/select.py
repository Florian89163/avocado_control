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
        self._pi_only = pi_only
        self._direction = direction
        self._with_off = with_off

    @property
    def _roles(self) -> list[str]:
        # Bei jedem Abruf neu: Solakon ≥ 2.0 bietet nicht mehr alle Modi an (siehe role_usable)
        c = self.coordinator
        roles = c.available_roles(pi_only=self._pi_only, direction=self._direction)
        if self._with_off and c.role_usable("disabled"):
            roles = ["disabled", *roles]
        return roles

    @property
    def options(self) -> list[str]:
        return [ROLES[r].label for r in self._roles]

    @property
    def current_option(self) -> str | None:
        roles = self._roles
        wanted = getattr(self.coordinator.settings, self._key)
        if wanted in roles:
            return ROLES[wanted].label
        return ROLES[roles[0]].label if roles else None

    async def async_select_option(self, option: str) -> None:
        setattr(self.coordinator.settings, self._key, LABEL_TO_KEY[option])
        self.coordinator.async_save()
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
