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


_MAX_RE = re.compile(r"max", re.I)
_MIN_RE = re.compile(r"min|netzbetrieb|grid", re.I)
_SOC_RE = re.compile(r"soc|ladestand|charge.?level|state.?of.?charge|ladezustand", re.I)


def pick_max_soc_entity(candidates: list[tuple[str, str, str | None]]) -> str | None:
    """Wählt aus den Number-Entitäten des Solakon-Geräts das Max-SoC-Limit.

    candidates: (entity_id, Name/Suchtext, Einheit). Nur Prozentwerte mit "max" und ohne "min" zählen;
    ein Treffer mit SoC/Ladestand im Namen wird bevorzugt. Mehrdeutig -> None (lieber nichts schreiben).
    """
    hits = [
        (eid, text)
        for eid, text, unit in candidates
        if unit == "%" and _MAX_RE.search(text) and not _MIN_RE.search(text)
    ]
    soc_hits = [eid for eid, text in hits if _SOC_RE.search(text)]
    if len(soc_hits) == 1:
        return soc_hits[0]
    if not soc_hits and len(hits) == 1:
        return hits[0][0]
    return None


def guess_roles(options: list[str]) -> dict[str, str]:
    """role -> Optionsname (erste passende Option je Rolle)."""
    out: dict[str, str] = {}
    for opt in options:
        key = guess_role(opt)
        if key and key in ROLES and key not in out:
            out[key] = opt
    return out


_ACTUAL_NAMES = {"leistung", "power", "ac power", "ac leistung", "active power", "wirkleistung", "output power"}


def pick_actual_power_entity(candidates: list[tuple[str, str | None, str | None]]) -> str | None:
    """Wählt aus den Sensoren des Solakon-Geräts die Ist-Leistung am Netzanschluss.

    candidates: (entity_id, Originalname, device_class). Nur Leistungssensoren, deren Originalname genau
    "Leistung"/"Power" (o. ä.) lautet – nicht PV-, String-, Batterie- oder Steckdosen-Leistung.
    Mehrdeutig -> None.
    """
    hits = [
        eid
        for eid, name, dclass in candidates
        if dclass == "power" and (name or "").strip().lower() in _ACTUAL_NAMES
    ]
    return hits[0] if len(hits) == 1 else None


_PV_NAMES = {"pv leistung", "pv-leistung", "pv power", "pv input power", "solarleistung", "solar power"}


def pick_pv_power_entity(candidates: list[tuple[str, str | None, str | None]]) -> str | None:
    """Wählt aus den Sensoren des Solakon-Geräts die gesamte PV-Leistung (DC-Eingang).

    candidates wie bei pick_actual_power_entity. Nur Leistungssensoren mit Originalname "PV Leistung"
    (o. ä.) – keine String-Leistungen. Mehrdeutig -> None.
    """
    hits = [
        eid
        for eid, name, dclass in candidates
        if dclass == "power" and (name or "").strip().lower() in _PV_NAMES
    ]
    return hits[0] if len(hits) == 1 else None
