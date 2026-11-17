#!/usr/bin/env bash
#
# Copy firmware to backend firmware directory
#
set -euo pipefail

src="build/esp32-tags.bin"
dest_dir="../shelfbackend/firmware"

version="$(
    strings "$src" |
    grep -Eio '[0-9]{8}-[0-9]{6}-[0-9a-f]{7,40}(-dirty)?' |
    head -n 1
)"

if [[ -z "$version" ]]; then
    echo "Error: no firmware version string found in $src" >&2
    exit 1
fi

dest="$dest_dir/esp32-tags-${version}.bin"

mkdir -p "$dest_dir"
cp "$src" "$dest"

echo "Copied $src to $dest"

scp "$dest" hellman:data/bambootags/firmware/esp32-tags-${version}.bin

echo "Copied esp32-tags-${version}.bin to Hellman"
