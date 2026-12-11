"""Helpers of the web app that do not depend on the UI. They block, call them with run.io_bound()
from the UI."""

import logging
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from client import ShelfClient
from datatypes.tag import Tag
from bambooconfig import cfg
import messages
import readerapi
from settings import SettingType

logger = logging.getLogger(__name__)


# The most bytes of tag data (UTF-8) that fit on the smallest tag the shelf takes, an NTAG213 with
# 140 bytes of user memory. The shelf adds 12 bytes: "FLMNT/", "/<crc16>" and a null.
# Larger tags fit 160 - 12 = 148 bytes, the shelf reads no more.
MAX_TAG_DATA_BYTES = 140 - 12

# Filament weight of a fresh roll in grams
FRESH_ROLL_FILAMENT_WEIGHT = 1000
# Remaining filament below this share is shown as low, and very low
LOW_PERCENT = 25
VERY_LOW_PERCENT = 10


def remaining_percent(weight: int|None, initial_weight: int|None) -> int|None:
    """The remaining filament in percent of the full roll, None if the weight is not known.
    A full roll of FRESH_ROLL_FILAMENT_WEIGHT is assumed if initial_weight is not known."""
    initial = initial_weight or FRESH_ROLL_FILAMENT_WEIGHT
    if weight is None or weight <= 0 or initial <= 0:
        return None
    return max(0, min(100, round(100 * weight / initial)))


def remaining_color(percent: int) -> str:
    """CSS color of the ring showing the remaining filament"""
    if percent < VERY_LOW_PERCENT:
        return "var(--q-negative)"
    if percent < LOW_PERCENT:
        return "var(--q-warning)"
    return "var(--q-primary)"

# The services, as in SERVICES in the Makefile. The units are bambootags-<service>.service.
SERVICES: list[str] = ["backend", "rest", "printer", "web", "shelflog", "snitch"]
# Services that only get some of the buttons, the others get start, stop and restart
SERVICE_VERBS: dict[str, list[str]] = {
    # Only Restart: there would be no UI left to start it again
    "web": ["restart"],
    # Only Restart, the UI is useless while the backend is stopped
    "backend": ["restart"],
}
# The git checkout the web app runs from, shelfbackend/ is in it
GIT_DIR: str = str(Path(__file__).parent.parent.parent.resolve())
GIT_PULL_TIMEOUT = 120
SYSTEMCTL_TIMEOUT = 30


def read_filament_types() -> dict[str, str]:
    """Read the type code -> filament description mapping"""
    return Tag.read_filaments()


def lookup_spool_weight(spool_weights: list[dict[str, Any]], maker: str, type_code: str) -> int|None:
    """Look up the empty spool weight for maker and type in a GetSpoolWeightsResponse list,
    falling back to the maker default."""
    for tc in [type_code, ""]:
        for sw in spool_weights:
            if str(sw.get("maker", "")).strip().lower() == maker.strip().lower() and sw.get("type_code", "") == tc:
                return int(sw["empty_weight"])
    return None


def get_spool_weights(client: ShelfClient) -> list[dict[str, Any]]:
    response = client.exchange_message(messages.GetSpoolWeightsMessage())
    if isinstance(response, messages.GetSpoolWeightsResponse):
        return response.spool_weights
    logger.error(f"Failed to get spool weights from backend: {response}")
    return []


def get_filaments(client: ShelfClient) -> list[dict[str, Any]]|None:
    response = client.exchange_message(messages.GetFilamentsMessage())
    if not isinstance(response, messages.GetFilamentsResponse):
        logger.error(f"Failed to get filaments from backend: {response}")
        return None
    return response.filaments


def tag_bytes(tag: Tag) -> int:
    """Bytes of tag data, to compare with MAX_TAG_DATA_BYTES"""
    return len(tag.encode().encode("utf-8"))


def write_tag(client: ShelfClient, slot_index: int, tag: Tag) -> str|None:
    """Write a tag in a slot via the ESP32 tag reader, retrying a few times.
    Returns None on success or an error message."""
    too_long = tag_bytes(tag) - MAX_TAG_DATA_BYTES
    if too_long > 0:
        return f"The tag text is {too_long} byte{'s' if too_long > 1 else ''} too long, shorten the maker or color name"
    response = client.exchange_message(messages.GetShelfAddress())
    if not isinstance(response, messages.GetShelfAddressResponse) or response.shelf_address is None:
        logger.error("Failed to get shelf address from backend")
        return "Failed to get shelf address from backend"
    api = readerapi.ReaderAPI(response.shelf_address, response.rest_api_address)
    if not api.writes_named_tags():
        # It would write the tag in a format it cannot read back
        return "Update the shelf firmware before writing tags"
    for attempt in range(4):
        if attempt > 0:
            time.sleep(5)
        try:
            # Only the tag that was edited, the spool may have been swapped since
            if api.write_tag(slot_index+1, tag.encode(), tag.uid or None):
                return None
        except readerapi.TagRejected as e:
            # The shelf refused the data, eg. too long for the tag, retrying does not help
            return f"The shelf refused the tag: {e}"
    return "Failed to write tag"


