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
assert d.command == DISCHARGE and d.power_w == 0

# 4) Netzladen mit fester Leistung
s = Settings(grid_charge_power_w=900)
g, p, d = run("Netzladen 900 W", MODE_GRID, [300] * 12, soc=40, s=s)
assert d.command == CHARGE and d.power_w == 900
# Netzladen nie über der AC-Grenze des Geräts (1200 W), auch bei alten gespeicherten Werten
s = Settings(); s.update_from_dict({"grid_charge_power_w": 1800, "max_charge_w": 2200})
assert s.grid_charge_power_w == 1200 and s.max_charge_w == 1200
s = Settings(); s.update_from_dict({"manual_power_w": 2200})
assert s.manual_power_w == 1200
s = Settings(grid_charge_power_w=1800, max_charge_w=2200)
g, p, d = run("Netzladen 1800 W angefordert", MODE_GRID, [300] * 4, soc=40, s=s)
assert d.command == CHARGE and d.power_w == 1200, d

# 5) Netzladen fertig -> Nulleinspeisung
g, p, d = run("Netzladen -> Ziel erreicht", MODE_GRID, [400] * 30, soc=79.9)

# 6) Winter: Fenster
assert in_window(time(2, 0), time(1, 0), time(5, 0))
assert in_window(time(23, 30), time(22, 0), time(5, 0))
assert not in_window(time(12, 0), time(1, 0), time(5, 0))
run("Winter nachts (Laden bis 60 %)", MODE_WINTER, [300] * 12, soc=40, now=time(2, 0))
g, p, d = run("Winter tagsüber (Reserve 30 %)", MODE_WINTER, [500] * 10, soc=30.02, now=time(14, 0))
assert d.command == DISCHARGE and d.power_w == 0

# 7) Einzelne Funktionen abschalten
c = Controller(); s = Settings(); s.zero_export_on = False
d = c.step(s, 500, 50, time(12, 0)); assert d.command == IDLE
s = Settings(); s.soc_reserve_on = False; c = Controller()
d = c.step(s, 500, 5, time(12, 0)); assert d.command == DISCHARGE   # trotz SoC 5 % unter Reserve 10 %
s = Settings(); c = Controller()
d = c.step(s, 500, 5, time(12, 0)); assert d.command == DISCHARGE and d.power_w == 0 and c.soc_blocked
for release in (True, False):                                        # der alte Schalter ändert nichts mehr (#24)
    s = Settings(); s.idle_release_on = release; c = Controller()
    c.step(s, 500, 50, time(12, 0))
    for _ in range(200): d = c.step(s, 0, 50, time(12, 0))
    assert d.command == DISCHARGE and d.power_w == 0, d              # Regler bleibt Master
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
assert d.command == DISCHARGE and d.power_w == 0, d                          # Akku gibt nichts ab
print("Wallbox OK")

# 7c) Überschuss laden (AC): Hoymiles-Überschuss per AC-Laden in den Akku
def surplus_run(s, house, hoy, cycles, soc=50.0, wallbox=None, actual_ok=True, c=None, dev=None):
    """Gerät: AC-Laden steigt max. 170 W je 5-s-Zyklus (~34 W/s), Senken sofort; Entladen träge."""
    c = c or Controller()
    dev = dev if dev is not None else {"imp": 0.0, "out": 0.0}
    d, grids = None, []
    for i in range(cycles):
        h = house(i) if callable(house) else house
        grid = h + (wallbox or 0) - hoy + dev["imp"] - dev["out"]
        grids.append(grid)
        actual = dev["out"] - dev["imp"] if actual_ok else None
        d = c.step(s, grid, soc, time(12, 0), 5, wallbox_w=wallbox, actual_w=actual)
        t_imp = d.power_w if d.command == CHARGE else 0.0
        t_out = d.power_w if d.command == DISCHARGE else 0.0
        dev["imp"] = t_imp if t_imp < dev["imp"] else min(t_imp, dev["imp"] + 170)
        dev["out"] += 0.8 * (t_out - dev["out"])
    return d, c, grids, dev

