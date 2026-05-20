"""The dialog for editing settings"""


import logging
import time

import requests

from remi.gui import *
from remi import App, gui
import remi

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent

import remiapp.widgets as remiwidgets
from client import ShelfClient
from settings import SettingType
from datatypes.tag import Tag as NFCTag  # Remi has a `Tag` class
import messages

logger = logging.getLogger(__name__)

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

        logger.info("⚪⚪⚪⚪⚪⚪⚪ SettingsDialog constructor")

        #super(SimpleSettings, self).__init__(client=client, parent=parent, dialog_key="settings", title="Settings", button_mode=ButtonMode.CLOSE)
        SimpleSettings.__init__(self, client=client, parent=None, dialog_key="settings", title="Settings", button_mode=ButtonMode.CUSTOM, width="600px", custom_button_label="OK")

        shelf_address: str = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.add_header("Shelf Settings")
        self.add_action_setting("Address", "shelf_address", shelf_address)
        # TODO: Parse from shelf_address or query from shelf
        self.add_action_setting("Shelf Name", "shelf_name", "bambootags")
        self.add_label_setting("Last Seen", "last_seen", "Just now")
        self.add_action_setting("Firmware Version", "firmware_version", "1.0.0 (Update available)")

        self.add_dotted_line()
        self.add_header("Printer")
        self.add_action_setting("Printer Settings", "printer_settings", "Connected")
        self.add_dotted_line()
        self.add_header("Bambu Cloud")
        self.add_action_setting("Status", "cloud_status", "Connected")

        self.add_dotted_line()
        self.add_checkbox_setting("Enable AMS", "enable_ams", True)

    def user_action(self, key: str):
        match key:
            case "shelf_name":
                logger.info("User wants to change shelf name. This is not implemented yet.")
            case "firmware_version":
                logger.info("User wants to change firmware version. This is not implemented yet.")
            case "shelf_address":
                logger.info("User wants to change shelf address. This is not implemented yet.")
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
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_address", title="Change Shelf Address", button_mode=ButtonMode.CANCEL_OK, width="400px")
        current_address = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.second_settings_dialog.add_string_setting("Shelf Address", "shelf_address", current_address, editable=True)
        self.second_settings_dialog.show(self.app)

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
