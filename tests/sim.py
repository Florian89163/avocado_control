"""Einfache Simulation der Regelungslogik (python3 tests/sim.py)."""
import sys
from datetime import time
from pathlib import Path

import importlib.util  # noqa: E402

_p = Path(__file__).resolve().parents[1] / "custom_components" / "avocado_control" / "controller.py"
_spec = importlib.util.spec_from_file_location("controller", _p)
_m = importlib.util.module_from_spec(_spec)
sys.modules["controller"] = _m
_spec.loader.exec_module(_m)
CHARGE, DISCHARGE, IDLE = _m.CHARGE, _m.DISCHARGE, _m.IDLE
MODE_GRID, MODE_WINTER, MODE_ZERO = 'grid', 'winter', 'zero'
Controller, Settings, in_window = _m.Controller, _m.Settings, _m.in_window


def configure(s, mode):
    """Übersetzt die alten Modus-Namen in Funktionsschalter."""
    s.zero_export_on = True
    s.grid_charge_on = mode == MODE_GRID
    s.winter_on = mode == MODE_WINTER
    return s


class Plant:
    """Batterie folgt dem Sollwert mit einem Zyklus Verzögerung."""

    def __init__(self, soc=50.0, cap_wh=8440.0):
        self.soc, self.cap, self.flow = soc, cap_wh, 0.0  # flow: + laden, - entladen

    def apply(self, d, dt_s):
        target = {IDLE: 0.0, CHARGE: d.power_w, DISCHARGE: -d.power_w}[d.command]
        self.flow += 0.8 * (target - self.flow)
        self.soc += self.flow * dt_s / 3600 / self.cap * 100


def run(name, mode, loads, soc=50.0, now=time(12, 0), s=None, dt=5):
    s = s or Settings()
    c, p = Controller(), Plant(soc)
    print(f"\n== {name} ==")
    grid = loads[0]
    for i, load in enumerate(loads):
        grid = load + p.flow  # kein PV: Netz = Last + Batterieladung - Entladung
        d = c.step(configure(s, mode), grid, p.soc, now)
        p.apply(d, dt)
        if i % 4 == 0 or i == len(loads) - 1:
            print(f"t={i*dt:4d}s load={load:5.0f} grid={grid:6.0f} -> {d.command:9s}{d.power_w:6.0f} W soc={p.soc:5.1f}  {d.reason}")
    return grid, p, d


# 1) Nulleinspeisung mit Laststufen
g, p, d = run("Nulleinspeisung", MODE_ZERO, [400] * 20 + [900] * 20 + [250] * 20 + [30] * 30)
assert abs(g - 20) < 30 or d.command == IDLE, g

# 2) Beharrung: Netzbezug konvergiert gegen Sollwert
g, p, d = run("Stationär 600 W", MODE_ZERO, [600] * 40)
assert 5 <= g <= 40, g

# 3) SoC-Reserve
g, p, d = run("SoC-Reserve", MODE_ZERO, [500] * 20, soc=10.02)
assert d.command == IDLE

# 4) Netzladen mit fester Leistung
s = Settings(grid_charge_power_w=900)
g, p, d = run("Netzladen 900 W", MODE_GRID, [300] * 12, soc=40, s=s)
assert d.command == CHARGE and d.power_w == 900

# 5) Netzladen fertig -> Nulleinspeisung
g, p, d = run("Netzladen -> Ziel erreicht", MODE_GRID, [400] * 30, soc=79.9)

# 6) Winter: Fenster
assert in_window(time(2, 0), time(1, 0), time(5, 0))
assert in_window(time(23, 30), time(22, 0), time(5, 0))
assert not in_window(time(12, 0), time(1, 0), time(5, 0))
run("Winter nachts (Laden bis 60 %)", MODE_WINTER, [300] * 12, soc=40, now=time(2, 0))
g, p, d = run("Winter tagsüber (Reserve 30 %)", MODE_WINTER, [500] * 10, soc=30.02, now=time(14, 0))
assert d.command == IDLE