s = Settings(); s.surplus_on = True
d, c, grids, _ = surplus_run(s, 300, 900, 30)
assert d.command == CHARGE and c.surplus_active and abs(d.power_w - 570) <= 20, d   # Überschuss 600 − Offset 30
assert abs(grids[-1] + 30) <= 20, grids[-1]                                     # Netz auf den Offset geregelt
assert max(grids) <= 0, max(grids)                                             # kein Überschwingen in den Bezug
d, c, grids, _ = surplus_run(s, 200, 1600, 30)
assert d.power_w == 800 and abs(grids[-1] + 600) <= 20, (d, grids[-1])       # Obergrenze 800 W, Rest wird eingespeist
s.surplus_max_w = 1500; d, *_ = surplus_run(s, 200, 1600, 30)
assert d.power_w == 1200, d                                                    # Gerätegrenze 1200 W
s.surplus_max_w = 800
# Last steigt -> Laden fährt herunter, Session endet, Nulleinspeisung entlädt
d, c, grids, _ = surplus_run(s, lambda i: 300 if i < 30 else 1500, 900, 60)
assert d.command == DISCHARGE and not c.surplus_active and abs(grids[-1] - 20) <= 25, (d, grids[-1])
# Ohne Ist-Leistung kein Überschussladen
d, c, *_ = surplus_run(s, 300, 900, 10, actual_ok=False)
assert d.command == DISCHARGE and d.power_w == 0 and not c.surplus_active, d
# Schalter aus -> wie bisher Leerlauf bei Einspeisung
d, c, *_ = surplus_run(Settings(), 300, 900, 10)
assert d.command == DISCHARGE and d.power_w == 0 and not c.surplus_active, d
# Wallbox: zählt nur echte Einspeisung, Wallbox wird nicht in den Akku umgeleitet (und nicht entladen)
d, c, *_ = surplus_run(s, 300, 900, 10, wallbox=4000)
assert d.command == DISCHARGE and d.power_w == 0 and not c.surplus_active, d
# Kleiner Überschuss unter der Mindestleistung -> 0 W
s2 = Settings(); s2.surplus_on = True; s2.surplus_min_w = 100
d, *_ = surplus_run(s2, 300, 400, 5)
assert d.command == CHARGE and d.power_w == 0, d
# Ladeziel = Softstop: Ende bei Max. SoC, Neustart erst unter Ziel − Hysterese
s3 = Settings(); s3.surplus_on = True; s3.max_soc_on = True; s3.max_soc = 90
d, c, _, dev = surplus_run(s3, 300, 900, 10, soc=89)
assert c.surplus_active, d
d, c, _, dev = surplus_run(s3, 300, 900, 1, soc=90, c=c, dev=dev)
assert not c.surplus_active and c.surplus_full and c.surplus_headroom_w == 0, d
d, c, _, dev = surplus_run(s3, 300, 900, 3, soc=88, c=c, dev=dev)
assert not c.surplus_active, d                                                 # Hysterese hält
d, c, _, dev = surplus_run(s3, 300, 900, 3, soc=86, c=c, dev=dev)
assert c.surplus_active and d.command == CHARGE, d
# Netzladen hat Vorrang
s4 = Settings(); s4.surplus_on = True; s4.grid_charge_on = True
d, c, *_ = surplus_run(s4, 300, 900, 3, soc=40)
assert d.reason.startswith("Netzladen") and not c.surplus_active, d
# Gerät lädt dauerhaft mehr bzw. weniger als befohlen -> Netz trotzdem auf den Offset
for bias in (80, -50):
    c, imp, grids = Controller(), 0.0, []
    for _ in range(120):
        grids.append(imp - 600)
        d = c.step(s, grids[-1], 50.0, time(12, 0), 5, actual_w=-imp)
        t = max(0.0, d.power_w + bias) if d.command == CHARGE and d.power_w else 0.0
        imp = t if t < imp else min(t, imp + 170)
    assert max(abs(g + 30) for g in grids[-40:]) <= 20, (bias, grids[-40:])
