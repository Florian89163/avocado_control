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
print("Rollen-Zuordnung OK")
