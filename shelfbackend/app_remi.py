# -*- coding: utf-8 -*-

"""The filament shelf frontend webb app."""


import logging
from remi.gui import *
from remi import start, App, gui # pyright: ignore[reportUnknownVariableType]
import sys
import time
import json
import remiapp.widgets as remiwidgets
from remiapp.slotui import SlotUI
from remiapp.tagdialog import TagDialog
from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from datatypes.shelf import FilamentShelf
from datatypes.slot import Slot
import messages
from client import ShelfClient
from settings import SettingType

SLOT_COUNT = 4


logger = logging.getLogger(__name__)


def spinning_cursor():
    while True:
        for cursor in "⢿⣻⣽⣾⣷⣯⣟⡿":
            yield cursor


class FilamentShelfApp(App, SimpleSettingsParent):
    def __init__(self, *args, **kwargs):
        self.has_ui: bool = False
        self.last_shelf_update: float = 0
        self.slots: list[SlotUI] = []
        self.printer_name: Label|None = None
        self.shelf_update_count: int = 0

        # This is the client used to interact with the backend
        self.client = ShelfClient(client_name="REMI")
        # This is the client used for receiving push messages from the backend
        self.push_client = ShelfClient(client_name="REMI Push")

        self.settings_dialog: SimpleSettings|None = None
        self.second_settings_dialog: SimpleSettings|None = None

        self.connect_clients()
        self.update()

        if not "editing_mode" in kwargs.keys():
            super(FilamentShelfApp, self).__init__(*args, static_file_path={"my_res":"./res/"}) # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]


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


    def on_settings_button_pressed(self, widget: remiwidgets.IconButton):
        """Settings button was pressed. Present settings dialog"""
        #self.dialog = SimpleSettings(self.client, title="Settings", button_mode=ButtonMode.CLOSE, width="500px")
        self.settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="settings", title="Settings", button_mode=ButtonMode.CUSTOM_CLOSE, width="500px", custom_button_label="Fupp!")
        #self.dialog = SimpleSettings(self.client, title="Settings", button_mode=ButtonMode.CANCEL_OK, width="500px")

        shelf_address: str = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.settings_dialog.add_header("Shelf Settings")
        self.settings_dialog.add_action_setting("Address", "shelf_address", shelf_address)
        # TODO: Parse from shelf_address or query from shelf
        self.settings_dialog.add_action_setting("Shelf Name", "shelf_name", "bambootags")
        self.settings_dialog.add_label_setting("Last Seen", "last_seen", "Just now")
        self.settings_dialog.add_action_setting("Firmware Version", "firmware_version", "1.0.0 (Update available)")

        self.settings_dialog.add_dotted_line()
        self.settings_dialog.add_header("Printer")
        self.settings_dialog.add_action_setting("Printer Settings", "printer_settings", "Connected")
        self.settings_dialog.add_dotted_line()
        self.settings_dialog.add_header("Bambu Cloud")
        self.settings_dialog.add_action_setting("Status", "cloud_status", "Connected")

        self.settings_dialog.add_dotted_line()
        self.settings_dialog.add_checkbox_setting("Enable AMS", "enable_ams", True)

        #self.settings_dialog.add_string_setting("Printer Name", "printer_name", "Bambulab P1S", editable=True)
        #self.settings_dialog.add_string_setting("Your Name", "your_name", "Johan", editable=False)
        #self.settings_dialog.add_action_setting("Printer IP", "printer_ip", "192.168.1.100")
        #self.settings_dialog.add_dropdown_setting("Print Quality", "print_quality", ["Low", "Medium", "High"], selected_index=1)
        self.settings_dialog.show(self)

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


    def handle_shelf_address_settings(self):
        """Handle the shelf address settings action. Present a dialog to change the shelf address."""
        self.second_settings_dialog = SimpleSettings(self.client, parent=self, dialog_key="shelf_address", title="Change Shelf Address", button_mode=ButtonMode.CANCEL_OK, width="400px")
        current_address = self.client.get_setting(SettingType.SHELF_ADDRESS) or "Not set"
        self.second_settings_dialog.add_string_setting("Shelf Address", "shelf_address", current_address, editable=True)
        self.second_settings_dialog.show(self)


    def settings_closed(self, dialog: SimpleSettings, dialog_key: str, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        logger.info(f"Settings dialog closed: {dialog_key}, was_cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]
        #printer_name = dialog.get_string_setting("printer_name")
        #if printer_name:
        #    logger.info(f"Updating printer name to {printer_name}")
        #    self.printer_name.set_text(printer_name) # pyright: ignore[reportOptionalMemberAccess]
        if was_cancelled:
            logger.info("User cancelled the settings dialog, no changes will be made.")
            return
        if dialog_key == "settings":
            assert self.settings_dialog
            printer_name = self.settings_dialog.get_input_value("printer_name")
            your_name = self.settings_dialog.get_input_value("your_name")
            printer_ip = self.settings_dialog.get_input_value("printer_ip")
            print_quality = self.settings_dialog.get_input_value("print_quality")
            logger.info(f"Got settings: printer_name={printer_name}, your_name={your_name}, printer_ip={printer_ip}, print_quality={print_quality}")
        elif dialog_key == "shelf_address":
            assert self.second_settings_dialog
            shelf_address = self.second_settings_dialog.get_input_value("shelf_address")
            logger.info(f"Got shelf address: {shelf_address}")

    def on_edit_button_pressed(self, widget: remiwidgets.IconButton):
        """Filament edit button was pressed. Present tag editor dialog"""
        logger.info(f"Click on slot index {widget.slot_index+1}")
        ui_slot: SlotUI = self.slots[widget.slot_index]
        if not ui_slot.tag:
            logger.error(f"Internal error! Tag in slot {widget.slot_index+1} is none!")
            return
        self.tag_dialog = TagDialog(self.client, widget.slot_index, ui_slot.tag, width="500px")
        self.tag_dialog.show(self)


    def main(self):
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
            </style>
            """
        self.page.children["head"].add_child("mycss", my_css_head)
        return FilamentShelfApp.construct_ui(self)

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
        top_label_box.css_width = "250px"
        top_label_box.variable_name = "top_label_box"
        self.printer_name = Label()  # Name of 3D printer
        self.printer_name.attr_class = "Label"
        self.printer_name.attr_editor_newclass = False
        self.printer_name.css_font_size = "24px"
        self.printer_name.css_height = "30px"
        self.printer_name.css_order = "-1"
        self.printer_name.css_position = "static"
        self.printer_name.css_top = "20px"
        self.printer_name.css_width = "200px"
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
            ui_slot: SlotUI = SlotUI(i)
            self.slots.append(ui_slot) # pyright: ignore[reportUnknownMemberType]
            filament_box.append(ui_slot.get_ui(), f"slot{i}_box") # pyright: ignore[reportUnknownMemberType]
            ui_slot.edit_icon_button.onclick.do(self.on_edit_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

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

        self.main_box = main_box
        self.has_ui = True
        self.update()
        return self.main_box


    def idle(self):
        message: messages.Message|None = self.push_client.recv_message()
        if message:
            logger.info(message)
            self.shelf_update_count += 1
            self.printer_name.text = f"{self.shelf_update_count} updates" # pyright: ignore[reportOptionalMemberAccess]
            self.update()


    def update(self):
        logger.info("Updating REMI display")
        if not self.has_ui:
            return
        shelf_state: messages.Message|None = self.client.send_request(messages.ShelfState())
        if shelf_state is not None and isinstance(shelf_state, messages.ShelfState):
            shelf: FilamentShelf|None = shelf_state.shelf
            logger.info(shelf)
            if not shelf:
                return

            self.printer_name.set_text(shelf.printer_name) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]
            logger.info(f"Backend:")
            for i in range(SLOT_COUNT):
                slot: Slot = shelf.slot(i)
                #logger.info(f"[{i}] {slot}")
                ui_slot: SlotUI = self.slots[i]
                ui_slot.tag = slot.tag # pyright: ignore[reportAttributeAccessIssue]
                if not slot.tag_present():
                    ui_slot.set_state("notag")
                else:
                    logger.info("Tag present")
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
#            logger.info(f" ⚪ REMI ⚪⚪⚪⚪⚪ {shelf._last_update}")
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
    level = logging.DEBUG if "-v" in sys.argv else logging.INFO
    if "--full-log" in sys.argv:
        # Log with file, line number etc.
        logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    else:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=level)

    if "-b" in sys.argv:
        configuration["config_start_browser"] = True

    logging.info("🔵 Started REMI App")

    logger.info(f"App on http://127.0.0.1:{configuration['config_port']}")
    start(FilamentShelfApp, address=configuration["config_address"], port=configuration["config_port"],
                        multiple_instance=configuration["config_multiple_instance"],
                        enable_file_cache=configuration["config_enable_file_cache"],
                        start_browser=configuration["config_start_browser"])

if __name__ == "__main__":
    main()