def reboot_shelf(client: ShelfClient) -> str|None:
    """Reboot the shelf (ESP32) and wait for it to answer again. Returns None on success or an error message."""
    address = client.get_setting(SettingType.SHELF_ADDRESS)
    if not address:
        return "The shelf address is not set"
    if not readerapi.ReaderAPI(address).reboot_reader():
        return f"No answer from the shelf at {address}"
    return None


def crash_shelf(client: ShelfClient) -> str|None:
    """Crash the shelf (ESP32) on purpose and wait for it to answer again. Returns None on success or an error message."""
    address = client.get_setting(SettingType.SHELF_ADDRESS)
    if not address:
        return "The shelf address is not set"
    if not readerapi.ReaderAPI(address).crash_reader():
        return f"No answer from the shelf at {address}, firmware too old?"
    return None


def set_reader_enabled(client: ShelfClient, slot_number: int, enabled: bool) -> str|None:
    """Enable or disable the tag reader of a slot (1-4) by the user. Returns None on success or an error message."""
    address = client.get_setting(SettingType.SHELF_ADDRESS)
    if not address:
        return "The shelf address is not set"
    if not readerapi.ReaderAPI(address).set_reader_enabled(slot_number, enabled):
        return f"The shelf at {address} did not {'enable' if enabled else 'disable'} the reader, firmware too old?"
    return None


def reset_shelf_setup(client: ShelfClient) -> list[str]:
    """Make the shelf and the backend look like a new installation, for testing the setup: the
    shelf forgets the backend address and restarts, keeping its WiFi details, and the backend
    forgets the shelf address and restarts. Returns what went wrong, empty on success."""
    problems: list[str] = []
    address = client.get_setting(SettingType.SHELF_ADDRESS)
    if not address:
        problems.append("No shelf address set, the shelf was left alone")
    elif not readerapi.ReaderAPI(address).forget_backend():
        problems.append(f"The shelf at {address} did not forget its backend (firmware without /forgetbackend?)")
    if not update_setting(client, SettingType.SHELF_ADDRESS, ""):
        problems.append("The backend did not clear the shelf address")
    error = systemctl("restart", unit_name("backend"))
    if error is not None:
        problems.append(f"Restarting the backend failed: {error}")
    return problems


def backend_ok(response: messages.Message|None) -> tuple[bool, str]:
    """If a BackendResponse says OK, and the status to show if not"""
    if isinstance(response, messages.BackendResponse):
        return response.status == "OK", str(response.status)
    return False, "no response"


def update_setting(client: ShelfClient, setting: Any, value: str) -> bool:
    response = client.exchange_message(messages.UpdateSetting(setting, value))
    return isinstance(response, messages.UpdateSettingResponse) and response.success


def cloud_state(client: ShelfClient) -> messages.BambuCloudState|None:
    """The Bambu Cloud state, as checked by the backend, None if the backend did not answer"""
    response = client.exchange_message(messages.BambuGetCloudState())
    if not isinstance(response, messages.BambuGetCloudStateResponse):
        return None
    return response.state


def cloud_status_text(state: messages.BambuCloudState|None) -> str:
    if state is None:
        return "Unknown"
    if state == messages.BambuCloudState.LOGGED_IN:
        return "Logged in"
    if state == messages.BambuCloudState.LOGGED_OUT:
        return "Not logged in"
    return "Checking..."


def get_shelf_info(address: str) -> dict[str, str|None]:
    """The shelf name and firmware version, None for both if the shelf cannot be reached"""
    api = readerapi.ReaderAPI(address)
    if not api.ping():
        return {"name": None, "version": None}
    version_info = api.get_version()
    if version_info:
        return version_info
    return {"name": None, "version": None}


# A firmware version is its UTC build time and git revision, eg. "20261201-142530-6dd71ff"
FIRMWARE_VERSION_PATTERN = r"(\d{8}-\d{6})-[a-f0-9]{7}(?:-dirty)?"
# Firmware files are named bambootags-<version>.bin, as release.sh names them
FIRMWARE_PREFIX = "bambootags-"


