# Shelf firmware

ESP-IDF firmware for the ESP32-S3 in the shelf. It reads the four tag readers,
drives the slot LEDs and has a small REST API for the backend. See the
[top level README](../README.md) for how the shelf fits into the system.

## Connecting the shelf over USB

The shelf runs on a YD-ESP32-S3 board, which has two USB-C connectors side by
side at one end. Use the one next to the small CH343 chip and the TX/RX LEDs:
on the side of the board with the module and the buttons, with the connectors
facing you, it's the **right** one. It goes through a USB-to-serial chip, so it
works whatever state the firmware is in, and it also shows the shelf's log. The
other connector is the ESP32-S3's own USB port.

Use a USB-C cable that carries data, as some cables only charge. Windows and
macOS may need the CH343 driver, which is in `docs/esp32/YD-ESP32-S3/`.

The serial port is usually `COM<n>` on Windows, `/dev/cu.wchusbserial…` or
`/dev/cu.usbmodem…` on macOS and `/dev/ttyACM0` on Linux. In the browser tool
below you pick it from a list.

The board has two buttons next to the module: **RST** (reset) and **BOOT**.
The tools normally put the board in flashing mode by themselves. If they fail
to connect, put it in flashing mode by hand: hold BOOT, press and release RST,
then let go of BOOT. When flashing is done, press RST to start the new
firmware.

## Installing on a new shelf

