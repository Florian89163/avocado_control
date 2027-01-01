# Avocado 22 Pro Regler (Home Assistant)

Custom Integration, die den Avocado 22 Pro (= Solakon ONE / FoxESS MQ-2200) über die
**Solakon-ONE-Integration** regelt. Die Solakon-Integration bleibt Datenquelle und Schnittstelle
zum Gerät; dieser Regler schreibt nur in deren Fernsteuer-Entitäten.

**Ausführliche Dokumentation:** [docs/](docs/README.md) – [Funktionen](docs/funktionen.md),
[alle Entitäten](docs/entitaeten.md), [Technik](docs/technik.md), [Hardware & Energiefluss](docs/hardware.md).

## Funktionen
Jede Funktion hat einen eigenen Schalter (alle Entitäten legt die Integration selbst an, es sind keine
manuellen Helfer wie input_boolean oder input_number nötig). Priorität pro Zyklus:
Frostschutz → Manuell → Netzladen → Winter-Netzladen im Zeitfenster → Überschuss laden (AC) → Nulleinspeisung (ggf. durch die PV-Reserve begrenzt) → Leerlauf (nur bei ausgeschalteter Nulleinspeisung).

| Schalter | Wirkung |
|---|---|
| Regler aktiv | Hauptschalter; aus = Fernsteuerung wird freigegeben |
| Simulation | berechnet alles, schreibt aber nichts ins Gerät (Standard: an) |
| Nulleinspeisung | PI-Regler (Kp/Ki, stoßfrei, Anti-Windup) auf den „Ziel-Netzwert“: positiv = kleiner Netzbezug als Puffer (Standard 20 W), negativ = der Akku speist etwas ins Netz ein (bis −200 W). Gestartet wird erst ab der Start-Schwelle Netzbezug |
| Netzladen | lädt mit fester Leistung bis zum Ziel-SoC, danach zurück in die Nulleinspeisung |
| Winter-Modus | höhere SoC-Reserve und gedrosselte Entladung |
| Winter: Netzladen im Zeitfenster | im Winter-Modus nachts bis zum Winter-Ziel-SoC laden |
| Frostschutz | (Standard: an) kälteste Zelle unter 2 °C: Fernsteuerung wird freigegeben und nicht geladen, damit das Gerät seine Heizreserve selbst hält; ab 5 °C wird wieder geregelt. Geht allen Funktionen vor. Der Temperatursensor wird am Solakon-Gerät automatisch gefunden |
| Lade-Softstop (Max. SoC) | weicher Stopp der Integration: beendet jedes Laden, das der Regler selbst befiehlt (Netz, Winter, manuell), bei „Max. SoC“, Wiederfreigabe nach Hysterese. Das autonome PV-Laden des Geräts bleibt unberührt |
| Softstop zusätzlich als Geräte-Ladelimit | optional (Standard: aus): setzt den Softstop-Wert zusätzlich als Ladelimit am Solakon („Maximaler Ladestand“) und deckelt so auch das PV-Laden; alter Wert wird beim Ausschalten wiederhergestellt. Die Entität wird am Solakon-Gerät automatisch gefunden (Überschreibung unter Integration → Konfigurieren) |
| Wallbox nicht aus dem Akku laden | zieht die Wallbox-Leistung (optionaler Sensor, z. B. Webasto Next „Wirkleistung Gesamt“) vom Netzbezug ab, bevor die Entladung berechnet wird: der Akku versorgt nur das Haus, das Auto lädt aus Netz/PV. „Wallbox: erlaubter Akku-Anteil“ gibt dem Auto trotzdem bis zu so viel W aus dem Akku. Fällt der Wallbox-Sensor aus, regelt der Regler ohne Ausnahme weiter (Hinweis im Status) |
| Wallbox: Solarstrom erst in den Akku | optional (Standard: aus), wirkt nur, wenn die Wallbox lädt und „Wallbox nicht aus dem Akku laden“ an ist: „Überschuss laden“ rechnet die Wallbox ebenfalls heraus, der Solarüberschuss (auch der Hoymiles per AC) geht zuerst in den Akku, das Auto lädt so lange aus dem Netz. Ist der Akku voll (Lade-Softstop bzw. 100 %, Hysterese), gibt der Solakon seine PV (höchstens die max. Entladeleistung) zusätzlich an die Wallbox ab, mindestens den Hausbedarf; weil das Gerät die PV bei vollem Akku abregelt, fordert er dabei 50 W mehr an, solange die PV mithält. Braucht den PV-Sensor |
| Überschuss laden (AC) | wird eingespeist (z. B. ein Hoymiles an der Solakon-Steckdose), lädt der Solakon im Modus „Wechselrichter laden“ den Überschuss per AC in den Akku: bis „Überschuss: max. Ladeleistung“ (Gerät 1200 W) und bis zum Lade-Softstop (sonst 100 %). Stellwert ohne PI aus der Ist-Leistung des Solakon (Ist + Ziel-Netzwert − Netz); solange das Gerät hochfährt (~34 W/s) wird nur gesenkt; unter der Mindestleistung (50 W) wird 0 geschrieben. Nur echte Einspeisung zählt (Wallbox wird nicht umgeleitet). Die Ist-Leistung („Leistung“ der Solakon-Integration) wird am Gerät automatisch gefunden. Verfahren nach der Integration „Solakon ONE Nulleinspeisung“ (AC-Laden) |
| SoC-Reserve beachten | Entladung stoppt am Min-SoC (gilt auch für die Winter-Reserve) |
| PV-Reserve (Akku schonen) | optional (Standard: aus): ist die SoC-Reserve erreicht, entlädt der Akku erst wieder voll, wenn er über „PV-Reserve: voll entladen ab SoC“ (Standard 60 %) geladen ist. Bis dahin gibt das Gerät in der Nulleinspeisung höchstens PV − „Ladereserve“ (Standard 50 W) ab: der Akku wird nicht entladen, der Rest der PV lädt ihn – kein Pendeln an der Untergrenze. Die PV-Leistung („PV Leistung“ der Solakon-Integration) wird am Gerät automatisch gefunden; ohne PV-Wert gibt der Schonbetrieb nichts ab. Der Entladezyklus übersteht Neustarts. Verfahren nach Zone 2 der Integration „Solakon ONE Nulleinspeisung“ |
| Totband verwenden | kleine Abweichungen werden nicht nachgeregelt |
| Änderungsbegrenzung pro Zyklus | begrenzt Sprünge der Sollleistung |
| Immer Master | solange die Nulleinspeisung an ist, hält der Regler die Fernsteuerung (0 W statt Freigabe) |
| Manueller Modus | überschreibt alle Funktionen: gewählter Solakon-Modus mit fester Leistung; ohne gültigen SoC wird die Fernsteuerung freigegeben |

