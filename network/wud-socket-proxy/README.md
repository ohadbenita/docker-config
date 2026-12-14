# Synology WUD Docker access

This project exposes the Synology Docker API to the dedicated WUD instance on
the Beelink. The socket proxy is reachable only through the TLS gateway on
`172.16.0.9:2376`; the gateway requires a client certificate. Do not publish
port `2375` or mount the Docker socket into WUD directly.

The TLS files are provisioned outside Git:

- Synology gateway: `/volume1/Media/SmartHome/Config/wud-synology/tls/`
- Beelink WUD client: `/opt/stacks/admin/secrets/synology-wud/`

The CA certificate is shared with both hosts. The server certificate and key
stay on the Synology; the client certificate and key stay on the Beelink. Keep
the CA private key offline and rotate the certificates before they expire.

The WUD instance at `192.168.1.167:3004` watches only the two Cloudflare Tunnel
container names. It checks the primary at 03:00 and the replica at 03:15 in
`Asia/Jerusalem`, with digest watching enabled for the mutable `latest` tag.
The stagger lets one tunnel replica stay up while the other is recreated.
