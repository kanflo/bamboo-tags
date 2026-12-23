"""The Settings page"""

import asyncio
import logging
import re
import time

from nicegui import background_tasks, run, ui

from client import set_debug_mode
from settings import BackendSettings, SettingType
from bambooconfig import cfg
import firmwarereleases
import messages
import readerapi
import shelfdiscovery
from webapp.backendlink import link
from webapp.common import cloud_status_text, firmware_file, firmware_version, get_shelf_info, list_firmware, newer_firmware, update_setting
from webapp.clouddialog import CloudLoginDialog
from webapp.developerdialog import DeveloperDialog
from webapp.widgets import FormDialog, attention_dot, content, frame, setting_item

logger = logging.getLogger(__name__)

# Seconds between pings of the shelf
SHELF_POLL_INTERVAL = 5.0
OTA_START_TIMEOUT = 15  # Seconds to wait for OTA to start
# The backend ends an upgrade that has had no progress for 30 s (OTA_STALL_TIMEOUT in
# app_backend.py), so the dialog waits as long as the backend says it runs: an upgrade over a slow
# WiFi may take minutes. This is a last resort, should the backend never end it.
OTA_UPDATE_MAX_TIME = 30 * 60
OTA_RESYNC_TIMEOUT = 20  # Seconds to wait for the shelf to come back online after OTA
# After a cancelled or failed upgrade the shelf restarts too, it may first have to give up on a stalled download
OTA_RESTART_TIMEOUT = 60
# The shelf name is its hostname, the shelf firmware refuses other names
SHELF_NAME_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


async def countdown_close(d: FormDialog, seconds: int = 3, message: str = "Success 🎉"):
    for i in range(seconds, 0, -1):
        d.done(f"{message} Closing in {i} second{'s' if i != 1 else ''}.")
        await asyncio.sleep(1)
    d.close()


# How long the address dialog waits for a new shelf to connect, in seconds
CONNECT_TIMEOUT = 30


async def wait_for_shelf(d: FormDialog, address: str, previous: str|None, last_seen_before: float):
    """Show the progress of a shelf change until the new shelf sends a heartbeat. The backend tells
    the previous shelf to forget it, that shelf restarts and then waits for a backend.
    last_seen_before is the shelf's esp32_last_seen before the change: a heartbeat after the
    change sets another time. Not a change of the connected state, the new shelf may answer
    within a second and the web app may never see it disconnected."""
    released = f" {previous} restarts and then blinks green while it waits for a backend." if previous else ""
    d.busy(f"Waiting for {address} to connect.{released}")
    start = time.time()
    while time.time() - start < CONNECT_TIMEOUT:
        await asyncio.sleep(0.5)
        shelf = link.shelf
        if shelf is not None and shelf.esp32_is_connected and shelf.esp32_last_seen != last_seen_before:
            d.done(f"{address} is connected, its LEDs now show its slots.{released}")
            await asyncio.sleep(3)
            d.close()
            return
    d.done(f"{address} has not connected yet. If its red LEDs flash, it cannot reach this backend, "
           "check its log. The backend keeps trying.")
    d.set_buttons_enabled(True)


