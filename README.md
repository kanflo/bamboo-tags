<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/logo-white.svg">
    <img src="docs/logo/logo-green.svg" alt="Bamboo Tags" width="480">
  </picture>
</p>

# Bamboo Tags for your AMS equipped Bambu Lab printer

**[www.bambootags.com](https://www.bambootags.com)**

The RFID tags on the Bambu Lab filament is a great idea but the filament is a tad bit pricy isn't it?

For obvious reasons, Bambu Lab will never disclose the format and encryption used on their tags for us to create our own (the reason is spelled "business model"). While there have been efforts in decoding the tags, a home made tag could easily be killed with the next firmware upgrade.

Luckily, the AMS can be configured using Bambu Studio which means that this door (probably) never will be closed. That door means that we can create an eco system with our own tags and tag readers (in an open format :smirk:). My end game is placing the tag readers inside the AMS. Given time constraints I opted for placing them outside of the AMS, on the shelf where I place the empty filament boxes. Putting RFID tags on the boxes and placing the boxes in the same order as the filament is placed inside the AMS provides all the information we need to configure the AMS with the correct filament type and color.

## The shelf

![The assembled shelf](docs/bambootags-3.png)

The shelf has five arms. The four from the left have a green and a red LED each, one pair per AMS slot, with light guides out to the tip of the arm. Behind the back panel, a tag reader stands up behind each slot. See [Building the shelf](#building-the-shelf) for how it is put together.

| Inside the shelf | The electronics |
| --- | --- |
| ![The shelf PCB and tag readers in the printed parts](docs/bambootags-2.png) | ![The shelf PCB with the ESP32-S3 board and four tag readers](docs/bambootags-1.png) |
| The shelf PCB runs along the back and out along each arm to the LEDs, held by the 3D printed parts. | The YD-ESP32-S3 board in the middle and the four MFRC522 tag readers, one per slot. |

## The web app

![The shelf overview in the web app: four slots with their filament and how much is left](docs/web/shelf.png)

The start page shows the filament in each slot, with a ring for how much is left of the roll. The pencil opens the tag editor.

| Tag editor | Filament list | Settings |
| --- | --- | --- |
| ![Editing the tag in slot 1](docs/web/tag-editor.png) | ![The filament list with maker, type and weight](docs/web/filaments.png) | ![The shelf, printer and Bambu Cloud settings](docs/web/settings.png) |
| Type, maker, color, temperatures and K factors, written to the tag by the shelf. | All tagged rolls, with what is left of them and the slot they are in. | The shelf's address, name and firmware updates, the printer and Bambu Cloud. |

## Shopping list

- A YD-ESP32-S3 board, which plugs into the shelf PCB through the adapter in `hw/filament-shelf-yd-esp32-s3/`. It is also sold as [ESP32-S3-WROOM-1-N16R8](https://www.amazon.se/s?k=ESP32-S3-WROOM-1-N16R8), the name of its module: get the variant with 2x22 pins and two USB-C connectors, see [the ESP32-S3 board](docs/esp32/README.md).
- 4x [MFRC522 NFC tag readers](https://www.amazon.se/s?k=arduino+rfid+mfrc522+spi) and a bunch of [NTAG213 NFC tags](https://www.amazon.se/s?k=NTAG213) (Amazon links, no affiliation).
- The parts for the shelf PCB and the ESP32 adapter board, see the [BOM](hw/filament-shelf/bom.md).
- 4x [acrylic rods](https://www.amazon.se/dp/B0DL59BF82), 3 mm x 30 cm, the light guides of the LEDs (Amazon link, no affiliation).
- A board for the shelf itself, for example MDF, 242 x 402 mm.
- The 3D printed parts, see [Building the shelf](#building-the-shelf).
- Screws:

  | Screw | Quantity | Fastens |
  | --- | --- | --- |
  | M3x6 | 2 | The PCB to the PCB base |
  | M3x10 | 8 | The light guide clamps |
  | M3x12, self-tapping | 8 | The PCB base to the board |
  | M3x16 | 8 | The cover to the PCB base |

- The two PCBs, ready to order from a PCB maker: the [shelf PCB gerbers](hw/filament-shelf/gerbers/filament-shelf-gerbers-v1.zip) and the [ESP32 adapter gerbers](hw/filament-shelf-yd-esp32-s3/gerbers/filament-shelf-yd-esp32-s3-gerbers-v1.zip).
- A computer on the same network as the printer to run the backend: a Raspberry Pi or an Ubuntu PC, where it runs as systemd services (see [system/](system/README.md)), or a Windows computer or Mac, which run the portable version (see [Windows](portable/windows/README.md) and [macOS](portable/macos/README.md)). The AMS slots are only synced while it runs.

## Building the shelf

The shelf is a board cut to shape, with the 3D printed parts screwed on top of it: the PCB base, which holds the shelf PCB and the light guides, and the cover.

[Bamboo Tags.3mf](mech/Bamboo%20Tags.3mf) has all the parts, on five plates for a Bambu Lab P1S. Open it in Bambu Studio:

| Plate | Parts |
| --- | --- |
| PCB Base Left, PCB Base Right | The PCB base, in two halves |
| Cover Left, Cover Right | The cover, in two halves |
| Light Guide Clamps | 4 inner and 4 outer clamps, one of each per arm with LEDs |

The [drill guide](mech/Shelf%20Drill%20Guide.pdf) shows the shape of the board, where to drill and which screw goes where:

[![The drill guide: the outline of the board with its five arms, and colored dots for the screws](docs/drill-guide.png)](mech/Shelf%20Drill%20Guide.pdf)

1. Print the drill guide on A3 paper, at actual size (100 %, not "fit to page").
2. Cut the board to the outline of the guide, with the small cut for the power cable at the back.
3. Tape the guide on top of the board and make a dimple with an awl in the center of each **white** circle. Remove the guide and drill the eight holes with a 2.5 mm drill. The colored dots are not drilled, those screws go into the printed parts.
4. Fasten the PCB base to the board with the self-tapping M3x12 screws (white).
5. Fasten the shelf PCB to the PCB base with the M3x6 screws (yellow).
6. Cut the acrylic rods into eight light guides, two from each rod. Lay them in the grooves of the PCB base, from the LEDs to the tips of the arms, and fasten them with the clamps and the M3x10 screws (red). The fifth arm has no LEDs and no light guides.

   > **Note:** The distance from the LED to the outside of the cover's tip is about 155 mm. The exact length depends on how the LEDs are soldered, so measure on your shelf before you cut. Two pieces from a 30 cm rod are just under 150 mm each: place them flush with the tip and leave the small gap at the LED.

7. Plug in the tag readers and the ESP32 board, then fasten the cover with the M3x16 screws (green).

## Theory of operation

Place the tag on the side of the box that faces the back panel of the shelf, about 35 mm from the bottom of the box. That puts it in front of the tag reader.

When you put a roll of filament in the AMS and its tagged box in the matching slot on the shelf, the shelf reads the tag and sends it to the backend. The backend sets up the AMS slot with the filament type and color. When that is done, it tells the shelf, which shows the slot as synced on its LED.

If a tag is blank, you can write it from the web app with the filament in the box: maker, type, color, temperatures, K factor and, for a fresh roll, its weight.

## System design

The system has two parts.

**The shelf** (`esp32-tags/`) is ESP-IDF firmware for the ESP32-S3. It reads the four tag readers, drives the slot LEDs and has a small REST API for the backend: writing tags, LEDs, identify, rename, restart and over-the-air (OTA) firmware updates. It only installs updates signed with the same key as the firmware it runs, see [Signed firmware](esp32-tags/README.md#signed-firmware). You set up its WiFi from your phone with the ESP SoftAP Prov app. It sends its log over UDP to the backend host.

**The backend** (`shelfbackend/`) is a set of Python services that run as systemd units, for example on a Raspberry Pi:

| Service | What it does |
| --- | --- |
| `backend` | Keeper of all state, the filament database. The other services connect to it. |
| `rest` | The REST API the shelf calls. It also serves the firmware for OTA updates. |
| `printer` | Talks to the Bambu printer (MQTT, Bambu Cloud) and syncs the AMS slots. |
| `web` | The web app ([NiceGUI](https://nicegui.io)) on port 8080. Works on phones and desktops: slots, writing tags, the filament list and settings. |
| `shelflog` | Receives the shelf's log and writes it to the systemd journal. |
| `snitch` | Optional debug tool that logs a copy of every message. |

The services talk to the backend over TCP. The web app gets pushed updates, so it shows the shelf state live in every open browser.

## Getting started

1. Install the firmware on the shelf over USB (see [Installing on a new shelf](esp32-tags/README.md#installing-on-a-new-shelf)) and set up its WiFi with the ESP SoftAP Prov app. To build the firmware yourself you need a signing key first, see [Signed firmware](esp32-tags/README.md#signed-firmware).
2. On the backend host, from the top of the repo:

   ```
   make deps
   make venv
   make install
   ```

3. Edit `/etc/bambootags/bambootags.conf`, then start the services:

   ```
   make start
   ```

4. Open `http://<host>:8080`. In Settings, set the printer and log in to Bambu Cloud. The backend finds the shelf by itself if it is the only one on your network. Otherwise set the shelf address, `bambootags-xxxxxx.local` with the name of its setup hotspot (see [WiFi setup](esp32-tags/README.md#wifi-setup)).

To run the backend on a Windows computer or a Mac instead, see [portable/windows/README.md](portable/windows/README.md) or [portable/macos/README.md](portable/macos/README.md).

`make venv` also fetches pybambu, the ha-bambulab submodule. [system/README.md](system/README.md) has the details. `make help` lists all the targets, including `make viewlog`, `make shelflog` and `make alllog` for the logs.

`make test` runs the backend tests in `shelfbackend/tests/` with pytest. It makes a venv of its own, `shelfbackend/venvtest`, on first use, so the services don't get pytest. It needs Python 3.10 or later; on a system whose `python3` is older, give another with `make test PYTHON=python3.12`. [shelfbackend/tests/README.md](shelfbackend/tests/README.md) has more, including how to run single tests.

## Upgrading the shelf

The backend downloads new shelf firmware from the [official releases](https://github.com/kanflo/bamboo-tags/releases) by itself, it looks for it every 6 hours. When there is a newer version than the one the shelf runs, the web app shows a red dot on Settings. Nothing is installed until you choose to: click **Firmware version** in Settings, and the ESP32 in the shelf is upgraded over WiFi. See [Updating over the air](esp32-tags/README.md#updating-over-the-air) for the details.

> [!NOTE]
> A shelf only installs firmware signed with the same key as the firmware it runs. If you built the firmware yourself, with your own key, the official releases cannot be installed over WiFi. Flash one over USB to switch to them, or set `source = local` under `[firmware]` in the config file to only be offered your own builds. See [Signed firmware](esp32-tags/README.md#signed-firmware).

## Repository layout

| Folder | Contents |
| --- | --- |
| `esp32-tags/` | Shelf firmware (ESP-IDF, ESP32-S3) |
| `shelfbackend/` | The backend services and the web app (`webapp/`). The printer library pybambu comes from [ha-bambulab](https://github.com/greghesp/ha-bambulab), a submodule in `shelfbackend/ha-bambulab/` |
| `system/` | systemd units, polkit rule and the sample config |
| `portable/` | Build files of the portable version of the backend, for Windows and macOS |
| `hw/` | KiCad designs of the shelf PCB and the ESP32-S3 adapter |
| `mech/` | The 3D printable parts and a drill guide for the shelf, see [Building the shelf](#building-the-shelf) |
| `docs/` | Design notes and datasheets |
