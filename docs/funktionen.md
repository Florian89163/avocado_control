# Funktionen

Jede Funktion hat einen eigenen Schalter (`switch.avocado_*`) und eigene Werte (`number.avocado_*`).
Alle Einstellungen werden gespeichert und überstehen Neustarts. Vorzeichen überall wie am Netzzähler:
**Bezug positiv, Einspeisung negativ**.

## Inhalt
1. [Hauptschalter: Regler aktiv, Simulation](#1-hauptschalter)
2. [Reihenfolge im Regelzyklus](#2-reihenfolge-im-regelzyklus)
3. [Nulleinspeisung (PI-Regler)](#3-nulleinspeisung-pi-regler)
4. [SoC-Reserve](#4-soc-reserve)
5. [PV-Reserve (Akku schonen)](#5-pv-reserve-akku-schonen)
6. [Lade-Softstop (Max. SoC) und Geräte-Ladelimit](#6-lade-softstop-max-soc-und-geräte-ladelimit)
7. [Netzladen](#7-netzladen)
8. [Winter-Modus](#8-winter-modus)
9. [Überschuss laden (AC)](#9-überschuss-laden-ac)
10. [Wallbox-Ausnahme](#10-wallbox-ausnahme)
11. [Wallbox: Solarstrom erst in den Akku („Akku zuerst“)](#11-wallbox-solarstrom-erst-in-den-akku-akku-zuerst)
12. [Manueller Modus](#12-manueller-modus)
13. [Solakon-Modi (Rollen)](#13-solakon-modi-rollen)
14. [Leerlauf und Freigabe](#14-leerlauf-und-freigabe)
15. [Failsafe](#15-failsafe)
16. [Bewusst nicht umgesetzt](#16-bewusst-nicht-umgesetzt)

---

## 1. Hauptschalter

| Schalter | Standard | Wirkung |
|---|---|---|
| **Regler aktiv** | aus | Hauptschalter. Aus → Fernsteuerung wird freigegeben (Modus „Aus“), Regler zurückgesetzt, ein gesetztes Geräte-Ladelimit wiederhergestellt. |
| **Simulation (nicht schreiben)** | an | Regler rechnet und zeigt alles an (Status beginnt mit `[Simulation]`), schreibt aber nichts ins Gerät. Beim Einschalten wird das Gerät freigegeben. |

Nach der Ersteinrichtung ist der Regler **aus** und in **Simulation**. Erst wenn die Werte plausibel aussehen,
Simulation ausschalten.

## 2. Reihenfolge im Regelzyklus

Alle *Intervall* Sekunden (Standard 5 s) entscheidet der Regler genau **eine** Aktion. Die erste Stufe,
die zutrifft, gewinnt:

| # | Stufe | Bedingung | Ergebnis |
|---|---|---|---|
| 0 | Regler aus | `Regler aktiv` aus | Freigabe |
| – | Frostschutz | `Frostschutz` an und kälteste Zelle zu kalt | Freigabe, kein Laden |
| 1 | Manueller Modus | `Manueller Modus` an | gewählter Modus mit fester Leistung |
| – | Failsafe | Netz- oder SoC-Wert fehlt | Freigabe |
| 2 | Netzladen | `Netzladen` an und SoC < Ziel | Laden mit fester Leistung |
| 3 | Winter-Netzladen | `Winter-Modus` + `Winter: Netzladen im Zeitfenster` an, im Zeitfenster, SoC < Winter-Ziel | Laden mit fester Leistung |
| 4 | Überschuss laden (AC) | `Überschuss laden` an, echte Einspeisung | AC-Laden mit Überschussleistung |
| 4a | Akku zuerst | `Akku zuerst` an und Akku nicht voll | 0 W abgeben: die ganze PV lädt den Akku, das Haus bezieht aus dem Netz |
| 5 | Nulleinspeisung | `Nulleinspeisung` an | Entladen per PI-Regler |
| 6 | Leerlauf | sonst | Freigabe (Gerät autonom) |

Vor Stufe 2 werden jeweils aktualisiert: Lade-Softstop, PV-Reserve-Zyklus, Wallbox-Anteil, „Akku voll“.

## 3. Nulleinspeisung (PI-Regler)

Ziel: am Netzzähler steht der **Ziel-Netzwert**. Der Akku liefert so viel, wie das Haus gerade über diesen
Wert hinaus bezieht.

- **Regelabweichung** `e = Netz − Ziel` (positiv = zu viel Bezug → mehr entladen).
- **Geschwindigkeits-PI**: `Δu = Kp·(e − e_alt) + min(Ki·dt, 0,8)·e`. Der Sollwert wird auf
  0 … *Max. Entladeleistung* begrenzt (Anti-Windup), Umschalten ist stoßfrei.
- **Start**: aus dem Leerlauf erst, wenn der Netzbezug über der *Start-Schwelle* liegt; Startwert = Abweichung.
  Bei vollem Akku startet der Regler auch bei Einspeisung und regelt von der aktuellen Abgabe aus herunter.
- **Totband**: Abweichungen bis ± *Totband* werden nicht nachgeregelt (Schalter *Totband verwenden*).
- **Änderungsbegrenzung**: pro Zyklus höchstens *Max. Änderung pro Zyklus* (Schalter).
- **Leerlauf**: steht der Sollwert *Leerlauf nach Zyklen* Mal auf 0, gibt der Regler das Gerät frei.

**Ziel-Netzwert** (−200 … 200 W):
- positiv (z. B. 20 W): kleiner Netzbezug als Puffer – bei Lastsprüngen nach unten wird nicht eingespeist.
- negativ (z. B. −30 W): der Akku speist leicht ins Netz ein – das Haus bezieht praktisch nichts.
  Startet trotzdem erst ab der Start-Schwelle; „Überschuss laden“ wird dadurch nicht ausgelöst, weil dort
  die eigene Abgabe des Solakon herausgerechnet wird.

**Tuning**: Standard Kp 0,3 / Ki 0,08 bei 5 s. Schwingt die Leistung, zuerst Ki senken
(`tests/pi_tuning.py` zeigt, ab wann es bei Gerätelatenz schwingt).

## 4. SoC-Reserve

Schalter *SoC-Reserve beachten* (Standard an). Bei SoC ≤ *Min. SoC* (im Winter: *Winter: Min. SoC*)
stoppt die Entladung; wieder frei ab Min. SoC + *SoC-Hysterese*. Binärsensor *SoC-Reserve greift*.
Im Schonbetrieb der [PV-Reserve](#5-pv-reserve-akku-schonen) liegt die Sperre eine Hysterese tiefer.
Laden (Netz, Überschuss, PV) ist davon nicht betroffen.

## 5. PV-Reserve (Akku schonen)

Schalter *PV-Reserve (Akku schonen)* (Standard aus). Verhindert das Pendeln an der Untergrenze:
nach jedem Erreichen der SoC-Reserve wird der Akku erst wieder **voll** entladen, wenn er über die
**Zyklus-Schwelle** *PV-Reserve: voll entladen ab SoC* (Standard 60 %) geladen wurde.

```
SoC ─┬─ 100 %
     │      voller Entladezyklus (normale Nulleinspeisung)
     ├─ 60 %  ← Zyklus-Schwelle: ab hier wieder „voll“
     │      Schonbetrieb: nur PV − Ladereserve abgeben
     ├─ 28 %  ← SoC-Reserve: hier endet der volle Zyklus
     │      gesperrt, bis Reserve + Hysterese erreicht ist; im Schonbetrieb erst ab Reserve − Hysterese
     └─ 0 %
```

- **Schonbetrieb**: Entladeleistung höchstens `PV − Ladereserve` (Standard 50 W). Der Akku liefert damit
  nichts, die PV deckt das Haus, mindestens die Ladereserve lädt den Akku.
- **SoC-Reserve im Schonbetrieb**: sperrt erst bei *Min. SoC* − *SoC-Hysterese* (frei wie sonst ab
  Min. SoC + Hysterese), weil der angezeigte SoC mit der Last um 1 % springt und der Regler sonst pendelt.
- **Zustand** (`entladezyklus` am Schalter: *voll* / *nur PV*): wird immer mitgeführt (auch bei
  ausgeschaltetem Schalter) und gespeichert. Nach einer Neuinstallation ist er „nur PV“, bis die Schwelle
  einmal erreicht wird.
- **PV-Sensor**: „PV Leistung“ der Solakon-Integration, wird am Gerät automatisch gefunden
  (Options-Flow: überschreiben). Fehlt der Wert, gibt der Schonbetrieb **nichts** ab (sicher).
- Binärsensor *PV-Reserve begrenzt (nur PV)*; Status-Zusatz „– PV-Reserve: max. X W (nur PV)“.
- Vorbild: Zone 2 der Integration „Solakon ONE Nulleinspeisung“.

## 6. Lade-Softstop (Max. SoC) und Geräte-Ladelimit

| Schalter | Standard | Wirkung |
|---|---|---|
| **Lade-Softstop (Max. SoC)** | aus | Jedes Laden, das **der Regler** befiehlt (Netz, Winter, Überschuss, manuell), endet bei *Softstop: Max. SoC*; wieder frei unter Max. SoC − Hysterese. Das autonome PV-Laden des Geräts bleibt unberührt. |
| **Softstop zusätzlich als Geräte-Ladelimit** | aus | Schreibt Max. SoC zusätzlich in „Maximaler Ladestand“ am Solakon → deckelt auch das PV-Laden. Wirkt nur zusammen mit dem Softstop, nur bei aktivem Regler ohne Simulation. Der ursprüngliche Gerätewert wird gemerkt und bei Aus/Simulation/Entladen der Integration wiederhergestellt; geschrieben wird nur bei Änderung. |

Die Geräte-Entität wird am Solakon-Gerät automatisch gefunden (Prozent-Number mit „max“ und
„SoC/Ladestand“ im Namen; mehrdeutig → keine). Binärsensor *Softstop erreicht (Laden gesperrt)*.

## 7. Netzladen

Schalter *Netzladen* (Standard aus). Lädt mit *Netzladen: Ladeleistung* (höchstens *Max. Ladeleistung*, nie über
der AC-Grenze des Geräts von 1200 W)
bis *Netzladen: Ziel-SoC*, dann zurück zur Nulleinspeisung. Neustart erst unter Ziel − Hysterese.
Modus: *Solakon-Modus: Netzladen*. Binärsensoren *Netzladen läuft*, *Ziel-SoC beim Netzladen erreicht*. Sensor *Netzladen: Energie* (kWh, ab Version 1.3.0, nicht rückwirkend).

## 8. Winter-Modus

Schalter *Winter-Modus* (Standard aus):
- SoC-Reserve = *Winter: Min. SoC* (statt Min. SoC) – auch für die PV-Reserve.
- Entladung höchstens min(*Max. Entladeleistung*, *Winter: Max. Entladeleistung*).
- Mit *Winter: Netzladen im Zeitfenster* (Standard an): zwischen *Winter: Netzladen von* und *bis*
  (Standard 01:00–05:00, auch über Mitternacht) bis *Winter: Ziel-SoC* laden – mit der Netzlade-Leistung.

Binärsensor *Winter-Zeitfenster aktiv*.

### Frostschutz

Schalter *Frostschutz* (Standard an), unabhängig vom Winter-Modus. Die Akkuheizung läuft aus dem Akku und
stoppt bei etwa 5 %. Solange die Fernsteuerung aktiv ist, lädt das Gerät diese Reserve nicht aus dem Netz nach,
und Laden unter 0 °C verschleißt die Zellen (Quelle: Anleitung der Solakon-Integration, „Cold Weather“).
- Kälteste Zelle unter *Frostschutz: Freigabe unter* (Standard 2 °C) → Fernsteuerung freigeben, kein Laden.
  Das geht allen Funktionen vor, auch dem manuellen Modus.
- Ab *Frostschutz: wieder regeln ab* (Standard 5 °C) regelt der Regler weiter.
- Solange er greift, gibt es keine Nulleinspeisung; das Gerät folgt seinem eigenen Modus. Ein vom Regler
  gesetztes Hoymiles-Limit wird aufgehoben.
- **Temperatur-Sensor**: „Batterie min. Temperatur“ der Solakon-Integration, wird am Gerät automatisch gefunden.
  Fehlt der Wert, bleibt der letzte Zustand bestehen (Hinweis im Status).
- Keine Hilfe, wenn HA ausfällt oder die Solakon-Integration selbst steuert („Steuerung durch Home Assistant“ an).

Binärsensor *Frostschutz greift*.

## 9. Überschuss laden (AC)

Schalter *Überschuss laden (AC)* (Standard aus). Wird ins Netz eingespeist (z. B. weil ein Hoymiles am
Hausnetz mehr liefert als verbraucht wird), lädt der Solakon diesen Überschuss per AC über seinen
Netzanschluss in den Akku (Modus *Solakon-Modus: Netzladen*, z. B. „Wechselrichter laden“).

- **Start** nur bei echter Einspeisung: `Netz + eigene Abgabe < min(Ziel, 0) − Hysterese`.
  Die Abgabe des Solakon selbst wird herausgerechnet, ein negativer Ziel-Netzwert der Nulleinspeisung löst
  also kein Laden aus.
- **Stellwert ohne PI** (Verfahren der Integration „Solakon ONE Nulleinspeisung“):
  `Soll = Ist-Ladeleistung + Überschuss: Ziel-Netzwert − Netz`, begrenzt auf 0 … min(*Überschuss: max.
  Ladeleistung*, *Max. Ladeleistung*, 1200 W). Solange das Gerät noch hochfährt (~34 W/s), wird nur gesenkt.
  Lädt das Gerät bei ruhigem Betrieb dauerhaft mehr oder weniger als befohlen (bis 150 W), misst der Regler diesen
  Versatz und rechnet ihn aus der Ist-Ladeleistung heraus.
  Unter *Überschuss: Mindestleistung* wird 0 geschrieben.
- **Ende**: Schalter aus, Ist-Leistung fehlt, Ladeziel erreicht (Softstop bzw. 100 %), oder
  Netz ≥ Ziel + Hysterese bei Ladeleistung unter der Mindestleistung → zurück zur Nulleinspeisung.
- **Ist-Leistung**: „Leistung“ der Solakon-Integration (+ Abgabe, − AC-Laden), wird automatisch gefunden.
  Ohne Ist-Leistung kein Überschussladen (Hinweis im Status), alles andere läuft normal.
- Die Wallbox wird hier **nicht** abgezogen (sonst würde Netzstrom fürs Auto in den Akku geladen) –
  Ausnahme: „Akku zuerst“ (Abschnitt 11).
- Sensor *Überschuss: freie Ladeleistung*: wie viel AC-Ladeleistung der Akku zusätzlich aufnehmen könnte
  (0 = voll, aus oder Simulation). Gedacht für andere Regler, z. B. eine Hoymiles-Drosselung: erst drosseln,
  wenn hier 0 steht.

## 10. Wallbox-Ausnahme

Schalter *Wallbox nicht aus dem Akku laden* (Standard an, wirkt nur mit Wallbox-Sensor im Options-Flow).
Vor der Nulleinspeisung wird die Wallbox-Leistung vom Netzbezug abgezogen: der Akku versorgt nur das Haus,
das Auto lädt aus Netz/PV.

- *Wallbox: erlaubter Akku-Anteil*: bis zu so viel W darf der Akku trotzdem ans Auto geben
  (abgezogen wird `max(0, Wallbox − Anteil)`).
- Sensoren in kW werden umgerechnet. Fällt der Wallbox-Sensor aus: weiterregeln ohne Ausnahme,
  Hinweis „(Wallbox-Sensor nicht verfügbar)“.
- Sensor *Wallbox ausgenommen* zeigt den abgezogenen Anteil.

## 11. Wallbox: Solarstrom erst in den Akku („Akku zuerst“)

Schalter *Wallbox: Solarstrom erst in den Akku* (Standard aus). Wirkt nur, wenn die Wallbox gerade lädt
und die Wallbox-Ausnahme an ist.

**Akku nicht voll** – Überschuss laden rechnet die Wallbox ebenfalls heraus: Solarstrom (auch Hoymiles per
AC) geht zuerst in den Akku, das Auto lädt in der Zeit aus dem Netz.

**Akku voll** (Softstop-Ziel bzw. 100 %, mit Hysterese) und PV-Wert vorhanden – der Solakon gibt seine PV
zusätzlich an die Wallbox ab:

```
eigene Abgabe  own    = Ist-Leistung (sonst letzter Sollwert)
Hausbedarf     need   = Netz(ohne Wallbox) + own − Ziel
PV-Abgabe      pv_out = PV + 50 W (Probe), solange PV ≥ own − 15 W, sonst PV; höchstens max. Entladeleistung
Zusatz         extra  = clamp(pv_out − need, 0, Wallbox-Anteil)  → wird dem Netzwert zugeschlagen
```

Warum die 50-W-Probe: bei vollem Akku regelt das Gerät die PV auf den Sollwert ab; die gemessene PV ist
dann zu niedrig. Hält die PV nicht mit (Akku würde liefern), wird 12 Zyklen nicht erneut probiert.
Ergebnis: der Akku bleibt ≈ 0 W, das Auto bekommt die PV. Attribute am Wallbox-Schalter:
`pv_an_wallbox_w`, `akku_voll`; Status-Zusatz „– Akku voll: PV an die Wallbox“.

## 11b. Hoymiles-Limit (Ahoy-DTU)

Schalter *Hoymiles-Limit (Ahoy)* (Standard aus). Das Limit geht per MQTT an die Ahoy-DTU: Topic im
Konfigurieren-Dialog (z. B. `HM800/ctrl/limit/0`), Payload z. B. `600W` – absolut und **nicht persistent**
(schont den Flash des Wechselrichters). Voraussetzung: MQTT-Integration in Home Assistant.

Ziel: Der Avocado hat Vorrang und ist der feine Regler, der Hoymiles bekommt nur ein Limit (Festwert).

- **Ab *drosseln ab SoC*** (Standard 83 %, zurück 2 % darunter, 100 % = aus): Es gilt schon dieselbe Regel wie bei
  vollem Akku (Festwert, aber anheben, **bevor** der Akku angezapft wird). So hat der Avocado Vorrang.
- **Akku nicht voll:** Hoymiles-Limit = *volles Limit* (Standard 1200 W, = AC-Ladegrenze des Solakon). Avocado und Hoymiles laden zusammen.
- **Akku nimmt nicht alles an** (noch nicht voll, Schalter *Überschuss laden* an): Wird während des Überschussladens
  12 Zyklen lang mehr als die *Einspeise-Toleranz* eingespeist, wird das Limit um die Einspeisung gesenkt
  (mindestens *Schrittweite*, nie unter den *Festwert*). Bei Netzbezug und alle *Rückweg-Probe* Zyklen geht es
  schrittweise wieder hoch.
- **Akku voll** (Softstop-Ziel bzw. 100 %, mit Hysterese): Limit sofort auf den **Festwert** (Standard 120 W).
  Den Rest regelt der Avocado per Nulleinspeisung, zuerst aus seiner eigenen PV.
- **Reicht die Avocado-PV nicht** (Abgabe > PV, er würde den Akku anzapfen): Der Hoymiles hebt sein Limit
  in Schritten (*Schrittweite*, Standard 50 W) an, mit Mindestabstand *Abstand zwischen Änderungen*
  (Standard 3 Zyklen, der Hoymiles ist träge).
- **Bleibt Netzbezug übrig**, obwohl die Avocado-PV reicht (Avocado an der *Max. Entladeleistung* bzw. am
  Winter-Limit, oder das Auto lädt und ist vom Akku ausgenommen): Steht der Bezug 12 Zyklen lang mehr als 20 W
  über dem *Ziel-Netzwert*, hebt der Hoymiles sein Limit genauso schrittweise an.
- **Zurück Richtung Festwert:** Speist der Hoymiles länger als *max. Einspeisedauer* (Standard 6 Zyklen) mehr
  als die *Einspeise-Toleranz* (50 W) ein, wird das Limit schrittweise gesenkt. Zusätzlich eine Probe nach
  *Rückweg-Probe* Zyklen (Standard 60): Bei voller, abgeregelter PV ist nicht erkennbar, wie viel möglich wäre.
  Reicht die PV nicht mehr, hebt die Regel oben sofort wieder an (kurzer, kleiner Akku-Bezug).
- **Ohne Ist- oder PV-Wert** bleibt das Limit stehen. Schalter aus: kein Limit.
- **Senden:** nur bei Änderung, dazu alle 5 Minuten erneut (das nicht-persistente Limit geht verloren, wenn
  der Hoymiles neu startet, z. B. nachts). Das zuletzt gesendete Limit wird gespeichert.
- **Freigabe = volles Limit** (einmalig, nur wenn der Regler zuvor begrenzt hat): Regler aus, Simulation,
  Schalter aus, manueller Modus, Failsafe (Messwert fehlt). In der Simulation wird nichts gesendet.
- Fehlt das Topic, passiert nichts; der Status zeigt „(Hoymiles: kein MQTT-Topic gewählt)“.

## 12. Manueller Modus

Schalter *Manueller Modus (überschreibt alles)*. Jeder zugeordnete Solakon-Modus (auch Netz laden/entladen
und „Aus“) mit fester *Manuelle Leistung*. Lade-Modi beachten den Softstop. Ohne SoC wird freigegeben.

## 13. Solakon-Modi (Rollen)

Das Fernsteuer-Register kennt neun Modi (Bit 0 = ein, Bit 1 = Richtung, Bits 3..2 = Bezugspunkt):

| Code | Modus | Nulleinspeisung | Netzladen | Manuell |
|---|---|---|---|---|
| 0 | Aus (Gerät autonom) | – | – | ✓ |
| 1 | Wechselrichter entladen (PV-Priorität) | **Standard** | – | ✓ |
| 3 | Wechselrichter laden (PV-Priorität) | – | **Standard** | ✓ |
| 5 | Batterie entladen | ✓ | – | ✓ |
| 7 | Batterie laden | – | ✓ | ✓ |
| 9 | Netz entladen (Zähler nötig) | – | – | ✓ |
| 11 | Netz laden (Zähler nötig) | – | – | ✓ |
| 13 | Wechselrichter entladen (AC zuerst) | ✓ | – | ✓ |
| 15 | Wechselrichter laden (AC zuerst) | – | ✓ | ✓ |

Beim Einrichten wird jeder Rolle eine Option der Solakon-Select-Entität zugeordnet (deutsche/englische
Namen und Zahlen werden erraten). Teilen sich Lade- und Entlade-Rolle dieselbe Option, wird die Richtung
über das Vorzeichen der Leistung geschrieben (negativ = laden). Die Netz-Modi beziehen sich auf einen
Zähler am Gerät, ihre Semantik ist ungeprüft → nur manuell.

## 14. Leerlauf und Freigabe

*Fernsteuerung im Leerlauf freigeben* (Standard an): Ist der Sollwert *Leerlauf nach Zyklen* Mal 0, schreibt
der Regler Modus „Aus“ – das Gerät arbeitet wieder autonom (lädt z. B. selbst aus PV). Aus: der Regler hält
die Fernsteuerung mit 0 W. Bei vollem Akku wird nie freigegeben, weil das Gerät
sonst seine ganze PV ins Netz abgibt.

## 15. Failsafe

| Situation | Reaktion |
|---|---|
| Netz- oder SoC-Wert fehlt | Fernsteuerung freigeben, Regler zurücksetzen |
| Netzsensor meldet sich länger als 120 s nicht (eingefroren) | wie fehlender Netzwert; weiter, sobald er wieder meldet |
| Regler aus / Simulation an / Integration entladen | Freigeben, Geräte-Ladelimit wiederherstellen |
| Kein passender Solakon-Modus zugeordnet | Freigeben |
| Wallbox-, Ist- oder PV-Wert fehlt | kein Failsafe; die jeweilige Funktion pausiert sicher, Hinweis im Status |
| Gerät verlässt den Fernsteuer-Modus von selbst | nach 3 Zyklen werden Modus, Timeout und Leistung neu gesetzt (Warnung im Log) |
| HA hängt / stürzt ab | Fernsteuer-Timeout des Geräts (Standard 120 s) läuft ab; der Regler erneuert ihn alle Timeout/2. Laut Solakon-Anleitung zählt er bei Wechselrichter-Firmware 2.034 nicht herunter: das Gerät hält dann die letzte Leistung, bis HA wieder läuft oder es neu gestartet wird |

## 16. Bewusst nicht umgesetzt

Aus der Integration „Solakon ONE Nulleinspeisung“ wurden nicht übernommen: Zone 0 (aktive
Überschuss-Einspeisung bei vollem Akku – der Hoymiles speist ohnehin ein), Tarif-Laden/Tarifsperre
(kein dynamischer Tarif) und die Verteilung auf mehrere Geräte.
