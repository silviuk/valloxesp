"""Vallox2mqtt sensors."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass

from . import DOMAIN, SIGNAL_COMMAND_RESULT, SIGNAL_STATE_UPDATED
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from homeassistant.const import EntityCategory, UnitOfTemperature, UnitOfTime

FAN_PERCENT_IDS = {
    "motor_in_percent": "supply_fan_percent",
    "motor_out_percent": "extract_fan_percent",
}

MEASUREMENT_DEVICE_CLASSES = {
    "bypass_setpoint": SensorDeviceClass.TEMPERATURE,
    "preheat_setpoint": SensorDeviceClass.TEMPERATURE,
    "defrost_setpoint": SensorDeviceClass.TEMPERATURE,
    "rh_1": SensorDeviceClass.HUMIDITY,
    "rh_2": SensorDeviceClass.HUMIDITY,
    "co2": SensorDeviceClass.CO2,
    "temp_outside": SensorDeviceClass.TEMPERATURE,
    "temp_inside": SensorDeviceClass.TEMPERATURE,
    "temp_incoming": SensorDeviceClass.TEMPERATURE,
    "temp_exhaust": SensorDeviceClass.TEMPERATURE,
    "post_heating_target": SensorDeviceClass.TEMPERATURE,
    "boost_remaining": SensorDeviceClass.DURATION,
}

async def async_setup_entry(hass, entry, async_add_devices):
    """Setup sensor platform."""
    async_add_devices([
      ValloxDigitAttributedSensor(hass, entry, "Outside Temperature", 'temp_outside', UnitOfTemperature.CELSIUS, "mdi:thermometer"),
      ValloxDigitAttributedSensor(hass, entry, "Inside Temperature", 'temp_inside', UnitOfTemperature.CELSIUS, "mdi:thermometer"),
      ValloxDigitAttributedSensor(hass, entry, "Incoming Temperature", 'temp_incoming', UnitOfTemperature.CELSIUS, "mdi:thermometer"),
      ValloxDigitAttributedSensor(hass, entry, "Exhaust Temperature", 'temp_exhaust', UnitOfTemperature.CELSIUS, "mdi:thermometer"),
      ValloxDigitAttributedSensor(hass, entry, "RH 1", 'rh_1', "%", "mdi:water-percent"),
      ValloxDigitAttributedSensor(hass, entry, "RH 2", 'rh_2', "%", "mdi:water-percent"),
      ValloxDigitAttributedSensor(hass, entry, "Service Counter", 'service_counter', "Months"),
      ValloxDigitAttributedSensor(hass, entry, "Switch Type", 'switch_type', None),
      ValloxDigitAttributedSensor(hass, entry, "CO2", 'co2', "ppm", "mdi:molecule-co2"),
      ValloxDigitAttributedSensor(hass, entry, None, "motor_in_percent", "%", "mdi:fan"),
      ValloxDigitAttributedSensor(hass, entry, None, "motor_out_percent", "%", "mdi:fan"),
      LastCommandResultSensor(hass, entry),
      # Read-only extra registers: disabled by default, mostly diagnostic.
      ValloxDigitAttributedSensor(hass, entry, None, "default_fan_speed", None, "mdi:fan", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, None, "service_period", "Months", "mdi:calendar", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Fault Code", 'fault_code', None, "mdi:alert-circle-outline", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Boost Remaining", 'boost_remaining', UnitOfTime.MINUTES, "mdi:timer-outline", enabled_default=False),
      ValloxDigitAttributedSensor(hass, entry, "Post Heating Target", 'post_heating_target', UnitOfTemperature.CELSIUS, "mdi:thermometer", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      # Keep the legacy sensor ID for existing dashboards and automations.
      ValloxDigitAttributedSensor(hass, entry, "Bypass Setpoint", 'bypass_setpoint', UnitOfTemperature.CELSIUS, "mdi:thermometer", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Preheat Setpoint", 'preheat_setpoint', UnitOfTemperature.CELSIUS, "mdi:thermometer", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Defrost Setpoint", 'defrost_setpoint', UnitOfTemperature.CELSIUS, "mdi:snowflake-thermometer", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Defrost Hysteresis", 'defrost_hysteresis', UnitOfTemperature.KELVIN, "mdi:thermometer-lines", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Defrost Hysteresis Raw", 'defrost_hysteresis_raw', None, "mdi:numeric", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
      ValloxDigitAttributedSensor(hass, entry, "Max Fan Speed", 'max_fan_speed', None, "mdi:fan-chevron-up", enabled_default=False, entity_category=EntityCategory.DIAGNOSTIC),
   ])

class ValloxDigitSensor(SensorEntity):
    """Base implementation of vallox sensor"""

    _update_signal = SIGNAL_STATE_UPDATED

    def __init__(self, hass, entry):
        """Initialize the sensor."""
        self._vallox2mqtt = hass.data[DOMAIN][entry.entry_id]
        self._config_entry = entry

    @property
    def should_poll(self):
        """Polling not needed for a demo binary device."""
        return False

    @property
    def device_info(self):
        return self._vallox2mqtt.device_info

    async def async_added_to_hass(self) -> None:
        """Handle being added to home assistant."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
              self.hass,
              self._update_signal,
              self.async_write_ha_state)
        )

class ValloxDigitAttributedSensor(ValloxDigitSensor):
    def __init__(self, hass, entry, fname, attr_name, unit, icon=None,
                 enabled_default=True, entity_category=None):
        super().__init__(hass, entry)
        self._attr_entity_registry_enabled_default = enabled_default
        self._attr_entity_category = entity_category
        self._key = attr_name
        self._fname = fname
        if fname is None:
            self._attr_has_entity_name = True
            self._attr_translation_key = attr_name
        self._attr_native_unit_of_measurement = unit
        self._icon = icon
        self._attr_device_class = MEASUREMENT_DEVICE_CLASSES.get(attr_name)
        if self._attr_device_class is not None or attr_name in FAN_PERCENT_IDS:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def unique_id(self):
        """Return a unique ID to use for this entity."""
        # The writable number entities already use the motor register IDs.
        return f"{DOMAIN}_{FAN_PERCENT_IDS.get(self._key, self._key)}"

    @property
    def name(self):
        """Use translated names for new sensors and preserve legacy names."""
        if self._fname is None:
            return super().name
        return f"{self._vallox2mqtt._name} {self._fname}"

    @property
    def native_value(self):
        """Return the received value, omitting the legacy unread sentinel."""
        value = self._vallox2mqtt._attrs.get(self._key)
        if isinstance(value, (int, float)) and value <= -999:
            return None
        return value

    @property
    def available(self) -> bool:
        return self.native_value is not None

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return self._icon


class LastCommandResultSensor(ValloxDigitSensor):
    """Show the latest live command status independently of state snapshots."""

    _update_signal = SIGNAL_COMMAND_RESULT
    _attr_has_entity_name = True
    _attr_translation_key = "last_command_result"
    _attr_unique_id = f"{DOMAIN}_last_command_result"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self):
        return self._vallox2mqtt.last_command_result is not None

    @property
    def native_value(self):
        result = self._vallox2mqtt.last_command_result
        return result[0] if result else None

    @property
    def extra_state_attributes(self):
        result = self._vallox2mqtt.last_command_result
        return result[1] if result else None
