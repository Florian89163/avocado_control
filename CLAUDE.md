# Avocado 22 Pro Regler – Projektanleitung

Custom Integration für Home Assistant (`custom_components/avocado_control`). Sie regelt den
Avocado 22 Pro (= Solakon ONE / FoxESS MQ-2200). Die Solakon-ONE-Integration bleibt Datenquelle und
Geräteschnittstelle (Modbus TCP); diese Integration schreibt nur deren Fernsteuer-Entitäten.
Sprache: Deutsch (Oberfläche, README, Commit-Texte, Kommentare).

## Funktionen
Nulleinspeisung (PI-Regler), Netzladen bis Ziel-SoC, Winter-Modus (höhere Reserve, Nacht-Netzladen),
Lade-Softstop/Max-SoC (Integration stoppt ihr eigenes Laden; optional auch als Geräte-Limit, Standard aus),
Wallbox-Ausnahme (optionaler Wallbox-Sensor wird vom Netzbezug abgezogen, erlaubter Akku-Anteil, optional „Akku zuerst“: Überschuss in den Akku, bei vollem Akku PV ans Auto), 
Überschuss laden (AC-Laden im Modus „Wechselrichter laden“, Stellwert aus der Ist-Leistung, kein PI), PV-Reserve (nach der SoC-Reserve bis zur Zyklus-Schwelle nur PV − Reserve abgeben, PV-Sensor automatisch), manueller Modus, alle 9 Solakon-Modi
zuordenbar. Hoymiles-Limit über Ahoy-DTU (MQTT, Topic im Options-Flow, Payload „600W“, nicht persistent): ab `hoy_throttle_soc` bzw. Akku voll → Festwert, sonst voll (Einspeisung trotz Überschussladen → senken); Logik in `controller.py` (`update_hoymiles`), Senden in `coordinator.py` (`_async_sync_hoymiles`). Akku zuerst (`battery_priority_on`: 0 W abgeben, alle PV in den Akku, bis „Akku voll“; Überschuss-/Netzladen laufen davor normal). Frostschutz (`frost_on`, Standard an: kälteste Zelle < 2 °C → freigeben, ab 5 °C weiter; Logik `Controller.update_frost`, Vorrang im Coordinator vor manuell und `step`, daher nicht im JS-Port). Jede Funktion hat einen eigenen Schalter. Netzsensor: Bezug positiv, Einspeisung negativ.

## Aufbau
- `controller.py` – reine Logik, keine HA-Importe. `Settings` (Dataclass, alle Schalter/Parameter),
  `Controller.step(...)`. Hier gehört jede Regelungsänderung hin.
- `coordinator.py` – liest Sensoren, ruft den Controller, schreibt in die Solakon-Entitäten,
  Failsafe, Timeout-Refresh, Persistenz (Store), Geräte-Max-SoC-Sync.
- `roles.py` – die 9 Modi (Rollen) und das Erraten der Optionsnamen.
- `config_flow.py` – Einrichtung (2 Schritte) + Options-Flow. Modus-Zuordnung nachträglich nur durch
  Löschen/Neuanlegen änderbar.
- Plattformen: sensor, binary_sensor, switch, select, number, time. Entity-IDs fest: `<domain>.avocado_<key>`.
- `dashboards/avocado_dashboard.yaml` – Lovelace-Raw-Dashboard, 4 Tabs (Übersicht, Einstellungen, Verlauf, Experte; sections, Tile-Karten mit numeric-input), braucht Power Flow Card Plus
  und apexcharts-card. Fremde Entitäten als Platzhalter (`sensor.NETZLEISTUNG` …); Entity-IDs mit dem Code abgleichen!
  Persönliche Fassung mit echten Entitäten in `dashboards/local/` (gitignored).
- Geräte-Ladelimit (Max-SoC am Solakon): nicht mehr in der Einrichtung, sondern automatisch per Entity-Registry am
  Gerät des Fernsteuer-Selects gesucht (`roles.pick_max_soc_entity`), Options-Flow überschreibt. Schalter
  `max_soc_device_on`.
