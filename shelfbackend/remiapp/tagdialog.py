"""The dialog for editing tags"""


import logging
import time
from typing import Any

import requests
import yaml

from remi.gui import *
from remi import App, gui # pyright: ignore[reportUnknownVariableType]

import remiapp.widgets as remiwidgets
from remiapp.filamenteditdialog import lookup_spool_weight
from client import ShelfClient
from config import config
from datatypes.tag import Tag as NFCTag  # Remi has a `Tag` class
import messages
import readerapi


LAST_TAG_FILE = "data/last_tag.yaml"
# Filament weight of a fresh roll in grams
FRESH_ROLL_FILAMENT_WEIGHT = 1000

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

        fresh_tag: bool = not tag.is_valid

        self._client = client
        self.slot_index = slot_index
        self._tag: NFCTag = NFCTag("0")  # Illegal UID, will be set below
        self._tag.copy(tag)
        logger.info(f"Edit {'new ' if fresh_tag else ''}filament {self._tag} in slot {slot_index+1}")
        super(GenericDialog, self).__init__(*args, **kwargs) # pyright: ignore[reportUnknownArgumentType]
        self.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"}) # pyright: ignore[reportUnknownMemberType]

        t = Label(f"Edit {'new ' if fresh_tag else ''}filament in slot {slot_index+1}")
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
        # Note that the tag is set to valid after these calls, this is why we
        # have the variable fresh_tag
        if fresh_tag and old_tag is not None:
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

        # Weights. The spool weight follows the maker and filament type until the user edits it.
        self._spool_weights: list[dict[str, Any]] = []
        response = self._client.exchange_message(messages.GetSpoolWeightsMessage())
        if isinstance(response, messages.GetSpoolWeightsResponse):
            self._spool_weights = response.spool_weights
        else:
            logger.error(f"Failed to get spool weights from backend: {response}")
        filament_weight: int|None = None
        spool_weight: int|None = None
        if not fresh_tag:
            response = self._client.exchange_message(messages.GetFilamentsMessage())
            if isinstance(response, messages.GetFilamentsResponse):
                for filament in response.filaments:
                    if filament.get("uid") == self._tag.uid:
                        filament_weight = int(filament["weight"]) if filament.get("weight") else None
                        spool_weight = int(filament["empty_spool_weight"]) if filament.get("empty_spool_weight") is not None else None
        if spool_weight is None:
            spool_weight = lookup_spool_weight(self._spool_weights, self._tag.maker, self._selected_type_code())
        self._spool_weight_edited: bool = False
        # The total weight is prefilled from filament and spool weight until the user edits it
        self._total_weight_edited: bool = False

        if fresh_tag:
            self.fresh_roll_checkbox: CheckBox = CheckBox(False)
            self.fresh_roll_checkbox.onchange.do(self._on_fresh_roll_changed) # pyright: ignore[reportUnknownMemberType]
            self.add_field_with_label("fresh_roll_checkbox", "Fresh roll", self.fresh_roll_checkbox)
        if fresh_tag:
            # The scale reading of a fresh roll, the spool weight is this minus the filament weight
            self.total_weight_field: SpinBox = SpinBox("", 0, 100000, width=200, height=20)
            self.total_weight_field.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
            self.total_weight_field.onchange.do(self._on_total_weight_changed) # pyright: ignore[reportUnknownMemberType]
            self.add_field_with_label("total_weight_field", "Total weight (g)", self.total_weight_field)
        self.filament_weight_field: SpinBox = SpinBox("" if filament_weight is None else filament_weight, 0, 100000, width=200, height=20)
        self.filament_weight_field.onchange.do(self._on_filament_weight_changed) # pyright: ignore[reportUnknownMemberType]
        self.add_field_with_label("filament_weight_field", "Filament weight (g)", self.filament_weight_field)
        self.spool_weight_field: SpinBox = SpinBox("" if spool_weight is None else spool_weight, 0, 10000, width=200, height=20)
        self.spool_weight_field.onchange.do(self._on_spool_weight_changed) # pyright: ignore[reportUnknownMemberType]
        self.maker_field.onchange.do(self._on_maker_or_type_changed) # pyright: ignore[reportUnknownMemberType]
        self.filament_dropdown.onchange.do(self._on_maker_or_type_changed) # pyright: ignore[reportUnknownMemberType]
        self.add_field_with_label("spool_weight_field", "Spool weight (g)", self.spool_weight_field)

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

    def _selected_type_code(self) -> str:
        """The type code of the filament type selected in the dropdown"""
        filament_name = str(self.filament_dropdown.get_value())
        filaments = NFCTag.read_filaments()
        for code in filaments:
            if filament_name == filaments[code]:
                return code
        return self._tag.type_code

    @staticmethod
    def _weight_value(field: SpinBox) -> int|None:
        """The value of a weight field, None if empty"""
        value = str(field.get_value()).strip()
        if len(value) == 0:
            return None
        try:
            return int(float(value))
        except ValueError:
            return None

    def _is_fresh_roll(self) -> bool:
        return hasattr(self, "fresh_roll_checkbox") and self.fresh_roll_checkbox.get_value()

    def _on_fresh_roll_changed(self, widget: Widget, checked: bool):
        del widget
        self.total_weight_field.set_enabled(checked) # pyright: ignore[reportUnknownMemberType]
        if checked:
            self.filament_weight_field.set_value(FRESH_ROLL_FILAMENT_WEIGHT) # pyright: ignore[reportUnknownMemberType]
            self._update_weights()

    def _on_total_weight_changed(self, widget: Widget, value: str):
        del widget, value
        self._total_weight_edited = True
        self._update_weights()

    def _on_filament_weight_changed(self, widget: Widget, value: str):
        del widget, value
        self._update_weights()

    def _update_weights(self):
        """For a fresh roll, prefill the total weight from the filament and known spool weight, or once
        the user has entered the total weight, compute the spool weight as total minus filament weight"""
        if not self._is_fresh_roll():
            return
        filament = self._weight_value(self.filament_weight_field)
        if filament is None:
            return
        if not self._total_weight_edited:
            spool = self._weight_value(self.spool_weight_field)
            if spool is not None:
                self.total_weight_field.set_value(filament + spool) # pyright: ignore[reportUnknownMemberType]
            return
        total = self._weight_value(self.total_weight_field)
        if total is None or total < filament:
            return
        self.spool_weight_field.set_value(total - filament) # pyright: ignore[reportUnknownMemberType]
        # A measured spool weight, save it to the spool weight table
        self._spool_weight_edited = True

    def _on_spool_weight_changed(self, widget: Widget, value: str):
        del widget, value
        self._spool_weight_edited = True
        # The spool weight was entered by hand, derive the total weight from it
        self._total_weight_edited = False
        self._update_weights()

    def _on_maker_or_type_changed(self, widget: Widget, value: str):
        """Follow the known spool weight for the maker and filament type unless the user has edited it"""
        del widget, value
        if self._spool_weight_edited:
            return
        spool_weight = lookup_spool_weight(self._spool_weights, str(self.maker_field.get_value()), self._selected_type_code())
        self.spool_weight_field.set_value("" if spool_weight is None else spool_weight) # pyright: ignore[reportUnknownMemberType]
        self._update_weights()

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
        self._tag.type_code = self._selected_type_code()
        filament_weight = self._weight_value(self.filament_weight_field)
        spool_weight = self._weight_value(self.spool_weight_field)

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
            if filament_weight is not None or spool_weight is not None:
                response = self._client.exchange_message(messages.SetFilamentWeightMessage(self._tag.uid, filament_weight, spool_weight))
                logger.info(f"Saved filament weight {filament_weight}g, spool weight {spool_weight}g: {response}")
            known_spool_weight = lookup_spool_weight(self._spool_weights, self._tag.maker, self._tag.type_code)
            if self._spool_weight_edited and spool_weight is not None and spool_weight != known_spool_weight and len(self._tag.maker.strip()) > 0:
                response = self._client.exchange_message(messages.SaveSpoolWeightMessage(self._tag.maker, self._tag.type_code, spool_weight, True))
                logger.info(f"Saved spool weight {self._tag.maker}/{self._tag.type_code} = {spool_weight}g: {response}")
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
