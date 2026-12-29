# Technik

## Dateien

| Datei | Aufgabe |
|---|---|
| `custom_components/avocado_control/controller.py` | Reine Regelungslogik ohne HA-Importe: `Settings` (alle Schalter/Werte), `Controller.step()` → `Decision(command, power_w, reason)`. **Jede Regelungsänderung gehört hierher.** |
| `coordinator.py` | `DataUpdateCoordinator`: liest Sensoren, ruft den Controller, schreibt ins Gerät; Failsafe, Timeout-Refresh, Geräte-Max-SoC-Sync, automatische Erkennung, Speichern |
| `roles.py` | Die 9 Solakon-Modi, Erraten der Optionsnamen, Erkennung von Max-SoC-, Ist- und PV-Entität |
| `config_flow.py` | Einrichtung (2 Schritte) und Options-Flow |
| `switch.py`, `number.py`, `select.py`, `time.py` | Einstellbare Entitäten (lesen/schreiben direkt `Settings`) |
| `sensor.py`, `binary_sensor.py` | Diagnose-Entitäten |
| `entity.py` | Basisklasse: feste Entity-ID `<domain>.avocado_<key>`, gemeinsames Gerät |
| `const.py` | Konfigurationsschlüssel, Plattformen, Standardwerte |
| `strings.json`, `translations/de.json`, `en.json` | Texte der Dialoge (strings = de) |
| `dashboards/avocado_dashboard.yaml` | Lovelace-Dashboard (4 Tabs) mit Platzhaltern für fremde Entitäten |
| `simulation/index.html` | Browser-Simulation mit JS-Port des Controllers |
| `tests/` | Logik-, Rollen-, Coordinator- (mit HA-Stubs) und PI-Tuning-Tests |

## Ablauf eines Zyklus (`_async_update_data`)

1. Geräte-Max-SoC abgleichen (setzen bzw. wiederherstellen).
2. Regler aus → freigeben, zurücksetzen, fertig.
3. Netz, SoC, Wallbox, Ist-Leistung, PV lesen (kW → W). Regelabweichung berechnen.
4. Frostschutz greift → freigeben, fertig (Schwellen mit Hysterese in `Controller.update_frost`).
   Manueller Modus → eigener Zweig, fertig.
5. Netz oder SoC fehlt, oder der Netzsensor hat sich seit 120 s nicht gemeldet → Failsafe (freigeben).
6. `dt` aus der echten Zeit seit dem letzten Lauf (0,5 s … 3 × Intervall).
7. `Controller.step(settings, netz, soc, uhrzeit, dt, wallbox, ist, pv)` → Entscheidung.
8. PV-Zyklus geändert → speichern. Hinweise an den Status hängen.
9. Passende Rolle wählen (Wunschmodus, sonst erster passender zugeordneter); keiner → freigeben.
10. Schreiben (außer Simulation).

### Innerhalb von `Controller.step`
```
update_max_soc → update_pv_cycle → Wallbox-Anteil abziehen → „Akku voll“ nachführen
→ Netzladen → Winter-Netzladen → Überschuss laden
→ Nulleinspeisung aus? → Leerlauf
→ max. Entladung (Winter) → PV-Reserve-Deckel → „Akku zuerst“-Zuschlag → PI (_zero_export)
```

## Schreiben ins Gerät

Reihenfolge (Community-Erfahrung mit dem Solakon):
1. **Modus** (Select) – nur bei Änderung, oder wenn das Gerät während der Steuerung 3 Zyklen lang einen
   anderen Modus meldet (z. B. nach einem Neustart). Dann folgen auch Timeout und Leistung neu.
2. **Timeout** (Number) direkt danach, dann 1 s warten.
3. **Leistung** (Number) – nur bei Änderung (gerundet auf W).

Der Timeout wird alle Timeout/2 erneuert, solange gesteuert wird. **Timeout 0 wird nie geschrieben**
(das Gerät würde keine Befehle mehr annehmen); erlaubt sind 30–3600 s.

