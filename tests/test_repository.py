"""Repository structure checks for Generic Thermostat Plus."""

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1]
INTEGRATION = ROOT / "custom_components" / "generic_thermostat_plus"


def _string_values(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _string_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _string_values(item)
    elif isinstance(value, str):
        yield value


class RepositoryStructureTests(unittest.TestCase):
    def test_hacs_layout_and_unique_domain(self):
        manifest = json.loads((INTEGRATION / "manifest.json").read_text())
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(manifest["domain"], "generic_thermostat_plus")
        self.assertTrue(manifest["config_flow"])
        self.assertTrue(hacs["name"])
        self.assertTrue((INTEGRATION / "translations" / "en.json").is_file())
        self.assertTrue(manifest["import_executor"])

    def test_climate_platform_uses_2026_11_compatible_service_api(self):
        climate = (INTEGRATION / "climate.py").read_text()
        for removed_symbol in ("TargetKey", "ClimateServiceArgument", "HomeAssistantService"):
            self.assertNotIn(removed_symbol, climate)
        for compatible_symbol in (
            "ATTR_ENTITY_ID",
            "ATTR_TEMPERATURE",
            "ATTR_HVAC_MODE",
            "SERVICE_TURN_ON",
            "SERVICE_TURN_OFF",
        ):
            self.assertIn(compatible_symbol, climate)

    def test_tolerances_use_tenths_in_config_flow_and_services(self):
        source = (INTEGRATION / "config_flow.py").read_text()
        self.assertGreaterEqual(source.count("unit_of_measurement=DEGREE, step=0.1"), 2)
        self.assertIn("CONF_COLD_TOLERANCE", source)
        self.assertIn("CONF_HOT_TOLERANCE", source)
        services = (INTEGRATION / "services.yaml").read_text()
        self.assertGreaterEqual(services.count("step: 0.1"), 3)

    def test_config_flow_name_is_translated_as_plain_text(self):
        for filename in ("strings.json", "translations/en.json"):
            translations = json.loads((INTEGRATION / filename).read_text())
            self.assertEqual(translations["config"]["step"]["user"]["data"]["name"], "Name")
            self.assertFalse(any("[%key:" in value for value in _string_values(translations)))

    def test_services_are_documented_and_registered(self):
        services = (INTEGRATION / "services.yaml").read_text()
        climate = (INTEGRATION / "climate.py").read_text()
        for service in ("set_preset_temperature", "reset_preset_temperature", "set_tolerance"):
            self.assertIn(f"{service}:", services)
            self.assertIn(f'SERVICE_{service.upper()}', climate)

    def test_core_controls_remain_available(self):
        climate = (INTEGRATION / "climate.py").read_text()
        for key in ("CONF_MIN_DUR", "CONF_MAX_DUR", "CONF_DUR_COOLDOWN", "CONF_KEEP_ALIVE", "CONF_PRECISION", "CONF_TEMP_STEP"):
            self.assertIn(key, climate)


if __name__ == "__main__":
    unittest.main()
