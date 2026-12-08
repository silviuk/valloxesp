"""Vallox2mqtt boost/fireplace switch"""
from homeassistant.components import persistent_notification
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.entity import Entity
from homeassistant.components import switch
from homeassistant.components.switch import (
    DEVICE_CLASSES_SCHEMA,
    SwitchEntity,
)

import logging
import voluptuous as vol
import json

from . import DOMAIN, SIGNAL_STATE_UPDATED
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)

DEPENDENCIES = ['mqtt']

_LOGGER = logging.getLogger(__name__)

def setup_platform(hass, config, add_entities, discovery_info=None):
    """Set up the sensor platform."""
    add_entities([ValloxDigitSwitch(hass)])

async def async_setup_entry(hass, entry, async_add_devices):
    """Setup sensor platform."""
    async_add_devices([
      ValloxDigitSwitch(hass, entry),
      ValloxAdvancedWriteSwitch(hass, entry),
    ])

class ValloxDigitSwitch(SwitchEntity):
    """Representation of a sensor."""
    def __init__(self, hass, entry):
        """Initialize the sensor."""
        self._vallox2mqtt = hass.data[DOMAIN][entry.entry_id]
        self._state = None
        self._config_entry = entry

    async def async_added_to_hass(self) -> None:
        """Handle being added to home assistant."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
              self.hass,
              SIGNAL_STATE_UPDATED,
              self.async_write_ha_state)
        )

    @property
    def unique_id(self):
        """Return a unique ID to use for this entity."""
        return f"{DOMAIN}_switch"

    @property
    def should_poll(self):
        return False

    @property
    def name(self):
        """Return the name of the switch."""
        return self._vallox2mqtt._name + " switch"

    @property
    def is_on(self):
        """Return true if boost/fireplace is on."""
        return self._vallox2mqtt._switch_active

    @property
    def device_info(self):
        return self._vallox2mqtt.device_info

    async def async_turn_on(self, **kwargs):
        """Turn on switch."""
        await self._vallox2mqtt._publish_switch_on()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        """Turn off switch."""
        # Can't turn off, vallox does not allow that


class ValloxAdvancedWriteSwitch(ValloxDigitSwitch):
    """Ask for confirmation before opening the firmware's advanced-write window."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, hass, entry):
        super().__init__(hass, entry)
        self._cancel_confirmation = None
        self._confirmation_challenge = None

    @property
    def unique_id(self):
        return f"{DOMAIN}_{self._config_entry.entry_id}_advanced_writes"

    @property
    def name(self):
        return f"{self._vallox2mqtt._name} Enable advanced writes"

    @property
    def available(self):
        return self._vallox2mqtt.advanced_writes_enabled is not None

    @property
    def is_on(self):
        return self._vallox2mqtt.advanced_writes_enabled

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._clear_confirmation)

    @callback
    def _clear_confirmation(self, _now=None):
        if self._cancel_confirmation is not None:
            self._cancel_confirmation()
            self._cancel_confirmation = None
            self._confirmation_challenge = None
            persistent_notification.async_dismiss(self.hass, self.unique_id)

    async def async_turn_on(self, **kwargs):
        if self.is_on:
            return
        if self._cancel_confirmation is None:
            if not self.available:
                raise HomeAssistantError("The Vallox firmware has not reported advanced write support.")
            self._confirmation_challenge = self._vallox2mqtt.advanced_write_challenge
            persistent_notification.async_create(
                self.hass,
                "Only change settings supported by your Vallox model and installed hardware. "
                "Toggle again within 10 seconds to allow advanced writes for five minutes.",
                title="Enable Vallox advanced writes",
                notification_id=self.unique_id,
            )
            self._cancel_confirmation = async_call_later(
                self.hass, 10, self._clear_confirmation,
            )
            self.async_write_ha_state()
            return
        challenge = self._confirmation_challenge
        self._clear_confirmation()
        await self._vallox2mqtt.async_set_advanced_writes(True, challenge)

    async def async_turn_off(self, **kwargs):
        self._clear_confirmation()
        await self._vallox2mqtt.async_set_advanced_writes(
            False, self._vallox2mqtt.advanced_write_challenge,
        )
