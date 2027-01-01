# Entitäten

Die Integration legt **71 Entitäten** mit festen IDs an (`<domain>.avocado_<schlüssel>`), alle am Gerät
„Avocado 22 Pro Regler“. Es sind keine eigenen Helfer (input_boolean, input_number …) nötig.

| Plattform | Anzahl |
|---|---|
| switch | 17 |
| number | 25 |
| select | 3 |
| time | 2 |
| sensor | 7 |
| binary_sensor | 8 |

Alle Schalter, Werte, Auswahlen und Zeiten werden gespeichert (`.storage/avocado_control.<entry_id>`) und
überstehen Neustarts. Geänderte Werte wirken ab dem nächsten Zyklus.

---

## Schalter (switch)

| Entität | Name | Std. | Erklärung |
|---|---|---|---|
| `switch.avocado_enabled` | Regler aktiv | aus | Hauptschalter; aus = Fernsteuerung freigeben, Regler zurücksetzen |
| `switch.avocado_dry_run` | Simulation (nicht schreiben) | an | rechnet nur, schreibt nichts; beim Einschalten wird freigegeben |
| `switch.avocado_zero_export_on` | Nulleinspeisung | an | PI-Entladung auf den Ziel-Netzwert |
| `switch.avocado_battery_priority_on` | Akku zuerst (alles in den Akku) | aus | Akku gibt nichts ab, die ganze PV lädt ihn; Haus aus dem Netz, bis der Akku voll ist (Softstop-Ziel bzw. 100 %) |
| `switch.avocado_soc_reserve_on` | SoC-Reserve beachten | an | Entladestopp am Min. SoC (Winter: Winter-Min. SoC) |
| `switch.avocado_pv_reserve_on` | PV-Reserve (Akku schonen) | aus | unter der Zyklus-Schwelle nur PV − Ladereserve abgeben |
| `switch.avocado_max_soc_on` | Lade-Softstop (Max. SoC) | aus | Laden des Reglers endet bei Max. SoC |
| `switch.avocado_max_soc_device_on` | Softstop zusätzlich als Geräte-Ladelimit | aus | Max. SoC auch am Gerät setzen (deckelt PV-Laden); nur zusammen mit dem Softstop |
| `switch.avocado_grid_charge_on` | Netzladen | aus | aus dem Netz bis Ziel-SoC laden |
| `switch.avocado_winter_on` | Winter-Modus | aus | höhere Reserve, gedrosselte Entladung |
| `switch.avocado_winter_grid_charge_on` | Winter: Netzladen im Zeitfenster | an | im Winter-Modus nachts bis Winter-Ziel-SoC laden |
| `switch.avocado_frost_on` | Frostschutz | an | bei zu kalten Zellen Fernsteuerung freigeben, nicht laden |
| `switch.avocado_surplus_on` | Überschuss laden (AC) | aus | Einspeisung per AC-Laden in den Akku holen |
| `switch.avocado_hoymiles_on` | Hoymiles-Limit (Ahoy) | aus | Hoymiles per MQTT-Limit führen: Akku voll → Festwert, sonst voll (gedrosselt, wenn trotz Überschussladen eingespeist wird) |
| `switch.avocado_wallbox_exclude_on` | Wallbox nicht aus dem Akku laden | an | Wallbox-Leistung vom Netzbezug abziehen |
| `switch.avocado_wallbox_battery_first_on` | Wallbox: Solarstrom erst in den Akku | aus | Überschuss erst in den Akku, bei vollem Akku PV ans Auto |
| `switch.avocado_manual_on` | Manueller Modus (überschreibt alles) | aus | fester Modus + feste Leistung |
| `switch.avocado_deadband_on` | Totband verwenden | an | kleine Abweichungen nicht nachregeln |
| `switch.avocado_rate_limit_on` | Änderungsbegrenzung pro Zyklus | an | Sprünge des Sollwerts begrenzen |
| `switch.avocado_idle_release_on` | Fernsteuerung im Leerlauf freigeben | an | bei dauerhaft 0 W Gerät freigeben (nicht bei vollem Akku) |

**Attribute** (zur Diagnose):

| Schalter | Attribute |
|---|---|
| `wallbox_exclude_on` | `wallbox_entitaet`, `wallbox_leistung_w`, `pv_an_wallbox_w` (Akku zuerst), `akku_voll` |
| `surplus_on` | `ist_leistung_entitaet`, `automatisch_erkannt`, `ist_leistung_w` |
| `pv_reserve_on` | `pv_entitaet`, `automatisch_erkannt`, `pv_leistung_w`, `entladezyklus` (voll / nur PV) |
| `max_soc_device_on` | `geraete_entitaet`, `automatisch_erkannt`, `originalwert_gemerkt` |
| `hoymiles_on` | `mqtt_topic`, `limit_w`, `zuletzt_gesendet_w` |