class SettingsPage:
    def __init__(self, choose_shelf: bool = False):
        self.shelf_address: str|None = None
        self.shelf_name: str|None = None
        self.firmware_version: str|None = None
        self.last_seen: float|None = None
        self.polling = False
        self.version = -1

        frame("Settings", back=True)
        self.dialog_host = ui.element("div")
        with content().classes("max-w-2xl", remove="max-w-5xl"):
            with self.section("Shelf", "shelves"):
                _, self.address_label = setting_item("Address", "...", self.edit_shelf_address)
                self.name_item, self.name_label = setting_item("Shelf name", "...", self.edit_shelf_name)
                self.identify_item, self.identify_label = setting_item("Identify", "Blink the shelf LEDs", self.identify)
                _, self.last_seen_label = setting_item("Last seen", "...")
                self.firmware_item, self.firmware_label = setting_item("Firmware version", "...", self.shelf_ota)
                # A red dot before the version when there is newer firmware
                self.firmware_dot = self.dot_before(self.firmware_label)
            with self.section("Printer", "print"):
                _, self.printer_label = setting_item("Printer settings", "...", self.edit_printer_settings)
            with self.section("Bambu Cloud", "cloud"):
                _, self.cloud_label = setting_item("Status", "...", self.cloud_login)
                # A red dot before "Not logged in"
                self.cloud_dot = self.dot_before(self.cloud_label)
            if cfg.developer_mode:
                with self.section("Developer", "code"):
                    _, self.developer_label = setting_item("Developer tools", self.developer_status(), self.developer_tools)
        self.set_shelf_items_enabled(False)
        self.update()
        ui.timer(0.5, self.update)
        ui.timer(SHELF_POLL_INTERVAL, self.poll_shelf, immediate=True)
        ui.timer(1.0, self.update_last_seen)
        if choose_shelf:
            ui.timer(0.1, self.edit_shelf_address, once=True)

    @staticmethod
    def dot_before(label: ui.label) -> ui.element:
        """A red dot before the value of a setting item: in the section of the label, laid out as a row"""
        section = label.parent_slot.parent # pyright: ignore[reportOptionalMemberAccess]
        section.classes("flex-row items-center no-wrap gap-2")
        dot = attention_dot()
        dot.move(section, target_index=0)
        return dot

    @staticmethod
    def section(title: str, icon: str) -> ui.card:
        with ui.row().classes("items-center gap-2 mt-2 px-1"):
            ui.icon(icon, size="sm", color="primary")
            ui.label(title).classes("text-subtitle1 font-medium")
        card = ui.card().classes("w-full p-0")
        with card:
            return ui.list().props("separator").classes("w-full")  # type: ignore[return-value]

    def update(self):
        self.cloud_label.text = cloud_status_text(link.cloud_state)
        self.cloud_dot.visible = link.cloud_logged_out
        self.firmware_dot.visible = link.firmware_update_available
        if link.version == self.version:
            return
        self.version = link.version
        shelf = link.shelf
        self.printer_label.text = "Online" if shelf is not None and shelf.printer_is_connected else "Offline"
        if cfg.developer_mode:
            self.developer_label.text = self.developer_status()

    def set_shelf_items_enabled(self, enabled: bool):
        """The items that need the shelf to answer"""
        for item in [self.name_item, self.identify_item, self.firmware_item]:
            item.set_enabled(enabled)

    async def poll_shelf(self):
        """Ping the shelf for its name and version"""
        if self.polling:
            return
        self.polling = True
        try:
            if self.shelf_address is None:
                self.shelf_address = await run.io_bound(link.client.get_setting, SettingType.SHELF_ADDRESS)
                self.address_label.text = self.shelf_address or "Not set"
            if self.shelf_address is None:
                return
            info = await run.io_bound(get_shelf_info, self.shelf_address)
            if info is None:
                # io_bound returns None when cancelled, eg. the page was closed during the poll
                return
            self.shelf_name = info["name"]
            self.firmware_version = info["version"]
            if self.shelf_name is not None:
                self.last_seen = time.time()
            self.name_label.text = self.shelf_name or "..."
            self.firmware_label.text = self.firmware_version or "..."
            if self.firmware_version is not None:
                await run.io_bound(link.check_firmware, self.firmware_version)
            self.set_shelf_items_enabled(self.shelf_name is not None)
            self.update_last_seen()
        finally:
            self.polling = False

    def update_last_seen(self):
        if self.last_seen is None:
            text = "Let's see about that" if self.shelf_address else "..."
        elif time.time() - self.last_seen < SHELF_POLL_INTERVAL + 2:
            text = "Just now"
        elif time.time() - self.last_seen < 60:
            text = f"{int(time.time() - self.last_seen)} seconds ago"
        else:
            text = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.last_seen))
        self.last_seen_label.text = text

    def developer_status(self) -> str:
        return "On" if link.developer_mode else "Off"

    # Shelf address

    async def edit_shelf_address(self):
        """Pick one of the shelves found on the network, or enter an address by hand"""
        OTHER = "_other"
        d = FormDialog(self.dialog_host, "Change shelf address")
        with d.body:
            select = ui.select({OTHER: "Enter an address..."}, value=OTHER, label="Shelf").classes("w-full")
            address = ui.input("Shelf address", value=self.shelf_address or "",
                               placeholder="eg. bambootags-a1b2c3.local or 192.168.1.10").classes("w-full")
            select.on_value_change(lambda e: address.set_visibility(e.value == OTHER))

        # True while OK checks and saves an address, the search then leaves the selection and the
        # status alone
        saving = False

        async def ok():
            nonlocal saving
            value = str(address.value if select.value == OTHER else select.value or "").strip()
            if not value:
                d.done("The shelf address cannot be empty.")
                return
            saving = True
            d.set_buttons_enabled(False)
            d.busy("Looking for the shelf.")
            if not await run.io_bound(readerapi.ReaderAPI(value).ping):
                saving = False
                d.done("No shelf found at that address.")
                d.set_buttons_enabled(True)
                return
            changed = value != self.shelf_address
            previous = self.shelf_address
            last_seen_before = link.shelf.esp32_last_seen if link.shelf is not None else 0.0
            if not await run.io_bound(update_setting, link.client, SettingType.SHELF_ADDRESS, value):
                saving = False
                d.done("Failed to update the shelf address in the backend.")
                d.set_buttons_enabled(True)
                return
            self.shelf_address = value
            self.address_label.text = value
            if not changed:
                d.close()
                await self.poll_shelf()
                return
            await wait_for_shelf(d, value, previous, last_seen_before)
            await self.poll_shelf()

        d.add_close_button()
        d.add_button("OK", ok, primary=True)
        d.open()

        # Look for shelves, the user can type an address meanwhile
        d.busy("Looking for shelves on the network.")
        shelves = await run.io_bound(shelfdiscovery.find_shelves, 3.0)
        options: dict[str, str] = {shelf: shelf for shelf in shelves or []}
        if self.shelf_address and self.shelf_address not in options:
            options[self.shelf_address] = f"{self.shelf_address} (current, not found on the network)"
        options[OTHER] = "Enter an address..."
        select.set_options(options, value=select.value)
        if saving:
            return
        if str(address.value or "") == (self.shelf_address or ""):
            # Nothing typed yet: select the current shelf, or the first one found
            if self.shelf_address in options:
                select.value = self.shelf_address
            elif shelves:
                select.value = shelves[0]
        address.set_visibility(select.value == OTHER)
        if shelves is None:
            d.done("Cannot look for shelves, enter the address of yours.")
        elif not shelves:
            d.done("No shelves found on the network, enter the address of yours.")
        else:
            d.done(f"Found {len(shelves)} shelf." if len(shelves) == 1 else f"Found {len(shelves)} shelves.")

    # Shelf name

    def edit_shelf_name(self):
        if self.shelf_address is None or self.shelf_name is None:
            return
        d = FormDialog(self.dialog_host, "Change shelf name")
        with d.body:
            name = ui.input("Shelf name", value=self.shelf_name).classes("w-full")
            ui.label("The shelf restarts with its new name.").classes("text-caption opacity-70")

        async def ok():
            assert self.shelf_address is not None
            value = str(name.value or "").strip()
            if not value:
                d.done("The shelf name cannot be empty.")
                return
            if not SHELF_NAME_PATTERN.fullmatch(value):
                d.done("Use up to 63 letters, digits and hyphens, not starting or ending with a hyphen.")
                return
            d.set_buttons_enabled(False)
            d.busy("Updating the shelf name.")
            api = readerapi.ReaderAPI(self.shelf_address)
            if not await run.io_bound(api.rename_reader, value):
                d.done("Failed to rename the shelf.")
                d.set_buttons_enabled(True)
                return
            # A .local address is the shelf's name, so it changes with the name. Save the new address
            # before waiting, the shelf has its new name even if it is slow to come back, and look for
            # it under that name, it restarts with it and may not answer to the old one.
            if ".local" in self.shelf_address:
                address = f"{value}.local"
                if not await run.io_bound(update_setting, link.client, SettingType.SHELF_ADDRESS, address):
                    d.done(f"The shelf is renamed, but the backend still has the old address. Set it to {address}.")
                    d.set_buttons_enabled(True)
                    return
                self.shelf_address = address
                self.address_label.text = address
                api = readerapi.ReaderAPI(address)
            d.busy("Connecting to the shelf.")
            start = time.time()
            while not await run.io_bound(api.ping):
                if time.time() - start > 30:
                    d.done(f"The shelf did not come back as {self.shelf_address} after renaming.")
                    d.set_buttons_enabled(True)
                    return
                await asyncio.sleep(5)
            d.close()
            await self.poll_shelf()

        d.add_close_button()
        d.add_button("OK", ok, primary=True)
        d.open()

    # Identify

    async def identify(self):
        if self.shelf_address is None:
            return
        self.identify_label.text = "Identifying..."
        if await run.io_bound(readerapi.ReaderAPI(self.shelf_address).identify):
            self.identify_label.text = f"Success {time.strftime('%H:%M:%S')}"
        else:
            self.identify_label.text = "Failed to identify the shelf"

    # Firmware upgrade

    async def shelf_ota(self):
        if self.shelf_address is None:
            return
        # New releases, if the last look at GitHub was a while ago
        github_error = await run.io_bound(firmwarereleases.fetch, firmwarereleases.PAGE_FETCH_INTERVAL_S)
        result = await run.io_bound(list_firmware)
        if result is None:
            # Cancelled, the page was closed
            return
        firmware, error = result
        names = [firmware_version(fw) for fw in firmware]
        # Where each version came from: a GitHub release, or put in the firmware folder
        from_github = await run.io_bound(firmwarereleases.releases)

        def label(name: str) -> str:
            release = from_github.get(firmware_file(name))
            text = f"{name}, release {release.name}" if release else f"{name}, local"
            return f"{text} (current)" if name == self.firmware_version else text
        options = {n: label(n) for n in names}
        # Preselect the newest firmware if it is newer than the running one, else the running one
        newer = await run.io_bound(newer_firmware, self.firmware_version)
        if newer in options:
            default = newer
        elif self.firmware_version in options:
            default = self.firmware_version
        else:
            default = names[0] if names else None

        d = FormDialog(self.dialog_host, "Shelf firmware upgrade")
        with d.body:
            select = ui.select(options, label="Firmware version", value=default).classes("w-full")
            # What is new in the chosen release
            notes = ui.link("", target="", new_tab=True).classes("text-sm")

            def show_notes():
                release = from_github.get(firmware_file(select.value)) if select.value else None
                notes.text = f"Release notes of {release.name}" if release else ""
                notes.props(f'href="{release.url}"' if release else "")
                notes.set_visibility(release is not None)
            select.on_value_change(lambda _: show_notes())
            show_notes()
            if github_error:
                ui.label("Could not get the firmware releases from GitHub, only the firmware already here is offered.") \
                    .classes("text-sm text-grey-7")
            progress = ui.linear_progress(value=0, show_value=False).props("rounded size=10px").classes("mt-2")
        d.add_close_button()

        def set_enabled(enabled: bool):
            """The buttons and the firmware selector are disabled while the upgrade runs"""
            d.set_buttons_enabled(enabled)
            select.set_enabled(enabled)

        async def upgrade():
            assert self.shelf_address is not None
            api = readerapi.ReaderAPI(self.shelf_address)
            set_enabled(False)
            d.busy("Preparing upgrade.")
            if not await run.io_bound(api.start_ota, firmware_file(select.value)):
                d.done("Failed to start the upgrade.")
                set_enabled(True)
                return

            start = time.time()
            started = False
            while time.time() - start < OTA_START_TIMEOUT:
                state = await run.io_bound(link.client.exchange_message, messages.GetOTAState())
                if isinstance(state, messages.GetOTAStateResponse) and state.in_progress:
                    started = True
                    break
                await asyncio.sleep(0.5)
            if not started:
                d.done("Upgrade failed, it did not start.")
                set_enabled(True)
                return

            success = False
            cancelled = False
            cancel_button.visible = True
            cancel_button.enable()
            try:
                while time.time() - start < OTA_UPDATE_MAX_TIME:
                    state = await run.io_bound(link.client.exchange_message, messages.GetOTAState())
                    if not isinstance(state, messages.GetOTAStateResponse):
                        d.done("Failed to get the upgrade state from the backend.")
                        set_enabled(True)
                        return
                    cancelled = state.cancelled
                    if cancelled and state.in_progress:
                        d.busy(f"Cancelling at {state.progress}%, the shelf stops at its next progress report.")
                    elif state.progress > 0:
                        d.busy(f"Upgrading, {state.progress}%.")
                    if not state.in_progress:
                        success = state.success
                        break
                    progress.value = state.progress / 100
                    await asyncio.sleep(0.5)
                else:
                    d.done("Upgrade timed out.")
                    set_enabled(True)
                    return
            finally:
                cancel_button.visible = False
            if not success:
                # The shelf restarts on its current firmware, wait for it to be back
                what = "cancelled" if cancelled else "failed"
                d.busy(f"Upgrade {what}, waiting for the shelf to restart on its current firmware.")
                progress.value = 0
                if not await shelf_back(OTA_RESTART_TIMEOUT):
                    d.done(f"Upgrade {what}, and the shelf has not answered for {OTA_RESTART_TIMEOUT} s. "
                           "Check that it is powered and on the WiFi.")
                    set_enabled(True)
                    return
                version = f" on {self.firmware_version}" if self.firmware_version else ""
                if cancelled:
                    await countdown_close(d, 5, f"Upgrade cancelled. The shelf is running again{version}, its tags are synced.")
                else:
                    d.done(f"Upgrade failed, see the backend log. The shelf is running again{version}, its tags are synced.")
                    set_enabled(True)
                return

            progress.value = 1
            d.busy("Reconnecting to the upgraded shelf.")
            if not await shelf_back(OTA_RESYNC_TIMEOUT):
                d.done("Failed to reconnect to the shelf after the upgrade.")
                set_enabled(True)
                return
            version = f" The shelf runs {self.firmware_version}." if self.firmware_version else ""
            await countdown_close(d, 3, f"Success 🎉{version}")

        async def shelf_back(timeout: float) -> bool:
            """Wait for the shelf to answer after its restart, then have the backend read its tags
            again and read the firmware version it runs. The shelf's REST API is off during an
            upgrade, so it answers only once it has restarted."""
            api = readerapi.ReaderAPI(self.shelf_address)
            await asyncio.sleep(2)
            start = time.time()
            while not await run.io_bound(api.ping):
                if time.time() - start > timeout:
                    return False
                await asyncio.sleep(0.5)
            await run.io_bound(link.client.exchange_message, messages.SyncShelfTags())
            # A poll that is already running may have read the version before the restart
            while self.polling:
                await asyncio.sleep(0.2)
            await self.poll_shelf()
            return True

        async def cancel_upgrade():
            cancel_button.disable()
            response = await run.io_bound(link.client.exchange_message, messages.OTACancel())
            if not isinstance(response, messages.BackendResponse) or response.status != "OK":
                # Eg. the upgrade ended meanwhile
                cancel_button.enable()

        # Shown while an upgrade runs. Closing the dialog only hides it, the upgrade goes on.
        cancel_button = d.add_button("Cancel upgrade", cancel_upgrade, left=True, color="negative")
        cancel_button.visible = False
        upgrade_button = d.add_button("Upgrade", upgrade, primary=True)
        if error is not None:
            d.done(error)
            upgrade_button.disable()
            select.disable()
        d.open()

    # Printer settings

    async def edit_printer_settings(self):
        settings = BackendSettings()
        settings.load()
        local_mqtt = (settings.get(SettingType.PRINTER_LOCAL_MQTT) or "").lower() == "true"
        prevent_runout = (settings.get(SettingType.PREVENT_FILAMENT_RUNOUT) or "").lower() == "true"

        d = FormDialog(self.dialog_host, "Printer settings")
        with d.body:
            serial = ui.input("Serial number", value=settings.get(SettingType.PRINTER_SERIAL) or "").classes("w-full")
            host = ui.input("IP address", value=settings.get(SettingType.PRINTER_HOST) or "").classes("w-full")
            access_code = ui.input("Access code", value=settings.get(SettingType.PRINTER_ACCESS_CODE) or "",
                                   password=True, password_toggle_button=True).classes("w-full")
            mqtt = ui.switch("Local MQTT", value=local_mqtt)
            runout = ui.switch("Prevent filament runout", value=prevent_runout)
            ui.label("Pauses a print that would make a filament run out.").classes("text-caption opacity-70 -mt-2 ml-12")

        def connection() -> tuple[str, str, str, bool]:
            return (str(serial.value or ""), str(host.value or ""), str(access_code.value or ""), bool(mqtt.value))
        initial = connection()

        async def ok():
            d.set_buttons_enabled(False)
            # Not part of the printer connection, saved whether or not the printer accepts the settings
            if not await run.io_bound(update_setting, link.client, SettingType.PREVENT_FILAMENT_RUNOUT, str(bool(runout.value))):
                d.done("Failed to save the settings.")
                d.set_buttons_enabled(True)
                return
            if connection() == initial:
                d.close()
                return
            d.busy("Connecting to the printer.")
            link.printer_settings_valid = None
            await run.io_bound(link.client.send_message, messages.UpdatePrinterSettings(*connection()))
            start = time.time()
            apologies = {15: "This sometimes takes a full minute.", 30: "Sorry about that, still trying.", 45: "So how was your day?"}
            while time.time() - start < 75 and link.printer_settings_valid is None:
                for after, message in list(apologies.items()):
                    if time.time() - start > after:
                        d.busy(message)
                        del apologies[after]
                await asyncio.sleep(0.5)
            if link.printer_settings_valid is None:
                d.done("Timeout connecting to the printer.")
                d.set_buttons_enabled(True)
            elif link.printer_settings_valid:
                await countdown_close(d)
            else:
                d.done("Failed to connect to the printer with these settings.")
                d.set_buttons_enabled(True)

        d.add_close_button()
        d.add_button("OK", ok, primary=True)
        d.open()

    # Bambu Cloud

    async def cloud_login(self):
        async def closed():
            # update() shows the new state
            await run.io_bound(link.check_cloud)
        dialog = CloudLoginDialog(self.dialog_host)
        dialog.d.on_closed.append(lambda: background_tasks.create(closed()))
        await dialog.open()

    # Developer tools

    async def developer_tools(self):
        dialog = DeveloperDialog(self.dialog_host)
        dialog.on_saved = self._developer_saved
        await dialog.open()

    async def _developer_saved(self, developer_mode: bool, backend_verbose: bool|None, shelf_verbose: bool|None) -> str|None:
        if not await run.io_bound(update_setting, link.client, SettingType.DEVELOPER_MODE, str(developer_mode)):
            return "Failed to save developer mode in the backend."
        link.set_developer_mode(developer_mode)
        if backend_verbose is not None:
            # The backend sets the log level of all services
            set_debug_mode(backend_verbose)
            response = await run.io_bound(link.client.exchange_message, messages.SetDebugMode(backend_verbose))
            if not isinstance(response, messages.BackendResponse):
                return "Failed to set verbose logging of the backend."
        if shelf_verbose is not None:
            response = await run.io_bound(link.client.exchange_message, messages.SetShelfDebugMode(shelf_verbose))
            if not isinstance(response, messages.BackendResponse):
                return "Failed to set verbose logging of the shelf."
        self.developer_label.text = self.developer_status()
        return None
