"""Reine Regelungslogik für den Avocado 22 Pro – ohne Home-Assistant-Abhängigkeiten.

Alle Leistungen in Watt. Netzleistung: positiv = Bezug, negativ = Einspeisung.
Jede Funktion hat einen eigenen Schalter in den Settings (*_on). Priorität pro Zyklus:
  1. Netzladen (dauerhaft, bis Ziel-SoC)
  2. Winter: Netzladen im Zeitfenster (bis Winter-Ziel-SoC)
  3. Nulleinspeisung (PI-Regler); im Winter mit höherer SoC-Reserve und gedrosselter Entladung.
     Optional wird die Wallbox-Leistung vorher aus dem Netzwert herausgerechnet (Akku lädt nicht ins Auto).
  4. sonst Leerlauf (Gerät läuft autonom)
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import time

IDLE = "idle"
CHARGE = "charge"
DISCHARGE = "discharge"

MAX_KI_DT = 0.8  # Schutz: ki*dt darf nie größer werden (Stabilität bei langen Intervallen)


@dataclass
class Settings:
    # --- Funktionsschalter -------------------------------------------------
    zero_export_on: bool = True  # Nulleinspeisung
    grid_charge_on: bool = False  # Netzladen bis Ziel-SoC
    winter_on: bool = False  # Winter-Modus (höhere Reserve, gedrosselte Entladung)
    winter_grid_charge_on: bool = True  # Winter: Netzladen im Zeitfenster
    soc_reserve_on: bool = True  # Min-SoC-Schutz beachten
    max_soc_on: bool = False  # Lade-Softstop: Regler beendet sein eigenes Laden bei max_soc
    max_soc_device_on: bool = False  # optional: Softstop auch als Ladelimit am Gerät setzen (deckelt PV-Laden)
    deadband_on: bool = True  # Totband verwenden
    rate_limit_on: bool = True  # Änderungsbegrenzung pro Zyklus
    idle_release_on: bool = True  # Fernsteuerung bei Leerlauf freigeben
    wallbox_exclude_on: bool = True  # Wallbox-Leistung aus dem Netzwert herausrechnen (Akku lädt nicht ins Auto)
    # --- Solakon-Modi je Funktion + manueller Modus ------------------------
    discharge_role: str = "inv_discharge_pv"  # Modus für die Nulleinspeisung
    charge_role: str = "inv_charge_pv"  # Modus für das Netzladen
    manual_on: bool = False  # manueller Modus überschreibt alle Funktionen
    manual_role: str = "inv_discharge_pv"
    manual_power_w: float = 0.0
    # --- Nulleinspeisung ---------------------------------------------------
    target_grid_w: float = 20.0  # gewünschter Netzbezug (kleiner Puffer gegen Einspeisung)
    deadband_w: float = 15.0
    kp: float = 0.3  # P-Anteil: sofortige Reaktion auf Laständerungen
    ki: float = 0.08  # I-Anteil in 1/s (pro Zyklus: ki * Intervall)
    max_step_w: float = 400.0
    max_discharge_w: float = 800.0
    start_import_w: float = 30.0  # ab diesem Netzbezug startet die Entladung aus dem Leerlauf
    idle_cycles: float = 6.0  # Zyklen mit Sollwert 0, dann Fernsteuerung freigeben
    min_soc: float = 10.0
    max_soc: float = 95.0  # Obergrenze fürs Laden (Netz/Winter/manuell, optional auch am Gerät)
    soc_hysteresis: float = 3.0
    wallbox_battery_w: float = 0.0  # so viel W darf der Akku trotzdem zur Wallbox beitragen
    # --- Netzladen ---------------------------------------------------------
    max_charge_w: float = 1200.0
    grid_charge_power_w: float = 1000.0
    grid_charge_target_soc: float = 80.0
    # --- Winter ------------------------------------------------------------
    winter_min_soc: float = 30.0
    winter_target_soc: float = 60.0
    winter_max_discharge_w: float = 600.0
    winter_window_start: time = time(1, 0)
    winter_window_end: time = time(5, 0)

    def to_dict(self) -> dict:
        out = {}
        for f in fields(self):
            v = getattr(self, f.name)
            out[f.name] = v.strftime("%H:%M") if isinstance(v, time) else v
        return out

    def update_from_dict(self, data: dict) -> None:
        for f in fields(self):
            if f.name not in data:
                continue
            v = data[f.name]
            cur = getattr(self, f.name)
            if isinstance(cur, time):
                h, m = str(v).split(":")[:2]
                v = time(int(h), int(m))
            elif isinstance(cur, bool):
                v = bool(v)
            setattr(self, f.name, v)


@dataclass(frozen=True)
class Decision:
    command: str  # idle | charge | discharge
    power_w: float  # Betrag, immer >= 0
    reason: str


def in_window(now: time, start: time, end: time) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end  # Fenster über Mitternacht


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class Controller:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._cmd = IDLE
        self._setpoint = 0.0
        self._idle_count = 0
        self._prev_error = 0.0
        self.soc_blocked = False  # öffentlich für Diagnose-Entitäten
        self.grid_done = False
        self.max_blocked = False  # Max-SoC erreicht (Laden gesperrt)
        self.wallbox_excluded_w = 0.0  # zuletzt aus dem Netzwert herausgerechnete Wallbox-Leistung

    def update_max_soc(self, s: Settings, soc: float) -> bool:
        """Max-SoC-Sperre mit Hysterese aktualisieren; True = Laden gesperrt."""
        if not s.max_soc_on:
            self.max_blocked = False
        elif self.max_blocked:
            if soc < s.max_soc - s.soc_hysteresis:
                self.max_blocked = False
        elif soc >= s.max_soc:
            self.max_blocked = True
        return self.max_blocked

    @staticmethod
    def wallbox_share(s: Settings, wallbox_w: float | None) -> float:
        """Anteil der Wallbox, den der Akku NICHT decken soll (wird vom Netzbezug abgezogen)."""
        if not s.wallbox_exclude_on or wallbox_w is None:
            return 0.0
        return max(0.0, wallbox_w - max(0.0, s.wallbox_battery_w))

    def _battery_flow(self) -> float:
        """Batterieleistung aus Sicht des Netzes: Laden erhöht den Bezug."""
        if self._cmd == CHARGE:
            return self._setpoint
        if self._cmd == DISCHARGE:
            return -self._setpoint
        return 0.0

    def _set(self, cmd: str, power: float, reason: str) -> Decision:
        self._cmd = cmd
        self._setpoint = power if cmd != IDLE else 0.0
        return Decision(cmd, round(self._setpoint, 1), reason)

    # ------------------------------------------------------------------ Hauptzyklus
    def step(
        self,
        s: Settings,
        grid_w: float,
        soc: float,
        now: time,
        dt: float = 5.0,
        wallbox_w: float | None = None,
    ) -> Decision:
        self.update_max_soc(s, soc)
        # Wallbox ausnehmen: der Akku regelt nur auf den Bezug ohne Wallbox (abzüglich erlaubtem Akku-Anteil)
        self.wallbox_excluded_w = self.wallbox_share(s, wallbox_w)
        grid_w -= self.wallbox_excluded_w
        if s.grid_charge_on:
            d = self._grid_charge(s, soc, s.grid_charge_target_soc)
            if d:
                return d

        if (
            s.winter_on
            and s.winter_grid_charge_on
            and in_window(now, s.winter_window_start, s.winter_window_end)
        ):
            d = self._grid_charge(s, soc, s.winter_target_soc)
            if d:
                return d

        if not s.zero_export_on:
            # War zuvor Laden aktiv, sauber in den Leerlauf
            self._idle_count = 0
            return self._set(IDLE, 0.0, "Nulleinspeisung aus – Leerlauf")

        min_soc = s.winter_min_soc if s.winter_on else s.min_soc
        max_discharge = (
            min(s.max_discharge_w, s.winter_max_discharge_w) if s.winter_on else s.max_discharge_w
        )
        return self._zero_export(s, grid_w, soc, min_soc, max_discharge, dt)

    # ------------------------------------------------------------------ Netzladen
    def _grid_charge(self, s: Settings, soc: float, target: float) -> Decision | None:
        if self.max_blocked:
            # Max-SoC-Begrenzer: nicht (weiter) laden; Netzladen gilt als erledigt
            self.grid_done = True
            return None
        if self.grid_done:
            if soc < target - s.soc_hysteresis:
                self.grid_done = False
            else:
                return None
        elif soc >= target:
            self.grid_done = True
            return None

        self.soc_blocked = False
        power = min(s.grid_charge_power_w, s.max_charge_w)
        return self._set(CHARGE, round(power), f"Netzladen bis {target:.0f} %")

    # ------------------------------------------------------------- Nulleinspeisung
    def _zero_export(
        self,
        s: Settings,
        grid_w: float,
        soc: float,
        min_soc: float,
        max_discharge: float,
        dt: float,
    ) -> Decision:
        # War zuvor Netzladen aktiv, Batterieanteil aus der Messung herausrechnen.
        if self._cmd == CHARGE:
            grid_w -= self._battery_flow()
            self._cmd, self._setpoint = IDLE, 0.0

        # SoC-Reserve mit Hysterese (abschaltbar)
        if not s.soc_reserve_on:
            self.soc_blocked = False
        elif self.soc_blocked:
            if soc >= min_soc + s.soc_hysteresis:
                self.soc_blocked = False
        elif soc <= min_soc:
            self.soc_blocked = True
        if self.soc_blocked:
            return self._set(IDLE, 0.0, f"SoC-Reserve ({min_soc:.0f} %) erreicht")

        error = grid_w - s.target_grid_w  # > 0: zu viel Bezug

        if self._cmd != DISCHARGE:
            if grid_w <= s.start_import_w:
                return self._set(IDLE, 0.0, "Leerlauf – kein relevanter Netzbezug")
            self._idle_count = 0
            self._prev_error = error
            return self._set(
                DISCHARGE, _clamp(error, 0.0, max_discharge), "Nulleinspeisung gestartet"
            )

        # PI-Regler in Geschwindigkeitsform (stoßfrei, Anti-Windup durch Begrenzung des Sollwerts):
        #   du = Kp * (e - e_alt) + Ki * dt * e
        deadband = s.deadband_w if s.deadband_on else 0.0
        setpoint = self._setpoint
        if abs(error) > deadband:
            ki_dt = min(s.ki * dt, MAX_KI_DT)
            du = s.kp * (error - self._prev_error) + ki_dt * error
            if s.rate_limit_on:
                du = _clamp(du, -s.max_step_w, s.max_step_w)
            setpoint += du
        self._prev_error = error
        setpoint = _clamp(setpoint, 0.0, max_discharge)

        if setpoint <= 0.0 and s.idle_release_on:
            self._idle_count += 1
            if self._idle_count >= s.idle_cycles:
                return self._set(IDLE, 0.0, "Kein Bedarf – Fernsteuerung freigegeben")
        else:
            self._idle_count = 0
        return self._set(DISCHARGE, round(setpoint), "Nulleinspeisung (PI)")