## Werte (number)

### Nulleinspeisung und PI-Regler
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_target_grid_w` | Ziel-Netzwert (negativ = Einspeisung) | −200…200 W | 20 | Sollwert am Netzzähler; + = Puffer Bezug, − = leicht einspeisen |
| `number.avocado_start_import_w` | Start-Schwelle Netzbezug | 0…300 W | 30 | aus dem Leerlauf erst ab diesem Bezug entladen (voller Akku: auch bei Einspeisung) |
| `number.avocado_max_discharge_w` | Max. Entladeleistung | 0…1200 W | 800 | Obergrenze des Entlade-Sollwerts |
| `number.avocado_deadband_w` | Totband | 0…100 W | 15 | ± Bereich ohne Nachregeln |
| `number.avocado_kp` | Regler Kp (P-Anteil) | 0…1,5 | 0,3 | Reaktion auf Änderungen der Abweichung |
| `number.avocado_ki` | Regler Ki (I-Anteil, 1/s) | 0,01…0,5 | 0,08 | Nachführen bleibender Abweichung; Ki·dt max. 0,8 |
| `number.avocado_max_step_w` | Max. Änderung pro Zyklus | 50…1200 W | 400 | Begrenzung pro Zyklus (wenn Schalter an) |
| `number.avocado_idle_cycles` | Leerlauf nach Zyklen | 1…60 | 6 | so viele Zyklen 0 W, dann Freigabe |

### Akku-Grenzen
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_min_soc` | Min. SoC (Entladen) | 5…50 % | 10 | SoC-Reserve |
| `number.avocado_max_soc` | Softstop: Max. SoC (Laden) | 50…100 % | 95 | Ladeziel für Softstop (und Geräte-Limit) |
| `number.avocado_soc_hysteresis` | SoC-Hysterese | 1…10 % | 3 | Abstand zum Wiederfreigeben (Reserve, Softstop, Ziel-SoC, Akku voll) |

### PV-Reserve
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_pv_reserve_soc` | PV-Reserve: voll entladen ab SoC | 15…100 % | 60 | Zyklus-Schwelle: ab hier wieder volle Entladung |
| `number.avocado_pv_reserve_w` | PV-Reserve: Ladereserve | 0…500 W | 50 | so viel PV bleibt im Schonbetrieb für den Akku |

### Netzladen
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_grid_charge_target_soc` | Netzladen: Ziel-SoC | 10…100 % | 80 | bis hierhin laden |
| `number.avocado_grid_charge_power_w` | Netzladen: Ladeleistung | 50…1200 W | 1000 | feste Ladeleistung (auch Winter-Netzladen) |
| `number.avocado_max_charge_w` | Max. Ladeleistung | 50…1200 W | 1200 | Obergrenze für Netz- und Überschussladen (nicht PV-Laden, nicht manuell); Gerät max. 1200 W AC |

### Überschuss laden (AC)
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_surplus_max_w` | Überschuss: max. Ladeleistung | 50…1200 W | 800 | Obergrenze der AC-Aufnahme am Netzanschluss (Gerät max. 1200 W) |
| `number.avocado_surplus_offset_w` | Überschuss: Ziel-Netzwert | −200…50 W | −30 | Netzwert beim Laden; negativ = etwas Einspeisung bleibt |
| `number.avocado_surplus_hysteresis_w` | Überschuss: Hysterese | 10…200 W | 50 | Abstand für Start/Ende |
| `number.avocado_surplus_min_w` | Überschuss: Mindestleistung | 0…300 W | 50 | kleinere Sollwerte → 0 |

### Hoymiles-Limit (Ahoy)
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_hoy_max_w` | Hoymiles: volles Limit | 100…2000 W | 1200 | Limit, solange der Akku laden kann (Freigabe-Wert) |
| `number.avocado_hoy_base_w` | Hoymiles: Festwert bei vollem Akku | 0…600 W | 120 | Limit bei vollem Akku |
| `number.avocado_hoy_throttle_soc` | Hoymiles: drosseln ab SoC | 50…100 % | 83 | ab diesem Akkustand Festwert (100 = aus) |
| `number.avocado_hoy_step_w` | Hoymiles: Schrittweite | 10…200 W | 50 | Schritt beim Anheben/Absenken |
| `number.avocado_hoy_interval_cycles` | Hoymiles: Abstand zwischen Änderungen | 1…10 Zyklen | 3 | Mindestabstand, der Hoymiles ist träge |
| `number.avocado_hoy_retry_cycles` | Hoymiles: Rückweg-Probe nach | 10…300 Zyklen | 60 | so lange gehalten, dann ein Schritt Richtung Festwert |
| `number.avocado_hoy_export_w` | Hoymiles: Einspeise-Toleranz | 0…300 W | 50 | Einspeisung darüber zählt als zu viel |
| `number.avocado_hoy_export_cycles` | Hoymiles: max. Einspeisedauer | 1…30 Zyklen | 6 | so lange darf eingespeist werden, dann Limit senken |

