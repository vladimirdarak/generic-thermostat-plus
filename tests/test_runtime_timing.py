"""Behavior tests for thermostat run-time protections."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
import unittest

try:
    from homeassistant.components.climate import HVACMode
    from homeassistant.util import dt as dt_util

    from custom_components.generic_thermostat_plus import climate as climate_module
except ModuleNotFoundError as err:
    if err.name and err.name.startswith("homeassistant"):
        climate_module = None
    else:
        raise


@unittest.skipUnless(climate_module, "Home Assistant is needed for runtime tests")
class RuntimeProtectionTests(unittest.IsolatedAsyncioTestCase):
    """Verify timer behavior matches Home Assistant Core Generic Thermostat."""

    class ThermostatHarness:
        """Minimal state for exercising the real control method."""

        def __init__(self, *, active: bool) -> None:
            self._active = True
            self._cur_temp = 23.1 if active else 22.0
            self._target_temp = 22.9
            self._hvac_mode = HVACMode.HEAT
            self.ac_mode = False
            self._cold_tolerance = 0.2
            self._hot_tolerance = 0.0
            self.min_cycle_duration = timedelta(minutes=5)
            self.max_cycle_duration = timedelta(minutes=30)
            self.cycle_cooldown = timedelta(minutes=5)
            self._last_toggled_time = dt_util.utcnow()
            self._temp_lock = asyncio.Lock()
            self._check_callback = None
            self._cycle_callback = None
            self.heater_entity_id = "switch.heater"
            self.hass = object()
            self.active = active
            self.calls: list[str] = []

        @property
        def _is_device_active(self) -> bool:
            return self.active

        def _cancel_cycle_timer(self) -> None:
            self._cycle_callback = None

        def _cancel_timers(self) -> None:
            self._check_callback = None
            self._cycle_callback = None

        def async_write_ha_state(self) -> None:
            pass

        def _async_switch_changed(self, event) -> None:
            climate_module.GenericThermostat._async_switch_changed(self, event)

        async def _async_control_heating(self, _time=None, force: bool = False) -> None:
            await climate_module.GenericThermostat._async_control_heating(
                self, _time, force
            )

        async def _async_timer_control_heating(self, _time=None) -> None:
            await climate_module.GenericThermostat._async_timer_control_heating(
                self, _time
            )

        async def _async_heater_turn_on(self, keepalive: bool = False) -> None:
            self.calls.append("on")
            self.active = True

        async def _async_heater_turn_off(self, keepalive: bool = False) -> None:
            self.calls.append("off")
            self.active = False

    async def test_forced_recheck_matches_core_minimum_run_behavior(self) -> None:
        thermostat = self.ThermostatHarness(active=True)
        await thermostat._async_control_heating(force=True)
        self.assertEqual(thermostat.calls, ["off"])

    async def test_forced_recheck_matches_core_cooldown_behavior(self) -> None:
        thermostat = self.ThermostatHarness(active=False)
        await thermostat._async_control_heating(force=True)
        self.assertEqual(thermostat.calls, ["on"])

    async def test_maximum_run_time_forces_heater_off(self) -> None:
        thermostat = self.ThermostatHarness(active=True)
        thermostat.cycle_cooldown = timedelta()

        await thermostat._async_control_heating(dt_util.utcnow(), force=True)

        self.assertEqual(thermostat.calls, ["off"])
        self.assertFalse(thermostat.active)

    async def test_external_context_change_clears_runtime_timers_like_core(self) -> None:
        thermostat = self.ThermostatHarness(active=True)
        thermostat._last_context_id = "service-context"
        thermostat._check_callback = "pending-check"
        old_state = SimpleNamespace(state="off")
        new_state = SimpleNamespace(
            state="on",
            context=SimpleNamespace(id="device-context"),
            last_changed=dt_util.utcnow(),
        )

        thermostat._async_switch_changed(
            SimpleNamespace(data={"old_state": old_state, "new_state": new_state})
        )

        self.assertIsNone(thermostat._check_callback)
        self.assertIsNone(thermostat._cycle_callback)


if __name__ == "__main__":
    unittest.main()