print("Überschuss laden OK")

# 7d) PV-Reserve: nach der SoC-Reserve nur PV − Reserve abgeben, bis der Akku über die Zyklus-Schwelle lädt
def pv_run(s, house, pv, cycles, soc, c=None):
    """Haus zieht `house`, Solakon gibt den Sollwert ab (sofort umgesetzt)."""
    c = c or Controller()
    d = None
    out = 0.0
    for _ in range(cycles):
        grid = house - out
        d = c.step(s, grid, soc, time(12, 0), 5.0, pv_w=pv)
        out = d.power_w if d.command == DISCHARGE else 0.0
    return d, c

s = Settings(); s.pv_reserve_on = True; s.pv_reserve_soc = 60; s.pv_reserve_w = 50; s.min_soc = 10
# Unbekannter Zyklus mitten im Band -> Schonbetrieb: höchstens PV − Reserve
d, c = pv_run(s, 600, 400, 60, soc=40)
assert c.pv_cycle is False and c.pv_reserve_limited, d
assert d.command == DISCHARGE and d.power_w <= 350 and d.power_w >= 340, d
assert "PV-Reserve" in d.reason, d
# Über der Schwelle: voller Zyklus, PI regelt den ganzen Bedarf
d, c = pv_run(s, 600, 400, 60, soc=60, c=c)
assert c.pv_cycle is True and not c.pv_reserve_limited, d
assert abs(d.power_w - (600 - s.target_grid_w)) <= 20, d
# Zyklus läuft bis zur SoC-Reserve weiter (kein Schonbetrieb bei 30 %)
d, c = pv_run(s, 600, 400, 30, soc=30, c=c)
assert c.pv_cycle is True and d.power_w > 400, d
# SoC-Reserve beendet den Zyklus; danach Schonbetrieb, auch nachdem die Reserve-Hysterese frei ist
d, c = pv_run(s, 600, 400, 3, soc=10, c=c)
assert c.pv_cycle is False and d.command == DISCHARGE and d.power_w == 0, d
d, c = pv_run(s, 600, 400, 60, soc=20, c=c)
assert c.pv_reserve_limited and d.power_w <= 350, d
# Kein Pendeln an der Reserve (#5): der SoC springt unter Last 26 -> 25 -> 26 %, die PV-Abgabe läuft durch
s5 = Settings(); s5.pv_reserve_on = True; s5.pv_reserve_soc = 35; s5.min_soc = 25; s5.soc_hysteresis = 1
d, c5 = pv_run(s5, 600, 220, 3, soc=26)
for soc in (25, 26, 25, 26, 25):
    d, c5 = pv_run(s5, 600, 220, 5, soc=soc, c=c5)
    assert d.command == DISCHARGE and 0 < d.power_w <= 170, (soc, d)
# ... fällt er trotzdem weiter, lädt die ganze PV den Akku, bis Reserve + Hysterese erreicht ist
for soc, on in ((24, False), (25, False), (26, True)):
    d, c5 = pv_run(s5, 600, 220, 5, soc=soc, c=c5)
    assert d.command == DISCHARGE and (d.power_w > 0) == on, (soc, d)
