"""Adds support for generic thermostat units.

"""

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import partial
import logging
import math
import time
from typing import Any, override

import probatio
import voluptuous as vol

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ATTR_PRESET_MODE,
    PLATFORM_SCHEMA as CLIMATE_PLATFORM_SCHEMA,
    PRESET_NONE,
    ClimateEntityFeature,
    ClimateEntityStateAttribute,
    HVACAction,
    HVACMode,
    RestoreClimate,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_TEMPERATURE,
    CONF_ICON,
    CONF_NAME,
    CONF_UNIQUE_ID,
    EVENT_HOMEASSISTANT_START,
    PRECISION_HALVES,
    PRECISION_TENTHS,
    PRECISION_WHOLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    DOMAIN as HOMEASSISTANT_DOMAIN,
    Context,
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.device import (
    async_device_info_to_link_from_entity,
    async_entity_id_to_device,
)
from homeassistant.helpers.device_registry import AnyDeviceEntry
from homeassistant.helpers.entity import CONTEXT_RECENT_TIME_SECONDS
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    AddEntitiesCallback,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.reload import async_setup_reload_service
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType, VolDictType
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AC_MODE,
    CONF_COLD_TOLERANCE,
    CONF_DUR_COOLDOWN,
    CONF_HEATER,
    CONF_HOT_TOLERANCE,
    CONF_KEEP_ALIVE,
    CONF_MAX_DUR,
    CONF_MAX_TEMP,
    CONF_MIN_DUR,
    CONF_MIN_TEMP,
    CONF_PRECISION,
    CONF_PRESETS,
    CONF_SENSOR,
    CONF_TEMP_STEP,
    DEFAULT_TOLERANCE,
    DOMAIN,
    PLATFORMS,
    ATTR_AUTO_UPDATE_PRESET_MODES,
    ATTR_COLD_TOLERANCE,
    ATTR_HOT_TOLERANCE,
    ATTR_CONFIGURED_TOLERANCES,
    ATTR_CONFIGURED_PRESET_TEMPERATURES,
    ATTR_PRESET_TEMPERATURES,
    CONF_AUTO_UPDATE_PRESET_MODES,
    SERVICE_SET_PRESET_TEMPERATURE,
    SERVICE_RESET_PRESET_TEMPERATURE,
    SERVICE_SET_TOLERANCE,
)
from .preset_state import restore_unchanged_presets

_LOGGER = logging.getLogger(__name__)

DEFAULT_NAME = "Generic Thermostat Plus"

CONF_INITIAL_HVAC_MODE = "initial_hvac_mode"
CONF_TARGET_TEMP = "target_temp"


PRESETS_SCHEMA: VolDictType = {
    probatio.Optional(v): probatio.Coerce(float) for v in CONF_PRESETS.values()
}

PLATFORM_SCHEMA_COMMON = probatio.Schema(
    {
        probatio.Required(CONF_HEATER): cv.entity_id,
        probatio.Required(CONF_SENSOR): cv.entity_id,
        probatio.Optional(CONF_AC_MODE): cv.boolean,
        probatio.Optional(CONF_AUTO_UPDATE_PRESET_MODES): probatio.All(
            cv.ensure_list_csv, [probatio.In(CONF_PRESETS)]
        ),
        probatio.Optional(CONF_MAX_TEMP): probatio.Coerce(float),
        probatio.Optional(CONF_MIN_DUR): cv.positive_time_period,
        probatio.Optional(CONF_MAX_DUR): cv.positive_time_period,
        probatio.Optional(CONF_DUR_COOLDOWN): cv.positive_time_period,
        probatio.Optional(CONF_MIN_TEMP): probatio.Coerce(float),
        probatio.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        probatio.Optional(
            CONF_COLD_TOLERANCE, default=DEFAULT_TOLERANCE
        ): probatio.Coerce(float),
        probatio.Optional(
            CONF_HOT_TOLERANCE, default=DEFAULT_TOLERANCE
        ): probatio.Coerce(float),
        probatio.Optional(CONF_TARGET_TEMP): probatio.Coerce(float),
        probatio.Optional(CONF_KEEP_ALIVE): cv.positive_time_period,
        probatio.Optional(CONF_INITIAL_HVAC_MODE): probatio.In(
            [HVACMode.COOL, HVACMode.HEAT, HVACMode.OFF]
        ),
        probatio.Optional(CONF_ICON): cv.icon,
        probatio.Optional(CONF_PRECISION): probatio.All(
            probatio.Coerce(float),
            probatio.In([PRECISION_TENTHS, PRECISION_HALVES, PRECISION_WHOLE]),
        ),
        probatio.Optional(CONF_TEMP_STEP): probatio.All(
            probatio.Coerce(float),
            probatio.In([PRECISION_TENTHS, PRECISION_HALVES, PRECISION_WHOLE]),
        ),
        probatio.Optional(CONF_UNIQUE_ID): cv.string,
        **PRESETS_SCHEMA,
    }
)


