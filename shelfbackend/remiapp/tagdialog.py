"""The dialog for editing tags"""


import logging
import time

import requests
import yaml

from remi.gui import *
from remi import App, gui # pyright: ignore[reportUnknownVariableType]

import remiapp.widgets as remiwidgets
from client import ShelfClient
from config import config
from datatypes.tag import Tag as NFCTag  # Remi has a `Tag` class
import messages
import readerapi


LAST_TAG_FILE = "data/last_tag.yaml"

logger = logging.getLogger(__name__)


def write_tag(client: ShelfClient, slot_index: int, tag: NFCTag) -> str|None:
    """Write a tag in a slot via the ESP32 tag reader, retrying a few times.
    This is blocking, call it from a thread. Returns None on success or an error message."""
    response: messages.Message|None|bool = client.exchange_message(messages.GetShelfAddress())
    if not isinstance(response, messages.GetShelfAddressResponse) or response.shelf_address is None:
        logger.error("Failed to get shelf address from backend")
        return "Failed to get shelf address from backend"
    api = readerapi.ReaderAPI(response.shelf_address, response.rest_api_address)
    for attempt in range(4):
        if attempt > 0:
            time.sleep(5)
        if api.write_tag(slot_index+1, str(tag.data)):
            return None
    return "Failed to write tag"


class TagDialog(gui.GenericDialog):
    """A dialog for editing tags"""

    def __init__(self, client: ShelfClient, slot_index: int, tag: NFCTag, *args, **kwargs):
        """
        Args:
            client (ShelfClient): The backend client.
            tag (Tag): The tag to edit.
            kwargs: See Container.__init__()
        """
        self._client = client
        self.slot_index = slot_index
        self._tag: NFCTag = NFCTag("0")  # Illegal UID, will be set below
        self._tag.copy(tag)
        logger.info(f"Edit {self._tag.is_valid} {'' if self._tag.is_valid else 'new '}filament {self._tag} in slot {slot_index+1}")
        super(GenericDialog, self).__init__(*args, **kwargs) # pyright: ignore[reportUnknownArgumentType]
        self.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"}) # pyright: ignore[reportUnknownMemberType]

        t = Label(f"Edit {'' if self._tag.is_valid else 'new '}filament in slot {slot_index+1}")
        t.add_class("DialogTitle") # pyright: ignore[reportUnknownMemberType]
        self.append(t, "title") # pyright: ignore[reportUnknownMemberType]

        self.inputs = {}

        self.container = Container()
        self.container.style.update({"display": "block", "overflow": "auto", "margin": "5px"}) # pyright: ignore[reportUnknownMemberType]
        self.container.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]

        filaments = NFCTag.read_filaments()
        filament_list: list[str] = []
        if self._tag.type_code != "" and self._tag.type_code not in filaments:
            # In case our filament list is out of sync
            filament_list.append(f"Unknown ({self._tag.type_code})")

        for f in filaments:
            filament_list.append(filaments[f])
        filament_list = sorted(filament_list)
        logging.info(f"Filament list: {filament_list}")

        # Load last tag if available int the variable old_tag
        old_tag: NFCTag|None = None
        try:
            with open(LAST_TAG_FILE, "r") as f:
                last_tag_data = yaml.safe_load(f)
                if last_tag_data is not None:
                    old_tag = NFCTag(last_tag_data.get("uid", "0"))
                    old_tag.data = last_tag_data.get("data", "")
        except FileNotFoundError:
            pass

        # If the tag is invalid, set owner to that of previous tag if available
        if not self._tag.is_valid and old_tag is not None:
            if old_tag.owner is not None:
                self._tag.owner = old_tag.owner
            self._tag.owner_serial = old_tag.owner_serial
            self._tag.maker = old_tag.maker
            self._tag.type_code = old_tag.type_code
            #self._tag.color_name = old_tag.color_name
            #self._tag.color_code = old_tag.color_code
            #self._tag.print_temperature = old_tag.print_temperature
            #self._tag.bed_temperature = old_tag.bed_temperature

        self.owner_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.filament_dropdown: DropDown = DropDown.new_from_list(filament_list, width=200, height=20) # pyright: ignore[reportUnknownMemberType]
        self.maker_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.color_name_field: TextInput = TextInput(single_line=True, width=200, height=20)

        self.owner_field.set_text(self._tag.owner) # pyright: ignore[reportUnknownMemberType]
        if self._tag.type_code in filaments:
            self.filament_dropdown.select_by_value(filaments[self._tag.type_code]) # pyright: ignore[reportUnknownMemberType]
        else: # Select "Generic PLA"
            self.filament_dropdown.select_by_value("Generic PLA") # pyright: ignore[reportUnknownMemberType]
        self.maker_field.set_text(self._tag.maker) # pyright: ignore[reportUnknownMemberType]
        self.color_name_field.set_text(self._tag.color_name) # pyright: ignore[reportUnknownMemberType]

        # Convert color code into Remi supported color code
        color_code = self._tag.color_code
        if color_code == "":
            color_code = "000000"
        elif len(color_code) == 8:
            color_code = color_code[:6]
        color_code = f"#{color_code}"

        self.color_picker = gui.ColorPicker(color_code, width=200, height=20, margin='2px')
        # Dont't need this event
