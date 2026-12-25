# Debian 13 network installer on Beelink

Use this stack to boot an interactive amd64 installer over wired UEFI IPv4. It runs only when requested. The install profile is separate from admin and media, and Docker leaves it stopped after a reboot.

## Start an installation

On Beelink, use the deployed copy.

```sh
cd /opt/stacks/debian-pxe
docker compose up -d pxe
docker compose logs -f pxe
```

Naming the service activates its profile. Look for DNS disabled, proxy on 192.168.1.0 and TFTP root /tftp. Ctrl-C exits the log viewer only.

1. Connect the client to the same LAN as Beelink. On the Intel NUC 13 Pro press F10 during startup and select UEFI IPv4 Ethernet. If missing, enable network boot in F2 setup.
2. Choose Install. For the camera server use hostname `printcam`, domain `home.arpa`, SSH server and standard system utilities. Deselect desktop environments. Confirm the target disk before committing partition changes.
3. Boot from the internal disk after installation. Stop PXE when finished.

```sh
cd /opt/stacks/debian-pxe
docker compose --profile install down
docker compose --profile install ps
```

## Network behavior

UniFi supplies leases, gateway and DNS. dnsmasq uses host networking and NET_ADMIN for ProxyDHCP on enp171s0 (UDP 67 and 4011) and TFTP (UDP 69 plus transfer ports). DNS is disabled. There is no address pool or MAC allowlist. Any compatible PXE client on this LAN can receive the installer while active. TFTP has no authentication. Keep secrets out of the served tree and avoid running another PXE responder on this LAN.

If the host changes, check `ip -br addr` and adjust the interface, subnet and both server addresses in pxe.conf. The two service entries cover UEFI architecture codes 7 and 9. A PXE log followed by file transfers indicates that the client selected the server. If there is no request, check the VLAN, wired link and IPv4 boot selection.

## Deploy or refresh

From the repository root on the admin machine, copy only the stack files. Stop PXE first when updating an existing deployment.

```sh
ssh beelink 'mkdir -p /opt/stacks/debian-pxe'
scp beelink/debian-pxe/{compose.yaml,pxe.conf,Dockerfile,.dockerignore,prepare.sh,README.md} beelink:/opt/stacks/debian-pxe/
```

On Debian 13 with Docker Compose, curl, gpgv and debian-archive-keyring installed, run the following for first setup or before a later installation to refresh the installer and image.

```sh
cd /opt/stacks/debian-pxe
./prepare.sh &&
  docker compose build --pull pxe &&
  docker compose run --rm pxe --test
```

The script checks Debian's signed trixie InRelease, the installer checksum list and the netboot archive before replacing the generated tftp directory. Keep custom files elsewhere. If verification fails, check the system clock, archive keyring and mirror availability before retrying. The installer needs Internet access to download packages.

From a second LAN host, test TFTP independently of PXE discovery.

```sh
curl -fS tftp://192.168.1.167/debian-installer/amd64/bootnetx64.efi -o /dev/null
```
