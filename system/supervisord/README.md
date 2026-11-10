# Supervisord configs for Bamboo Tags

One config per microservice in `shelfbackend/`:

| File | Service | Autostart |
|---|---|---|
| `bambootags-backend.conf` | `app_backend.py` – state keeper, all other services connect to it | yes |
| `bambootags-rest.conf` | `app_rest.py` – REST API for the shelf + OTA server (port 8000/4443) | yes |
| `bambootags-printer.conf` | `app_printer.py` – printer sync (uses `venv311`) | yes |
| `bambootags-remi.conf` | `app_remi.py` – REMI web UI | yes |
| `bambootags-snitch.conf` | `app_snitch.py` – message debug log | no |
| `bambootags-group.conf` | group `bambootags` containing all of the above | |

`app_cli.py` is interactive and is not run under supervisord.

## Assumptions (adjust before installing)

- Repo checked out at `/opt/bamboo-tags`, venvs created with `shelfbackend/mkvenv.sh`
- Services run as user `bambootags`, which must own `shelfbackend/data`
- Logs go to `/var/log/supervisor/`
- The system config is at `/etc/bambootags/bambootags.conf`, passed to every service with
  `--config`. Start from the sample in [`../bambootags.conf`](../bambootags.conf); it sets the
  database location, ports, firmware directory etc.

To use a different path/user:

```
sed -i 's|/opt/bamboo-tags|/home/pi/bamboo-tags|; s|user=bambootags|user=pi|; s|/etc/bambootags/|/home/pi/.config/|' *.conf
```

## Install

```
sudo mkdir -p /etc/bambootags
sudo cp ../bambootags.conf /etc/bambootags/
sudo cp *.conf /etc/supervisor/conf.d/
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl status
```

Control: `sudo supervisorctl restart bambootags:*`, `sudo supervisorctl start bambootags:bambootags-snitch`,
`sudo supervisorctl tail -f bambootags:bambootags-backend`.
