# -*- coding: utf-8 -*-

"""The filament shelf frontend webb app."""


import argparse
import logging
from remi.gui import *
from remi import start, App, gui # pyright: ignore[reportUnknownVariableType]
import sys
import threading
import time
import json
import remiapp.widgets as remiwidgets
from remiapp.slotui import SlotUI
from remiapp.tagdialog import TagDialog
from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from remiapp.settingsdialog import SettingsDialog
from remiapp.filamentdialog import FilamentsDialog
from datatypes.shelf import FilamentShelf
from datatypes.slot import Slot
import messages
import readerapi
from client import ShelfClient
from settings import SettingType
import bambooconfig
import journallog
from bambooconfig import cfg

SLOT_COUNT = 4


logger = logging.getLogger(__name__)


def spinning_cursor():
    while True:
        for cursor in "⢿⣻⣽⣾⣷⣯⣟⡿":
            yield cursor


# Seconds between attempts to reconnect to the backend
RECONNECT_INTERVAL = 2.0

# Width of the printer name label in pixels
PRINTER_NAME_WIDTH = 340


def printer_name_font_size(text: str) -> int:
    """Font size that makes the printer name fit its label, between 12 and 24 pixels.
    Assumes an average character width of 0.55 times the font size."""
    if len(text) == 0:
        return 24
    return max(12, min(24, int(PRINTER_NAME_WIDTH / (0.55 * len(text)))))


