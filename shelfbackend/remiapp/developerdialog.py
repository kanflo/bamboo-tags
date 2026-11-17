"""The Developer Tools dialog, shown from the Settings dialog when developer_mode is set in the config file"""

import logging
import os
import subprocess
import threading
import time

from remi import gui
from remi.gui import *

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from client import ShelfClient
import remiapp.widgets as remiwidgets


logger = logging.getLogger(__name__)

# The services, as in SERVICES in the Makefile. The units are bambootags-<service>.service.
SERVICES: list[str] = ["backend", "rest", "printer", "remi", "shelflog", "snitch"]
# The git checkout REMI runs from, shelfbackend/ is in it
GIT_DIR: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# How long to wait for git pull
GIT_PULL_TIMEOUT = 120
# How often the service status is refreshed while the dialog is shown, in seconds
STATUS_INTERVAL = 2.0
# How long to wait for systemctl
SYSTEMCTL_TIMEOUT = 30

# FontAwesome 4 icon, color and tooltip of the service buttons, by verb
BUTTON_ICONS: dict[str, tuple[str, str, str]] = {
    "start": ("fa-play", "#080", "Start"),
    "stop": ("fa-stop", "#d00", "Stop"),
    "restart": ("fa-refresh", "#06c", "Restart"),
}