## Solakon-Modi
Alle neun Fernsteuer-Modi werden unterstützt. Beim Einrichten ordnest du jedem Modus die passende Option
deiner Solakon-Integration zu (Vorschläge für englische/deutsche Namen und Zahlenwerte sind vorausgefüllt):
Aus, Wechselrichter entladen/laden (PV-Priorität), Batterie entladen/laden, Netz entladen/laden,
Wechselrichter entladen/laden (AC zuerst). Danach wählst du je Funktion den Modus:
- **Nulleinspeisung**: `Solakon-Modus: Nulleinspeisung` (Standard: Wechselrichter entladen, PV-Priorität;
  möglich: Batterie entladen, AC zuerst)
- **Netzladen**: `Solakon-Modus: Netzladen` (Standard: Wechselrichter laden, PV-Priorität;
  möglich: Batterie laden, AC zuerst)
- **Manueller Modus**: jeder zugeordnete Modus, auch Netz laden/entladen, mit fester Leistung.
  Die Netz-Modi benötigen einen am Gerät angeschlossenen Zähler; ihr Sollwert bezieht sich auf den Zählerpunkt.
  Deshalb sind sie nur manuell wählbar und nicht im PI-Regler.
Teilen sich Lade- und Entlade-Modus dieselbe Option (ein einziger Leistungs-Modus), steckt die Richtung
automatisch im Vorzeichen (negativ = laden).

