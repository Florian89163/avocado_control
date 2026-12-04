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
print("Rollen-Zuordnung OK")
