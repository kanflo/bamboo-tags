from enum import Enum, auto
import logging
import sys
from tkinter.tix import ComboBox
from typing import Any

from docutils.nodes import container

from client import ShelfClient

import remi
import remiapp.widgets as remiwidgets
from remi.gui import *
from remi import start, App, gui # pyright: ignore[reportUnknownVariableType]


logger = logging.getLogger(__name__)

class ButtonMode(Enum):
    # Cancel to the left, OK to the right
    CANCEL_OK = auto()
    # Close to the right
    CLOSE = auto()
    # Custom button to the left, Close to the right
    CUSTOM_CLOSE = 3

button_labels: dict[ButtonMode, tuple[str, str]] = {
    ButtonMode.CANCEL_OK: ("Cancel", "OK"),
    ButtonMode.CLOSE: ("", "Close"),
    ButtonMode.CUSTOM_CLOSE: ("", "Close"),
}

class SimpleSettingsParent:
    def __init__(self, parent: Any | None = None):
        self._parent: Any | None = parent

    def settings_closed(self, dialog: Any, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        logger.info(f"Settings dialog closed: {dialog}, was_cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]


class SimpleSettings(gui.GenericDialog, SimpleSettingsParent):
    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, title: str, button_mode: ButtonMode, *args, **kwargs) -> None:
        """Create a dialog

        Args:
            title (str): Title of dialog
            button_mode (ButtonMode): Button mode
        """
        self._client = client
        self._title: str = title
        self._button_mode: ButtonMode = button_mode
        gui.GenericDialog.__init__(self, title=title, *args, **kwargs)
        SimpleSettingsParent.__init__(self)
        #super().__init__(*args, **kwargs) # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        self.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"}) # pyright: ignore[reportUnknownMemberType]

        t = Label(self._title)
        t.add_class("DialogTitle") # pyright: ignore[reportUnknownMemberType]
        self.append(t, "title") # pyright: ignore[reportUnknownMemberType]

        self.inputs = {}
        self.actions = {}

        self.central_container = Container()
        self.central_container.style.update({"display": "block", "overflow": "auto", "margin": "5px"}) # pyright: ignore[reportUnknownMemberType]
        self.central_container.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]

        self.spinner_label: Label = Label("")
        self.spinner_label.css_margin = "10px"  # Make the label align with the spinner

        self.spinner = remiwidgets.Spinner(size=16)

        self.left_button: Button | None = None
        self.right_button: Button | None = None

        if button_mode != ButtonMode.CLOSE:
            if button_mode == ButtonMode.CUSTOM_CLOSE:
                self.left_button = Button(kwargs["custom_button_label"]) # pyright: ignore[reportUnknownArgumentType]
            else:
                self.left_button = Button(button_labels[button_mode][0])
            self.left_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
            self.left_button.css_margin = "3px"

        self.right_button = Button(button_labels[button_mode][1])
        self.right_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
        self.right_button.css_margin = "3px"

        bottom_container = Container(height=35)
        bottom_container.css_display = "block"
        bottom_container.style["overflow"] = "visible"
        bottom_container.set_layout_orientation(Container.LAYOUT_HORIZONTAL) # pyright: ignore[reportUnknownMemberType]

        bottom_container.append(self.spinner, "spinner") # pyright: ignore[reportUnknownMemberType]
        bottom_container.append(self.spinner_label, "spinner_label") # pyright: ignore[reportUnknownMemberType]
        bottom_container.append(self.right_button, "right_button") # pyright: ignore[reportUnknownMemberType]
        if self.left_button is not None:
            bottom_container.append(self.left_button, "left_button") # pyright: ignore[reportUnknownMemberType]
        if self.left_button is not None:
            self.left_button.style["float"] = "right"
        self.right_button.style["float"] = "right"

        self.append(self.central_container, "central_container") # pyright: ignore[reportUnknownMemberType]
        self.append(bottom_container, "buttons_container") # pyright: ignore[reportUnknownMemberType]

        if button_mode == ButtonMode.CLOSE:
            self.right_button.onclick.connect(self.close_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
            #self.right_button.onclick.connect(self.cancel_dialog) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        elif button_mode == ButtonMode.CANCEL_OK:
            assert self.left_button is not None
            #self.left_button.onclick.connect(self.cancel_dialog) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self.left_button.onclick.connect(self.cancel_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self.right_button.onclick.connect(self.ok_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        elif button_mode == ButtonMode.CUSTOM_CLOSE:
            assert self.left_button is not None
            self.left_button.onclick.connect(self.custom_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self.right_button.onclick.connect(self.close_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

        self._base_app_instance = None
        self._old_root_widget = None

    def add_string_setting(self, title: str, key: str, value: str, editable: bool = True) -> None:
        """Add a string setting

        Args:
            title (str): Title of setting
            key (str): Key of setting, must be unique in this dialog
            value (str): Value of setting
            editable (bool, optional): If the setting is to be an editable text field or a caption. Defaults to True.
        """
        logger.info(f"Adding string setting with title {title}, key {key}, value {value} and editable {editable}")
        field: TextInput = TextInput(single_line=True, width=200, height=20)
        field.set_text(value) # pyright: ignore[reportUnknownMemberType]
        field.set_enabled(editable) # pyright: ignore[reportUnknownMemberType]
        self.inputs[key] = field
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(label, key="lbl" + key)
        container.append(self.inputs[key], key=key)
        self.central_container.append(container, key=key)

    def add_dropdown_setting(self, title: str, key: str, values: list[str], selected_index: int) -> None:
        """Add a dropdown setting

        Args:
            title (str): Title of setting
            key (str): Key of setting, must be unique in this dialog
            values (list[str]): List of values for the dropdown
            selected_index (int): Index of the selected value
        """
        logger.info(f"Adding dropdown setting with title {title}, key {key}, values {values}, selected_index {selected_index}")

        dropdown: DropDown = DropDown.new_from_list(values, width=200, height=20) # pyright: ignore[reportUnknownMemberType]
        dropdown.select_by_value(values[selected_index]) # pyright: ignore[reportUnknownMemberType]

        self.inputs[key] = dropdown
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(label, key="lbl" + key)
        container.append(self.inputs[key], key=key)
        self.central_container.append(container, key=key)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(label, key="lbl" + key)
        container.append(self.inputs[key], key=key)
        self.central_container.append(container, key=key)

    def add_action_setting(self, title: str, key: str, value: str) -> None:
        """Add a caption with a button for starting an action

        Args:
            title (str): Title of action
            key (str): Key of setting, must be unique in this dialog
            value (str): Value of setting
        """
        logger.info(f"Adding action setting with title {title}, key {key}, value {value}")
        field: Label = Label(value)
        self.inputs[key] = field
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        container.append(label, key="lbl" + key)

        inner_container = HBox()
        inner_container.style["min-width"] = "40%"
        inner_container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"})
        inner_container.append(self.inputs[key], key=key)

        button = Button("⚙️")
        button.set_size(30, 30) # pyright: ignore[reportUnknownMemberType]
        button.css_margin = "3px"
        button.onclick.connect(self.action_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
        inner_container.append(button, key="btn" + key)
        container.append(inner_container, key="inner" + key)
        self.actions[key] = button
        self.central_container.append(container, key=key)

    def add_spinner(self, caption: str, hidden: bool = True):
        """Add a spinner at the bottom of the dialog

        Args:
            caption (str): Caption visible to the right of the spinner
            hidden (bool, optional): If the spinner should be visible at creation. Defaults to True.
        """
        pass

    def start_spinner(self, caption: str):
        """Set spinner caption and start it.

        Args:
            caption (str): Caption visible to the right of the spinner
        """
        self.spinner_label.set_text(caption) # pyright: ignore[reportUnknownMemberType]
        self.spinner.start()

    def stop_spinner(self):
        """Stop spinner and clear caption."""
        self.spinner_label.set_text("") # pyright: ignore[reportUnknownMemberType]
        self.spinner.stop()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def cancel_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by a click on the cancel button."""
        del emitter
        if self._parent is not None:
            self._parent.settings_closed(self, was_cancelled=True) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def close_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by a click on the close button."""
        del emitter
        if self._parent is not None:
            self._parent.settings_closed(self, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def ok_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of the OK button."""
        del emitter
        if self._parent is not None:
            self._parent.settings_closed(self, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def custom_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of the custom button.
        Typically this would be overridden by subclasses to perform the appropriate action for the custom button."""
        logger.info(emitter) # pyright: ignore[reportUnknownParameterType]
        del emitter
        self.start_spinner("Performing custom action...")

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def action_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of an action button."""
        found: bool = False
        key: str = ""
        button: remi.gui.Button
        for key, button in self.actions.items():
            if button == emitter:
                found = True
                self.user_action(str(key)) # pyright: ignore[reportUnknownArgumentType]
                break
        if not found:
            logger.error(f"No matching action found for emitter {emitter}")

    def user_action(self, key: str):
        """Callback for when the user clicks an action button. The key of the action is passed as an argument.
        Typically this would be overridden by subclasses to perform the appropriate action for each key."""
        logger.info(f"User pressed action {key}")

    def show(self, base_app_instance):
        self._base_app_instance = base_app_instance
        self._old_root_widget = self._base_app_instance.root
        self._base_app_instance.set_root_widget(self)

    def hide(self):
        self._base_app_instance.set_root_widget(self._old_root_widget)
