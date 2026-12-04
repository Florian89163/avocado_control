# Hardware und Energiefluss

Beschreibt die Anlage, für die der Regler entwickelt wurde, und was aus Messdaten über das Zusammenspiel
bekannt ist. Andere Anlagen können abweichen.

## Aufbau

```
 PV-Module (Solakon, auf 2400 W begrenzt)
        │ DC
        ▼
 ┌───────────────────────────┐   Netzanschluss (AC)        ┌──────────────┐
 │ Avocado 22 Pro            │◀───────────────────────────▶│ Hausnetz     │◀──▶ Netzzähler ◀──▶ Netz
 │ (Solakon ONE)             │   + Abgabe / − AC-Laden     │              │
 │  Akku ≈ 6 kWh             │                             │  Verbraucher │
 │                           │   Notstrom-Steckdose        │  Wallbox     │
 │                           │──── Bypass ────────────────▶│              │
 └───────────────────────────┘        ▲                    └──────────────┘
                                      │ AC (max. ≈ 1150 W gemessen)
                               Hoymiles-Wechselrichter + eigene Module
```

## Gemessene Zusammenhänge

- **Notstrom-Steckdose = Bypass**: Im Netzbetrieb ist die Steckdose zum Hausnetz durchgeschaltet. Was der
  Hoymiles dort einspeist, landet im Hausnetz – nicht direkt im Akku.
- **Hoymiles-Strom in den Akku** nur über **AC-Laden am Netzanschluss** (Modus „Wechselrichter laden“):
  die Ist-Leistung des Solakon („Leistung“) wird dann negativ. Genau das macht *Überschuss laden (AC)*.
- **Akku-Ladeleistung = PV (DC) + AC-Aufnahme am Netzanschluss**. An einem sonnigen Tag gemessen:
  PV bis ≈ 2530 W, Hoymiles bis ≈ 1155 W, Akku lud mit bis zu ≈ 3040 W; SoC 20 → 100 % in ≈ 3,5 h.
- **AC-Ladegrenze** des Solakon: 1200 W (`DEVICE_MAX_CHARGE_W`). *Überschuss: max. Ladeleistung* deckelt
  zusätzlich.
- **Abgabe ins Haus**: begrenzt durch *Max. Entladeleistung* (Standard 800 W, Bereich bis 1200 W).
- **Voller Akku**: das Gerät regelt die PV auf den angeforderten Abgabewert ab – die gemessene PV zeigt dann
  nicht, was möglich wäre. Deshalb fordert „Akku zuerst“ schrittweise 50 W mehr an.

## Was das für die Funktionen heißt

| Situation | Ohne Zusatzfunktionen | Mit Funktion |
|---|---|---|
| Hoymiles liefert mehr als das Haus braucht | Einspeisung ins Netz | *Überschuss laden*: Akku nimmt bis 1200 W per AC auf |
| Auto lädt, Akku nicht leer | Akku würde ins Auto entladen | *Wallbox-Ausnahme*: Akku deckt nur das Haus |
| Auto lädt, Sonne, Akku nicht voll | Überschuss fließt ins Auto | *Akku zuerst*: Überschuss in den Akku, Auto aus dem Netz |
| Auto lädt, Akku voll | Solakon regelt PV ab | *Akku zuerst*: Solakon gibt seine PV ans Auto ab |
| Akku an der Reserve, morgens etwas Sonne | Akku pendelt um den Min. SoC | *PV-Reserve*: nur PV weitergeben, bis die Zyklus-Schwelle erreicht ist |

Der Netzsensor muss Bezug **und** Einspeisung zeigen (positiv/negativ), sonst kann *Überschuss laden*
nicht arbeiten.