Each release has a USB image, `bambootags-<version>-usb.bin`, with everything
the shelf needs: the bootloader, the partition table and the firmware.
Connect the shelf as described above and write the image at address `0x0`,
either from the browser with [ESP Tool](https://espressif.github.io/esptool-js/)
(Chrome or Edge) or with esptool:

```bash
esptool.py -p <serial port> write_flash 0x0 bambootags-<version>-usb.bin
```

The USB image erases the settings, so set up WiFi again afterwards. Later
updates go over the air and need no cable.

## Recovery

The USB image also brings back a shelf that is in trouble, for example one
that:

- keeps restarting or never gets its LEDs going, even after the automatic
  rollback to the previous firmware
- can't join the network because of wrong WiFi or backend settings
- refuses every update because the firmware it runs is signed with a key you
  no longer have

Install the USB image of the latest release as for a new shelf. It replaces
the bootloader, the partition table and the firmware, and erases the settings.
The shelf then opens its WiFi setup hotspot, see [WiFi setup](#wifi-setup).

If the shelf still misbehaves, erase the whole flash first and then write the
USB image again:

```bash
esptool.py -p <serial port> erase_flash
```

In ESP Tool, press "Erase Flash" before "Program".

## Building

You need [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/v5.4.4/esp32s3/get-started/)
5.4. Run the commands below in an ESP-IDF shell, in this folder.

The build signs the firmware, so the first time you need a signing key, see
[Create your signing key](#1-create-your-signing-key). Then:

```bash
idf.py build
```

The target (`esp32s3`) and the partition table (`partitions.csv`) are already
set in `sdkconfig`.

## Flashing your own build over USB

Connect the shelf as described in
[Connecting the shelf over USB](#connecting-the-shelf-over-usb) and run:

```bash
idf.py -p <serial port> flash
```

This writes the bootloader, the partition table and the firmware. Settings
such as WiFi, the shelf name and the backend address are kept.

`idf.py -p <serial port> monitor` shows the log. Once the shelf is on the
network, it also sends its log over UDP to the backend host.

## WiFi setup

Each shelf has its own name, `bambootags-xxxxxx`, where `xxxxxx` is the end of
the shelf's MAC address. A shelf without WiFi details opens a WiFi hotspot with
that name. The hotspot is open, with no password.

Install "ESP SoftAP Prov" on your phone and use it to give the shelf your WiFi
details. You can scan a QR code for the shelf, or press "I don't have a QR
code" and pick the hotspot from the list. If scanning the QR code gives a
connection error, use "I don't have a QR code" instead.

Once the shelf is on your network it is reachable as `bambootags-xxxxxx.local`.
A backend without a shelf address looks for shelves on the network, and uses
the shelf if it finds only one, so with a single shelf there is nothing to set.
With more than one, enter the address of yours in the Settings page of the
web app. The backend log lists the shelves it found. If you rename the shelf in the web app, the
address follows the new name, while the setup hotspot keeps the original
name. Shelves with older firmware were all called `bambootags`, and keep that
name until they are renamed or their settings are erased.

### Making a QR code for a shelf

The shelf does not show a QR code itself. To make one, look up the shelf's
name in your phone's list of WiFi networks while it waits for setup. The QR
code holds this text, with your shelf's name:

```json
{"ver":"v1","name":"bambootags-xxxxxx","pop":"","transport":"softap","password":""}
```

`pop` (proof of possession) and `password` are empty because the shelf asks
for neither. Any QR code generator that makes a code from plain text works.
On [goQR.me](https://goqr.me/), choose "Text", paste the text and download the
code as PNG, free and without an account. Avoid "dynamic" QR codes that other
sites offer: they lead to a web address on that site, which the app cannot
use. On the command line, `qrencode` does the same:

```bash
qrencode -o wifi-prov-bambootags-xxxxxx.png '{"ver":"v1","name":"bambootags-xxxxxx","pop":"","transport":"softap","password":""}'
```

Print it and stick it on the shelf, so the next setup only takes a scan.
`docs/wifi-prov-bambootags-cc6220.png` is an example.

### If WiFi setup fails

The LEDs show how far the shelf has got, see [What the LEDs show](#what-the-leds-show):
first the WiFi setup pattern, then the WiFi connection pattern, and when it is
on your WiFi the slow green blink while it waits for a backend.

**The app says it failed to confirm the WiFi connection.** Look at the shelf
first, the setup may well have worked. When the shelf joins your WiFi, its
setup hotspot moves to the channel of your network, and the phone may lose
the hotspot before the app gets the final answer. If the LEDs blink green
slowly, the shelf is on your network.

**Try again.** A failed attempt, for example a connection error in the app,
often works the second time. After a failure the shelf stays in setup mode,
so you can simply start over in the app. This also goes for a mistyped WiFi
password: the shelf can't join the network and waits for new details.

If it keeps failing:

- Keep your phone on the shelf's hotspot during setup. The hotspot has no
  internet, and some phones switch back to your home WiFi or warn about it.
  Choose to stay connected, or turn off mobile data for a moment.
- Allow the app to use your location if it asks. Phones need it to list WiFi
  networks.
- Use a 2.4 GHz network. The shelf can't connect to 5 GHz-only networks.
- Move the shelf, or your phone, closer to the WiFi router for the setup.

**Starting setup over.** If the shelf keeps trying to connect (the green and
red pattern), for example because your WiFi name or password has changed,
press and hold the **WiFi Clear** button on the shelf for 4 seconds. The LEDs
light up one by one while you hold it. After 4 seconds the shelf forgets its
WiFi details, and when you let go it restarts and waits for setup again. Let
go earlier to cancel.

The shelf's log tells why it failed, for example "authentication failed" for
a wrong password or "access point not found" for a wrong network name. See
[Connecting the shelf over USB](#connecting-the-shelf-over-usb) and run
`idf.py -p <serial port> monitor`. As a last resort, see [Recovery](#recovery).

## What the LEDs show

Each slot has a green and a red LED side by side, green to the left. The
animations show the real timings.

Patterns for the whole shelf:

| Pattern | Meaning |
|---|---|
| ![WiFi setup](docs/leds/wifi-setup.gif) | **Waiting for WiFi setup.** Set up WiFi from your phone, see [WiFi setup](#wifi-setup). |
| ![Connecting to WiFi](docs/leds/wifi-connecting.gif) | **Connecting to your WiFi.** If it goes on and on, see [If WiFi setup fails](#if-wifi-setup-fails). |
| ![Waiting for the backend](docs/leds/waiting-for-backend.gif) | **Waiting for the backend.** The shelf is on your WiFi and waits for a backend to find it. Nothing is wrong. |
| ![Backend unreachable](docs/leds/backend-unreachable.gif) | **Can't reach its backend.** The shelf has a backend address but gets no answer, or the backend refuses it because it uses another shelf. Check that the backend is running. A shelf refused for 5 minutes forgets the backend and waits for one. |
| ![Updating](docs/leds/updating.gif) | **Updating its firmware.** Leave the power on until it is done. |
| ![Identify](docs/leds/identify.gif) | **Identify.** Green and red sweep back and forth three times when you press Identify or Blink in the web app, to tell your shelves apart. |
| ![WiFi Clear held](docs/leds/wifi-clear.gif) | **WiFi Clear button held.** One more red LED for each second. After 4 seconds the shelf forgets its WiFi details and restarts when you let go. |

Patterns for a slot, once the shelf talks to its backend:

| Pattern | Meaning |
|---|---|
| ![Synced](docs/leds/slot-synced.gif) | **In sync.** The spool's filament is set in the AMS. |
| ![Updating](docs/leds/slot-updating.gif) | **Updating the AMS** with the filament on the tag. |
| ![Unformatted tag](docs/leds/slot-unformatted.gif) | **Unformatted tag.** Write the filament to the tag from the web app. |
| ![AMS error](docs/leds/slot-ams-error.gif) | **Couldn't update the AMS.** For example the printer is off or the backend didn't answer. |
| ![Reader error](docs/leds/slot-reader-error.gif) | **Tag or reader problem.** The tag couldn't be read, take the spool out and put it back. Also shown for tags that can't hold filament data (not NTAG), and when the slot's tag reader doesn't start. |
| ![Reader disabled](docs/leds/slot-reader-disabled.gif) | **Tag reader disabled.** The slot's tag reader failed over and over and is paused, see [Tag readers that fail](#tag-readers-that-fail). The shelf tries it again after a while, or press Try again in the web app. |

A slot with no spool is dark. `docs/leds/make_led_gifs.py` draws the
animations; update it if you change a pattern in `main/leds.c`.

## Updating over the air

The backend downloads the firmware of the published
[GitHub releases](https://github.com/kanflo/bamboo-tags/releases) by itself,
every 6 hours and when you open the upgrade dialog, and keeps the newest 5 in
`firmware/` in its data folder (`data_dir` in the config file). Press the
upgrade button in the web app and pick a version: each one says which release
it comes from, with a link to its release notes.

You can also copy firmware there yourself, `bambootags-<version>.bin` (not the
`-usb.bin` image). It shows as local in the web app and is never deleted. To use
only your own files, set this in the config file:

```ini
[firmware]
source = local
```

The web app follows the upgrade for as long as the shelf keeps sending
progress, which on a poor WiFi link can take many minutes. If the shelf gets no
firmware data for 30 s, it gives up and restarts on its current firmware, and
the backend fails the upgrade after 30 s without progress.

To stop an upgrade, press **Cancel upgrade** in the dialog. The shelf's own REST
API is off during an upgrade, so the backend tells it in the answer to its next
progress report, `CANCEL` instead of `OK`, which is at most 32 KB of download
away. The shelf then drops the download and restarts on its current firmware. The
dialog waits for it to answer again, has the backend read its tags, and shows
the version it runs before it closes.
Once the whole image is downloaded it is too late, and the upgrade completes.
Closing the dialog does not stop the upgrade.

If you run the official releases, that is all. There are no keys or
certificates for you to deal with. The rest of this page is for people who
build the firmware themselves.

## Signed firmware

A shelf installs a firmware update only if it is signed with the same key as
the firmware it is already running. The official releases are signed with the
project's key, and the shelf refuses anything else.

### How it works

- The firmware is built with "Require signed app images" turned on
  (`CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT`). The ESP32-S3 uses RSA-3072
  signatures (the Secure Boot V2 format), but hardware Secure Boot is **not**
  enabled. No eFuses are burned and the shelf can always be reflashed over USB.
- The signature is appended to the firmware image. When an update is
  downloaded, the running firmware checks that the new image is signed with
  the same key as itself. If it isn't, the update is refused and the shelf
  keeps running its current firmware.
- The connection to the backend does not need to be trusted. The shelf
  downloads updates over plain HTTP from the backend REST API
  (`/firmware/<file name>`). Whoever serves the update, only a correctly
  signed image is installed.
- After an upgrade, the new firmware starts on trial. If it crashes, or is not
  up and running on the network within 5 minutes, the shelf goes back to the
  previous firmware by itself. The web app then shows the old version.

### 1. Create your signing key

```bash
mkdir -p keys
espsecure.py generate_signing_key --version 2 --scheme rsa3072 keys/signing_key.pem
```

`openssl genrsa -out keys/signing_key.pem 3072` makes an equivalent key.

The `keys/` folder is ignored by git. **Never commit the key.** Anyone who
has it can make firmware your shelves will accept.

**Back the key up**, for example in your password manager. If you lose it,
your shelves will refuse every new build until you reflash them over USB with
a build signed by a new key (see step 4).

### 2. Build

The build signs the firmware with `keys/signing_key.pem`
(`CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES` and
`CONFIG_SECURE_BOOT_SIGNING_KEY` in `sdkconfig`). If the key is missing, the
build stops before compiling and tells you how to create one.

To check the signature of a build:

```bash
espsecure.py verify_signature --version 2 --keyfile keys/signing_key.pem build/bambootags.bin
```

### 3. Install it over the air

Run `release.sh`, or copy `build/bambootags.bin` to `firmware/` in the
backend's data folder yourself, named `bambootags-<version>.bin`. The web app only offers
files named like that. The version is the one the build prints, such as
`20261201-142530-6dd71ff`. Then upgrade from the web app as usual.

This works only if the shelf already runs firmware signed with **your** key.
A shelf running an official release refuses your build, and one running your
build refuses the official releases. The OTA status in the web app then says
that the upgrade failed. The shelf keeps working on its current firmware.

### 4. Switch a shelf to your key (or back) over USB

Switching between your own key and the official one takes one USB flash.
After that, over-the-air updates work again for firmware signed with the new
key.

To switch to your own key, flash your build as described in
[Flashing your own build over USB](#flashing-your-own-build-over-usb). That also resets which firmware slot
the shelf boots from.

To go back to the official releases, install the USB image of an official
release as described in [Installing on a new shelf](#installing-on-a-new-shelf).
To keep the settings, write only the firmware to the first firmware slot and
reset the boot selection instead:

```bash
esptool.py -p <serial port> erase_region 0xe000 0x2000
esptool.py -p <serial port> write_flash 0x110000 bambootags-<version>.bin
```

### Making a release

`release.sh` checks that `build/bambootags.bin` is signed with your key and
names it after the firmware version. It copies it to `shelfbackend/data/firmware/`
(the backend's data folder in the default config) and, with the USB image and
the firmware's ELF file for decoding crashes, to `release/`. With `--upload <tag>` it
also attaches them to the draft GitHub release of the tag, see [RELEASING.md](../RELEASING.md).

### Signing a build by hand

If you prefer not to let the build sign the firmware, for example because the
key lives on another machine, turn off "Sign binaries during build" in
`idf.py menuconfig` (Security features). Then sign the image yourself:

```bash
espsecure.py sign_data --version 2 --keyfile signing_key.pem --output bambootags-<version>.bin build/bambootags.bin
```

Install `bambootags-<version>.bin` as in step 3.

## REST API

The backend talks to the shelf over HTTP on port 8000: `/ping`, `/status`,
`/version`, `/health`, `/reader`, `/writetag`, `/erasetag`, `/led`, `/identify`,
`/rename`, `/restart`, `/crash`, `/ota`, `/loglevel`, `/init` and `/forgetbackend`. To try one by hand:

```bash
curl "http://<shelf address>:8000/status"
```

### Tags

The tag format is described in [main/tag.h](main/tag.h): named fields such as
`t=GFL99` and `nt=190-230`, then a CRC. `/writetag?slot=N&tag=<data>` writes
the data from the version on; the shelf adds `FLMNT/` and the CRC. With
`&uid=<uid>` it only writes if the tag in the slot has that UID, and answers
400 otherwise. The backend uses this when it writes on its own, as the spool
may have been swapped in the meantime.

### Health

`/health` answers with the shelf's health report as JSON. The shelf also POSTs
it to the backend's `/health` after the first heartbeat the backend answers,
and then every 5 minutes. The web app shows the latest report in Developer
tools, and the backend logs a warning when the shelf started after a crash or
reports new tag read errors, mutex timeouts or WiFi disconnects.

| Field | Contents |
| --- | --- |
| `version`, `idf_version` | Firmware and ESP-IDF version |
| `uptime_s` | Seconds since the start |
| `reset_reason` | Why the shelf started, eg. `power on`, `restart`, `panic`, `task watchdog`, `brownout` |
| `starts`, `panics`, `watchdogs`, `brownouts`, `network_restarts` | Counted since power on, the RST button or a reset over USB. `network_restarts` are restarts because the backend did not answer, see [When the backend stops answering](#when-the-backend-stops-answering) |
| `heap_free`, `heap_min_free`, `heap_largest_block` | Free memory now, the least since the start and the largest free block, in bytes |
| `stack_free_min` | The least free stack of each task since it started, in bytes. `rc522` is the tightest of the four scanner tasks |
| `wifi_rssi`, `wifi_disconnects`, `wifi_last_disconnect_reason` | Signal strength in dBm, disconnects since the start and the last one's `wifi_err_reason_t` |
| `mutex_timeouts` | Times the RC522 mutex could not be taken in time for a tag read, write or erase |
| `slots` | Per slot: `tags_read` and `read_errors`, tags that could not be read after all attempts. `reader`, the state of the tag reader (`ok`, `failing`, `disabled`, `absent`), its `reader_errors` from the driver, `disabled_count` and `disabled_by_user` |
| `crash` | The last crash from the core dump, `null` if none: `task`, `pc`, `backtrace`, `backtrace_corrupted`, `exc_cause`, `exc_vaddr` and the first characters of the crashed firmware's `elf_sha256` |

Other than `starts` and the crash counters, the counts start from 0 at each start.

Until the first report since the backend started, Developer tools say so. That
takes up to 5 minutes after a restart of the backend.

#### When the backend stops answering

A shelf can lose its network while its WiFi connection looks up, and only a
restart brings it back. So when the backend has not answered a heartbeat for
5 minutes, the shelf drops the WiFi connection and connects again. After 15
minutes without an answer it restarts. Any HTTP answer counts, also an error:
the network works then.

If the backend itself is down, eg. its host is off, a restart does not help.
The wait before the next restart is therefore doubled for each restart in a row,
up to 2 hours, and starts over at 15 minutes with the first answer. The
restarts are counted in `network_restarts`, and the backend logs one when the
shelf reports it.

#### Core dumps

When the shelf crashes, it writes a core dump to its `coredump` partition. At
the next start it puts a summary of the crash in its health report, and erases
the core dump once the backend has accepted the report, so each crash is
reported once. The backend logs the crash with an `addr2line` command line,
keeps the last one in `shelf_crash.json` in its data folder, and Developer
tools show it under "Last crash".

The shelf counts its starts and crashes since power on. Press **Reset** next to
the counts in Developer tools to count from now on instead: the backend keeps
the counts at the reset in `shelf_counters.json` and shows the difference. A
power off starts the shelf's counts over, and the reset is then dropped.

To decode the backtrace, you need the ELF file of the firmware that crashed.
`release.sh` keeps it as `release/bambootags-<version>.elf`, where the version
is the one in the backend's log line and in Developer tools. For a build that
was not released, it is `build/bambootags.elf` of that build: `elf_sha256` tells
which build it was, compare it with the start of `sha256sum build/bambootags.elf`.
From `esp32-tags/`, in an ESP-IDF shell:

```bash
xtensa-esp32s3-elf-addr2line -pfiaC -e release/bambootags-<version>.elf <backtrace addresses>
```

The `coredump` partition came with the health report. A shelf updated over
the air keeps its old partition table and has no core dumps, it needs to be
flashed over USB once, see [Flashing your own build over
USB](#flashing-your-own-build-over-usb). It keeps its settings.

To test it, press **Crash shelf** in Developer tools, or call
`/crash?sure=yes` on the shelf. The shelf writes to address 0, which panics
like a real NULL pointer bug, and restarts. Its first health report after the
restart carries the crash, with `crash_handler` in `restapi.c` at the top of the
backtrace.

### Tag readers that fail

The four tag readers share one SPI bus, and a mutex that each holds while it
talks to its tag. A reader that fails over and over, or holds the mutex too
long, would stall the others, so the shelf pauses it:

- **Errors** are what the driver counts (anything but no tag answering), tags
  that can't be read after 3 attempts, and each second the reader has held the
  mutex for over 1 s.
- **5 errors in a row** disable the reader. Its slot shows the disabled pattern
  on the LEDs and keeps its tag and AMS slot as they were.
- **A disabled reader is tried again** after 10 minutes, then 20, 40 and 60.
  After an hour without being disabled, it starts over at 10 minutes.
- **`/reader?slot=N&enable=1`** enables a reader, `enable=0` disables
  it, and it stays disabled until enabled or the shelf restarts. The web app's
  Try again button and Developer tools use it.

The shelf tells the backend's `/readerstate` when a reader's state changes, and
`/status` has each slot's `reader` state, which the backend reads after it or
the shelf restarts. A reader disabled by the user comes with `by_user=1` in
`/readerstate` and `"reader_by_user": true` in `/status`, so that the backend
does not log it as failing. The main page shows a disabled reader on its slot, a
reader with errors with a warning icon, and Developer tools list them in the
health section. A reader that didn't start at all is `absent`.

The counters in the rc522 driver come with `rc522_get_stats()`, added to the
`kanflo/esp-idf-rc522` fork for this.

An upgrade stops the readers, and the watching stops with them. After the
restart that follows an upgrade, cancelled or not, all readers start over as
working, and the backend forgets the states from before the restart.

`/forgetbackend` makes the shelf forget its backend and restart, keeping its
WiFi details and name, as if it had just been set up. "Reset shelf setup" in
the web app's Developer tools uses it, together with clearing the shelf
address in the backend, to test the setup of a new installation.
