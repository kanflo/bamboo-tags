# Portable macOS version

`BambooTags.app` runs the backend on a Mac, without installing anything else. It starts the same
services as systemd does on a Raspberry Pi, starts them again if they crash and opens the web app in
the browser. The launcher is `shelfbackend/app_portable.py`, its menu `shelfbackend/portable_mac.py`.

## Using it

1. Unpack the zip and move `BambooTags.app` to Applications.
2. Open it. An app from another computer is stopped the first time, as it is not notarized by Apple:
   choose Open Anyway in System Settings > Privacy & Security.
3. Click Allow when macOS asks if it may find devices on your local network, otherwise it reaches
   neither the shelf nor the printer. It is changed in System Settings > Privacy & Security > Local
   Network. If the firewall is on, also allow incoming connections: the shelf calls the Mac on TCP
   port 8000 and sends its log to UDP port 5555, phones use the web app on TCP port 8080.
4. The app is the green T icon in the menu bar, not in the Dock. Its menu opens the web app, shows the data
   folder and quits.

**Stop the backend on the Raspberry Pi first**, if you have one. A new installation uses the shelf
it finds on the network, which then stops calling the Pi.

The AMS slots are only synced while the app runs and the Mac is awake.

Everything is in `~/Library/Application Support/BambooTags`:

| | |
| --- | --- |
| `bambootags.conf` | Ports and folders, made at the first start |
| `data/` | Settings, filament database, last written tag and shelf firmware. Back up this folder, and do not share it: the settings hold your printer's access code and Bambu Cloud login |
| `logs/` | A log file per service and `launcher.log`, which also has the output of services that crash. At most 20 MB each |

To upgrade, quit the app and replace it, the folder above is kept. To remove it, also delete that
folder. To move from a Raspberry Pi, copy the contents of its data folder to `data/`.

## Building it

```
make -C portable/macos
```

It needs Python 3.12, from python.org, Homebrew or uv. To use another Python, add
`PYTHON=/path/to/python3`. `make -C portable/macos help` lists the other targets.

The icons of the app, the Windows exe and the web app are made from the logo by
`make -C portable/macos icons` (`portable/icons/make_icons.py`), they are committed.

Each build signed ad hoc is another app to macOS, which then asks for local network access again.
`make -C portable/macos certificate` makes a self-signed code signing certificate in the login
keychain once, the builds after that are signed with it and keep their permissions. Other Macs do
not trust it, the app is opened with Open Anyway there as before. The zip ends up in `dist/`. The app is for the
processor type of that Python: an Intel build runs on Apple silicon only with Rosetta, an Apple
silicon build does not run on Intel.
