"""Art-Net Light Patch integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import PORT
from .receiver import ArtNetReceiver

PLATFORMS = (Platform.SWITCH, Platform.BINARY_SENSOR)
type ArtNetEntry = ConfigEntry[ArtNetReceiver]


async def async_setup_entry(hass: HomeAssistant, entry: ArtNetEntry) -> bool:
    """Start the listener and load its control and status entities."""
    receiver = ArtNetReceiver(hass, entry)
    try:
        await receiver.async_start()
    except OSError as exc:
        raise ConfigEntryNotReady(f"Unable to bind UDP {PORT}: {exc}") from exc
    entry.runtime_data = receiver
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await receiver.async_stop()
        raise
    entry.async_on_unload(entry.add_update_listener(_async_update_options))
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, receiver.async_stop)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ArtNetEntry) -> bool:
    """Unload entities and stop the receiver."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def _async_update_options(_hass: HomeAssistant, entry: ArtNetEntry) -> None:
    entry.runtime_data.async_update_options(entry.options)
