"""Config- und Options-Flow."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_ACTUAL_POWER,
    CONF_PV_POWER,
    CONF_GRID,
    CONF_HOY_TOPIC,
    CONF_INTERVAL,
    CONF_MAX_SOC_NUMBER,
    CONF_MIN_TEMP,
    CONF_MODE_SELECT,
    CONF_OPT_PREFIX,
    CONF_POWER_NUMBER,
    CONF_SOC,
    CONF_TIMEOUT,
    CONF_TIMEOUT_NUMBER,
    CONF_WALLBOX,
    DEFAULT_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
)
from .roles import ROLE_LIST, guess_roles


def _entity(domain: str, device_class: str | None = None) -> selector.EntitySelector:
    cfg: dict[str, Any] = {"domain": domain}
    if device_class:
        cfg["device_class"] = device_class
    return selector.EntitySelector(selector.EntitySelectorConfig(**cfg))


class AvocadoConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_modes()

        schema = vol.Schema(
            {
                vol.Required(CONF_GRID): _entity("sensor"),
                vol.Required(CONF_SOC): _entity("sensor"),
                vol.Required(CONF_MODE_SELECT): _entity("select"),
                vol.Required(CONF_POWER_NUMBER): _entity("number"),
                vol.Optional(CONF_TIMEOUT_NUMBER): _entity("number"),
                vol.Optional(CONF_WALLBOX): _entity("sensor", "power"),
                # Das Ladelimit des Geräts wird automatisch gesucht (Options-Flow: Überschreibung)
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_modes(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        state = self.hass.states.get(self._data[CONF_MODE_SELECT])
        options = list(state.attributes.get("options", [])) if state else []
        if not options:
            return self.async_abort(reason="no_options")

        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = {k: v for k, v in user_input.items() if v}
            pi_discharge = any(
                chosen.get(f"{CONF_OPT_PREFIX}{r.key}") for r in ROLE_LIST if r.pi_ok and r.direction == "discharge"
            )
            if not pi_discharge:
                errors["base"] = "discharge_required"
            else:
                self._data.update(chosen)
                return self.async_create_entry(title="Avocado 22 Pro Regler", data=self._data)

        guess = guess_roles(options)
        dropdown = selector.SelectSelector(
            selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN)
        )
        fields: dict[Any, Any] = {}
        for r in ROLE_LIST:
            marker = vol.Required if r.key == "disabled" else vol.Optional
            fields[
                marker(f"{CONF_OPT_PREFIX}{r.key}", description={"suggested_value": guess.get(r.key)})
            ] = dropdown
        return self.async_show_form(step_id="modes", data_schema=vol.Schema(fields), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return AvocadoOptionsFlow()


class AvocadoOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            entity_keys = (
                CONF_MAX_SOC_NUMBER, CONF_WALLBOX, CONF_ACTUAL_POWER, CONF_PV_POWER, CONF_MIN_TEMP, CONF_HOY_TOPIC
            )
            data = {k: int(v) for k, v in user_input.items() if k not in entity_keys}
            # Immer speichern: leer ("") = automatisch erkennen. Überschreibt auch einen Wert aus
            # älteren Versionen, in denen das Feld noch in der Einrichtung stand.
            data[CONF_MAX_SOC_NUMBER] = user_input.get(CONF_MAX_SOC_NUMBER) or ""
            data[CONF_WALLBOX] = user_input.get(CONF_WALLBOX) or ""  # leer = keine Wallbox
            data[CONF_ACTUAL_POWER] = user_input.get(CONF_ACTUAL_POWER) or ""  # leer = automatisch
            data[CONF_PV_POWER] = user_input.get(CONF_PV_POWER) or ""  # leer = automatisch
            data[CONF_MIN_TEMP] = user_input.get(CONF_MIN_TEMP) or ""  # leer = automatisch
            data[CONF_HOY_TOPIC] = str(user_input.get(CONF_HOY_TOPIC) or "").strip()  # leer = keine Hoymiles-Anbindung
            return self.async_create_entry(data=data)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_INTERVAL, default=opts.get(CONF_INTERVAL, DEFAULT_INTERVAL)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=2, max=60, step=1, unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_TIMEOUT, default=opts.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=30, max=3600, step=10, unit_of_measurement="s",
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                vol.Optional(
                    CONF_MAX_SOC_NUMBER,
                    description={
                        "suggested_value": (
                            opts[CONF_MAX_SOC_NUMBER]
                            if CONF_MAX_SOC_NUMBER in opts
                            else self.config_entry.data.get(CONF_MAX_SOC_NUMBER)
                        )
                        or None
                    },
                ): _entity("number"),
                vol.Optional(
                    CONF_WALLBOX,
                    description={"suggested_value": self._current(CONF_WALLBOX)},
                ): _entity("sensor", "power"),
                vol.Optional(
                    CONF_ACTUAL_POWER,
                    description={"suggested_value": self._current(CONF_ACTUAL_POWER)},
                ): _entity("sensor", "power"),
                vol.Optional(
                    CONF_PV_POWER,
                    description={"suggested_value": self._current(CONF_PV_POWER)},
                ): _entity("sensor", "power"),
                vol.Optional(
                    CONF_MIN_TEMP,
                    description={"suggested_value": self._current(CONF_MIN_TEMP)},
                ): _entity("sensor", "temperature"),
                vol.Optional(
                    CONF_HOY_TOPIC,
                    description={"suggested_value": self._current(CONF_HOY_TOPIC)},
                ): selector.TextSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    def _current(self, key: str) -> str | None:
        """Aktueller Wert: Options-Flow (auch "" = bewusst geleert) vor Einrichtungsdaten."""
        opts = self.config_entry.options
        return (opts[key] if key in opts else self.config_entry.data.get(key)) or None
