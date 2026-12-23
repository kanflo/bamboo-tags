#!/usr/bin/env bash
#
# Copy firmware to backend firmware directory, and make the image for flashing a shelf over USB
#
#   ./release.sh                Only the local copies, in ../shelfbackend/data/firmware and release/
#   ./release.sh --upload TAG   Also attach the firmware to the draft GitHub release of TAG, eg. v1.0.0
#
# --upload needs the GitHub CLI, gh, logged in (gh auth login), and the GitHub repository in
# GH_REPO, eg. GH_REPO=owner/bamboo-tags. See ../RELEASING.md.
#
set -euo pipefail

tag=""
if [[ $# -gt 0 ]]; then
    if [[ "$1" != "--upload" || $# -ne 2 ]]; then
        echo "Usage: $0 [--upload TAG]" >&2
        exit 1
    fi
    tag="$2"
    if ! command -v gh >/dev/null; then
        echo "Error: --upload needs the GitHub CLI, gh" >&2
        exit 1
    fi
    if [[ -z "${GH_REPO:-}" ]]; then
        echo "Error: set GH_REPO to the GitHub repository, eg. GH_REPO=owner/bamboo-tags" >&2
        exit 1
    fi
fi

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

if [[ -n "$tag" ]]; then
    # A release is built from a commit, not from changes that were never committed
    if [[ "$version" == *-dirty ]]; then
        echo "Error: $version was built with uncommitted changes, not uploading it" >&2
        exit 1
    fi
    # The draft may already be there, made by the release workflow with the Windows and macOS
    # builds. Its description is the message of the tag: git tag -a v1.0.0 -m "What is new"
    if ! gh release view "$tag" >/dev/null 2>&1; then
        if [[ -z "$(git tag -l "$tag")" ]]; then
            echo "Error: there is no tag $tag here, make it first, see ../RELEASING.md" >&2
            exit 1
        fi
        gh release create "$tag" --draft --verify-tag --title "$tag" \
            --notes "$(git tag -l "$tag" --format='%(contents:subject)%0a%0a%(contents:body)')"
    fi
    gh release upload "$tag" "$release_dir/bambootags-${version}.bin" "$usb_image" "$elf" --clobber
    echo "Attached the firmware to the draft release $tag of $GH_REPO, publish it on GitHub"
fi