class BambooTags(App, SimpleSettingsParent):
    def __init__(self, *args, **kwargs):
        self.has_ui: bool = False
        self.last_shelf_update: float = 0
        self.slots: list[SlotUI] = []
        self.printer_name: Label|None = None
        self.shelf_update_count: int = 0
        self.current_shelf_state: FilamentShelf | None = None

        # This is the client used to interact with the backend
        # REMI must not hang while the backend is down, idle() reconnects and shows the outage
        self.client = ShelfClient(client_name="REMI", blocking_reconnect=False)
        # This is the client used for receiving push messages from the backend
        self.push_client = ShelfClient(client_name="REMI Push", blocking_reconnect=False)
        self.backend_banner: Label|None = None
        self.last_reconnect_attempt: float = 0

        self.settings_dialog: SettingsDialog|None = None
        self.developer_mode: bool = cfg.developer_mode
        self.filament_dialog: FilamentsDialog|None = None

        self.connect_clients()
        self.developer_mode = self.get_developer_mode()
        self.update()

        if not "editing_mode" in kwargs.keys():
            super(BambooTags, self).__init__(*args, static_file_path={"my_res":"./res/"}) # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]


    def connect_clients(self):
        """Connect the two clients to the backend.
        If the connection cannot be established in 10s, the application will exit"""
        spinner = spinning_cursor()
        clients = [self.client, self.push_client]
        for c in clients:
            first_attempt = True
            start_time = time.time()
            while time.time() - start_time < 10 and not c.is_connected():
                if first_attempt:
                    logger.info(f"Connecting to backend...")
                else:
                    sys.stdout.write(next(spinner))
                    sys.stdout.write('\b')
                    sys.stdout.flush()
                    time.sleep(0.1)

                if c.connect(timeout=0.05 if c is self.push_client else 2, request_push=c is self.push_client, log_errors=first_attempt):
                    break
                time.sleep(0.5)
                first_attempt = False
            if not c.is_connected():
                logger.error("Failed to connect to server")
                sys.exit(1)


    def idle2(self):
        pass
        #global backend
        #global filament_shelf

        #temp = filament_shelf.last_update
        if False: # len(self.slots) > 0 and (self.last_shelf_update < temp):
            logger.info(f"🔴 Refreshing shelf with {len(self.slots)} slots")
            assert self.printer_name
            self.printer_name.set_text(filament_shelf.printer_name)
            logger.info(f"Backend:")
            for l in str(filament_shelf).split("\n"):
                logger.info(f" {l}")
            for i in range(SLOT_COUNT):
                slot: Slot = filament_shelf.slot(i)
                #logger.info(f"[{i}] {slot}")
                ui_slot: SlotUI = self.slots[i]
                if not slot.tag_present():
                    ui_slot.set_state("notag")
                else:
                    logger.info("Tag present")
                    if not slot.tag_valid():
                        ui_slot.set_state("newtag")
                    else:
                        ui_slot.set_state("syncing")
                        ui_slot.set_color_code(slot.get_color_code())
                        ui_slot.set_color_name(slot.get_color_name())
                        ui_slot.set_filament_type(slot.get_filament_descr())

            self.last_shelf_update = temp


    def on_filament_button_pressed(self, widget: remiwidgets.IconButton):
        """Filament button was pressed. Present filament dialog"""
        del widget
        filament_response: messages.Message|None = self.client.exchange_message(messages.GetFilamentsMessage())
        if filament_response is None:
            logger.error("Failed to get filaments from backend")
            return
        if not isinstance(filament_response, messages.GetFilamentsResponse):
            logger.error(f"Unexpected response from backend: {filament_response}")
            return
        filaments: list[dict[str, str]] = filament_response.filaments
        logger.info(f"Got {len(filaments)} filaments from backend")
        for f in filaments:
            logger.info(f"Filament: {f}")


        self.filament_dialog = FilamentsDialog(self, self.client, parent=self, filaments=filaments)
        if self.current_shelf_state:
            self.filament_dialog.update_shelf_state(self.current_shelf_state)
        self.filament_dialog.show(self)


        #self.filament_dialog = SimpleSettings(self, "filaments", "Filaments",
        #    settings={k: {"type": "text", "label": k, "value": v, "mode": ButtonMode.READONLY} for k, v in filaments.items()},
        #    parent=self)
        #self.filament_dialog.show(self)

        self.update()

    def on_settings_button_pressed(self, widget: remiwidgets.IconButton):
        """Settings button was pressed. Present settings dialog"""
        del widget
        self.settings_dialog = SettingsDialog(self, self.client, parent=self)
        if self.current_shelf_state:
            self.settings_dialog.update_shelf_state(self.current_shelf_state)
        self.settings_dialog.show(self)

    def user_action(self, key: str):
        logger.warning(f"No action defined for key {key}")


    def settings_closed(self, dialog: SimpleSettings, dialog_key: str, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        del dialog
        logger.info(f"Settings dialog closed: {dialog_key}, was_cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]
        if was_cancelled:
            logger.info("User cancelled the settings dialog, no changes will be made.")
            return
        elif dialog_key == "settings":
            assert self.settings_dialog
            shelf_address = self.settings_dialog.get_input_value("shelf_address")
            logger.info(f"Got shelf address: {shelf_address}")
        else:
            logger.error(f"Settings dialog closed with key {dialog_key}, but no handling is implemented for this key.")

    def on_edit_button_pressed(self, widget: remiwidgets.IconButton):
        """Filament edit button was pressed. Present tag editor dialog"""
        logger.info(f"Click on slot index {widget.slot_index+1}")
        ui_slot: SlotUI = self.slots[widget.slot_index]
        if not ui_slot.tag:
            logger.error(f"Internal error! Tag in slot {widget.slot_index+1} is none!")
            return
        self.tag_dialog = TagDialog(self.client, widget.slot_index, ui_slot.tag, width="500px")
        self.tag_dialog.show(self)

    def get_developer_mode(self) -> bool:
        """Developer mode as set in the Settings dialog. Only with developer_mode in the config file,
        which also shows the Developer section in the Settings dialog."""
        if not cfg.developer_mode:
            return False
        value: str|None = self.client.get_setting(SettingType.DEVELOPER_MODE)
        if value is None:
            return cfg.developer_mode
        return value.lower() == "true"

    def set_developer_mode(self, developer_mode: bool):
        """Show or hide the developer tools, called when changed in the Settings dialog"""
        logger.info(f"Developer mode {'on' if developer_mode else 'off'}")
        self.developer_mode = developer_mode
        for ui_slot in self.slots:
            ui_slot.set_developer_mode(developer_mode)

    def on_erase_button_pressed(self, widget: remiwidgets.IconButton):
        """Developer mode erase button was pressed. Erase the tag so that it reads as unwritten.
        The shelf reports the unwritten tag to the backend, which pushes the new state to us."""
        slot_number = widget.slot_index + 1
        shelf_address: str|None = self.client.get_setting(SettingType.SHELF_ADDRESS)
        if shelf_address is None:
            logger.error(f"Cannot erase tag in slot {slot_number}, the shelf address is not set")
            return
        logger.info(f"Erasing tag in slot {slot_number}")
        ui_slot: SlotUI = self.slots[widget.slot_index]
        ui_slot.spinner.set_size(32, 32)
        ui_slot.spinner.start()

        def erase():
            if readerapi.ReaderAPI(shelf_address).erase_tag(slot_number):
                logger.info(f"Erased tag in slot {slot_number}")
            else:
                logger.error(f"Failed to erase tag in slot {slot_number}")
                with self.update_lock:
                    ui_slot.spinner.set_size(0, 0)
                    ui_slot.spinner.stop()
        threading.Thread(target=erase, daemon=True).start()

    def main(self): # pyright: ignore[reportIncompatibleMethodOverride]
        my_css_head = """
            <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/4.7.0/css/font-awesome.min.css">
            <style>
            .IconButton {
            background-color: white;
            border: none;
            color: black;
            padding: 12px 16px;
            font-size: 20px;
            cursor: pointer;
            }

            /* Darker background on mouse-over */
            .IconButton:hover {
            background-color: white;
            }

            /* REMI shows this overlay while the page has lost its connection to the REMI server */
            #loading::after {
            content: "Lost connection to the BambooTags app, reconnecting…";
            display: block;
            color: white;
            font-size: 20px;
            font-family: sans-serif;
            text-align: center;
            }

            /* Greyed out when disabled, overrides the color set on the button */
            .IconButton:disabled {
            color: #ccc !important;
            cursor: default;
            }
            </style>
            """
        self.page.children["head"].add_child("mycss", my_css_head) # pyright: ignore[reportUnknownMemberType]
        return BambooTags.construct_ui(self)

    #@staticmethod
    def construct_ui(self):
        logger.info(f"🟡 Constructing UI")
        #main_box = Container()
        ##main_box.css_align_items = "center"
        #main_box.attr_class = "Container"
        #main_box.attr_editor_newclass = False
        #main_box.css_height = "405.0px"
        #main_box.css_left = "45.0px"
        #main_box.css_position = "absolute"
        #main_box.css_top = "15.0px"
        #main_box.css_width = "630.0px"
        #main_box.variable_name = "main_box"

        main_box = gui.Container(width=630, margin="0px auto", style={"display": "block", "overflow": "hidden"})

        top_box = HBox()
        top_box.attr_class = "HBox"
        top_box.attr_editor_newclass = False
        top_box.css_align_items = "center"
        top_box.css_display = "flex"
        top_box.css_flex_direction = "row"
        top_box.css_height = "45.0px"
        top_box.css_justify_content = "space-around"
        top_box.css_left = "15.0px"
        top_box.css_position = "absolute"
        top_box.css_top = "15.0px"
        top_box.css_width = "600.0px"
        top_box.variable_name = "top_box"
        top_label_box = HBox()
        top_label_box.attr_class = "HBox"
        top_label_box.attr_editor_newclass = False
        top_label_box.css_align_items = "center"
        top_label_box.css_display = "flex"
        top_label_box.css_flex_direction = "row"
        top_label_box.css_height = "45px"
        top_label_box.css_justify_content = "flex-start"
        top_label_box.css_order = "-1"
        top_label_box.css_position = "static"
        top_label_box.css_top = "20px"
        top_label_box.css_width = "350px"
        top_label_box.variable_name = "top_label_box"
        self.printer_name = Label()  # Name of 3D printer
        self.printer_name.attr_class = "Label"
        self.printer_name.attr_editor_newclass = False
        self.printer_name.css_font_size = "24px"
        self.printer_name.css_height = "30px"
        self.printer_name.css_order = "-1"
        self.printer_name.css_position = "static"
        self.printer_name.css_top = "20px"
        self.printer_name.css_width = f"{PRINTER_NAME_WIDTH}px"
        self.printer_name.style.update({"white-space": "nowrap", "overflow": "hidden", "text-overflow": "ellipsis"}) # pyright: ignore[reportUnknownMemberType]
        self.printer_name.text = "Printer Offline"
        self.printer_name.variable_name = "title"
        top_label_box.append(self.printer_name, "title") # pyright: ignore[reportUnknownMemberType]
        top_box.append(top_label_box, "top_label_box") # pyright: ignore[reportUnknownMemberType]
        top_button_box = HBox()
        top_button_box.attr_class = "HBox"
        top_button_box.attr_editor_newclass = False
        top_button_box.css_align_items = "center"
        top_button_box.css_display = "flex"
        top_button_box.css_flex_direction = "row"
        top_button_box.css_height = "45px"
        top_button_box.css_justify_content = "space-around"
        top_button_box.css_order = "-1"
        top_button_box.css_position = "static"
        top_button_box.css_top = "20px"
        top_button_box.css_width = "250px"
        top_button_box.variable_name = "top_button_box"
        filament_button = Button()
        filament_button.attr_class = "Button"
        filament_button.attr_editor_newclass = False
        filament_button.css_height = "30px"
        filament_button.css_order = "-1"
        filament_button.css_position = "static"
        filament_button.css_top = "20px"
        filament_button.css_width = "100px"
        filament_button.text = "Filaments"
        filament_button.variable_name = "filament_button"
        filament_button.onclick.do(self.on_filament_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        top_button_box.append(filament_button, "filament_button") # pyright: ignore[reportUnknownMemberType]
        settings_button = Button()
        settings_button.attr_class = "Button"
        settings_button.attr_editor_newclass = False
        settings_button.css_height = "30px"
        settings_button.css_order = "-1"
        settings_button.css_position = "static"
        settings_button.css_top = "20px"
        settings_button.css_width = "100px"
        settings_button.text = "Settings"
        settings_button.variable_name = "settings_button"
        settings_button.onclick.do(self.on_settings_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        top_button_box.append(settings_button, "settings_button") # pyright: ignore[reportUnknownMemberType]
        top_box.append(top_button_box, "top_button_box") # pyright: ignore[reportUnknownMemberType]
        main_box.append(top_box, "top_box") # pyright: ignore[reportUnknownMemberType]
        filament_box = HBox()
        filament_box.attr_class = "HBox"
        filament_box.attr_editor_newclass = False
        filament_box.css_align_items = "center"
        filament_box.css_background_color = "rgb(230,230,230)"
        filament_box.css_display = "flex"
        filament_box.css_flex_direction = "row"
        filament_box.css_height = "250px"
        filament_box.css_justify_content = "space-around"
        filament_box.css_left = "15.0px"
        filament_box.css_position = "absolute"
        filament_box.css_top = "75.0px"
        filament_box.css_width = "600px"
        filament_box.variable_name = "filament_box"

        for i in range(SLOT_COUNT):
            ui_slot: SlotUI = SlotUI(i, developer_mode=self.developer_mode)
            self.slots.append(ui_slot) # pyright: ignore[reportUnknownMemberType]
            filament_box.append(ui_slot.get_ui(), f"slot{i}_box") # pyright: ignore[reportUnknownMemberType]
            ui_slot.edit_icon_button.onclick.do(self.on_edit_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            ui_slot.erase_icon_button.onclick.do(self.on_erase_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

        main_box.append(filament_box, "filament_box") # pyright: ignore[reportUnknownMemberType]
        bottom_box = HBox()
        bottom_box.attr_class = "HBox"
        bottom_box.attr_editor_newclass = False
        bottom_box.css_align_items = "center"
        bottom_box.css_display = "flex"
        bottom_box.css_flex_direction = "row"
        bottom_box.css_height = "60px"
        bottom_box.css_justify_content = "space-around"
        bottom_box.css_left = "15.0px"
        bottom_box.css_position = "absolute"
        bottom_box.css_top = "330.0px"
        bottom_box.css_width = "600px"
        bottom_box.variable_name = "bottom_box"
        main_box.append(bottom_box, "bottom_box") # pyright: ignore[reportUnknownMemberType]

        # Shown by idle() while the backend cannot be reached
        self.backend_banner = Label("⚠ Lost connection to the backend, reconnecting…")
        self.backend_banner.style.update({"display": "none", "position": "fixed", "top": "0px", "left": "0px", "right": "0px", # pyright: ignore[reportUnknownMemberType]
                                          "z-index": "5", "padding": "8px", "background-color": "#d00", "color": "white",
                                          "font-weight": "bold", "text-align": "center"})
        main_box.append(self.backend_banner, "backend_banner") # pyright: ignore[reportUnknownMemberType]
        self.set_backend_connected(self.push_client.is_connected())

        self.main_box = main_box
        self.has_ui = True
        self.update()
        return self.main_box


    def set_backend_connected(self, connected: bool):
        """Show or hide the banner saying that the backend cannot be reached"""
        if self.backend_banner is not None:
            self.backend_banner.style["display"] = "none" if connected else "block"

    def reconnect_backend(self):
        """Called from idle() while the push client is disconnected. Tries to reconnect both
        clients every RECONNECT_INTERVAL seconds, without blocking the UI for long."""
        if time.time() - self.last_reconnect_attempt < RECONNECT_INTERVAL:
            return
        self.last_reconnect_attempt = time.time()
        if not self.push_client.connect(timeout=0.05, request_push=True, log_errors=False):
            return
        logger.info("Reconnected to backend")
        # Its connection is stale too, if not already found out
        self.client.disconnect()
        if not self.client.connect(timeout=2, log_errors=False):
            logger.error("Push client reconnected but not the client, retrying")
            self.push_client.disconnect()
            return
        self.set_backend_connected(True)
        self.update()

    def idle(self):
        """A function that is called by the REMI framework when the app is idle."""
        if not self.push_client.is_connected():
            self.set_backend_connected(False)
            self.reconnect_backend()
            return
        message: messages.Message|None = self.push_client.recv_message()
        if not self.push_client.is_connected():
            # Lost the connection in recv_message()
            self.set_backend_connected(False)
            return
        if message:
            logger.debug(f"🟠 REMI Push Received {message}")
            if isinstance(message, messages.PrinterSettingsValidated):
                logger.info(f"Printer settings validated: {message.success}")
                assert self.settings_dialog
                self.settings_dialog.set_printer_settings_valid(message.success)
            else:
                self.shelf_update_count += 1
                self.printer_name.text = f"{self.shelf_update_count} updates" # pyright: ignore[reportOptionalMemberAccess]
                self.update()


    def update(self):
        logger.debug("Updating REMI display")
        if not self.has_ui:
            return
        shelf_state: messages.Message|None = self.client.exchange_message(messages.ShelfState())
        if shelf_state is not None and isinstance(shelf_state, messages.ShelfState):
            shelf: FilamentShelf|None = shelf_state.shelf
            self.current_shelf_state = shelf
            logger.debug(shelf)
            if not shelf:
                return

            if self.settings_dialog is not None:
                self.settings_dialog.update_shelf_state(shelf)
            if self.filament_dialog is not None:
                self.filament_dialog.update_shelf_state(shelf)

            printer_name: str = shelf.printer_name if shelf.printer_is_connected else "Printer Offline"
            if shelf.printer_is_connected and shelf.is_printing is not None:
                printer_name += " (printing)" if shelf.is_printing else " (idle)"
            self.printer_name.set_text(printer_name) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]
            self.printer_name.css_font_size = f"{printer_name_font_size(printer_name)}px" # pyright: ignore[reportOptionalMemberAccess]
            logger.debug(f"Backend:")
            for i in range(SLOT_COUNT):
                slot: Slot = shelf.slot(i)
                logger.debug(f"[{i}] {slot}")
                ui_slot: SlotUI = self.slots[i]
                ui_slot.tag = slot.tag # pyright: ignore[reportAttributeAccessIssue]
                ui_slot.set_runout_warning(slot.tag_present() and slot.runout_warning)
                if not slot.tag_present():
                    ui_slot.set_state("notag")
                else:
                    logger.debug("Tag present")
                    if not slot.tag_valid():
                        ui_slot.set_state("newtag")
                    else:
                        ui_slot.set_state("syncing" if slot.is_syncing else "synced")
                        ui_slot.set_color_code(slot.get_color_code())
                        ui_slot.set_color_name(slot.get_color_name())
                        ui_slot.set_filament_type(slot.get_filament_description())

#        if True:
#            self.lbl.set_text(f"Last AMS update:{shelf_backend.get_last_ams_update()}")
#        else:
#            shelf: shelfbackend.FilamentShelf = shelf_backend.get_shelf()
#            logger.debug(f" ⚪ REMI ⚪⚪⚪⚪⚪ {shelf._last_update}")
#            self.lbl.set_text(f"Last update:{shelf._last_update}")

    # listener function
    def on_button_pressed(self, emitter):
        logger.info(emitter)  # TODO: Add type hints
        del emitter
        self.update()


# REMI configuration
configuration: dict[str, bool|int|str] = {
    "config_project_name": "FilamentShelf",
    "config_address": "0.0.0.0",
    "config_port": 8080, "config_multiple_instance": False,
    "config_enable_file_cache": True,
    "config_start_browser": False,
    "config_resourcepath": "./res/"
}


def main():
    parser = argparse.ArgumentParser(description="This is the BambooTag REMI app")
    parser.add_argument("-v", "--verbose", help="Increase output verbosity", action="store_true")
    parser.add_argument("--short-log", help="Log without file and line number", action="store_true")
    parser.add_argument("-b", "--browser", help="Open the app in a browser", action="store_true")
    bambooconfig.add_argument(parser)
    args = parser.parse_args()
    level = logging.DEBUG if args.verbose else logging.INFO

    journallog.setup("bambootags-remi", level, journallog.SHORT_FORMAT if args.short_log else journallog.LONG_FORMAT)

    bambooconfig.load(args.config)
    configuration["config_address"] = cfg.remi_address
    configuration["config_port"] = cfg.remi_port
    if args.browser:
        configuration["config_start_browser"] = True

    logging.info("🔵 Started REMI App")

    logger.info(f"App on http://127.0.0.1:{configuration['config_port']}")
    start(BambooTags, address=configuration["config_address"], port=configuration["config_port"],
                        multiple_instance=configuration["config_multiple_instance"],
                        enable_file_cache=configuration["config_enable_file_cache"],
                        start_browser=configuration["config_start_browser"])

if __name__ == "__main__":
    main()