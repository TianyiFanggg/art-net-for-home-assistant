"""Receive ArtDmx and dispatch coalesced commands to existing HA lights."""

import asyncio
import logging
import socket
from collections.abc import Mapping
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .artnet import OFF, LightValues, Patch, decode_dmx
from .const import DEFAULT_RATE, DOMAIN, MAX_IN_FLIGHT, PORT, SIGNAL_TIMEOUT

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class Frame:
    """Latest accepted frame for one Art-Net port address."""

    received: float
    sequence: int
    slots: bytes


class ArtNetReceiver(asyncio.DatagramProtocol):
    """Manage one UDP socket and one bounded queue of in-flight HA actions."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.enabled = False
        self.blackout = False
        self.has_signal = False
        self._wake = asyncio.Event()
        self._transport: asyncio.DatagramTransport | None = None
        self._runner: asyncio.Task | None = None
        self._in_flight: dict[str, asyncio.Task] = {}
        self._applied: dict[str, LightValues] = {}
        self._last_start: dict[str, float] = {}
        self._retry_after: dict[str, float] = {}
        self._generation = 0
        self._frames: dict[int, Frame] = {}
        self._sender: str | None = None
        self._last_receive = 0.0
        self._patches: list[Patch] = []
        self._sender_ip = ""
        self._interval = 1 / DEFAULT_RATE
        self.async_update_options(entry.options)

    async def async_start(self) -> None:
        """Bind on IPv4 and start the output worker."""
        self._transport, _ = await self.hass.loop.create_datagram_endpoint(
            lambda: self, local_addr=("0.0.0.0", PORT), family=socket.AF_INET
        )
        self._runner = self.entry.async_create_background_task(
            self.hass, self._run(), "Art-Net Light Patch output"
        )

    async def async_stop(self, _event=None) -> None:
        """Release the UDP port and stop dispatching."""
        if self._transport is not None:
            self._transport.close()
            self._transport = None
        tasks = list(self._in_flight.values())
        if self._runner is not None:
            tasks.append(self._runner)
            self._runner = None
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    @callback
    def async_update_options(self, options: Mapping) -> None:
        """Apply saved patches and receiver settings on the HA event loop."""
        patches = [Patch.from_data(data) for data in options.get("patches", [])]
        self._by_universe: dict[int, list[Patch]] = {}
        for patch in patches:
            self._by_universe.setdefault(patch.universe, []).append(patch)

        sender_ip = options.get("sender_ip", "")
        if sender_ip != self._sender_ip:
            self._sender_ip = sender_ip
            self._sender = None
            self._frames.clear()
        else:
            self._frames = {
                address: frame
                for address, frame in self._frames.items()
                if address in self._by_universe
            }

        previous = {patch.entity_id: patch for patch in self._patches}
        unchanged = {
            patch.entity_id
            for patch in patches
            if previous.get(patch.entity_id) == patch
        }
        self._generation += 1
        self._applied = {
            entity_id: values
            for entity_id, values in self._applied.items()
            if entity_id in unchanged
        }
        self._last_start = {
            entity_id: timestamp
            for entity_id, timestamp in self._last_start.items()
            if entity_id in unchanged
        }
        self._retry_after = {
            entity_id: timestamp
            for entity_id, timestamp in self._retry_after.items()
            if entity_id in unchanged
        }
        self._patches = patches
        self._interval = 1 / options.get("rate", DEFAULT_RATE)
        self._wake.set()

    @callback
    def async_set_control(self, control: str, value: bool) -> None:
        """Switch Art-Net control or force the patched lights off."""
        if getattr(self, control) == value:
            return
        setattr(self, control, value)
        self._generation += 1
        self._applied.clear()
        self._retry_after.clear()
        self._wake.set()
        async_dispatcher_send(self.hass, self.signal)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Accept ArtDmx from one sender and retain the latest frame."""
        ip = addr[0]
        if self._sender_ip and ip != self._sender_ip:
            return
        decoded = decode_dmx(data)
        if decoded is None:
            return
        universe, sequence, slots = decoded
        if universe not in self._by_universe:
            return

        now = self.hass.loop.time()
        if self._sender is None or now - self._last_receive >= SIGNAL_TIMEOUT:
            self._sender = ip
            self._frames.clear()
        elif ip != self._sender:
            return

        previous = self._frames.get(universe)
        if (
            previous
            and now - previous.received < SIGNAL_TIMEOUT
            and previous.sequence
            and sequence
            and not 1 <= (sequence - previous.sequence) % 255 <= 127
        ):
            return

        self._last_receive = now
        self._frames[universe] = Frame(now, sequence, slots)

        if not self.has_signal:
            self._wake.set()
        elif self.enabled and not self.blackout:
            # Wake early only when a fixture first reaches an off value.
            for patch in self._by_universe[universe]:
                if patch.values(slots) == OFF and (
                    previous is None or patch.values(previous.slots) != OFF
                ):
                    self._wake.set()
                    break

    def error_received(self, exc: Exception) -> None:
        """Report a socket-level warning to debug logs."""
        _LOGGER.debug("Art-Net UDP error: %s", exc)

    async def _run(self) -> None:
        while True:
            try:
                async with asyncio.timeout(self._interval):
                    await self._wake.wait()
            except TimeoutError:
                pass
            self._wake.clear()
            self._dispatch()

    def _dispatch(self) -> None:
        now = self.hass.loop.time()
        fresh = {
            universe: frame.slots
            for universe, frame in self._frames.items()
            if now - frame.received < SIGNAL_TIMEOUT
        }
        if self.has_signal != bool(fresh):
            self.has_signal = bool(fresh)
            async_dispatcher_send(self.hass, self.signal)
        if not self.blackout and not self.enabled:
            return

        candidates = []
        for patch in self._patches:
            entity_id = patch.entity_id
            if entity_id in self._in_flight or now < self._retry_after.get(
                entity_id, 0
            ):
                continue
            values = (
                OFF if self.blackout else patch.values(fresh.get(patch.universe, b""))
            )
            if values is None:
                continue
            state = self.hass.states.get(entity_id)
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                # Reapply when a light becomes reachable again.
                self._applied.pop(entity_id, None)
                continue
            if values.brightness is None and state.state != STATE_ON:
                # Color-only patches take effect once the light is on.
                self._applied.pop(entity_id, None)
                continue
            if values == self._applied.get(entity_id):
                continue
            last_start = self._last_start.get(entity_id, -float("inf"))
            if values != OFF and now - last_start < self._interval:
                continue
            candidates.append((values != OFF, last_start, entity_id, state, values))

        # Put off commands first, then give the longest-waiting fixture a turn.
        candidates.sort(key=lambda item: item[:2])
        free = MAX_IN_FLIGHT - len(self._in_flight)
        for _, _, entity_id, state, values in candidates[:free]:
            self._last_start[entity_id] = now
            self._in_flight[entity_id] = self.entry.async_create_task(
                self.hass,
                self._apply(entity_id, state, values, self._generation),
                f"Art-Net Light Patch {entity_id}",
                eager_start=False,
            )

    async def _apply(
        self, entity_id: str, state: State, values: LightValues, generation: int
    ) -> None:
        try:
            action, data = light_command(state, values)
            await self.hass.services.async_call(
                "light", action, {"entity_id": entity_id, **data}, blocking=True
            )
            if generation == self._generation:
                self._applied[entity_id] = values
                self._retry_after.pop(entity_id, None)
        except Exception as exc:
            if generation == self._generation:
                self._retry_after[entity_id] = self.hass.loop.time() + 1.0
            _LOGGER.debug("Light action for %s failed: %s", entity_id, exc)
        finally:
            self._in_flight.pop(entity_id, None)
            self._wake.set()


def light_command(state: State, values: LightValues) -> tuple[str, dict]:
    """Translate one fixture sample into a single Home Assistant action."""
    if values == OFF:
        return "turn_off", {}

    brightness = values.brightness
    data = {}
    if brightness is not None:
        data["brightness"] = brightness
    if values.cct is not None:
        low = state.attributes["min_color_temp_kelvin"]
        high = state.attributes["max_color_temp_kelvin"]
        data["color_temp_kelvin"] = round(low + (high - low) * values.cct / 255)
    elif values.rgb is not None:
        peak = max(values.rgb)
        if brightness is not None:
            data["brightness"] = max(1, round(brightness * peak / 255))
        data["rgb_color"] = tuple(
            round(component * 255 / peak) for component in values.rgb
        )
    elif values.hs is not None:
        data["hs_color"] = values.hs
    return "turn_on", data
