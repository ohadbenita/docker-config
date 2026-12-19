# Hotspot Gateway management

Run ./install.sh and then ./update-homepage.sh from a Mac on the home LAN
with SSH access to beelink. The VM needs socat, a password-protected
dashboard on localhost port 8088, and one private IPv4 /24 on ens5.
The listener binds only that interface and address and accepts only
clients in its subnet. HTTP sends credentials and cookies in plaintext.
Use only on a trusted LAN. Never forward this port from the internet.

The proxy binds outbound connections to the LAN IP so the dashboard
does not grant its loopback-only status exemption. All proxied clients
share one source address for login throttling. The Homepage update
checks the UI and requires an unauthenticated status request to return
401 before replacing the original tunnel link.

Keep the VM DHCP lease reserved. If it changes, rerun install.sh and
review the existing Homepage href before updating it. The updater only
replaces the initial localhost URL. To roll back, restore just the tile
href from the timestamped backup under /opt/stacks/uhg-vm on Beelink.
In the guest run sudo systemctl disable --now uhg-lan.service.
The original loopback listener and SSH access remain available.