#        self.color_picker.onchange.do(self.color_picker_changed)

        self.add_field_with_label("owner_field", "Owner", self.owner_field)
        self.add_field_with_label("filament_dropdown", f"Filament Type", self.filament_dropdown)
        self.add_field_with_label("maker_field", "Maker", self.maker_field)
        self.add_field_with_label("color_name_field", "Color", self.color_name_field)
        self.add_field_with_label("color_picker", "", self.color_picker)

        self.status_label = Label("")
        self.status_label.css_margin = "10px"  # Make the label align with the spinner
        self.spinner = remiwidgets.Spinner(size=16)
        self.cancel_button: Button = Button("Cancel")
        self.cancel_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
        self.cancel_button.css_margin = "3px"
        self.save_button: Button = Button("Save")
        self.save_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
        self.save_button.css_margin = "3px"
        container = Container(height=35)
        container.css_display = "block"
        container.style["overflow"] = "visible"
        container.set_layout_orientation(Container.LAYOUT_HORIZONTAL) # pyright: ignore[reportUnknownMemberType]

        container.append(self.spinner, "spinner") # pyright: ignore[reportUnknownMemberType]
        container.append(self.status_label, "status_label") # pyright: ignore[reportUnknownMemberType]
        container.append(self.save_button, "save_button") # pyright: ignore[reportUnknownMemberType]
        container.append(self.cancel_button, "cancel_button") # pyright: ignore[reportUnknownMemberType]
        self.save_button.style["float"] = "right"
        self.cancel_button.style["float"] = "right"

        self.append(self.container, "central_container") # pyright: ignore[reportUnknownMemberType]
        self.append(container, "buttons_container") # pyright: ignore[reportUnknownMemberType]

        self.save_button.onclick.connect(self.confirm_dialog) # pyright: ignore[reportUnknownMemberType]
        self.cancel_button.onclick.connect(self.cancel_dialog) # pyright: ignore[reportUnknownMemberType]

        self._base_app_instance: App | None = None
        self._old_root_widget: gui.Widget | None = None

    def add_field_with_label(self, key: str, label_description: str, widget: Widget):
        """
        Adds a field to the dialog together with a descriptive label and a unique identifier.

        Note: You can access to the fields content calling the function GenericDialog.get_field(key).

        Args:
            key (str): The unique identifier for the field.
            label_description (str): The string content of the description label.
            widget (Widget): The instance of the field Widget. It can be for example a TextInput or maybe
            a custom widget.
        """
        self.inputs[key] = widget
        label = Label(label_description)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(label, key="lbl" + key)
        container.append(self.inputs[key], key=key)
        self.container.append(container, key=key)

    def add_field(self, key: str, widget: Widget):
        """
        Adds a field to the dialog with a unique identifier.

        Note: You can access to the fields content calling the function GenericDialog.get_field(key).

        Args:
            key (str): The unique identifier for the field.
            field (Widget): The widget to be added to the dialog, TextInput or any Widget for example.
        """
        self.inputs[key] = widget
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(self.inputs[key], key=key)
        self.container.append(container, key=key)

    def get_field(self, key: str):
        """
        Args:
            key (str): The unique string identifier of the required field.

        Returns:
            Widget field instance added previously with methods GenericDialog.add_field or
            GenericDialog.add_field_with_label.
        """
        return self.inputs[key]

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def confirm_dialog(self, emitter):
        """Event generated by the OK button click.
        """
        del emitter
        logger.info("Starting tag writer thread")
        t = threading.Thread(target=self._tag_writer_thread)
        t.daemon = True
        t.start()
        return ()

    def _tag_writer_thread(self):
        """A thread that is started when the user clicks "ok" in the filament edit dialog.
        It will post the tag update to the ESP32 tag reader and, if successful, close the
        edit dialog. If any errors occur, the user will be informed and the save button will
        be re-enabled so that the user can try again."""

        # Make sure the user does not hammer the "OK" button
        self.save_button.set_enabled(False)

        color_code = str(self.color_picker.get_value()).lower()
        color_code = color_code.replace("#", "")  # The format of the color code is RRGGBBAA
        color_code += "ff"  # Add transparency, something the color picker currently cannot handle

        self.status_label.set_text("Writing Filament Tag...")
        self.spinner.start()

        bumped_tag_serial: bool = False
        if self._tag.owner_serial == "":
            bumped_tag_serial = True
            self._tag.owner_serial = f"{config['current_serial']:04x}"
        self._tag.color_name = str(self.color_name_field.text)
        self._tag.color_code = color_code
        self._tag.maker = str(self.maker_field.text)
        self._tag.owner = str(self.owner_field.text)
        filament_name: str = self.filament_dropdown.get_value()
        logger.info(f"'{filament_name}'")
        filaments = NFCTag.read_filaments()
        for f in filaments:
            if filament_name == filaments[f]:
                self._tag.type_code = f
                break

        logger.info(f"Writing tag {self._tag} in slot {self.slot_index}")
        error = write_tag(self._client, self.slot_index, self._tag)
        success: bool = error is None
        if success:
            # Save tag content as YAML to "data/last_tag.yaml"
            with open(LAST_TAG_FILE, "w") as f:
                yaml.dump({
                    "uid": self._tag.uid,
                    "data": self._tag.data
                }, f)

        if success:
            if bumped_tag_serial:
                config["current_serial"] = int(config["current_serial"]) + 1
                # TODO: Persist serial config on disk
            response: messages.Message|None|bool = self._client.exchange_message(messages.TagFound(self.slot_index, self._tag))
            logger.info(f"Published tag to backend: {response}")
            self.hide()
        else:
            self.status_label.set_text(error) # pyright: ignore[reportUnknownMemberType]
            self.save_button.set_enabled(True) # pyright: ignore[reportUnknownMemberType]

        logger.info(f"Tag writer thread exit with success: {success}")

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def cancel_dialog(self, emitter):
        """Event generated by the Cancel button click."""
        del emitter
        self.hide()
        return ()

    def show(self, base_app_instance: App):
        self._base_app_instance = base_app_instance
        self._old_root_widget = self._base_app_instance.root # pyright: ignore[reportUnknownMemberType]
        self._base_app_instance.set_root_widget(self) # pyright: ignore[reportUnknownMemberType]

    def hide(self):
        self._base_app_instance.set_root_widget(self._old_root_widget) # pyright: ignore[reportUnknownMemberType, reportOptionalMemberAccess]
