<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/artnet_light_patch/brand/dark_icon@2x.png">
  <source media="(prefers-color-scheme: light)" srcset="custom_components/artnet_light_patch/brand/icon@2x.png">
  <img alt="HA DMX Link: 5×5 DMX universe grid with a house shape and one shared channel" src="custom_components/artnet_light_patch/brand/icon@2x.png" width="160" height="160">
</picture>

# HA DMX Link

Patch Art-Net DMX channels directly to existing Home Assistant lights and light groups. The integration receives Art-Net over your local network. It was tested on Home Assistant Core 2026.11.0 and can be installed on Home Assistant Green.

Requires **Home Assistant 2026.11.0 or newer**. This is a community integration installed in `custom_components/artnet_light_patch`.

<!-- ha-marketplace:exclude-start -->
## Install with Marketplace / HACS

[![Open HA DMX Link in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TianyiFanggg&repository=ha-dmx-link&category=integration)

1. Use the button above, or open **Settings → Marketplace → Add from link** and enter `https://github.com/TianyiFanggg/ha-dmx-link`. In HACS, add the same URL under **Custom repositories** with type **Integration**.
2. Install the latest release and restart Home Assistant if prompted.
3. Go to **Settings → Devices & services → Add integration** and search for **HA DMX Link**. Open its sidebar panel to patch your lights.

The link works before catalog approval; it offers to add this as a custom repository. New releases are available through Marketplace / HACS updates. After updating, restart Home Assistant and refresh the browser to load the new panels.
<!-- ha-marketplace:exclude-end -->

## Update to 0.6.7

Prepares the integration for Marketplace / HACS catalog submission with automated HACS and hassfest checks, an MIT license, and installation instructions. Declares the HTTP dependency and UI-only configuration schema required by Home Assistant validation. The supported Home Assistant version is 2026.11.0 or newer. Restart Home Assistant after updating.

## Changes in 0.6.6

Patch settings now have a separate **Channel assignment** selector: **Start address + overrides** (the existing workflow) or **Fully custom**. It is separate from the mode/profile dropdown. Update the integration, restart Home Assistant, and refresh the browser.

In **Add lights**, choose **Fully custom**, select the lights and universe, and enter each light's absolute channels. Use 0 to disable a parameter. For existing lights, use **Patch options → Edit channels** to change the assignment method or edit channels. **Patch / Apply to draft → Save patches** keeps the existing preview and save workflow. Cancel leaves the draft unchanged.

Fully custom assignments are independent of profile offsets and start addresses, can use nonconsecutive channels, and persist across reloads and unpatching. H/S/L must still be assigned together; Color Mode is required only when using both CCT and HSL. Sharing channels across lights still requires acknowledgement in the preview. Auto-patch refuses selected fully custom fixtures so it cannot silently overwrite their manual addresses; edit them in Patch options or switch them back first. Existing start-address patches and their overrides are unchanged.

## Changes in 0.6.5

New logo (3c "Full Universe"): a 5×5 channel grid where the assigned channels (blue) form a house, with one shared channel in amber. The bundled `brand/` icons for light and dark themes are replaced; no DMX or patch behaviour changed. Update the integration and restart Home Assistant to load the new icons. The source SVGs are in `docs/branding/`.

## Update to 0.6.4

Adds the house + DMX logo, with standard and high-resolution icons for light and dark themes. Update the integration and restart Home Assistant to load the bundled brand images. Home Assistant 2026.3+ supports local integration icons; Marketplace in Home Assistant 2026.11+ supports these icons too. Older HACS versions may still show a placeholder because they use the old icon CDN ([upstream issue](https://github.com/hacs/integration/issues/5171)).

## Changes in 0.6.3

The integration is now named **HA DMX Link**. Repository: [TianyiFanggg/ha-dmx-link](https://github.com/TianyiFanggg/ha-dmx-link). Update the installed integration and restart Home Assistant to see the new name. Existing fixture books, profiles, patches, entity IDs, and panel URLs are preserved; the internal domain and installation folder remain `artnet_light_patch`. Default integration titles update automatically; custom titles are kept.

The Add lights dialog now uses Home Assistant's native target selector, including entities, devices, areas, floors, labels, and exclusions. HA resolves the selected targets to individual lights when you add them; existing fixtures are skipped. Light groups remain a single entity. In the same dialog, choose the mode/profile, universe, start address, gap, and allocation method. Review or edit each light’s parameter channels, then select **Patch** to add the configured lights to the draft. **Save patches** remains the step that persists and activates changes. The fixture table shows a read-only patch status instead of a Patched checkbox. The per-fixture light binding also uses HA's native entity selector. Refresh the browser after updating.

## Install on Home Assistant Green

1. Extract the ZIP. Open the Home Assistant configuration directory (`/config`) using Samba Share or your existing file access method.
2. Copy `custom_components/artnet_light_patch` to `/config/custom_components/artnet_light_patch`. Confirm that `manifest.json` is directly inside that folder.
3. Restart Home Assistant. Go to **Settings → Devices & services → Add integration** and search for **HA DMX Link**.
4. Open **HA DMX Link** in the sidebar as an administrator. Select **Add lights**, choose the existing lights or light groups, select a mode/profile, and configure the DMX channels in the same dialog. Select **Patch**, review the resulting preview, and select **Save patches**. Connection and rate settings remain under **Configure → Receiver settings**.
5. Set the sender's Art-Net destination to the Green's LAN IPv4 address on UDP port `6454`. Enter the destination manually to use unicast. Senders that require Art-Net discovery need `ArtPollReply` support.
6. Open the **HA DMX Link** device in Home Assistant. When **Art-Net Signal** shows a connection, turn on **Art-Net Enable**. For your first test, start with one light or one independent light group.

To import patches from an earlier integration, go to **Settings → Devices & services** and disable the old entry from its three-dot menu to free UDP port 6454. Add **HA DMX Link** and choose the previous entry under **Import previous patches**. The importer converts legacy addresses to individual parameter assignments. Each integration entry stores its own settings.

## Manage versions with GitHub

The built-in Marketplace requires a **public** GitHub repository; its GitHub connection cannot read private repositories. For a public repository, open **Settings → Marketplace → Add from link** and enter its URL. A private repository needs an authenticated download or Git checkout on the HA host, followed by copying its integration directory into `/config/custom_components/artnet_light_patch` and restarting HA. The repository can stay private with that installation method. Home Assistant stores the fixture book and patches in its config entry, separately from downloaded code.

## Fixture and Patch Manager (0.6.0)

**HA DMX Link** separates three things:

- **Fixture:** a stable Fixture ID, an optional display name, and one Home Assistant light or light-group entity. Changing an address keeps this identity. Each entity can be bound once.
- **Profile:** a reusable personality defining supported parameters and their relative offsets. Built-in profiles are listed below. Create or edit custom layouts under **Profile library**. Editing a custom profile updates every fixture using it, with a preview before saving.
- **Patch:** the fixture's universe, start address, and optional absolute parameter overrides. The normal address is `start + offset - 1`. **Unpatch selected** keeps fixtures and profiles in the book while removing their DMX output bindings.

| Built-in profile | Footprint | Relative offsets |
|---|---:|---|
| Dimmer | 1 | 1 Dimmer |
| Dimmer + CCT | 2 | 1 Dimmer, 2 CCT |
| Dimmer + HSL | 4 | 1 Dimmer, 2 H, 3 S, 4 L |
| Dimmer + CCT / HSL | 6 | 1 Dimmer, 2 Color Mode, 3 CCT, 4 H, 5 S, 6 L |
| CCT only | 1 | 1 CCT |
| HSL only | 3 | 1 H, 2 S, 3 L |

For example, three **Dimmer + HSL** fixtures patched from U0 CH1 use CH1–4, CH5–8, and CH9–12. Moving the second fixture to CH21 moves its parameters to CH21–24. Its Fixture ID and HA entity stay the same.

### Allocation and shared channels

The Add lights dialog can configure multiple lights at once. Choose the allocation and edit the resulting per-light parameter channels before selecting **Patch**. To repatch existing fixtures, select them in the table and choose **Auto-patch selected**. Sequential allocation follows Fixture-ID order, skips occupied channels, supports an address gap, and moves a whole fixture to the next universe when it cannot fit before CH512. **Linked · same start address** deliberately patches selected fixtures to the same block.

**Edit channels** provides absolute overrides for individual parameters. Set three fixtures' Dimmer overrides to CH1 to control all three from one fader while retaining separate CCT or HSL addresses. Use 0 in the override dialog to inherit the profile's relative address. Parameters on the same fixture must use distinct addresses.

The **Universe map** displays all 512 slots: blue for an assigned channel, amber for multiple fixtures sharing the same parameter, and red for different parameters sharing a slot. Select a slot to see every Fixture ID and parameter using it. Shared channels are legal; new or changed sharing must be acknowledged in Preview before saving. Existing sharing does not require repeated acknowledgement.

### Preview, save, and migration

All edits are drafts until **Save patches**. Preview shows the saved and proposed bindings, effective parameter addresses, shared slots, and capability warnings. A single save persists the complete fixture book and updates the receiver through the existing HA options listener. Another editor's save causes a revision conflict instead of overwriting it. An unsaved browser draft is retained for the current tab session.

Existing 0.4.x / 0.5.x patches are read into fixtures automatically. Sparse layouts become reusable imported profiles; their exact universes, absolute addresses, shared slots, and decoding remain intact. Migration is persisted on the first save. Removing or replacing the integration's code does not replace its HA-stored options.

- **Universe and address:** Art-Net universes are zero-based (0–32767); DMX addresses are 1–512. Check the transmitted universe when a sender labels its first universe as 1.
- **CCT / HSL:** Color Mode is required only when a profile contains both CCT and HSL. 0–127 selects CCT, 128–255 selects HSL. HSL-only profiles have no mode selector. H, S, and L must be assigned together. RGB is not a patch profile.
- **Capabilities:** offline or missing entities remain in the fixture book and can be repatched. Preview warns when availability, brightness, color, or the Kelvin range cannot be verified. A color-only fixture takes effect once its light is on.
- **Light groups:** bind either a group or its individual members to avoid overlapping HA control of the same physical lights. An entity ID can be rebound in the fixture table.
- **Receiver settings:** optionally restrict the sender's IPv4 address. With it blank, the first sender wins until three seconds without a valid frame. The output limit remains 1–10 regular updates per light per second; turn-off commands take priority.

The separation of fixture identity, profile footprint, start address, batch allocation, and deliberate linked addresses follows workflows documented by [QLC+](https://docs.qlcplus.org/v4/fixture-manager/add-edit-fixtures) and [MagicQ](https://docs.chamsys.co.uk/magicq/manual/patching.html), adapted to virtual fixtures driving Home Assistant entities.

## HSL mode

H, S, and L accept DMX values from `0` to `255`. Hue spans a full turn. Values `0` and `255` are red, `85` is green, and `170` is blue. Saturation and Lightness each map to a `0–100%` range.

A Lightness value around `127–128` is suitable for testing saturated colors. At `255`, the color is white. A value of `0` turns the light off when HSL is the only color mode or Dimmer is unassigned. When a Dimmer channel is assigned, it sets brightness directly. With only H/S/L patched, the integration converts HSL to Home Assistant hue, saturation, and brightness. For the color light group in the example, send `61=255 62=0 63=255 64=127` to test red at full brightness.

## Live controls and troubleshooting

### Live monitor

After updating to 0.6.1 and restarting Home Assistant, open **HA DMX Link Monitor** in the sidebar as an administrator. The page streams a snapshot every 0.5 seconds while it is open. Select a light to inspect its assigned channel values, missing frame slots, selected CCT/HSL mode, decoded service data, actual commands, and HA-reported state. Search by the light's name or entity ID.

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

## License

[MIT](LICENSE), copyright 2026 Tianyi Fang.

## Art-Net acknowledgement

Art-Net™ Designed by and Copyright Artistic Licence Engineering Ltd

[Art-Net protocol and usage conditions](https://art-net.org.uk/).
