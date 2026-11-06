"""Indicate recent ArtDmx reception on a patched universe."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ArtNetEntry
from .const import DOMAIN, NAME


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ArtNetEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Expose the receiver's network status."""
    async_add_entities([ArtNetSignalSensor(entry)])


class ArtNetSignalSensor(BinarySensorEntity):
    """Show whether a patched universe has received a recent frame."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "signal"

    def __init__(self, entry: ArtNetEntry) -> None:
        self._receiver = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_signal"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to receiver state changes."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._receiver.signal, self._async_changed
            )
        )

    @callback
    def _async_changed(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Return whether valid ArtDmx was seen recently."""
        return self._receiver.has_signal
