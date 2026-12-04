"""Fixture identities, reusable personalities, and DMX address allocation."""

import hashlib
import json
import re
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .artnet import load_patches
from .const import CHANNEL_LABELS, HSL_PARAMETERS

PATCH_KEYS = ("fixtures", "fixture_profiles", "patches", "patch_schema_version")
PROFILE_LAYOUTS = {
    "dimmer": ("Dimmer · 1 channel", ("dimmer",)),
    "cct": ("Dimmer + CCT · 2 channels", ("dimmer", "cct")),
    "hsl": ("Dimmer + HSL · 4 channels", ("dimmer", *HSL_PARAMETERS)),
    "cct_hsl": (
        "Dimmer + CCT / HSL · 6 channels",
        ("dimmer", "color_mode", "cct", *HSL_PARAMETERS),
    ),
    "cct_only": ("CCT only · 1 channel", ("cct",)),
    "hsl_only": ("HSL only · 3 channels", HSL_PARAMETERS),
}
BUILTIN_PROFILES = [
    {
        "id": key,
        "name": name,
        "channels": {parameter: offset for offset, parameter in enumerate(layout, 1)},
        "builtin": True,
    }
    for key, (name, layout) in PROFILE_LAYOUTS.items()
]


class PatchError(ValueError):
    """A draft cannot be compiled into an unambiguous fixture patch."""


def whole(value: Any, low: int, high: int, label: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise PatchError(f"{label}: enter a whole number from {low} to {high}.")
    return value


def channel_layout(value: Any, label: str) -> dict[str, int]:
    """Validate a complete, supported parameter set and unique channel offsets."""
    if not isinstance(value, Mapping) or not value:
        raise PatchError(f"{label}: assign at least one parameter.")
    if value.keys() - CHANNEL_LABELS.keys():
        raise PatchError(f"{label}: unknown parameter.")
    channels = {
        key: whole(offset, 1, 512, f"{label} / {CHANNEL_LABELS[key]}")
        for key, offset in value.items()
    }
    if len(set(channels.values())) != len(channels):
        raise PatchError(f"{label}: each parameter needs a different channel.")
    hsl = channels.keys() & set(HSL_PARAMETERS)
    if hsl and len(hsl) != 3:
        raise PatchError(f"{label}: H, S, and L must all be assigned.")
    mixed = "cct" in channels and bool(hsl)
    if mixed != ("color_mode" in channels):
        raise PatchError(
            f"{label}: Color Mode is required only for CCT / HSL switching."
        )
    return channels


def profile_library(saved: Any) -> list[dict]:
    """Return validated built-in and user-defined fixture personalities."""
    if not isinstance(saved, list) or len(saved) > 256:
        raise PatchError(
            "The profile library must contain at most 256 custom profiles."
        )
    result = deepcopy(BUILTIN_PROFILES)
    ids = {profile["id"] for profile in result}
    for data in saved:
        if not isinstance(data, Mapping):
            raise PatchError("Invalid custom profile.")
        key = data.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key):
            raise PatchError("Profile ID must be a lowercase identifier.")
        if key in ids:
            raise PatchError(f"Duplicate or reserved profile ID: {key}.")
        name = data.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 120:
            raise PatchError(f"Profile {key}: enter a name of 1–120 characters.")
        result.append(
            {
                "id": key,
                "name": name.strip(),
                "channels": channel_layout(data.get("channels"), name),
                "builtin": False,
            }
        )
        ids.add(key)
    return result


