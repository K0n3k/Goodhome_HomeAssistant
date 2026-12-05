# GoodHome Home Assistant Integration

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
![Version](https://img.shields.io/badge/version-2.0.0-blue.svg)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.11+-brightgreen.svg)

A complete Home Assistant integration for **GoodHome** connected radiators (a Kingfisher brand, sold by Castorama and Brico Dépôt).

## 📋 Features

### Supported platforms
- ✅ **Climate** - Full thermostat control, with an `eco_reason` attribute
- ✅ **Sensor** - Temperature, humidity, power, consumption, learning days
- ✅ **Binary Sensor** - Connectivity, problems, self-learning
- ✅ **Switch** - Open window detection, presence, self-learning, manual mode
- ✅ **Select** - targetMode selection (14 modes)
- ✅ **Number** - Comfort, eco and frost protection temperatures

### Highlights
- 🔐 Email/password login with automatic token refresh
- 🚀 HTTP 304 Not Modified cache for faster polling
- 🔄 Optimistic state with confirmation polling (40 s max)
- 🌐 Uses the official GoodHome cloud API
- 🎯 Same mode codes and mode logic as the [ESPHome_GoodHome](https://github.com/Benichou34/ESPHome_GoodHome) project
- 🇫🇷🇬🇧 Interface in English and French, following each user's Home Assistant language
- ⚙️ Set up from the UI (config flow)
- 📊 Power consumption computed automatically
- 🎓 Tracks the 14-day self-learning period
- 🏠 Automatic absence detection with eco mode

## 📦 Installation

### Prerequisites

⚠️ **Important**: before installing this integration, your GoodHome radiator must be connected to the GoodHome cloud. This is done in the official **GoodHome** mobile app (Android and iOS).

### With HACS (recommended)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=K0n3k&repository=Goodhome_HomeAssistant&category=integration)

### Manual installation

1. Copy the `custom_components/goodhome` folder into the `custom_components` folder of Home Assistant
2. Restart Home Assistant

## ⚙️ Configuration

### From the UI (recommended)

1. Go to **Settings** → **Devices & services**
2. Click **Add integration**
3. Search for **GoodHome**
4. Enter your GoodHome credentials (email and password)
5. Your thermostats show up automatically

### Old YAML configuration

`configuration.yaml` is no longer used. If you had:

```yaml
goodhome:
  email: !secret goodhome_email
  password: !secret goodhome_password
```

the account is imported automatically at startup into **Settings** → **Devices & services**, with its options, re-login after a password change and detection of new radiators. A notification in **Settings** → **Repairs** then asks you to remove the `goodhome:` section and restart.

A configuration with `user_id` and `token` cannot be imported (there is no password): add the integration from the UI.

### Options

In **Settings** → **Devices & services** → **GoodHome** → **Configure**:

- **Update interval**: how often the GoodHome cloud is polled, from 30 s to 1 h (60 s by default).
- **Radiator power**: rated power of a radiator, used by the consumption sensor. Useful when the model name does not include the power. Set 0 to go back to the model's value.

The integration reloads automatically after an option change.

## 📱 Entities

Each GoodHome thermostat gets the entities below. They are grouped on the device page, which also shows the model (e.g. `DLRIRFH1800`) and the firmware and hardware versions.

A radiator added in the GoodHome app shows up on its own at the next refresh, without reloading the integration.

### Climate
- `climate.xxx` - Thermostat control
  - Target temperature
  - HVAC modes:
    - **Auto**: the radiator follows its schedule (manual mode off)
    - **Heat**: manual, comfort temperature
    - **Off**: frost protection
  - `climate.turn_on` goes back to **Auto**, `climate.turn_off` switches to **Off**
  - Action shown: **Heating** while the radiator draws power (duty cycle > 0), otherwise **Idle**
  - Presets (Comfort, Eco, Manual, Away)
  - `goodhome.set_short_absence` action: short absence (eco) for a given time, 1 minute to 7 days; the radiator then goes back to its previous mode. The end time shows in the `override_time` attribute
  - Extra attributes:
    - `eco_reason`: `manual` / `absence` / `schedule` / `null`
    - `self_learning_days`: learning progress (0-14)
    - `temperature_range`: `cold` / `medium` / `hot`
    - `temperature_color`: colour code for dashboards

Example: every radiator in short absence for 8 hours

```yaml
action: goodhome.set_short_absence
target:
  entity_id:
    - climate.salon
    - climate.bureau
data:
  duration:
    hours: 8
```

### Sensors
- `sensor.xxx_temperature` - Current temperature
- `sensor.xxx_target_temperature` - Target temperature
- `sensor.xxx_humidity` - Humidity
- `sensor.xxx_duty_cycle` - Heating duty cycle (%)
- `sensor.xxx_power_consumption` - Computed power draw (W)
- `sensor.xxx_comfort_temp` - Comfort temperature ¹
- `sensor.xxx_eco_temp` - Eco temperature ¹
- `sensor.xxx_antifreeze_temp` - Frost protection temperature ¹
- `sensor.xxx_self_learning_days` - Learning days (0-14, diagnostic)
- `sensor.xxx_device_info` - Device information (diagnostic)

¹ Read-only duplicates of the `number` entities: disabled by default on new installs (can be enabled in the entity settings).

### Binary sensors (diagnostic)
- `binary_sensor.xxx_connectivity` - Connection state
- `binary_sensor.xxx_self_learning_improve` - Self-learning improving
- `binary_sensor.xxx_problem` - Problem detected

### Switches (configuration)
- `switch.xxx_open_window_detection` - Open window detection
- `switch.xxx_presence_sensor` - Presence sensor
- `switch.xxx_self_learning` - Self-learning mode
- `switch.xxx_manual_mode` - Manual mode (noprog)

### Select
- `select.xxx_target_mode` - Operating mode (14 modes, see below)

### Number (configuration)
- `number.xxx_comfort_temperature` - Comfort temperature (7-30 °C, 0.5 °C steps)
- `number.xxx_eco_temperature` - Eco temperature (7-30 °C, 0.5 °C steps)
- `number.xxx_antifreeze_temperature` - Frost protection temperature (7-30 °C, 0.5 °C steps)

Extra entity attributes stay available in templates but are no longer recorded in the history (they used to be, on every refresh and often twice), except `eco_reason`, `target_mode_value` and `fault_code`.

## 🎯 targetMode modes

The `select.xxx_target_mode` entity gives fine control over the radiator with its 14 modes.

The UI shows the mode name in the Home Assistant language. In automations and scripts, use the **Option** column (the same in every language):

```yaml
action: select.select_option
target:
  entity_id: select.salon_target_mode
data:
  option: forced_comfort
```

| Mode | Option | Value | Description |
|------|--------|-------|-------------|
| Default | `default` | 0 | Temporary, back to the default mode |
| Manual comfort | `manual_comfort` | 1 | Manual at comfort temperature |
| Manual eco | `manual_eco` | 2 | Manual at eco temperature |
| Manual frost protection | `manual_frost` | 3 | Manual frost protection (Off) |
| Long absence | `long_absence` | 5 | Long absence (holidayTimeout) |
| Override | `override` | 8 | Manual with the override temperature |
| Forced comfort | `forced_comfort` | 9 | Forced comfort, then back to auto |
| Forced eco | `forced_eco` | 10 | Forced eco, then back to auto |
| Short absence | `short_absence` | 12 | Short absence (overrideTime) |
| **Auto eco (absence)** | `eco_auto_absence` | **30** | **Automatic eco after 20+ min without presence** ² |
| Auto comfort | `auto_comfort` | 60 | Auto mode, presence period ² |
| Auto eco | `auto_eco` | 61 | Auto mode, absence period ² |
| Auto frost protection | `auto_frost` | 4 | Auto mode, energy-saving period at the frost protection temperature ² |
| Manual | `manual` | 70 | Manual mode (recent firmware) |

² Set by the radiator itself, from its schedule or its presence sensor: these modes show up in the selector, but cannot be selected (GoodHome accepts the command, and the radiator ignores it). To hand a radiator back to its schedule, pick `default` or set the thermostat to **Auto**. Mode 4 is the schedule's energy-saving period at the frost protection temperature (the GoodHome app shows "Energy-saving period"); the thermostat shows it as **Auto** with the **Eco** preset and `eco_reason: schedule`.

⚠️ Up to version 1.0.0, the options were French labels (`Forcé Confort`…). Automations that use them must switch to the identifiers above.

### 🆕 Mode 30 - Automatic absence detection

**Mode 30** is a special mode that triggers on its own:
- 📡 The radiator detects no presence for more than 20 minutes
- 🌡️ It switches to the eco temperature to save energy
- ↩️ It goes back to the normal mode as soon as presence is detected
- 📊 Visible in the climate's `eco_reason` attribute: `"absence"`

**Note**: this mode cannot be selected by hand; the radiator manages it itself.

## 🔌 API compatibility

This integration uses the same endpoints and headers as the official GoodHome app:

- **Socket.io**: `authorization: Bearer {token}`
- **API v1**: `access-token: {token}` + `if-none-match: {etag}`
- **HTTP 304 cache**: saves bandwidth
- **Boolean parameters**: JSON `true/false`

The mode codes and the HVAC mode logic follow [ESPHome_GoodHome](https://github.com/Benichou34/ESPHome_GoodHome), which documents the radiator's protocol.

## 📊 Performance

Thanks to the HTTP 304 Not Modified cache:
- **Without cache**: ~1-2 seconds per request
- **With the 304 cache**: ~0.3-0.6 seconds per request
- **Gain**: 50-70% shorter response times

## 🔧 Energy tracking

Power draw is **computed automatically** by `sensor.xxx_power_consumption`.

The computation uses:
- The **duty_cycle** (share of time the radiator is heating)
- The **rated power** read from the model name (e.g. DLRIRFH1800 = 1800 W), or the one set in the [options](#options) when the model does not include it

Formula: `Power (W) = (duty_cycle / 100) × rated_power`

### Energy dashboard

To track energy used, create an integration sensor in `configuration.yaml`:

```yaml
sensor:
  - platform: integration
    source: sensor.xxx_power_consumption
    name: "Heating XXX Energy"
    unit_prefix: k
    round: 2
    method: left
```

That sensor can then be added to the Home Assistant **Energy dashboard**.

## 🐛 Troubleshooting

### Entities do not show up
1. Check that the integration is enabled in **Settings** → **Devices & services**
2. Look at the logs: **Settings** → **System** → **Logs**
3. Restart Home Assistant

### A radiator removed from the app is still listed
Its entities become unavailable. To remove it from Home Assistant: device page → **⋮** menu → **Delete**. This only works for a radiator that is no longer on the GoodHome account.

### Error 401 (Unauthorized)
- Check your GoodHome credentials
- The token is refreshed automatically; wait a minute

### GoodHome password changed
No need to delete the integration: Home Assistant shows a **Reauthentication required** notification. Click **Reconfigure** in **Settings** → **Devices & services**, enter the new password, and the integration reconnects, keeping your entities and their settings.

### Changes are not applied
- The integration shows changes optimistically, then confirms them by polling (40 seconds max)
- Check that your radiators are connected

### Reporting a problem
Attach the diagnostics file to your issue: **Settings** → **Devices & services** → **GoodHome** → **⋮** menu → **Download diagnostics**. Email, password, tokens and network identifiers are removed automatically; still, read it before sharing.

## 📝 Logs

To enable debug logs (temporarily):

```yaml
logger:
  default: info
  logs:
    custom_components.goodhome: debug
```

## 🤝 Contributing

Contributions are welcome! Feel free to:
- Open an issue to report a bug
- Send a pull request with an improvement
- Share your experience

### Tests

The tests use [pytest-homeassistant-custom-component](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component) and run on Linux (like Home Assistant):

```bash
pip install -r requirements_test.txt
pytest
```

On every push and pull request, GitHub Actions runs the tests, `hassfest` (Home Assistant's official validation) and the HACS validation.

## 📄 License

This project is licensed under the MIT license.

## 👏 Thanks

- [ESPHome_GoodHome](https://github.com/Benichou34/ESPHome_GoodHome) for documenting the API
- The Home Assistant community

## 🔗 Useful links

- [Home Assistant documentation](https://www.home-assistant.io/)
- [Home Assistant forum](https://community.home-assistant.io/)
- [GoodHome (Kingfisher)](https://www.kingfisher.com/en/about-us/goodhome.html)

---

**Built with ❤️ for the Home Assistant community**
