# The ESP32-S3 board

The shelf runs on a YD-ESP32-S3 board by VCC-GND Studio, a clone of Espressif's ESP32-S3-DevKitC-1
with two USB-C connectors. It goes on the adapter board in
[`hw/filament-shelf-yd-esp32-s3/`](../../hw/filament-shelf-yd-esp32-s3/), which plugs into J6 of
the shelf PCB.

![The pinout of the board](yd-esp32-s3-pinout.webp)

## Buying one

The board is often sold by the name of its module, ESP32-S3-WROOM-1-N16R8, eg. on
[Amazon](https://www.amazon.se/s?k=ESP32-S3-WROOM-1-N16R8) (no affiliation), and sometimes called
ESP32-S3-DevKitC-1 as in the picture. Get the variant with 2x22 pins and two USB-C connectors, as
in the picture: the adapter board is made for that pinout. Its pins, as in the footprint on the
adapter board:

| Pins | Row |
| --- | --- |
| 1–22, top to bottom | 3V3, 3V3, RST, GPIO4, 5, 6, 7, 15, 16, 17, 18, 8, 3, 46, 9, 10, 11, 12, 13, 14, 5V0, GND |
| 23–44, bottom to top | GND, GND, GPIO19, 20, 21, 47, 48, 45, 0, 35, 36, 37, 38, 39, 40, 41, 42, 2, 1, 44, 43, GND |

## Do not turn on PSRAM

N16R8 is 16 MB of flash and 8 MB of octal PSRAM. The octal PSRAM shares GPIO35, GPIO36 and GPIO37
inside the module, and the shelf uses them:

| GPIO | Used for |
| --- | --- |
| 35 | Green LED of slot 3 |
| 36 | Chip select of the tag reader of slot 3 |
| 37 | The WiFi clear button |

This works because the firmware does not use the PSRAM, its `sdkconfig` only sets the 16 MB of
flash. Turning on PSRAM (`CONFIG_SPIRAM`) would take these pins from the shelf. A board without
PSRAM, or with quad PSRAM (eg. N8R2), works too.

## The folders here

| Folder | What it is |
| --- | --- |
| `ESP32-S3-DevKitC/` | Espressif's schematics, PCB and pinout of the DevKitC-1 |
| `YD-ESP32-S3/` | VCC-GND Studio's files of the board (a submodule) |
| `YD-ESP32-S3-kicad/` | The KiCad symbol and footprint of the board (a submodule), used by the adapter board |
