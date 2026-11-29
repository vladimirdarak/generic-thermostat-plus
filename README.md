# Generic Thermostat Plus

A standalone Home Assistant custom integration combining the built in Generic Thermostat behavior with additional editable presets and runtime tolerance controls. The integration domain is `generic_thermostat_plus`, so it can coexist with Home Assistant's built in `generic_thermostat`.

## Install with HACS

1. In HACS, open **Integrations** and choose **Custom repositories** from the menu.
2. Add this repository URL and choose **Integration**.
3. Install **Generic Thermostat Plus**, then restart Home Assistant.
4. In **Settings → Devices & services**, choose **Add integration** and search for **Generic Thermostat Plus**.

## Configuration

Use the config flow in Home Assistant. Select a temperature sensor and heater/cooler entity, choose heat or cooling behavior, then configure target limits, cycle timing, precision, and any preset temperatures. `cold_tolerance` and `hot_tolerance` use 0.1 degree increments and support signed values. The optional **Auto update preset modes** setting controls which selected preset temperatures follow changes made from the thermostat dial; when omitted, all configured presets are updated.

The integration retains the upstream controls: minimum and maximum run times, cycle cooldown, keep-alive, initial HVAC mode, target temperature limits, target temperature step, precision, presets, and heater/sensor entity tracking.

## Additional controls

- Preset temperatures can be changed with a service and are restored after restart.
- Preset temperatures can automatically follow dial changes for selected presets.
- Tolerances are exposed as state attributes, restored after restart, and can be changed at runtime.
- Additional presets `boost` and `reduce` are available when configured.
- The thermostat can use a custom icon and is linked to the heater's device in Home Assistant.

### Services

`generic_thermostat_plus.set_preset_temperature`:

```yaml
action: generic_thermostat_plus.set_preset_temperature
target:
  entity_id: climate.living_room
data:
  preset_mode: away
  temperature: 17
```

`generic_thermostat_plus.reset_preset_temperature` resets one preset, or all presets when `preset_mode` is omitted.

`generic_thermostat_plus.set_tolerance`:

```yaml
action: generic_thermostat_plus.set_tolerance
target:
  entity_id: climate.living_room
data:
  cold_tolerance: 0.2
  hot_tolerance: 0.1
```

## Manual installation

Copy `custom_components/generic_thermostat_plus` into your Home Assistant `config/custom_components/` directory and restart Home Assistant.

## Sources and license

The integration is based on Home Assistant Core's Generic Thermostat and incorporates additional behavior from lmagyar's General Thermostat. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for license and attribution details.