# Services that only get some of the buttons, the others get all
SERVICE_VERBS: dict[str, list[str]] = {
    # Only Restart: there would be no UI left to start it again, and it is always running when seen
    "remi": ["restart"],
    # Only Restart, REMI hangs while the backend is stopped
    "backend": ["restart"],
}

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
    Developer mode and verbose logging are saved by the parent in settings_ok() with dialog_key "developer"."""

    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, developer_mode: bool, width: str):
        SimpleSettings.__init__(self, client=client, parent=parent, dialog_key="developer", title="Developer Tools", button_mode=ButtonMode.CANCEL_OK, width=width) # pyright: ignore[reportUnknownMemberType]
        self.add_checkbox_setting("Developer mode", "developer_mode", developer_mode)
        self.add_text("Shows developer tools, eg. a button that erases a tag.")
        self.verbose_logging: bool = logging.getLogger().getEffectiveLevel() <= logging.DEBUG
        self.add_checkbox_setting("Verbose logging", "verbose_logging", self.verbose_logging)
        self.add_text("Debug logging in all services, as 'debug on' in the CLI, and debug log lines from the shelf to the shelf log.")
        self.add_dotted_line()
        self.add_header("Services")
        self._status_labels: dict[str, Label] = {}
        # Buttons by service and verb
        self._service_buttons: dict[str, dict[str, remiwidgets.IconButton]] = {}
        # ActiveState by service, None if unknown
        self._active_states: dict[str, str|None] = {service: None for service in SERVICES}
        self._busy: bool = False
        for service in SERVICES:
            self._add_service_row(service)
        self._update_buttons()
        self._add_git_section()
        self._status_thread_running: bool = True
        t = threading.Thread(target=self._status_thread, daemon=True)
        t.start()

    def _add_git_section(self):
        """Add the current commit of the checkout REMI runs from, a git pull button and its output"""
        self.add_dotted_line()
        self.add_header("Code")
        name = Label("Version")
        name.css_margin = "0px 5px"
        name.style["min-width"] = "22%"
        self._git_label = Label(self._git_version())
        self._git_label.style.update({"flex": "1 1 auto", "min-width": "0px"}) # pyright: ignore[reportUnknownMemberType]
        self._pull_button = remiwidgets.IconButton(0, icon="fa-download")
        self._pull_button.style.update({"color": "#06c", "padding": "4px 8px", "font-size": "18px"}) # pyright: ignore[reportUnknownMemberType]
        self._pull_button.attributes["title"] = "git pull" # pyright: ignore[reportUnknownMemberType]
        self._pull_button.onclick.do(self._on_pull_button) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        container = HBox()
        container.style.update({"justify-content": "space-between", "align-items": "center", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(name, key="lblgit") # pyright: ignore[reportUnknownMemberType]
        container.append(self._git_label, key="git") # pyright: ignore[reportUnknownMemberType]
        container.append(self._pull_button, key="pull") # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key="gitrow") # pyright: ignore[reportUnknownMemberType]
        # The output of git pull
        self._git_output = Label("")
        self._git_output.style.update({"white-space": "pre-wrap", "font-family": "monospace", "font-size": "11px", # pyright: ignore[reportUnknownMemberType]
                                       "max-height": "150px", "overflow": "auto", "margin": "3px 5px", "text-align": "left"})
        self._central_container.append(self._git_output, key="gitoutput") # pyright: ignore[reportUnknownMemberType]
        # Shown when a pull brought new code
        self._restart_all_button = Button("Restart all services")
        self._restart_all_button.set_size(180, 30) # pyright: ignore[reportUnknownMemberType]
        self._restart_all_button.style.update({"margin": "3px 5px", "display": "none"}) # pyright: ignore[reportUnknownMemberType]
        self._restart_all_button.onclick.do(self._on_restart_all_button) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        self._central_container.append(self._restart_all_button, key="restartall") # pyright: ignore[reportUnknownMemberType]

    def _run_git(self, *args: str, timeout: float = 10) -> subprocess.CompletedProcess[str]:
        """Run git in GIT_DIR, never asking for credentials (it would wait for ever)"""
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
        return subprocess.run(["git", "-C", GIT_DIR, *args], capture_output=True, text=True, timeout=timeout, env=env)

    def _git_version(self) -> str:
        """The branch, commit and commit date of the checkout, eg. "master 54bf674 2026-11-17 14:32",
        with "(modified)" if there are uncommitted changes"""
        try:
            branch = self._run_git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
            commit = self._run_git("log", "-1", "--format=%h %cd", "--date=format:%Y-%m-%d %H:%M").stdout.strip()
            modified = self._run_git("status", "--porcelain", "--untracked-files=no").stdout.strip() != ""
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Cannot get the git version: {e}")
            return "unknown"
        if not commit:
            return "unknown"
        return f"{branch} {commit}{' (modified)' if modified else ''}"

    def _on_pull_button(self, emitter: remiwidgets.IconButton):
        del emitter
        if self._busy:
            return
        self._busy = True
        self._update_buttons()
        self._pull_button.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
        self._git_output.set_text("") # pyright: ignore[reportUnknownMemberType]
        self.start_spinner("Pulling.")
        t = threading.Thread(target=self._pull_thread, daemon=True)
        t.start()

    def _pull_thread(self):
        before = self._git_version()
        logger.info(f"Running git pull in {GIT_DIR}")
        try:
            # --ff-only: never create a merge commit, fail instead if the branches have diverged
            result = self._run_git("pull", "--ff-only", timeout=GIT_PULL_TIMEOUT)
            output = (result.stdout + result.stderr).strip()
            self._git_output.set_text(output) # pyright: ignore[reportUnknownMemberType]
            if result.returncode == 0:
                logger.info(f"git pull succeeded: {output}")
                after = self._git_version()
                if after != before:
                    self.stop_spinner("Pulled, restart the services to run the new code.")
                    self._restart_all_button.style["display"] = "block"
                else:
                    self.stop_spinner("Already up to date.")
            else:
                logger.error(f"git pull failed: {output}")
                self.stop_spinner("git pull failed.")
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"git pull failed: {e}")
            self.stop_spinner(f"git pull failed: {e}")
        self._git_label.set_text(self._git_version()) # pyright: ignore[reportUnknownMemberType]
        self._pull_button.set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        self._busy = False
        self._update_buttons()

    def _on_restart_all_button(self, emitter: Button):
        """Restart all running services by restarting bambootags.target. Its services are PartOf it,
        systemd restarts the ones that are running (eg. not the snitch unless started), REMI too."""
        del emitter
        if self._busy:
            return
        self._busy = True
        self._update_buttons()
        self._pull_button.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
        self._restart_all_button.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
        self.start_spinner("Restarting all services, reload the page in a few seconds.")
        t = threading.Thread(target=self._restart_all_thread, daemon=True)
        t.start()

    def _restart_all_thread(self):
        logger.info("Restarting all services")
        error: str|None = None
        try:
            # REMI is restarted too, so this process may not get to see the result
            result = subprocess.run(["systemctl", "--no-ask-password", "restart", "bambootags.target"], capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
            if result.returncode != 0:
                error = result.stderr.strip() or f"exit code {result.returncode}"
                if "authentication" in error.lower() or "access denied" in error.lower():
                    error = "Not allowed, is the polkit rule installed ('make install')?"
        except (OSError, subprocess.SubprocessError) as e:
            error = str(e)
        if error is not None:
            logger.error(f"Restarting all services failed: {error}")
            self.stop_spinner(f"Restarting all services failed: {error}")
        else:
            self.stop_spinner(f"Restarted all services at {time.strftime('%H:%M:%S')}.")
            self._restart_all_button.style["display"] = "none"
        self._restart_all_button.set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        self._pull_button.set_enabled(True) # pyright: ignore[reportUnknownMemberType]
        self._busy = False
        self._update_status()

    def _add_service_row(self, service: str):
        """Add a row with the service name, its status and Start, Stop and Restart buttons"""
        name = Label(service)
        name.css_margin = "0px 5px"
        name.style["min-width"] = "22%"
        status = Label("...")
        status.style.update({"flex": "1 1 auto", "min-width": "0px"}) # pyright: ignore[reportUnknownMemberType]
        self._status_labels[service] = status
        self._service_buttons[service] = {}
        container = HBox()
        container.style.update({"justify-content": "space-between", "align-items": "center", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(name, key="lbl" + service) # pyright: ignore[reportUnknownMemberType]
        container.append(status, key="status" + service) # pyright: ignore[reportUnknownMemberType]
        for verb in ["start", "stop", "restart"]:
            if verb not in SERVICE_VERBS.get(service, BUTTON_ICONS):
                continue
            icon, color, tooltip = BUTTON_ICONS[verb]
            button = remiwidgets.IconButton(0, icon=icon)
            # Greyed out when disabled by the .IconButton:disabled style in app_remi.py
            button.style.update({"color": color, "padding": "4px 8px", "font-size": "18px"}) # pyright: ignore[reportUnknownMemberType]
            button.attributes["title"] = f"{tooltip} {service}" # pyright: ignore[reportUnknownMemberType]
            button.onclick.do(self._on_service_button, service, verb) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            self._service_buttons[service][verb] = button
            container.append(button, key=verb + service) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key="service" + service) # pyright: ignore[reportUnknownMemberType]

    def _update_buttons(self):
        """Enable the buttons that make sense for the state of each service: no Start when it is
        running, no Stop when it is stopped. All are disabled while a command runs, and for a
        service whose state is unknown or that is not installed."""
        for service, buttons in self._service_buttons.items():
            state = self._active_states[service]
            enabled: dict[str, bool] = {
                "start": state in ("inactive", "failed"),
                "stop": state in ("active", "activating", "reloading"),
                "restart": state is not None and state != "not-found",
            }
            for verb, button in buttons.items():
                button.set_enabled(enabled[verb] and not self._busy) # pyright: ignore[reportUnknownMemberType]

    def _update_status(self) -> bool:
        """Show the status of the services. Returns False if systemctl is not available."""
        try:
            status = service_status()
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Cannot get the service status: {e}")
            for label in self._status_labels.values():
                label.set_text("unavailable") # pyright: ignore[reportUnknownMemberType]
            self._active_states = {service: None for service in SERVICES}
            self._update_buttons()
            self.stop_spinner("systemctl is not available.")
            return False
        for service, label in self._status_labels.items():
            text = status.get(service, "?")
            label.set_text(text) # pyright: ignore[reportUnknownMemberType]
            label.style["color"] = STATUS_COLORS.get(text.split(" ")[0], "#888")
            self._active_states[service] = "not-found" if text == "not installed" else text.split(" ")[0]
        self._update_buttons()
        return True

    def _status_thread(self):
        while self._status_thread_running:
            if not self._busy and not self._update_status():
                return
            time.sleep(STATUS_INTERVAL)

    def _on_service_button(self, emitter: remiwidgets.IconButton, service: str, verb: str):
        del emitter
        if self._busy:
            return
        self._busy = True
        self._update_buttons()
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
        self._busy = False
        self._update_status()

    def hide(self):
        self._status_thread_running = False
        super().hide()
