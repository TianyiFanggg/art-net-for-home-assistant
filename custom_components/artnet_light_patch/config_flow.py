"""Manage the listener and fixture patches with native HA forms."""

from collections.abc import Mapping
from dataclasses import asdict
from ipaddress import IPv4Address

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .artnet import load_patches
from .const import (
    DEFAULT_RATE,
    DOMAIN,
    LEGACY_PROFILES,
    NAME,
)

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
                    asdict(patch) for patch in load_patches(source.options["patches"])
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
    """Keep connection settings in HA; edit the fixture book in its patch panel."""

    def _save(self, **updates):
        return self.async_create_entry(
            title="", data={**self.config_entry.options, **updates}
        )

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init", menu_options=["patch_manager", "receiver"]
        )

    async def async_step_patch_manager(self, user_input=None):
        return self.async_show_menu(step_id="patch_manager", menu_options=["init"])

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
