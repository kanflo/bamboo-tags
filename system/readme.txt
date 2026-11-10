Running the Bamboo Tags services with systemd
=============================================

The services in shelfbackend/ run in place from this checkout as the owner of the
checkout, in the slice bambootags.slice and grouped by bambootags.target:

  bambootags-backend   app_backend.py, keeper of all state, the others connect to it
  bambootags-rest      app_rest.py, REST API for the shelf + OTA firmware server
  bambootags-printer   app_printer.py, printer sync (uses venv311)
  bambootags-remi      app_remi.py, the REMI web UI
  bambootags-snitch    app_snitch.py, message debug log, NOT started by the target

Each service is started with --config /etc/bambootags/bambootags.conf. The sample
system/bambootags.conf is installed there on the first `make install` and is never
overwritten after that.

All services log to the systemd journal with APP=bambootags and
SYSLOG_IDENTIFIER=bambootags-<service>.

All make targets are run from the top of the repo.

Install the system packages needed to build systemd-python (build-essential,
pkg-config, libsystemd-dev, python3-dev, python3-venv), then create the Python venvs:

make deps
make venv

If python3.11 is not the system python, venv311 also needs its headers
(e.g. python3.11-dev) for systemd-python to build.

Install the config and units, enable them on boot and start all services
(run again after changing the unit files; after changing code `make restart` is enough):

make install

Start / restart / stop all services:

make start
make restart
make stop

Remove the units (stops and disables them first, keeps /etc/bambootags):

make uninstall

Start / restart / stop a single service:

sudo systemctl start bambootags-rest
sudo systemctl restart bambootags-rest
sudo systemctl stop bambootags-rest
sudo systemctl start bambootags-snitch

Status:

make status

To view the combined log of all services:

make viewlog

To view a single service:

journalctl -t bambootags-backend -f
