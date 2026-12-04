"""Avocado 22 Pro Regler – Nulleinspeisung, Netzladen und Winter-Modus auf Basis der Solakon-ONE-Integration."""
from __future__ import annotations

from homeassistant.core import HomeAssistant

from .const import PLATFORMS
from .coordinator import AvocadoConfigEntry, AvocadoCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: AvocadoConfigEntry) -> bool:
    coordinator = AvocadoCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def _reload_on_options(hass: HomeAssistant, entry: AvocadoConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: AvocadoConfigEntry) -> bool:
    coordinator = entry.runtime_data
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await coordinator.async_release()
    return unloaded
