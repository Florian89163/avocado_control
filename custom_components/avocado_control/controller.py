"""Reine Regelungslogik für den Avocado 22 Pro – ohne Home-Assistant-Abhängigkeiten.

Alle Leistungen in Watt. Netzleistung: positiv = Bezug, negativ = Einspeisung.
Jede Funktion hat einen eigenen Schalter in den Settings (*_on). Der Frostschutz (update_frost) geht allem vor,
auch dem manuellen Modus; der Coordinator prüft ihn vor step(). Priorität pro Zyklus:
  1. Netzladen (dauerhaft, bis Ziel-SoC)
  2. Winter: Netzladen im Zeitfenster (bis Winter-Ziel-SoC)
  3. Überschuss laden (AC): bei Einspeisung den Überschuss (z. B. Hoymiles an der Steckdose) in den
     Akku laden – Stellwertrechnung auf Ist-Basis, kein PI (Verfahren der Solakon-Nulleinspeisung)
  4. Nulleinspeisung (PI-Regler); im Winter mit höherer SoC-Reserve und gedrosselter Entladung.
     PV-Reserve (optional): nach Erreichen der SoC-Reserve entlädt der Akku erst wieder, wenn er über
     die Zyklus-Schwelle geladen ist; bis dahin gibt das Gerät höchstens PV − Reserve ab.
     Optional wird die Wallbox-Leistung vorher aus dem Netzwert herausgerechnet (Akku lädt nicht ins Auto).
  5. sonst Leerlauf (Gerät läuft autonom)
Unabhängig davon (jeden Zyklus): Hoymiles-Limit. Ab hoy_throttle_soc fest auf dem Festwert, damit der Solakon
Vorrang hat (_hoymiles_hold). Darunter: Akku nicht voll → volle Leistung, außer es wird trotz
Überschussladen weiter eingespeist (Akku nimmt nicht alles an) → schrittweise senken. Akku voll → Festwert;
Reicht die PV des Solakon nicht und er würde den Akku anzapfen, oder bleibt Netzbezug übrig, hebt der Hoymiles
sein Limit schrittweise an.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import time

IDLE = "idle"
CHARGE = "charge"
DISCHARGE = "discharge"

MAX_KI_DT = 0.8  # Schutz: ki*dt darf nie größer werden (Stabilität bei langen Intervallen)
DEVICE_MAX_CHARGE_W = 1200.0  # AC-Ladegrenze des Solakon ONE
RAMP_TOLERANCE_W = 15.0  # Ist-Ladeleistung so weit unter dem Sollwert = Gerät fährt noch hoch
BIAS_CYCLES = 3  # so viele ruhige Zyklen, bis der Geräteversatz (Ist − Sollwert) gemessen wird
BIAS_MAX_W = 150.0  # größere Abweichungen gelten nicht als Geräteversatz
PV_PROBE_W = 50.0  # Akku voll + Wallbox: so viel über der gemessenen PV anfordern (PV ist dann abgeregelt)
HOY_DRAW_TOL_W = 20.0  # Akku-Bezug (Abgabe − PV) bzw. Netzbezug darunter gilt als 0 → Hoymiles-Limit nicht anheben
HOY_IMPORT_CYCLES = 12  # so lange muss Netzbezug anstehen, bis der Hoymiles anhebt (der Solakon hat Vorrang)
HOY_SURPLUS_CYCLES = 12  # Einspeisung trotz Überschussladen: länger als das Hochfahren des Geräts (~35 s)
HOY_SOC_HYST = 2.0  # Akkustand-Drosselung: erst so weit unter der Schwelle wieder volles Limit
HOY_HOLD_IMPORT_CYCLES = 60  # über der Schwelle: so lange (5 min bei 5 s) Netzbezug, bis das Limit steigt
HOY_HOLD_STEP_W = 300.0  # ... und dann in großen Stufen, damit es nicht pendelt
PROBE_PAUSE_CYCLES = 12  # nach einer Probe, bei der die PV nicht mithielt, so viele Zyklen nicht erneut proben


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
    surplus_on: bool = False  # Überschuss (Einspeisung) per AC-Laden in den Akku
    pv_reserve_on: bool = False  # PV-Reserve: unter der Zyklus-Schwelle nur PV weitergeben (Akku schonen)
    wallbox_battery_first_on: bool = False  # Wallbox lädt: Solarstrom erst in den Akku, bei vollem Akku PV ans Auto
    battery_priority_on: bool = False  # Akku zuerst: nicht entladen, alle PV in den Akku, bis er voll ist
    frost_on: bool = True  # Frostschutz: bei kalten Zellen Fernsteuerung freigeben, nicht laden
    hoymiles_on: bool = False  # Hoymiles (Ahoy-DTU) per Limit führen: Akku voll → Festwert, sonst voll
    # --- Solakon-Modi je Funktion + manueller Modus ------------------------
    discharge_role: str = "inv_discharge_pv"  # Modus für die Nulleinspeisung
    charge_role: str = "inv_charge_pv"  # Modus für das Netzladen
    manual_on: bool = False  # manueller Modus überschreibt alle Funktionen
    manual_role: str = "inv_discharge_pv"
    manual_power_w: float = 0.0
    # --- Nulleinspeisung ---------------------------------------------------
    target_grid_w: float = 20.0  # Ziel am Netz: + kleiner Bezug als Puffer, − etwas Einspeisung (Batterie speist ein)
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
    # --- PV-Reserve (Akku-Schonung) -----------------------------------------
    pv_reserve_soc: float = 60.0  # ab diesem SoC wieder voll entladen (bis zur SoC-Reserve)
    pv_reserve_w: float = 50.0  # so viel PV bleibt im Schonbetrieb für den Akku
    # --- Hoymiles-Limit (Ahoy-DTU) -------------------------------------------
    hoy_max_w: float = 1200.0  # volles Limit = AC-Ladegrenze des Solakon, solange der Akku laden kann
    hoy_base_w: float = 120.0  # Festwert bei vollem Akku und ab hoy_throttle_soc
    hoy_throttle_soc: float = 83.0  # ab diesem SoC auf den Festwert drosseln (100 = aus)
    hoy_step_w: float = 50.0  # Schrittweite beim Anheben/Absenken
    hoy_interval_cycles: float = 3.0  # Mindestabstand zwischen zwei Limit-Änderungen (Hoymiles ist träge)
    hoy_retry_cycles: float = 60.0  # so lange gehalten, dann versuchsweise einen Schritt zurück Richtung Festwert
    hoy_export_w: float = 50.0  # Einspeisung darüber zählt als „zu viel“
    hoy_export_cycles: float = 6.0  # so viele Zyklen darf der Hoymiles einspeisen, dann Limit senken
    # --- Netzladen ---------------------------------------------------------
    max_charge_w: float = 1200.0  # Obergrenze für Netz- und Überschussladen (Gerät: max. 1200 W AC)
    grid_charge_power_w: float = 1000.0
    grid_charge_target_soc: float = 80.0
    # --- Überschuss laden (AC) ----------------------------------------------
    surplus_max_w: float = 800.0  # Obergrenze der AC-Ladeleistung (Gerät: 1200 W)
    surplus_offset_w: float = -30.0  # Ziel-Netzwert beim Laden (negativ = etwas Einspeisung bleibt)
    surplus_hysteresis_w: float = 50.0  # Start unter min(Offset, 0) − Hyst., Ende ab Offset + Hyst.
    surplus_min_w: float = 50.0  # kleinere Ladesollwerte hält das Gerät nicht ruhig -> 0
    # --- Winter ------------------------------------------------------------
    winter_min_soc: float = 30.0
    winter_target_soc: float = 60.0
    winter_max_discharge_w: float = 600.0
    winter_window_start: time = time(1, 0)
    winter_window_end: time = time(5, 0)
    # --- Frostschutz (kälteste Zelle, °C) ------------------------------------
    frost_below_c: float = 2.0  # darunter freigeben (Empfehlung der Solakon-Integration)
    frost_resume_c: float = 5.0  # ab hier wieder regeln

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
        # Ältere Versionen erlaubten bis 2200 W; Fernsteuer-Leistung und AC-Laden des Geräts: max. 1200 W
        self.max_charge_w = min(self.max_charge_w, DEVICE_MAX_CHARGE_W)
        self.grid_charge_power_w = min(self.grid_charge_power_w, DEVICE_MAX_CHARGE_W)
        self.manual_power_w = min(self.manual_power_w, DEVICE_MAX_CHARGE_W)  # Fernsteuer-Leistung: max. 1200 W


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
        # Entladezyklus der PV-Reserve: True = voll entladen erlaubt, False = nur PV, None = unbekannt.
        # Bewusst nicht in reset(): beschreibt den Akku, nicht den Regelkreis (wird persistiert).
        self.pv_cycle: bool | None = None
        self.frost_active = False  # ebenfalls nicht in reset(): sonst ginge die Hysterese verloren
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
        self.surplus_active = False  # Überschuss-Lade-Session läuft
        self.surplus_bias_w = 0.0  # gemessener Geräteversatz: Ist-Ladeleistung − Sollwert
        self._surplus_calm = 0
        self._surplus_last = 0.0  # Ist-Ladeleistung im letzten Zyklus
        self.surplus_full = False  # Ladeziel erreicht, Neustart erst unter Ziel − Hysterese
        self.surplus_headroom_w = 0.0  # so viel AC-Ladeleistung könnte der Akku noch zusätzlich aufnehmen
        self.pv_reserve_limited = False  # Entladung gerade auf PV − Reserve begrenzt
        self.pv_reserve_cap_w: float | None = None  # zuletzt gültige Obergrenze im Schonbetrieb
        self.battery_full = False  # Akku voll (Softstop bzw. 100 %), mit Hysterese – für "Akku zuerst"
        self.wallbox_pv_w = 0.0  # so viel PV gibt der Solakon gerade zusätzlich an die Wallbox ab
        self._probe_wait = 0
        self.hoy_limit_w: float | None = None  # gewünschtes Hoymiles-Limit (None = Funktion aus / unbekannt)
        self._hoy_was_full = False
        self.hoy_throttled = False  # Akkustand über der Schwelle (mit Hysterese)
        self._hoy_holding = False
        self._hoy_wait = 0  # Zyklen bis zur nächsten erlaubten Änderung
        self._hoy_since_raise = 0
        self._hoy_export_count = 0
        self._hoy_import_count = 0

    def update_hoymiles(
        self, s: Settings, grid_raw: float, actual_w: float | None, pv_w: float | None, soc: float
    ) -> None:
        """Hoymiles-Limit nachführen (setzt hoy_limit_w).

        Akku nicht voll: volle Leistung, siehe _hoymiles_not_full. Akku voll: Festwert. Der Solakon regelt den Rest (Nulleinspeisung).
        Reicht seine PV nicht (Abgabe > PV, er würde den Akku anzapfen), hebt der Hoymiles sein Limit um
        je einen Schritt an; ebenso, wenn der Solakon den Netzbezug nicht selbst deckt (z. B. an seiner
        Leistungsgrenze) und er HOY_IMPORT_CYCLES lang ansteht. Zurück Richtung Festwert: bei dauernder
        Einspeisung (nach hoy_export_cycles) und versuchsweise nach hoy_retry_cycles. Fehlen Ist- oder PV-Wert, bleibt das Limit stehen.
        """
        if not s.hoymiles_on:
            self.hoy_limit_w = None
            return
        base = min(s.hoy_base_w, s.hoy_max_w)
        if soc >= s.hoy_throttle_soc:
            self.hoy_throttled = True
        elif soc < s.hoy_throttle_soc - HOY_SOC_HYST and self.hoy_throttled:
            self.hoy_throttled, self.hoy_limit_w = False, None  # None: unten sofort wieder volles Limit
        if not self.battery_full and self.hoy_throttled:
            self._hoymiles_hold(s, grid_raw)
            return
        self._hoy_holding = False
        if not self.battery_full:
            if self._hoy_was_full or self.hoy_limit_w is None or not s.surplus_on:
                self.hoy_limit_w = s.hoy_max_w
                self._hoy_was_full = False
                self._hoy_wait = self._hoy_since_raise = self._hoy_export_count = self._hoy_import_count = 0
            self._hoymiles_not_full(s, grid_raw, actual_w, pv_w)
            return
        if not self._hoy_was_full or self.hoy_limit_w is None:
            self._hoy_was_full = True  # gerade voll geworden: sofort auf den Festwert
            self.hoy_limit_w = base
            self._hoy_wait = self._hoy_since_raise = self._hoy_export_count = self._hoy_import_count = 0
        self.hoy_limit_w = min(self.hoy_limit_w, s.hoy_max_w)
        self._hoy_since_raise += 1
        self._hoy_export_count = self._hoy_export_count + 1 if grid_raw < -s.hoy_export_w else 0
        grid_import = grid_raw - s.target_grid_w
        self._hoy_import_count = self._hoy_import_count + 1 if grid_import > HOY_DRAW_TOL_W else 0
        if self._hoy_wait > 0:
            self._hoy_wait -= 1
            return
        own = (
            max(0.0, actual_w) if actual_w is not None
            else (self._setpoint if self._cmd == DISCHARGE else 0.0)
        )
        draw = own - pv_w if actual_w is not None and pv_w is not None else None
        interval = max(1, round(s.hoy_interval_cycles))
        step = max(0.0, s.hoy_step_w)
        missing = draw or 0.0
        if draw is not None and self._hoy_import_count >= HOY_IMPORT_CYCLES:
            missing = max(missing, grid_import)
        if missing > HOY_DRAW_TOL_W and self.hoy_limit_w < s.hoy_max_w:
            self.hoy_limit_w = min(s.hoy_max_w, self.hoy_limit_w + min(step, missing))
            self._hoy_wait, self._hoy_since_raise, self._hoy_export_count = interval, 0, 0
        elif self.hoy_limit_w > base and (
            self._hoy_export_count >= s.hoy_export_cycles or self._hoy_since_raise >= s.hoy_retry_cycles
        ):
            self.hoy_limit_w = max(base, self.hoy_limit_w - step)
            self._hoy_wait, self._hoy_since_raise = interval, 0  # Einspeise-Zähler bleibt: weiter senken, bis Ruhe

    def _hoymiles_hold(self, s: Settings, grid_raw: float) -> None:
        """Akku fast voll: Festwert halten. Nur langer Netzbezug hebt an, längere Einspeisung senkt wieder."""
        base = min(s.hoy_base_w, s.hoy_max_w)
        if not self._hoy_holding or self.hoy_limit_w is None:
            self._hoy_holding, self._hoy_was_full, self.hoy_limit_w = True, False, base
            self._hoy_wait = self._hoy_since_raise = self._hoy_export_count = self._hoy_import_count = 0
        importing = grid_raw - s.target_grid_w > HOY_DRAW_TOL_W
        self._hoy_import_count = self._hoy_import_count + 1 if importing else 0
        self._hoy_export_count = self._hoy_export_count + 1 if grid_raw < -s.hoy_export_w else 0
        limit = min(self.hoy_limit_w, s.hoy_max_w)
        if self._hoy_import_count >= HOY_HOLD_IMPORT_CYCLES:
            limit = min(s.hoy_max_w, limit + HOY_HOLD_STEP_W)
            self._hoy_import_count = 0
        elif self._hoy_export_count >= HOY_SURPLUS_CYCLES:
            limit = max(base, limit - HOY_HOLD_STEP_W)
            self._hoy_export_count = 0
        self.hoy_limit_w = limit

    def _hoymiles_not_full(
        self, s: Settings, grid_raw: float, actual_w: float | None, pv_w: float | None
    ) -> None:
        """Akku nicht voll: drosseln, wenn trotz Überschussladen dauerhaft eingespeist wird.

        Gesenkt wird um die Einspeisung (mindestens eine Schrittweite), weil die Hoymiles-Leistung unbekannt
        ist. Angehoben wird bei Netzbezug bzw. Akku-Bezug und versuchsweise nach hoy_retry_cycles.
        """
        # shortcut: Probe nur schrittweise (50 W je 60 Zyklen); schneller anheben, falls zu viel Ertrag verloren geht
        exporting = self.surplus_active and grid_raw < -s.hoy_export_w
        self._hoy_export_count = self._hoy_export_count + 1 if exporting else 0
        grid_import = grid_raw - s.target_grid_w
        self._hoy_import_count = self._hoy_import_count + 1 if grid_import > HOY_DRAW_TOL_W else 0
        self.hoy_limit_w = min(self.hoy_limit_w, s.hoy_max_w)
        self._hoy_since_raise += 1
        if self._hoy_wait > 0:
            self._hoy_wait -= 1
            return
        draw = max(0.0, actual_w) - pv_w if actual_w is not None and pv_w is not None else 0.0
        missing = max(draw, grid_import if self._hoy_import_count >= HOY_IMPORT_CYCLES else 0.0)
        step = max(0.0, s.hoy_step_w)
        interval = max(1, round(s.hoy_interval_cycles))
        limit = self.hoy_limit_w
        if missing > HOY_DRAW_TOL_W and limit < s.hoy_max_w:
            limit = min(s.hoy_max_w, limit + min(step, missing))
        elif self._hoy_export_count >= HOY_SURPLUS_CYCLES:
            limit = max(min(s.hoy_base_w, s.hoy_max_w), limit - max(step, -grid_raw))
        elif limit < s.hoy_max_w and self._hoy_since_raise >= s.hoy_retry_cycles:
            limit = min(s.hoy_max_w, limit + step)
        if limit != self.hoy_limit_w:
            self.hoy_limit_w = limit
            self._hoy_wait, self._hoy_since_raise = interval, 0

    def update_pv_cycle(self, s: Settings, soc: float) -> bool:
        """Entladezyklus nachführen; True = volle Entladung erlaubt.

        Start bei SoC >= Zyklus-Schwelle, Ende an der SoC-Reserve. Dazwischen (und unbekannt nach dem
        ersten Einschalten) Schonbetrieb. Wird auch bei abgeschalteter PV-Reserve mitgeführt.
        """
        min_soc = s.winter_min_soc if s.winter_on else s.min_soc
        if soc >= s.pv_reserve_soc:
            self.pv_cycle = True
        elif soc <= min_soc:
            self.pv_cycle = False
        elif self.pv_cycle is None:
            self.pv_cycle = False
        return self.pv_cycle or not s.pv_reserve_on

    def update_frost(self, s: Settings, temp_c: float | None) -> bool:
        """Frostschutz mit Hysterese nachführen; True = Fernsteuerung freigeben. Ohne Messwert bleibt der Zustand."""
        if not s.frost_on:
            self.frost_active = False
        elif temp_c is not None:
            limit = max(s.frost_below_c, s.frost_resume_c) if self.frost_active else s.frost_below_c
            self.frost_active = temp_c < limit
        return self.frost_active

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
        actual_w: float | None = None,
        pv_w: float | None = None,
    ) -> Decision:
        """actual_w: Ist-Leistung des Solakon am Netzanschluss (+ Abgabe, − AC-Laden), für Überschuss laden.
        pv_w: PV-Leistung des Solakon (DC-Eingang), für die PV-Reserve."""
        self.update_max_soc(s, soc)
        pv_only = s.pv_reserve_on and self.pv_cycle is False  # Schonbetrieb lief schon vor diesem Zyklus
        full_cycle = self.update_pv_cycle(s, soc)
        self.pv_reserve_limited = False
        self.pv_reserve_cap_w = None
        grid_raw = grid_w  # Überschuss laden zählt nur echte Einspeisung (ohne Wallbox-Abzug) …
        # Wallbox ausnehmen: der Akku regelt nur auf den Bezug ohne Wallbox (abzüglich erlaubtem Akku-Anteil)
        self.wallbox_excluded_w = self.wallbox_share(s, wallbox_w)
        grid_w -= self.wallbox_excluded_w
        self.surplus_headroom_w = 0.0
        self.wallbox_pv_w = 0.0
        full_target = s.max_soc if s.max_soc_on else 100.0
        if self.battery_full and soc < full_target - s.soc_hysteresis:
            self.battery_full = False
        elif soc >= full_target:
            self.battery_full = True
        battery_first = s.wallbox_battery_first_on and self.wallbox_excluded_w > 0.0
        self.update_hoymiles(s, grid_raw, actual_w, pv_w, soc)
        if s.grid_charge_on:
            d = self._grid_charge(s, soc, s.grid_charge_target_soc)
            if d:
                self.surplus_active = False
                return d

        if (
            s.winter_on
            and s.winter_grid_charge_on
            and in_window(now, s.winter_window_start, s.winter_window_end)
        ):
            d = self._grid_charge(s, soc, s.winter_target_soc)
            if d:
                self.surplus_active = False
                return d

        # … außer bei "Akku zuerst": dann zählt auch der Solarstrom, den sonst das Auto bekäme
        d = self._surplus(s, grid_w if battery_first else grid_raw, soc, actual_w)
        if d:
            return d

        if s.battery_priority_on and not self.battery_full:
            # Akku zuerst: nichts abgeben, die ganze PV lädt den Akku; das Haus bezieht aus dem Netz.
            # Fernsteuerung bleibt bei 0 W (statt Freigabe), damit das Gerät nicht selbst entlädt.
            self._idle_count = 0
            self._prev_error = grid_w - s.target_grid_w  # stoßfreier Übergang in den PI, wenn der Akku voll ist
            return self._set(DISCHARGE, 0.0, "Akku zuerst: alles in den Akku")

        if not s.zero_export_on:
            # War zuvor Laden aktiv, sauber in den Leerlauf
            self._idle_count = 0
            return self._set(IDLE, 0.0, "Nulleinspeisung aus – Leerlauf")

        min_soc = s.winter_min_soc if s.winter_on else s.min_soc
        max_discharge = (
            min(s.max_discharge_w, s.winter_max_discharge_w) if s.winter_on else s.max_discharge_w
        )
        if not full_cycle:
            # Schonbetrieb: höchstens PV − Reserve abgeben, der Rest der PV lädt den Akku.
            # Ohne PV-Wert nichts abgeben (sicher: Akku wird nicht entladen).
            cap = max(0.0, pv_w - s.pv_reserve_w) if pv_w is not None else 0.0
            self.pv_reserve_cap_w = round(cap, 1)
            if cap < max_discharge:
                max_discharge = cap
                self.pv_reserve_limited = True
        if battery_first and self.battery_full and pv_w is not None:
            # Akku voll + Wallbox: Solakon darf seine PV (höchstens max. Entladeleistung) auch ans Auto
            # abgeben, mindestens aber den Hausbedarf. Bei vollem Akku regelt das Gerät die PV auf den
            # Sollwert ab – deshalb etwas mehr anfordern, solange die PV mithält (Akku liefert dann ~0).
            own = (
                max(0.0, actual_w) if actual_w is not None
                else (self._setpoint if self._cmd == DISCHARGE else 0.0)
            )
            house_need = grid_w + own - s.target_grid_w  # Abgabe, die das Haus allein bräuchte
            if pv_w < own - RAMP_TOLERANCE_W:
                self._probe_wait = PROBE_PAUSE_CYCLES  # PV hält nicht mit: Grenze gefunden, Akku nicht anzapfen
                pv_out = pv_w
            elif self._probe_wait > 0:
                self._probe_wait -= 1
                pv_out = pv_w
            else:
                pv_out = pv_w + PV_PROBE_W  # PV hält mit (abgeregelt): etwas mehr anfordern
            pv_out = min(pv_out, max_discharge)
            extra = _clamp(pv_out - house_need, 0.0, self.wallbox_excluded_w)
            grid_w += extra
            self.wallbox_pv_w = round(extra, 1)
        # Im Schonbetrieb erst eine Hysterese tiefer sperren: der SoC springt mit der Last um 1 %, sonst Pendeln
        stop_soc = min_soc - s.soc_hysteresis if pv_only else min_soc
        return self._zero_export(s, grid_w, soc, min_soc, stop_soc, max_discharge, dt)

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
        power = min(s.grid_charge_power_w, s.max_charge_w, DEVICE_MAX_CHARGE_W)
        return self._set(CHARGE, round(power), f"Netzladen bis {target:.0f} %")

    # ------------------------------------------------------- Überschuss laden (AC)
    def _surplus(
        self, s: Settings, grid_w: float, soc: float, actual_w: float | None
    ) -> Decision | None:
        """Einspeisung per AC-Laden in den Akku holen (Modus "Wechselrichter laden").

        Stellwert = AC-Ladeleistung am Netzanschluss. Kein PI: aus der Ist-Ladeleistung folgt der nötige
        Wert in einem Schritt (Ist + Offset − Netz). Solange das Gerät noch hochfährt (~34 W/s), wird
        nur gesenkt – der Netzsensor zeigt dann noch einen alten Stand, Erhöhen würde überschwingen.
        """
        target = s.max_soc if s.max_soc_on else 100.0
        if self.surplus_full and soc < target - s.soc_hysteresis:
            self.surplus_full = False
        limit = max(0.0, min(s.surplus_max_w, s.max_charge_w, DEVICE_MAX_CHARGE_W))
        charging = max(0.0, -actual_w) if actual_w is not None else 0.0
        can_charge = (
            s.surplus_on and actual_w is not None and not self.max_blocked and not self.surplus_full
            and soc < target
        )
        if can_charge:
            self.surplus_headroom_w = round(max(0.0, limit - charging), 1)

        if self.surplus_active:
            end = None
            if not s.surplus_on:
                end = "aus"
            elif actual_w is None:
                end = "Ist-Leistung fehlt"
            elif self.max_blocked or soc >= target:
                self.surplus_full = True
                end = f"Ladeziel {target:.0f} % erreicht"
            elif grid_w >= s.surplus_offset_w + s.surplus_hysteresis_w and charging < s.surplus_min_w:
                end = "kein Überschuss mehr"
            if end:
                # Sauber an die Nulleinspeisung übergeben (Ladeanteil ist praktisch 0)
                self.surplus_active = False
                self._cmd, self._setpoint = IDLE, 0.0
                self._idle_count = 0
                self.surplus_headroom_w = 0.0 if self.surplus_full else self.surplus_headroom_w
                return None
            setpoint = self._setpoint
            # Versatz nur bei ruhigem Gerät messen; sonst hebt sich "Ist + Offset − Netz" auf den alten Sollwert auf
            calm = abs(charging - self._surplus_last) <= RAMP_TOLERANCE_W
            self._surplus_calm = self._surplus_calm + 1 if calm else 0
            self._surplus_last = charging
            if self._surplus_calm >= BIAS_CYCLES and setpoint > 0.0:
                self.surplus_bias_w = _clamp(charging - setpoint, -BIAS_MAX_W, BIAS_MAX_W)
            expected = charging - self.surplus_bias_w  # Ist-Leistung, umgerechnet auf Sollwert-Maßstab
            if abs(s.surplus_offset_w - grid_w) > (s.deadband_w if s.deadband_on else 0.0) or setpoint > limit:
                setpoint = expected + s.surplus_offset_w - grid_w
                if expected < self._setpoint - RAMP_TOLERANCE_W:
                    setpoint = min(setpoint, self._setpoint)  # Gerät fährt noch hoch: nur senken
            setpoint = _clamp(setpoint, 0.0, limit)
            if setpoint < min(s.surplus_min_w, limit):
                setpoint = 0.0
            if abs(setpoint - self._setpoint) > RAMP_TOLERANCE_W:
                self._surplus_calm = 0  # neuer Sollwert: erst abwarten, bis das Gerät folgt
            return self._set(CHARGE, round(setpoint), "Überschuss laden (AC)")

        if not can_charge:
            return None
        # Start nur bei echtem Überschuss: auch ohne die eigene Abgabe würde eingespeist
        own_output = max(actual_w, self._setpoint if self._cmd == DISCHARGE else 0.0, 0.0)
        surplus_grid = grid_w + own_output
        if surplus_grid >= min(s.surplus_offset_w, 0.0) - s.surplus_hysteresis_w:
            return None
        self.surplus_active = True
        self.surplus_bias_w, self._surplus_calm, self._surplus_last = 0.0, 0, charging
        self._idle_count = 0
        self._prev_error = 0.0
        setpoint = _clamp(s.surplus_offset_w - surplus_grid, 0.0, limit)
        if setpoint < min(s.surplus_min_w, limit):
            setpoint = 0.0
        return self._set(CHARGE, round(setpoint), "Überschuss laden gestartet")

    # ------------------------------------------------------------- Nulleinspeisung
    def _zero_export(
        self,
        s: Settings,
        grid_w: float,
        soc: float,
        min_soc: float,
        stop_soc: float,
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
        elif soc <= stop_soc:
            self.soc_blocked = True
        if self.soc_blocked:
            return self._set(IDLE, 0.0, f"SoC-Reserve ({min_soc:.0f} %) erreicht")

        error = grid_w - s.target_grid_w  # > 0: zu viel Bezug

        if self._cmd != DISCHARGE:
            if grid_w <= s.start_import_w:
                return self._set(IDLE, 0.0, "Leerlauf – kein relevanter Netzbezug")
            if max_discharge <= 0.0 and self.pv_reserve_limited:
                return self._set(IDLE, 0.0, "PV-Reserve: keine PV übrig – Akku wird geschont")
            self._idle_count = 0
            self._prev_error = error
            return self._set(
                DISCHARGE, _clamp(error, 0.0, max_discharge), self._reason("Nulleinspeisung gestartet")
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
                return self._set(IDLE, 0.0, self._reason("Kein Bedarf – Fernsteuerung freigegeben"))
        else:
            self._idle_count = 0
        return self._set(DISCHARGE, round(setpoint), self._reason("Nulleinspeisung (PI)"))

    def _reason(self, text: str) -> str:
        if self.pv_reserve_limited:
            text = f"{text} – PV-Reserve: max. {self.pv_reserve_cap_w:.0f} W (nur PV)"
        if self.wallbox_pv_w > 0.0:
            text = f"{text} – Akku voll: PV an die Wallbox"
        return text