PLATFORM_SCHEMA = CLIMATE_PLATFORM_SCHEMA.extend(PLATFORM_SCHEMA_COMMON.schema)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Initialize config entry."""
    await _async_setup_config(
        hass,
        PLATFORM_SCHEMA_COMMON(dict(config_entry.options)),
        config_entry.entry_id,
        async_add_entities,
        device=async_entity_id_to_device(hass, config_entry.options[CONF_HEATER]),
    )


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the generic thermostat platform."""

    await async_setup_reload_service(hass, DOMAIN, PLATFORMS)
    await _async_setup_config(
        hass, config, config.get(CONF_UNIQUE_ID), async_add_entities
    )


async def _async_setup_config(
    hass: HomeAssistant,
    config: Mapping[str, Any],
    unique_id: str | None,
    async_add_entities: AddEntitiesCallback | AddConfigEntryEntitiesCallback,
    device: AnyDeviceEntry | None = None,
) -> None:
    """Set up the generic thermostat platform."""

    name: str = config[CONF_NAME]
    heater_entity_id: str = config[CONF_HEATER]
    sensor_entity_id: str = config[CONF_SENSOR]
    min_temp: float | None = config.get(CONF_MIN_TEMP)
    max_temp: float | None = config.get(CONF_MAX_TEMP)
    target_temp: float | None = config.get(CONF_TARGET_TEMP)
    ac_mode: bool | None = config.get(CONF_AC_MODE)
    auto_update_preset_modes: list[str] | None = config.get(CONF_AUTO_UPDATE_PRESET_MODES)
    min_cycle_duration: timedelta | None = config.get(CONF_MIN_DUR)
    max_cycle_duration: timedelta | None = config.get(CONF_MAX_DUR)
    cycle_cooldown: timedelta | None = config.get(CONF_DUR_COOLDOWN)
    cold_tolerance: float = config[CONF_COLD_TOLERANCE]
    hot_tolerance: float = config[CONF_HOT_TOLERANCE]
    keep_alive: timedelta | None = config.get(CONF_KEEP_ALIVE)
    initial_hvac_mode: HVACMode | None = config.get(CONF_INITIAL_HVAC_MODE)
    presets: dict[str, float] = {
        key: config[value] for key, value in CONF_PRESETS.items() if value in config
    }
    if auto_update_preset_modes is not None:
        auto_update_preset_modes = [mode for mode in auto_update_preset_modes if mode in presets]
    precision: float | None = config.get(CONF_PRECISION)
    target_temperature_step: float | None = config.get(CONF_TEMP_STEP)
    icon: str | None = config.get(CONF_ICON)
    device_info = async_device_info_to_link_from_entity(hass, heater_entity_id)
    unit = hass.config.units.temperature_unit

    async_add_entities(
        [
            GenericThermostat(
                name=name,
                heater_entity_id=heater_entity_id,
                sensor_entity_id=sensor_entity_id,
                min_temp=min_temp,
                max_temp=max_temp,
                target_temp=target_temp,
                ac_mode=ac_mode,
                auto_update_preset_modes=auto_update_preset_modes,
                min_cycle_duration=min_cycle_duration,
                max_cycle_duration=max_cycle_duration,
                cycle_cooldown=cycle_cooldown,
                cold_tolerance=cold_tolerance,
                hot_tolerance=hot_tolerance,
                keep_alive=keep_alive,
                initial_hvac_mode=initial_hvac_mode,
                presets=presets,
                precision=precision,
                target_temperature_step=target_temperature_step,
                icon=icon,
                unit=unit,
                unique_id=unique_id,
                device=device,
                device_info=device_info,
            )
        ]
    )

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_SET_PRESET_TEMPERATURE,
        vol.Schema({vol.Required(ATTR_PRESET_MODE): cv.string, vol.Required(ATTR_TEMPERATURE): vol.Coerce(float)}),
        "async_handle_set_preset_temperature_service",
        [ClimateEntityFeature.PRESET_MODE, ClimateEntityFeature.TARGET_TEMPERATURE],
    )
    platform.async_register_entity_service(
        SERVICE_RESET_PRESET_TEMPERATURE,
        vol.Schema({vol.Optional(ATTR_PRESET_MODE): cv.string}),
        "async_handle_reset_preset_temperature_service",
        [ClimateEntityFeature.PRESET_MODE, ClimateEntityFeature.TARGET_TEMPERATURE],
    )
    platform.async_register_entity_service(
        SERVICE_SET_TOLERANCE,
        vol.Schema({vol.Optional(ATTR_COLD_TOLERANCE): vol.Coerce(float), vol.Optional(ATTR_HOT_TOLERANCE): vol.Coerce(float)}),
        "async_handle_set_tolerance_service",
        [ClimateEntityFeature.TARGET_TEMPERATURE],
    )


