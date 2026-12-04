"""Admin-only patch drafts, previews, and atomic Home Assistant option saves."""

from typing import Any

import probatio as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .patching import PatchError, auto_patch, compile_config, read_config, revision

PANEL_PATH = "artnet-patch"
MODULE_URL = "/artnet_light_patch/patch.js"
COMMAND = DOMAIN + "/patch"
COLOR_MODES = {"hs", "xy", "rgb", "rgbw", "rgbww"}


def describe(hass: HomeAssistant, options: dict, compiled: dict) -> dict:
    """Add capabilities and a before/after patch sheet to a validated draft."""
    current = compile_config(**read_config(options))

    def sharing_key(item):
        return (
            item["universe"],
            item["address"],
            tuple(
                sorted(
                    (owner["entity_id"], owner["parameter"]) for owner in item["owners"]
                )
            ),
        )

    known_sharing = {sharing_key(item) for item in current["sharing"]}
    previous = {fixture["fixture_id"]: fixture for fixture in current["expanded"]}
    warnings = []
    for fixture in compiled["expanded"]:
        state = hass.states.get(fixture["entity_id"])
        label = f"Fixture {fixture['fixture_id']} ({fixture['entity_id']})"
        if state is None or state.state in ("unavailable", "unknown"):
            warnings.append(
                f"{label}: entity is missing or unavailable; capabilities cannot be checked."
            )
            continue
        profile = next(
            item for item in compiled["library"] if item["id"] == fixture["profile_id"]
        )
        parameters = fixture.get("custom_channels", profile["channels"])
        modes = set(state.attributes.get("supported_color_modes") or [])
        if "dimmer" in parameters and not modes.difference({"unknown", "onoff"}):
            warnings.append(f"{label}: the entity does not report brightness support.")
        if "hue" in parameters and not modes & COLOR_MODES:
            warnings.append(f"{label}: the entity does not report color support.")
        if "cct" in parameters and (
            "color_temp" not in modes
            or not state.attributes.get("min_color_temp_kelvin")
            or not state.attributes.get("max_color_temp_kelvin")
        ):
            warnings.append(f"{label}: the entity does not report a usable CCT range.")
    next_by_id = {fixture["fixture_id"]: fixture for fixture in compiled["expanded"]}
    changes = [
        {"fixture_id": key, "before": previous.get(key), "after": next_by_id.get(key)}
        for key in sorted(previous.keys() | next_by_id.keys())
        if previous.get(key) != next_by_id.get(key)
    ]
    entities = [
        {
            "entity_id": state.entity_id,
            "name": state.name,
            "state": state.state,
            "supported_color_modes": list(
                state.attributes.get("supported_color_modes") or []
            ),
        }
        for state in hass.states.async_all("light")
    ]
    return {
        **compiled,
        "revision": revision(options),
        "warnings": warnings,
        "changes": changes,
        "requires_shared_ack": any(
            sharing_key(item) not in known_sharing for item in compiled["sharing"]
        ),
        "entities": sorted(
            entities, key=lambda item: (item["name"].casefold(), item["entity_id"])
        ),
    }


@callback
def async_setup_patch_api(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, websocket_patch)


async def async_register_patch_panel(hass: HomeAssistant, entry_id: str) -> None:
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="artnet-patch-manager",
        sidebar_title="HA DMX Link",
        sidebar_icon="mdi:table-edit",
        module_url=MODULE_URL,
        embed_iframe=False,
        require_admin=True,
        config={"entry_id": entry_id},
    )


@callback
def async_remove_patch_panel(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, PANEL_PATH)


@websocket_api.websocket_command(
    {
        vol.Required("type"): COMMAND,
        vol.Required("entry_id"): str,
        vol.Required("action"): vol.In(("get", "preview", "auto", "save")),
        vol.Optional("fixtures"): list,
        vol.Optional("profiles"): list,
        vol.Optional("revision"): str,
        vol.Optional("allow_shared", default=False): bool,
        vol.Optional("allocation"): dict,
    }
)
@websocket_api.require_admin
@callback
def websocket_patch(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Preview edits without touching output; persist the full validated book once."""
    monitor = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if monitor is None:
        connection.send_error(
            msg["id"], "not_loaded", "HA DMX Link is not loaded."
        )
        return
    entry = monitor.receiver.entry
    if msg["action"] != "get" and msg.get("revision") != revision(entry.options):
        connection.send_error(
            msg["id"],
            "conflict",
            "Patches changed in another editor. Reload before saving.",
        )
        return
    try:
        if msg["action"] == "get":
            compiled = compile_config(**read_config(entry.options))
        else:
            compiled = compile_config(msg.get("fixtures"), msg.get("profiles"))
        if msg["action"] == "auto":
            allocation = msg.get("allocation", {})
            if allocation.keys() - {
                "fixture_ids",
                "universe",
                "address",
                "gap",
                "shared",
            }:
                raise PatchError("Unknown allocation option.")
            if type(allocation.get("shared", False)) is not bool:
                raise PatchError("Shared allocation must be true or false.")
            compiled = auto_patch(
                compiled["fixtures"],
                compiled["profiles"],
                allocation.get("fixture_ids"),
                allocation.get("universe"),
                allocation.get("address"),
                allocation.get("gap", 0),
                allocation.get("shared", False),
            )
        result = describe(hass, entry.options, compiled)
        if msg["action"] == "save":
            if result["requires_shared_ack"] and not msg.get("allow_shared", False):
                connection.send_error(
                    msg["id"],
                    "shared_channels",
                    "Shared channels are listed in Preview. Acknowledge them before saving.",
                )
                return
            options = {
                **entry.options,
                "patch_schema_version": 1,
                "fixtures": compiled["fixtures"],
                "fixture_profiles": compiled["profiles"],
                "patches": compiled["patches"],
            }
            # The existing options listener updates the receiver after this single save.
            hass.config_entries.async_update_entry(entry, options=options)
            result["revision"] = revision(options)
            result["changes"] = []
        connection.send_result(msg["id"], result)
    except (PatchError, TypeError, KeyError) as exc:
        connection.send_error(msg["id"], "invalid_patch", str(exc))
