"""The dialog for editing settings"""

import logging
import time

from remi.gui import *
from remi import App
import remi

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent

from client import ShelfClient
from settings import SettingType
import messages
import readerapi

logger = logging.getLogger(__name__)

SECOND_DIALOG_WIDTH = "500px"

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
        self.firmware_version: str|None = None

        #super(SimpleSettings, self).__init__(client=client, parent=parent, dialog_key="settings", title="Settings", button_mode=ButtonMode.CLOSE)
        SimpleSettings.__init__(self, client=client, parent=None, dialog_key="settings", title="Settings", button_mode=ButtonMode.CUSTOM, width="600px", custom_button_label="OK")

        t = threading.Thread(target=self._shelf_thread)
        t.daemon = True
        t.start()

        shelf_address: str = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.add_header("Shelf Settings")
        self.add_action_setting("Address", "shelf_address", shelf_address)
        self.add_action_setting("Shelf Name", "shelf_name", "...")
        self.disable_action("shelf_name")  # Enable when name is received from the shelf
        self.add_action_setting("Identify", "identify_shelf", "...")
        self.disable_action("identify_shelf")  # Enable when name is received from the shelf
        self.add_label_setting("Last Seen", "last_seen", "...")
        self.add_action_setting("Firmware Version", "firmware_version", "...")
        self.disable_action("firmware_version")  # Enable when name is received from the shelf

        self.add_dotted_line()
        self.add_header("Printer")
        self.add_action_setting("Printer Settings", "printer_settings", "Not connected")
        self.disable_action("printer_settings")  # TODO
        self.add_dotted_line()
        self.add_header("Bambu Cloud")
        self.add_action_setting("Status", "cloud_status", "Not connected")
        self.disable_action("cloud_status")  # TODO
        self.add_dotted_line()
        self.add_checkbox_setting("Enable AMS", "enable_ams", True)

    def _shelf_thread(self):
        """A thread that tries to ping the tag reader and get the version information, and updates the UI when the information is received."""
        shelf_address: str|None = self.client.get_setting(SettingType.SHELF_ADDRESS)
        while shelf_address is None:
            time.sleep(1)
            shelf_address = self.client.get_setting(SettingType.SHELF_ADDRESS)

        last_seen_time: float|None = None
        while True:
            version_info = self.get_shelf_info(shelf_address)
            self.shelf_name = version_info["name"]
            self.firmware_version = version_info["version"]

            if self.shelf_name is not None:
                # Use relative time format if the shelf was seen within the last minute, otherwise use absolute time format
                self.enable_action("shelf_name")
                self.enable_action("identify_shelf")
                last_seen_time = time.time()
                self.set_input_value("shelf_name", version_info["name"])
                self.set_input_value("firmware_version", version_info["version"])
            else:
                self.disable_action("shelf_name")
                self.disable_action("identify_shelf")
                self.set_input_value("shelf_name", "...")
                self.set_input_value("firmware_version", "...")

            if last_seen_time is None:
                last_seen_str = "Let's see about that"
            elif time.time() - last_seen_time < 5:
                last_seen_str = "Just now"
            elif time.time() - last_seen_time < 60:
                last_seen_str = f"{int(time.time() - last_seen_time)} seconds ago"
            else:
                last_seen_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_seen_time))
            self.set_input_value("last_seen", last_seen_str)
            time.sleep(5)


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
        match key:
            case "shelf_name":
                self.handle_shelf_name_settings()
            case "identify_shelf":
                self.handle_identify_shelf()
            case "firmware_version":
                logger.info("User wants to change firmware version. This is not implemented yet.")
            case "shelf_address":
                self.handle_shelf_address_settings()
            case "printer_settings":
                logger.info("User wants to change printer settings. This is not implemented yet.")
            case "cloud_status":
                logger.info("User wants to change cloud status. This is not implemented yet.")
            case _:
                logger.warning(f"No action defined for key {key}")

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def custom_button_pressed(self, emitter: remi.gui.Button):
        """Custom button (OK) was pressed. Save settings and close dialog."""
        logger.info("Closing settings dialog.")
        del emitter
        self.my_parent.settings_closed(self, self._dialog_key, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    def handle_shelf_address_settings(self):
        """Handle the shelf address settings action. Present a dialog to change the shelf address."""
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_address", title="Change Shelf Address", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)
        current_address = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.second_settings_dialog.add_string_setting("Shelf Address", "shelf_address", current_address, editable=True)
        self.second_settings_dialog.show(self.app)

    def handle_shelf_name_settings(self):
        """Handle the shelf name settings action. Present a dialog to change the shelf name."""
        assert self.shelf_name is not None # We will never get ure unless this is true
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_name", title="Change Shelf Name (WIP)", button_mode=ButtonMode.CANCEL_OK, width=SECOND_DIALOG_WIDTH)
        self.second_settings_dialog.add_string_setting("Shelf Name", "shelf_name", self.shelf_name, editable=True)
        self.second_settings_dialog.show(self.app)

    def handle_identify_shelf(self):
        """Handle the identify shelf action."""
        assert self.shelf_name is not None # We will never get ure unless this is true
        api = readerapi.ReaderAPI(self.client.get_setting(SettingType.SHELF_ADDRESS) or "")
        if api.identify():
            self.set_input_value("identify_shelf", "Success")
        else:
            self.set_input_value("identify_shelf", "Failed to identify shelf")

    def settings_closed(self, dialog: SimpleSettings, dialog_key: str, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        logger.info(f"Settings dialog closed: {dialog_key}, was_cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]
        if was_cancelled:
            logger.info("User cancelled the settings dialog, no changes will be made.")
            return
        elif dialog_key == "shelf_address":
            assert self.second_settings_dialog
            shelf_address = self.second_settings_dialog.get_input_value("shelf_address")
            logger.info(f"Got shelf address: {shelf_address}")
        else:
            logger.error(f"Settings dialog closed with key {dialog_key}, but no handling is implemented for this key.")

    def settings_ok(self, dialog: SimpleSettings, dialog_key: str) -> bool:
        """Callback for when the settings dialog is closed."""
        del dialog
        logger.info(f"Settings dialog {dialog_key} was OK:ed") # pyright: ignore[reportUnknownParameterType]
        assert self.second_settings_dialog
        if dialog_key == "shelf_address":
            self.second_settings_dialog.start_spinner("Updating shelf address...")
            logger.info("Starting tag writer thread")
            t = threading.Thread(target=self._shelf_address_thread)
            t.daemon = True
            t.start()
            return False
        else:
            logger.error(f"Settings dialog closed with key {dialog_key}, but no handling is implemented for this key.")
        return True

    def _shelf_address_thread(self):
        """A thread that tries to ping the tag reader at the new address, and if successful, closes the dialog. Otherwise, it shows an error message."""
        assert self.second_settings_dialog
        self.second_settings_dialog.start_spinner("Updating shelf address...")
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

            response: messages.Message|None|bool = self.client.send_request(messages.UpdateSetting(SettingType.SHELF_ADDRESS, shelf_address))
            if not response or not isinstance(response, messages.UpdateSettingResponse) or not response.success:
                logger.error("Failed to update shelf address setting in backend")
                self.second_settings_dialog.stop_spinner("Failed to update shelf address in backend.")
                self.second_settings_dialog.enable_buttons()
                return
            logger.info(f"Got response for GetShelfAddress: {response}")

            self.second_settings_dialog.hide()
        else:
            logger.error("Failed to ping tag reader")
            self.second_settings_dialog.stop_spinner("No shelf found at that address.")
            self.second_settings_dialog.enable_buttons()