Hilfsentitäten (nur lesen): Status, Sollleistung, Regelabweichung, Befehl, Aktiver Solakon-Modus, Wallbox ausgenommen, Überschuss: freie Ladeleistung
(für eine Hoymiles-Drosselung: erst drosseln, wenn 0 W) sowie die Binärsensoren
Fernsteuerung aktiv, Netzladen läuft, Überschuss laden läuft, SoC-Reserve greift, PV-Reserve begrenzt, Softstop erreicht, Ziel-SoC erreicht, Winter-Zeitfenster aktiv, Frostschutz greift. Sensor *Netzladen: Energie* (kWh, nur gezieltes Netzladen).
Failsafe: Sensor ausgefallen, Regler aus oder Integration entladen → Fernsteuerung wird freigegeben;
zusätzlich läuft der Fernsteuer-Timeout des Geräts.

## Installation

### Voraussetzungen
- Home Assistant mit der **Solakon-ONE-Integration**; der Avocado ist darin eingerichtet und liefert Werte.
- Ein **Netzleistungs-Sensor** in W, **positiv = Bezug**, negativ = Einspeisung. Falsches Vorzeichen vorher per
  Template-Sensor drehen.
- Nur für das Hoymiles-Limit: MQTT-Integration und Ahoy-DTU. Nur für die Wallbox-Ausnahme: Leistungssensor der Wallbox.

### Variante A: über den Marketplace (ab Home Assistant 2026.11, empfohlen)
1. **Einstellungen → Marketplace → Über Link hinzufügen** (oben rechts).
2. `https://github.com/Florian89163/avocado_control` eingeben, Typ **Integration**, dann herunterladen.
3. Home Assistant neu starten.

Ältere Versionen: HACS → ⋮ → Benutzerdefinierte Repositories, gleiche Adresse, Kategorie *Integration*.

### Variante B: von Hand
Den Ordner `custom_components/avocado_control` nach `/config/custom_components/avocado_control` kopieren
(z. B. per Samba oder File editor), dann Home Assistant neu starten.

### Update
Im Marketplace das Update installieren (bzw. den Ordner ersetzen) und Home Assistant neu starten.
Einstellungen und Einrichtung bleiben erhalten.

## Einrichtung
**Einstellungen → Geräte & Dienste → Integration hinzufügen → „Avocado 22 Pro Regler“.**

**Schritt 1: Entitäten wählen**

| Feld | Pflicht | Was auswählen |
|---|---|---|
| Netzleistung | ja | Netzsensor in W (+ Bezug / − Einspeisung) |
| Batterie-SoC | ja | Ladestand aus der Solakon-Integration |
| Fernsteuer-Modus | ja | `select` der Solakon-Integration |
| Fernsteuer-Leistung | ja | `number` der Solakon-Integration |
| Fernsteuer-Timeout | nein, empfohlen | `number` der Solakon-Integration |
| Wallbox-Leistung | nein | Leistungssensor der Wallbox |

**Schritt 2: Modi zuordnen.** Vorschläge sind vorausgefüllt. Pflicht sind „Aus“ und ein Entlade-Modus. Kennt das
Gerät nur einen Leistungs-Modus, ordne ihn Laden und Entladen zu; die Richtung steckt dann im Vorzeichen.
Die Zuordnung lässt sich nur durch Löschen und Neuanlegen ändern.

**Optional: Integration → Konfigurieren.** Regelintervall, Timeout, Wallbox, Hoymiles-MQTT-Topic (z. B.
`HM800/ctrl/limit/0`). Geräte-Ladelimit, Ist-Leistung, PV-Leistung und Zelltemperatur leer lassen, sie werden
automatisch gefunden. Der AC-Ladezähler für *Netzladen: Energie* wird ebenfalls automatisch gefunden.

