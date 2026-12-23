# Portable Windows version

`BambooTags.exe` runs the backend on a Windows computer, without installing anything. It starts the
same services as systemd does on a Raspberry Pi, starts them again if they crash and opens the web
app in the browser. It has no window, only an icon in the tray (the notification area of the
taskbar). Click the icon to open the web app, its menu also shows the data folder and quits. The launcher is `shelfbackend/app_portable.py`.

## Using it

1. Unpack the zip in a folder you can write to, eg. `C:\BambooTags`. Not `C:\Program Files`, and not
   a OneDrive folder.
2. Start `BambooTags.exe`. Windows may warn that the publisher is unknown, the exe is not signed.
3. Allow access when Windows Firewall asks. The shelf calls the computer on TCP port 8000 and sends
   its log to UDP port 5555, phones use the web app on TCP port 8080.
4. To stop, choose Quit Bamboo Tags in the menu of the tray icon. Windows may hide new icons under
   the ^ arrow of the tray, drag the icon out of there to keep it in sight.

**Stop the backend on the Raspberry Pi first**, if you have one. A new installation uses the shelf
it finds on the network, which then stops calling the Pi.

The AMS slots are only synced while the program runs and the computer is awake.

Everything is in the folder of the exe:

| | |
| --- | --- |
| `bambootags.conf` | Ports and folders, made at the first start |
| `data\` | Settings, filament database, last written tag and shelf firmware. Back up this folder, and do not share it: the settings hold your printer's access code and Bambu Cloud login |
| `logs\` | A log file per service and `launcher.log`, which also has the output of services that crash. At most 20 MB each |

To upgrade, stop the program and unpack the new version over the old one. The zip has no config file
or data. To move from a Raspberry Pi, copy the contents of its data folder to `data\`.

## Building it

PyInstaller only builds for the system it runs on, so this needs Windows, with Git and
[Python 3.12](https://www.python.org/downloads/windows/):

```
powershell -ExecutionPolicy Bypass -File portable\windows\build.ps1
```

The zip ends up in `dist\`. The program in `dist\BambooTags\` is updated too, and can be run from
there: its config, data and logs are kept. Quit it in the tray before building, or only the zip is
made. The spec, `portable/bambootags.spec`, also builds on macOS and Linux.

To run the launcher from the source, with the config, data and logs in a folder of its own:

```
cd shelfbackend
venvtest/bin/python app_portable.py --folder /path/to/folder
```