- `docs/` – ausführliche Doku (Funktionen, alle Entitäten, Technik, Hardware). Bei neuen Funktionen/Entitäten
  mitpflegen (Entitäten-Tabelle, Status-Texte, Versionstabelle in `docs/README.md`).
- `simulation/index.html` – eigenständige Browser-Simulation mit JS-Port des Controllers.
  **Bei jeder Änderung an `controller.py` den JS-Port mitziehen**; `tests/parity_test.py` vergleicht Python und JS (Zufallsszenarien) und schlägt bei Abweichung fehl. Der Port ist vollständig (inkl. Max-SoC-Softstop).

## Tests (alle müssen grün sein)
```
python3 tests/sim.py
python3 tests/roles_test.py
python3 tests/coordinator_test.py   # HA-Stubs, prüft geschriebene Modi/Werte
python3 tests/parity_test.py        # Python-Controller gegen JS-Port der Simulation (braucht Node.js)
python3 tests/pi_tuning.py          # Tuning-Analyse (kein Pass/Fail)
```
Nächster Schritt: echte HA-Tests mit `pip install -r requirements_test.txt`
(`pytest-homeassistant-custom-component`), z. B. Config-Flow, Entitäten, Options-Flow.
Noch NIE gegen ein echtes Home Assistant gelaufen – Syntax per `py_compile` und Stub-Tests geprüft.

## Sicherheitsregeln (nicht aufweichen)
- Regler startet **aus** (`enabled=False`) und in **Simulation** (`dry_run=True`, rechnet, schreibt nichts).
- Failsafe: fehlende Messwerte, Regler aus, Entladen der Integration → Fernsteuerung freigeben (Modus „Aus“).
- Schreibreihenfolge: erst Modus + Timeout, dann Leistung. Timeout 30–3600 s (Standard 120 s), Refresh alle
  Timeout/2. Timeout 0 würde das Gerät keine Befehle mehr annehmen lassen → nie schreiben.
- Netz-Modi (Grid Charge/Discharge) brauchen einen Zähler am Gerät; Semantik ungeprüft → nur manuell.
- Geräte-Max-SoC: Originalwert merken, bei Aus/Simulation/Entladen wiederherstellen, nur bei Änderung schreiben.
- Überschuss laden: nur echte Einspeisung (Netz ohne Wallbox-Abzug; Ausnahme nur mit Schalter „Wallbox: Solarstrom erst in den Akku“), beim Hochfahren nur senken, unter Mindestleistung 0,
  ohne Ist-Leistung kein Laden (kein Failsafe nötig, Rest regelt normal). Geräte-AC-Ladegrenze 1200 W.
- Frostschutz: geht allem vor, auch dem manuellen Modus; ohne Temperaturwert letzten Zustand halten.
- Hoymiles-Limit: nur nicht-persistent senden (Payload „600W“ an `…/ctrl/limit/0`), nur bei Änderung + alle 5 min; Freigabe = volles Limit (Regler aus, Simulation, Schalter aus, manuell, Failsafe), in der Simulation nichts senden.
- Regler: Geschwindigkeits-PI `du = Kp*(e-e_alt) + min(Ki*dt, 0.8)*e`, Fehler e = Netz − Ziel. Standard Kp 0,3 / Ki 0,08.

## Ungeklärt (am echten Gerät prüfen)
Gerätelatenz und PI-Tuning, Unterschied PV-Priorität vs. AC-zuerst, Verhalten beim Timeout-Ablauf,
Semantik der Netz-Modi.

## Konventionen
Kleine, getestete Schritte; neue Parameter immer mit Schalter/Number, Dashboard-Eintrag, Übersetzung
(`strings.json`, `translations/de.json`, `en.json`) und Test. Version in `manifest.json` hochzählen.
