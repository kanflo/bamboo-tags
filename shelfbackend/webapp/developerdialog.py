"""The Developer Tools dialog, shown in the Settings page with developer_mode in the config file."""

import json
import logging
import subprocess
import time
from typing import Any, Awaitable, Callable

from nicegui import run, ui

import messages
import portable
from webapp.backendlink import link
from webapp.common import SERVICES, SERVICE_VERBS, git_pull, git_version, crash_shelf, reboot_shelf, reset_shelf_setup, service_status, set_reader_enabled, systemctl, unit_name, update_setting
from settings import SettingType
from webapp.widgets import FormDialog

logger = logging.getLogger(__name__)

# How often the service status is refreshed while the dialog is shown, in seconds
STATUS_INTERVAL = 2.0

# Icon, color and tooltip of the service buttons, by verb
BUTTONS: dict[str, tuple[str, str, str]] = {
    "start": ("play_arrow", "positive", "Start"),
    "stop": ("stop", "negative", "Stop"),
    "restart": ("restart_alt", "primary", "Restart"),
}
# Stack headroom under this many bytes is shown as a warning
STACK_LOW_BYTES = 512
# The crash counters of a health report, see esp32-tags/main/health.c
CRASH_COUNTERS = (("panics", "panics"), ("watchdogs", "watchdog resets"), ("brownouts", "brownouts"),
                  ("network_restarts", "network restarts"))


def format_duration(seconds: int) -> str:
    """A duration, eg. "3 d 4 h", "2 h 5 min" or "42 s"."""
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes} min"
    return f"{secs} s"


def stack_entries(report: dict[str, Any]) -> list[tuple[str, int, bool]]:
    """The tasks' least stack headroom as (task, bytes, low), tightest first"""
    stacks = report.get("stack_free_min")
    if not isinstance(stacks, dict):
        return []
    return [(name, free, free < STACK_LOW_BYTES)
            for free, name in sorted((free, name) for name, free in stacks.items() if isinstance(free, int))]


def counted(n: int, things: str) -> str:
    """"1 panic", "2 panics": things is the plural, ending in s"""
    return f"{n} {things[:-1] if n == 1 else things}"


NO_REPORT_TEXT = ("No health report from the shelf since the backend started. The shelf sends one every "
                  "5 minutes, the first when the backend has answered its first heartbeat after a start.")


# The label of the row with the restart and crash counters starts with this, it has a Reset button
COUNTERS_LABEL = "Since "
# The label of the row with the tag readers' states and fault counters, it has a Reset button
READERS_LABEL = "Readers"


