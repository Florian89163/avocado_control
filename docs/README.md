# Dokumentation – Avocado 22 Pro Regler

Custom Integration für Home Assistant, die den Avocado 22 Pro (= Solakon ONE / FoxESS MQ-2200) regelt.
Die Solakon-ONE-Integration bleibt Datenquelle und Geräteschnittstelle (Modbus TCP); dieser Regler liest
ihre Sensoren und schreibt nur in ihre Fernsteuer-Entitäten (Modus, Leistung, Timeout, optional Max-SoC).

| Dokument | Inhalt |
|---|---|
| [Funktionen](funktionen.md) | Was jede Funktion tut, wann sie greift, Reihenfolge im Regelzyklus, Beispiele |
| [Entitäten](entitaeten.md) | Alle 71 Entitäten mit ID, Bereich, Standardwert und Erklärung; Status-Texte |
| [Technik](technik.md) | Aufbau des Codes, Regelzyklus, Schreibreihenfolge, Failsafe, Persistenz, Einrichtung, Tests |
| [Hardware & Energiefluss](hardware.md) | Wie Solakon, Hoymiles, Wallbox und Netz zusammenspielen (gemessen) |

Kurzüberblick für Einsteiger: [README im Hauptverzeichnis](../README.md).

## Auf einen Blick

```
              ┌──────────────── Home Assistant ────────────────┐
  Netzzähler ─┤ sensor Netzleistung (+Bezug / −Einspeisung)    │
  Solakon ────┤ SoC, Ist-Leistung, PV-Leistung                 │
  Wallbox ────┤ Wallbox-Leistung (optional)                    │
              │                                                │
              │   avocado_control                              │
              │   ┌─────────────┐   ┌──────────────────────┐   │
              │   │ Coordinator │──▶│ Controller.step()    │   │
              │   │ alle 5 s    │◀──│ (reine Logik)        │   │
              │   └─────┬───────┘   └──────────────────────┘   │
              │         │ schreibt                             │
              │         ▼                                      │
              │   Solakon: Fernsteuer-Modus → Timeout → Leistung│
              └────────────────────────────────────────────────┘
```

Priorität pro Zyklus: **Frostschutz** → **Manuell** → **Netzladen** → **Winter-Netzladen** → **Überschuss laden (AC)** →
**Nulleinspeisung** (ggf. begrenzt durch PV-Reserve, Wallbox-Ausnahme, „Akku zuerst“) → **Leerlauf**.

## Versionen

| Version | Neu |
|---|---|
| 0.5.0 | Nulleinspeisung (PI), Netzladen, Winter-Modus, Max-SoC, manueller Modus, alle 9 Solakon-Modi |
| 0.5.1 | Failsafe im manuellen Modus ohne SoC; Max-SoC-Entität im Options-Flow entfernbar |
| 0.6.0 | Geräte-Ladelimit automatisch erkennen; Dashboard mit vier Tabs |
| 0.6.1 | Max-SoC als Lade-Softstop (Geräte-Limit optional) |
| 0.7.0 | Wallbox nicht aus dem Akku laden |
| 0.8.0 | Überschuss laden (AC) |
| 0.8.1 | PV-Reserve (Akku schonen) |
| 0.8.2 | Ziel-Netzwert auch negativ (leicht einspeisen) |
| 0.8.3 | Wallbox: Solarstrom erst in den Akku („Akku zuerst“) |
| 0.8.4 | Max. Ladeleistung, Netzladen- und manuelle Leistung auf 1200 W begrenzt (Grenze der Fernsteuer-Leistung) |
| 0.9.0 | Hoymiles-Limit über Ahoy-DTU (MQTT): Akku voll → Festwert, Hoymiles hebt an, bevor der Akku angezapft wird |
| 1.0.0 | Akku zuerst: Schalter, mit dem die ganze PV in den Akku geht, bis er voll ist (Haus aus dem Netz) |
| 1.1.0 | Solakon ONE 2.x: nur vom Fernsteuer-Select angebotene Modi nutzen und in den Modus-Auswahlen anzeigen (sonst Ersatzmodus), Regler pausiert, solange „Steuerung durch Home Assistant“ an ist |
| 1.1.1 | Fehlerbehebungen: kein Pendeln an der SoC-Reserve im Schonbetrieb; Hoymiles hebt sein Limit auch bei Netzbezug an; verlorener Fernsteuer-Modus wird neu gesetzt; Failsafe bei eingefrorenem Netzsensor (120 s) |
| 1.2.0 | Frostschutz: unter 2 °C an der kältesten Zelle Fernsteuerung freigeben und nicht laden, ab 5 °C wieder regeln (Standard an) |
| 1.3.0 | Neuer Sensor *Netzladen: Energie* (kWh), zählt nur gezieltes Netzladen |
| 1.3.1 | Überschuss laden gleicht aus, wenn das Gerät mehr oder weniger lädt als befohlen (Regelabweichung nutzt dabei den Überschuss-Zielwert); Hoymiles wird auch bei nicht vollem Akku gedrosselt, wenn trotz Überschussladen eingespeist wird |
| 1.4.0 | Neue Einstellung *Hoymiles: drosseln ab SoC* (Standard 83 %), damit der Avocado Vorrang hat |
| 1.5.0 | Ist die Nulleinspeisung an, bleibt der Regler immer in der Fernsteuerung (0 W statt Freigabe); *Fernsteuerung im Leerlauf freigeben*, *Start-Schwelle* und *Leerlauf nach Zyklen* haben keine Wirkung mehr (#24) |
| 1.4.1 | Fehlerbehebung: bei vollem Akku keine Freigabe mehr, der Regler greift auch bei Einspeisung ein (#24) |
