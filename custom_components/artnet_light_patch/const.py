"""Shared integration settings."""

DOMAIN = "artnet_light_patch"
NAME = "Art-Net Light Patch"
PORT = 6454
DEFAULT_RATE = 5
SIGNAL_TIMEOUT = 3.0
MAX_IN_FLIGHT = 8
HSL_PARAMETERS = ("hue", "saturation", "lightness")
HSL_MODE_MIN = 128
CHANNEL_LABELS = {
    "dimmer": "Dimmer",
    "cct": "CCT",
    "hue": "H (Hue)",
    "saturation": "S (Saturation)",
    "lightness": "L (Lightness)",
    "color_mode": "Color mode",
}
LEGACY_PROFILES = {
    "dimmer": ("dimmer",),
    "cct": ("dimmer", "cct"),
    "rgb": ("dimmer", "red", "green", "blue"),
}