class GenericThermostat(RestoreClimate):
    """Representation of a Generic Thermostat Plus device."""

    _attr_should_poll = False

    def __init__(
        self,
        *,
        name: str,
        heater_entity_id: str,
        sensor_entity_id: str,
        min_temp: float | None,
        max_temp: float | None,
        target_temp: float | None,
        ac_mode: bool | None,
        auto_update_preset_modes: list[str] | None,
        min_cycle_duration: timedelta | None,
        max_cycle_duration: timedelta | None,
        cycle_cooldown: timedelta | None,
        cold_tolerance: float,
        hot_tolerance: float,
        keep_alive: timedelta | None,
        initial_hvac_mode: HVACMode | None,
        presets: dict[str, float],
        precision: float | None,
        target_temperature_step: float | None,
        icon: str | None,
        unit: UnitOfTemperature,
        unique_id: str | None,
        device: AnyDeviceEntry | None = None,
        device_info: Any | None = None,
    ) -> None:
        """Initialize the thermostat."""
        self._attr_name = name
        self.heater_entity_id = heater_entity_id
        self.sensor_entity_id = sensor_entity_id
        self.device_entry = device
        self._attr_device_info = device_info
        self._attr_icon = icon
        self.ac_mode = ac_mode
        self._attr_auto_update_preset_modes = (
            list(presets) if auto_update_preset_modes is None else auto_update_preset_modes
        )
        self._attr_cold_tolerance = cold_tolerance
        self._attr_hot_tolerance = hot_tolerance
        default_target_temp = target_temp or next(iter(presets.values()), None)
        self._attr_configured_tolerances = {
            ATTR_COLD_TOLERANCE: cold_tolerance,
            ATTR_HOT_TOLERANCE: hot_tolerance,
        }
        self._attr_configured_preset_temperatures = {
            PRESET_NONE: default_target_temp,
            **presets,
        }
        self._attr_preset_temperatures = [default_target_temp, *presets.values()]
        self.min_cycle_duration = min_cycle_duration or timedelta()
        self.max_cycle_duration = max_cycle_duration
        self.cycle_cooldown = cycle_cooldown or timedelta()
        self._cold_tolerance = cold_tolerance
        # Subtract the cooldown so it doesn't impact startup
        self._last_toggled_time = dt_util.utcnow() - self.cycle_cooldown
        self._cycle_callback: CALLBACK_TYPE | None = None
        self._check_callback: CALLBACK_TYPE | None = None
        # Context ID used to detect our own toggles
        self._last_context_id: str | None = None
        self._hot_tolerance = hot_tolerance
        self._keep_alive = keep_alive
        self._hvac_mode = initial_hvac_mode
        self._saved_target_temp = target_temp or next(iter(presets.values()), None)
        self._temp_precision = precision
        self._temp_target_temperature_step = target_temperature_step
        if self.ac_mode:
            self._attr_hvac_modes = [HVACMode.COOL, HVACMode.OFF]
        else:
            self._attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
        self._active = False
        self._cur_temp: float | None = None
        self._temp_lock = asyncio.Lock()
        self._min_temp = min_temp
        self._max_temp = max_temp
        self._attr_preset_mode = PRESET_NONE
        self._target_temp = target_temp
        self._attr_native_temperature_unit = unit
        self._attr_unique_id = unique_id
        self._attr_supported_features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_OFF
            | ClimateEntityFeature.TURN_ON
        )
        if len(presets):
            self._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
            self._attr_preset_modes = [PRESET_NONE, *presets.keys()]
        else:
            self._attr_preset_modes = [PRESET_NONE]
        self._presets = presets

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose live tolerance and editable preset values."""
        return {
            ATTR_COLD_TOLERANCE: self._attr_cold_tolerance,
            ATTR_HOT_TOLERANCE: self._attr_hot_tolerance,
            ATTR_CONFIGURED_TOLERANCES: self._attr_configured_tolerances,
            ATTR_CONFIGURED_PRESET_TEMPERATURES: self._attr_configured_preset_temperatures,
            ATTR_AUTO_UPDATE_PRESET_MODES: self._attr_auto_update_preset_modes,
            ATTR_PRESET_TEMPERATURES: self._attr_preset_temperatures,
        }

    @override
    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added."""
        await super().async_added_to_hass()

        # Add listener
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self.sensor_entity_id], self._async_sensor_changed
            )
        )
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, [self.heater_entity_id], self._async_switch_changed
            )
        )
        self.async_on_remove(self._cancel_timers)

        if self._keep_alive:
            self.async_on_remove(
                async_track_time_interval(
                    self.hass, self._async_control_heating, self._keep_alive
                )
            )

        @callback
        def _async_startup(_: Event | None = None) -> None:
            """Init on startup."""
            sensor_state = self.hass.states.get(self.sensor_entity_id)
            if sensor_state and sensor_state.state not in (
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            ):
                self._async_update_temp(sensor_state)
                self.async_write_ha_state()
            switch_state = self.hass.states.get(self.heater_entity_id)
            if switch_state and switch_state.state not in (
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            ):
                self.hass.async_create_task(
                    self._check_switch_initial_state(), eager_start=True
                )

        if self.hass.state is CoreState.running:
            _async_startup()
        else:
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_START, _async_startup)

        # Check If we have an old state
        if (old_state := await self.async_get_last_state()) is not None:
            old_configured_tolerances = old_state.attributes.get(
                ATTR_CONFIGURED_TOLERANCES
            )
            if old_configured_tolerances == self._attr_configured_tolerances:
                if old_state.attributes.get(ATTR_COLD_TOLERANCE) is not None:
                    self._attr_cold_tolerance = self._cold_tolerance = float(
                        old_state.attributes[ATTR_COLD_TOLERANCE]
                    )
                if old_state.attributes.get(ATTR_HOT_TOLERANCE) is not None:
                    self._attr_hot_tolerance = self._hot_tolerance = float(
                        old_state.attributes[ATTR_HOT_TOLERANCE]
                    )
            old_presets = old_state.attributes.get(ATTR_PRESET_TEMPERATURES)
            old_modes = old_state.attributes.get("preset_modes")
            old_configured_presets = old_state.attributes.get(
                ATTR_CONFIGURED_PRESET_TEMPERATURES
            )
            self._attr_preset_temperatures = restore_unchanged_presets(
                self._attr_preset_modes,
                self._attr_preset_temperatures,
                old_modes,
                old_presets,
                old_configured_presets,
                self._attr_configured_preset_temperatures,
            )
            # If we have no initial temperature, restore
            if self._target_temp is None:
                # If we have a previously saved temperature
                if (
                    climate_data := await self.async_get_last_climate_data(
                        validate_range=True
                    )
                ) is not None and (
                    temperature := climate_data.native_target_temperature
                ) is not None:
                    self._target_temp = temperature
                else:
                    if self.ac_mode:
                        self._target_temp = self.max_temp
                    else:
                        self._target_temp = self.min_temp
                    _LOGGER.warning(
                        "Undefined target temperature, falling back to %s",
                        self._target_temp,
                    )
            if (
                self.preset_modes
                and old_state.attributes.get(ClimateEntityStateAttribute.PRESET_MODE)
                in self.preset_modes
            ):
                self._attr_preset_mode = old_state.attributes.get(
                    ClimateEntityStateAttribute.PRESET_MODE
                )
            if not self._hvac_mode and old_state.state:
                self._hvac_mode = HVACMode(old_state.state)

            if self._attr_preset_mode != PRESET_NONE and self._attr_preset_mode in self._attr_preset_modes:
                self._target_temp = self._attr_preset_temperatures[self._attr_preset_modes.index(self._attr_preset_mode)]
            elif self._target_temp is not None:
                self._set_preset_temperature(PRESET_NONE, self._target_temp)

        else:
            # No previous state, try and restore defaults
            if self._target_temp is None:
                if self.ac_mode:
                    self._target_temp = self.max_temp
                else:
                    self._target_temp = self.min_temp
            _LOGGER.warning(
                "No previously saved temperature, setting to %s", self._target_temp
            )

        # Set default state to off
        if not self._hvac_mode:
            self._hvac_mode = HVACMode.OFF

    @property
    @override
    def precision(self) -> float:
        """Return the precision of the system."""
        if self._temp_precision is not None:
            return self._temp_precision
        return super().precision

    @property
    @override
    def target_temperature_step(self) -> float:
        """Return the supported step of target temperature."""
        if self._temp_target_temperature_step is not None:
            return self._temp_target_temperature_step
        # if a target_temperature_step is not defined, fallback to equal the precision
        return self.precision

    @property
    @override
    def native_current_temperature(self) -> float | None:
        """Return the sensor temperature."""
        return self._cur_temp

    @property
    @override
    def hvac_mode(self) -> HVACMode | None:
        """Return current operation."""
        return self._hvac_mode

    @property
    @override
    def hvac_action(self) -> HVACAction:
        """Return the current running hvac operation if supported.

        Need to be one of CURRENT_HVAC_*.
        """
        if self._hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if not self._is_device_active:
            return HVACAction.IDLE
        if self.ac_mode:
            return HVACAction.COOLING
        return HVACAction.HEATING

    @property
    @override
    def native_target_temperature(self) -> float | None:
        """Return the temperature we try to reach."""
        return self._target_temp

    @override
    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set hvac mode."""
        if hvac_mode == HVACMode.HEAT:
            self._hvac_mode = HVACMode.HEAT
            await self._async_control_heating(force=True)
        elif hvac_mode == HVACMode.COOL:
            self._hvac_mode = HVACMode.COOL
            await self._async_control_heating(force=True)
        elif hvac_mode == HVACMode.OFF:
            self._hvac_mode = HVACMode.OFF
            if self._is_device_active:
                await self._async_heater_turn_off()
        else:
            _LOGGER.error("Unrecognized hvac mode: %s", hvac_mode)
            return
        # Ensure we update the current operation after changing the mode
        self.async_write_ha_state()

    @override
    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        self._target_temp = temperature
        preset_mode_to_update = self._attr_preset_mode
        if (
            self._attr_preset_mode == PRESET_NONE
            or self._attr_preset_mode not in self._attr_auto_update_preset_modes
        ):
            preset_mode_to_update = PRESET_NONE
            self._set_preset_mode_based_on_target_temperature()
        self._set_preset_temperature(preset_mode_to_update, temperature)
        if (hvac_mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(hvac_mode)
            return
        await self._async_control_heating(force=True)
        self.async_write_ha_state()

    @property
    @override
    def min_temp(self) -> float:
        """Return the minimum temperature."""
        if self._min_temp is not None:
            return self._min_temp

        # get default temp from super class
        return super().min_temp

    @property
    @override
    def max_temp(self) -> float:
        """Return the maximum temperature."""
        if self._max_temp is not None:
            return self._max_temp

        # Get default temp from super class
        return super().max_temp

    async def _async_sensor_changed(self, event: Event[EventStateChangedData]) -> None:
        """Handle temperature changes."""
        new_state = event.data["new_state"]
        if new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return

        self.async_set_context(event.context)
        self._async_update_temp(new_state)
        await self._async_control_heating()
        self.async_write_ha_state()

    async def _check_switch_initial_state(self) -> None:
        """Restore thermostat control after startup."""
        if self._hvac_mode == HVACMode.OFF:
            if self._is_device_active:
                _LOGGER.warning(
                    (
                        "The climate mode is OFF, but the switch device is ON. Turning off"
                        " device %s"
                    ),
                    self.heater_entity_id,
                )
                await self._async_heater_turn_off()
        else:
            await self._async_control_heating(force=True)
            self.async_write_ha_state()

    @callback
    def _async_switch_changed(self, event: Event[EventStateChangedData]) -> None:
        """Handle heater switch state changes."""
        new_state = event.data["new_state"]
        old_state = event.data["old_state"]
        if new_state is None:
            return
        if old_state is None:
            self.hass.async_create_task(
                self._check_switch_initial_state(), eager_start=True
            )

        # Update timestamp on toggle
        self._last_toggled_time = new_state.last_changed

        # If the user toggles the switch, assume they want control and clear the timers.
        # Note: If a manual interaction occurs within the 2s context window of a switch
        # toggle initiated by us, we may not detect manual control. Users are advised to
        # use the climate entity for reliable control, not the switch entity.
        if new_state.context.id != self._last_context_id:
            _LOGGER.debug("External switch change detected, clearing timers")
            self._last_context_id = None
            self._cancel_timers()
        self.async_write_ha_state()

        if old_state is None:
            # Control was skipped while the heater had no state, resume it now.
            # Done last so the timers it schedules are not cleared above.
            self.hass.async_create_task(self._async_control_heating(), eager_start=True)

    @callback
    def _async_update_temp(self, state: State) -> None:
        """Update thermostat with latest state from sensor."""
        try:
            cur_temp = float(state.state)
            if not math.isfinite(cur_temp):
                raise ValueError(f"Sensor has illegal state {state.state}")  # noqa: TRY301
            self._cur_temp = cur_temp
        except ValueError as ex:
            _LOGGER.error("Unable to update from sensor: %s", ex)

    async def _async_control_heating(
        self, _time: datetime | None = None, force: bool = False
    ) -> None:
        """Check if we need to turn heating on or off."""
        called_by_timer = _time is not None

        async with self._temp_lock:
            if not self._active and None not in (
                self._cur_temp,
                self._target_temp,
            ):
                self._active = True
                _LOGGER.debug(
                    (
                        "Obtained current and target temperature. "
                        "Generic thermostat active. %s, %s"
                    ),
                    self._cur_temp,
                    self._target_temp,
                )

            if not self._active or self._hvac_mode == HVACMode.OFF:
                return

            if force and called_by_timer and self.max_cycle_duration:
                # We were invoked due to `max_cycle_duration`, so turn off
                _LOGGER.debug(
                    "Turning off heater %s due to max cycle time of %s",
                    self.heater_entity_id,
                    self.max_cycle_duration,
                )
                self._cancel_cycle_timer()
                await self._async_heater_turn_off()
                return

            assert self._cur_temp is not None and self._target_temp is not None
            too_cold = self._target_temp > self._cur_temp + self._cold_tolerance
            too_hot = self._target_temp < self._cur_temp - self._hot_tolerance
            now = dt_util.utcnow()

            if self._is_device_active:
                if (self.ac_mode and too_cold) or (not self.ac_mode and too_hot):
                    # Make sure it's past the `min_cycle_duration` before turning off
                    if (
                        self._last_toggled_time + self.min_cycle_duration <= now
                        or force
                    ):
                        _LOGGER.debug("Turning off heater %s", self.heater_entity_id)
                        await self._async_heater_turn_off()
                    elif self._check_callback is None:
                        _LOGGER.debug(
                            "Minimum cycle time not reached, check again at %s",
                            self._last_toggled_time + self.min_cycle_duration,
                        )
                        self._check_callback = async_call_later(
                            self.hass,
                            self._last_toggled_time + self.min_cycle_duration - now,
                            self._async_timer_control_heating,
                        )
                elif called_by_timer:
                    # This is a keep-alive call, so ensure it's on
                    _LOGGER.debug(
                        "Keep-alive - Turning on heater %s",
                        self.heater_entity_id,
                    )
                    await self._async_heater_turn_on(keepalive=True)
            elif (self.ac_mode and too_hot) or (not self.ac_mode and too_cold):
                # Make sure it's past the `cycle_cooldown` before turning on
                if self._last_toggled_time + self.cycle_cooldown <= now or force:
                    _LOGGER.debug("Turning on heater %s", self.heater_entity_id)
                    await self._async_heater_turn_on()
                elif self._check_callback is None:
                    _LOGGER.debug(
                        "Cooldown time not reached, check again at %s",
                        self._last_toggled_time + self.cycle_cooldown,
                    )
                    self._check_callback = async_call_later(
                        self.hass,
                        self._last_toggled_time + self.cycle_cooldown - now,
                        self._async_timer_control_heating,
                    )
            elif called_by_timer:
                # This is a keep-alive call, so ensure it's off
                _LOGGER.debug(
                    "Keep-alive - Turning off heater %s", self.heater_entity_id
                )
                await self._async_heater_turn_off(keepalive=True)

    @property
    def _is_device_active(self) -> bool | None:
        """If the toggleable device is currently active."""
        if not self.hass.states.get(self.heater_entity_id):
            return None

        return self.hass.states.is_state(self.heater_entity_id, STATE_ON)

    def _get_current_context(self) -> Context | None:
        """Return the current context if it is still recent, or None."""
        if (
            self._context_set is not None
            and time.time() - self._context_set > CONTEXT_RECENT_TIME_SECONDS
        ):
            self._context = None
            self._context_set = None
        return self._context

    async def _async_heater_turn_on(self, keepalive: bool = False) -> None:
        """Turn heater toggleable device on."""
        data: dict[str, Any] = {ATTR_ENTITY_ID: self.heater_entity_id}
        # Create a child context for the switch service call so we can
        # identify the resulting state change event as originating from us.
        # Don't set it as our own context — the climate entity's state changes
        # should remain attributed to the parent context (e.g., set_hvac_mode).
        current_context = self._get_current_context()
        new_context = Context(parent_id=current_context.id if current_context else None)
        self._last_context_id = new_context.id
        await self.hass.services.async_call(
            HOMEASSISTANT_DOMAIN,
            SERVICE_TURN_ON,
            data,
            context=new_context,
        )
        if not keepalive:
            # Update timestamp on turn on
            self._last_toggled_time = dt_util.utcnow()
            self._cancel_check_timer()
            if self.max_cycle_duration:
                _LOGGER.debug(
                    "Scheduling maximum run-time shut-off for %s",
                    self._last_toggled_time + self.max_cycle_duration,
                )
                self._cancel_cycle_timer()
                self._cycle_callback = async_call_later(
                    self.hass,
                    self.max_cycle_duration,
                    partial(self._async_control_heating, force=True),
                )

    async def _async_heater_turn_off(self, keepalive: bool = False) -> None:
        """Turn heater toggleable device off."""
        data: dict[str, Any] = {ATTR_ENTITY_ID: self.heater_entity_id}
        # Create a child context for the switch service call so we can
        # identify the resulting state change event as originating from us.
        # Don't set it as our own context — the climate entity's state changes
        # should remain attributed to the parent context (e.g., set_hvac_mode).
        current_context = self._get_current_context()
        new_context = Context(parent_id=current_context.id if current_context else None)
        self._last_context_id = new_context.id
        await self.hass.services.async_call(
            HOMEASSISTANT_DOMAIN,
            SERVICE_TURN_OFF,
            data,
            context=new_context,
        )
        if not keepalive:
            # Update timestamp on turn off
            self._last_toggled_time = dt_util.utcnow()
            self._cancel_timers()

    @override
    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set new preset mode."""
        if preset_mode not in (self.preset_modes or []):
            raise ValueError(
                f"Got unsupported preset_mode {preset_mode}. Must be one of"
                f" {self.preset_modes}"
            )
        if preset_mode == self._attr_preset_mode:
            # I don't think we need to call async_write_ha_state
            # if we didn't change the state
            return
        if preset_mode == PRESET_NONE:
            self._attr_preset_mode = PRESET_NONE
            self._target_temp = self._attr_preset_temperatures[0]
            self._set_preset_mode_based_on_target_temperature()
            await self._async_control_heating(force=True)
        else:
            self._attr_preset_mode = preset_mode
            self._target_temp = self._attr_preset_temperatures[self._attr_preset_modes.index(preset_mode)]
            if preset_mode not in self._attr_auto_update_preset_modes:
                self._set_preset_temperature(PRESET_NONE, self._target_temp)
            await self._async_control_heating(force=True)

        self.async_write_ha_state()

    def _set_preset_temperature(self, preset_mode: str, temperature: float) -> None:
        """Update one persisted preset temperature."""
        if preset_mode in self._attr_preset_modes:
            values = self._attr_preset_temperatures.copy()
            values[self._attr_preset_modes.index(preset_mode)] = temperature
            self._attr_preset_temperatures = values

    def _set_preset_mode_based_on_target_temperature(self) -> None:
        """Select a non-auto-updating preset matching the target temperature."""
        presets = {
            temperature: mode
            for mode, temperature in zip(
                self._attr_preset_modes, self._attr_preset_temperatures
            )
            if mode != PRESET_NONE and mode not in self._attr_auto_update_preset_modes
        }
        self._attr_preset_mode = presets.get(self._target_temp, PRESET_NONE)

    async def async_handle_set_preset_temperature_service(self, preset_mode: str, temperature: float) -> None:
        """Set a preset temperature through the integration service."""
        if preset_mode not in self._presets and preset_mode != PRESET_NONE:
            raise vol.Invalid(f"Unknown preset mode: {preset_mode}")
        if not self.min_temp <= temperature <= self.max_temp:
            raise vol.Invalid(f"Temperature must be between {self.min_temp} and {self.max_temp}")
        await self.async_set_preset_temperature(preset_mode, temperature)

    async def async_set_preset_temperature(
        self, preset_mode: str, temperature: float
    ) -> None:
        """Set a preset temperature using the fork's preset update rules."""
        if (
            self._attr_preset_mode != PRESET_NONE
            and self._attr_preset_mode in self._attr_auto_update_preset_modes
        ):
            if preset_mode == self._attr_preset_mode:
                await self.async_set_temperature(temperature=temperature)
            else:
                self._set_preset_temperature(preset_mode, temperature)
                self.async_write_ha_state()
        elif preset_mode == PRESET_NONE:
            await self.async_set_temperature(temperature=temperature)
        elif preset_mode == self._attr_preset_mode:
            self._set_preset_temperature(preset_mode, temperature)
            await self.async_set_temperature(temperature=temperature)
        else:
            self._set_preset_temperature(preset_mode, temperature)
            self._set_preset_mode_based_on_target_temperature()
            self.async_write_ha_state()

    async def async_handle_reset_preset_temperature_service(self, preset_mode: str | None = None) -> None:
        """Reset one or all presets to their configured values."""
        if preset_mode is not None and preset_mode not in self._presets:
            raise vol.Invalid(f"Unknown preset mode: {preset_mode}")
        if preset_mode is None:
            self._attr_preset_temperatures = [self._attr_preset_temperatures[0], *self._presets.values()]
            if self._attr_preset_mode != PRESET_NONE:
                await self.async_set_temperature(temperature=self._presets[self._attr_preset_mode])
            else:
                self._set_preset_mode_based_on_target_temperature()
                self.async_write_ha_state()
        else:
            await self.async_handle_set_preset_temperature_service(preset_mode, self._presets[preset_mode])

    async def async_handle_set_tolerance_service(self, cold_tolerance: float | None = None, hot_tolerance: float | None = None) -> None:
        """Update tolerance values and immediately reevaluate the actuator."""
        if cold_tolerance is not None:
            self._attr_cold_tolerance = cold_tolerance
            self._cold_tolerance = cold_tolerance
        if hot_tolerance is not None:
            self._attr_hot_tolerance = hot_tolerance
            self._hot_tolerance = hot_tolerance
        if cold_tolerance is not None or hot_tolerance is not None:
            await self._async_control_heating(force=True)
            self.async_write_ha_state()

    async def _async_timer_control_heating(self, _: datetime | None = None) -> None:
        """Reset check timer and control heating."""
        self._check_callback = None
        await self._async_control_heating()

    @callback
    def _cancel_check_timer(self) -> None:
        """Reset check timer."""
        if self._check_callback:
            _LOGGER.debug("Cancelling scheduled state check")
            self._check_callback()
            self._check_callback = None

    @callback
    def _cancel_cycle_timer(self) -> None:
        """Reset cycle timer."""
        if self._cycle_callback:
            _LOGGER.debug("Cancelling scheduled shut-off")
            self._cycle_callback()
            self._cycle_callback = None

    @callback
    def _cancel_timers(self) -> None:
        """Reset timers."""
        self._cancel_check_timer()
        self._cancel_cycle_timer()
