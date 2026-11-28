"""Repository structure checks for Generic Thermostat Plus."""

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1]
INTEGRATION = ROOT / "custom_components" / "generic_thermostat_plus"


class RepositoryStructureTests(unittest.TestCase):
    def test_hacs_layout_and_unique_domain(self):
        manifest = json.loads((INTEGRATION / "manifest.json").read_text())
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(manifest["domain"], "generic_thermostat_plus")
        self.assertTrue(manifest["config_flow"])
        self.assertTrue(hacs["name"])
        self.assertTrue((INTEGRATION / "translations" / "en.json").is_file())

    def test_tolerances_use_tenths_in_config_flow(self):
        source = (INTEGRATION / "config_flow.py").read_text()
        self.assertGreaterEqual(source.count("unit_of_measurement=DEGREE, step=0.1"), 2)
        self.assertIn("CONF_COLD_TOLERANCE", source)
        self.assertIn("CONF_HOT_TOLERANCE", source)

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
