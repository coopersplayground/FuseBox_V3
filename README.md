# Fuse Box V3

An always-on home hub with a touchscreen board, built and run in a real house. The board is the family's one screen for messages, tasks, music, cameras, lights, sensors, and the house alarm, and it talks to the household assistant, Cosmo. Everything consequential waits for the owner's tap. Nothing sends, posts, or changes a setting on its own.

V3 runs on a dedicated home server, with a companion AI server on the same network for voice, cameras, and security monitoring. Earlier versions were built for a hackathon on different hardware with a different feature set. This version supersedes them: what is described here is what is running.

## The board

- **Boots locked.** A PIN opens the dashboard. The alarm has its own separate disarm PIN. Neither PIN is stored in this repository, in plain text, or anywhere off the box.
- **Card stream.** Updates from the assistant appear as cards on the board, mirroring what the assistant sends in chat, so the house state is readable at a glance.
- **Tasks panel.** Open work sits in a TASKS panel, visible until it is done.
- **Communications panel.** Incoming email and messages that need a reply land in a COMMS panel with a finished draft attached. The owner reads the draft and taps SEND REPLY, EDIT, or DELETE. The board never sends on its own, and a deleted card deletes only the card, never the source message.
- **Email app.** A full email client on the board with a Draft It button: the assistant writes the draft, the owner approves the send.
- **One modal at a time.** Opening any overlay closes the others, enforced by the server, so the screen always shows one active thing.

## Music, calendar, and inbox

The box serves its own connectors for Spotify, calendar, and inbox. Music control drives the Spotify session on whatever device already holds it and shows the true playing device. It never transfers or hijacks playback to another speaker unprompted.

## Home control

Home control runs on a local Zigbee mesh through Home Assistant (ZHA), coordinated by a Sonoff dongle on the companion server. No WiFi bulbs and no vendor cloud in the control path.

- **Lights** with on/off, brightness, warmth, and color, renamed on the board.
- **Buttons and remotes** are assignable per press: single, double, and long press each get their own job, including ramp dimming and toggling between color and a chosen white temperature.
- **Sensors** get their own board section: door and window, presence, and water leak sensors, with battery shown on the device tile.
- **Add Device** panel for pairing, which holds its snapshot of newly joined devices for ten minutes so a device that just paired cannot be hidden by re-tapping.

## Automations

Plain WHEN/DO rules written on the board: a sensor event or a time triggers a light or plug on, off, or toggled, with an optional off timer of 1 to 30 minutes. Camera person sensors can be triggers.

## The alarm

The alarm is state-based: a watched sensor that is on while the system is armed trips it, including a sensor that was already on when arming happened.

- **Two watch lists, no zones.** Away and Home each hold their own sensor list.
- **Away:** 30 second entry delay, 90 second exit delay. Arming shows an amber countdown banner. Entry beeps sound every 2 seconds.
- **Home:** no delays, instant trip.
- **Entry locks the screen.** When the entry delay starts, the whole board locks behind a disarm PIN pad with no cancel. Only the correct disarm PIN disarms. The dashboard unlock PIN does not disarm, and the disarm PIN does not open the dashboard.
- **Siren** plays through the board's Spotify speaker and the house Echo. Disarming stops the siren.
- The alarm is independent of the water leak alert below, which is always on.

## Sensor voices and leak alerts

- **Door announcements.** Each door sensor carries its own settings: when it opens and when it closes, each set to off, a chime, or spoken words, with custom text per direction and a test button per row. The spoken voice is created once and saved (CREATE VOICE). Announcements play the saved recording, so they are instant and identical every time.
- **Water leak.** A leak sensor reading wet makes the box speak its warning ("WATER LEAKING, WATER LEAKING"), sound the siren, and show a red banner naming the sensor, repeating every 12 seconds until the sensor is dry. This works whether the alarm is armed or not.

## Cameras

Camera person events can raise a popup on the board, gated by a movement rule: the person's tracked box must actually travel before the alert fires, which removed the false positives from furniture and racks being read as people. Recognized faces are labeled by name. The same movement gate feeds the person alert emails, which follow an away/home rule: away, all cameras alert; home, only the perimeter camera does.

## Thermostat

Thermostat control writes the setpoint through a Smart Life cloud bridge, in Fahrenheit, and the write is verified at the unit itself, not just accepted by the API.

## Voice

Voice runs on the companion server: local wake word, local transcription, and a local voice as the primary speech, with local fallbacks. Room satellites built on ESP32 feed the same stack, one per room. Talking to the assistant is the assistant itself: there is no separate voice front-end model in the path.

## Security and monitoring

- A Wazuh SIEM on the companion server collects and correlates logs from the servers, the router, and the DNS platform, and pushes critical alerts to the owner's phone.
- The house has a one-button isolation control: it severs non-mandatory cloud connections while everything local keeps working.
- All inbound access to the house is via a Cloudflare Tunnel. The box connects to the assistant over WireGuard; see `docs/connect-to-muse-wireguard.md`.
- Updates to the box are signed and verified before they install (see `updater/`).

## Layout

| Path | What it is |
| --- | --- |
| `cosmo-ui/` | The board: server, kiosk page, feeders, configuration |
| `cosmo-listener/` | The voice loop on the box: listener, speech, board driver, status tool |
| `cosmo-osk/` | The system on-screen keyboard |
| `cosmo-hid/` | Hardware input transports (USB gadget and ESP32) |
| `android/` | Android apps on the box and the app shop catalog sync |
| `gateway/` | The owner's relay service for cloud access and update delivery |
| `updater/` | The signed, self-rolling-back updater and its systemd timer |
| `guardian/` | Call audio tooling retained from the V2 line |
| `tools/` | Release tooling |
| `docs/` | Notes, including the WireGuard connection guide |
| `usr/`, `etc/`, `.config/` | Install tree: kiosk session and systemd units |
| `PUBLIC_RELEASE_NOTES.md` | What was removed from this public clone, and what to replace with your own values |

## Configuration and secrets

No secrets are in this repo. The code reads credentials from files on the box at runtime, and those files are not committed. Configuration files in this clone keep their structure and key names with placeholder values. See `PUBLIC_RELEASE_NOTES.md` for the full list of substitutions and `.env.example` for the one key a self-hosted box can supply directly.

## Direction

V3 stays on its current server hardware. Future editions are planned on Raspberry Pi 5, with ESP32 voice satellites in each room feeding the same voice stack.

## License

Apache License, Version 2.0. See [LICENSE](LICENSE).

(C) 2026 The Fuse Box Project
