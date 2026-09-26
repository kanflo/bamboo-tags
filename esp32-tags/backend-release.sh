#!/usr/bin/env bash
#
# Copy firmware to backend firmware directory
#
set -euo pipefail

src="build/esp32-tags.bin"
dest_dir="../shelfbackend/firmware"

timestamp="$(date -u +%Y%m%d-%H%M%S)"
git_hash="$(git rev-parse --short=7 HEAD)"

dirty_suffix=""
if [[ -n "$(git status --porcelain)" ]]; then
    dirty_suffix="-dirty"
fi

dest="$dest_dir/esp32-tags-${timestamp}-${git_hash}${dirty_suffix}.bin"

mkdir -p "$dest_dir"
cp "$src" "$dest"

echo "Copied $src to $dest"
