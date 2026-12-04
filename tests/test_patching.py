"""Check migration, allocation, and the real patch API without a live HA server."""

import asyncio
import unittest
from copy import deepcopy
from types import SimpleNamespace

from test_monitor import Connection, Entry, Services, State

from custom_components.artnet_light_patch.artnet import Patch, load_patches
from custom_components.artnet_light_patch.const import DOMAIN
from custom_components.artnet_light_patch.patch_api import COMMAND, websocket_patch
from custom_components.artnet_light_patch.patching import (
    PatchError,
    auto_patch,
    compile_config,
    read_config,
)
from custom_components.artnet_light_patch.receiver import ArtNetReceiver, Frame


def fixture(key, profile="hsl", universe=None, address=1, overrides=None):
    return {
        "fixture_id": key,
        "name": "",
        "entity_id": f"light.fixture_{key}",
        "profile_id": profile,
        "patch": None
        if universe is None
        else {
            "universe": universe,
            "address": address,
            "overrides": overrides or {},
        },
    }


class PatchingTests(unittest.TestCase):
    def test_fully_custom_channels_are_absolute_and_survive_unpatch_reload(self):
        custom = {
            **fixture(1, "hsl", 2, 510),
            "channel_mode": "custom",
            "custom_channels": {"dimmer": 512, "cct": 7},
        }
        original = deepcopy(custom)
        result = compile_config([custom], [])
        self.assertEqual(result["patches"][0]["channels"], custom["custom_channels"])
        self.assertEqual(custom, original)
        stored = {
            "fixtures": result["fixtures"],
            "fixture_profiles": result["profiles"],
        }
        self.assertEqual(compile_config(**read_config(stored)), result)
        stored["fixtures"][0]["patch"] = None
        unpatched = compile_config(**read_config(stored))
        self.assertEqual(unpatched["patches"], [])
        self.assertEqual(
            unpatched["fixtures"][0]["custom_channels"], custom["custom_channels"]
        )

    def test_custom_and_profile_patches_coexist_without_changing_profile_behavior(self):
        custom = {
            **fixture(1, "hsl", 0),
            "channel_mode": "custom",
            "custom_channels": {"dimmer": 1, "cct": 32},
        }
        regular = fixture(2, "cct", 0, 30, {"dimmer": 1})
        result = compile_config([custom, regular], [])
        self.assertEqual(result["patches"][1]["channels"], {"dimmer": 1, "cct": 31})
        self.assertEqual(result["sharing"][0]["address"], 1)
        self.assertNotIn("channel_mode", result["fixtures"][1])
        with self.assertRaisesRegex(PatchError, "Fully custom"):
            auto_patch([custom, regular], [], [1, 2], 0, 50)
        moved = auto_patch([custom, regular], [], [2], 0, 31)
        self.assertEqual(moved["patches"][0]["channels"], custom["custom_channels"])
        self.assertEqual(moved["fixtures"][1]["patch"]["address"], 33)

    def test_custom_mapping_validates_parameters_and_switching_back_uses_profile(self):
        custom = {
            **fixture(1, "cct", 0, 30, {"dimmer": 1}),
            "channel_mode": "custom",
            "custom_channels": {"cct": 512},
        }
        self.assertEqual(
            compile_config([custom], [])["patches"][0]["channels"], {"cct": 512}
        )
        custom.pop("channel_mode")
        custom.pop("custom_channels")
        self.assertEqual(
            compile_config([custom], [])["patches"][0]["channels"],
            {"dimmer": 1, "cct": 31},
        )
        for channels in (
            {},
            {"hue": 1},
            {"dimmer": 0},
            {"dimmer": 513},
            {"dimmer": True},
            {"dimmer": 1.5},
            {"red": 1},
            {"dimmer": 1, "cct": 1},
            {"color_mode": 1},
            {"cct": 1, "hue": 2, "saturation": 3, "lightness": 4},
        ):
            with self.subTest(channels=channels), self.assertRaises(PatchError):
                compile_config(
                    [{**custom, "channel_mode": "custom", "custom_channels": channels}],
                    [],
                )
        with self.assertRaises(PatchError):
            compile_config([{**custom, "channel_mode": "unknown"}], [])

    def test_sparse_and_shared_legacy_addresses_migrate_without_repatching(self):
        options = {
            "patches": [
                {
                    "entity_id": "light.a",
                    "universe": 3,
                    "channels": {"dimmer": 1, "cct": 32},
                },
                {
                    "entity_id": "light.b",
                    "universe": 3,
                    "channels": {
                        "dimmer": 1,
                        "color_mode": 8,
                        "cct": 55,
                        "hue": 60,
                        "saturation": 61,
                        "lightness": 100,
                    },
                },
                {
                    "entity_id": "light.c",
                    "universe": 4,
                    "address": 20,
                    "profile": "cct",
                },
            ]
        }
        original = deepcopy(options)
        book = read_config(options)
        compiled = compile_config(**book)
        self.assertEqual(options, original)
        old_patches = load_patches(options["patches"])
        new_patches = load_patches(compiled["patches"])
        self.assertEqual(old_patches, new_patches)
        for value in range(0, 256, 5):
            slots = bytes([value] * 512)
            self.assertEqual(
                [patch.values(slots) for patch in old_patches],
                [patch.values(slots) for patch in new_patches],
            )
        self.assertEqual(compiled["sharing"][0]["address"], 1)
        stored = {
            "fixtures": compiled["fixtures"],
            "fixture_profiles": compiled["profiles"],
        }
        self.assertEqual(
            compile_config(**read_config(stored))["patches"], compiled["patches"]
        )

    def test_profile_offsets_start_address_and_absolute_overrides(self):
        compiled = compile_config([fixture(1, "cct_hsl", 2, 30, {"dimmer": 1})], [])
        self.assertEqual(
            compiled["patches"][0]["channels"],
            {
                "dimmer": 1,
                "color_mode": 31,
                "cct": 32,
                "hue": 33,
                "saturation": 34,
                "lightness": 35,
            },
        )
        self.assertEqual(compiled["expanded"][0]["footprint"], 6)
        self.assertEqual(compiled["fixtures"][0]["fixture_id"], 1)
        self.assertEqual(
            Patch.from_data(compiled["patches"][0]).color_mode(bytes([255] * 36)), "HSL"
        )

    def test_sequential_allocation_skips_occupied_and_keeps_whole_fixture_in_universe(
        self,
    ):
        fixtures = [fixture(1, "dimmer", 0, 1), fixture(2), fixture(3)]
        result = auto_patch(fixtures, [], [2, 3], 0, 1, gap=2)
        by_id = {item["fixture_id"]: item for item in result["fixtures"]}
        self.assertEqual(by_id[2]["patch"]["address"], 2)
        self.assertEqual(by_id[3]["patch"]["address"], 8)
        self.assertEqual(result["sharing"], [])
        result = auto_patch([fixture(1), fixture(2)], [], [1, 2], 0, 510, gap=1)
        self.assertEqual(
            [item["patch"] for item in result["fixtures"]],
            [
                {"universe": 1, "address": 1, "overrides": {}},
                {"universe": 1, "address": 6, "overrides": {}},
            ],
        )
        self.assertIsNone(fixtures[1]["patch"])

    def test_linked_and_individually_shared_addresses_are_valid(self):
        linked = auto_patch([fixture(1), fixture(2)], [], [1, 2], 4, 40, shared=True)
        self.assertEqual(len(linked["sharing"]), 4)
        self.assertTrue(
            all(item["kind"] == "shared_parameter" for item in linked["sharing"])
        )
        individual = compile_config(
            [fixture(1, "cct", 0, 1), fixture(2, "cct", 0, 20, {"dimmer": 1})], []
        )
        self.assertEqual(len(individual["sharing"]), 1)
        self.assertEqual(individual["patches"][1]["channels"], {"dimmer": 1, "cct": 21})
        mixed = compile_config([fixture(1, "dimmer", 0), fixture(2, "cct_only", 0)], [])
        self.assertEqual(mixed["sharing"][0]["kind"], "mixed_parameters")
        separate = compile_config(
            [fixture(1, "dimmer", 0), fixture(2, "dimmer", 1)], []
        )
        self.assertEqual(separate["sharing"], [])

    def test_custom_profile_updates_every_bound_fixture_and_requires_complete_parameters(
        self,
    ):
        custom = [
            {
                "id": "custom_cct",
                "name": "Sparse CCT",
                "channels": {"dimmer": 1, "cct": 8},
            }
        ]
        fixtures = [fixture(1, "custom_cct", 0, 10), fixture(2, "custom_cct", 1, 30)]
        result = compile_config(fixtures, custom)
        self.assertEqual([p["channels"]["cct"] for p in result["patches"]], [17, 37])
        custom[0]["channels"]["cct"] = 2
        result = compile_config(fixtures, custom)
        self.assertEqual([p["channels"]["cct"] for p in result["patches"]], [11, 31])
        for channels in (
            {"hue": 1},
            {"dimmer": 1, "cct": 1},
            {"color_mode": 1},
            {"hue": 1, "saturation": 2, "lightness": 3, "cct": 4},
        ):
            with self.subTest(channels=channels), self.assertRaises(PatchError):
                compile_config(
                    [],
                    [{"id": "custom_invalid", "name": "Invalid", "channels": channels}],
                )
        with self.assertRaises(PatchError):
            compile_config(fixtures, [])

    def test_unpatch_keeps_fixture_identity_and_profile(self):
        result = compile_config([fixture(7, "cct")], [])
        self.assertEqual(result["patches"], [])
        self.assertEqual(result["fixtures"][0]["fixture_id"], 7)
        self.assertEqual(result["fixtures"][0]["profile_id"], "cct")
        self.assertIsNone(result["fixtures"][0]["patch"])

    def test_invalid_numbers_duplicate_bindings_and_overflow_are_rejected(self):
        for key, value in (
            ("fixture_id", True),
            ("fixture_id", 1.0),
            ("fixture_id", 0),
        ):
            with self.subTest(value=value), self.assertRaises(PatchError):
                compile_config([{**fixture(1), key: value}], [])
        for patch in (
            {"universe": -1, "address": 1},
            {"universe": 32768, "address": 1},
            {"universe": 0, "address": 510},
            {"universe": 0, "address": 1.5},
            {"universe": 0, "address": 1, "overrides": {"red": 1}},
            {"universe": 0, "address": 1, "overrides": {"hue": 1}},
        ):
            with self.subTest(patch=patch), self.assertRaises(PatchError):
                compile_config([{**fixture(1), "patch": patch}], [])
        with self.assertRaises(PatchError):
            compile_config(
                [fixture(1), {**fixture(2), "entity_id": fixture(1)["entity_id"]}], []
            )
        with self.assertRaises(PatchError):
            auto_patch([fixture(1)], [], [1], 32767, 510)
        with self.assertRaises(PatchError):
            auto_patch([fixture(1)], [], [1], 0, 510, shared=True)
        with self.assertRaises(PatchError):
            auto_patch([fixture(1)], [], [True], 0, 1)