def read_config(options: Mapping) -> dict:
    """Read the fixture book, or losslessly derive it from old absolute patches."""
    if "fixtures" in options:
        return {
            "fixtures": deepcopy(options["fixtures"]),
            "profiles": deepcopy(options.get("fixture_profiles", [])),
        }
    profiles = []
    fixtures = []
    library = deepcopy(BUILTIN_PROFILES)
    for index, patch in enumerate(load_patches(options.get("patches", [])), 1):
        address = min(patch.channels.values())
        offsets = {
            parameter: channel - address + 1
            for parameter, channel in patch.channels.items()
        }
        profile = next((item for item in library if item["channels"] == offsets), None)
        if profile is None:
            profile = {
                "id": f"legacy_{index}",
                "name": f"Imported layout {index}",
                "channels": offsets,
            }
            profiles.append(profile)
            library.append(profile)
        fixtures.append(
            {
                "fixture_id": index,
                "name": "",
                "entity_id": patch.entity_id,
                "profile_id": profile["id"],
                "patch": {
                    "universe": patch.universe,
                    "address": address,
                    "overrides": {},
                },
            }
        )
    return {"fixtures": fixtures, "profiles": profiles}


def revision(options: Mapping) -> str:
    """Detect another editor saving patches while a draft is open."""
    payload = {key: options.get(key) for key in PATCH_KEYS}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def compile_config(fixtures: Any, profiles: Any) -> dict:
    """Compile a draft; shared addresses across fixtures remain legal and visible."""
    library = profile_library(profiles)
    by_profile = {profile["id"]: profile for profile in library}
    if not isinstance(fixtures, list) or len(fixtures) > 1024:
        raise PatchError("The fixture list must contain at most 1024 fixtures.")
    normalized = []
    patches = []
    expanded = []
    ids = set()
    entities = set()
    owners: dict[tuple[int, int], list[dict]] = {}
    for data in fixtures:
        if not isinstance(data, Mapping):
            raise PatchError("Invalid fixture.")
        fixture_id = whole(data.get("fixture_id"), 1, 999999, "Fixture ID")
        label = f"Fixture {fixture_id}"
        if fixture_id in ids:
            raise PatchError(f"{label}: duplicate Fixture ID.")
        ids.add(fixture_id)
        entity_id = data.get("entity_id")
        if not isinstance(entity_id, str) or not re.fullmatch(
            r"light\.[a-z0-9_]+", entity_id
        ):
            raise PatchError(f"{label}: choose a light or light group.")
        if entity_id in entities:
            raise PatchError(
                f"{label}: {entity_id} is already bound to another fixture."
            )
        entities.add(entity_id)
        name = data.get("name", "")
        if not isinstance(name, str) or len(name) > 120:
            raise PatchError(f"{label}: name must be at most 120 characters.")
        profile = by_profile.get(data.get("profile_id"))
        if profile is None:
            raise PatchError(f"{label}: its profile is missing from the library.")
        channel_mode = data.get("channel_mode", "profile")
        if channel_mode not in ("profile", "custom"):
            raise PatchError(f"{label}: choose a valid channel assignment method.")
        fixture = {
            "fixture_id": fixture_id,
            "name": name.strip(),
            "entity_id": entity_id,
            "profile_id": profile["id"],
            "patch": None,
        }
        if channel_mode == "custom":
            fixture["channel_mode"] = "custom"
            fixture["custom_channels"] = channel_layout(
                data.get("custom_channels"), label
            )
        channels = {}
        patch_data = data.get("patch")
        if patch_data is not None:
            if not isinstance(patch_data, Mapping):
                raise PatchError(f"{label}: invalid DMX patch.")
            universe = whole(
                patch_data.get("universe"), 0, 32767, f"{label} / Universe"
            )
            address = whole(
                patch_data.get("address"), 1, 512, f"{label} / Start address"
            )
            overrides = patch_data.get("overrides", {})
            if (
                not isinstance(overrides, Mapping)
                or overrides.keys() - profile["channels"].keys()
            ):
                raise PatchError(
                    f"{label}: an override refers to a parameter outside its profile."
                )
            channels = (
                fixture["custom_channels"]
                if channel_mode == "custom"
                else channel_layout(
                    {
                        parameter: overrides.get(parameter, address + offset - 1)
                        for parameter, offset in profile["channels"].items()
                    },
                    label,
                )
            )
            fixture["patch"] = {
                "universe": universe,
                "address": address,
                "overrides": dict(overrides),
            }
            patches.append(
                {"entity_id": entity_id, "universe": universe, "channels": channels}
            )
            for parameter, channel in channels.items():
                owners.setdefault((universe, channel), []).append(
                    {
                        "fixture_id": fixture_id,
                        "entity_id": entity_id,
                        "parameter": parameter,
                    }
                )
        normalized.append(fixture)
        expanded.append(
            {
                **fixture,
                "profile_name": "Fully custom"
                if channel_mode == "custom"
                else profile["name"],
                "footprint": (
                    max(fixture["custom_channels"].values())
                    - min(fixture["custom_channels"].values())
                    + 1
                    if channel_mode == "custom"
                    else max(profile["channels"].values())
                ),
                "channels": channels,
            }
        )
    sharing = [
        {
            "universe": universe,
            "address": address,
            "kind": "shared_parameter"
            if len({item["parameter"] for item in items}) == 1
            else "mixed_parameters",
            "owners": items,
        }
        for (universe, address), items in sorted(owners.items())
        if len(items) > 1
    ]
    return {
        "fixtures": normalized,
        "profiles": [
            {key: profile[key] for key in ("id", "name", "channels")}
            for profile in library
            if not profile["builtin"]
        ],
        "library": [
            {**profile, "footprint": max(profile["channels"].values())}
            for profile in library
        ],
        "patches": patches,
        "expanded": expanded,
        "sharing": sharing,
    }


