"""Manage the listener and fixture patches with native HA forms."""

import re
from collections.abc import Mapping
from dataclasses import asdict
from ipaddress import IPv4Address
from math import ceil

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers import selector

from .artnet import Patch, color_modes
from .const import (
    CHANNEL_LABELS,
    DEFAULT_RATE,
    DOMAIN,
    HSL_PARAMETERS,
    LEGACY_PROFILES,
    NAME,
    RGB_PARAMETERS,
)

RGB_MODES = {"hs", "xy", "rgb", "rgbw", "rgbww"}
LEGACY_PATCH_KEYS = {"entity_id", "universe", "address", "profile"}


class ArtNetConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create a single local Art-Net receiver."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Create the receiver with an optional import of earlier patches."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        sources = {
            entry.entry_id: entry
            for entry in self.hass.config_entries.async_entries()
            if entry.domain != DOMAIN and self._has_legacy_patches(entry.options)
        }
        errors = {}
        if user_input is not None:
            selected = user_input.get("import_source")
            if not selected:
                return self.async_create_entry(title=NAME, data={})
            if (source := sources.get(selected)) is None:
                errors["import_source"] = "import_source_missing"
            elif source.disabled_by is None:
                errors["import_source"] = "disable_import_source"
            else:
                options = {
                    key: source.options[key]
                    for key in ("sender_ip", "rate")
                    if key in source.options
                }
                options["patches"] = [
                    asdict(Patch.from_data(data)) for data in source.options["patches"]
                ]
                return self.async_create_entry(title=NAME, data={}, options=options)

        schema = {}
        if sources:
            schema[vol.Optional("import_source")] = selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": entry_id, "label": entry.title}
                        for entry_id, entry in sources.items()
                    ]
                )
            )
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema(schema), errors=errors
        )

    @staticmethod
    def _has_legacy_patches(options: Mapping) -> bool:
        patches = options.get("patches")
        return (
            isinstance(patches, (list, tuple))
            and bool(patches)
            and all(
                isinstance(patch, Mapping)
                and patch.keys() == LEGACY_PATCH_KEYS
                and isinstance(patch["entity_id"], str)
                and patch["entity_id"].startswith("light.")
                and isinstance(patch["profile"], str)
                and patch["profile"] in LEGACY_PROFILES
                and isinstance(patch["universe"], int)
                and 0 <= patch["universe"] <= 32767
                and isinstance(patch["address"], int)
                and 1
                <= patch["address"]
                <= 513 - len(LEGACY_PROFILES[patch["profile"]])
                for patch in patches
            )
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Open patch and receiver settings."""
        return ArtNetOptionsFlow()


class ArtNetOptionsFlow(config_entries.OptionsFlow):
    """Edit a patch list and listener options without restarting HA."""

    def __init__(self):
        """Track the fixture currently selected for editing."""
        self._editing: str | None = None

    @property
    def _patches(self) -> list[Patch]:
        patches = [
            Patch.from_data(data)
            for data in self.config_entry.options.get("patches", [])
        ]
        return sorted(
            patches, key=lambda patch: (patch.universe, min(patch.channels.values()))
        )

    def _save(self, **updates):
        return self.async_create_entry(
            title="", data={**self.config_entry.options, **updates}
        )

    async def async_step_init(self, user_input=None):
        """Show the patch management menu."""
        actions = ["add_patch", "receiver"]
        if self._patches:
            actions = [
                "channel_map",
                "add_patch",
                "edit_patch",
                "remove_patch",
                "receiver",
            ]
        return self.async_show_menu(step_id="init", menu_options=actions)

    async def async_step_channel_map(self, user_input=None):
        """Show the exact channel assignments without writing any settings."""
        patches = self._patches
        if not patches:
            return await self.async_step_init()

        rows = []
        for patch in patches:
            state = self.hass.states.get(patch.entity_id)
            label = f"`{patch.entity_id}`"
            if state and state.name != patch.entity_id:
                name = " ".join(state.name.split())
                name = re.sub(r"([\\`*_\[\]<>|&])", r"\\\1", name)
                label = f"**{name}** · {label}"
            channels = " · ".join(
                f"{channel} = {CHANNEL_LABELS[parameter]}"
                for parameter, channel in sorted(
                    patch.channels.items(), key=lambda entry: entry[1]
                )
            )
            if "color_mode" in patch.channels:
                modes = color_modes(patch.channels)
                boundaries = [ceil(256 * i / len(modes)) for i in range(len(modes) + 1)]
                ranges = " / ".join(
                    f"{boundaries[i]}–{boundaries[i + 1] - 1} {mode}"
                    for i, mode in enumerate(modes)
                )
                channels += f" ({ranges})"
            rows.append(f"| {patch.universe} | {label} | {channels} |")
        return self.async_show_menu(
            step_id="channel_map",
            menu_options=["init"],
            description_placeholders={"rows": "\n".join(rows)},
        )

    async def async_step_receiver(self, user_input=None):
        """Set the permitted sender and per-light rate."""
        errors = {}
        current = self.config_entry.options if user_input is None else user_input
        if user_input is not None:
            sender = user_input.get("sender_ip", "").strip()
            if sender:
                try:
                    sender = str(IPv4Address(sender))
                except ValueError:
                    errors["sender_ip"] = "invalid_ip"
            rate = user_input["rate"]
            if rate not in range(1, 11):
                errors["rate"] = "invalid_rate"
            if not errors:
                return self._save(sender_ip=sender, rate=int(rate))

        schema = vol.Schema(
            {
                vol.Optional(
                    "sender_ip", default=current.get("sender_ip", "")
                ): selector.TextSelector(),
                vol.Required(
                    "rate", default=current.get("rate", DEFAULT_RATE)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=10,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="receiver", data_schema=schema, errors=errors
        )

    async def async_step_add_patch(self, user_input=None):
        """Enter a new patch."""
        self._editing = None
        return self._patch_form("add_patch", user_input)

    def _select_patch(self, step_id):
        choices = []
        for patch in self._patches:
            channels = ", ".join(map(str, sorted(patch.channels.values())))
            choices.append(
                {
                    "value": patch.entity_id,
                    "label": f"U{patch.universe} / CH {channels} · {patch.entity_id}",
                }
            )
        if not choices:
            return self.async_abort(reason="patch_missing")
        schema = vol.Schema(
            {
                vol.Required("entity_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=choices)
                ),
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema)

    async def async_step_edit_patch(self, user_input=None):
        """Select a patch to edit."""
        if user_input is None:
            return self._select_patch("edit_patch")
        self._editing = user_input["entity_id"]
        return self._patch_form("patch_details", None)

    async def async_step_patch_details(self, user_input=None):
        """Save changes to the selected patch."""
        return self._patch_form("patch_details", user_input)

    async def async_step_remove_patch(self, user_input=None):
        """Remove a selected patch."""
        if user_input is None:
            return self._select_patch("remove_patch")
        patches = [p for p in self._patches if p.entity_id != user_input["entity_id"]]
        return self._save(patches=[asdict(p) for p in patches])

    def _patch_form(self, step_id, user_input):
        patches = self._patches
        original = next((p for p in patches if p.entity_id == self._editing), None)
        if self._editing is not None and original is None:
            return self.async_abort(reason="patch_missing")

        errors = {}
        if user_input is not None:
            channels = {
                parameter: user_input[parameter]
                for parameter in CHANNEL_LABELS
                if user_input.get(parameter, 0)
            }
            errors = self._validate_patch(user_input, channels, patches)
            if not errors:
                patch = Patch(
                    user_input["entity_id"],
                    int(user_input["universe"]),
                    {
                        parameter: int(channel)
                        for parameter, channel in channels.items()
                    },
                )
                saved = [p for p in patches if p.entity_id != self._editing]
                return self._save(patches=[asdict(p) for p in [*saved, patch]])

        defaults = (
            user_input
            if user_input is not None
            else (
                {
                    "entity_id": original.entity_id,
                    "universe": original.universe,
                    **original.channels,
                }
                if original
                else {}
            )
        )
        entity = vol.Required(
            "entity_id", description={"suggested_value": defaults.get("entity_id")}
        )
        schema = vol.Schema(
            {
                entity: selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="light")
                ),
                vol.Required(
                    "universe", default=defaults.get("universe", 0)
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=32767,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
                **{
                    vol.Optional(
                        parameter, default=defaults.get(parameter, 0)
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=512,
                            step=1,
                            mode=selector.NumberSelectorMode.BOX,
                        )
                    )
                    for parameter in CHANNEL_LABELS
                },
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)

    def _validate_patch(self, data, channels, patches) -> dict[str, str]:
        if data["universe"] not in range(32768):
            return {"universe": "invalid_universe"}
        if errors := {
            parameter: "invalid_address"
            for parameter, channel in channels.items()
            if channel not in range(1, 513)
        }:
            return errors
        if not channels:
            return {"base": "empty_patch"}
        rgb = channels.keys() & set(RGB_PARAMETERS)
        if rgb and len(rgb) != len(RGB_PARAMETERS):
            return {"base": "incomplete_rgb"}
        hsl = channels.keys() & set(HSL_PARAMETERS)
        if hsl and len(hsl) != len(HSL_PARAMETERS):
            return {"base": "incomplete_hsl"}
        mixed = len(color_modes(channels)) > 1
        if mixed and "color_mode" not in channels:
            return {"color_mode": "mode_required"}
        if "color_mode" in channels and not mixed:
            return {"color_mode": "mode_unused"}
        addresses = list(channels.values())
        if errors := {
            parameter: "duplicate_channel"
            for parameter, channel in channels.items()
            if addresses.count(channel) > 1
        }:
            return errors

        others = [p for p in patches if p.entity_id != self._editing]
        if any(p.entity_id == data["entity_id"] for p in others):
            return {"entity_id": "duplicate"}
        taken = {
            channel
            for patch in others
            if patch.universe == data["universe"]
            for channel in patch.channels.values()
        }
        if errors := {
            parameter: "overlap"
            for parameter, channel in channels.items()
            if channel in taken
        }:
            return errors

        state = self.hass.states.get(data["entity_id"])
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return {"entity_id": "unavailable"}
        modes = set(state.attributes.get("supported_color_modes") or [])
        if "dimmer" in channels and not modes.difference({"unknown", "onoff"}):
            return {"dimmer": "no_dimmer"}
        if "cct" in channels and (
            "color_temp" not in modes
            or not state.attributes.get("min_color_temp_kelvin")
            or not state.attributes.get("max_color_temp_kelvin")
        ):
            return {"cct": "no_cct"}
        if rgb and not (modes & RGB_MODES):
            return {"base": "no_rgb"}
        if hsl and not (modes & RGB_MODES):
            return {"base": "no_hsl"}
        return {}
