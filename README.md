# Art-Net Light Patch

Patch Art-Net DMX channels directly to existing Home Assistant lights and light groups. The integration receives Art-Net over your local network. It was tested on Home Assistant Core 2026.11.0 and can be installed on Home Assistant Green.

## Install on Home Assistant Green

1. Extract the ZIP. Open the Home Assistant configuration directory (`/config`) using Samba Share or your existing file access method.
2. Copy `custom_components/artnet_light_patch` to `/config/custom_components/artnet_light_patch`. Confirm that `manifest.json` is directly inside that folder.
3. Restart Home Assistant. Go to **Settings → Devices & services → Add integration** and search for **Art-Net Light Patch**.
4. Open **Configure → Add patch**. Select an existing light or light group, enter its universe, and assign a DMX address to each parameter you want to control. You can edit or remove patches from **Configure** while Home Assistant is running.
5. Set the sender's Art-Net destination to the Green's LAN IPv4 address on UDP port `6454`. Enter the destination manually to use unicast. Senders that require Art-Net discovery need `ArtPollReply` support.
6. Open the **Art-Net Light Patch** device in Home Assistant. When **Art-Net Signal** shows a connection, turn on **Art-Net Enable**. For your first test, start with one light or one independent light group.

To import patches from an earlier integration, go to **Settings → Devices & services** and disable the old entry from its three-dot menu to free UDP port 6454. Add **Art-Net Light Patch** and choose the previous entry under **Import previous patches**. The importer converts legacy addresses to individual parameter assignments. Each integration entry stores its own settings.

## Manage versions with GitHub

Keep `hacs.json`, `README.md`, and `custom_components/` at the root of the public repository. In Home Assistant 2026.11 or later, open **Settings → Marketplace → Add from link**, connect GitHub, and enter the repository URL to install or update the integration. Publish a GitHub release to give each update a named version. Home Assistant stores your light patches locally.

## Example patches

Open **Configure → View channel map** to see each light or group's name, entity ID, and channel assignments. The table is sorted by universe and address.

| Home Assistant target | Art-Net universe | DMX assignments |
|---|---:|---|
| Main lights | 0 | Dimmer CH 1 |
| Zone A China balls | 0 | Dimmer CH 11, CCT CH 32 |
| Wall lights | 0 | Dimmer CH 21, CCT CH 22, H/S/L CH 23–25, Color Mode CH 26 |
| Color light group | 0 | Dimmer CH 61, H CH 62, S CH 63, L CH 64 |

- **Universe and address.** Home Assistant uses the zero-based, 15-bit Art-Net Port-Address. Check the transmitted address if the sender labels its first universe as `1`. Art-Net Net 0 / Subnet 0 / Universe 0 corresponds to Home Assistant universe `0`. DMX addresses range from `1` to `512`. Leave a parameter blank or enter `0` to skip it.
- **Dimmer and CCT.** A Dimmer value of `0` turns the light off. The CCT channel maps linearly from the light's warmest reported Kelvin value at `0` to its coolest at `255`. A CCT-only patch adjusts color temperature when the light is already on.
- **Color Mode.** Assign H, S, and L to use HSL. If you also assign CCT, assign a Color Mode channel. Values `0–127` select CCT and `128–255` select HSL. Leave Color Mode blank when using a single color mode.
- **HSL with CCT and Dimmer.** When all three are assigned, Dimmer controls whether the light is on. In HSL mode, a Lightness value of `0` uses 50% lightness for the color calculation. Dimmer still sets the output brightness.
- **Upgrading from RGB.** Existing Dimmer, CCT, and H/S/L assignments carry over. The old R/G/B addresses become available, as does Color Mode if only one color mode remains. An RGB-only patch without a Dimmer is skipped. You can add an HSL patch for that light.
- **Shared addresses.** Multiple lights in the same universe can share one DMX address. Set three Dimmers to CH 1 to control them with one fader, then give their other parameters individual addresses as needed. Each parameter on a single light must have a distinct address.
- **Light capabilities.** The integration checks support for dimming, color temperature, or color as needed. Each entity can be patched once. Patch either a light group or its individual members to avoid sending two commands to the same light. If an entity ID changes, edit the patch and select the entity again.
- **Receiver settings.** You can specify the sender's IPv4 address. With the field blank, the first sender that transmits to a patched universe is selected. Another sender can take over after three seconds without a valid frame from the current one. The default limit is five regular updates per light per second, adjustable from one to ten. Turn-off commands take priority. Each light's in-flight command completes before the next command for that light is sent.