def list_firmware() -> tuple[list[str], str|None]:
    """The firmware files in cfg.firmware_dir, newest first, and an error message if there are none"""
    firmware_dir = os.path.abspath(cfg.firmware_dir)
    if not os.path.isdir(firmware_dir):
        return [], f"Firmware directory {firmware_dir} not found."
    try:
        files = [fw for fw in os.listdir(firmware_dir)
                 if re.fullmatch(f"{FIRMWARE_PREFIX}{FIRMWARE_VERSION_PATTERN}\\.bin", fw)]
    except OSError as e:
        return [], f"Cannot read firmware directory {firmware_dir}: {e}"
    if len(files) == 0:
        return [], f"No firmware files ({FIRMWARE_PREFIX}*.bin) in {firmware_dir}."
    return sorted(files, reverse=True), None


def firmware_version(file_name: str) -> str:
    """The version of a firmware file, eg. "20261201-142530-6dd71ff" for bambootags-20261201-142530-6dd71ff.bin"""
    return file_name.removeprefix(FIRMWARE_PREFIX).removesuffix(".bin")


def firmware_file(version: str) -> str:
    """The file name of a firmware version, the reverse of firmware_version"""
    return f"{FIRMWARE_PREFIX}{version}.bin"


def newer_firmware(running_version: str|None) -> str|None:
    """The version of the newest firmware in the firmware directory if it was built later than the
    running one, else None. None also if the running version is not known or not in the usual form."""
    if running_version is None:
        return None
    running = re.fullmatch(FIRMWARE_VERSION_PATTERN, running_version)
    if running is None:
        return None
    files, _ = list_firmware()
    if not files:
        return None
    newest = firmware_version(files[0])
    newest_match = re.fullmatch(FIRMWARE_VERSION_PATTERN, newest)
    # The build time sorts as text
    if newest_match is not None and newest_match.group(1) > running.group(1):
        return newest
    return None


def unit_name(service: str) -> str:
    return f"bambootags-{service}.service"


def service_status() -> dict[str, str]:
    """The status of the services, eg. {"backend": "active (running)"}. Reading the status
    needs no privileges. Raises OSError if systemctl is missing, eg. when not run on Linux."""
    result = subprocess.run(["systemctl", "show", "--no-pager", "-p", "Id,LoadState,ActiveState,SubState"] + [unit_name(s) for s in SERVICES],
                            capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
    status: dict[str, str] = {}
    for service, block in zip(SERVICES, result.stdout.strip().split("\n\n")):
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if props.get("LoadState") == "not-found":
            status[service] = "not installed"
        else:
            status[service] = f"{props.get('ActiveState', '?')} ({props.get('SubState', '?')})"
    return status


def systemctl(verb: str, unit: str, no_block: bool = False) -> str|None:
    """Run systemctl verb unit, returns None on success or an error message. The services are
    system units, the polkit rule installed by 'make install' allows the service user to do this.
    no_block only queues the job: needed when it stops the web app, as systemctl runs in its
    service. It may still be stopped with the web app before it returns, which is a success."""
    command = ["systemctl", "--no-ask-password", verb, unit]
    if no_block:
        command.insert(1, "--no-block")
    try:
        # --no-ask-password: fail at once if polkit does not allow it instead of waiting for a password
        result = subprocess.run(command, capture_output=True, text=True, timeout=SYSTEMCTL_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if result.returncode == 0:
        return None
    if no_block and result.returncode == -signal.SIGTERM:
        # The job was queued and systemd is stopping the web app, systemctl along with it
        return None
    error = result.stderr.strip() or f"exit code {result.returncode}"
    if "authentication" in error.lower() or "access denied" in error.lower():
        error = "Not allowed, is the polkit rule installed ('make install')?"
    return error


def run_git(*args: str, timeout: float = 10) -> subprocess.CompletedProcess[str]:
    """Run git in GIT_DIR, never asking for credentials (it would wait for ever)"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
    return subprocess.run(["git", "-C", GIT_DIR, *args], capture_output=True, text=True, timeout=timeout, env=env)


def git_version() -> str:
    """The branch, commit and commit date of the checkout, eg. "master 54bf674 2026-11-17 14:32",
    with "(modified)" if there are uncommitted changes"""
    try:
        branch = run_git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        commit = run_git("log", "-1", "--format=%h %cd", "--date=format:%Y-%m-%d %H:%M").stdout.strip()
        modified = run_git("status", "--porcelain", "--untracked-files=no").stdout.strip() != ""
    except (OSError, subprocess.SubprocessError) as e:
        logger.error(f"Cannot get the git version: {e}")
        return "unknown"
    if not commit:
        return "unknown"
    return f"{branch} {commit}{' (modified)' if modified else ''}"


def git_pull() -> tuple[bool, str]:
    """git pull --ff-only, returns success and the output"""
    try:
        result = run_git("pull", "--ff-only", timeout=GIT_PULL_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    return result.returncode == 0, (result.stdout + result.stderr).strip()
