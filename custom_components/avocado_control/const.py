"""Konstanten für Avocado 22 Pro Regler."""
from homeassistant.const import Platform

DOMAIN = "avocado_control"
PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.NUMBER,
    Platform.TIME,
]

# Config-Entry-Daten (Entitäten der Solakon-Integration + Messwerte)
CONF_GRID = "grid_power_entity"  # Netzleistung in W, positiv = Bezug
CONF_SOC = "soc_entity"
CONF_MODE_SELECT = "remote_mode_entity"
CONF_POWER_NUMBER = "remote_power_entity"
CONF_TIMEOUT_NUMBER = "remote_timeout_entity"
CONF_WALLBOX = "wallbox_power_entity"  # optional: Wallbox-Leistung in W (wird beim Entladen ausgenommen)
CONF_ACTUAL_POWER = "actual_power_entity"  # optional: Ist-Leistung des Solakon (+ Abgabe, − AC-Laden)
CONF_PV_POWER = "pv_power_entity"  # optional: PV-Leistung des Solakon (für die PV-Reserve)
CONF_MIN_TEMP = "battery_min_temp_entity"  # optional: kälteste Zelle in °C (für den Frostschutz)
CONF_MAX_SOC_NUMBER = "device_max_soc_entity"  # optional: Max-SoC-Limit des Solakon
CONF_HOY_TOPIC = "hoymiles_limit_topic"  # optional: MQTT-Topic des Ahoy-DTU-Limits, z. B. HM800/ctrl/limit/0
CONF_OPT_PREFIX = "option_"  # + Rollenschlüssel, z. B. option_inv_discharge_pv

# Options
CONF_INTERVAL = "interval"
CONF_TIMEOUT = "timeout"
DEFAULT_INTERVAL = 5
DEFAULT_TIMEOUT = 120

MODE_LOST_CYCLES = 3  # so viele Zyklen darf der gelesene Modus abweichen (Anzeige hinkt nach), dann neu setzen
HOY_REFRESH_S = 300  # Limit alle 5 min erneut senden (nicht-persistentes Limit geht beim Neustart des Hoymiles verloren)
GRID_STALE_S = 120  # so lange darf der Netzsensor schweigen, danach gilt sein Wert als fehlend (Failsafe)

STORE_VERSION = 1