# ... ohne PV-Reserve sperrt die SoC-Reserve weiterhin sofort
s5.pv_reserve_on = False
d, c5 = pv_run(s5, 600, 220, 1, soc=25, c=c5)
assert d.command == DISCHARGE and d.power_w == 0 and c5.soc_blocked, d
# Nachts (keine PV) und ohne PV-Wert: keine Entladung
d, c = pv_run(s, 600, 0, 20, soc=20, c=c)
assert d.power_w == 0, d
d, c2 = pv_run(s, 600, None, 5, soc=40)
assert d.command == DISCHARGE and d.power_w == 0 and c2.pv_reserve_limited, d
# PV-Reserve aus: Zyklus wird mitgeführt, begrenzt aber nicht
s2 = Settings(); s2.pv_reserve_soc = 60
d, c = pv_run(s2, 600, 400, 60, soc=40)
assert c.pv_cycle is False and not c.pv_reserve_limited and d.power_w > 500, d
# Zyklus übersteht reset() (Regler aus/an)
c.pv_cycle = True; c.reset()
assert c.pv_cycle is True
print("PV-Reserve OK")

# 7e) Negativer Ziel-Netzwert: der Akku speist etwas ein (Haus 300 W, Ziel −50 W -> ~350 W Abgabe)
s = Settings(); s.target_grid_w = -50
d, c = pv_run(s, 300, 400, 60, soc=50)
assert d.command == DISCHARGE and abs(d.power_w - 350) <= 20, d
print("Negativer Ziel-Netzwert OK")

# 7f) Wallbox: Solarstrom erst in den Akku ("Akku zuerst")
s = Settings(); s.surplus_on = True; s.wallbox_battery_first_on = True
d, c, *_ = surplus_run(s, 300, 900, 30, wallbox=4000)
assert d.command == CHARGE and c.surplus_active and abs(d.power_w - 570) <= 20, d   # Hoymiles-Überschuss in den Akku

def full_run(s, house, wallbox, avail, cycles, soc=100.0, c=None):
    """Akku voll: das Gerät regelt die PV auf die Abgabe ab (gemessene PV = min(verfügbar, Abgabe))."""
    c = c or Controller()
    out, d, bat = 0.0, None, []
    for _ in range(cycles):
        pv = min(avail, out)
        d = c.step(s, house + wallbox - out, soc, time(12, 0), 5, wallbox_w=wallbox, actual_w=out, pv_w=pv)
        out = d.power_w if d.command == DISCHARGE else 0.0
        bat.append(out - min(avail, out))  # > 0: Akku entlädt
    return d, c, bat

d, c, bat = full_run(s, 300, 4000, 700, 120)
assert c.battery_full and c.wallbox_pv_w > 0 and 680 <= d.power_w <= 760, d   # PV ans Auto statt abregeln
assert max(bat[-40:]) <= 60, max(bat[-40:])                                   # Akku liefert praktisch nichts
assert "PV an die Wallbox" in d.reason, d
d, c, _ = full_run(s, 300, 4000, 2000, 120)
assert 780 <= d.power_w <= 800, d                                              # höchstens max. Entladeleistung
d, c, _ = full_run(s, 300, 4000, 700, 60, soc=50)
assert not c.battery_full and c.wallbox_pv_w == 0 and abs(d.power_w - 280) <= 20, d   # Akku nicht voll: nur Haus
d, c, _ = full_run(s, 300, 0, 700, 60)
assert c.wallbox_pv_w == 0 and abs(d.power_w - 280) <= 20, d                  # ohne Wallbox wie bisher
s2 = Settings(); s2.surplus_on = True
d, c, _ = full_run(s2, 300, 4000, 700, 60)
assert c.wallbox_pv_w == 0 and abs(d.power_w - 280) <= 20, d                  # Schalter aus: wie bisher
d, c, *_ = surplus_run(s2, 300, 900, 10, wallbox=4000)
assert d.command == DISCHARGE and d.power_w == 0 and not c.surplus_active, d                           # Schalter aus: Hoymiles ans Auto
print("Wallbox Akku zuerst OK")

