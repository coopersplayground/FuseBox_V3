# Connect the box to Muse over WireGuard

The Fuse Box reaches Muse (the assistant service) through a WireGuard tunnel that the box itself dials out. No port is opened on the home network, and no inbound connection to the box is required or accepted. If the tunnel is down, the box keeps running its local functions and queues nothing sensitive: it simply cannot reach the assistant until the tunnel returns.

## How it fits together

- The box is a WireGuard spoke. It initiates and maintains the tunnel to a relay hub the owner controls.
- The relay is the only public endpoint. It accepts the box as a peer by public key and routes tunnel traffic between the box and the assistant.
- All assistant traffic (board feeders, message triage, voice service calls) travels inside the tunnel. Nothing assistant-related crosses the open internet in plain form.
- SSH administration of the box also travels inside the tunnel. There is no public SSH.

## What you need

- WireGuard installed on the box (`wg`, `wg-quick`).
- A relay hub with a public endpoint (a small VPS is enough) running WireGuard.
- One key pair for the box, generated on the box. The private key never leaves the box.
- One tunnel address per box from a private range you control, for example 10.99.0.0/24.

## Setup

1. Generate the box key pair on the box:

   ```
   wg genkey | sudo tee /etc/wireguard/box.key | wg pubkey | sudo tee /etc/wireguard/box.pub
   sudo chmod 600 /etc/wireguard/box.key
   ```

2. Register the box as a peer on the relay, using the box public key and its tunnel address:

   ```
   # on the relay, in /etc/wireguard/wg0.conf
   [Peer]
   PublicKey = <box public key>
   AllowedIPs = 10.99.0.2/32
   ```

3. Configure the box, `/etc/wireguard/wg0.conf`:

   ```
   [Interface]
   PrivateKey = <box private key>
   Address = 10.99.0.2/24

   [Peer]
   PublicKey = <relay public key>
   Endpoint = relay.example.com:51820
   AllowedIPs = 10.99.0.0/24
   PersistentKeepalive = 25
   ```

   AllowedIPs is limited to the tunnel range on purpose: the tunnel carries assistant and administration traffic only, it is not a general internet path. PersistentKeepalive keeps the tunnel open through home NAT, so the assistant can reach the box when it needs to.

4. Bring the tunnel up and enable it at boot:

   ```
   sudo systemctl enable --now wg-quick@wg0
   ```

5. Verify from the box:

   ```
   wg show
   ping 10.99.0.1
   ```

   A recent handshake in `wg show` and a reply from the relay tunnel address mean the link is live.

## Point the box services at the tunnel

- Set the feeder and gateway targets to the assistant's tunnel address, not a public address.
- Restrict the box firewall so the service ports used by the assistant accept traffic from the tunnel interface (wg0) only.
- Administration: SSH by key only, bound to the tunnel address. Password login stays off.

## Failure behavior

- Tunnel down: the board shows the assistant as unreachable, local automations, alarm, and media keep working, and the tunnel reconnects on its own when the path returns (systemd restarts wg-quick, keepalive re-establishes the handshake).
- Relay down: same behavior. The box never falls back to exposing a port or sending assistant traffic outside the tunnel.
- Key compromise: generate a new key pair on the box, replace the public key on the relay, and restart the tunnel. The old peer entry is removed first, so the old key stops working immediately.

## Security notes

- One key pair per box. Never share a peer identity between two boxes.
- The relay sees tunnel metadata (that a box is connected, and traffic volume). It does not need, and should not get, the box's service credentials.
- Keep the relay minimal: WireGuard, SSH by key, and nothing else public.