def health_lines(report: dict[str, Any], received_at: float, now: float,
                 counters_reset: dict[str, Any]|None = None,
                 reader_counters_reset: dict[str, Any]|None = None) -> list[tuple[str, str, bool]]:
    """The shelf health report as (label, value, warning) rows for the dialog. With counters_reset,
    the counts at a reset (see messages.ResetShelfCounters), the restarts and crashes since then.
    With reader_counters_reset (see messages.ResetReaderCounters), the readers' faults since then."""
    def number(key: str, source: dict[str, Any] = report) -> int|None:
        value = source.get(key)
        return value if isinstance(value, int) else None

    rows: list[tuple[str, str, bool]] = []
    uptime = number("uptime_s")
    if uptime is not None:
        # The report is up to 5 minutes old
        uptime += max(0, int(now - received_at))
        rows.append(("Uptime", format_duration(uptime), False))
    reason = report.get("reset_reason")
    if isinstance(reason, str):
        rows.append(("Started by", reason, reason in messages.SHELF_CRASH_REASONS))
    starts = number("starts")
    if starts is not None:
        reset_at = counters_reset.get("reset_at") if counters_reset is not None else None
        if counters_reset is not None and isinstance(reset_at, (int, float)):
            def since(key: str) -> int:
                base = counters_reset.get(key)
                return max(0, (number(key) or 0) - (base if isinstance(base, int) else 0))
            crashes = [counted(since(key), what) for key, what in CRASH_COUNTERS if since(key)]
            label = COUNTERS_LABEL + time.strftime("%Y-%m-%d %H:%M", time.localtime(reset_at))
            text = counted(since("starts"), "restarts")
        else:
            crashes = [counted(number(key) or 0, what) for key, what in CRASH_COUNTERS if number(key)]
            label = COUNTERS_LABEL + "power on"
            text = counted(starts, "starts")
        rows.append((label, text + (", " + ", ".join(crashes) if crashes else ", no crashes"), bool(crashes)))
    heap, heap_min = number("heap_free"), number("heap_min_free")
    if heap is not None:
        text = f"{heap // 1024} kB free"
        if heap_min is not None:
            text += f", least {heap_min // 1024} kB"
        rows.append(("Memory", text, False))
    tightest = stack_entries(report)
    if tightest:
        rows.append(("Stack headroom", ", ".join(f"{name} {free}" for name, free, _ in tightest) + " bytes",
                     any(low for _, _, low in tightest)))
    rssi, disconnects = report.get("wifi_rssi"), number("wifi_disconnects")
    wifi: list[str] = []
    if isinstance(rssi, int):
        wifi.append(f"{rssi} dBm")
    if disconnects is not None:
        wifi.append(f"{disconnects} disconnects" + (f", last reason {report.get('wifi_last_disconnect_reason')}" if disconnects else ""))
    if wifi:
        rows.append(("WiFi", ", ".join(wifi), bool(disconnects)))
    slots = report.get("slots")
    if isinstance(slots, list):
        parts: list[str] = []
        errors = False
        for index, slot in enumerate(slots):
            if isinstance(slot, dict):
                read, failed = number("tags_read", slot) or 0, number("read_errors", slot) or 0
                parts.append(f"{index + 1}: {read}" + (f" ({failed} failed)" if failed else ""))
                errors = errors or failed > 0
        mutex = number("mutex_timeouts")
        text = ", ".join(parts)
        if mutex:
            text += f"; {mutex} mutex timeouts"
        rows.append(("Tags read", text, errors or bool(mutex)))
    if isinstance(slots, list):
        readers: list[str] = []
        problems = False
        base_slots = reader_counters_reset.get("slots") if reader_counters_reset is not None else None
        reset_at = reader_counters_reset.get("reset_at") if reader_counters_reset is not None else None
        for index, slot in enumerate(slots):
            if not isinstance(slot, dict) or not isinstance(slot.get("reader"), str):
                continue

            def since(key: str) -> int:
                """The count since the reset, all of it if not reset"""
                base = base_slots[index] if isinstance(base_slots, list) and index < len(base_slots) else None
                base_count = base.get(key) if isinstance(base, dict) else None
                return max(0, (number(key, slot) or 0) - (base_count if isinstance(base_count, int) else 0))

            state: str = slot["reader"]
            text = f"{index + 1} {state}"
            details: list[str] = []
            if since("disabled_count"):
                details.append(f"disabled {since('disabled_count')}x")
            if since("reader_errors"):
                details.append(f"{since('reader_errors')} errors")
            if details:
                text += f" ({', '.join(details)})"
            readers.append(text)
            problems = problems or state != "ok" or bool(since("disabled_count"))
        if readers:
            text = ", ".join(readers)
            if isinstance(reset_at, (int, float)):
                text += time.strftime("; faults since %Y-%m-%d %H:%M", time.localtime(reset_at))
            rows.append((READERS_LABEL, text, problems))
    version = report.get("version")
    if isinstance(version, str):
        rows.append(("Firmware", f"{version}, ESP-IDF {report.get('idf_version', '?')}", False))
    rows.append(("Reported", time.strftime("%H:%M:%S", time.localtime(received_at)), now - received_at > 11 * 60))
    return rows


