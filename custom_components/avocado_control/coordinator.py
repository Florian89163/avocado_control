"""Coordinator: liest Messwerte, ruft die Regelung auf, schreibt in die Solakon-Entitäten."""
from __future__ import annotations

import asyncio
import dataclasses
import logging
from datetime import timedelta
from time import monotonic
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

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
    GRID_STALE_S,
    HOY_REFRESH_S,
    MODE_LOST_CYCLES,
    STORE_VERSION,
)
from .controller import CHARGE, DISCHARGE, IDLE, Controller, Decision, Settings
from .roles import ROLE_LIST, ROLES, pick_actual_power_entity, pick_max_soc_entity, pick_pv_power_entity

_LOGGER = logging.getLogger(__name__)

type AvocadoConfigEntry = ConfigEntry["AvocadoCoordinator"]


class AvocadoCoordinator(DataUpdateCoordinator[Decision]):
    """Regelkreis für den Avocado 22 Pro (über die Solakon-ONE-Entitäten)."""

    config_entry: AvocadoConfigEntry

    def __init__(self, hass: HomeAssistant, entry: AvocadoConfigEntry) -> None:
        self.conf: dict[str, Any] = {**entry.data, **entry.options}
        self.interval = int(self.conf.get(CONF_INTERVAL, DEFAULT_INTERVAL))
        self.timeout = int(self.conf.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=self.interval),
        )
        self.controller = Controller()
        self.settings = Settings()
        # Sichere Voreinstellung: aus + Simulation, bis der Nutzer bewusst freigibt
        self.enabled = False
        self.dry_run = True
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._last_option: str | None = None
        self._last_power: int | None = None
        self._mode_lost = 0  # Zyklen in Folge, in denen das Gerät nicht den geschriebenen Modus meldet
        self._was_active = False
        self.active_role: str | None = None
        self.grid_w: float | None = None
        self.error_w: float | None = None
        # Wallbox: im Options-Flow gewählt ("" = keine); None-Wert = Sensor gerade nicht lesbar
        self.wallbox_entity: str | None = self.conf.get(CONF_WALLBOX) or None
        self.wallbox_w: float | None = None
        # Ist-Leistung des Solakon (fürs Überschussladen): Options-Flow, sonst automatisch am Gerät gesucht
        self.actual_entity: str | None = self.conf.get(CONF_ACTUAL_POWER) or None
        self.actual_auto = False
        self.actual_w: float | None = None
        # PV-Leistung des Solakon (für die PV-Reserve): Options-Flow, sonst automatisch am Gerät gesucht
        self.pv_entity: str | None = self.conf.get(CONF_PV_POWER) or None
        self.pv_auto = False
        self.pv_w: float | None = None
        self._saved_pv_cycle: bool | None = None
        # Gezieltes Netzladen in kWh: Zuwachs des AC-Ladezählers am Gerät, solange der Regler aus dem Netz lädt
        self.energy_entity: str | None = None  # in async_load am Gerät gesucht
        self.grid_charge_kwh = 0.0
        self._energy_last: float | None = None
        self._grid_charging = False
        # Kälteste Zelle (für den Frostschutz): Options-Flow, sonst automatisch am Gerät gesucht
        self.temp_entity: str | None = self.conf.get(CONF_MIN_TEMP) or None
        self.temp_auto = False
        self.temp_c: float | None = None
        # Hoymiles (Ahoy-DTU über MQTT): Topic aus dem Options-Flow ("" = keine Anbindung)
        self.hoy_topic: str = str(self.conf.get(CONF_HOY_TOPIC) or "").strip()
        self.hoy_last_w: int | None = None  # zuletzt gesendetes Limit; None = Hoymiles nicht von uns begrenzt
        self._hoy_sent_at: float | None = None
        self._cycle = 0
        self._orig_max_soc: float | None = None  # Gerätewert vor unserem Eingriff
        # Ladelimit am Solakon: im Options-Flow fest gewählt, sonst in async_load automatisch gesucht
        self.device_max_soc_entity: str | None = self.conf.get(CONF_MAX_SOC_NUMBER) or None
        self.device_max_soc_auto = False
        self._last_run: float | None = None
        # Schalter „Steuerung durch Home Assistant“ (Solakon ≥ 2.0): in async_load am Gerät gesucht
        self.ha_control_entity: str | None = None
        self._timeout_every = max(1, int(self.timeout / 2 / self.interval))

        # Zuordnung Rolle -> Optionsname der Solakon-Select-Entität
        self.role_options: dict[str, str] = {
            r.key: self.conf[f"{CONF_OPT_PREFIX}{r.key}"]
            for r in ROLE_LIST
            if self.conf.get(f"{CONF_OPT_PREFIX}{r.key}")
        }

    # ----------------------------------------------------------- Rollen
    def available_roles(self, *, pi_only: bool = False, direction: str | None = None) -> list[str]:
        """Zugeordnete Rollen (ohne 'Aus'), optional gefiltert."""
        return [
            r.key
            for r in ROLE_LIST
            if self.role_usable(r.key)
            and r.key != "disabled"
            and (not pi_only or r.pi_ok)
            and (direction is None or r.direction == direction)
        ]

    def effective_role(self, wanted: str, direction: str) -> str | None:
        """Gewünschte Rolle, sonst die erste passende zugeordnete."""
        pool = self.available_roles(pi_only=True, direction=direction)
        if wanted in pool:
            return wanted
        return pool[0] if pool else None

    def role_usable(self, key: str) -> bool:
        """Rolle zugeordnet und vom Fernsteuer-Select angeboten.

        Solakon ≥ 2.0 bietet nur noch "0", "1", "3" an; früher zugeordnete Modi (5, 7, …) würden abgelehnt.
        Solange der Select nicht lesbar ist (z. B. beim Start), gilt jede zugeordnete Rolle.
        """
        option = self.role_options.get(key)
        if option is None:
            return False
        state = self.hass.states.get(self.conf[CONF_MODE_SELECT])
        offered = state.attributes.get("options") if state is not None else None
        return not offered or option in offered

    def solakon_controls(self) -> bool:
        """True, wenn die Solakon-Integration selbst steuert (Schalter „Steuerung durch Home Assistant“ an)."""
        if not self.ha_control_entity:
            return False
        state = self.hass.states.get(self.ha_control_entity)
        return state is not None and state.state == "on"

    @property
    def remote_active(self) -> bool:
        """True, wenn der Regler die Fernsteuerung des Geräts gerade übernommen hat."""
        return (
            self._was_active
            and not self.dry_run
            and self._last_option != self.role_options.get("disabled")
        )

    # ----------------------------------------------------------- Persistenz
    def _detect_device_max_soc(self) -> str | None:
        """Max-SoC-Limit am selben Gerät wie der Fernsteuer-Modus suchen (Solakon: Maximaler Ladestand)."""
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        select = reg.async_get(self.conf[CONF_MODE_SELECT])
        if select is None or select.device_id is None:
            return None
        candidates: list[tuple[str, str, str | None]] = []
        for ent in er.async_entries_for_device(reg, select.device_id):
            if ent.domain != "number":
                continue
            state = self.hass.states.get(ent.entity_id)
            unit = state.attributes.get("unit_of_measurement") if state else ent.unit_of_measurement
            text = " ".join(
                filter(None, [ent.entity_id, ent.original_name, ent.name, ent.translation_key])
            )
            candidates.append((ent.entity_id, text, unit))
        return pick_max_soc_entity(candidates)

    def _detect_by_key(self, domain: str, key: str) -> str | None:
        """Entität am Gerät des Fernsteuer-Selects über den festen Schlüssel der Solakon-Integration suchen."""
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        select = reg.async_get(self.conf[CONF_MODE_SELECT])
        if select is None or select.device_id is None:
            return None
        return next(
            (
                ent.entity_id
                for ent in er.async_entries_for_device(reg, select.device_id)
                if ent.domain == domain and (ent.unique_id or "").endswith(f"_{key}")
            ),
            None,
        )

    def _device_sensors(self) -> list[tuple[str, str | None, str | None]]:
        """Sensoren am selben Gerät wie der Fernsteuer-Modus: (entity_id, Originalname, device_class)."""
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        select = reg.async_get(self.conf[CONF_MODE_SELECT])
        if select is None or select.device_id is None:
            return []
        return [
            (ent.entity_id, ent.original_name, ent.original_device_class)
            for ent in er.async_entries_for_device(reg, select.device_id)
            if ent.domain == "sensor"
        ]

    def _detect_actual_power(self) -> str | None:
        """Ist-Leistung (Solakon: "Leistung") am Gerät suchen."""
        return pick_actual_power_entity(self._device_sensors())

    def _detect_pv_power(self) -> str | None:
        """PV-Leistung (Solakon: "PV Leistung") am Gerät suchen."""
        return pick_pv_power_entity(self._device_sensors())

    async def async_load(self) -> None:
        if self.actual_entity is None:
            try:
                self.actual_entity = self._detect_actual_power()
            except Exception:  # noqa: BLE001 – Erkennung ist optional
                _LOGGER.debug("Ist-Leistung des Geräts nicht automatisch gefunden", exc_info=True)
            self.actual_auto = self.actual_entity is not None
            if self.actual_auto:
                _LOGGER.info("Ist-Leistung automatisch erkannt: %s", self.actual_entity)
        if self.pv_entity is None:
            try:
                self.pv_entity = self._detect_pv_power()
            except Exception:  # noqa: BLE001 – Erkennung ist optional
                _LOGGER.debug("PV-Leistung des Geräts nicht automatisch gefunden", exc_info=True)
            self.pv_auto = self.pv_entity is not None
            if self.pv_auto:
                _LOGGER.info("PV-Leistung automatisch erkannt: %s", self.pv_entity)
        if self.temp_entity is None:
            try:
                self.temp_entity = self._detect_by_key("sensor", "bms1_min_temp")
            except Exception:  # noqa: BLE001 – Erkennung ist optional
                _LOGGER.debug("Zelltemperatur des Geräts nicht automatisch gefunden", exc_info=True)
            self.temp_auto = self.temp_entity is not None
            if self.temp_auto:
                _LOGGER.info("Zelltemperatur automatisch erkannt: %s", self.temp_entity)
        if self.device_max_soc_entity is None:
            try:
                self.device_max_soc_entity = self._detect_device_max_soc()
            except Exception:  # noqa: BLE001 – Erkennung ist optional
                _LOGGER.debug("Max-SoC-Limit des Geräts nicht automatisch gefunden", exc_info=True)
            self.device_max_soc_auto = self.device_max_soc_entity is not None
            if self.device_max_soc_auto:
                _LOGGER.info("Geräte-Ladelimit automatisch erkannt: %s", self.device_max_soc_entity)
        try:
            self.ha_control_entity = self._detect_by_key("switch", "home_assistant_control")
        except Exception:  # noqa: BLE001 – Erkennung ist optional (Solakon < 2.0 hat den Schalter nicht)
            _LOGGER.debug("Schalter „Steuerung durch Home Assistant“ nicht gefunden", exc_info=True)
        try:
            self.energy_entity = self._detect_by_key("sensor", "grid_total_import_energy")
        except Exception:  # noqa: BLE001 – Erkennung ist optional
            _LOGGER.debug("AC-Ladezähler des Geräts nicht gefunden", exc_info=True)
        data = await self._store.async_load()
        if not data:
            return
        self.settings.update_from_dict(data.get("settings", {}))
        self.enabled = data.get("enabled", self.enabled)
        self.dry_run = data.get("dry_run", self.dry_run)
        self._orig_max_soc = data.get("orig_max_soc")
        self.controller.pv_cycle = data.get("pv_cycle")
        self.hoy_last_w = data.get("hoy_limit_written")
        self.grid_charge_kwh = data.get("grid_charge_kwh", 0.0)
        self._saved_pv_cycle = self.controller.pv_cycle

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "settings": self.settings.to_dict(),
            "enabled": self.enabled,
            "dry_run": self.dry_run,
            "orig_max_soc": self._orig_max_soc,
            "pv_cycle": self.controller.pv_cycle,
            "hoy_limit_written": self.hoy_last_w,
            "grid_charge_kwh": self.grid_charge_kwh,
        }

    def async_save(self) -> None:
        self._store.async_delay_save(self._data_to_save, 1)

    # ----------------------------------------------------------- Regelzyklus
    def _read(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            return float(state.state)
        except ValueError:
            return None

    def _read_power_w(self, entity_id: str) -> float | None:
        """Leistung in W lesen (Sensoren in kW werden umgerechnet)."""
        value = self._read(entity_id)
        state = self.hass.states.get(entity_id)
        unit = getattr(state, "attributes", {}).get("unit_of_measurement") if state else None
        if value is not None and unit == "kW":
            value *= 1000.0
        return value

    async def _async_sync_device_max_soc(self) -> None:
        """Max-SoC am Solakon setzen (begrenzt auch das PV-Laden) und danach wiederherstellen."""
        entity = self.device_max_soc_entity
        if not entity:
            return
        s = self.settings
        active = self.enabled and not self.dry_run and s.max_soc_on and s.max_soc_device_on
        current = self._read(entity)
        if current is None:
            return
        if active:
            if self._orig_max_soc is None:
                self._orig_max_soc = current
                self.async_save()
            desired: float | None = float(s.max_soc)
        elif self._orig_max_soc is not None:
            desired = self._orig_max_soc
        else:
            return
        if abs(current - desired) >= 0.5:
            try:
                await self._set_number(entity, desired)
            except Exception:  # noqa: BLE001 – z. B. Wert außerhalb des Gerätebereichs
                _LOGGER.warning("Max-SoC %.0f %% konnte nicht am Gerät gesetzt werden", desired)
                return
        if not active:
            self._orig_max_soc = None
            self.async_save()

    async def _async_update_data(self) -> Decision:
        decision = await self._async_update_core()
        await self._async_sync_hoymiles()
        self._count_grid_charge(decision)
        s = self.settings
        if s.frost_on and self.enabled and self.temp_c is None and not self.solakon_controls():
            decision = dataclasses.replace(
                decision, reason=f"{decision.reason} (Frostschutz: Zelltemperatur fehlt)"
            )
        if s.hoymiles_on and not self.hoy_topic and self.enabled:
            decision = dataclasses.replace(
                decision, reason=f"{decision.reason} (Hoymiles: kein MQTT-Topic gewählt)"
            )
        return decision

    async def _async_update_core(self) -> Decision:
        self._cycle += 1
        self.temp_c = self._read(self.temp_entity) if self.temp_entity else None
        frost = self.controller.update_frost(self.settings, self.temp_c)
        await self._async_sync_device_max_soc()

        if self.solakon_controls():
            # Nichts schreiben, auch keine Freigabe: die Solakon-Integration schreibt dieselben Register
            # bei jedem Abruf zurück. Danach Modus und Leistung neu setzen.
            self.controller.reset()
            self._last_run = None
            self._last_option = self._last_power = None
            self._was_active = False
            self.active_role = None
            return Decision(IDLE, 0.0, "Solakon: „Steuerung durch Home Assistant“ ist an – Regler pausiert")

        if not self.enabled:
            await self.async_release()
            self.controller.reset()
            self._last_run = None
            return Decision(IDLE, 0.0, "Regler deaktiviert")

        grid = self._read(self.conf[CONF_GRID])
        # last_reported statt last_changed: ein konstanter, aber frisch gemeldeter Wert ist gültig
        grid_stale = grid is not None and (
            dt_util.utcnow() - self.hass.states.get(self.conf[CONF_GRID]).last_reported
        ) > timedelta(seconds=GRID_STALE_S)
        if grid_stale:
            grid = None
        soc = self._read(self.conf[CONF_SOC])
        wallbox = self._read_power_w(self.wallbox_entity) if self.wallbox_entity else None
        self.wallbox_w = wallbox
        actual = self._read_power_w(self.actual_entity) if self.actual_entity else None
        self.actual_w = actual
        pv = self._read_power_w(self.pv_entity) if self.pv_entity else None
        self.pv_w = pv
        if grid is not None:
            self.grid_w = grid
            excluded = self.controller.wallbox_share(self.settings, wallbox)
            self.error_w = round(grid - excluded - self.settings.target_grid_w, 1)

        s = self.settings

        if frost:
            # Vor allem anderen, auch vor dem manuellen Modus: In Fernsteuerung lädt das Gerät die Reserve
            # für seine Akkuheizung nicht nach, und Laden unter 0 °C schadet den Zellen.
            self.controller.reset()
            self._last_run = None
            temp = "aktiv" if self.temp_c is None else f"{self.temp_c:.1f} °C".replace(".", ",")
            decision = Decision(IDLE, 0.0, f"Frostschutz: {temp} – Fernsteuerung freigegeben")
            await self._async_apply(decision, None)
            return decision

        # Manueller Modus: jeder der neun Solakon-Modi mit fester Leistung, überschreibt alles
        if s.manual_on:
            role = ROLES.get(s.manual_role)
            was_blocked = self.controller.max_blocked  # Hysterese über reset() retten
            self.controller.reset()
            self.controller.max_blocked = was_blocked
            self._last_run = None
            if role is None or not self.role_usable(role.key):
                await self.async_release()
                return Decision(IDLE, 0.0, "Manuell: Modus nicht zugeordnet")
            if role.direction is None:
                decision = Decision(IDLE, 0.0, "Manuell: Aus (Gerät autonom)")
                await self._async_apply(decision, None)
                return decision
            if soc is None:
                # Failsafe: ohne SoC weder Max-SoC-Schutz noch Kontrolle über den Ladestand
                await self.async_release()
                return Decision(IDLE, 0.0, "Manuell: SoC nicht verfügbar – Fernsteuerung freigegeben")
            if role.direction == CHARGE and self.controller.update_max_soc(s, soc):
                return await self._async_hold(f"Manuell: Max-SoC ({s.max_soc:.0f} %) erreicht")
            decision = Decision(role.direction, float(s.manual_power_w), f"Manuell: {role.label}")
            await self._async_apply(decision, role.key)
            return decision

        if grid is None or soc is None:
            # Failsafe: ohne Messwerte keine Fernsteuerung
            await self.async_release()
            self.controller.reset()
            self._last_run = None
            cause = "Netzwert veraltet" if grid_stale else "Messwerte nicht verfügbar"
            return Decision(IDLE, 0.0, f"{cause} – Fernsteuerung freigegeben")

        now_m = monotonic()
        dt = self.interval if self._last_run is None else now_m - self._last_run
        self._last_run = now_m
        dt = max(0.5, min(dt, 3.0 * self.interval))
        decision = self.controller.step(
            s, grid, soc, dt_util.now().time().replace(microsecond=0), dt, wallbox_w=wallbox, actual_w=actual,
            pv_w=pv,
        )
        if self.controller.wallbox_pv_w:
            # Akku voll + Wallbox: der Regler zielt bewusst auf mehr Abgabe (PV ans Auto)
            self.error_w = round(grid - self.controller.wallbox_excluded_w + self.controller.wallbox_pv_w - s.target_grid_w, 1)
        if self.controller.surplus_active:
            # Überschuss laden hat einen eigenen Ziel-Netzwert
            used = grid - (self.controller.wallbox_excluded_w if s.wallbox_battery_first_on else 0.0)
            self.error_w = round(used - s.surplus_offset_w, 1)
        if self.controller.pv_cycle != self._saved_pv_cycle:
            self._saved_pv_cycle = self.controller.pv_cycle  # Entladezyklus übersteht Neustarts
            self.async_save()
        if self.wallbox_entity and wallbox is None and s.wallbox_exclude_on:
            # Kein Failsafe: ohne Wallbox-Wert regelt der Regler wie ohne Wallbox-Ausnahme weiter
            decision = dataclasses.replace(
                decision, reason=f"{decision.reason} (Wallbox-Sensor nicht verfügbar)"
            )
        if s.surplus_on and actual is None:
            # Ohne Ist-Leistung kein Überschussladen (Stellwertrechnung braucht sie); Rest läuft normal
            decision = dataclasses.replace(
                decision, reason=f"{decision.reason} (Ist-Leistung fehlt – kein Überschussladen)"
            )
        if self.controller.pv_reserve_limited and pv is None:
            # Kein Failsafe nötig: ohne PV-Wert gibt der Schonbetrieb einfach nichts ab
            decision = dataclasses.replace(
                decision, reason=f"{decision.reason} (PV-Leistung fehlt – keine Entladung)"
            )

        role: str | None = None
        if decision.command == DISCHARGE:
            role = self.effective_role(s.discharge_role, DISCHARGE)
        elif decision.command == CHARGE:
            role = self.effective_role(s.charge_role, CHARGE)
        if decision.command != IDLE and role is None:
            self.controller.reset()
            return await self._async_hold("Kein passender Solakon-Modus zugeordnet")

        await self._async_apply(decision, role)
        return decision

    async def _async_hold(self, reason: str) -> Decision:
        """Laden nicht möglich: bei Nulleinspeisung 0 W halten (#24), sonst oder ohne Entlademodus freigeben."""
        s = self.settings
        role = self.effective_role(s.discharge_role, DISCHARGE) if s.zero_export_on else None
        decision = Decision(IDLE if role is None else DISCHARGE, 0.0, reason)
        await self._async_apply(decision, role)
        return decision

    # ----------------------------------------------------------- Netzlade-Energie
    def _count_grid_charge(self, decision: Decision) -> None:
        """Zuwachs seit dem letzten Zyklus zählen, wenn in diesem Intervall aus dem Netz geladen wurde.

        Nach Ausfall oder Neustart gibt es keinen Bezugswert, ein Rücksprung wird nicht gezählt.
        shortcut: Meldet der Gerätezähler verzögert, fehlen am Ende eines Ladevorgangs wenige Wh;
        bei spürbarer Abweichung ein paar Zyklen nachlaufen lassen.
        """
        now = self._read(self.energy_entity) if self.energy_entity else None
        if self._grid_charging and now is not None and self._energy_last is not None and now > self._energy_last:
            self.grid_charge_kwh = round(self.grid_charge_kwh + now - self._energy_last, 3)
            self.async_save()
        self._energy_last = now
        self._grid_charging = (
            self.remote_active and decision.command == CHARGE and not self.controller.surplus_active
        )

    # ----------------------------------------------------------- Hoymiles (Ahoy, MQTT)
    async def _async_sync_hoymiles(self) -> None:
        """Hoymiles-Limit per MQTT setzen (Topic z. B. HM800/ctrl/limit/0, Payload "600W", nicht persistent).

        Geschrieben wird nur bei Änderung und alle HOY_REFRESH_S s erneut (das nicht-persistente Limit geht
        beim Neustart des Hoymiles, z. B. nachts, verloren). Regler aus, Simulation, Schalter aus,
        Failsafe oder manueller Modus: Freigabe = volles Limit, einmalig und nur wenn wir zuvor begrenzt haben.
        """
        topic = self.hoy_topic
        if not topic:
            return
        s = self.settings
        limit = self.controller.hoy_limit_w if (self.enabled and not self.dry_run and s.hoymiles_on) else None
        if limit is None:
            if self.hoy_last_w is None:
                return
            target = round(s.hoy_max_w)  # Freigabe
        else:
            target = round(limit)
        now = monotonic()
        if (
            limit is not None
            and target == self.hoy_last_w
            and self._hoy_sent_at is not None
            and now - self._hoy_sent_at < HOY_REFRESH_S
        ):
            return
        try:
            await self.hass.services.async_call(
                "mqtt", "publish", {"topic": topic, "payload": f"{target}W", "retain": False}, blocking=True
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Hoymiles-Limit konnte nicht gesendet werden (%s): %s", topic, err)
            return  # nächster Zyklus versucht es erneut
        self._hoy_sent_at = now
        new_last = None if limit is None else target
        if new_last != self.hoy_last_w:
            self.hoy_last_w = new_last
            self.async_save()

    # ----------------------------------------------------------- Schreiben
    async def _select_option(self, option: str) -> None:
        await self.hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": self.conf[CONF_MODE_SELECT], "option": option},
            blocking=True,
        )

    async def _set_number(self, entity_id: str, value: float) -> None:
        await self.hass.services.async_call(
            "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
        )

    async def _write_timeout(self) -> None:
        entity = self.conf.get(CONF_TIMEOUT_NUMBER)
        if entity:
            await self._set_number(entity, self.timeout)

    async def _async_restore_device_max_soc(self) -> None:
        entity = self.device_max_soc_entity
        if entity and self._orig_max_soc is not None:
            try:
                await self._set_number(entity, self._orig_max_soc)
            except Exception:  # noqa: BLE001
                return
            self._orig_max_soc = None
            self.async_save()

    async def async_release(self) -> None:
        """Fernsteuerung beenden (Gerät läuft wieder autonom) – nur wenn wir zuvor geschrieben haben."""
        await self._async_restore_device_max_soc()
        if not self._was_active:
            return
        await self._async_apply(Decision(IDLE, 0.0, "Freigabe"), None, force=True)
        self._was_active = False

    async def _async_apply(self, d: Decision, role: str | None, force: bool = False) -> None:
        if self.dry_run and not force:
            self.active_role = role if d.command != IDLE else None
            return
        disabled = self.role_options.get("disabled")
        if d.command == IDLE or role is None:
            option, value = disabled, 0.0
            self.active_role = None
        else:
            option = self.role_options[role]
            value = d.power_w
            # Teilen sich Lade- und Entlade-Rolle dieselbe Option, steckt die Richtung im Vorzeichen
            if ROLES[role].direction == CHARGE:
                discharge_opts = {
                    self.role_options.get(r.key) for r in ROLE_LIST if r.direction == DISCHARGE
                }
                if option in discharge_opts:
                    value = -value
            self.active_role = role
        if option is None:
            return

        # Gerät hat den Modus von selbst verlassen (z. B. Neustart): Modus, Timeout und Leistung neu schreiben
        state = self.hass.states.get(self.conf[CONF_MODE_SELECT])
        lost = (
            d.command != IDLE
            and option == self._last_option
            and state is not None
            and state.state not in (option, STATE_UNAVAILABLE, STATE_UNKNOWN)
        )
        self._mode_lost = self._mode_lost + 1 if lost else 0
        if self._mode_lost >= MODE_LOST_CYCLES:
            _LOGGER.warning("Fernsteuer-Modus am Gerät ist %s statt %s – wird neu gesetzt", state.state, option)
            self._mode_lost = 0
            self._last_option = None

        if option != self._last_option:
            # Reihenfolge laut Community: erst Modus + Timeout, dann Leistung
            await self._select_option(option)
            self._last_option = option
            self._last_power = None
            if d.command != IDLE:
                self._was_active = True
                await self._write_timeout()
                await asyncio.sleep(1)
        elif d.command != IDLE and self._cycle % self._timeout_every == 0:
            await self._write_timeout()

        if d.command != IDLE:
            target = round(value)
            if target != self._last_power:
                await self._set_number(self.conf[CONF_POWER_NUMBER], target)
                self._last_power = target