Freigabe = Modus „Aus“ schreiben – nur, wenn der Regler zuvor selbst gesteuert hat.

## Persistenz

`Store` unter `.storage/avocado_control.<entry_id>`:
`settings` (alle Schalter/Werte), `enabled`, `dry_run`, `orig_max_soc` (gemerkter Gerätewert),
`pv_cycle` (Entladezyklus der PV-Reserve). Gespeichert wird verzögert (1 s) nach jeder Änderung.

## Automatische Erkennung

Gesucht wird unter den Entitäten des Geräts, zu dem der Fernsteuer-Modus-Select gehört:

| Was | Regel | Mehrdeutig |
|---|---|---|
| Geräte-Ladelimit | Number in %, Name mit „max“, ohne „min/netz/grid“, bevorzugt mit „SoC/Ladestand“ | keine |
| Ist-Leistung | Sensor `device_class: power`, Originalname genau „Leistung“/„Power“ … | keine |
| PV-Leistung | Sensor `device_class: power`, Originalname „PV Leistung“/„PV Power“ … | keine |
| Kälteste Zelle | Sensor mit Schlüssel `bms1_min_temp` der Solakon-Integration (Unique-ID) | – |

Im Options-Flow fest gewählte Entitäten haben Vorrang.

## Einrichtung

1. **Entitäten**: Netzleistung (W, + Bezug), SoC, Fernsteuer-Modus (Select), Fernsteuer-Leistung (Number),
   optional Fernsteuer-Timeout (Number) und Wallbox-Leistung.
2. **Modus-Zuordnung**: jeder der 9 Rollen eine Option des Selects zuordnen (vorausgefüllt). Pflicht:
   „Aus“ und mindestens ein Entlade-Modus für die Nulleinspeisung.

Die Zuordnung ist nachträglich nur durch Löschen und Neuanlegen änderbar; alles andere im Options-Flow.
Nur eine Instanz möglich.

## Sicherheitsregeln

- Start **aus** + **Simulation**.
- Failsafe bei fehlenden Messwerten, Regler aus, Entladen der Integration → Freigabe.
- Erst Modus + Timeout, dann Leistung; Timeout nie 0.
- Netz-Modi nur manuell.
- Geräte-Max-SoC: Original merken, bei Aus/Simulation/Entladen wiederherstellen, nur bei Änderung schreiben.
- Überschuss laden: nur echte Einspeisung (ohne Wallbox-Abzug, außer „Akku zuerst“), beim Hochfahren nur
  senken, unter Mindestleistung 0, ohne Ist-Leistung kein Laden, AC-Grenze 1200 W.
- PV-Reserve ohne PV-Wert: keine Entladung.
- Frostschutz geht allem vor, auch dem manuellen Modus; ohne Messwert bleibt der letzte Zustand.

## Tests

```powershell
$py = "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe"
& $py -X utf8 tests\sim.py              # Regelungslogik, alle Funktionen (Pass/Fail)
& $py -X utf8 tests\roles_test.py       # Modus-Erraten, Entitäts-Erkennung
& $py -X utf8 tests\coordinator_test.py # Coordinator mit HA-Stubs: geschriebene Modi/Werte, Failsafe
& $py -X utf8 tests\parity_test.py     # Python-Controller gegen JS-Port der Simulation (Node.js nötig)
& $py -X utf8 tests\pi_tuning.py        # PI-Tuning gegen Strecke mit Totzeit (Analyse)
```

Alle müssen grün sein. Noch offen: echte HA-Tests mit `pytest-homeassistant-custom-component`
(`requirements_test.txt`).

`simulation/index.html` im Browser öffnen: Netz, SoC, PV, Wallbox per Schieber, alle Schalter, Verlauf.
Bei jeder Änderung an `controller.py` den JS-Port mitziehen (fehlt dort noch: Max-SoC-Begrenzer).

## Ungeklärt (am Gerät prüfen)

Gerätelatenz und PI-Tuning, Unterschied PV-Priorität vs. AC zuerst, Verhalten beim Timeout-Ablauf,
Semantik der Netz-Modi.
