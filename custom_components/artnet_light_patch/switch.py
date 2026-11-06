"""Art-Net control and blackout switches."""

from homeassistant.components.switch import SwitchEntity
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
    """Expose runtime controls for the receiver."""
    async_add_entities([ArtNetSwitch(entry, key) for key in ("enabled", "blackout")])


class ArtNetSwitch(SwitchEntity):
    """Control the listener's output without changing its patch."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ArtNetEntry, key: str) -> None:
        self._receiver = entry.runtime_data
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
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
        """Return the current control value."""
        return getattr(self._receiver, self._key)

    async def async_turn_on(self, **kwargs) -> None:
        """Enable the selected control."""
        self._receiver.async_set_control(self._key, True)

    async def async_turn_off(self, **kwargs) -> None:
        """Release the selected control."""
        self._receiver.async_set_control(self._key, False)
