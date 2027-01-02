# Vallox to home assistant
Vallox SE (RS-485 supported) ventilation control software for ESP-01 & Home Assistant integration

## Advanced-writes release

[ValloxESP 2.1.0](https://github.com/silviuk/valloxesp/releases/tag/v2.1.0)
and [vallox2mqtt 2.1.1](https://github.com/silviuk/valloxesp/releases/tag/v2.1.1)
are built from this fork's advanced-writes branch. The integration requires
Home Assistant 2026.11.0 or newer. The 2.1.1 integration update restores
long-term statistics for the temperature, boost remaining, and post-heating
target sensors, and restores the legacy read-only Bypass setpoint sensor.
The separate writable Bypass number is still available.

- Firmware source is in the tagged source archive under `valloxesp/`. Copy
  your Wi-Fi, MQTT and OTA settings into its `valloxesp.h` before compiling
  for your device. The release's ESP-01 binary targets the ESP8266 with 1 MB
  flash and contains placeholder settings for build verification.
- Install the fork release through HACS or extract the integration ZIP into
  your Home Assistant configuration directory so it creates or updates
  `custom_components/vallox2mqtt`. Restart Home Assistant after the update.

## 2.2.1

vallox2mqtt 2.2.1 updates only the Home Assistant integration. Use it with
ValloxESP firmware 2.2.0. All seven new entities are read-only.

- **Enabled by default** — Fault, Humidity mode, Supply fan percent,
  Extract fan percent, and the diagnostic sensor Last command result.
  The latter shows `sent`, `verified`, or `failed` for the latest live
  command result, including boost/fireplace commands.
- **Disabled by default** — Default fan speed and Service period.
  Both are diagnostic sensors.

Service Counter keeps its unit "Months" from 2.2.0. Service period uses
the same unit.

The Bypass, Preheat, and Defrost Setpoint sensors now use the measurement
state class, so Home Assistant starts collecting long-term statistics for
them when enabled. Defrost Hysteresis changes from °C to K to match the
writable control. It had no long-term statistics.

## 2.2.0

2.2.0 combines fork 2.1.1 with upstream kotope 2.0.1: the boost/fireplace
switch stuck-pending fix (#59), the default fan speed 0 fix for Digit SE,
and German translations, including the fork's configuration options.
There are no MQTT topic or JSON key changes. Advanced preheat/defrost writes
are still compiled off by default (`VALLOX_ENABLE_PREHEAT_WRITES` and
`VALLOX_ENABLE_DEFROST_WRITES` remain 0).

# ESP-01 (valloxesp)
See guide at https://www.creatingsmarthome.com/?p=73

Thanks for original vallox libary implementation by dirtyha:
https://github.com/dirtyha/my-esp8266/tree/master/Vallox

## Build requirements
- ArduinoJson 7.x (firmware 2.0.0 and later use `JsonDocument`)
- PubSubClient

## Tested and verified with:
- Vallox 096 SE
- Vallox 110 SE
- Vallox 121 SE (version without front heating module)
- Vallox 121 SE (version with front heating)
- Vallox 150 SE
- Vallox 270 SE
- Vallox Digit SE
- Vallox Digit SE 2
- Vallox ValloPlus 350 SE
- Vallox ValloPlus SE 500

# Home Assistant component (custom_components)
Contained entities:
* climate: Climate sensor has basic functionalty like mode: heat/ fan, fan speed: 1-8, heat target
* status: Binary status sensor (on/off) that has multiple read-only attributes
* switch: Switch is used to perform boost or fireplace function (depending which one you have selected from vallox configuration)
* sensor: switch type to see if switch is configured as fireplace or boost
* sensors: outside, inside, exhaust and incoming temperatures
* sensors: rh1 and rh2 if supported by your Vallox Ventilation machine
* sensor: co2 if supported by your Vallox Ventilation machine
* binary sensors: motor in/motor out statuses
* binary sensor: summer mode
* sensor: service counter (how many months until you have to replace your filters)
* sensor (disabled by default): boost remaining
* diagnostic sensors (disabled by default): fault code, post heating target, preheat/defrost setpoints, defrost hysteresis (+ raw), max fan speed
* diagnostic binary sensors (disabled by default): cell freeze alarm, filter warning, error relay
* numbers (disabled by default): motor in percent and motor out percent (0–100 %), bypass setpoint (0–25 °C); require ValloxESP 2.0.0

## Writable extra registers

| MQTT key | Register / conversion | Range |
|---|---|---|
| `motor_in_percent` | 0xB0, supply fan adjustment, raw byte = % | 0–100 |
| `motor_out_percent` | 0xB1, exhaust fan adjustment, raw byte = % | 0–100 |
| `bypass_setpoint` | 0xAF, cell bypass temperature, NTC table, °C | 0–25 |
| `max_fan_speed` | 0xA5, fan-speed bitmask | 1–8 |
| `preheat_setpoint` | 0xA7, NTC table, °C | −6 to 15 |
| `defrost_setpoint` | 0xA8, supply fan stop temperature, NTC table, °C | −6 to 15 |
| `defrost_hysteresis_raw` | 0xB2, three counts per kelvin | 3–30 (1–10 K in Home Assistant) |

These settings are published in `vallox/state` (omitted until first response) and can be
set by publishing to `vallox/set`, e.g. `{"motor_in_percent": 90}` or
`{"bypass_setpoint": 19}`. Values must
be integers in range; anything else is rejected with a `failed` command result
(`range`, `readonly` or `unsupported` if the unit never answered the register).
After a write, the firmware polls the register and updates the setting from
the mainboard reply. On `vallox/command_result`, `sent` reports transmission,
`verified` reports a matching readback, and `failed` reports a rejection,
mismatch, or timeout.
Very low values may effectively stop the fan.

### Advanced write enable

Update both the firmware and the `vallox2mqtt` integration from
`feature/advanced-register-writes`. The fork's `master` tracks kotope's upstream.
The four advanced numbers are disabled by default in Home Assistant. Enable the
entities supported by your unit, then turn on **Enable advanced writes** twice
within ten seconds. The
firmware locks after five minutes, on manual disable, and on every MQTT
reconnect. Locking cancels queued advanced writes.

[Vallox Dashboard 1.4.0](https://github.com/silviuk/vallox-dashboard/releases/tag/1.4.0)
shows the switch under **Unit setpoints** in both the Tiles and Graphic layouts,
and shows editors for available settings while the write window is open.

Frost controls require per-unit firmware opt-in. Set
`VALLOX_ENABLE_PREHEAT_WRITES` to `1` in your `valloxesp.h` only if the
preheater is installed and the physical panel supports its setpoint. Set
`VALLOX_ENABLE_DEFROST_WRITES` to `1` only if the panel supports the two
defrost settings. The firmware also requires a previously received, in-range
reading from the target register. See the
[Digit SE / VKL panel specifications](https://www.airflow.no/wp-content/uploads/2024/04/VAllox-digit-se-teknisk.pdf#page=15)
for the ranges above.

The firmware reports a single-use `advanced_write_challenge` on its state
topic. A direct MQTT client can publish a non-retained command containing
`advanced_writes_enabled` (boolean) and `challenge` (the current value) to
`vallox/set/unlock`, or to the configured command topic with `/unlock`
appended. The challenge changes on each accepted lock command and MQTT
reconnect. Use broker ACLs to restrict publishing on the unlock and command
topics to trusted controllers, and publishing on the state and result topics
to the ESP. The challenge protects against replay and broker ACLs control
who may request an unlock.

Home Assistant waits for `verified` or `failed` with the matching register and
`request_id`. Direct MQTT clients can supply their own nonzero unsigned 32-bit
`request_id` to receive the same correlation. If the result topic is customized
in `valloxesp.h`, set the same topic in the integration's configuration.

## Extra register telemetry

These keys are added to the existing `vallox/state` JSON. Existing keys and
payloads are unchanged. A key is omitted until its first valid response.
Zero and false are valid received values.

**Note:** Not all registers are available on every Vallox machine. Depending on
the model and its installed options, a register may never be answered (the key
is then omitted) or it may return a value that has no real meaning on that unit.
For example, a Vallox 121 SE without front heating does not report a proper
`defrost_setpoint`. Only enable the entities that make sense for your machine.

| MQTT key | Register / conversion |
|---|---|
| `fault_code` | 0x36, raw decimal |
| `boost_remaining` | 0x79, raw minutes |
| `post_heating_target` | 0x57, NTC table, °C |
| `preheat_setpoint` | 0xA7, NTC table, °C |
| `defrost_setpoint` | 0xA8, NTC table, °C |
| `defrost_hysteresis_raw` | 0xB2, raw decimal |
| `defrost_hysteresis` | 0xB2, raw / 3.0, K |
| `max_fan_speed` | 0xA5, fan bitmask decoded to 1–8 |
| `filter_warning` | 0xA3 bit 4 |
| `error_relay` | 0x08 bit 2 |
| `cell_freeze_alarm` | 0x6D bit 7 only |

`fault_code` is the last reported code: zero or a stored code alone does not
indicate a current alarm. Use the fault/error flags for current status.
`post_heating_target` is the actual target register, distinct from the existing
`heat_target` user setpoint.

After status initialization, 0x36, 0x79, 0x57 and 0x6D are queued immediately
and about every 60 seconds. The diagnostic setting registers and 0xB0/0xB1 are queued
after initialization and through the existing five-minute `QUERY_INTERVAL` path,
alongside I/O flags and the service counter. All polling, including startup and
missing-value retries, shares a single request queue: at most one poll is sent
per loop iteration, without blocking delays and with at least 100 ms of observed
bus idle between requests. A matching checksum-valid mainboard reply to this
panel releases the outstanding request; otherwise it times out after two
seconds. Unsupported optional registers retry on their next normal
60-second/five-minute cycle and never block status initialization. Missing base
values retry on the existing five-second retry path. Overlapping groups share
the queue without bursts. After three missed replies, unsupported optional
registers are probed only once an hour.

State publishing continues to use MQTT `beginPublish` streaming; ArduinoJson 7's
elastic `JsonDocument` accommodates the added fields without depending on
PubSubClient's packet buffer size. The
keys are ready to be picked up by MQTT auto-discovery.

RH/CO₂ registers are not periodically polled; existing passive decoding is
retained. Startup still issues the historical one-shot RH1 request for
master-compatible boot behaviour; it is not retried if unanswered. Register
0x6D bit 6 is ignored. The bypass setpoint does not command damper position,
and maximum fan level enforcement may depend on the unit's maximum-limit mode.

## Command write queue

Control writes use a small bounded queue (coalesce by register: newest value
wins, original deadline kept; FIFO across different registers). A write is only
transmitted when the bus is idle; it waits up to 2.5 s, then fails with a
`vallox/command_result` message (`CMD_RESULT failed …`). Values are published to
MQTT only after the frame is actually sent. Boost/fireplace activation is not
re-queued while already active, and repeated activates coalesce to one pulse.
Status writes require a previously received status byte and a fresh read after
confirmation (or timeout). Selecting FAN or HEAT combines power-on and heating
mode in one status write.

# Configuration
See guide at https://www.creatingsmarthome.com/?p=105

## Breaking changes
### 2.0.0
- vallox2mqtt requires Home Assistant 2026.11.0 or newer.
- ValloxESP firmware requires ArduinoJson 7.x to build.

### Earlier
Configuration is no longer possible by using configurations.yaml. Please use UI configuration from integrations!

If you have old configuration in configurations.yaml, please remove it and make a new configuration through UI.


## Support the developer?
[!["Buy Me A Coffee"](https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://www.buymeacoffee.com/tokorhon)
