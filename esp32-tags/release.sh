#!/usr/bin/env bash
#
# Copy firmware to backend firmware directory, and make the image for flashing a shelf over USB
#
set -euo pipefail

src="build/bambootags.bin"
dest_dir="../shelfbackend/data/firmware"
release_dir="release"
signing_key="keys/signing_key.pem"

# Shelves only install firmware signed with the key of the firmware they run, see
# README.md. Needs espsecure.py, from an ESP-IDF shell.
if ! espsecure.py verify_signature --version 2 --keyfile "$signing_key" "$src"; then
    echo "Error: $src is not signed with $signing_key" >&2
    exit 1
fi

version="$(
    strings "$src" |
    grep -Eio '[0-9]{8}-[0-9]{6}-[0-9a-f]{7,40}(-dirty)?' |
    head -n 1
)"

if [[ -z "$version" ]]; then
    echo "Error: no firmware version string found in $src" >&2
    exit 1
fi

dest="$dest_dir/bambootags-${version}.bin"

mkdir -p "$dest_dir"
cp "$src" "$dest"

echo "Copied $src to $dest"

# One image with the bootloader, partition table, OTA data and firmware, written at 0x0. It is for
# new shelves and for repairs over USB, so it is kept out of the OTA firmware directory. It also
# erases the settings (WiFi, name, backend address), the gaps between the parts are filled with 0xff
mkdir -p "$release_dir"
usb_image="$release_dir/bambootags-${version}-usb.bin"
(cd build && esptool.py --chip esp32s3 merge_bin -o "../$usb_image" @flash_args)
cp "$dest" "$release_dir/"
echo "Made $usb_image"

# The ELF file decodes the backtrace of a crash of this firmware, which the shelf reports from its
# core dump, see "Core dumps" in README.md
elf="$release_dir/bambootags-${version}.elf"
cp build/bambootags.elf "$elf"
echo "Kept $elf"
