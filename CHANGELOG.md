# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [2.0.0] - 2026-12-04

### ⚠️ Breaking changes
- The options of `select.xxx_target_mode` are now stable identifiers (`forced_comfort`, `auto_eco`…) instead of French labels. The UI shows them translated (English or French), but automations that use `Forcé Confort` & co must be updated (see the table in the README)
- The YAML configuration (`goodhome:` in configuration.yaml) is no longer used: an email / password account is imported into the UI automatically, and a repair notification asks you to remove the section. A token configuration (`user_id` / `token`) must be set up again from the UI
- Home Assistant 2024.11 minimum (instead of 2024.1)

### Added
- ⚙️ Options: update interval (30 s to 1 h) and rated power per radiator for the consumption sensor
- 🌐 Select modes are translated into the Home Assistant language
- 🩺 Diagnostics download, without email, password or tokens
- 🏷️ Each radiator's device page shows its model and firmware and hardware versions (updated when the firmware changes)
- 🗓️ **Auto** mode on the thermostat: the radiator goes back to its schedule (as in ESPHome_GoodHome, Heat and Off turn manual mode on)
- 🔥 The thermostat shows **Heating** / **Idle** from the duty cycle
- 🗂️ Tidier device page: switches and setpoints under "Configuration", connectivity, fault and learning sensors under "Diagnostic"; the setpoint sensors (duplicates of the `number` entities) are disabled by default on new installs
- 💾 Lighter database: extra attributes are no longer recorded in the history (still available in templates)
- 🌐 The thermostat's "Manual" preset is translated
- ➕ A radiator added in the GoodHome app shows up without reloading the integration; a radiator removed from the account can be deleted from its device page
- ⏱️ `goodhome.set_short_absence` action: short absence for a chosen time (1 minute to 7 days), e.g. 8 hours on every radiator at once
- 🔐 Re-login after a GoodHome password change: Home Assistant asks for the new password instead of requiring you to delete and re-add the integration (entities and settings kept)

### Security
- 🔒 Requests to GoodHome no longer follow HTTP redirects: the token and credentials can no longer be forwarded to another server
- 🔒 The `goodhome.identify_device` service only sends the id of a known radiator to the cloud (before, an arbitrary value ended up in the request URL)
- 🔒 Diagnostics hide the account id in the last error message
- 🔒 The access token can no longer appear in the logs or in diagnostics: some network errors copied the request headers into their message

