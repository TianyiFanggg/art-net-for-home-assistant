"""Exercise the real receiver with lightweight HA interfaces.

Run with Python 3.13+ and probatio installed: python -m unittest discover -s tests.
"""

import asyncio
import importlib.util
import json
import struct
import sys
import unittest
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import probatio

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "custom_components.artnet_light_patch"


def module(name, **attributes):
    result = ModuleType(name)
    result.__dict__.update(attributes)
    sys.modules[name] = result
    return result


def websocket_command(schema):
    def decorate(function):
        function.schema = probatio.Schema({probatio.Required("id"): int, **schema})
        return function

    return decorate


def require_admin(function):
    @wraps(function)
    def call(hass, connection, message):
        if not connection.user.is_admin:
            connection.send_error(
                message["id"], "unauthorized", "Administrator required"
            )
            return
        return function(hass, connection, message)

    return call


module("homeassistant")
module("homeassistant.config_entries", ConfigEntry=object)
module(
    "homeassistant.const",
    STATE_ON="on",
    STATE_UNAVAILABLE="unavailable",
    STATE_UNKNOWN="unknown",
)
module(
    "homeassistant.core",
    HomeAssistant=object,
    State=object,
    callback=lambda function: function,
)
module("homeassistant.helpers")
module(
    "homeassistant.helpers.config_validation",
    config_entry_only_config_schema=Mock(),
)
module("homeassistant.helpers.dispatcher", async_dispatcher_send=lambda *_args: None)
module("homeassistant.components")
module("homeassistant.components.frontend", async_remove_panel=lambda *_args: None)
module("homeassistant.components.panel_custom")
module("homeassistant.components.http", StaticPathConfig=lambda *args: args)
module(
    "homeassistant.components.websocket_api",
    websocket_command=websocket_command,
    require_admin=require_admin,
    ActiveConnection=object,
    event_message=lambda message_id, data: {
        "id": message_id,
        "type": "event",
        "event": data,
    },
)
module(PACKAGE, __path__=[str(ROOT / "custom_components/artnet_light_patch")])

from custom_components.artnet_light_patch.artnet import Patch
from custom_components.artnet_light_patch.const import DOMAIN
from custom_components.artnet_light_patch.monitor import (
    SUBSCRIBE_TYPE,
    ArtNetMonitor,
    websocket_subscribe_monitor,
)
from custom_components.artnet_light_patch.receiver import ArtNetReceiver


class State:
    def __init__(self, state="on"):
        self.name = "China Ball 01"
        self.state = state
        self.last_updated = datetime.now(UTC)
        self.attributes = {
            "brightness": 120,
            "color_mode": "color_temp",
            "color_temp_kelvin": 3000,
            "min_color_temp_kelvin": 2200,
            "max_color_temp_kelvin": 6500,
        }


class Entry:
    entry_id = "receiver"
    title = "Art-Net Light Patch"

    def __init__(self):
        self.options = {
            "rate": 10,
            "patches": [
                {
                    "entity_id": "light.one",
                    "universe": 0,
                    "channels": {
                        "dimmer": 1,
                        "color_mode": 2,
                        "cct": 3,
                        "hue": 4,
                        "saturation": 5,
                        "lightness": 6,
                    },
                }
            ],
        }

    def async_create_task(self, hass, coro, name, *, eager_start):
        return hass.loop.create_task(coro, name=name)


class Services:
    def __init__(self):
        self.calls = []
        self.error = None
        self.wait = None

    async def async_call(self, domain, action, data, *, blocking):
        self.calls.append((domain, action, data))
        if self.wait is not None:
            await self.wait.wait()
        if self.error:
            raise self.error