## HSL mode

H, S, and L accept DMX values from `0` to `255`. Hue spans a full turn. Values `0` and `255` are red, `85` is green, and `170` is blue. Saturation and Lightness each map to a `0–100%` range.

A Lightness value around `127–128` is suitable for testing saturated colors. At `255`, the color is white. A value of `0` turns the light off when HSL is the only color mode or Dimmer is unassigned. When a Dimmer channel is assigned, it sets brightness directly. With only H/S/L patched, the integration converts HSL to Home Assistant hue, saturation, and brightness. For the color light group in the example, send `61=255 62=0 63=255 64=127` to test red at full brightness.

## Live controls and troubleshooting

### Live monitor

After updating to 0.5.0 and restarting Home Assistant, open **Art-Net Monitor** in the sidebar as an administrator. The page streams a snapshot every 0.5 seconds while it is open. Select a light to inspect its assigned channel values, missing frame slots, selected CCT/HSL mode, decoded service data, actual commands, and HA-reported state. Search by the light's name or entity ID.

The output column explains when control is released, Blackout is active, a light is unavailable, a frame is missing or too short, values are unchanged, or a command is waiting for the rate limit or retry. Each light keeps its most recent 20 commands in memory, including pending, accepted, failed, and cancelled calls, their service data, duration, and error text. History resets when Home Assistant restarts or the integration reloads.

**HA accepted** means that the service call completed. **HA reported** shows the state and update time reported by the light's integration. The monitor reads existing receiver and HA state data; opening the page does not send light commands. Page refreshes are separate from the configured light output rate. Subscriptions stop when the page closes.

### Receiver controls

- **Art-Net Enable** starts off. Turning it on applies the latest valid frame. Turning it off releases DMX control and leaves the lights at their current settings. The receiver holds the current look if it receives no new frame for three seconds. Configure the sender to stream continuously or resend static frames periodically.
- **Blackout** turns off the patched lights and takes priority over incoming Art-Net levels. Releasing it reapplies the sender's levels if Art-Net Enable is on and a recent frame is available. Other Home Assistant automations can also control the lights. Both switches start off after a Home Assistant restart.
- **Art-Net Signal** shows that a valid ArtDmx frame arrived for a patched universe in the last three seconds. For a light to respond, the frame must include its highest assigned channel.
- If the signal is off, check the Green's LAN IP address, the optional sender filter, and the universe number. If the integration shows a setup retry, check whether another Art-Net integration is using UDP port 6454. If the signal is on and a light does not respond, check Art-Net Enable, Blackout, the channel assignments, and whether the light is available in Home Assistant.

## Test from a computer

The bundled sender only requires Python 3. Open a terminal in the extracted directory and replace `192.168.1.50` with the Green's IP address. Each command sends a full universe for one second. **Unspecified channels are sent as zero**, so use a test universe or include values for the other patched lights on that universe.

```bash
python3 tools/send_artdmx.py 192.168.1.50 0 11=128 32=0
python3 tools/send_artdmx.py 192.168.1.50 0 11=128 32=255
python3 tools/send_artdmx.py 192.168.1.50 0 11=0 32=255
```

The three commands test warm white at half brightness, cool white at half brightness, and off. **Art-Net Signal** goes off about three seconds after the sender stops. In Chataigne, you can also run a slow dimmer fade and color-temperature sweep to check the fixtures' response and synchronization.