class States(dict):
    def async_all(self, domain):
        return [state for key, state in self.items() if key.startswith(domain + ".")]


class PatchConnection(Connection):
    def send_result(self, message_id, result=None):
        self.messages.append({"id": message_id, "success": True, "result": result})


class PatchAPITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.entry = Entry()
        self.entry.options["patches"] = [
            {
                "entity_id": "light.fixture_1",
                "universe": 0,
                "channels": {"dimmer": 1, "cct": 2},
            },
            {
                "entity_id": "light.fixture_2",
                "universe": 0,
                "channels": {"dimmer": 10, "cct": 11},
            },
        ]
        self.entry.options["sender_ip"] = "192.0.2.10"
        self.states = States()
        for index in range(1, 5):
            state = State()
            state.entity_id = f"light.fixture_{index}"
            state.name = f"Fixture {index}"
            state.attributes["supported_color_modes"] = ["color_temp", "hs"]
            self.states[state.entity_id] = state
        self.services = Services()
        self.saved = []
        self.hass = SimpleNamespace(
            states=self.states,
            loop=asyncio.get_running_loop(),
            services=self.services,
            data={DOMAIN: {}},
            config_entries=SimpleNamespace(async_update_entry=self.update),
        )
        self.receiver = ArtNetReceiver(self.hass, self.entry)
        self.hass.data[DOMAIN]["receiver"] = SimpleNamespace(receiver=self.receiver)
        self.original = deepcopy(self.entry.options)

    def update(self, entry, *, options):
        self.saved.append(deepcopy(options))
        entry.options = options
        # Simulate HA invoking the existing entry options listener.
        self.receiver.async_update_options(options)

    async def asyncTearDown(self):
        await self.receiver.async_stop()

    def request(self, action, admin=True, **extra):
        connection = PatchConnection(admin=admin)
        message = {
            "id": 1,
            "type": COMMAND,
            "entry_id": "receiver",
            "action": action,
            **extra,
        }
        websocket_patch(self.hass, connection, websocket_patch.schema(message))
        return connection.messages[-1]

    def draft(self):
        result = self.request("get")["result"]
        return {key: result[key] for key in ("fixtures", "profiles", "revision")}

    async def test_get_preview_and_auto_are_read_only(self):
        draft = self.draft()
        draft["fixtures"][0]["patch"]["address"] = 30
        preview = self.request("preview", **draft)
        self.assertTrue(preview["success"])
        self.assertEqual(
            preview["result"]["changes"][0]["before"]["channels"]["dimmer"], 1
        )
        self.assertEqual(
            preview["result"]["changes"][0]["after"]["channels"]["dimmer"], 30
        )
        prepared = self.request(
            "auto",
            **draft,
            allocation={"fixture_ids": [1, 2], "universe": 7, "address": 20},
        )
        self.assertTrue(prepared["success"])
        self.assertEqual(self.entry.options, self.original)
        self.assertEqual(self.saved, [])
        self.assertEqual(self.services.calls, [])

    async def test_custom_save_reload_and_capability_warnings_use_actual_channels(self):
        draft = self.draft()
        target = draft["fixtures"][0]
        target["channel_mode"] = "custom"
        target["custom_channels"] = {"hue": 20, "saturation": 31, "lightness": 42}
        self.states["light.fixture_1"].attributes["supported_color_modes"] = [
            "color_temp"
        ]
        result = self.request("preview", **draft)
        self.assertTrue(result["success"])
        self.assertTrue(
            any("color support" in item for item in result["result"]["warnings"])
        )
        self.assertEqual(self.entry.options, self.original)
        saved = self.request("save", **draft)
        self.assertTrue(saved["success"])
        reloaded = self.request("get")["result"]
        self.assertEqual(
            reloaded["fixtures"][0]["custom_channels"], target["custom_channels"]
        )
        self.assertEqual(reloaded["patches"][0]["channels"], target["custom_channels"])
        self.assertEqual(self.entry.options["sender_ip"], self.original["sender_ip"])
        self.assertEqual(self.receiver._patches[0].channels, target["custom_channels"])

    async def test_save_is_atomic_preserves_receiver_settings_and_drives_compiled_addresses(
        self,
    ):
        draft = self.draft()
        draft["fixtures"][1]["patch"]["overrides"] = {"dimmer": 1}
        self.assertEqual(self.request("save", **draft)["error"], "shared_channels")
        self.assertEqual(self.saved, [])
        saved = self.request("save", **draft, allow_shared=True)
        self.assertTrue(saved["success"])
        self.assertNotEqual(saved["result"]["revision"], draft["revision"])
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.entry.options["sender_ip"], "192.0.2.10")
        self.assertEqual(self.entry.options["rate"], 10)
        self.receiver._frames[0] = Frame(self.hass.loop.time(), 0, bytes([255] * 12))
        self.receiver.enabled = True
        self.receiver._dispatch()
        await asyncio.gather(*tuple(self.receiver._in_flight.values()))
        self.assertEqual(len(self.services.calls), 2)
        self.assertTrue(
            all(call[2]["brightness"] == 255 for call in self.services.calls)
        )
        loaded = ArtNetReceiver(self.hass, self.entry)
        self.assertEqual(loaded._patches, self.receiver._patches)
        await loaded.async_stop()
        # Already acknowledged sharing is not a new prompt on the next edit.
        again = self.draft()
        again["fixtures"][0]["name"] = "Renamed"
        self.assertFalse(
            self.request("preview", **again)["result"]["requires_shared_ack"]
        )
        self.assertTrue(self.request("save", **again)["success"])

    async def test_stale_revision_and_invalid_batch_cannot_overwrite_saved_book(self):
        first = self.draft()
        stale = deepcopy(first)
        first["fixtures"][0]["name"] = "First editor"
        self.assertTrue(self.request("save", **first)["success"])
        self.assertEqual(self.request("save", **stale)["error"], "conflict")
        invalid = self.draft()
        invalid["fixtures"][1]["patch"]["address"] = 512
        before = deepcopy(self.entry.options)
        self.assertEqual(self.request("save", **invalid)["error"], "invalid_patch")
        self.assertEqual(self.entry.options, before)
        self.assertEqual(len(self.saved), 1)

    async def test_unpatch_removes_output_binding_but_retains_fixture_and_profile(self):
        draft = self.draft()
        draft["fixtures"][1]["patch"] = None
        self.assertTrue(self.request("save", **draft)["success"])
        self.assertEqual(len(self.entry.options["fixtures"]), 2)
        self.assertEqual(len(self.receiver._patches), 1)
        self.assertEqual(self.entry.options["fixtures"][1]["profile_id"], "cct")
        # Canonical fixtures take priority over any stale compatibility cache.
        options = {**self.entry.options, "patches": []}
        self.receiver.async_update_options(options)
        self.assertEqual(len(self.receiver._patches), 1)

    async def test_admin_checks_and_missing_integration(self):
        draft = self.draft()
        self.assertEqual(
            self.request("save", admin=False, **draft)["error"], "unauthorized"
        )
        self.hass.data[DOMAIN].clear()
        self.assertEqual(self.request("get")["error"], "not_loaded")
        self.assertEqual(self.saved, [])

    async def test_offline_fixture_is_visible_and_can_be_repatched_with_warning(self):
        self.states["light.fixture_1"].state = "unavailable"
        draft = self.draft()
        draft["fixtures"][0]["patch"]["address"] = 30
        result = self.request("preview", **draft)["result"]
        self.assertIn("unavailable", result["warnings"][0])
        self.assertTrue(self.request("save", **draft)["success"])

    async def test_concurrent_connection_setting_change_is_preserved(self):
        draft = self.draft()
        self.entry.options = {
            **self.entry.options,
            "rate": 3,
            "sender_ip": "192.0.2.30",
        }
        draft["fixtures"][0]["name"] = "Updated fixture"
        self.assertTrue(self.request("save", **draft)["success"])
        self.assertEqual(self.entry.options["rate"], 3)
        self.assertEqual(self.entry.options["sender_ip"], "192.0.2.30")


if __name__ == "__main__":
    unittest.main()
