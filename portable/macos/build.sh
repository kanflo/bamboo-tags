#!/bin/bash
# Builds the portable macOS app for this Mac's processor type, see README.md:
#   portable/macos/build.sh
# Another Python than python3.12: PYTHON=/path/to/python3 portable/macos/build.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
build=build/macos
python=$build/venv/bin/python

git submodule update --init shelfbackend/ha-bambulab

if [ ! -x $python ]; then
    if [ -z "${PYTHON:-}" ]; then
        PYTHON=$(command -v python3.12 || uv python find 3.12 2>/dev/null) || {
            echo "Python 3.12 not found, install it or name another with PYTHON="; exit 1; }
    fi
    "$PYTHON" -m venv $build/venv
fi
$python -m pip install --disable-pip-version-check -r shelfbackend/requirements.txt \
    pyinstaller==6.22.3 pyobjc-framework-Cocoa==13.1

version="$(git log -1 --format=%cd --date=format:%Y-%m-%d) $(git log -1 --format=%h)"
# The processor type of the Python, which the app gets
arch=$($python -c "import platform; print(platform.machine())")
BAMBOOTAGS_VERSION=$version $python -m PyInstaller portable/bambootags.spec --noconfirm \
    --distpath dist --workpath $build/work

zip="dist/BambooTags-${version/ /-}-macos-$arch.zip"
rm -f "$zip"
# zip and Finder's Compress do not always keep the links and signature of an app, ditto does
ditto -c -k --keepParent dist/BambooTags.app "$zip"
echo "Built $zip"
