# Synology WUD Docker access

This project exposes the Synology Docker API to the central WUD instance on
the Beelink. The socket proxy is reachable only through the TLS gateway on
`172.16.0.9:2376`; the gateway requires a client certificate. Do not publish
port `2375` or mount the Docker socket into WUD directly.

The TLS files are provisioned outside Git:

- Synology gateway: `/volume1/Media/SmartHome/Config/wud-synology/tls/`
- Beelink WUD client: `/opt/stacks/admin/secrets/synology-wud/`

The CA certificate is shared with both hosts. The server certificate and key
stay on the Synology; the client certificate and key stay on the Beelink. Keep
the CA private key offline and rotate the certificates before they expire.

The central WUD instance at `192.168.1.167:3000` watches the Beelink and only
the two Cloudflare Tunnel containers on the Synology. Its mTLS watcher checks
both named tunnels at 03:00 in `Asia/Jerusalem`, with digest watching enabled
for the mutable `latest` tag. Startup and Docker event scans are disabled for
this watcher so tunnel updates are discovered in the overnight window.
