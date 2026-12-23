# Running the Bamboo Tags services with systemd

The services in `shelfbackend/` run in place from this checkout as the owner of the
checkout, in the slice `bambootags.slice` and grouped by `bambootags.target`:

| Unit | Runs |
| --- | --- |
| `bambootags-backend` | `app_backend.py`, keeper of all state, the others connect to it |
| `bambootags-rest` | `app_rest.py`, REST API for the shelf, serves its OTA firmware |
| `bambootags-printer` | `app_printer.py`, printer sync (uses venv311) |
| `bambootags-web` | `app_web.py`, the web UI (NiceGUI, port 8080) |
| `bambootags-shelflog` | `app_shelflog.py`, receives the log of the shelf (ESP32) over UDP |
| `bambootags-snitch` | `app_snitch.py`, message debug log, **not** started by the target |

Each service is started with `--config /etc/bambootags/bambootags.conf`. The sample
[bambootags.conf](bambootags.conf) is installed there on the first `make install` and is
never overwritten after that.

All services log to the systemd journal with `APP=bambootags` and
`SYSLOG_IDENTIFIER=bambootags-<service>`.

All make targets are run from the top of the repo.

## Installing

Install the system packages needed to build systemd-python (build-essential,
pkg-config, libsystemd-dev, python3-dev, python3-venv), then create the Python venvs:

```bash
make deps
make venv
```

The printer service runs in venv311, which needs Python 3.11. If the system has no
python3.11 (`make venv` says so), install one with uv before `make venv`:

```bash
make python311
```

This installs uv to `~/.local/bin` if it is missing, then a prebuilt Python 3.11 (with
the headers systemd-python needs) under `~/.local/share/uv`. `make venv` picks it up
automatically; a system python3.11 on the PATH is preferred if there is one. To use a
specific interpreter: `make venv PYTHON311=/path/to/python3.11`.

Install the units and copy the sample config `system/bambootags.conf` to
`/etc/bambootags/bambootags.conf`. An existing config is never overwritten, `make install`
says so and skips it. Nothing is started or enabled:

```bash
make install
```

`make install` also installs a polkit rule ([polkit/50-bambootags.rules](polkit/50-bambootags.rules))
to `/etc/polkit-1/rules.d/` that lets the user running the services start, stop and restart
the bambootags units with systemctl, without sudo. It is used by Developer Tools in the
Settings page of the web app (shown with `developer_mode = yes` in `[web]` in the config). It
needs polkit 0.106 or later (Raspberry Pi OS / Debian bookworm or later).

## Configuring and starting

Configure by editing `/etc/bambootags/bambootags.conf`, then start all services and
enable them on boot:

```bash
make start
```

All data files (settings, filament database, last written tag and the firmware for the
shelf) are in `data_dir` in `[general]`, `shelfbackend/data` by default. Back that folder up.
The settings include the Bambu Cloud token.

The web app downloads the shelf firmware of the published GitHub releases to `firmware/` in
`data_dir`, see `[firmware]` in the sample config. `source = local` turns that off, eg. for a
backend that runs your own builds.

Run `make install` again after changing the unit files, followed by `make restart` if
the services are running. After changing code `make restart` is enough.

## Upgrading

**From REMI:** the web UI used to be `bambootags-remi` (`app_remi.py`). Run `make venv`
(NiceGUI is a new requirement), then `make install` stops, disables and removes
`bambootags-remi` and installs `bambootags-web`, then `make restart` starts it on port 8080.
The `[remi]` section of an existing config is still read as `[web]`, rename it at leisure.

**To data_dir:** the data files used to be set one by one (`database` and
`settings_file` in `[backend]`, `firmware_dir` in `[rest]`, `last_tag_file` in `[web]`). The
services refuse to start while the config has any of them, and say where each file
goes. Stop the services, move the files into `data_dir` as `settings.json`, `filaments.sql`
and `firmware/` (the last tag is not moved, it is now `last_tag.json`), remove the options and add `data_dir` to `[general]`, then
`make start`.

## Running

Restart / stop all services (stopped services still start on boot):

```bash
make restart
make stop
```

Remove the units (stops and disables them first, keeps `/etc/bambootags`):

```bash
make uninstall
```

Start / restart / stop a single service:

```bash
sudo systemctl start bambootags-rest
sudo systemctl restart bambootags-rest
sudo systemctl stop bambootags-rest
```

The snitch logs copies of all messages between the services. It is not started by
`make start` and not stopped by `make stop`, start and stop it with:

```bash
make startsnitch
make stopsnitch
```

Status:

```bash
make status
```

To run the interactive CLI (`app_cli.py`) against the running backend, using
`/etc/bambootags/bambootags.conf` if installed:

```bash
make cli
make cli CLI_ARGS=--full-log
```

## Logs

The combined log of all services, including tracebacks from crashes (the snitch and the
shelf log are left out to keep it readable):

```bash
make viewlog
```

The snitch log:

```bash
make snitchlog
```

The log of the shelf (ESP32), including its boot log. The shelf sends its log to the host
of the REST API on UDP port 5555 once it knows the address, the log written before that
(from boot) is kept on the shelf and sent then:

```bash
make shelflog
```

With Shelf verbose logging on in Developer tools, the shelf also sends its debug lines. The
debug lines of the tag reader driver, `D (…) rc522: …`, are most of them and are left out
unless "rc522 debug lines" is on as well.

The combined log of all services and the shelf in one stream (busy when the shelf logs at
debug level):

```bash
make alllog
```

A single service (also includes its tracebacks):

```bash
journalctl -t bambootags-backend -f
```

Why a service is not running, e.g. one that crashed at startup:

```bash
journalctl -u bambootags-backend -n 50 --no-pager
```
