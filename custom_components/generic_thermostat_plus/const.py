"""Constants for the Generic Thermostat helper.

"""

from homeassistant.components.climate import (
    PRESET_ACTIVITY,
    PRESET_BOOST,
    PRESET_AWAY,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_HOME,
    PRESET_SLEEP,
)
from homeassistant.const import Platform

DOMAIN = "generic_thermostat_plus"
ATTR_AUTO_UPDATE_PRESET_MODES = "auto_update_preset_modes"
ATTR_COLD_TOLERANCE = "cold_tolerance"
ATTR_CONFIGURED_PRESET_TEMPERATURES = "configured_preset_temperatures"
ATTR_CONFIGURED_TOLERANCES = "configured_tolerances"
ATTR_HOT_TOLERANCE = "hot_tolerance"
ATTR_PRESET_TEMPERATURES = "preset_temperatures"
CONF_AUTO_UPDATE_PRESET_MODES = "auto_update_preset_modes"
SERVICE_SET_PRESET_TEMPERATURE = "set_preset_temperature"
SERVICE_RESET_PRESET_TEMPERATURE = "reset_preset_temperature"
SERVICE_SET_TOLERANCE = "set_tolerance"

PLATFORMS = [Platform.CLIMATE]

CONF_AC_MODE = "ac_mode"
CONF_COLD_TOLERANCE = "cold_tolerance"
CONF_HEATER = "heater"
CONF_HOT_TOLERANCE = "hot_tolerance"
CONF_MAX_TEMP = "max_temp"
CONF_MIN_DUR = "min_cycle_duration"
CONF_MAX_DUR = "max_cycle_duration"
CONF_DUR_COOLDOWN = "cycle_cooldown"
CONF_MIN_TEMP = "min_temp"
CONF_PRESETS = {
    p: f"{p}_temp"
    for p in (
        PRESET_AWAY,
        PRESET_COMFORT,
        PRESET_ECO,
        PRESET_HOME,
        PRESET_SLEEP,
        PRESET_ACTIVITY,
        PRESET_BOOST,
        "reduce",
    )
}
CONF_PRECISION = "precision"
CONF_SENSOR = "target_sensor"
CONF_KEEP_ALIVE = "keep_alive"
CONF_TEMP_STEP = "target_temp_step"
DEFAULT_TOLERANCE = 0.3
