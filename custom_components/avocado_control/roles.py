"""Die neun Fernsteuer-Modi des Solakon ONE (Avocado 22 Pro) – ohne Home-Assistant-Abhängigkeiten.

Der Modus-Code folgt dem Bitfeld des Fernsteuer-Registers: Bit 0 = ein, Bit 1 = Richtung
(0 = entladen/Erzeugung, 1 = laden/Verbrauch), Bits 3..2 = Bezugspunkt der Leistung
(0 = Wechselrichter mit PV-Priorität, 1 = Batterie, 2 = Netzzähler, 3 = Wechselrichter mit AC zuerst).
Die Optionsnamen der Select-Entität unterscheiden sich je nach Version/Sprache der Solakon-Integration,
deshalb ordnet der Einrichtungsdialog jeder Rolle eine Option zu (mit automatischem Vorschlag).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

DISCHARGE = "discharge"
CHARGE = "charge"


@dataclass(frozen=True)
class Role:
    key: str
    label: str
    code: int
    direction: str | None  # discharge | charge | None (aus)
    pi_ok: bool  # für Nulleinspeisung/Netzladen geeignet (Leistung am Wechselrichter/Batterie)


ROLE_LIST = (
    Role("disabled", "Aus (Gerät autonom)", 0, None, False),
    Role("inv_discharge_pv", "Wechselrichter entladen (PV-Priorität)", 1, DISCHARGE, True),
    Role("inv_charge_pv", "Wechselrichter laden (PV-Priorität)", 3, CHARGE, True),
    Role("bat_discharge", "Batterie entladen", 5, DISCHARGE, True),
    Role("bat_charge", "Batterie laden", 7, CHARGE, True),
    Role("grid_discharge", "Netz entladen (Zähler nötig)", 9, DISCHARGE, False),
    Role("grid_charge", "Netz laden (Zähler nötig)", 11, CHARGE, False),
    Role("inv_discharge_ac", "Wechselrichter entladen (AC zuerst)", 13, DISCHARGE, True),
    Role("inv_charge_ac", "Wechselrichter laden (AC zuerst)", 15, CHARGE, True),
)
ROLES = {r.key: r for r in ROLE_LIST}
LABEL_TO_KEY = {r.label: r.key for r in ROLE_LIST}

DEFAULT_DISCHARGE = "inv_discharge_pv"
DEFAULT_CHARGE = "inv_charge_pv"


def guess_role(option: str) -> str | None:
    """Ordnet einen Optionsnamen (EN/DE/Zahl) einer Rolle zu."""
    o = option.strip().lower()
    if o.isdigit():
        return next((r.key for r in ROLE_LIST if str(r.code) == o), None)
    if re.search(r"disabled|\baus\b|^off$|deaktiv", o):
        return "disabled"
    if re.search(r"discharge|entlad|export", o):
        direction = DISCHARGE
    elif re.search(r"charge|lad|import", o):
        direction = CHARGE
    else:
        return None
    if re.search(r"grid|netz", o):
        target = "grid"
    elif re.search(r"batter|akku", o):
        target = "bat"
    elif re.search(r"\bac\b", o):
        target = "inv_ac"
    else:
        target = "inv_pv"
    prefix = {"grid": "grid", "bat": "bat", "inv_ac": "inv", "inv_pv": "inv"}[target]
    suffix = "_ac" if target == "inv_ac" else ("_pv" if target == "inv_pv" else "")
    return f"{prefix}_{direction}{suffix}"


def guess_roles(options: list[str]) -> dict[str, str]:
    """role -> Optionsname (erste passende Option je Rolle)."""
    out: dict[str, str] = {}
    for opt in options:
        key = guess_role(opt)
        if key and key in ROLES and key not in out:
            out[key] = opt
    return out
