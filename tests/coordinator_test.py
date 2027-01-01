"""Coordinator-Test mit HA-Stubs: welche Modi/Werte würden in die Solakon-Entitäten geschrieben? (python3 tests/coordinator_test.py)"""
import asyncio, sys, types
from pathlib import Path

# --- minimale Home-Assistant-Stubs -------------------------------------------------
def mod(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m

class ConfigEntry:
    def __class_getitem__(cls, item): return cls
class DUC:
    def __class_getitem__(cls, item): return cls
    def __init__(self, hass, logger, *, config_entry, name, update_interval):
        self.hass, self.data = hass, None
class Store:
    def __init__(self, *a, **k): pass
    async def async_load(self): return None
    def async_delay_save(self, *a): pass
mod("homeassistant"); mod("homeassistant.config_entries", ConfigEntry=ConfigEntry)
import enum
class Platform(str, enum.Enum):
    SENSOR = "sensor"; BINARY_SENSOR = "binary_sensor"; SWITCH = "switch"; SELECT = "select"; NUMBER = "number"; TIME = "time"
mod("homeassistant.const", STATE_UNAVAILABLE="unavailable", STATE_UNKNOWN="unknown", Platform=Platform)
mod("homeassistant.core", HomeAssistant=object)
mod("homeassistant.helpers"); mod("homeassistant.helpers.storage", Store=Store)
mod("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=DUC)
import datetime
mod("homeassistant.util"); NOW = datetime.datetime(2026, 12, 4, 12, 0, 0, tzinfo=datetime.timezone.utc)
mod("homeassistant.util.dt", now=lambda: NOW, utcnow=lambda: NOW)

pkg_dir = Path(__file__).resolve().parents[1] / "custom_components"
sys.path.insert(0, str(pkg_dir))
import importlib
sys.modules["avocado_control"] = types.ModuleType("avocado_control")   # __init__ (Plattform-Setup) nicht laden
sys.modules["avocado_control"].__path__ = [str(pkg_dir / "avocado_control")]
coord = importlib.import_module("avocado_control.coordinator")

async def fast_sleep(_): pass
asyncio.sleep = fast_sleep

EN = {"disabled": "Disabled", "inv_discharge_pv": "INV Discharge (PV Priority)", "inv_charge_pv": "INV Charge (PV Priority)",
      "bat_discharge": "Battery Discharge", "bat_charge": "Battery Charge", "grid_discharge": "Grid Discharge",
      "grid_charge": "Grid Charge", "inv_discharge_ac": "INV Discharge (AC First)", "inv_charge_ac": "INV Charge (AC First)"}

class State:
    def __init__(self, s, attributes=None, age=0):
        self.state = s; self.attributes = attributes or {}
        self.last_reported = NOW - datetime.timedelta(seconds=age)
class Services:
    def __init__(self): self.calls = []; self.fail_mqtt = False
    async def async_call(self, domain, service, data, blocking=False):
        if self.fail_mqtt and domain == "mqtt":
            raise RuntimeError("MQTT nicht verfügbar")
        self.calls.append((domain, service, data.get("option", data.get("value", data.get("payload")))))
class Hass:
    def __init__(self, grid, soc): self.services = Services(); self.states = self; self._s = {"sensor.grid": grid, "sensor.soc": soc}
    def get(self, eid):
        v = self._s.get(eid)
        return v if v is None or isinstance(v, State) else State(str(v))

def make(grid=500, soc=50, roles=EN, extra=None):
    entry = types.SimpleNamespace(
        data={"grid_power_entity": "sensor.grid", "soc_entity": "sensor.soc", "remote_mode_entity": "select.mode",
              "remote_power_entity": "number.power", "remote_timeout_entity": "number.timeout",
              **{f"option_{k}": v for k, v in roles.items()}}, options=dict(extra or {}), entry_id="x")
    c = coord.AvocadoCoordinator(Hass(grid, soc), entry)
    c.enabled, c.dry_run = True, False
    return c

def run(c):
    c.hass.services.calls.clear()
    d = asyncio.run(c._async_update_data()); c.data = d
    return d, list(c.hass.services.calls)

# 1) Nulleinspeisung mit Standard-Rolle INV Discharge (PV Priority)
c = make(); d, calls = run(c)
assert calls[0] == ("select", "select_option", "INV Discharge (PV Priority)"), calls
assert ("number", "set_value", 120) in calls and calls[-1][2] == 480, calls
# 2) anderer Entlade-Modus
c.settings.discharge_role = "bat_discharge"; d, calls = run(c)
assert calls[0][2] == "Battery Discharge", calls
c.settings.discharge_role = "inv_discharge_ac"; d, calls = run(c)
assert calls[0][2] == "INV Discharge (AC First)", calls
# 3) Netzladen mit Lade-Rolle
c = make(soc=40); c.settings.grid_charge_on = True; c.settings.zero_export_on = False
d, calls = run(c); assert calls[0][2] == "INV Charge (PV Priority)" and calls[-1][2] == 1000, calls
c.settings.charge_role = "bat_charge"; d, calls = run(c); assert calls[0][2] == "Battery Charge", calls
# 4) Manueller Modus: Netz laden (nur manuell erlaubt)
c = make(); c.settings.manual_on = True; c.settings.manual_role = "grid_charge"; c.settings.manual_power_w = 500
d, calls = run(c); assert calls[0][2] == "Grid Charge" and calls[-1][2] == 500 and "Manuell" in d.reason, calls
c.settings.manual_role = "inv_charge_ac"; d, calls = run(c); assert calls[0][2] == "INV Charge (AC First)", calls
# manuell 'Aus' gibt frei
c.settings.manual_role = "disabled"; d, calls = run(c); assert calls[0][2] == "Disabled", calls
# 5) gemeinsamer Leistungsmodus: Richtung im Vorzeichen
sig = {"disabled": "Off", "inv_discharge_pv": "Power", "inv_charge_pv": "Power"}
c = make(soc=40, roles=sig); c.settings.grid_charge_on = True
d, calls = run(c); assert calls[-1][2] == -1000, calls
# 6) Simulation schreibt nichts, zeigt aber den Modus
c = make(); c.dry_run = True; d, calls = run(c)
assert calls == [] and c.active_role == "inv_discharge_pv"
# 7) Regler aus -> Freigabe
c = make(); run(c); c.enabled = False; d, calls = run(c); assert calls[0][2] == "Disabled", calls
# 8) nur Batterie-Modi zugeordnet: Standardrolle wird ersetzt, nicht fehlerhaft
c = make(roles={"disabled": "Disabled", "bat_discharge": "Battery Discharge", "bat_charge": "Battery Charge"})
d, calls = run(c); assert calls[0][2] == "Battery Discharge", calls
# 9) kein passender Modus -> sauberer Leerlauf
c = make(roles={"disabled": "Disabled", "grid_discharge": "Grid Discharge"}); d, calls = run(c)
assert d.command == "idle" and "zugeordnet" in d.reason
# 9b) #24: kein Lademodus, Nulleinspeisung an -> 0 W halten statt freigeben; ohne Nulleinspeisung freigeben
for zero, want in ((True, "discharge"), (False, "idle")):
    c = make(soc=40, roles={"disabled": "Disabled", "inv_discharge_pv": "INV Discharge (PV Priority)"})
    c.settings.grid_charge_on, c.settings.zero_export_on = True, zero
    d, calls = run(c); assert d.command == want and d.power_w == 0 and "zugeordnet" in d.reason, (d, calls)
    assert not zero or ("select", "select_option", "Disabled") not in calls, calls

# 10) Max-SoC-Begrenzer: Netzladen wird gedeckelt, Hysterese
c = make(soc=40); c.settings.grid_charge_on = True; c.settings.zero_export_on = False
c.settings.max_soc_on, c.settings.max_soc, c.settings.grid_charge_target_soc = True, 70, 90
d, calls = run(c); assert d.command == "charge", d
c.hass._s["sensor.soc"] = 70; d, calls = run(c); assert d.command == "idle" and c.controller.max_blocked, d
c.hass._s["sensor.soc"] = 68; d, calls = run(c); assert d.command == "idle", d      # Hysterese (3 %)
c.hass._s["sensor.soc"] = 66; d, calls = run(c); assert d.command == "charge", d
# 11) Max-SoC im manuellen Lademodus
c = make(soc=80); c.settings.manual_on, c.settings.manual_role, c.settings.manual_power_w = True, "bat_charge", 600
c.settings.max_soc_on, c.settings.max_soc = True, 80
d, calls = run(c); assert d.command == "discharge" and d.power_w == 0 and "Max-SoC" in d.reason, (d, calls)   # Master (#24)
assert calls[0][2] == "INV Discharge (PV Priority)" and calls[-1][2] == 0, calls
c.hass._s["sensor.soc"] = 78; d, calls = run(c); assert d.power_w == 0 and "Max-SoC" in d.reason, d   # Hysterese bleibt über Zyklen
c.hass._s["sensor.soc"] = 76; d, calls = run(c); assert d.command == "charge" and calls[0][2] == "Battery Charge", (d, calls)
# Max-SoC gilt nicht für Entladen
c = make(soc=99, grid=500); c.settings.max_soc_on, c.settings.max_soc = True, 80
d, calls = run(c); assert d.command == "discharge", d
# 12) Max-SoC am Gerät setzen und wieder herstellen
c = make(soc=50); c.device_max_soc_entity = "number.devmax"; c.hass._s["number.devmax"] = 100
c.settings.max_soc_on, c.settings.max_soc, c.settings.max_soc_device_on = True, 85, True
d, calls = run(c); assert ("number", "set_value", 85.0) in calls, calls
assert c._orig_max_soc == 100
c.hass._s["number.devmax"] = 85
d, calls = run(c); assert not any(x[2] == 85.0 for x in calls), calls              # kein Dauerschreiben
c.settings.max_soc_on = False; d, calls = run(c); assert ("number", "set_value", 100.0) in calls, calls
assert c._orig_max_soc is None
# 13) Manueller Modus ohne SoC -> Failsafe (Freigabe), auch beim Entladen
for role, opt in (("bat_charge", "Battery Charge"), ("bat_discharge", "Battery Discharge")):
    c = make(soc=50); c.settings.manual_on, c.settings.manual_role, c.settings.manual_power_w = True, role, 600
    d, calls = run(c); assert calls[0][2] == opt, calls
    c.hass._s["sensor.soc"] = "unavailable"
    d, calls = run(c)
    assert d.command == "idle" and "SoC nicht verfügbar" in d.reason and calls[0][2] == "Disabled", (d, calls)
    assert not c.remote_active
# 14) Kein Geräte-Ladelimit gefunden/gewählt -> Gerät wird nicht angefasst
c = make(soc=50); assert c.device_max_soc_entity is None
c.settings.max_soc_on, c.settings.max_soc = True, 85
d, calls = run(c); assert not any(x[2] == 85.0 for x in calls) and c._orig_max_soc is None, calls
# Options-Flow: leeres Feld ("") bedeutet automatisch, fest gewählte Entität gilt direkt
c = make(soc=50, extra={"device_max_soc_entity": ""}); assert c.device_max_soc_entity is None
c = make(soc=50, extra={"device_max_soc_entity": "number.devmax"}); assert c.device_max_soc_entity == "number.devmax"
# 15) Schalter "Max-SoC auch am Gerät" aus -> Begrenzer gilt nur fürs Netzladen, Gerät unberührt
c = make(soc=50); c.device_max_soc_entity = "number.devmax"; c.hass._s["number.devmax"] = 100
c.settings.max_soc_on, c.settings.max_soc, c.settings.max_soc_device_on = True, 85, False
d, calls = run(c); assert not any(x[2] == 85.0 for x in calls) and c._orig_max_soc is None, calls
# ... und beim Einschalten wird gesetzt, beim Ausschalten wiederhergestellt
c.settings.max_soc_device_on = True; d, calls = run(c); assert ("number", "set_value", 85.0) in calls, calls
c.hass._s["number.devmax"] = 85
c.settings.max_soc_device_on = False; d, calls = run(c); assert ("number", "set_value", 100.0) in calls, calls
# 16) Wallbox: Leistung wird ausgenommen, Regelabweichung ohne Wallbox, fehlender Sensor ist kein Failsafe
c = make(grid=4400, soc=50, extra={"wallbox_power_entity": "sensor.wb"}); c.hass._s["sensor.wb"] = 4000
d, calls = run(c)
assert d.command == "discharge" and d.power_w == 380 and calls[-1][2] == 380, (d, calls)
assert c.error_w == 380 and c.wallbox_w == 4000, c.error_w
# Überschuss laden: Regelabweichung gegen den Überschuss-Zielwert, nicht gegen die Nulleinspeisung
cs = make(grid=-600, soc=50); cs.settings.surplus_on = True; cs.settings.surplus_offset_w = -10
cs.actual_entity = "sensor.act"; cs.hass._s["sensor.act"] = 0
d, calls = run(cs)
assert cs.controller.surplus_active and cs.error_w == -590, (d, cs.error_w)
c.hass._s["sensor.wb"] = "unavailable"; d, calls = run(c)
assert d.command == "discharge" and "Wallbox-Sensor nicht verfügbar" in d.reason, d
c = make(grid=4400, soc=50, extra={"wallbox_power_entity": ""}); assert c.wallbox_entity is None
d, calls = run(c); assert d.power_w == 800, d                        # ohne Wallbox-Sensor wie bisher
# 17) Überschuss laden: Ist-Leistung aus dem Options-Flow, Modus "laden", ohne Ist-Leistung kein Laden
c = make(grid=-600, soc=50, extra={"actual_power_entity": "sensor.act"}); c.hass._s["sensor.act"] = 0
c.settings.surplus_on = True
d, calls = run(c)
assert d.command == "charge" and d.power_w == 570, d
assert calls[0] == ("select", "select_option", "INV Charge (PV Priority)") and calls[-1][2] == 570, calls
assert c.controller.surplus_active and c.actual_w == 0
c = make(grid=-600, soc=50); assert c.actual_entity is None
c.settings.surplus_on = True; d, calls = run(c)
assert d.command == "discharge" and d.power_w == 0 and "Ist-Leistung fehlt" in d.reason, d
# 18) PV-Reserve: PV-Sensor aus dem Options-Flow deckelt die Entladung, Zyklus wird gespeichert
c = make(grid=600, soc=40, extra={"pv_power_entity": "sensor.pv"}); c.hass._s["sensor.pv"] = 300
c.settings.pv_reserve_on, c.settings.pv_reserve_soc, c.settings.pv_reserve_w = True, 60, 50
d, calls = run(c)
assert d.command == "discharge" and d.power_w == 250 and calls[-1][2] == 250, (d, calls)
assert c.controller.pv_cycle is False and c._data_to_save()["pv_cycle"] is False
c.hass._s["sensor.pv"] = "unavailable"; d, calls = run(c)
assert d.power_w == 0 and "PV-Leistung fehlt" in d.reason, d
c.hass._s["sensor.soc"] = 65; d, calls = run(c)
assert c.controller.pv_cycle is True and not c.controller.pv_reserve_limited, d
c = make(grid=600, soc=40, extra={"pv_power_entity": ""}); assert c.pv_entity is None
# 18b) Eingefrorener Netzsensor (#8): Wert seit über 120 s nicht gemeldet -> Failsafe, danach normal weiter
c = make(); run(c)
c.hass._s["sensor.grid"] = State("500", age=121); d, calls = run(c)
assert d.command == "idle" and "veraltet" in d.reason and calls[0][2] == "Disabled", (d, calls)
assert not c.remote_active
d, calls = run(c); assert calls == [], calls                               # Freigabe nur einmal schreiben
c.hass._s["sensor.grid"] = State("500", age=5); d, calls = run(c)
assert d.command == "discharge" and calls[0][2] == EN["inv_discharge_pv"], (d, calls)
for _ in range(40):                                                        # konstant, aber frisch gemeldet
    d, _ = run(c); assert d.command == "discharge", d
c.hass._s["sensor.grid"] = State("500", age=115); d, _ = run(c); assert d.command == "discharge", d
# 19) Hoymiles-Limit per MQTT (Ahoy): nur bei Änderung, Freigabe = volles Limit, Simulation schreibt nichts
HT = {"hoymiles_limit_topic": "HM800/ctrl/limit/0"}
mq = lambda calls: [x[2] for x in calls if x[0] == "mqtt"]
c = make(soc=50, extra=HT); c.settings.hoymiles_on = True
d, calls = run(c); assert mq(calls) == ["1200W"], calls                   # Akku nicht voll: volles Limit
assert c.hoy_last_w == 1200 and c._data_to_save()["hoy_limit_written"] == 1200
d, calls = run(c); assert mq(calls) == [], calls                           # unverändert: nicht erneut senden
c.hass._s["sensor.soc"] = 100; d, calls = run(c)
assert mq(calls) == ["120W"] and c.hoy_last_w == 120, calls                # Akku voll: Festwert
d, calls = run(c); assert mq(calls) == [], calls
t0 = coord.monotonic()
coord.monotonic = lambda: t0 + 301; d, calls = run(c)
assert mq(calls) == ["120W"], calls                                        # Auffrischen nach 5 min (Hoymiles-Neustart)
coord.monotonic = lambda: t0 + 302; d, calls = run(c); assert mq(calls) == [], calls
c.enabled = False; d, calls = run(c)
assert mq(calls) == ["1200W"] and c.hoy_last_w is None, calls              # Regler aus: volles Limit, einmalig
d, calls = run(c); assert mq(calls) == [], calls
c.enabled = True; d, calls = run(c); assert mq(calls) == ["120W"], calls
c.settings.hoymiles_on = False; d, calls = run(c)
assert mq(calls) == ["1200W"] and c.hoy_last_w is None, calls              # Schalter aus: freigeben
c.settings.hoymiles_on = True; c.settings.manual_on = True; run(c)
d, calls = run(c); assert mq(calls) == [], calls                           # manuell: schon frei, nichts senden
c = make(soc=100, extra=HT); c.settings.hoymiles_on = True; run(c)
c.hass._s["sensor.soc"] = "unavailable"; d, calls = run(c)
assert mq(calls) == ["1200W"], calls                                       # Failsafe (Messwert fehlt): Hoymiles frei
c = make(soc=100, extra=HT); c.settings.hoymiles_on = True; c.dry_run = True
d, calls = run(c); assert mq(calls) == [] and c.hoy_last_w is None, calls   # Simulation: nichts senden
c = make(soc=100); c.settings.hoymiles_on = True
d, calls = run(c); assert mq(calls) == [] and "kein MQTT-Topic" in d.reason, d   # ohne Topic: Hinweis, nichts senden
c = make(soc=100, extra=HT); c.settings.hoymiles_on = True; c.hass.services.fail_mqtt = True
d, calls = run(c); assert d.command == "discharge" and c.hoy_last_w is None, d    # MQTT-Fehler stört den Regler nicht
c.hass.services.fail_mqtt = False; d, calls = run(c); assert mq(calls) == ["120W"], calls   # ... nächster Zyklus sendet nach
c = make(soc=100, extra=HT); c.settings.hoymiles_on, c.settings.hoy_base_w = True, 200
d, calls = run(c); assert mq(calls) == ["200W"], calls                     # Festwert einstellbar
# Persistenz: nach HA-Neustart gemerktes Limit -> bei Regler aus wird freigegeben
c = make(soc=100, extra=HT); c.hoy_last_w = 120; c.enabled = False
d, calls = run(c); assert mq(calls) == ["1200W"] and c.hoy_last_w is None, calls
# Solakon ≥ 2.0: Select bietet nur "0", "1", "3" -> nicht angebotene Rollen werden übersprungen
NUM = {"disabled": "0", "inv_discharge_pv": "1", "inv_charge_pv": "3", "bat_discharge": "5", "bat_charge": "7"}
c = make(roles=NUM); c.hass._s["select.mode"] = State("0", {"options": ["0", "1", "3"]})
c.settings.discharge_role = "bat_discharge"; d, calls = run(c)
assert calls[0][2] == "1", calls                                           # Ersatz statt abgelehnter Option "5"
assert c.available_roles(direction="discharge") == ["inv_discharge_pv"]
c.settings.manual_on, c.settings.manual_role = True, "bat_charge"; d, calls = run(c)
assert "nicht zugeordnet" in d.reason and calls[0][2] == "0", (d, calls)   # manuell: nicht angeboten -> Freigabe
c = make(roles=NUM); c.hass._s["select.mode"] = State("0", {"options": ["0", "1", "3", "5", "7", "9", "11", "13", "15"]})
c.settings.discharge_role = "bat_discharge"; d, calls = run(c); assert calls[0][2] == "5", calls   # Solakon 1.x: alles da
c = make(roles=NUM); c.settings.discharge_role = "bat_discharge"; d, calls = run(c)
assert calls[0][2] == "5", calls                                           # Select (noch) nicht lesbar: keine Filterung
# Solakon-Schalter „Steuerung durch Home Assistant“ an -> nichts schreiben, auch keine Freigabe
c = make(roles=NUM); c.ha_control_entity = "switch.ha_ctrl"; run(c)
c.hass._s["switch.ha_ctrl"] = "on"; d, calls = run(c)
assert calls == [] and d.command == "idle" and "pausiert" in d.reason, (d, calls)
c.enabled = False; d, calls = run(c); assert calls == [], calls            # auch Regler aus schreibt nichts
c.enabled = True; c.hass._s["switch.ha_ctrl"] = "off"; d, calls = run(c)
assert calls[0][2] == "1" and calls[-1][2] == 480, calls                   # danach Modus + Leistung neu
# 20) Gerät verliert den Modus von selbst (#6): nach 3 Zyklen Modus, Timeout und Leistung neu, nicht früher
OPTS = {"options": list(EN.values())}
c = make(); run(c)
c.hass._s["select.mode"] = State(EN["inv_discharge_pv"], OPTS)
for _ in range(5):
    d, calls = run(c); assert not any(x[0] == "select" for x in calls), calls   # Modus stimmt: nicht schreiben
c.hass._s["select.mode"] = State("Disabled", OPTS)
for _ in range(2):
    d, calls = run(c); assert not any(x[0] == "select" for x in calls), calls   # Anzeige darf kurz nachhinken
d, calls = run(c)
assert calls == [("select", "select_option", EN["inv_discharge_pv"]), ("number", "set_value", 120),
                 ("number", "set_value", round(d.power_w))], calls
for lost in ("unavailable", "unknown"):
    c.hass._s["select.mode"] = State(lost)
    for _ in range(5):
        d, calls = run(c); assert not any(x[0] == "select" for x in calls), (lost, calls)   # nicht lesbar: kein Verlust
# ... im Leerlauf (Fernsteuerung freigegeben) bleibt ein fremder Modus unangetastet
c = make(grid=0); c.settings.zero_export_on = False; run(c)
c.hass._s["select.mode"] = State(EN["bat_charge"], OPTS)
for _ in range(5):
    d, calls = run(c); assert calls == [], calls
# 21) Frostschutz (#15): kalte Zelle -> Freigabe vor jeder Funktion, kein Laden, Rückkehr mit Hysterese
FT = {"battery_min_temp_entity": "sensor.temp", "actual_power_entity": "sensor.act"}
FUNCS = {"zero_export": dict(), "akku_zuerst": dict(battery_priority_on=True), "netzladen": dict(grid_charge_on=True),
         "winter": dict(winter_on=True, winter_window_start=datetime.time(0), winter_window_end=datetime.time(23, 59)),
         "manuell": dict(manual_on=True, manual_role="bat_charge", manual_power_w=500),
         "ueberschuss": dict(surplus_on=True)}
for name, opts in FUNCS.items():
    c = make(grid=-600 if name == "ueberschuss" else 500, soc=20, extra=FT)
    c.hass._s.update({"sensor.temp": 8.3, "sensor.act": 0})
    for k, v in {"min_soc": 10, "winter_min_soc": 10, **opts}.items(): setattr(c.settings, k, v)
    d, calls = run(c); assert d.command != "idle" and c.remote_active, (name, d)
    before = calls[0]
    c.hass._s["sensor.temp"] = 1.8; d, calls = run(c)
    assert d.command == "idle" and d.reason == "Frostschutz: 1,8 °C – Fernsteuerung freigegeben", (name, d)
    assert calls == [("select", "select_option", "Disabled")] and not c.remote_active, (name, calls)
    for t in (3, "unavailable", 4.9):
        c.hass._s["sensor.temp"] = t; d, calls = run(c)
        assert d.command == "idle" and calls == [], (name, t, d, calls)       # Hysterese, Sensorausfall hält Zustand
    c.hass._s["sensor.temp"] = 5; d, calls = run(c)
    assert d.command != "idle" and calls[0] == before, (name, d, calls)
# ... ohne Sensor wie bisher, nur mit Hinweis; Schalter aus: weder Eingriff noch Hinweis
c = make(); d, calls = run(c)
assert d.power_w == 480 and "Zelltemperatur fehlt" in d.reason, d
c = make(extra=FT); c.hass._s["sensor.temp"] = -5; c.settings.frost_on = False
d, calls = run(c); assert d.command == "discharge" and "Frost" not in d.reason, d
# ... Simulation schreibt nichts; nach HA-Neustart wird eine noch laufende Fernsteuerung beendet
c = make(extra=FT); c.hass._s["sensor.temp"] = 1; c.dry_run = True
d, calls = run(c); assert calls == [] and "Frostschutz" in d.reason, (d, calls)
c = make(extra=FT); c.hass._s["sensor.temp"] = 1; d, calls = run(c)
assert calls == [("select", "select_option", "Disabled")], calls
# ... Erkennung am Gerät über den festen Schlüssel der Solakon-Integration
ent = lambda dom, eid, uid: types.SimpleNamespace(domain=dom, entity_id=eid, unique_id=uid, device_id="d")
ENTS = [ent("sensor", "sensor.max", "abc_bms1_max_temp"), ent("sensor", "sensor.min", "abc_bms1_min_temp"),
        ent("switch", "switch.ha", "abc_home_assistant_control")]
reg = types.SimpleNamespace(async_get=lambda eid: ent("select", eid, "abc_remote"))
sys.modules["homeassistant.helpers"].entity_registry = mod(
    "homeassistant.helpers.entity_registry", async_get=lambda h: reg, async_entries_for_device=lambda r, d: ENTS)
c = make()
assert c._detect_by_key("sensor", "bms1_min_temp") == "sensor.min"
assert c._detect_by_key("switch", "home_assistant_control") == "switch.ha"
# 22) Netzlade-Energie (#17): nur Zuwachs während gezieltem Netzladen
c = make(soc=40); c.energy_entity = "sensor.e"; c.settings.grid_charge_on = True; c.settings.zero_export_on = False
def step(value):
    c.hass._s["sensor.e"] = value; run(c); return c.grid_charge_kwh
assert step(100.0) == 0                     # erster Wert ist nur Bezugswert
assert step(100.5) == 0.5
assert step("unavailable") == 0.5
assert step(103.0) == 0.5                   # nach Ausfall kein Sprung
assert step(1.0) == 0.5                     # Rücksprung
assert step(1.2) == 0.7
c.settings.grid_charge_on = False
assert step(1.3) == 0.8                     # Rest des letzten Ladeintervalls
assert step(2.0) == 0.8                     # kein Netzladen
c.settings.grid_charge_on, c.dry_run = True, True
step(2.1); assert step(3.0) == 0.8          # Simulation zählt nicht
assert c._data_to_save()["grid_charge_kwh"] == 0.8
# Überschussladen zählt nicht
c = make(grid=-600, soc=20, extra=FT); c.energy_entity = "sensor.e"; c.hass._s.update({"sensor.temp": 8, "sensor.act": 0})
c.settings.surplus_on = True
step(10.0); assert c.controller.surplus_active and step(10.5) == 0

print("Coordinator-Tests OK")