def crash_lines(last_crash: dict[str, Any]|None, now: float) -> list[tuple[str, str, bool]]:
    """The last crash of the shelf as (label, value, warning) rows, a warning within a day"""
    if not isinstance(last_crash, dict) or not isinstance(last_crash.get("crash"), dict):
        return [("Last crash", "none reported", False)]
    crash: dict[str, Any] = last_crash["crash"]
    received_at = last_crash.get("received_at")
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(received_at)) if isinstance(received_at, (int, float)) else "?"
    recent = isinstance(received_at, (int, float)) and now - received_at < 24 * 3600
    rows = [("Last crash", f"{when}, task {crash.get('task', '?')} at {crash.get('pc', '?')}", recent)]
    backtrace = crash.get("backtrace")
    if isinstance(backtrace, list) and backtrace:
        text = " ".join(a for a in backtrace if isinstance(a, str))
        if crash.get("backtrace_corrupted"):
            text += " (corrupted)"
        rows.append(("Backtrace", text, False))
    rows.append(("Crashed firmware", f"{last_crash.get('version', '?')}, ELF SHA256 {crash.get('elf_sha256', '?')}...", False))
    return rows


def crash_report(last_crash: dict[str, Any]) -> tuple[str, str]:
    """The last crash of the shelf as a text file to download, (file name, text): a summary, the
    command that decodes the backtrace and the crash as the backend keeps it"""
    crash: dict[str, Any] = last_crash.get("crash") if isinstance(last_crash.get("crash"), dict) else {}
    version = last_crash.get("version", "unknown")
    received_at = last_crash.get("received_at")
    stamp = time.localtime(received_at) if isinstance(received_at, (int, float)) else None
    backtrace = crash.get("backtrace")
    addresses = " ".join(a for a in backtrace if isinstance(a, str)) if isinstance(backtrace, list) else ""
    lines = [
        "Bamboo Tags shelf crash",
        f"Reported:  {time.strftime('%Y-%m-%d %H:%M:%S', stamp) if stamp else '?'}",
        f"Firmware:  {version}, ELF SHA256 {crash.get('elf_sha256', '?')}...",
        f"Task:      {crash.get('task', '?')}",
        f"PC:        {crash.get('pc', '?')}",
        f"Exception: cause {crash.get('exc_cause', '?')}, address {crash.get('exc_vaddr', '?')}",
        f"Backtrace: {addresses or 'none'}" + (" (corrupted)" if crash.get("backtrace_corrupted") else ""),
        "",
    ]
    if addresses:
        lines += ["Decode the backtrace in esp32-tags/:",
                  f"xtensa-esp32s3-elf-addr2line -pfiaC -e release/bambootags-{version}.elf {addresses}", ""]
    lines += ["As reported:", json.dumps(last_crash, indent=4, sort_keys=True), ""]
    name = f"shelf-crash-{time.strftime('%Y%m%d-%H%M%S', stamp) if stamp else 'unknown'}.txt"
    return name, "\n".join(lines)


STATUS_COLORS: dict[str, str] = {"active": "positive", "failed": "negative", "activating": "warning", "deactivating": "warning"}