class Connection:
    def __init__(self, admin=True):
        self.user = SimpleNamespace(is_admin=admin)
        self.subscriptions = {}
        self.messages = []

    def send_result(self, message_id):
        self.messages.append({"id": message_id, "success": True})

    def send_message(self, message):
        self.messages.append(message)

    def send_error(self, message_id, code, message):
        self.messages.append({"id": message_id, "error": code, "message": message})


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.entry = Entry()
        self.services = Services()
        self.states = {"light.one": State()}
        self.hass = SimpleNamespace(
            loop=asyncio.get_running_loop(),
            states=self.states,
            services=self.services,
            data={DOMAIN: {}},
        )
        self.receiver = ArtNetReceiver(self.hass, self.entry)
        self.monitor = ArtNetMonitor(self.hass, self.receiver)
        self.hass.data[DOMAIN][self.entry.entry_id] = self.monitor

    async def asyncTearDown(self):
        self.monitor.stop()
        await self.receiver.async_stop()

    def feed(self, slots=bytes([128, 255, 64, 85, 255, 127]), sequence=0):
        packet = b"Art-Net\0" + struct.pack("<H", 0x5000) + struct.pack(">H", 14)
        packet += (
            bytes([sequence, 0]) + struct.pack("<H", 0) + struct.pack(">H", len(slots))
        )
        self.receiver.datagram_received(packet + slots, ("192.0.2.10", 6454))

    def row(self):
        return self.receiver.monitor_snapshot("light.one")["fixtures"][0]

    async def send(self):
        self.receiver.enabled = True
        self.receiver._last_start.clear()
        self.receiver._dispatch()
        await asyncio.gather(*tuple(self.receiver._in_flight.values()))

    async def test_snapshot_is_read_only_and_distinguishes_zero_and_missing(self):
        self.assertEqual(self.row()["input_status"], "no_frame")
        self.assertIsNone(self.row()["channels"][0]["value"])
        self.feed(bytes([0, 255]))
        row = self.row()
        self.assertEqual(row["input_status"], "short_frame")
        self.assertEqual(row["channels"][0]["value"], 0)
        self.assertIsNone(row["channels"][-1]["value"])
        self.feed()
        row = self.row()
        self.assertEqual(row["mode"], "HSL")
        self.assertEqual(row["decoded"]["data"]["hs_color"], (120.0, 100))
        self.assertEqual(row["output_status"], "released")
        self.assertEqual(row["reported"]["attributes"]["brightness"], 120)
        self.assertEqual(row["history"], [])
        self.assertEqual(self.services.calls, [])
        json.dumps(self.receiver.monitor_snapshot())

    async def test_actual_commands_pending_accepted_and_reported_state(self):
        self.feed()
        self.services.wait = asyncio.Event()
        self.receiver.enabled = True
        self.receiver._dispatch()
        await asyncio.sleep(0)
        self.assertEqual(self.row()["output_status"], "sending")
        self.assertEqual(self.row()["last_command"]["status"], "sending")
        self.services.wait.set()
        await asyncio.gather(*tuple(self.receiver._in_flight.values()))
        row = self.row()
        self.assertEqual(row["last_command"]["action"], "light.turn_on")
        self.assertEqual(row["last_command"]["data"], self.services.calls[-1][2])
        self.assertEqual(row["last_command"]["status"], "accepted")
        self.assertIsInstance(row["last_command"]["duration_ms"], int)
        self.receiver._dispatch()
        self.assertEqual(self.row()["output_status"], "unchanged")
        self.assertEqual(self.row()["reported"]["attributes"]["brightness"], 120)
        self.states["light.one"].attributes["brightness"] = 128
        self.assertEqual(self.row()["reported"]["attributes"]["brightness"], 128)
        self.assertEqual(len(self.services.calls), 1)

    async def test_errors_retry_and_cancellation_are_visible(self):
        self.feed()
        self.services.error = RuntimeError("Device rejected color")
        await self.send()
        self.receiver._dispatch()
        self.assertEqual(self.row()["output_status"], "retry_wait")
        self.assertEqual(self.row()["last_command"]["error"], "Device rejected color")
        self.services.error = None
        self.services.wait = asyncio.Event()
        self.receiver._retry_after.clear()
        self.receiver._last_start.clear()
        self.receiver._dispatch()
        await asyncio.sleep(0)
        await self.receiver.async_stop()
        self.assertEqual(self.row()["last_command"]["status"], "cancelled")

    async def test_history_is_bounded_and_only_sent_for_selected_fixture(self):
        for index in range(25):
            self.feed(bytes([index + 1, 255, 64, 85, 255, 127]))
            await self.send()
        self.assertEqual(len(self.row()["history"]), 20)
        self.assertEqual(self.row()["history"][0]["data"]["brightness"], 25)
        self.assertEqual(self.row()["history"][-1]["data"]["brightness"], 6)
        self.assertEqual(self.receiver.monitor_snapshot()["fixtures"][0]["history"], [])
        self.receiver.async_update_options({"patches": []})
        self.assertEqual(self.receiver.monitor_snapshot()["fixtures"], [])
        self.assertEqual(self.receiver._commands, {})

    async def test_stale_unavailable_and_blackout_are_separate(self):
        self.feed()
        self.receiver.enabled = True
        self.states["light.one"].state = "unavailable"
        self.assertEqual(self.row()["output_status"], "unavailable")
        self.receiver._frames[0].received -= 4
        self.assertEqual(self.row()["input_status"], "stale")
        self.assertIsNotNone(self.row()["decoded"])
        self.assertEqual(self.row()["output_status"], "stale")
        self.receiver.blackout = True
        self.assertEqual(self.row()["output_status"], "blackout")

    async def test_multiple_clients_share_timer_and_unsubscribe_cleans_up(self):
        first, second = [], []
        remove_first = self.monitor.subscribe(first.append, None)
        timer = self.monitor._timer
        remove_second = self.monitor.subscribe(second.append, "light.one")
        self.assertIs(self.monitor._timer, timer)
        await asyncio.sleep(0.55)
        self.assertGreaterEqual(len(first), 2)
        self.assertGreaterEqual(len(second), 2)
        remove_first()
        self.assertIsNotNone(self.monitor._timer)
        remove_second()
        self.assertIsNone(self.monitor._timer)
        count = len(second)
        await asyncio.sleep(0.55)
        self.assertEqual(len(second), count)

    async def test_admin_subscription_schema_and_unload_notification(self):
        message = {
            "type": SUBSCRIBE_TYPE,
            "id": 12,
            "entry_id": "receiver",
            "entity_id": "light.one",
        }
        self.assertEqual(websocket_subscribe_monitor.schema(message), message)
        with self.assertRaises(probatio.Error):
            websocket_subscribe_monitor.schema({**message, "entry_id": 12})
        denied = Connection(admin=False)
        websocket_subscribe_monitor(self.hass, denied, message)
        self.assertEqual(denied.messages[0]["error"], "unauthorized")
        self.assertEqual(denied.subscriptions, {})
        connection = Connection()
        websocket_subscribe_monitor(self.hass, connection, message)
        self.assertTrue(connection.messages[0]["success"])
        self.assertTrue(connection.messages[1]["event"]["available"])
        self.monitor.stop()
        self.assertFalse(connection.messages[-1]["event"]["available"])
        self.assertIsNone(self.monitor._timer)
        connection.subscriptions.pop(12)()
        self.assertEqual(self.monitor._subscribers, {})

    async def test_color_mode_helper_preserves_decoding_and_sharing(self):
        for value in range(256):
            slots = bytes([128, value, 64, 85, 255, 127])
            patch = Patch("light.one", 0, self.entry.options["patches"][0]["channels"])
            self.assertEqual(patch.color_mode(slots), "CCT" if value < 128 else "HSL")
            self.assertEqual(patch.values(slots).hs is not None, value >= 128)
        self.entry.options["patches"].append(
            {**self.entry.options["patches"][0], "entity_id": "light.two"}
        )
        self.receiver.async_update_options(self.entry.options)
        self.states["light.two"] = State()
        self.feed()
        await self.send()
        self.assertEqual(
            {call[2]["entity_id"] for call in self.services.calls},
            {"light.one", "light.two"},
        )

    async def test_setup_registers_panel_and_unload_stops_stream(self):
        constants = sys.modules["homeassistant.const"]
        frontend = sys.modules["homeassistant.components.frontend"]
        panel_custom = sys.modules["homeassistant.components.panel_custom"]
        websocket = sys.modules["homeassistant.components.websocket_api"]
        module("homeassistant.exceptions", ConfigEntryNotReady=RuntimeError)
        with (
            patch.object(
                constants,
                "Platform",
                SimpleNamespace(SWITCH="switch", BINARY_SENSOR="binary_sensor"),
                create=True,
            ),
            patch.object(constants, "EVENT_HOMEASSISTANT_STOP", "stop", create=True),
            patch.object(
                panel_custom, "async_register_panel", AsyncMock(), create=True
            ) as register,
            patch.object(frontend, "async_remove_panel", Mock()) as remove,
            patch.object(
                websocket, "async_register_command", Mock(), create=True
            ) as command,
            patch.object(ArtNetReceiver, "async_start", AsyncMock()),
        ):
            source = ROOT / "custom_components/artnet_light_patch/__init__.py"
            spec = importlib.util.spec_from_file_location(PACKAGE, source)
            integration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(integration)
            self.hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
            self.hass.config_entries = SimpleNamespace(
                async_update_entry=Mock(),
                async_forward_entry_setups=AsyncMock(),
                async_unload_platforms=AsyncMock(return_value=True),
            )
            self.hass.bus = SimpleNamespace(
                async_listen_once=Mock(return_value=lambda: None)
            )
            self.entry.add_update_listener = Mock(return_value=lambda: None)
            self.entry.async_on_unload = Mock()
            await integration.async_setup(self.hass, {})
            await integration.async_setup_entry(self.hass, self.entry)
            self.hass.config_entries.async_update_entry.assert_called_once_with(
                self.entry, title="HA DMX Link"
            )
            self.assertEqual(command.call_count, 2)
            self.assertEqual(
                register.call_args_list[0].kwargs["frontend_url_path"], "artnet-patch"
            )
            self.assertEqual(
                register.await_args.kwargs["frontend_url_path"], "artnet-monitor"
            )
            self.assertTrue(register.await_args.kwargs["require_admin"])
            monitor = self.hass.data[DOMAIN]["receiver"]
            events = []
            monitor.subscribe(events.append, None)
            self.assertTrue(await integration.async_unload_entry(self.hass, self.entry))
            self.assertFalse(events[-1]["available"])
            self.assertIsNone(monitor._timer)
            self.assertEqual(self.hass.data[DOMAIN], {})
            self.assertEqual(
                remove.call_args_list,
                [call(self.hass, "artnet-monitor"), call(self.hass, "artnet-patch")],
            )
            self.entry.title = "Juna lighting"
            self.hass.config_entries.async_update_entry.reset_mock()
            await integration.async_setup_entry(self.hass, self.entry)
            self.hass.config_entries.async_update_entry.assert_not_called()
            self.assertTrue(await integration.async_unload_entry(self.hass, self.entry))


if __name__ == "__main__":
    unittest.main()
