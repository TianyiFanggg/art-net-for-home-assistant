"""Shared integration settings."""

DOMAIN = "artnet_light_patch"
NAME = "Art-Net Light Patch"
PORT = 6454
DEFAULT_RATE = 5
SIGNAL_TIMEOUT = 3.0
MAX_IN_FLIGHT = 8
RGB_PARAMETERS = ("red", "green", "blue")
HSL_PARAMETERS = ("hue", "saturation", "lightness")
COLOR_PARAMETERS = {
    "CCT": ("cct",),
    "RGB": RGB_PARAMETERS,
    "HSL": HSL_PARAMETERS,
}
CHANNEL_LABELS = {
    "dimmer": "Dimmer",
    "cct": "CCT",
    "red": "R",
    "green": "G",
    "blue": "B",
    "hue": "H (Hue)",
    "saturation": "S (Saturation)",
    "lightness": "L (Lightness)",
    "color_mode": "Color mode",
}
LEGACY_PROFILES = {
    "dimmer": ("dimmer",),
    "cct": ("dimmer", "cct"),
    "rgb": ("dimmer", *RGB_PARAMETERS),
}
