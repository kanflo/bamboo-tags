"""Slot UI in the app."""

import logging
from remi.gui import *
from remi import start, gui # pyright: ignore[reportUnknownVariableType]
from typing import Any
import remiapp.widgets as remiwidgets
from datatypes.tag import Tag as NCFTag  # Remi has a `Tag` class TODO: Rename Tag to NCFTag

logger = logging.getLogger(__name__)

class SlotUI():
    def __init__(self, slot_index: int, developer_mode: bool = False):
        self.slot_index = slot_index
        self.developer_mode = developer_mode
        self.tag_written = False
        self._tag: NCFTag|None = None
        self.slot_box = VBox()
        self.slot_box.attr_class = "VBox"
        self.slot_box.attr_editor_newclass = False
        self.slot_box.css_align_items = "center"
        self.slot_box.css_display = "flex"
        self.slot_box.css_flex_direction = "column"
        self.slot_box.css_height = "240px"
        self.slot_box.css_justify_content = "space-around"
        self.slot_box.css_order = "-1"
        self.slot_box.css_position = "static"
        self.slot_box.css_top = "20px"
        self.slot_box.css_width = "140px"
        self.slot_box.variable_name = "slot_box"
        self.slot_label = Label()
        self.slot_label.attr_class = "Label"
        self.slot_label.attr_editor_newclass = False
        self.slot_label.css_height = "20px"
        self.slot_label.css_order = "-1"
        self.slot_label.css_position = "static"
        self.slot_label.css_text_align = "center"
        self.slot_label.css_font_size = "25px"
        self.slot_label.css_top = "20px"
        self.slot_label.css_width = "100px"
        self.slot_label.text = f"Slot {slot_index + 1}"
        self.slot_label.variable_name = "slot_label"
        self.slot_box.append(self.slot_label, "slot_label") # pyright: ignore[reportUnknownMemberType]
        self.slot_color_circle = remiwidgets.Circle(color="#f00")
        self.slot_color_circle.css_top = "20px"

        self.slot_box.append(self.slot_color_circle, "slot_color_circle") # pyright: ignore[reportUnknownMemberType]

        self.slot_color_name = Label()
        self.slot_color_name.attr_class = "Label"
        self.slot_color_name.attr_editor_newclass = False
        self.slot_color_name.css_height = "30px"
        self.slot_color_name.css_order = "-1"
        self.slot_color_name.css_position = "static"
        self.slot_color_name.css_text_align = "center"
        self.slot_color_name.css_top = "20px"
        self.slot_color_name.css_width = "100px"
        self.slot_color_name.text = "Color Placeholder"
        self.slot_color_name.variable_name = "slot_color_name"
        self.slot_box.append(self.slot_color_name, "slot_color_name") # pyright: ignore[reportUnknownMemberType]
        self.slot_maker_label = Label()
        self.slot_maker_label.attr_class = "Label"
        self.slot_maker_label.attr_editor_newclass = False
        self.slot_maker_label.css_height = "30px"
        self.slot_maker_label.css_order = "-1"
        self.slot_maker_label.css_position = "static"
        self.slot_maker_label.css_text_align = "center"
        self.slot_maker_label.css_top = "20px"
        self.slot_maker_label.css_width = "100px"
        self.slot_maker_label.text = "Filament Placeholder"
        self.slot_maker_label.variable_name = "slot_maker_label"
        self.slot_box.append(self.slot_maker_label,"slot_maker_label") # pyright: ignore[reportUnknownMemberType]

        # Shown when the filament would run out in the last print job
        self.runout_label = Label("⚠ Will run out")
        self.runout_label.css_height = "20px"
        self.runout_label.css_text_align = "center"
        self.runout_label.css_width = "120px"
        self.runout_label.style.update({"color": "#d00", "font-weight": "bold", "visibility": "hidden"}) # pyright: ignore[reportUnknownMemberType]
        self.slot_box.append(self.runout_label, "runout_label") # pyright: ignore[reportUnknownMemberType]

        self.bottom_box = HBox()
        self.bottom_box.css_height = "20px"
        self.spinner = gui.Spinner(size=16)
        if "margin" in self.spinner.visible_style:
            del self.spinner.visible_style["margin"]
        self.edit_icon_button = remiwidgets.IconButton(slot_index)
        self.edit_icon_button.attributes["title"] = "Edit tag" # pyright: ignore[reportUnknownMemberType]
        self.edit_icon_button.hide()
        self.edit_enabled = False
        # Developer mode: erases the tag so that it reads as unwritten
        self.erase_icon_button = remiwidgets.IconButton(slot_index, icon="fa-eraser")
        self.erase_icon_button.attributes["title"] = "Erase tag" # pyright: ignore[reportUnknownMemberType]
        self.erase_icon_button.hide()

        self.bottom_box.append(self.edit_icon_button, "edit_icon_button") # pyright: ignore[reportUnknownMemberType]
        self.bottom_box.append(self.erase_icon_button, "erase_icon_button") # pyright: ignore[reportUnknownMemberType]
        self.bottom_box.append(self.spinner, "slot_spinner") # pyright: ignore[reportUnknownMemberType]
        self.slot_box.append(self.bottom_box, "bottom_box") # pyright: ignore[reportUnknownMemberType]

        self.set_state("init")

    @property
    def tag(self) -> NCFTag|None:
        return self._tag

    @tag.setter
    def tag(self, tag: NCFTag):
        self._tag = tag

    def set_state(self, state: str):
        """Set shelf state"""
        match state:
            case "notag":
                self.tag_written = False
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "hidden"})
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.enable_edit_button(False)
            case "init":
                self.tag_written = False
                self.spinner.set_size(32, 32)
                self.spinner.start()
                self.slot_color_circle.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "hidden"})
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.enable_edit_button(False)
            case "syncing":
                self.tag_written = True
                self.spinner.set_size(32, 32)
                self.spinner.start()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)
            case "error":
                self.tag_written = True
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.set_filament_type("Error syncing")
                self.enable_edit_button(True)
            case "synced":
                self.tag_written = True
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)
            case "newtag":
                self.tag_written = False
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.set_filament_type("New tag")
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)

    def set_runout_warning(self, warning: bool):
        """Show or hide the warning that the filament would run out"""
        self.runout_label.style.update({"visibility": "visible" if warning else "hidden"}) # pyright: ignore[reportUnknownMemberType]

    def set_developer_mode(self, developer_mode: bool):
        """Show or hide the developer tools of the slot"""
        if developer_mode != self.developer_mode:
            self.developer_mode = developer_mode
            self.enable_edit_button(self.edit_enabled)

    def enable_edit_button(self, enable: bool):
        self.edit_enabled = enable
        if enable:
            self.edit_icon_button.show()
        else:
            self.edit_icon_button.hide()
        # The erase button is only usable for written tags
        if enable and self.tag_written and self.developer_mode:
            self.erase_icon_button.show()
        else:
            self.erase_icon_button.hide()

    def set_color_code(self, color: str):
        logger.debug(f"Setting slot color code: {color}")
        self.slot_color_circle.set_color(f"#{color}")

    def set_color_name(self, color_name: str):
        self.slot_color_name.text = color_name

    def set_filament_type(self, filament_type: str):
        self.slot_maker_label.text = filament_type

    def get_ui(self) -> Any:
        return self.slot_box
