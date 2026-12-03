"""ArtDmx packet decoding and fixture patches."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Self

from .const import CHANNEL_LABELS, HSL_MODE_MIN, LEGACY_PROFILES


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
    hs: tuple[float, float] | None = None


OFF = LightValues(brightness=0)


@dataclass(frozen=True, slots=True)
class Patch:
    """Assign individual channels of one universe to a light."""

    entity_id: str
    universe: int
    channels: dict[str, int]

    @classmethod
    def from_data(cls, data: Mapping) -> Self | None:
        """Keep supported assignments when reading a current or legacy patch."""
        if "channels" in data:
            saved_channels = data["channels"]
        else:
            saved_channels = {
                parameter: data["address"] + offset
                for offset, parameter in enumerate(LEGACY_PROFILES[data["profile"]])
            }
        channels = {
            parameter: address
            for parameter, address in saved_channels.items()
            if parameter in CHANNEL_LABELS
        }
        if "cct" not in channels or "hue" not in channels:
            channels.pop("color_mode", None)
        return cls(data["entity_id"], data["universe"], channels) if channels else None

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

        if self.color_mode(slots) == "HSL":
            lightness = level["lightness"] / 255
            if lightness == 0:
                if "color_mode" not in level or brightness is None:
                    return OFF
                # Use mid-lightness so H and S still work before L is raised.
                lightness = 0.5
            hue = (level["hue"] * 360 / 255) % 360
            chroma = (1 - abs(2 * lightness - 1)) * level["saturation"] / 255
            value = lightness + chroma / 2
            # HA accepts HSV hue/saturation. A patched dimmer supplies V separately.
            if brightness is None:
                brightness = round(value * 255)
            return LightValues(brightness, hs=(hue, min(100, 100 * chroma / value)))
        return LightValues(brightness, cct=level.get("cct"))

    def color_mode(self, slots: bytes) -> str | None:
        """Identify the same color branch used to decode a complete frame."""
        if len(slots) < max(self.channels.values()):
            return None
        if "hue" in self.channels and (
            "cct" not in self.channels
            or (
                "color_mode" in self.channels
                and slots[self.channels["color_mode"] - 1] >= HSL_MODE_MIN
            )
        ):
            return "HSL"
        return "CCT" if "cct" in self.channels else "Dimmer"


def load_patches(saved: Iterable[Mapping]) -> list[Patch]:
    """Read the patches that still have at least one supported assignment."""
    return [patch for data in saved if (patch := Patch.from_data(data)) is not None]