## Inbetriebnahme (wichtig)
Nach der Einrichtung ist der Regler aus und die Simulation an.

1. **Simulation an lassen**, Schalter „Nulleinspeisung“ und „Regler aktiv“ einschalten.
2. Sensor *Sollleistung Batterie* und *Status* beobachten (negativ = Entladen, positiv = Laden).
3. Plausibel? Dann *Simulation* ausschalten.
4. Bei Problemen *Regler aktiv* ausschalten, die Fernsteuerung wird freigegeben.

## Oberfläche
`dashboards/avocado_dashboard.yaml` ist ein Dashboard mit vier Tabs:
- **Übersicht** – Kennzahlen (Akku, Netz, PV, Haus, Wallbox), Hauptschalter, Status und Hinweise, die nur erscheinen,
  wenn sie zutreffen (Regler aus, Simulation, Messwerte fehlen, Batterie kalt, Wallbox zieht aus dem Akku, Reserve,
  Softstop), die wichtigsten Einstellungen (Min./Max. SoC, Entladeleistung, Überschuss laden und dessen
  Ladeleistung), Energiefluss und Soll/Ist.
- **Einstellungen** – je Funktion ein Block: Schalter oben, darunter alle Werte, immer sichtbar und direkt mit +/−
  oder Schieber einstellbar (Nulleinspeisung, Akku-Grenzen mit Reserve und Lade-Softstop, Wallbox, Überschuss laden,
  Netzladen, Winter, Manuell).
- **Verlauf** – Netz, Soll, Akku, Wechselrichter und SoC der letzten 6 h; Tagesverlauf PV/Akku/Wallbox; Zustände.
- **Experte** – Simulation (Testbetrieb), PI-Tuning mit Regelabweichungs-Diagramm, Solakon-Modi, Leerlauf-Freigabe, Solakon-Rohwerte
  (nur Anzeige) und alle Regler-Zustände.

Voraussetzungen (Marketplace bzw. HACS → Dashboard-Karten): *Power Flow Card Plus* und *apexcharts-card*. Vor dem Einfügen die Platzhalter
oben in der Datei (`sensor.NETZLEISTUNG`, `sensor.BATTERIE_SOC`, …) per Suchen & Ersetzen durch die eigenen
Entitäten ersetzen. Einbau: Einstellungen → Dashboards → Dashboard hinzufügen → öffnen → Stift → ⋮ →
Raw-Konfigurationseditor → Inhalt einfügen.
Alle Entitäten haben feste IDs (`number.avocado_kp`, `switch.avocado_winter_on`, …), die Parameter sind aber auch
auf der Geräteseite der Integration einstellbar. Das Regelintervall und der Fernsteuer-Timeout stehen unter
Integration → Konfigurieren.

## PI-Tuning
Startwerte Kp 0,3 / Ki 0,08 (bei 5 s Intervall). Schwingt die Leistung, zuerst Ki senken. Die Simulation
`python3 tests/pi_tuning.py` zeigt das Verhalten gegen eine Strecke mit Totzeit: höhere Werte (z. B. Ki 0,15+)
schwingen, sobald das Gerät ≥ 1 Zyklus Verzögerung hat. Ki*Intervall ist intern auf 0,8 begrenzt.

## Tests
- `tests/sim.py` – Regelungslogik aller Funktionen (ohne Home Assistant)
- `tests/roles_test.py` – Modus-Zuordnung und automatische Entitäts-Erkennung
- `tests/coordinator_test.py` – Coordinator mit HA-Stubs (geschriebene Modi/Werte, Failsafe)
- `tests/pi_tuning.py` – PI-Tuning-Analyse (kein Pass/Fail)

Ausführlich: [docs/technik.md](docs/technik.md#tests).
