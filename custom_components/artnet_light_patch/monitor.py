"""Stream bounded, read-only receiver snapshots to the HA monitor panel."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import probatio as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .patch_api import (
    MODULE_URL as PATCH_MODULE_URL,
)
from .patch_api import (
    async_register_patch_panel,
    async_remove_patch_panel,
    async_setup_patch_api,
)
from .receiver import ArtNetReceiver

PANEL_PATH = "artnet-monitor"
MODULE_URL = "/artnet_light_patch/monitor.js"
SUBSCRIBE_TYPE = DOMAIN + "/monitor/subscribe"


class ArtNetMonitor:
    """Use one half-second timer while at least one client is watching."""

    def __init__(self, hass: HomeAssistant, receiver: ArtNetReceiver) -> None:
        self.hass = hass
        self.receiver = receiver
        self._subscribers: dict[object, tuple[Callable, str | None]] = {}
        self._timer: asyncio.TimerHandle | None = None

    @callback
    def subscribe(self, send: Callable, entity_id: str | None) -> Callable:
        key = object()
        self._subscribers[key] = (send, entity_id)
        send(self.receiver.monitor_snapshot(entity_id))
        if self._timer is None:
            self._timer = self.hass.loop.call_later(0.5, self._push)

        @callback
        def unsubscribe() -> None:
            self._subscribers.pop(key, None)
            if not self._subscribers and self._timer is not None:
                self._timer.cancel()
                self._timer = None

        return unsubscribe

    @callback
    def _push(self) -> None:
        self._timer = None
        snapshots = {}
        for send, entity_id in tuple(self._subscribers.values()):
            if entity_id not in snapshots:
                snapshots[entity_id] = self.receiver.monitor_snapshot(entity_id)
            send(snapshots[entity_id])
        if self._subscribers:
            self._timer = self.hass.loop.call_later(0.5, self._push)

    @callback
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        for send, _entity_id in tuple(self._subscribers.values()):
            send(
                {
                    "available": False,
                    "error": "The integration is reloading or stopped.",
                }
            )
        self._subscribers.clear()


async def async_setup_monitor(hass: HomeAssistant) -> None:
    """Register the static module and authenticated subscription once per startup."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                MODULE_URL,
                str(Path(__file__).parent / "frontend" / "monitor.js"),
                False,
            ),
            StaticPathConfig(
                PATCH_MODULE_URL,
                str(Path(__file__).parent / "frontend" / "patch.js"),
                False,
            ),
        ]
    )
    hass.data[DOMAIN] = {}
    websocket_api.async_register_command(hass, websocket_subscribe_monitor)
    async_setup_patch_api(hass)


async def async_register_monitor(hass: HomeAssistant, receiver: ArtNetReceiver) -> None:
    """Show the monitor when the receiver has loaded successfully."""
    monitor = ArtNetMonitor(hass, receiver)
    hass.data[DOMAIN][receiver.entry.entry_id] = monitor
    patch_registered = False
    try:
        await async_register_patch_panel(hass, receiver.entry.entry_id)
        patch_registered = True
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_PATH,
            webcomponent_name="artnet-light-monitor",
            sidebar_title="Art-Net Monitor",
            sidebar_icon="mdi:monitor-eye",
            module_url=MODULE_URL,
            embed_iframe=False,
            require_admin=True,
            config={"entry_id": receiver.entry.entry_id},
        )
    except BaseException:
        hass.data[DOMAIN].pop(receiver.entry.entry_id, None)
        monitor.stop()
        if patch_registered:
            async_remove_patch_panel(hass)
        raise


@callback
def async_remove_monitor(hass: HomeAssistant, entry_id: str) -> None:
    monitor = hass.data[DOMAIN].pop(entry_id, None)
    if monitor is not None:
        monitor.stop()
        frontend.async_remove_panel(hass, PANEL_PATH)
        async_remove_patch_panel(hass)


@websocket_api.websocket_command(
    {
        vol.Required("type"): SUBSCRIBE_TYPE,
        vol.Required("entry_id"): str,
        vol.Optional("entity_id"): str,
    }
)
@websocket_api.require_admin
@callback
def websocket_subscribe_monitor(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    monitor = hass.data.get(DOMAIN, {}).get(msg["entry_id"])
    if monitor is None:
        connection.send_error(
            msg["id"], "not_loaded", "The Art-Net integration is not loaded."
        )
        return
    connection.send_result(msg["id"])
    connection.subscriptions[msg["id"]] = monitor.subscribe(
        lambda snapshot: connection.send_message(
            websocket_api.event_message(msg["id"], snapshot)
        ),
        msg.get("entity_id"),
    )