class DeveloperDialog:
    """Developer mode and verbose logging of the backend and of the shelf, the status of the
    services with buttons for starting, stopping and restarting them, a button that reboots the
    shelf and git pull of the checkout. on_saved(developer_mode, backend_verbose, shelf_verbose) is
    awaited when a switch is flipped, which takes effect at once, and returns an error message or
    None. A verbose setting is None if unchanged."""

    def __init__(self, host: ui.element):
        self.on_saved: Callable[[bool, bool|None, bool|None], Awaitable[str|None]]|None = None
        self.host = host
        self.verbose_logging: bool = logging.getLogger().getEffectiveLevel() <= logging.DEBUG
        # Read from the backend in open(), None if that failed
        self.shelf_verbose_logging: bool|None = None
        self.applied_developer_mode: bool = link.developer_mode
        # The SHELF_LOG_RC522 setting in effect, None until read from the backend
        self.rc522_logging: bool|None = None
        # Set while the switches are set by the code, not flipped by the user
        self.setting_switches = False
        # The status line shows a switch that failed
        self.switch_error = False
        self.busy = False
        self.active_states: dict[str, str|None] = {s: None for s in SERVICES}
        self.status_labels: dict[str, ui.label] = {}
        self.service_buttons: dict[str, dict[str, ui.button]] = {}

        self.d = FormDialog(host, "Developer tools", width="38rem")
        with self.d.body:
            with ui.tabs().props("dense no-caps align=left").classes("w-full") as tabs:
                logging_tab = ui.tab("Logging", icon="tune")
                shelf_tab = ui.tab("Shelf", icon="monitor_heart")
                services_tab = ui.tab("Services", icon="dns")
                git_tab = ui.tab("Version" if portable.PORTABLE else "Git", icon="commit")
                # No systemd in the portable version
                services_tab.visible = not portable.PORTABLE
            # The same height for all tabs, so that the dialog does not jump when switching
            with ui.tab_panels(tabs, value=logging_tab).props("keep-alive").classes("w-full min-h-[24rem]"):
                with ui.tab_panel(logging_tab).classes("px-0 py-2 gap-1"):
                    self.developer_mode = ui.switch("Developer mode", value=link.developer_mode, on_change=self.switch_flipped)
                    ui.label("Shows developer tools, eg. a button that erases a tag.").classes("text-caption opacity-70 -mt-2 ml-12")
                    ui.label("Verbose logging").classes("text-subtitle2 mt-3")
                    self.verbose = ui.switch("Backend", value=self.verbose_logging, on_change=self.switch_flipped)
                    ui.label("Debug logging in all services.") \
                        .classes("text-caption opacity-70 -mt-2 ml-12")
                    self.shelf_verbose = ui.switch("Shelf", value=False, on_change=self.switch_flipped)
                    self.shelf_verbose.set_enabled(False)
                    ui.label("Debug log lines from the shelf to the shelf log.") \
                        .classes("text-caption opacity-70 -mt-2 ml-12")
                    self.rc522_switch = ui.switch("rc522 debug lines", value=False, on_change=self.rc522_flipped).classes("ml-8")
                    self.rc522_switch.set_enabled(False)
                    ui.label("Also log the debug lines of the tag reader driver, most of the shelf's debug log. "
                             "Needs Shelf on.").classes("text-caption opacity-70 -mt-2 ml-20")

                with ui.tab_panel(shelf_tab).classes("px-0 py-2 gap-3"):
                    self.health_grid = ui.grid(columns="auto 1fr").classes("w-full gap-x-4 gap-y-0 text-sm")
                    with self.health_grid:
                        ui.label(NO_REPORT_TEXT).classes("opacity-70 col-span-2")
                    with ui.row().classes("gap-2"):
                        self.reboot_button = ui.button("Reboot shelf", icon="power_settings_new", on_click=self.reboot) \
                            .props("no-caps outline color=negative")
                        self.reset_button = ui.button("Reset shelf setup", icon="restart_alt", on_click=self.confirm_reset) \
                            .props("no-caps outline color=negative")
                        self.crash_button = ui.button("Crash shelf", icon="bug_report", on_click=self.confirm_crash) \
                            .props("no-caps outline color=negative")
                    with ui.row().classes("items-center gap-1"):
                        ui.label("Disable reader").classes("text-sm opacity-70 mr-1")
                        self.disable_buttons = [
                            ui.button(str(n), on_click=lambda n=n: self.disable_reader(n))
                                .props("no-caps outline dense color=negative padding='0 10px'")
                                .tooltip(f"Disable the tag reader of slot {n}, to test. Try again on the main page enables it.")
                            for n in range(1, 5)]

                with ui.tab_panel(services_tab).classes("px-0 py-2"):
                    with ui.list().props("dense separator").classes("w-full"):
                        for service in SERVICES:
                            self._service_row(service)

                with ui.tab_panel(git_tab).classes("px-0 py-2 gap-2"):
                    with ui.row().classes("w-full items-center no-wrap gap-2"):
                        self.git_label = ui.label("...").classes("flex-1 font-mono text-sm")
                        self.pull_button = ui.button(icon="download", on_click=self.pull).props("flat round color=primary").tooltip("git pull")
                    self.git_output = ui.label("").classes("w-full whitespace-pre-wrap font-mono text-xs max-h-60 overflow-auto")
                    self.restart_all_button = ui.button("Restart all services", icon="restart_alt", on_click=self.restart_all).props("no-caps outline")
                    self.restart_all_button.visible = False
        if portable.PORTABLE:
            # There is no checkout to pull, and the reset restarts the backend with systemctl
            self.pull_button.visible = False
            self.reset_button.visible = False
        self.d.add_close_button("Close")
        with self.d.body:
            self.timer = ui.timer(STATUS_INTERVAL, self.update_status, active=not portable.PORTABLE)
        self.d.on_closed.append(self.timer.cancel)

    def _service_row(self, service: str):
        self.service_buttons[service] = {}
        with ui.item().classes("px-1"):
            with ui.item_section():
                ui.item_label(service)
            with ui.item_section():
                self.status_labels[service] = ui.label("...").classes("text-sm")
            with ui.item_section().props("side").classes("w-28"):
                with ui.row().classes("gap-0 no-wrap w-full justify-end"):
                    for verb in SERVICE_VERBS.get(service, list(BUTTONS)):
                        icon, color, tooltip = BUTTONS[verb]
                        button = ui.button(icon=icon, on_click=lambda s=service, v=verb: self.run_systemctl(s, v)) \
                            .props(f"flat round dense color={color}").tooltip(f"{tooltip} {service}")
                        self.service_buttons[service][verb] = button

    async def open(self):
        self.d.open()
        response = await run.io_bound(link.client.exchange_message, messages.GetShelfDebugMode())
        if isinstance(response, messages.ShelfDebugModeResponse):
            self.shelf_verbose_logging = response.enabled
            self.setting_switches = True
            try:
                self.shelf_verbose.value = response.enabled
            finally:
                self.setting_switches = False
            self.shelf_verbose.set_enabled(True)
        value = await run.io_bound(link.client.get_setting, SettingType.SHELF_LOG_RC522)
        self.rc522_logging = (value or "").lower() == "true"
        self.setting_switches = True
        try:
            self.rc522_switch.value = self.rc522_logging
        finally:
            self.setting_switches = False
        self._update_rc522_switch()
        await self.update_health()
        self.git_label.text = await run.io_bound(git_version)

    async def update_health(self):
        """Show the shelf's latest health report, the shelf sends one every 5 minutes"""
        response = await run.io_bound(link.client.exchange_message, messages.GetShelfHealth())
        if not isinstance(response, messages.ShelfHealthResponse):
            return
        rows: list[tuple[str, str, bool]] = []
        stacks: list[tuple[str, int, bool]] = []
        if response.report is not None and response.received_at is not None:
            rows += health_lines(response.report, response.received_at, time.time(), response.counters_reset,
                                 response.reader_counters_reset)
            stacks = stack_entries(response.report)
        if rows or response.last_crash is not None:
            # The last crash is kept by the backend, also before the first report since its start
            rows += crash_lines(response.last_crash, time.time())
        last_crash = response.last_crash if isinstance(response.last_crash, dict) and isinstance(response.last_crash.get("crash"), dict) else None
        if not rows:
            return
        self.health_grid.clear()
        with self.health_grid:
            if response.report is None:
                # Only the last crash, kept by the backend
                ui.label(NO_REPORT_TEXT).classes("opacity-70 col-span-2")
            for label, value, warning in rows:
                ui.label(label).classes("opacity-70")
                if label == "Stack headroom" and stacks:
                    # Only the tasks that are low in red, not the whole list
                    with ui.row().classes("gap-0 items-baseline"):
                        for i, (name, free, low) in enumerate(stacks):
                            last = i == len(stacks) - 1
                            ui.label(f"{name} {free}" + (" bytes" if last else ", ")).classes(
                                "whitespace-pre" + (" text-negative" if low else ""))
                elif label.startswith(COUNTERS_LABEL):
                    with ui.row().classes("items-center gap-2 no-wrap"):
                        ui.label(value).classes("text-negative" if warning else "")
                        ui.button("Reset", on_click=self.reset_counters) \
                            .props("no-caps flat dense color=primary padding='0 6px'") \
                            .tooltip("Count restarts and crashes from now on. The shelf keeps counting since power on.")
                elif label == READERS_LABEL:
                    with ui.row().classes("items-center gap-2 no-wrap"):
                        ui.label(value).classes("text-negative" if warning else "")
                        ui.button("Reset", on_click=self.reset_reader_counters) \
                            .props("no-caps flat dense color=primary padding='0 6px'") \
                            .tooltip("Count the readers' errors and disables from now on. The shelf counts since it started.")
                elif label == "Last crash" and last_crash is not None:
                    with ui.row().classes("items-center gap-2 no-wrap"):
                        ui.label(value).classes("text-negative" if warning else "")
                        ui.button("Download", on_click=lambda crash=last_crash: self.download_crash(crash)) \
                            .props("no-caps flat dense color=primary padding='0 6px'") \
                            .tooltip("The crash as a text file, with the command that decodes the backtrace")
                else:
                    ui.label(value).classes(("text-negative " if warning else "") + ("font-mono text-xs" if label == "Backtrace" else ""))

    def _update_buttons(self):
        """Enable the buttons that make sense for the state of each service: no Start when it is
        running, no Stop when it is stopped. All are disabled while a command runs."""
        for service, buttons in self.service_buttons.items():
            state = self.active_states[service]
            enabled = {
                "start": state in ("inactive", "failed"),
                "stop": state in ("active", "activating", "reloading"),
                "restart": state is not None and state != "not-found",
            }
            for verb, button in buttons.items():
                button.set_enabled(enabled[verb] and not self.busy)

    async def update_status(self):
        if self.busy:
            return
        try:
            status = await run.io_bound(service_status)
        except (OSError, subprocess.SubprocessError) as e:
            logger.error(f"Cannot get the service status: {e}")
            for label in self.status_labels.values():
                label.text = "unavailable"
            self.active_states = {s: None for s in SERVICES}
            self._update_buttons()
            self.d.done("systemctl is not available.")
            self.timer.cancel()
            return
        if status is None:
            # io_bound returns None when cancelled, eg. the page was closed
            return
        for service, label in self.status_labels.items():
            text = status.get(service, "?")
            label.text = text
            label.classes(replace=f"text-sm text-{STATUS_COLORS.get(text.split(' ')[0], 'grey')}")
            self.active_states[service] = "not-found" if text == "not installed" else text.split(" ")[0]
        self._update_buttons()

    def _set_busy(self, busy: bool):
        self.busy = busy
        self.pull_button.set_enabled(not busy)
        self.restart_all_button.set_enabled(not busy)
        self.reboot_button.set_enabled(not busy)
        for button in self.disable_buttons:
            button.set_enabled(not busy)
        self.reset_button.set_enabled(not busy)
        self.crash_button.set_enabled(not busy)
        self._update_buttons()

    async def run_systemctl(self, service: str, verb: str):
        if self.busy:
            return
        self._set_busy(True)
        if service == "web":
            self.d.busy("Restarting the web app, the page reconnects in a few seconds.")
        else:
            self.d.busy(f"{verb.capitalize()}ing {service}.")
        logger.info(f"Running systemctl {verb} {unit_name(service)}")
        error = await run.io_bound(systemctl, verb, unit_name(service), service == "web")
        if error is None:
            self.d.done(f"{service}: {verb} done at {time.strftime('%H:%M:%S')}.")
        else:
            logger.error(f"systemctl {verb} {unit_name(service)} failed: {error}")
            self.d.done(f"{service}: {verb} failed: {error}")
        self._set_busy(False)
        await self.update_status()

    async def reboot(self):
        """Reboot the shelf (ESP32) via its /restart endpoint"""
        if self.busy:
            return
        self._set_busy(True)
        self.d.busy("Rebooting the shelf.")
        logger.info("Rebooting the shelf")
        error = await run.io_bound(reboot_shelf, link.client)
        if error is None:
            self.d.done(f"The shelf rebooted at {time.strftime('%H:%M:%S')}.")
        else:
            logger.error(f"Rebooting the shelf failed: {error}")
            self.d.done(f"Rebooting the shelf failed: {error}")
        self._set_busy(False)

    async def disable_reader(self, slot_number: int):
        """Disable the tag reader of a slot by the user, to test how a disabled reader is shown"""
        if self.busy:
            return
        self._set_busy(True)
        error = await run.io_bound(set_reader_enabled, link.client, slot_number, False)
        if error is None:
            self.d.done(f"Disabled the tag reader of slot {slot_number}.")
        else:
            logger.error(f"Disabling the tag reader of slot {slot_number} failed: {error}")
            self.d.done(f"Disabling the reader failed: {error}")
        self._set_busy(False)

    async def reset_counters(self):
        """Count the shelf's restarts and crashes from now on"""
        response = await run.io_bound(link.client.exchange_message, messages.ResetShelfCounters())
        if not isinstance(response, messages.BackendResponse) or response.status != "OK":
            ui.notify("Failed to reset the counters" + (f": {response.status}" if isinstance(response, messages.BackendResponse) else ""),
                      type="warning")
        await self.update_health()

    def download_crash(self, last_crash: dict[str, Any]):
        """Download the last crash of the shelf as a text file, see crash_report"""
        name, text = crash_report(last_crash)
        ui.download.content(text, name, "text/plain")

    async def reset_reader_counters(self):
        """Count the tag readers' errors and disables from now on"""
        response = await run.io_bound(link.client.exchange_message, messages.ResetReaderCounters())
        if not isinstance(response, messages.BackendResponse) or response.status != "OK":
            ui.notify("Failed to reset the reader counters" + (f": {response.status}" if isinstance(response, messages.BackendResponse) else ""),
                      type="warning")
        await self.update_health()

    def confirm_crash(self):
        """Crash the shelf on purpose after asking, to test the core dump"""
        if self.busy:
            return
        confirm = FormDialog(self.host, "Crash shelf", width="28rem")
        with confirm.body:
            ui.label("Crash the shelf on purpose, to test its core dump?")
            ui.label("The shelf writes to address 0 and restarts with a core dump. Its first health report "
                     "after the restart carries the crash, shown here as the last crash a few seconds later.") \
                .classes("text-caption opacity-70")

        async def crash():
            confirm.close()
            self._set_busy(True)
            self.d.busy("Crashing the shelf.")
            logger.info("Crashing the shelf on purpose")
            error = await run.io_bound(crash_shelf, link.client)
            if error is None:
                self.d.done(f"The shelf crashed and restarted at {time.strftime('%H:%M:%S')}.")
            else:
                logger.error(f"Crashing the shelf failed: {error}")
                self.d.done(f"Crashing the shelf failed: {error}")
            self._set_busy(False)
            await self.update_health()

        confirm.add_close_button()
        confirm.add_button("Crash", crash, primary=True, color="negative")
        confirm.open()

    def confirm_reset(self):
        """Reset the shelf setup after asking, see reset_shelf_setup"""
        if self.busy:
            return
        confirm = FormDialog(self.host, "Reset shelf setup", width="28rem")
        with confirm.body:
            ui.label("Make the shelf and the backend look like a new installation, for testing the setup?")
            ui.label("The shelf forgets the backend and restarts, keeping its WiFi details and name. "
                     "The backend forgets the shelf address and restarts. With one shelf on the network, "
                     "the backend finds it again within a minute.").classes("text-caption opacity-70")

        async def reset():
            confirm.close()
            self._set_busy(True)
            self.d.busy("Resetting the shelf setup.")
            logger.info("Resetting the shelf setup")
            problems = await run.io_bound(reset_shelf_setup, link.client)
            if problems is None:
                # Cancelled, eg. the page was closed
                return
            if problems:
                logger.error(f"Resetting the shelf setup: {'; '.join(problems)}")
                self.d.done("Reset the shelf setup with problems: " + "; ".join(problems) + ".")
            else:
                self.d.done(f"Reset the shelf setup at {time.strftime('%H:%M:%S')}. The main page shows the setup guide.")
            self._set_busy(False)

        confirm.add_close_button()
        confirm.add_button("Reset", reset, primary=True, color="negative")
        confirm.open()

    async def pull(self):
        if self.busy:
            return
        self._set_busy(True)
        self.git_output.text = ""
        self.d.busy("Pulling.")
        before = await run.io_bound(git_version)
        result = await run.io_bound(git_pull)
        if result is None:
            # Cancelled, the page was closed
            self._set_busy(False)
            return
        ok, output = result
        self.git_output.text = output
        after = await run.io_bound(git_version)
        if not ok:
            logger.error(f"git pull failed: {output}")
            self.d.done("git pull failed.")
        elif after != before:
            self.d.done("Pulled, restart the services to run the new code.")
            self.restart_all_button.visible = True
        else:
            self.d.done("Already up to date.")
        self.git_label.text = after
        self._set_busy(False)

    async def restart_all(self):
        """Restart all running services by restarting bambootags.target, its services are PartOf it"""
        if self.busy:
            return
        self._set_busy(True)
        self.d.busy("Restarting all services, the page reconnects in a few seconds.")
        # Without waiting, the web app is one of the services
        error = await run.io_bound(systemctl, "restart", "bambootags.target", True)
        if error is not None:
            self.d.done(f"Restarting all services failed: {error}")
        else:
            self.d.done(f"Restarting all services, started at {time.strftime('%H:%M:%S')}.")
            self.restart_all_button.visible = False
        self._set_busy(False)

    def _update_rc522_switch(self):
        """The rc522 switch only matters while the shelf sends debug lines"""
        self.rc522_switch.set_enabled(self.rc522_logging is not None and bool(self.shelf_verbose_logging))

    async def rc522_flipped(self, _event: Any = None):
        """Log the shelf's rc522 debug lines or not, at once"""
        log_rc522 = bool(self.rc522_switch.value)
        if self.setting_switches or self.rc522_logging is None or log_rc522 == self.rc522_logging:
            return
        if await run.io_bound(update_setting, link.client, SettingType.SHELF_LOG_RC522, str(log_rc522)):
            self.rc522_logging = log_rc522
            if self.switch_error:
                self.d.done("")
                self.switch_error = False
            return
        self.d.done("Failed to save the rc522 logging setting in the backend.")
        self.switch_error = True
        self.setting_switches = True
        try:
            self.rc522_switch.value = self.rc522_logging
        finally:
            self.setting_switches = False

    async def switch_flipped(self, _event: Any = None):
        """Apply the switches at once. On failure they are set back to what is in effect."""
        if self.setting_switches or self.on_saved is None:
            return
        developer_mode = bool(self.developer_mode.value)
        backend_verbose = bool(self.verbose.value)
        shelf_verbose = bool(self.shelf_verbose.value)
        if (developer_mode == self.applied_developer_mode and backend_verbose == self.verbose_logging and
                (self.shelf_verbose_logging is None or shelf_verbose == self.shelf_verbose_logging)):
            # Nothing to change, eg. the event of a switch set back after a failure, which may come
            # after setting_switches is cleared
            return
        error = await self.on_saved(
            developer_mode,
            backend_verbose if backend_verbose != self.verbose_logging else None,
            shelf_verbose if self.shelf_verbose_logging is not None and shelf_verbose != self.shelf_verbose_logging else None)
        if error is not None:
            self.d.done(error)
            self.switch_error = True
            self.setting_switches = True
            try:
                self.developer_mode.value = self.applied_developer_mode
                self.verbose.value = self.verbose_logging
                if self.shelf_verbose_logging is not None:
                    self.shelf_verbose.value = self.shelf_verbose_logging
            finally:
                self.setting_switches = False
            return
        self.applied_developer_mode = developer_mode
        self.verbose_logging = backend_verbose
        if self.shelf_verbose_logging is not None:
            self.shelf_verbose_logging = shelf_verbose
        self._update_rc522_switch()
        if self.switch_error:
            self.d.done("")
            self.switch_error = False