# 7g) Hoymiles-Limit (Ahoy): Akku voll -> Festwert, reicht die Solakon-PV nicht -> Hoymiles hebt an
class HoyPlant:
    """Haus + Hoymiles (folgt dem Limit mit 1 Zyklus Verzögerung) + voller Solakon (PV auf Abgabe abgeregelt)."""

    def __init__(self, s, c=None, soc=100.0):
        self.s, self.c, self.soc = s, c or Controller(), soc
        self.out, self.limit, self.hoy, self.grid, self.draw = 0.0, s.hoy_max_w, 0.0, 0.0, 0.0
        self.grids, self.draws = [], []

    def run(self, load, hoy_avail, pv_avail, cycles, soc=None, wallbox=None):
        soc = self.soc if soc is None else soc
        for _ in range(cycles):
            self.hoy = min(self.limit, hoy_avail)
            pv = min(pv_avail, self.out)
            self.draw = self.out - pv                       # > 0: Akku entlädt
            self.grid = load + (wallbox or 0.0) - self.hoy - self.out
            d = self.c.step(self.s, self.grid, soc, time(12, 0), 5, wallbox_w=wallbox, actual_w=self.out, pv_w=pv)
            self.out = d.power_w if d.command == DISCHARGE else 0.0
            if self.c.hoy_limit_w is not None:
                self.limit = self.c.hoy_limit_w
            self.grids.append(self.grid)
            self.draws.append(self.draw)
        return self


sh = Settings(); sh.hoymiles_on = True
pl = HoyPlant(sh)
pl.run(300, 1000, 400, 1)
assert pl.c.hoy_limit_w == sh.hoy_base_w, pl.c.hoy_limit_w                    # gerade voll: sofort Festwert
pl.run(300, 1000, 400, 60)
assert pl.c.hoy_limit_w == sh.hoy_base_w and max(pl.draws[-30:]) <= 20, (pl.c.hoy_limit_w, pl.draws[-1])  # Solakon-PV deckt den Rest
pl.run(900, 1000, 400, 80)                                                       # Last steigt, Solakon-PV reicht nicht
assert 440 <= pl.c.hoy_limit_w <= 560, pl.c.hoy_limit_w                         # Hoymiles hebt an (≈ 900 − 400)
assert max(pl.draws[-20:]) <= 60, max(pl.draws[-20:])                           # Akku praktisch nicht angezapft
pl.run(300, 1000, 400, 60)                                                       # Last sinkt wieder: Einspeisung nur kurz
assert pl.c.hoy_limit_w <= 400, pl.c.hoy_limit_w                                # Limit wird gesenkt (Last 300 W + Toleranz)
exp = sum(1 for g in pl.grids[-60:] if g < -sh.hoy_export_w)
assert exp <= 25, exp                                                            # Einspeisen dauert nicht ewig
assert pl.grid >= -sh.hoy_export_w - 1, pl.grid                                  # am Ende höchstens die Toleranz
lim = pl.c.hoy_limit_w
pl.run(300, 1000, 400, 130)
assert pl.c.hoy_limit_w < lim and max(pl.draws[-30:]) <= 60, (pl.c.hoy_limit_w, lim)   # Rückweg Richtung Festwert (Probe)
pl2 = HoyPlant(sh, soc=50.0); pl2.run(300, 1000, 400, 20)
assert pl2.c.hoy_limit_w == sh.hoy_max_w, pl2.c.hoy_limit_w                    # Akku nicht voll: volle Leistung
pl.run(300, 1000, 400, 5, soc=80)
assert pl.c.hoy_limit_w == sh.hoy_max_w, pl.c.hoy_limit_w                      # wieder lade-bar: zurück auf voll
off = Settings(); pl3 = HoyPlant(off); pl3.run(300, 1000, 400, 20)
assert pl3.c.hoy_limit_w is None, pl3.c.hoy_limit_w                            # Schalter aus: kein Limit
# #22: ab 83 % fest auf dem Festwert, unter 81 % wieder voll; nur langer Netzbezug hebt an
st = Settings(); st.hoymiles_on = True
ct = Controller()
def hoy(grid, soc, n=1, out=0):
    for _ in range(n):
        ct.step(st, grid, soc, time(12, 0), 5, actual_w=out, pv_w=400)
    return ct.hoy_limit_w
