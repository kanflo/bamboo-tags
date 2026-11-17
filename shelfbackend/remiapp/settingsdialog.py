"""The dialog for editing settings"""

import logging
import os
import re
import time

from remi.gui import *
from remi import App
import remi

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from remiapp.clouddialog import CloudLoginDialog
from remiapp.developerdialog import DeveloperDialog

from client import ShelfClient, set_debug_mode
from settings import BackendSettings, SettingType
import messages
import readerapi
from bambooconfig import cfg

logger = logging.getLogger(__name__)

SECOND_DIALOG_WIDTH = "500px"

CUR_FW_MARK = " ☑️"
OTA_START_TIMEOUT = 15  # Seconds to wait for OTA to start before timing out
OTA_UPDATE_TIMEOUT = 60  # Seconds to wait for OTA to complete before timing out
OTA_RESYNC_TIMEOUT = 20  # Seconds to wait for shelf to come back online after OTA before timing out

class SettingsDialog(SimpleSettings, SimpleSettingsParent):
    """A dialog for editing tags"""

    def __init__(self, app: App, client: ShelfClient, parent: SimpleSettingsParent):
        """
        Args:
            client (ShelfClient): The backend client.
            parent (SimpleSettingsParent): The parent widget.
            kwargs: See Container.__init__()
        """
        self.client = client
        self.app = app
        self.my_parent: SimpleSettingsParent = parent
        self.second_settings_dialog: SimpleSettings|None = None
        self.shelf_name: str|None = None
        self.shelf_address: str|None = None
        self.firmware_version: str|None = None
        self.info_thread_running: bool = False
        self.printer_settings_valid: bool|None = None  # None meaning "don't know"

        #super(SimpleSettings, self).__init__(client=client, parent=parent, dialog_key="settings", title="Settings", button_mode=ButtonMode.CLOSE)
        SimpleSettings.__init__(self, client=client, parent=None, dialog_key="settings", title="Settings", button_mode=ButtonMode.CUSTOM, width="600px", custom_button_label="OK")

        self.start_shelf_thread()

        shelf_address: str|None = self.client.get_setting(SettingType.SHELF_ADDRESS)
        self.shelf_address = shelf_address
        self.add_header("Shelf Settings")
        self.add_action_setting("Address", "shelf_address", shelf_address if shelf_address else "Not set")
        self.add_action_setting("Shelf Name", "shelf_name", "...")
        self.disable_action("shelf_name")  # Enable when name is received from the shelf
        self.add_action_setting("Identify", "identify_shelf", "...")
        self.disable_action("identify_shelf")  # Enable when name is received from the shelf
        self.add_label_setting("Last Seen", "last_seen", "...")
        self.add_action_setting("Firmware Version", "firmware_version", "...")
        self.disable_action("firmware_version")  # Enable when name is received from the shelf

        self.add_dotted_line()
        self.add_header("Printer")
        self.add_action_setting("Printer Settings", "printer_settings", "...")
        self.add_dotted_line()
        self.add_header("Bambu Cloud")
        self.add_action_setting("Status", "cloud_status", self.cloud_status())
        self.add_dotted_line()
        if cfg.developer_mode:
            self.add_header("Developer")
            self.add_action_setting("Developer Tools", "developer", self.developer_status())
            self.add_dotted_line()

    def set_printer_settings_valid(self, valid: bool):
        """Called by the app when the printer settings have been validated"""
        self.printer_settings_valid = valid

    def start_shelf_thread(self):
        logger.info("Starting shelf thread")
        self.info_thread_running = True
        t = threading.Thread(target=self._shelf_thread)
        t.daemon = True
        t.start()

    def stop_shelf_thread(self):
        logger.info("Stopping shelf thread")
        self.info_thread_running = False

    def _shelf_thread(self):
        """A thread that tries to ping the tag reader and get the version information, and updates the UI when the information is received."""
        shelf_address: str|None = self.client.get_setting(SettingType.SHELF_ADDRESS)
        while shelf_address is None:
            self.set_input_value("cloud_status", self.cloud_status())
            time.sleep(1)
            shelf_address = self.client.get_setting(SettingType.SHELF_ADDRESS)
            if shelf_address is not None:
                self.shelf_address = shelf_address

        last_seen_time: float|None = None
        last_pinged: float|None = None
        while self.info_thread_running:
            if last_pinged is not None and time.time() - last_pinged < 5:
                time.sleep(0.25)
                continue
            version_info = self.get_shelf_info(shelf_address)
            self.shelf_name = version_info["name"]
            self.firmware_version = version_info["version"]

            if self.shelf_name is not None:
                # Use relative time format if the shelf was seen within the last minute, otherwise use absolute time format
                self.enable_action("shelf_name")
                self.enable_action("identify_shelf")
                self.enable_action("firmware_version")
                last_seen_time = time.time()
                self.set_input_value("shelf_name", version_info["name"])
                self.set_input_value("firmware_version", version_info['version'])
            else:
                self.disable_action("shelf_name")
                self.disable_action("identify_shelf")
                self.set_input_value("shelf_name", "...")
                self.set_input_value("firmware_version", "...")
                self.disable_action("firmware_version")

            if last_seen_time is None:
                last_seen_str = "Let's see about that"
            elif time.time() - last_seen_time < 5:
                last_seen_str = "Just now"
            elif time.time() - last_seen_time < 60:
                last_seen_str = f"{int(time.time() - last_seen_time)} seconds ago"
            else:
                last_seen_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_seen_time))
            self.set_input_value("last_seen", last_seen_str)
            self.set_input_value("cloud_status", self.cloud_status())
            last_pinged = time.time()

        logger.info("Shelf thread stopped")

    def list_firmware(self) -> tuple[list[str], str|None]:
        """List the firmware files in the firmware directory served by the OTA server (cfg.firmware_dir). This is used to populate the dropdown for selecting firmware for OTA.
        Returns the files, newest first, and an error message if the directory is missing or has no firmware files."""
        firmware_dir: str = os.path.abspath(cfg.firmware_dir)
        if not os.path.isdir(firmware_dir):
            logger.error(f"Firmware directory {firmware_dir} not found")
            return [], f"Firmware directory {firmware_dir} not found."
        try:
            firmware_files: list[str] = []
            for fw in os.listdir(firmware_dir):
                # Only include files that match the pattern "esp32-tags-YYYYMMDD-HHMMSS-<githash>.bin"
                r = re.match(r"esp32-tags-\d{8}-\d{6}-[a-f0-9]{7}(?:-dirty)?\.bin$", fw)
                #r = re.match(r"esp32-tags-\d{8}-\d{6}-[a-f0-9]{7}\.bin", fw)
                if r:
                    logger.info(f"Found firmware file: {fw}")
                    firmware_files.append(fw)
            firmware_files.sort(reverse=True)  # Sort with newest first
        except Exception as e:
            logger.error(f"Error listing firmware files in {firmware_dir}: {e}")
            return [], f"Cannot read firmware directory {firmware_dir}: {e}"
        if len(firmware_files) == 0:
            logger.error(f"No firmware files in {firmware_dir}")
            return [], f"No firmware files (esp32-tags-*.bin) in {firmware_dir}."
        return firmware_files, None

    def get_shelf_info(self, address: str) -> dict[str, str|None]:
        """Get the shelf info from the shelf address. This includes the shelf name and firmware version. If the shelf cannot be reached, returns "Unknown" for both."""
        api: readerapi.ReaderAPI = readerapi.ReaderAPI(address)
        if not api.ping():
            logger.info("Failed to ping tag reader")
            return {"name": None, "version": None}
        version_info: dict[str, str|None] = api.get_version()
        if version_info:
            return version_info
        return {"name": None, "version": None}

    def user_action(self, key: str):
        self.stop_shelf_thread()
        match key:
            case "shelf_name":
                self.handle_shelf_name_settings()
            case "identify_shelf":
                self.handle_identify_shelf()
                self.start_shelf_thread()
            case "firmware_version":
                self.handle_shelf_ota()
            case "shelf_address":
                self.handle_shelf_address_settings()
            case "printer_settings":
                self.handle_printer_settings()
            case "cloud_status":
                self.handle_cloud_login()
            case "developer":
                self.handle_developer()
            case _:
                logger.warning(f"No action defined for key {key}")
                self.start_shelf_thread()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def custom_button_pressed(self, emitter: remi.gui.Button):
        """Custom button (OK) was pressed. Save settings and close dialog."""
        logger.info("Closing settings dialog.")
        del emitter
        self.my_parent.settings_closed(self, self._dialog_key, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.stop_shelf_thread()
        self.hide()

    def handle_shelf_address_settings(self):
        """Handle the shelf address settings action. Present a dialog to change the shelf address."""
        assert self.shelf_address is not None  # We will never get here unless this is true
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_address", title="Change Shelf Address", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)
        self.second_settings_dialog.add_string_setting("Shelf Address", "shelf_address", self.shelf_address, editable=True)
        self.second_settings_dialog.show(self.app)

    def handle_shelf_name_settings(self):
        """Handle the shelf name settings action. Present a dialog to change the shelf name."""
        assert self.shelf_name is not None # We will never get here unless this is true
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_name", title="Change Shelf Name", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)
        self.second_settings_dialog.add_string_setting("Shelf Name", "shelf_name", self.shelf_name, editable=True)
        self.second_settings_dialog.show(self.app)

    def handle_printer_settings(self):
        """Handle the printer settings action. Present a dialog to change the printer settings."""
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="printer_settings", title="Printer Settings", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)

        settings: BackendSettings = BackendSettings()
        settings.load()

        # device_type = "P1S"  # TODO: Is this required
        # username = "bblp"  # TODO: Is this required
        self.second_settings_dialog.add_string_setting("Serial Number", "serial_number", settings.get(SettingType.PRINTER_SERIAL), editable=True)
        self.second_settings_dialog.add_string_setting("IP Address", "printer_host", settings.get(SettingType.PRINTER_HOST), editable=True)
        self.second_settings_dialog.add_string_setting("Access Code", "printer_access_code", settings.get(SettingType.PRINTER_ACCESS_CODE), editable=True)
        local_mqtt: str|None = settings.get(SettingType.PRINTER_LOCAL_MQTT)
        self.second_settings_dialog.add_checkbox_setting("Local MQTT", "local_mqtt", local_mqtt is not None and local_mqtt.lower() == "true")
        prevent_runout: str|None = settings.get(SettingType.PREVENT_FILAMENT_RUNOUT)
        self.second_settings_dialog.add_checkbox_setting("Prevent filament runout", "prevent_filament_runout", prevent_runout is not None and prevent_runout.lower() == "true")
        # The printer is only connected to if any of these change
        self.printer_connection_settings: tuple[str, str, str, bool] = self._printer_connection_settings()
        self.second_settings_dialog.show(self.app)

    def _printer_connection_settings(self) -> tuple[str, str, str, bool]:
        """The printer connection settings in the printer settings dialog"""
        assert self.second_settings_dialog
        return (str(self.second_settings_dialog.get_input_value("serial_number") or ""),
                str(self.second_settings_dialog.get_input_value("printer_host") or ""),
                str(self.second_settings_dialog.get_input_value("printer_access_code") or ""),
                bool(self.second_settings_dialog.get_input_value("local_mqtt")))

    def cloud_status(self) -> str:
        """The Bambu Cloud status shown in the dialog, as checked by the backend"""
        response = self.client.exchange_message(messages.BambuGetCloudState())
        if not isinstance(response, messages.BambuGetCloudStateResponse):
            return "Unknown"
        if response.state == messages.BambuCloudState.LOGGED_IN:
            return "Logged in"
        if response.state == messages.BambuCloudState.LOGGED_OUT:
            return "Not logged in"
        return "Checking..."

    def developer_status(self) -> str:
        """Developer mode as shown in the dialog"""
        return "Developer mode on" if self.app.developer_mode else "Developer mode off" # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

    def handle_developer(self):
        """Handle the Developer Tools action. Present a dialog with developer tools."""
        self.second_settings_dialog = DeveloperDialog(self.client, parent=self, developer_mode=self.app.developer_mode, width="600px") # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownArgumentType]
        self.second_settings_dialog.show(self.app)

    def handle_cloud_login(self):
        """Handle the Bambu Cloud action. Present a dialog for logging in to Bambu Cloud."""
        self.second_settings_dialog = CloudLoginDialog(self.client, parent=self, width=SECOND_DIALOG_WIDTH)
        self.second_settings_dialog.show(self.app)

    def handle_identify_shelf(self):
        """Handle the identify shelf action."""
        assert self.shelf_address is not None # We will never get here unless this is true
        self.set_input_value("identify_shelf", "Identifying...")
        api = readerapi.ReaderAPI(self.shelf_address)
        if api.identify():
            self.set_input_value("identify_shelf", f"Success {time.strftime('%H:%M:%S')}")
        else:
            self.set_input_value("identify_shelf", "Failed to identify shelf")

    def handle_shelf_ota(self):
        """Handle the shelf OTA action."""
        assert self.shelf_address is not None  # We will never get here unless this is true
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_ota", title="Shelf Firmware Upgrade", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)
        firmware_list, firmware_error = self.list_firmware()
        # Strip esp32-tags- and .bin from the firmware names for display in the dropdown
        firmware_list = [fw.replace("esp32-tags-", "").replace(".bin", "") for fw in firmware_list]
        selected_index: int|None = None
        try:
            selected_index = firmware_list.index(self.firmware_version) if self.firmware_version in firmware_list else None
            if selected_index is not None:
                firmware_list[selected_index] += CUR_FW_MARK
            else:
                logger.warning("🟠 Current firmware version not found in the list.")
        except ValueError:
            selected_index = None

        self.second_settings_dialog.add_dropdown_setting("Firmware Version", "firmware_list", firmware_list, 0 if selected_index is None else selected_index)
        self.second_settings_dialog.add_progress_bar("", "progress", 0, 100)
        if firmware_error is not None:
            # Nothing to upgrade to, only Cancel is usable
            self.second_settings_dialog.stop_spinner(firmware_error)
            if self.second_settings_dialog._right_button is not None: # pyright: ignore[reportPrivateUsage]
                self.second_settings_dialog._right_button.set_enabled(False) # pyright: ignore[reportPrivateUsage, reportUnknownMemberType]
        self.second_settings_dialog.show(self.app)

    def settings_closed(self, dialog: SimpleSettings, dialog_key: str, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        logger.info(f"Settings dialog closed: {dialog_key}, was_cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]
        self.start_shelf_thread()
        if dialog_key == "cloud_login":
            # Also when cancelled, the user may have logged out before closing the dialog
            self.set_input_value("cloud_status", self.cloud_status())
            return
        if was_cancelled:
            logger.info("User cancelled the settings dialog, no changes will be made.")
            return
        #elif dialog_key == "shelf_address":
        #    assert self.second_settings_dialog
        #    shelf_address = self.second_settings_dialog.get_input_value("shelf_address")
        #    logger.info(f"Got shelf address: {shelf_address}")
        else:
            logger.error(f"Settings dialog closed with key {dialog_key}, but no handling is implemented for this key.")

    def settings_ok(self, dialog: SimpleSettings, dialog_key: str) -> bool:
        """Callback for when the settings dialog is closed."""
        del dialog
        logger.info(f"Settings dialog {dialog_key} was OK:ed") # pyright: ignore[reportUnknownParameterType]
        self.start_shelf_thread()
        assert self.second_settings_dialog
        if dialog_key == "shelf_address":
            #self.second_settings_dialog.start_spinner("Updating shelf address.")
            logger.info("Starting shelf address thread")
            t = threading.Thread(target=self._shelf_address_thread)
            t.daemon = True
            t.start()
            return False
        elif dialog_key == "shelf_name":
            #self.second_settings_dialog.start_spinner("Updating shelf name.")
            logger.info("Starting shelf rename thread")
            t = threading.Thread(target=self._shelf_name_thread)
            t.daemon = True
            t.start()
            return False
        elif dialog_key == "shelf_ota":
            logger.info("Starting shelf OTA thread")
            t = threading.Thread(target=self._shelf_ota_thread)
            t.daemon = True
            t.start()
            return False
        elif dialog_key == "printer_settings":
            assert self.second_settings_dialog
            t = threading.Thread(target=self._printer_settings_thread)
            t.daemon = True
            t.start()
            return False
        elif dialog_key == "developer":
            developer_mode: bool = bool(self.second_settings_dialog.get_input_value("developer_mode"))
            response = self.client.exchange_message(messages.UpdateSetting(SettingType.DEVELOPER_MODE, str(developer_mode)))
            if not isinstance(response, messages.UpdateSettingResponse) or not response.success:
                logger.error("Failed to save the developer mode setting in backend")
                return False
            self.app.set_developer_mode(developer_mode) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            assert isinstance(self.second_settings_dialog, DeveloperDialog)
            verbose_logging: bool = bool(self.second_settings_dialog.get_input_value("verbose_logging"))
            if verbose_logging != self.second_settings_dialog.verbose_logging:
                # The backend sets the log level of all services and the shelf
                set_debug_mode(verbose_logging)
                if not isinstance(self.client.exchange_message(messages.SetDebugMode(verbose_logging)), messages.BackendResponse):
                    logger.error("Failed to set debug mode in backend")
                    self.second_settings_dialog.stop_spinner("Failed to set verbose logging.")
                    return False
            self.set_input_value("developer", self.developer_status())
            return True
        else:
            logger.error(f"Settings dialog OK:ed with key {dialog_key}, but no handling is implemented for this key.")
        return True

    def _shelf_address_thread(self):
        """A thread that tries to ping the tag reader at the new address, and if successful, closes the dialog. Otherwise, it shows an error message."""
        assert self.second_settings_dialog
        self.second_settings_dialog.start_spinner("Updating shelf address.")
        self.second_settings_dialog.disable_buttons()

        shelf_address: str|None = self.second_settings_dialog.get_input_value("shelf_address")
        logger.info(f"Got shelf address: {shelf_address}")
        time.sleep(1)
        if not shelf_address:
            logger.error("Shelf address cannot be empty")
            return
        shelf_address = shelf_address.strip()
        api: readerapi.ReaderAPI = readerapi.ReaderAPI(shelf_address)
        if api.ping():
            logger.info("Successfully pinged tag reader")

            response: messages.Message|None|bool = self.client.exchange_message(messages.UpdateSetting(SettingType.SHELF_ADDRESS, shelf_address))
            if not response or not isinstance(response, messages.UpdateSettingResponse) or not response.success:
                logger.error("Failed to update shelf address setting in backend")
                self.second_settings_dialog.stop_spinner("Failed to update shelf address in backend.")
                self.second_settings_dialog.enable_buttons()
                return
            logger.info(f"Got response for GetShelfAddress: {response}")
            self.shelf_address = shelf_address
            self.start_shelf_thread()
            self.second_settings_dialog.hide()
        else:
            logger.error("Failed to ping tag reader")
            self.second_settings_dialog.stop_spinner("No shelf found at that address.")
            self.second_settings_dialog.enable_buttons()

    def _shelf_name_thread(self):
        """A thread that updates the shelf name (ie. mDNS name) in the shelf and in the backend."""
        assert self.second_settings_dialog
        assert self.shelf_address
        self.second_settings_dialog.start_spinner("Updating shelf name.")
        self.second_settings_dialog.disable_buttons()

        shelf_name: str|None = self.second_settings_dialog.get_input_value("shelf_name")
        logger.info(f"Got shelf name: {shelf_name}")
        if not shelf_name:
            self.second_settings_dialog.stop_spinner("Shelf name cannot be empty.")
            self.second_settings_dialog.enable_buttons()
            return

        shelf_name = shelf_name.strip()
        logger.info(f"Starting API for {self.shelf_address}")
        api: readerapi.ReaderAPI = readerapi.ReaderAPI(self.shelf_address)
        if not api.rename_reader(shelf_name):
            logger.error("Failed to rename tag reader")
            self.second_settings_dialog.stop_spinner("Failed to rename tag reader.")
            self.second_settings_dialog.enable_buttons()
            return
        logger.info(f"API has {api.reader_address}")

        start_time = time.time()
        self.second_settings_dialog.start_spinner("Connecting to shelf.")
        while time.time() - start_time < 30:
            if api.ping():
                break
            logger.info("Waiting for tag reader to reboot...")
            time.sleep(5)
        else:
            logger.error("Failed to reboot tag reader")
            self.second_settings_dialog.stop_spinner("Sync with tag reader.")
            self.second_settings_dialog.enable_buttons()
            return

        logger.info("Successfully renamed tag reader")
        if ".local" in self.shelf_address:
            self.shelf_address = f"{shelf_name}.local"
            response: messages.Message|None|bool = self.client.exchange_message(messages.UpdateSetting(SettingType.SHELF_ADDRESS, self.shelf_address))
            if not response or not isinstance(response, messages.UpdateSettingResponse) or not response.success:
                logger.error("Failed to update shelf address setting in backend")
                self.second_settings_dialog.stop_spinner("Failed to update shelf address in backend.")
                self.second_settings_dialog.enable_buttons()
        self.start_shelf_thread()
        self.set_input_value("shelf_address", self.shelf_address)
        self.set_input_value("identify_shelf", "...")
        self.second_settings_dialog.hide()

    def _shelf_ota_thread(self):
        """A thread that updates the shelf name (ie. mDNS name) in the reader and in the backend."""
        assert self.second_settings_dialog
        assert self.shelf_address
        self.second_settings_dialog.start_spinner("Preparing upgrade.")
        self.second_settings_dialog.disable_buttons()

        api: readerapi.ReaderAPI = readerapi.ReaderAPI(self.shelf_address)
        self.second_settings_dialog.get_input_value("firmware_list")
        selected_fw: str|None = self.second_settings_dialog.get_input_value("firmware_list")
        assert selected_fw is not None
        if CUR_FW_MARK in selected_fw:
            selected_fw = selected_fw.replace(CUR_FW_MARK, "")
        logger.info(f"Got selected firmware: {selected_fw}")

        if not api.start_ota(f"esp32-tags-{selected_fw}.bin"):
            logger.error("Failed to start OTA")
            self.second_settings_dialog.stop_spinner("Failed to start OTA.")
            self.second_settings_dialog.enable_buttons()
            return

        ota_start_time = time.time()
        ota_in_progress = False
        ota_success = False

        while time.time() - ota_start_time < OTA_START_TIMEOUT:
            response: messages.Message|None = self.client.exchange_message(messages.GetOTAState())
            if not response or not isinstance(response, messages.GetOTAStateResponse): # or not response.success:
                continue
            if response.in_progress:
                ota_in_progress = True
                logger.info("OTA has started")
                break
            time.sleep(0.5)

        if not ota_in_progress:
            logger.error("OTA did not start within expected time")
            self.second_settings_dialog.stop_spinner("Upgrade failed.")
            self.second_settings_dialog.enable_buttons()
            return

        while ota_in_progress and time.time() - ota_start_time < OTA_UPDATE_TIMEOUT:
            response: messages.Message|None = self.client.exchange_message(messages.GetOTAState())
            if not response or not isinstance(response, messages.GetOTAStateResponse): # or not response.success:
                logger.error(f"Failed to get OTA state from backend, got response: {response}")
                self.second_settings_dialog.stop_spinner("Failed to get upgrade state from backend.")
                self.second_settings_dialog.enable_buttons()
                return
            logger.info(f"Got OTA state: in_progress={response.in_progress}, progress={response.progress}, success={response.success}")
            if response.progress > 0:
                self.second_settings_dialog.stop_spinner()
            if not response.in_progress:
                ota_in_progress = False
                if response.success:
                    logger.info("OTA completed successfully")
                    ota_success = True
                    self.second_settings_dialog.set_input_value("progress", 100)
                    self.second_settings_dialog.set_input_enabled("progress", False)
                    self.second_settings_dialog.stop_spinner("Upgrade completed successfully.")
                    break
                else:
                    logger.error("OTA failed")
                    self.second_settings_dialog.stop_spinner("Upgrade failed.")
                    self.second_settings_dialog.enable_buttons()
                break
            logger.info(f"OTA in progress, progress: {response.progress}%")
            self.second_settings_dialog.set_input_value("progress", response.progress)
            time.sleep(0.5)

        if ota_in_progress:
            logger.error("OTA timed out")
            self.second_settings_dialog.stop_spinner("Upgrade timed out.")
            self.second_settings_dialog.enable_buttons()
            return

        if ota_success:
            ping_success: bool = False
            self.second_settings_dialog.start_spinner("Reconnecting to upgraded shelf.")
            time.sleep(2)  # Wait for shelf to reboot before trying to ping
            start_time = time.time()
            while time.time() - start_time < OTA_RESYNC_TIMEOUT:
                if api.ping():
                    logger.info("Successfully pinged tag reader after OTA")
                    ping_success = True
                    break
                logger.info("Waiting for tag reader to reboot after OTA.")
                time.sleep(0.5)

            if not ping_success:
                self.second_settings_dialog.stop_spinner("Failed to reconnect to tag reader after OTA.")
            else:
                for i in range(3, 0, -1):
                    self.second_settings_dialog.stop_spinner(f"Success 🎉 Closing in {i} second{'s' if i != 1 else ''}.")
                    time.sleep(1)
                self.second_settings_dialog.hide()

    def _printer_settings_thread(self):
        """A thread that updates the printer settings. Sends the new settings to the backend and awaits
        a message saying of the backend managed to connect to the printer or not."""



        logger.info("⚪⚪⚪⚪⚪ TODO: Handle change of printer settings.")



        assert self.second_settings_dialog
        assert self.shelf_address
        self.second_settings_dialog.disable_buttons()

        # Not part of the printer connection, save it whether or not the printer accepts the settings
        prevent_runout: bool = bool(self.second_settings_dialog.get_input_value("prevent_filament_runout"))
        response = self.client.exchange_message(messages.UpdateSetting(SettingType.PREVENT_FILAMENT_RUNOUT, str(prevent_runout)))
        if not isinstance(response, messages.UpdateSettingResponse) or not response.success:
            logger.error("Failed to save the prevent filament runout setting in backend")
            self.second_settings_dialog.stop_spinner("Failed to save settings.")
            self.second_settings_dialog.enable_buttons()
            return

        if self._printer_connection_settings() == self.printer_connection_settings:
            logger.info("Printer connection settings unchanged, not connecting to the printer")
            self.second_settings_dialog.hide()
            return

        self.second_settings_dialog.start_spinner("Connecting to printer.")
        serial_number: str = self.second_settings_dialog.get_input_value("serial_number")
        printer_host: str = self.second_settings_dialog.get_input_value("printer_host")
        printer_access_code: str = self.second_settings_dialog.get_input_value("printer_access_code")
        local_mqtt: bool = self.second_settings_dialog.get_input_value("local_mqtt")
        logger.info(f"⚪⚪⚪⚪⚪⚪ Closing printer settings: {serial_number} {printer_host} {printer_access_code} {local_mqtt}")
        message: messages.UpdatePrinterSettings = messages.UpdatePrinterSettings(serial_number, printer_host, printer_access_code, local_mqtt)

        self.printer_settings_valid = None
        self.client.send_message(message)

        start_time: float = time.time()
        apologized_once: bool = False
        apologized_twice: bool = False
        apologized_thrice: bool = False
        while time.time() - start_time < 75:
            if self.printer_settings_valid is not None:
                break
            if time.time() - start_time > 15 and not apologized_once:
                apologized_once = True
                self.second_settings_dialog.start_spinner("This sometimes takes a full minute.")
            if time.time() - start_time > 30 and not apologized_twice:
                apologized_twice = True
                self.second_settings_dialog.start_spinner("Sorry about that, still trying.")
            if time.time() - start_time > 45 and not apologized_thrice:
                apologized_thrice = True
                self.second_settings_dialog.start_spinner("So how was your day?")
            time.sleep(1)

        if self.printer_settings_valid is None:
            self.second_settings_dialog.stop_spinner("Timeout connecting to printer")
            logger.error("Timeout connecting to printer")
            self.second_settings_dialog.enable_buttons()
        elif self.printer_settings_valid:
            logger.info("Printer settings valid")
            for i in range(3, 0, -1):
                self.second_settings_dialog.stop_spinner(f"Success 🎉 Closing in {i} second{'s' if i != 1 else ''}.")
                time.sleep(1)
            self.second_settings_dialog.hide()
        else:
            self.second_settings_dialog.stop_spinner("Failed to update printer settings")
            logger.error("Failed to update printer settings")
            self.second_settings_dialog.enable_buttons()

    def update_shelf_state(self, shelf: messages.FilamentShelf):
        """Update the shelf state in the settings dialog."""
        if shelf.printer_is_connected:
            self.set_input_value("printer_settings", "Online")
        else:
            self.set_input_value("printer_settings", "Offline")
