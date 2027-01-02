"""Vallox2mqtt Platform integration."""

import logging
import json
import asyncio
import re
import secrets
from datetime import datetime, timezone

from homeassistant.components.mqtt.const import CONF_STATE_TOPIC, CONF_COMMAND_TOPIC
from homeassistant.const import CONF_NAME
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from .const import DOMAIN, PLATFORMS, NAME, MODEL, MANUFACTURER
import homeassistant.components.mqtt as mqtt
from homeassistant.helpers.dispatcher import async_dispatcher_send

CONF_TEMP_STATE_TOPIC = "temperature_state_topic"
CONF_COMMAND_RESULT_TOPIC = "command_result_topic"
SIGNAL_STATE_UPDATED = f"{DOMAIN}.updated"
SIGNAL_COMMAND_RESULT = f"{DOMAIN}.command_result"
AVAILABLE_MODES = ["HEAT", "FAN"]
ADVANCED_SETTINGS = {
    "max_fan_speed": "A5",
    "preheat_setpoint": "A7",
    "defrost_setpoint": "A8",
    "defrost_hysteresis_raw": "B2",
}
COMMAND_RESULT = re.compile(
    r"CMD_RESULT (sent|verified|failed) var=0x([A-F0-9]{2}) ([a-z_]+)(?: id=([0-9]{1,10}))?"
)
COMMAND_NAMES = {
    "06": "boost/fireplace",
    "71": "boost/fireplace",  # VX_VARIABLE_FLAGS_06 in ValloxESP 2.2.0
    "29": "fan_speed",
    "A3": "mode/power",
    "A4": "heat_target",
    "A5": "max_fan_speed",
    "A6": "service_period",
    "A7": "preheat_setpoint",
    "A8": "defrost_setpoint",
    "A9": "default_fan_speed",
    "AB": "service_counter",
    "AF": "bypass_setpoint",
    "B0": "motor_in_percent",
    "B1": "motor_out_percent",
    "B2": "defrost_hysteresis",
}
WRITE_CHALLENGE = re.compile(r"[a-f0-9]{32}")

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry):
    """Config entry setup"""
    if hass.data.get(DOMAIN) is None:
        hass.data.setdefault(DOMAIN, {})

    config = entry.data
    _LOGGER.debug(f"config = {config}")

    hass.data[DOMAIN][entry.entry_id] = Vallox2mqtt(hass, entry)
    await hass.data[DOMAIN][entry.entry_id]._subscribe_topics()

    # setup platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True

async def async_unload_entry(hass, entry):
    """Unload a config entry."""
    unload_ok = all(
        await asyncio.gather(
            *[
                hass.config_entries.async_forward_entry_unload(entry, platform)
                for platform in PLATFORMS
            ]
        )
    )
    # Remove config entry from domain.
    if unload_ok:
        coordinator = hass.data[DOMAIN].pop(entry.entry_id)
        for unsubscribe in coordinator._subscriptions:
            unsubscribe()
        for _, result in coordinator._pending_settings.values():
            result.cancel()

    return unload_ok

async def async_reload_entry(hass, entry) -> bool:
    """Reload config entry."""
    if not await async_unload_entry(hass, entry):
        return False
    return await async_setup_entry(hass, entry)


