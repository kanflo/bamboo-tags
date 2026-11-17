"""The Developer Tools dialog, shown from the Settings dialog when developer_mode is set in the config file"""

import logging
import subprocess
import threading
import time

from remi import gui
from remi.gui import *

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from client import ShelfClient


logger = logging.getLogger(__name__)

# The services, as in SERVICES in the Makefile. The units are bambootags-<service>.service.
SERVICES: list[str] = ["backend", "rest", "printer", "remi", "shelflog", "snitch"]
# How often the service status is refreshed while the dialog is shown, in seconds
STATUS_INTERVAL = 2.0
# How long to wait for systemctl
SYSTEMCTL_TIMEOUT = 30

STATUS_COLORS: dict[str, str] = {"active": "#080", "failed": "#d00", "activating": "#c80", "deactivating": "#c80"}


def unit_name(service: str) -> str:
    return f"bambootags-{service}.service"


def service_status() -> dict[str, str]:
    """The status of the services, eg. {"backend": "active (running)"}. Reading the status
    needs no privileges. Raises OSError if systemctl is missing, eg. when not run on Linux."""
    result = subprocess.run(["systemctl", "show", "--no-pager", "-p", "Id,LoadState,ActiveState,SubState"] + [unit_name(s) for s in SERVICES],
                            capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
    # One block of Key=Value lines per unit, separated by blank lines, in the order of the units
    status: dict[str, str] = {}
    for service, block in zip(SERVICES, result.stdout.strip().split("\n\n")):
        props: dict[str, str] = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if props.get("LoadState") == "not-found":
            status[service] = "not installed"
        else:
            status[service] = f"{props.get('ActiveState', '?')} ({props.get('SubState', '?')})"
    return status


class DeveloperDialog(SimpleSettings):
    """Developer tools: turning developer mode on and off, and the status of the services with
    buttons for starting, stopping and restarting them.

    The services are system units and REMI runs as a normal user, systemctl is allowed to start,
    stop and restart them by the polkit rule installed by 'make install' (system/polkit/).
    Developer mode is saved by the parent in settings_ok() with dialog_key "developer"."""

    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, developer_mode: bool, width: str):
        SimpleSettings.__init__(self, client=client, parent=parent, dialog_key="developer", title="Developer Tools", button_mode=ButtonMode.CANCEL_OK, width=width) # pyright: ignore[reportUnknownMemberType]
        self.add_checkbox_setting("Developer mode", "developer_mode", developer_mode)
        self.add_text("Shows developer tools, eg. a button that erases a tag.")
        self.add_dotted_line()
        self.add_header("Services")
        self._status_labels: dict[str, Label] = {}
        self._service_buttons: list[Button] = []
        for service in SERVICES:
            self._add_service_row(service)
        self._busy: bool = False
        self._status_thread_running: bool = True
        t = threading.Thread(target=self._status_thread, daemon=True)
        t.start()

    def _add_service_row(self, service: str):
        """Add a row with the service name, its status and Start, Stop and Restart buttons"""
        name = Label(service)
        name.css_margin = "0px 5px"
        name.style["min-width"] = "22%"
        status = Label("...")
        status.style.update({"flex": "1 1 auto", "min-width": "0px"}) # pyright: ignore[reportUnknownMemberType]
        self._status_labels[service] = status
        container = HBox()
        container.style.update({"justify-content": "space-between", "align-items": "center", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(name, key="lbl" + service) # pyright: ignore[reportUnknownMemberType]
        container.append(status, key="status" + service) # pyright: ignore[reportUnknownMemberType]
        for verb in ["start", "stop", "restart"]:
            if service == "remi" and verb == "stop":
                # There would be no UI left to start it again
                continue
            button = Button(verb.capitalize())
            button.set_size(70, 26) # pyright: ignore[reportUnknownMemberType]
            button.css_margin = "2px"
            button.onclick.do(self._on_service_button, service, verb) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            self._service_buttons.append(button)
            container.append(button, key=verb + service) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key="service" + service) # pyright: ignore[reportUnknownMemberType]

    def _set_service_buttons_enabled(self, enabled: bool):
        for button in self._service_buttons:
            button.set_enabled(enabled) # pyright: ignore[reportUnknownMemberType]

    def _update_status(self) -> bool:
        """Show the status of the services. Returns False if systemctl is not available."""
        try:
            status = service_status()
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Cannot get the service status: {e}")
            for label in self._status_labels.values():
                label.set_text("unavailable") # pyright: ignore[reportUnknownMemberType]
            self._set_service_buttons_enabled(False)
            self.stop_spinner("systemctl is not available.")
            return False
        for service, label in self._status_labels.items():
            text = status.get(service, "?")
            label.set_text(text) # pyright: ignore[reportUnknownMemberType]
            label.style["color"] = STATUS_COLORS.get(text.split(" ")[0], "#888")
        return True

    def _status_thread(self):
        while self._status_thread_running:
            if not self._busy and not self._update_status():
                return
            time.sleep(STATUS_INTERVAL)

    def _on_service_button(self, emitter: Button, service: str, verb: str):
        del emitter
        if self._busy:
            return
        self._busy = True
        self._set_service_buttons_enabled(False)
        if service == "remi":
            self.start_spinner(f"Restarting REMI, reload the page in a few seconds.")
        else:
            self.start_spinner(f"{verb.capitalize()}ing {service}.")
        t = threading.Thread(target=self._systemctl_thread, args=(service, verb), daemon=True)
        t.start()

    def _systemctl_thread(self, service: str, verb: str):
        unit = unit_name(service)
        logger.info(f"Running systemctl {verb} {unit}")
        try:
            # --no-ask-password: fail at once if polkit does not allow it instead of waiting for a password
            result = subprocess.run(["systemctl", "--no-ask-password", verb, unit], capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
            if result.returncode == 0:
                logger.info(f"systemctl {verb} {unit} succeeded")
                self.stop_spinner(f"{service}: {verb} done at {time.strftime('%H:%M:%S')}.")
            else:
                error = result.stderr.strip() or f"exit code {result.returncode}"
                logger.error(f"systemctl {verb} {unit} failed: {error}")
                if "authentication" in error.lower() or "access denied" in error.lower() or "interactive authentication required" in error.lower():
                    error = "Not allowed, is the polkit rule installed ('make install')?"
                self.stop_spinner(f"{service}: {verb} failed: {error}")
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"systemctl {verb} {unit} failed: {e}")
            self.stop_spinner(f"{service}: {verb} failed: {e}")
        self._update_status()
        self._set_service_buttons_enabled(True)
        self._busy = False

    def hide(self):
        self._status_thread_running = False
        super().hide()
