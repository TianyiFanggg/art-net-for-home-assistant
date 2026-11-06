"""ArtDmx packet decoding and fixture patches."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

from .const import LEGACY_PROFILES


def decode_dmx(packet: bytes) -> tuple[int, int, bytes] | None:
    """Return (port address, sequence, slots) for a valid ArtDmx packet."""
    if (
        len(packet) < 18
        or packet[:10] != b"Art-Net\x00\x00\x50"
        or int.from_bytes(packet[10:12], "big") < 14
        or packet[15] & 0x80
    ):
        return None
    size = int.from_bytes(packet[16:18], "big")
    if not 2 <= size <= 512 or size % 2 or len(packet) != 18 + size:
        return None
    return (packet[15] << 8) | packet[14], packet[12], packet[18:]


@dataclass(frozen=True, slots=True)
class LightValues:
    """Light values extracted from a single DMX frame."""

    brightness: int | None
    cct: int | None = None
    rgb: tuple[int, int, int] | None = None


OFF = LightValues(brightness=0)


@dataclass(frozen=True, slots=True)
class Patch:
    """Assign individual channels of one universe to a light."""

    entity_id: str
    universe: int
    channels: dict[str, int]

    @classmethod
    def from_data(cls, data: Mapping) -> Self:
        """Read manual assignments and patches saved by earlier versions."""
        if "channels" in data:
            return cls(data["entity_id"], data["universe"], dict(data["channels"]))
        channels = {
            parameter: data["address"] + offset
            for offset, parameter in enumerate(LEGACY_PROFILES[data["profile"]])
        }
        return cls(data["entity_id"], data["universe"], channels)

    def values(self, slots: bytes) -> LightValues | None:
        """Extract the assigned channels, honoring the color mode switch."""
        if len(slots) < max(self.channels.values()):
            return None
        level = {
            parameter: slots[channel - 1]
            for parameter, channel in self.channels.items()
        }
        brightness = level.get("dimmer")
        if brightness == 0:
            return OFF
        if "red" in level and level.get("color_mode", 255) >= 128:
            rgb = (level["red"], level["green"], level["blue"])
            if not any(rgb):
                return OFF if brightness is not None else None
            return LightValues(brightness, rgb=rgb)
        return LightValues(brightness, cct=level.get("cct"))
