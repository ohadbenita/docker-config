#!/bin/sh
set -eu
cd "$(dirname "$0")"
running=$(docker compose --profile install ps -q pxe)
if [ -n "$running" ]; then
    echo "Stop PXE before replacing the installer." >&2
    exit 1
fi
stage=$(mktemp -d .download.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
(
    cd "$stage"
    base=https://deb.debian.org/debian/dists/trixie
    path=main/installer-amd64/current/images
    fetch() { curl -fsSL --retry 3 "$base/$1" -o "$2"; }
    fetch InRelease InRelease
    gpgv --keyring /usr/share/keyrings/debian-archive-keyring.gpg InRelease
    fetch "$path/SHA256SUMS" SHA256SUMS
    awk -v file="$path/SHA256SUMS" 'length($1)==64 && $3==file {print $1 "  SHA256SUMS"}' InRelease | sha256sum -c -
    fetch "$path/netboot/netboot.tar.gz" netboot.tar.gz
    awk '$2=="./netboot/netboot.tar.gz" {print $1 "  netboot.tar.gz"}' SHA256SUMS | sha256sum -c -
    mkdir tftp
    tar -xzf netboot.tar.gz -C tftp
    for file in bootnetx64.efi grubx64.efi grub/grub.cfg linux initrd.gz; do
        test -s "tftp/debian-installer/amd64/$file"
    done
)
if [ -d tftp ]; then mv tftp "$stage/previous"; fi
mv "$stage/tftp" tftp
