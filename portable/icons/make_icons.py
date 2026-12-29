#!/usr/bin/env python3
"""Makes the app icons from the T of the logo (shelfbackend/webapp/static/logo.svg), on macOS:

    python3 portable/icons/make_icons.py

The icons are committed, so that building the apps does not need this. Uses sips to
render the SVGs, with transparent corners, and to scale them, and iconutil for the .icns.

- portable/icons/icon.svg: the icon as drawn, a rounded square with a margin (the macOS icon grid)
- portable/icons/BambooTags.icns: the macOS app
- portable/icons/BambooTags.ico: the Windows exe
- portable/icons/TrayIcon.png: the menu bar item on macOS and the tray icon on Windows. As the web app's
  home screen icon with round corners, without a margin and with a larger T, it is shown very small
- shelfbackend/webapp/static/: the web app's favicon, apple-touch-icon.png for a home screen
  shortcut on iOS and icon-192/512.png for one on Android. iOS and Android round the corners
  themselves, so these fill the whole square.
"""

import re
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ICONS = ROOT / "portable" / "icons"
STATIC = ROOT / "shelfbackend" / "webapp" / "static"
LOGO = STATIC / "logo.svg"

# The web app's green (webapp/widgets.py PRIMARY_COLOR is #3a7d44), lighter at the top
GREEN_TOP = "#4d9a58"
GREEN_BOTTOM = "#2c6535"
# The middle of the T and its leaves in the logo's coordinates, and how much it is scaled for a
# 1024 px icon
T_CENTER = (412.8, 34.4)
T_SCALE = 7.2
T_SCALE_TRAY = 10.5


def t_elements() -> tuple[str, str]:
    """The style and the elements of the T of the logo: its crossbar, stem, nodes and leaves"""
    svg = LOGO.read_text()
    style = re.search(r"<style>.*?</style>", svg, re.S)
    assert style is not None, "No style in the logo"
    elements = [line for line in svg.splitlines()
                if 'x1="382.50"' in line or 'x1="406.50"' in line or 'x1="404.22"' in line
                or "translate(406.50" in line or "translate(423.50" in line]
    assert len(elements) == 10, f"Expected the 10 elements of the T in the logo, found {len(elements)}"
    return style.group(0), "\n".join(elements)


def icon_svg(full_bleed: bool = False, tray: bool = False) -> str:
    """The icon, 1024 px. full_bleed fills the square, tray fills it but for its round corners, else
    a rounded square on the macOS grid."""
    style, elements = t_elements()
    if full_bleed:
        background = '<rect width="1024" height="1024" fill="url(#bg)"/>'
        scale = T_SCALE * 1.1
    elif tray:
        background = '<rect width="1024" height="1024" rx="230" fill="url(#bg)"/>'
        scale = T_SCALE_TRAY
    else:
        background = '<rect x="100" y="100" width="824" height="824" rx="185" fill="url(#bg)"/>'
        scale = T_SCALE
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
<!-- Made by portable/icons/make_icons.py from the T of shelfbackend/webapp/static/logo.svg -->
{style}
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="{GREEN_TOP}"/><stop offset="1" stop-color="{GREEN_BOTTOM}"/>
</linearGradient>
</defs>
{background}
<g transform="translate(512 512) scale({scale}) translate({-T_CENTER[0]} {-T_CENTER[1]})">
{elements}
</g>
</svg>
'''


def render(svg: Path, png: Path):
    """Renders an SVG to a 1024 px PNG, transparent where nothing is drawn"""
    subprocess.run(["sips", "-s", "format", "png", str(svg), "--out", str(png)], check=True, capture_output=True)


def scaled(png: Path, size: int, out: Path):
    subprocess.run(["sips", "-z", str(size), str(size), str(png), "--out", str(out)], check=True, capture_output=True)


def make_icns(png: Path, icns: Path):
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "BambooTags.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            scaled(png, size, iconset / f"icon_{size}x{size}.png")
            scaled(png, size * 2, iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(icns)], check=True)


def make_ico(png: Path, ico: Path):
    """A .ico with PNG images, which Windows Vista and later read"""
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images: list[bytes] = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in sizes:
            out = Path(tmp) / f"{size}.png"
            scaled(png, size, out)
            images.append(out.read_bytes())
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = len(header) + 16 * len(sizes)
    entries = b""
    for size, image in zip(sizes, images):
        # 0 means 256 in the width and height bytes
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    ico.write_bytes(header + entries + b"".join(images))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        rounded_svg = ICONS / "icon.svg"
        rounded_svg.write_text(icon_svg())
        full_svg = Path(tmp) / "icon-full.svg"
        full_svg.write_text(icon_svg(full_bleed=True))
        tray_svg = Path(tmp) / "icon-tray.svg"
        tray_svg.write_text(icon_svg(tray=True))
        rounded = Path(tmp) / "rounded.png"
        full = Path(tmp) / "full.png"
        tray = Path(tmp) / "tray.png"
        render(rounded_svg, rounded)
        render(full_svg, full)
        render(tray_svg, tray)

        make_icns(rounded, ICONS / "BambooTags.icns")
        make_ico(rounded, ICONS / "BambooTags.ico")
        scaled(tray, 256, ICONS / "TrayIcon.png")
        scaled(rounded, 64, STATIC / "favicon.png")
        scaled(full, 180, STATIC / "apple-touch-icon.png")
        scaled(full, 192, STATIC / "icon-192.png")
        scaled(full, 512, STATIC / "icon-512.png")
    print("Made the icons in portable/icons/ and shelfbackend/webapp/static/")


if __name__ == "__main__":
    main()