### Fixed
- 🐛 Setting the thermostat (climate) temperature crashed: `set_temperature` was defined twice in the API client
- 🐛 Token expiry: a refusal at the Socket.io handshake was never handled, and the integration stayed stuck until a restart
- 🐛 An API error returned an empty list: at startup, no entity was created; HA now retries (`ConfigEntryNotReady`)
- 🐛 Credentials rejected at startup: a clear error instead of a half-loaded integration
- 🐛 Commands (switch, select, number, climate) blocked the service call for up to 40 s; confirmation now happens in the background
- 🐛 A failed command raises an error shown in the UI instead of only being logged
- 🐛 When the GoodHome cloud is unreachable, entities become unavailable instead of showing stale values
- 🐛 The options flow no longer opened since HA 2025.12
- 🐛 The `goodhome.identify_device` service only existed with the YAML configuration; it is now available with UI configuration and reports errors
- 🐛 The "self-learning improving" sensor had no proper name (it was named like the radiator); binary sensor names are translated
- 🐛 Power consumption is "unknown" instead of 0 W when the radiator's power is not known (set it in the options)
- 🐛 The same account could be added twice with a different email case (`Me@x.com` / `me@x.com`)
- 🐛 The mode selector stayed available when its radiator was offline
- 🐛 Mode 0 ("default") is no longer shown as Off: the thermostat shows Auto or Heat depending on manual mode
- 🐛 The "Problem" sensor no longer turns on when the cloud sends an empty fault code
- 🐛 The optimistic value of an unconfirmed `number` stayed on screen forever
- 🐛 Climate attributes crashed when `targetTemp` was empty
- 🐛 Mode 30 (auto eco after absence) is shown as the `eco` preset instead of `manual`
- 🐛 Select platform with the YAML configuration (KeyError)
- 🐛 `climate.set_temperature` with an `hvac_mode` ignored the mode; it is now applied (with Off, only frost protection is sent)
- 🐛 `climate.turn_on` / `climate.turn_off` were refused: Off switches to frost protection, On hands back to the schedule (Auto)
- 🐛 An off-step setpoint (19.25 °C) was sent rounded to 19.2 °C and never confirmed; it is now snapped to the half degree
- 🐛 A login answer without a token asked for a new password; it is now treated as a temporary cloud failure
- 🐛 An unreadable answer (invalid encoding) was not handled
- 🐛 After a command, the next refresh reads the full radiator list again instead of relying on the cache
- 🐛 Setting a temperature and then picking a mode within 3 s: the delayed temperature landed afterwards and undid the new mode. The thermostat, the mode selector and the manual mode switch now cancel each other's pending commands and display (the newest command wins), instead of showing a stale value for up to 40 s
- 🐛 A slow GoodHome cloud could hold a command or a refresh for minutes (several chained requests, each waiting in line); each call now gives up after 30 s
- 🐛 A radiator reported as `"0"` (string) by the cloud was shown online, and "self-learning improving" as on
- 🐛 Mode 4 (energy-saving period of the schedule at the frost protection temperature) was unknown: the mode selector showed "unknown" and the thermostat "Manual". It is now `auto_frost` (read-only), and the thermostat shows Auto with the Eco preset
- 🐛 Picking "Auto comfort", "Auto eco" or "Auto eco (absence)" in the mode selector did nothing: GoodHome accepted the command, the radiator ignored it, and the selector went back after 40 s. These modes, set by the radiator itself, are still shown but now refused with a clear error (use `default` or the thermostat's **Auto** to go back to the schedule)
- 🔧 Command confirmation checks every 10 s (4 times) instead of every 5 s (8 times): HA does not refresh more often than every 10 s on request
- 🔧 `hacs.json`: removed the obsolete `domains` key, added the minimum HA version

### Technical
- Asynchronous API client (aiohttp, one shared cookie-less session, like the original client) instead of `requests` in a thread: no more blocked thread per call
- The coordinator receives its config entry explicitly, as HA 2026.8 requires
- The thermostat provides the `native_*` temperature members of HA 2026.11 (the old names stop working in 2027.11) and keeps the old ones for older versions: no more deprecation warnings in the log
- Runtime data in `entry.runtime_data` instead of `hass.data`
- One base class for all entities and a single setup path

## [1.0.0] - 2025-11-11

### Added
- 🎉 First version of the GoodHome integration
- ✅ Full Climate platform support (thermostat)
- ✅ Sensors (temperature, humidity, duty cycle, etc.)
- ✅ Binary sensors (connectivity, problems, self-learning)
- ✅ Switches (window, presence, self-learning, manual mode)
- ✅ Select for targetMode modes (12 modes)
- 🔐 Email/password login with automatic token refresh
- 🚀 HTTP 304 Not Modified cache optimisation
- 🔄 Optimistic state with confirmation polling (40 seconds max)
- 🌐 Headers matching the official GoodHome app
- 🇫🇷 French and English translations
- ⚙️ UI configuration (config flow)
- 📱 Entities grouped by device
- 🎯 Compatible with the ESPHome_GoodHome modes

### Optimisations
- ETag cache to reduce bandwidth (50-70% gain)
- Smart polling with centralised constants (8 × 5 s = 40 s)
- Automatic cache invalidation after a change

### Technical
- Socket.io API for the initial connection
- REST API v1 for commands and states
- Matching `access-token` and `if-none-match` headers
- Boolean parameters as JSON (`true/false`)
- targetMode modes 0-70 supported