### Wallbox
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_wallbox_battery_w` | Wallbox: erlaubter Akku-Anteil | 0…1200 W | 0 | so viel darf der Akku trotzdem ans Auto geben |

### Winter
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_winter_min_soc` | Winter: Min. SoC | 5…80 % | 30 | SoC-Reserve im Winter |
| `number.avocado_winter_target_soc` | Winter: Ziel-SoC (Netzladen) | 10…100 % | 60 | Ladeziel im Zeitfenster |
| `number.avocado_winter_max_discharge_w` | Winter: Max. Entladeleistung | 0…1200 W | 600 | Drosselung der Entladung |

### Frostschutz
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_frost_below_c` | Frostschutz: Freigabe unter | 0…10 °C | 2 | kälteste Zelle darunter → freigeben |
| `number.avocado_frost_resume_c` | Frostschutz: wieder regeln ab | 0…15 °C | 5 | ab hier regelt der Regler wieder (mindestens die Freigabe-Schwelle) |

### Manuell
| Entität | Name | Bereich | Std. | Erklärung |
|---|---|---|---|---|
| `number.avocado_manual_power_w` | Manuelle Leistung | 0…1200 W | 0 | Leistung im manuellen Modus (Richtung aus dem Modus); die Fernsteuer-Leistung des Solakon nimmt max. 1200 W an |

## Auswahl (select)

| Entität | Name | Erklärung |
|---|---|---|
| `select.avocado_discharge_role` | Solakon-Modus: Nulleinspeisung | Entlade-Modus für die Nulleinspeisung (PV-Priorität, Batterie, AC zuerst) |
| `select.avocado_charge_role` | Solakon-Modus: Netzladen | Lade-Modus für Netz-, Winter- und Überschussladen |
| `select.avocado_manual_role` | Solakon-Modus: manuell | jeder zugeordnete Modus inkl. „Aus“ und Netz-Modi |

Angeboten werden nur Modi, die bei der Einrichtung einer Solakon-Option zugeordnet wurden.

## Zeit (time)

| Entität | Name | Std. | Erklärung |
|---|---|---|---|
| `time.avocado_winter_window_start` | Winter: Netzladen von | 01:00 | Beginn des Zeitfensters |
| `time.avocado_winter_window_end` | Winter: Netzladen bis | 05:00 | Ende (über Mitternacht möglich; gleich = nie) |

## Sensoren (sensor, nur lesen)

| Entität | Name | Einheit | Erklärung |
|---|---|---|---|
| `sensor.avocado_status` | Status | Text | Was der Regler gerade tut und warum (siehe unten) |
| `sensor.avocado_setpoint` | Sollleistung Batterie | W | + = laden, − = entladen, 0 = Leerlauf. Attribute `command`, `simulation` |
| `sensor.avocado_command` | Befehl | idle/charge/discharge | aktuelle Entscheidung |
| `sensor.avocado_error` | Regelabweichung | W | Netz − Wallbox-Anteil (+ PV an Wallbox) − Ziel; nahe 0 = gut geregelt. Beim Überschussladen gegen *Überschuss: Ziel-Netzwert* |
| `sensor.avocado_active_mode` | Aktiver Solakon-Modus | Text | Modus, den der Regler gerade nutzt; Attribut `solakon_option` |
| `sensor.avocado_wallbox_excluded` | Wallbox ausgenommen | W | gerade vom Netzbezug abgezogene Wallbox-Leistung (leer ohne Wallbox-Sensor) |
| `sensor.avocado_hoymiles_limit` | Hoymiles-Limit | W | gewünschtes Limit (leer = Funktion aus). Attribute `mqtt_topic`, `zuletzt_gesendet_w`, `akku_voll`, `simulation` |
| `sensor.avocado_grid_charge_energy` | Netzladen: Energie | kWh | Zähler für Netz-, Winter- und manuellem Netzladen (ohne Überschussladen) |
| `sensor.avocado_surplus_headroom` | Überschuss: freie Ladeleistung | W | so viel AC-Ladeleistung könnte der Akku noch aufnehmen; 0 = voll/aus/Simulation. Attribute `ist_leistung_w`, `laedt` |

## Binärsensoren (binary_sensor, nur lesen)

| Entität | Name | an, wenn … |
|---|---|---|
| `binary_sensor.avocado_remote_active` | Fernsteuerung aktiv | der Regler das Gerät gerade steuert (nicht in Simulation) |
| `binary_sensor.avocado_charging` | Netzladen läuft | Netz- oder Winter-Netzladen läuft (nicht Überschuss) |
| `binary_sensor.avocado_surplus_active` | Überschuss laden läuft | eine Überschuss-Lade-Session läuft |
| `binary_sensor.avocado_soc_reserve_active` | SoC-Reserve greift | Entladung wegen Min. SoC gesperrt |
| `binary_sensor.avocado_pv_reserve_active` | PV-Reserve begrenzt (nur PV) | die Entladung gerade auf PV − Reserve gedeckelt ist |
| `binary_sensor.avocado_max_soc_active` | Softstop erreicht (Laden gesperrt) | Max. SoC erreicht |
| `binary_sensor.avocado_grid_charge_done` | Ziel-SoC beim Netzladen erreicht | Netzladeziel erreicht |
| `binary_sensor.avocado_winter_window_active` | Winter-Zeitfenster aktiv | Winter-Modus an und Uhrzeit im Fenster |
| `binary_sensor.avocado_frost_active` | Frostschutz greift | Regler aktiv und kälteste Zelle zu kalt |

## Status-Texte

Präfix `[Simulation] `, wenn Simulation an und Regler aktiv.

| Text | Bedeutung |
|---|---|
| Regler deaktiviert | Hauptschalter aus |
| Frostschutz: X °C – Fernsteuerung freigegeben | kälteste Zelle zu kalt |
| Messwerte nicht verfügbar – Fernsteuerung freigegeben | Netz- oder SoC-Sensor fehlt (Failsafe) |
| Netzwert veraltet – Fernsteuerung freigegeben | Netzsensor hat sich über 120 s nicht gemeldet (Failsafe) |
| Kein passender Solakon-Modus zugeordnet | für Laden/Entladen keine Option zugeordnet |
| Netzladen bis X % | Netz- oder Winter-Netzladen |
| Überschuss laden gestartet / Überschuss laden (AC) | AC-Laden aus Überschuss |
| Nulleinspeisung gestartet / Nulleinspeisung (PI) | Entladung läuft |
| Leerlauf – kein relevanter Netzbezug | Bezug unter der Start-Schwelle |
| Kein Bedarf – Fernsteuerung freigegeben | Sollwert dauerhaft 0 |
| SoC-Reserve (X %) erreicht | Entladung gesperrt |
| PV-Reserve: keine PV übrig – Akku wird geschont | Schonbetrieb ohne verfügbare PV |
| Nulleinspeisung aus – Leerlauf | Schalter Nulleinspeisung aus |
| Manuell: … | manueller Modus (Modus, Max-SoC erreicht, SoC fehlt, nicht zugeordnet) |

Zusätze am Ende: „– PV-Reserve: max. X W (nur PV)“, „– Akku voll: PV an die Wallbox“,
„(Wallbox-Sensor nicht verfügbar)“, „(Ist-Leistung fehlt – kein Überschussladen)“,
„(PV-Leistung fehlt – keine Entladung)“, „(Hoymiles: kein MQTT-Topic gewählt)“,
„(Frostschutz: Zelltemperatur fehlt)“.

## Einstellungen der Integration (Konfigurieren)

Nicht als Entität, sondern unter Einstellungen → Geräte & Dienste → Avocado 22 Pro Regler → Konfigurieren:

| Feld | Std. | Erklärung |
|---|---|---|
| Regelintervall | 5 s (2…60) | Zykluszeit |
| Fernsteuer-Timeout | 120 s (30…3600) | wird ans Gerät geschrieben, alle Timeout/2 erneuert |
| Geräte-Ladelimit (Max. SoC) | automatisch | Number „Maximaler Ladestand“ am Solakon |
| Wallbox-Leistung | keine | Leistungssensor der Wallbox (W oder kW) |
| Ist-Leistung | automatisch | Solakon „Leistung“ (+ Abgabe, − AC-Laden) |
| PV-Leistung | automatisch | Solakon „PV Leistung“ (DC-Eingang gesamt) |
| Kälteste Zelle | automatisch | Solakon „Batterie min. Temperatur“ |
| Hoymiles-Limit: MQTT-Topic | leer | Topic der Ahoy-DTU, z. B. `HM800/ctrl/limit/0`; Payload z. B. `600W` (nicht persistent). Braucht die MQTT-Integration |

Leer = automatisch am Solakon-Gerät suchen (mehrdeutig → keine). Speichern lädt die Integration neu.
