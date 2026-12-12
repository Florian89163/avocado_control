"""Zuordnung der Optionsnamen zu Rollen (python3 tests/roles_test.py)."""
import importlib.util, sys
from pathlib import Path
p = Path(__file__).resolve().parents[1] / "custom_components" / "avocado_control" / "roles.py"
spec = importlib.util.spec_from_file_location("roles", p)
r = importlib.util.module_from_spec(spec); sys.modules["roles"] = r; spec.loader.exec_module(r)

EN = ["Disabled", "INV Discharge (PV Priority)", "INV Charge (PV Priority)", "Battery Discharge", "Battery Charge",
      "Grid Discharge", "Grid Charge", "INV Discharge (AC First)", "INV Charge (AC First)"]
want = ["disabled", "inv_discharge_pv", "inv_charge_pv", "bat_discharge", "bat_charge",
        "grid_discharge", "grid_charge", "inv_discharge_ac", "inv_charge_ac"]
assert [r.guess_role(o) for o in EN] == want, [r.guess_role(o) for o in EN]
DE = ["AUS", "Inverter export (PV Priorität)", "Inverter import (PV Priorität)", "Batterie entladen", "Batterie laden", "Netz export", "Netz import"]
assert [r.guess_role(o) for o in DE] == want[:7], [r.guess_role(o) for o in DE]
NUM = ["0", "1", "3", "5", "7", "9", "11", "13", "15"]
assert [r.guess_role(o) for o in NUM] == want
g = r.guess_roles(EN)
assert len(g) == 9 and g["bat_charge"] == "Battery Charge"
assert r.guess_role("irgendwas") is None
# Solakon-Integration 2.0.0: Select-Optionen sind nur noch die Registerwerte (0 aus, 1 entladen, 3 laden)
assert r.guess_roles(["0", "1", "3"]) == {"disabled": "0", "inv_discharge_pv": "1", "inv_charge_pv": "3"}
# Geräte-Ladelimit automatisch finden (echte Solakon-ONE-Entitäten)
SOLAKON = [
    ("number.solakon_one_minimaler_ladestand", "Minimaler Ladestand", "%"),
    ("number.solakon_one_maximaler_ladestand", "Maximaler Ladestand", "%"),
    ("number.solakon_one_minimaler_ladestand_netzbetrieb", "Minimaler Ladestand (Netzbetrieb)", "%"),
    ("number.solakon_one_maximaler_ladestrom", "Maximaler Ladestrom", "A"),
    ("number.solakon_one_maximaler_entladestrom", "Maximaler Entladestrom", "A"),
    ("number.solakon_one_fernsteuerung_leistung", "Fernsteuerung Leistung", "W"),
    ("number.solakon_solakon_one_netz_ausgangsleistungsgrenze", "Netz Ausgangsleistungsgrenze", "W"),
]
cands = [(e, f"{e} {n}", u) for e, n, u in SOLAKON]
assert r.pick_max_soc_entity(cands) == "number.solakon_one_maximaler_ladestand"
assert r.pick_max_soc_entity([("number.x_max_soc", "number.x_max_soc Max SoC", "%")]) == "number.x_max_soc"
# mehrdeutig oder nichts passendes -> None (lieber nichts schreiben)
two = [("number.a", "number.a Max SoC", "%"), ("number.b", "number.b Max Ladestand", "%")]
assert r.pick_max_soc_entity(two) is None
assert r.pick_max_soc_entity([c for c in cands if "maximaler_ladestand" not in c[0]]) is None
# Ist-Leistung des Solakon automatisch finden (echte Sensoren des Geräts)
SENS = [(f"sensor.solakon_one_string_{i}_leistung", f"String {i} Leistung", "power") for i in range(1, 5)] + [
    ("sensor.solakon_one_pv_leistung", "PV Leistung", "power"),
    ("sensor.solakon_one_leistung", "Leistung", "power"),
    ("sensor.solakon_one_batterie_leistung_2", "Batterie Leistung", "power"),
    ("sensor.solakon_one_steckdose_leistung", "Steckdose Leistung", "power"),
    ("sensor.solakon_solakon_one_verfugbare_exportleistung", "Verfügbare Exportleistung", "power"),
    ("sensor.solakon_one_batterie_ladestand", "Batterie Ladestand", "battery"),
]
assert r.pick_actual_power_entity(SENS) == "sensor.solakon_one_leistung"
assert r.pick_actual_power_entity([("sensor.x", "Power", "power")]) == "sensor.x"
assert r.pick_actual_power_entity([c for c in SENS if c[1] != "Leistung"]) is None
assert r.pick_actual_power_entity(SENS + [("sensor.y", "Leistung", "power")]) is None   # mehrdeutig
# PV-Leistung (für die PV-Reserve) automatisch finden – keine String-Leistungen
assert r.pick_pv_power_entity(SENS) == "sensor.solakon_one_pv_leistung"
assert r.pick_pv_power_entity([c for c in SENS if c[1] != "PV Leistung"]) is None
assert r.pick_pv_power_entity(SENS + [("sensor.z", "PV Power", "power")]) is None   # mehrdeutig
assert r.pick_pv_power_entity([("sensor.p", "PV Leistung", None)]) is None   # keine Leistungs-Klasse
print("Rollen-Zuordnung OK")