# 7) Einzelne Funktionen abschalten
c = Controller(); s = Settings(); s.zero_export_on = False
d = c.step(s, 500, 50, time(12, 0)); assert d.command == IDLE
s = Settings(); s.soc_reserve_on = False; c = Controller()
d = c.step(s, 500, 5, time(12, 0)); assert d.command == DISCHARGE   # trotz SoC 5 % unter Reserve 10 %
s = Settings(); c = Controller()
d = c.step(s, 500, 5, time(12, 0)); assert d.command == IDLE and c.soc_blocked
s = Settings(); s.idle_release_on = False; c = Controller()
c.step(s, 500, 50, time(12, 0))
for _ in range(200): d = c.step(s, 0, 50, time(12, 0))
assert d.command == DISCHARGE and d.power_w == 0                     # bleibt in Fernsteuerung bei 0 W
s = Settings(); c = Controller(); c.step(s, 500, 50, time(12, 0))
for _ in range(200): d = c.step(s, 0, 50, time(12, 0))
assert d.command == IDLE                                             # Standard: Freigabe
s = Settings(); s.deadband_on = False; c = Controller(); c.step(s, 500, 50, time(12, 0))
p0 = c.step(s, 500, 50, time(12, 0)).power_w   # Totband aus: schon 5 W Abweichung regelt nach
p1 = c.step(s, 30, 50, time(12, 0)).power_w
assert p1 != p0
s2 = Settings(); c2 = Controller(); c2.step(s2, 500, 50, time(12, 0))
q0 = c2.step(s2, 30, 50, time(12, 0)).power_w   # Totband an: 10 W Abweichung < 15 W -> unverändert
q1 = c2.step(s2, 30, 50, time(12, 0)).power_w
assert q0 == q1
s = Settings(); s.winter_on = True; s.winter_grid_charge_on = False; c = Controller()
d = c.step(s, 500, 40, time(2, 0)); assert d.command != CHARGE       # Winter ohne Zeitfenster-Netzladen
print("Funktionsschalter OK")

# 7b) Wallbox ausnehmen: Akku deckt nur das Haus, nicht das Auto
def wallbox_run(s, house, wallbox, cycles=120):
    c, p = Controller(), Plant(50)
    d = None
    for _ in range(cycles):
        grid = house + (wallbox or 0) + p.flow    # Entladen (flow < 0) senkt den Bezug
        d = c.step(s, grid, p.soc, time(12, 0), 5, wallbox_w=wallbox)
        p.apply(d, 5)
    return d, c

s = Settings(); s.max_discharge_w = 1200
d, c = wallbox_run(s, 400, 4000)
assert d.command == DISCHARGE and abs(d.power_w - 380) <= 20, d    # nur Haus minus Ziel-Netzbezug
assert c.wallbox_excluded_w == 4000
s.wallbox_exclude_on = False
d, c = wallbox_run(s, 400, 4000)
assert d.power_w == 1200 and c.wallbox_excluded_w == 0, d           # Schalter aus: Akku lädt ins Auto
s = Settings(); s.max_discharge_w = 1200; s.wallbox_battery_w = 500
d, _ = wallbox_run(s, 400, 4000)
assert abs(d.power_w - 880) <= 20, d                                # erlaubter Akku-Anteil 500 W
s = Settings(); s.max_discharge_w = 1200; s.wallbox_battery_w = 5000
d, _ = wallbox_run(s, 400, 4000)
assert d.power_w == 1200, d                                         # Anteil > Wallbox: wie ohne Ausnahme
s = Settings()
d, c = wallbox_run(s, 400, None)
assert abs(d.power_w - 380) <= 20 and c.wallbox_excluded_w == 0, d  # Sensor fehlt: Haus ohne Wallbox-Last
d, _ = wallbox_run(Settings(), -2500, 2300)                         # PV-Überschuss lädt das Auto
assert d.command == IDLE, d                                         # Akku gibt nichts ab
print("Wallbox OK")

# 8) Settings-Serialisierung
s = Settings()
dct = s.to_dict()
s2 = Settings()
s2.update_from_dict({**dct, "winter_window_start": "22:30", "min_soc": 15, "winter_on": 1})
assert s2.winter_window_start == time(22, 30) and s2.min_soc == 15 and s2.winter_on is True
print("\nAlle Checks OK")