assert hoy(0, 82) == 1200 and hoy(0, 83) == 120 and hoy(0, 81) == 120 and hoy(0, 80.9) == 1200
assert hoy(0, 85, out=700) > 120                       # Akku würde angezapft (Abgabe > PV): Hoymiles hebt sofort an
assert hoy(0, 85, 20, out=700) >= 420
assert hoy(-300, 85, 100) == 120                       # Einspeisung -> zurück auf den Festwert
assert hoy(0, 100) == 120 and hoy(0, 97) == 120 and hoy(0, 80) == 1200   # voll -> Schwelle -> frei
c4 = Controller()
c4.step(sh, 0.0, 100.0, time(12, 0), 5, actual_w=None, pv_w=None)
assert c4.hoy_limit_w == sh.hoy_base_w
for _ in range(20):
    c4.step(sh, 300.0, 100.0, time(12, 0), 5, actual_w=None, pv_w=None)
assert c4.hoy_limit_w == sh.hoy_base_w, c4.hoy_limit_w                         # ohne Ist/PV bleibt das Limit stehen
# Netzbezug trotz ausreichender Solakon-PV (#9): der Solakon ist an seiner Grenze, der Hoymiles hebt an
for winter, load, pv_avail in ((True, 1000, 600), (False, 2000, 1500)):
    sn = Settings(); sn.hoymiles_on = True; sn.max_discharge_w = 1200
    sn.winter_on, sn.winter_grid_charge_on, sn.winter_max_discharge_w = winter, False, 400
    pn = HoyPlant(sn); pn.run(load, 1000, pv_avail, 200)
    # höchstens Ziel + ein Schritt (Rückweg-Probe): kein nennenswerter Netzbezug mehr
    assert max(pn.grids[-80:]) <= sn.target_grid_w + sn.hoy_step_w + 20, (winter, max(pn.grids[-80:]))
    assert min(pn.grids[-80:]) >= -sn.hoy_export_w, (winter, min(pn.grids[-80:]))  # und keine Einspeisung
    lims = pn.c.hoy_limit_w
    assert 550 <= lims <= 850, (winter, lims)
    pn.run(300, 1000, pv_avail, 120)                                             # Last weg: Limit sinkt wieder
    assert pn.c.hoy_limit_w <= 350 and pn.grid >= -sn.hoy_export_w - 1, (pn.c.hoy_limit_w, pn.grid)
# ... kurze Lastspitze (30 s): Limit bleibt stehen
pn = HoyPlant(sn); pn.run(300, 1000, 1500, 40); pn.run(3000, 1000, 1500, 6); pn.run(300, 1000, 1500, 20)
assert pn.c.hoy_limit_w == sn.hoy_base_w, pn.c.hoy_limit_w
# ... Auto lädt aus dem Netz, der Akku ist ausgenommen: der Hoymiles hilft mit
pn = HoyPlant(sn); pn.run(300, 1000, 1500, 200, wallbox=4000)
assert pn.c.hoy_limit_w >= 1000, pn.c.hoy_limit_w
# #20: Akku nicht voll, nimmt aber nur 100 W an -> trotz Überschussladen Einspeisung -> Hoymiles drosseln
def stuck_run(c, s, house, cycles, accept=100.0, hoy=920.0):
    imp, grids = 0.0, []
    for _ in range(cycles):
        lim = c.hoy_limit_w if c.hoy_limit_w is not None else s.hoy_max_w
        grid = house + imp - min(hoy, lim)
        grids.append(grid)
        d = c.step(s, grid, 88.0, time(12, 0), 5, actual_w=-imp, pv_w=1900)
        imp = min(accept, d.power_w) if d.command == CHARGE else 0.0
    return grids