def auto_patch(
    fixtures: list,
    profiles: list,
    fixture_ids: list,
    universe: int,
    address: int,
    gap: int = 0,
    shared: bool = False,
) -> dict:
    """Allocate complete personalities, skipping occupied channels and universe ends."""
    compiled = compile_config(fixtures, profiles)
    whole(universe, 0, 32767, "Universe")
    whole(address, 1, 512, "Start address")
    whole(gap, 0, 511, "Address gap")
    if (
        not isinstance(fixture_ids, list)
        or not fixture_ids
        or any(type(value) is not int for value in fixture_ids)
        or len(set(fixture_ids)) != len(fixture_ids)
    ):
        raise PatchError("Select one or more distinct Fixture IDs.")
    by_id = {fixture["fixture_id"]: fixture for fixture in compiled["expanded"]}
    if set(fixture_ids) - by_id.keys():
        raise PatchError("A selected fixture no longer exists.")
    if any(by_id[key].get("channel_mode") == "custom" for key in fixture_ids):
        raise PatchError(
            "Fully custom fixtures use absolute channels. Edit them in Patch options, "
            "or switch to Start address + overrides before auto-patching."
        )
    occupied = {
        (fixture["patch"]["universe"], channel)
        for fixture in compiled["expanded"]
        if fixture["patch"] is not None and fixture["fixture_id"] not in fixture_ids
        for channel in fixture["channels"].values()
    }
    result = deepcopy(compiled["fixtures"])
    target_by_id = {fixture["fixture_id"]: fixture for fixture in result}
    for fixture_id in fixture_ids:
        size = by_id[fixture_id]["footprint"]
        if shared:
            if address + size - 1 > 512:
                raise PatchError("The shared block extends beyond channel 512.")
        else:
            while True:
                if address + size - 1 > 512:
                    universe += 1
                    address = 1
                if universe > 32767:
                    raise PatchError(
                        "No free address remains within the Art-Net universe range."
                    )
                block = {
                    (universe, channel) for channel in range(address, address + size)
                }
                if not block & occupied:
                    occupied.update(block)
                    break
                address += 1
        target_by_id[fixture_id]["patch"] = {
            "universe": universe,
            "address": address,
            "overrides": {},
        }
        if not shared:
            address += size + gap
    return compile_config(result, compiled["profiles"])