class Vallox2mqtt():
    """Vallox2mqtt coordinator"""
    def __init__(self, hass, entry):
        config = entry.data
        self._name = config.get(CONF_NAME,'')
        self._hass = hass
        self._entry_id = entry.entry_id
        self._sw_version = None # ValloxESP firmware version from the state topic

        # MQTT stuff
        self._state_topic = config.get(CONF_STATE_TOPIC,'')
        self._temp_state_topic = config.get(CONF_TEMP_STATE_TOPIC,'')
        self._command_topic = config.get(CONF_COMMAND_TOPIC,'')
        self._result_topic = config.get(CONF_COMMAND_RESULT_TOPIC, "vallox/command_result")
        self._pending_settings = {}
        self.last_command_result = None
        self._subscriptions = []
        self._topic_keys = {}
        self._qos = 0 # TODO: Take these from config
        self._retain = False

        # Attributes (hard coded)
        self._fan_modes = ["1", "2", "3", "4", "5", "6", "7", "8"]
        self._fan_mode = None
        self._hvac_modes = AVAILABLE_MODES

        # Status from mqtt
        self._current_temperature = None
        self._target_temperature = None
        self._attrs = {}
        self._hvac_mode = "FAN"
        self._current_status = False
        self._current_power = None
        self._fan_mode = None
        self._state = None # Unknown until the first state packet
        self._switch_active = None # Fireplace/boost

    async def _subscribe_topics(self):
        """(Re)Subscribe to topics."""
        async def message_received(msg):
            """A new MQTT message has been received."""
            topic = msg.topic
            payload = msg.payload
            try:
                parsed = json.loads(payload)
                if not isinstance(parsed, dict):
                    return
                if topic == self._state_topic:
                    # Validate before changing any coordinator state.
                    target = parsed.get('heat_target')
                    target = float(target) if target is not None and float(target) > -999 else None
                    mode = parsed.get('mode')
                    if mode not in ('OFF', 'HEAT', 'FAN'):
                        return
                    self._target_temperature = target
                    self._fan_mode = str(parsed['speed']) if parsed.get('speed') in range(1, 9) else None
                    self._hvac_mode = mode
                    self._current_power = parsed.get('on')
                    self._current_status = parsed.get('heating')
                    self._switch_active = parsed.get('switch_active')
                    self._state = mode != 'OFF'
                elif topic == self._temp_state_topic:
                    incoming = parsed.get('temp_incoming')
                    self._current_temperature = float(incoming) if incoming is not None and float(incoming) > -999 else None
                else:
                    return
            except (ValueError, TypeError):
                _LOGGER.warning("Ignoring invalid Vallox MQTT payload")
                return
            # Each topic is a snapshot; omitted optional keys must not stay stale.
            for key in self._topic_keys.get(topic, set()):
                self._attrs.pop(key, None)
            self._topic_keys[topic] = set(parsed)
            self._attrs.update(parsed)
            if topic == self._state_topic:
                self._update_sw_version(parsed.get('valloxesp_sw_version'))
            async_dispatcher_send(self._hass, SIGNAL_STATE_UPDATED)

        for topic in (self._state_topic, self._temp_state_topic):
            self._subscriptions.append(
                await mqtt.async_subscribe(self._hass, topic, message_received, self._qos)
            )
        self._subscriptions.append(
            await mqtt.async_subscribe(self._hass, self._result_topic, self._setting_result_received, 0)
        )

    async def _setting_result_received(self, msg):
        """Record live results and resolve matching terminal writes."""
        if msg.retain:
            return
        try:
            data = json.loads(msg.payload)
        except (ValueError, TypeError, RecursionError):
            return
        message = data.get("message") if isinstance(data, dict) else None
        result = COMMAND_RESULT.fullmatch(message) if isinstance(message, str) else None
        if result is None:
            return
        status, register, reason, request_id = result.groups()
        attributes = {
            "command": COMMAND_NAMES.get(register, "unknown"),
            "register": f"0x{register}",
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "message": message,
        }
        if request_id is not None:
            attributes["request_id"] = int(request_id)
        self.last_command_result = (status, attributes)
        async_dispatcher_send(self._hass, SIGNAL_COMMAND_RESULT)

        if status == "sent" or request_id is None:
            return
        pending = self._pending_settings.get(int(request_id))
        if pending is None:
            return
        expected_register, future = pending
        if register == expected_register and not future.done():
            future.set_result((status, reason))

    @property
    def device_info(self):
        """Device info shared by all entities of this config entry."""
        info = {
            "identifiers": {(DOMAIN, self._entry_id)},
            "name": NAME,
            "model": MODEL,
            "manufacturer": MANUFACTURER,
        }
        if self._sw_version is not None:
            info["sw_version"] = self._sw_version
        return info

    def _update_sw_version(self, version):
        """Show the firmware version reported over MQTT in the device info."""
        if not isinstance(version, str) or not version or version == self._sw_version:
            return
        self._sw_version = version
        # The registry entry exists once the first entity is added; until then
        # entities pick the version up from device_info when they register.
        registry = dr.async_get(self._hass)
        identifier = (DOMAIN, self._entry_id)
        for device in dr.async_entries_for_config_entry(registry, self._entry_id):
            if identifier in device.identifiers:
                registry.async_update_device(device.id, sw_version=version)

    async def _publish_temperature(self):
        """Set new target temperature."""
        if self._target_temperature is None:
            return
        unencoded = '{"heat_target":' + str(round(self._target_temperature * 2) / 2.0) + '}'
        await mqtt.async_publish(self._hass, self._command_topic, unencoded, self._qos, self._retain)

    async def _publish_hvac_mode(self):
        """Set new hvac mode."""
        _LOGGER.debug(f"Publishing HVAC mode: {self._hvac_mode}")

        if self._hvac_mode is None:
            return
        payload = '{"mode":"' + self._hvac_mode + '"}'
        _LOGGER.debug(f"Payload= {payload}, mqtt={mqtt}")
        await mqtt.async_publish(self._hass, self._command_topic, payload, self._qos, self._retain)

    async def _publish_fan_mode(self):
        """Set new fan mode."""
        if self._fan_mode is None:
            return
        payload = '{"speed":' + self._fan_mode + '}'
        await mqtt.async_publish(self._hass, self._command_topic, payload, self._qos, self._retain)

    async def _publish_setting(self, key, value):
        """Wait for register verification when writing an advanced setting."""
        if key not in ADVANCED_SETTINGS:
            await mqtt.async_publish(self._hass, self._command_topic, json.dumps({key: value}), self._qos, self._retain)
            return
        if not self.advanced_writes_enabled:
            raise HomeAssistantError("Enable advanced Vallox writes before changing this setting.")
        if not self.supports_advanced_setting(key):
            raise HomeAssistantError("This Vallox setting requires per-unit firmware opt-in.")
        request_id = secrets.randbits(32)
        while not request_id or request_id in self._pending_settings:
            request_id = secrets.randbits(32)
        result = asyncio.get_running_loop().create_future()
        self._pending_settings[request_id] = (ADVANCED_SETTINGS[key], result)
        try:
            async with asyncio.timeout(9):
                payload = json.dumps({key: value, "request_id": request_id})
                await mqtt.async_publish(self._hass, self._command_topic, payload, self._qos, False)
                status, reason = await result
        except TimeoutError as err:
            raise HomeAssistantError(f"Vallox did not confirm {key}. Check the unit's reported value.") from err
        finally:
            self._pending_settings.pop(request_id, None)
            result.cancel()
        if status != "verified":
            raise HomeAssistantError(f"Vallox rejected or could not verify {key} ({reason}).")

    def supports_advanced_setting(self, key):
        """Read firmware opt-ins for hardware-specific registers."""
        if key == "max_fan_speed":
            return True
        capability = "preheat_writes_supported" if key == "preheat_setpoint" else "defrost_writes_supported"
        return self._attrs.get(capability) is True

    @property
    def advanced_write_challenge(self):
        """Get the current single-use firmware challenge."""
        challenge = self._attrs.get("advanced_write_challenge")
        return challenge if isinstance(challenge, str) and WRITE_CHALLENGE.fullmatch(challenge) else None

    @property
    def advanced_writes_enabled(self):
        """Return the firmware's confirmed write lock state, or None on older firmware."""
        enabled = self._attrs.get("advanced_writes_enabled")
        return enabled if isinstance(enabled, bool) and self.advanced_write_challenge else None

    async def async_set_advanced_writes(self, enabled, challenge):
        """Send a lock command tied to the challenge the user confirmed."""
        if not challenge or challenge != self.advanced_write_challenge:
            raise HomeAssistantError("The Vallox write challenge changed. Try the switch again.")
        payload = json.dumps({"advanced_writes_enabled": enabled, "challenge": challenge})
        await mqtt.async_publish(self._hass, f"{self._command_topic}/unlock", payload, self._qos, False)

    async def _publish_switch_on(self):
        """Set fireplace/boost switch on."""
        payload = '{"activate_switch": true}'
        await mqtt.async_publish(self._hass, self._command_topic, payload, self._qos, self._retain)