sk = Settings(); sk.hoymiles_on = True; sk.surplus_on = True; sk.hoy_throttle_soc = 100
ck = Controller(); g = stuck_run(ck, sk, 600, 10)
assert ck.hoy_limit_w == sk.hoy_max_w, ck.hoy_limit_w                           # kurz (Hochfahren): nicht drosseln
g = stuck_run(ck, sk, 600, 200)
assert ck.hoy_limit_w < 920 and max(g[-40:]) <= 100 and min(g[-40:]) >= -sk.hoy_export_w - sk.hoy_step_w, (ck.hoy_limit_w, g[-40:])
low = ck.hoy_limit_w; stuck_run(ck, sk, 1500, 100)
assert ck.hoy_limit_w > low, (ck.hoy_limit_w, low)                              # Last steigt: wieder anheben
sk.surplus_on = False; stuck_run(ck, sk, 600, 2)
assert ck.hoy_limit_w == sk.hoy_max_w, ck.hoy_limit_w                           # ohne Überschussladen: volles Limit
print("Hoymiles-Limit OK")

# --- Akku zuerst -------------------------------------------------------------------------
t = time(12, 0)
s = Settings(); s.battery_priority_on = True
c = Controller()
d = c.step(s, 600, 50, t)
assert d.command == DISCHARGE and d.power_w == 0, d  # Hausbedarf, aber Akku gibt nichts ab
for _ in range(20):
    d = c.step(s, 600, 50, t)
assert d.command == DISCHARGE and d.power_w == 0, d  # keine Freigabe nach Leerlauf-Zyklen
d = c.step(s, 600, 100, t)
assert d.command == DISCHARGE and d.power_w > 0, d  # Akku voll: normale Nulleinspeisung
d = c.step(s, 600, 99, t)
assert d.power_w > 0, d  # Hysterese: bleibt voll bis unter 100 − 3 %
d = c.step(s, 600, 96, t)
assert d.power_w == 0, d
s.surplus_on = True
d = c.step(s, -500, 50, t, actual_w=0.0)
assert d.command == CHARGE and d.power_w > 0, d  # Überschuss laden läuft weiter
print("Akku zuerst OK")

# 7b) Frostschutz: Hysterese, ohne Messwert Zustand halten, übersteht reset()
s = Settings(); c = Controller()
assert [c.update_frost(s, x) for x in (2.0, 1.9, None, 4.9, 5.0, 2.0, None)] == [False, True, True, True, False, False, False]
c.update_frost(s, 1.0); c.reset(); assert c.frost_active
s.frost_on = False; assert not c.update_frost(s, -5.0)
s.frost_on, s.frost_resume_c = True, 0.0                       # Rückkehr-Schwelle unter der Freigabe: kein Pendeln
assert [c.update_frost(s, x) for x in (1.9, 1.0, 2.0)] == [True, True, False]
print("Frostschutz OK")

# 7c) #24: Nulleinspeisung an -> der Regler ist immer Master, bei jedem Akkustand
for soc in (5, 30, 97, 98, 99, 100):
    s = Settings(target_grid_w=-10.0, max_discharge_w=1200.0, max_soc_on=True, max_soc=100.0); c = Controller()
    d = c.step(s, -600, soc, t, actual_w=1070.0)                    # wie direkt nach einem Neustart
    assert d.command == DISCHARGE and d.power_w == (0 if soc <= 10 else 480), (soc, d)
    for g in [-600] * 50 + [0] * 50:
        d = c.step(s, g, soc, t, actual_w=0.0)
        assert d.command == DISCHARGE, (soc, d)
s.zero_export_on = False
assert c.step(s, -600, 100, t, actual_w=0.0).command == IDLE        # Nulleinspeisung aus: Freigabe
print("Regler bleibt Master OK")

# 8) Settings-Serialisierung
s = Settings()
dct = s.to_dict()
s2 = Settings()
s2.update_from_dict({**dct, "winter_window_start": "22:30", "min_soc": 15, "winter_on": 1})
assert s2.winter_window_start == time(22, 30) and s2.min_soc == 15 and s2.winter_on is True
print("\nAlle Checks OK")
