# Fuse Box V3

A home hub. One always-on box with a touchscreen board that runs the house: Home Assistant for devices and automations, Frigate for cameras, the family calendar, the assistant's updates, thermostat, lights, sensors, and the house alarm, all on one screen in the room.

V3 is not a security product and it is not a phone or PC protection system. It is the household's central panel, built and run in a real house, on a dedicated home server with a companion AI server on the same network.

## What the hub runs

**Home Assistant.** The device and automation back end. Zigbee devices pair to a Sonoff coordinator and run on a local mesh: lights, plugs, buttons, remotes, door and presence sensors, and water leak sensors. No WiFi bulbs and no vendor cloud in the control path.

**Frigate.** The camera system. Cameras record and detect locally on the companion server. Person events reach the board as popups, gated by a movement rule: a tracked person must actually travel before an alert fires, which ended the false positives from furniture being read as people. Recognized faces are labeled. Person alert emails follow an away/home rule: away, all cameras alert; home, only the perimeter camera does.

**Calendar.** The family calendar lives on the board, behind the unlock PIN. Events, the day's schedule, and reminders are readable at a glance in the room where the family actually is.

**Assistant updates.** The board mirrors what the household assistant sends in chat: updates, briefings, and open work land as cards and in a TASKS panel, so the state of things is visible without opening a phone. A COMMS panel holds incoming email and messages with finished draft replies. The owner taps SEND REPLY, EDIT, or DELETE. Nothing is ever sent from the board without that tap.

**Thermostat.** Heating and cooling control on the board. Setpoint writes go through a Smart Life cloud bridge in Fahrenheit and are verified at the unit itself, not just accepted by the API.

**Email and music.** A full email app on the board, with a Draft It button: the assistant writes the draft, the owner approves the send. Music control drives the Spotify session on whatever device already holds it and shows the true playing device. It never transfers playback to another speaker unprompted.

## Home control on the board

- **Lights** with on/off, brightness, warmth, and color, renamed on the board.
- **Buttons and remotes** assignable per press: single, double, and long press each get their own job, including ramp dimming and toggling between color and a chosen white temperature.
- **Sensors** in their own section: door and window, presence, and water leak, with battery shown on the device tile.
- **Add Device** pairing panel, which holds its snapshot of newly joined devices for ten minutes so a device that just paired stays visible.
- **Automations** as plain WHEN/DO rules: a sensor event or a time triggers a light or plug, with an optional off timer of 1 to 30 minutes. Camera person sensors can be triggers.
- **Door announcements.** Each door sensor has its own settings for opening and closing: off, a chime, or spoken custom words, with a test button per row. The voice is created once and saved, so announcements are instant and identical every time.
- **Water leak alerts.** A wet leak sensor makes the box speak its warning, sound the siren, and show a red banner naming the sensor, repeating every 12 seconds until dry, whether the alarm is armed or not.

## The alarm

The alarm is state-based: a watched sensor that is on while armed trips it, including one that was already on at arm time.

- **Two watch lists, no zones:** Away and Home, each with its own sensors.
- **Away:** 30 second entry delay, 90 second exit delay, an amber countdown banner while arming, entry beeps every 2 seconds.
- **Home:** no delays, instant trip.
- **Entry locks the whole screen** behind a disarm PIN pad with no cancel. Only the disarm PIN disarms. The board unlock PIN and the alarm disarm PIN are two different PINs, and each does only its own job.
- **Siren** through the board's Spotify speaker and the house Echo. Disarming stops it.

## Voice

Room satellites built on ESP32 feed a voice stack on the companion server: local wake word, local transcription, and a local voice, with local fallbacks. The satellites sit on their own network segment and talk to one destination, the voice server.

## The board itself

- Boots locked. A PIN opens the dashboard.
- One modal at a time, enforced by the server: opening any overlay closes the others.
- Weather on the board, with a falling snow effect when the weather says snow.
- The box serves its own connectors for music, calendar, and inbox.

## Security around the hub

- A Wazuh SIEM on the companion server collects and correlates logs from the servers, the router, and the DNS platform, and pushes critical alerts to the owner's phone.
- One-button isolation severs non-mandatory cloud connections while everything local keeps working.
- All inbound access to the house is via a Cloudflare Tunnel. The box reaches the assistant over WireGuard: see `docs/connect-to-muse-wireguard.md`.
- Box updates are signed and verified before they install (see `updater/`).

## Layout

| Path | What it is |
| --- | --- |
| `cosmo-ui/` | The board: server, kiosk page, feeders, configuration |
| `cosmo-listener/` | The voice loop on the box |
| `cosmo-osk/` | The system on-screen keyboard |
| `android/` | Android apps on the box and the app shop catalog sync |
| `gateway/` | The owner's relay service for cloud access and update delivery |
| `updater/` | The signed, self-rolling-back updater and its systemd timer |
| `tools/` | Release tooling |
| `docs/` | Notes, including the WireGuard connection guide |
| `usr/`, `etc/`, `.config/` | Install tree: kiosk session and systemd units |
| `PUBLIC_RELEASE_NOTES.md` | What was removed from this public clone, and what to replace with your own values |

## Configuration and secrets

No secrets are in this repo. Credentials are read from files on the box at runtime and are never committed. Configuration files here keep their structure and key names with placeholder values. See `PUBLIC_RELEASE_NOTES.md` and `.env.example`.

## Direction

V3 stays on its current server hardware. Future editions are planned on Raspberry Pi 5, with an ESP32 voice satellite in each room.

## License

Apache License, Version 2.0. See [LICENSE](LICENSE).

(C) 2026 The Fuse Box Project
