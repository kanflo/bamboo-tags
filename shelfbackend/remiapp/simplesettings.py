from enum import Enum, auto
import logging
from typing import Any

import remi
import remiapp.widgets as remiwidgets
from remi.gui import *
from remi import App, gui # pyright: ignore[reportUnknownVariableType]

from client import ShelfClient


logger = logging.getLogger(__name__)

class ButtonMode(Enum):
    # Cancel to the left, OK to the right
    CANCEL_OK = auto()
    # Close to the right
    CLOSE = auto()
    # Custom button to the left, Close to the right
    CUSTOM_CLOSE = 3
    # Close button to the left, Custom to the right
    CLOSE_CUSTOM = 3
    # Single Custom button to the right
    CUSTOM = 4

button_labels: dict[ButtonMode, tuple[str, str]] = {
    ButtonMode.CANCEL_OK: ("Cancel", "OK"),
    ButtonMode.CLOSE: ("", "Close"),
    ButtonMode.CUSTOM_CLOSE: ("", "Close"),
    ButtonMode.CLOSE_CUSTOM: ("Close", ""),
    ButtonMode.CUSTOM: ("", ""),
}

class SimpleSettingsParent:

    settings_parent: "SimpleSettingsParent | None"

    """An interface for the parent of a SimpleSettings dialog.
    The parent can be notified when the dialog is ok:ed/closed, and whether it was cancelled or not."""
    def __init__(self, parent: "SimpleSettingsParent | None" = None):
        logger.info(f"⚪⚪⚪⚪⚪⚪⚪ SimpleSettingsParent constructor with parent {parent}")
        self.settings_parent = parent

    def settings_closed(self, dialog: Any, dialog_key: str, was_cancelled: bool):
        """Callback for when the settings dialog is closed."""
        del dialog
        logger.warning(f"You should override this method, but your settings dialog {dialog_key} was closed. Cancelled: {was_cancelled}") # pyright: ignore[reportUnknownParameterType]

    def settings_ok(self, dialog: Any, dialog_key: str) -> bool:
        """Callback for when the user OK:ed the settings dialog. If the overridden function returns True
        the dialog will be closed, if it returns False the dialog will remain open.
        This allows for validating settings before closing the dialog."""
        del dialog
        logger.warning(f"You should override this method, but your settings dialog {dialog_key} was OK:ed") # pyright: ignore[reportUnknownParameterType]
        return True

    def user_action(self, key: str):
        """Callback for when the user clicks an action button. The key of the action is passed as an argument.
        Typically this would be overridden by subclasses to perform the appropriate action for each key."""
        logger.warning(f"You should override this method, but your action {key} was pressed.")

class SimpleSettings(gui.GenericDialog, SimpleSettingsParent):
    """A simple settings dialog with a title, a central container for settings and one
    or two buttons at the bottom."""
    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent|None, dialog_key: str, title: str, button_mode: ButtonMode, *args, **kwargs) -> None: # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
        """Create a dialog

        Args:
            client (ShelfClient): The backend client, which can be used for performing actions in the dialog.
            parent (SimpleSettingsParent): The parent of this dialog, which will be notified when the dialog is closed.
            dialog_key (str): A key to identify this dialog, which will be passed to the parent when the dialog is closed
            title (str): Title of dialog
            button_mode (ButtonMode): Button mode defines the number and type of buttons at the bottom of the dialog
            kwargs: See Container.__init__()
        """
        self._client = client
        self._title: str = title
        self._button_mode: ButtonMode = button_mode
        self._dialog_key: str = dialog_key
        logger.info(f"SimpleSettings dialog created parent {parent}, dialog_key {dialog_key}, title {title}, button_mode {button_mode}".format(parent=parent, dialog_key=dialog_key, title=title, button_mode=button_mode))
        gui.GenericDialog.__init__(self, title=title, *args, **kwargs) # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        SimpleSettingsParent.__init__(self, parent)
        #super().__init__(*args, **kwargs) # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        self.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"}) # pyright: ignore[reportUnknownMemberType]

        label = Label(self._title)
        label.add_class("DialogTitle") # pyright: ignore[reportUnknownMemberType]
        label.style.update({"font-size": "18px", "font-weight": "bold", "margin": "10px 0px"}) # pyright: ignore[reportUnknownMemberType]

        self.append(label, "title") # pyright: ignore[reportUnknownMemberType]

        self._inputs: dict[str, gui.Widget] = {}
        self._actions: dict[str, Any] = {}

        self._central_container = Container()
        self._central_container.style.update({"display": "block", "overflow": "auto", "margin": "5px"}) # pyright: ignore[reportUnknownMemberType]
        self._central_container.set_layout_orientation(Container.LAYOUT_VERTICAL) # pyright: ignore[reportUnknownMemberType]

        self._spinner_label: Label = Label("")
        self._spinner_label.css_margin = "10px"  # Make the label align with the spinner

        self._spinner = remiwidgets.Spinner(size=16)

        self._left_button: Button | None = None
        self._right_button: Button | None = None

        if button_mode not in [ButtonMode.CLOSE, ButtonMode.CUSTOM]:
            if button_mode == ButtonMode.CUSTOM_CLOSE:
                self._left_button = Button(kwargs["custom_button_label"]) # pyright: ignore[reportUnknownArgumentType]
            else:
                self._left_button = Button(button_labels[button_mode][0])
            self._left_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
            self._left_button.css_margin = "3px"

        if button_mode in [ButtonMode.CLOSE_CUSTOM, ButtonMode.CUSTOM]:
            self._right_button = Button(kwargs["custom_button_label"]) # pyright: ignore[reportUnknownArgumentType]
        else:
            self._right_button = Button(button_labels[button_mode][1])
        self._right_button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
        self._right_button.css_margin = "3px"

        # A flex row: spinner, spinner label (takes the remaining space and wraps if needed),
        # then the left and right buttons. Floats made the buttons wrap when the label was long.
        bottom_container = HBox()
        self._bottom_container = bottom_container
        bottom_container.style.update({"min-height": "35px", "height": "auto", "overflow": "visible", "justify-content": "flex-start", "align-items": "center"}) # pyright: ignore[reportUnknownMemberType]
        self._spinner_label.style.update({"flex": "1 1 auto", "min-width": "0px"}) # pyright: ignore[reportUnknownMemberType]

        bottom_container.append(self._spinner, "spinner") # pyright: ignore[reportUnknownMemberType]
        bottom_container.append(self._spinner_label, "spinner_label") # pyright: ignore[reportUnknownMemberType]
        if self._left_button is not None:
            self._left_button.style["flex"] = "0 0 auto"
            bottom_container.append(self._left_button, "left_button") # pyright: ignore[reportUnknownMemberType]
        self._right_button.style["flex"] = "0 0 auto"
        bottom_container.append(self._right_button, "right_button") # pyright: ignore[reportUnknownMemberType]

        self.append(self._central_container, "central_container") # pyright: ignore[reportUnknownMemberType]
        self.append(bottom_container, "buttons_container") # pyright: ignore[reportUnknownMemberType]

        if button_mode == ButtonMode.CLOSE:
            self._right_button.onclick.connect(self.close_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        elif button_mode == ButtonMode.CANCEL_OK:
            assert self._left_button is not None
            self._left_button.onclick.connect(self.cancel_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self._right_button.onclick.connect(self.ok_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        elif button_mode == ButtonMode.CUSTOM_CLOSE:
            assert self._left_button is not None
            self._left_button.onclick.connect(self.custom_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self._right_button.onclick.connect(self.close_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        elif button_mode == ButtonMode.CLOSE_CUSTOM:
            assert self._right_button is not None
            self._left_button.onclick.connect(self.close_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
            self._right_button.onclick.connect(self.custom_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberAccess, reportUnknownMemberType]
        elif button_mode == ButtonMode.CUSTOM:
            assert self._right_button is not None
            self._right_button.onclick.connect(self.custom_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberAccess, reportUnknownMemberType]
        else:
            logger.error(f"Unsupported button mode {button_mode}")

        self._base_app_instance: App | None = None
        self._old_root_widget: gui.Widget | None = None


    def get_input_value(self, key: str) -> Any:
        """Get the value of an input field by its key

        Args:
            key (str): The key of the input field

        Returns:
            Any | None: The value of the input field, or None if the key is not found or the widget type is not supported
        """
        widget = self._inputs.get(key)
        if widget is None:
            logger.error(f"No input found for key {key}")
            return None
        if isinstance(widget, TextInput) or isinstance(widget, Label):
            return widget.get_text() # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        elif isinstance(widget, DropDown):
            return widget.get_value() # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        elif isinstance(widget, CheckBox):
            return widget.get_value() # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        else:
            logger.error(f"Unsupported widget type for key {key}: {type(widget)}")
            return None

    def set_input_value(self, key: str, value: Any) -> bool:
        """Set the value of an input field by its key

        Args:
            key (str): The key of the input field
            value (Any): The value to set

        Returns:
            bool: True if the value was set successfully, False otherwise
        """
        widget = self._inputs.get(key)
        if widget is None:
            logger.error(f"No input found for key {key}")
            return False
        if isinstance(widget, TextInput) or isinstance(widget, Label):
            widget.set_text(str(value)) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            return True
        elif isinstance(widget, DropDown):
            widget.select_by_value(str(value)) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            return True
        if isinstance(widget, gui.Progress):
            widget.set_value(int(value)) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            return True
        else:
            logger.error(f"Unsupported widget type for key {key}: {type(widget)}")
            return False

    def add_input(self, key: str, widget: gui.Widget) -> None:
        """Add input widget with a key.

        Args:
            key (str): Key of setting, must be unique in this dialog
            widget (gui.Widget): The widget to add as input field
        """
        assert key not in self._inputs, f"Input with key {key} already exists"
        self._inputs[key] = widget

    def add_string_setting(self, title: str, key: str, value: str|None, editable: bool = True) -> None:
        """Add a string setting

        Args:
            title (str): Title of setting
            key (str): Key of setting, must be unique in this dialog
            value (str): Value of setting
            editable (bool, optional): If the setting is to be an editable text field or a caption. Defaults to True.
        """
        if value is None:
            value = ""
        logger.info(f"Adding string setting with title {title}, key {key}, value {value} and editable {editable}")
        field: TextInput = TextInput(single_line=True, width=200, height=20)
        field.set_text(value) # pyright: ignore[reportUnknownMemberType]
        field.set_enabled(editable) # pyright: ignore[reportUnknownMemberType]
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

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

        self._inputs[key] = dropdown
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def add_action_setting(self, title: str, key: str, value: str, enabled: bool = True) -> None:
        """Add a caption with a button for starting an action

        Args:
            title (str): Title of action
            key (str): Key of setting, must be unique in this dialog
            value (str): Value of setting
            enabled (bool, optional): If the action button is enabled. Defaults to True.
        """
        logger.info(f"Adding action setting with title {title}, key {key}, value {value}")
        field: Label = Label(value)
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]

        inner_container = HBox()
        inner_container.style["min-width"] = "40%"
        inner_container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        inner_container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]

        button = Button("⚙️")
        button.set_size(30, 30) # pyright: ignore[reportUnknownMemberType]
        button.css_margin = "3px"
        if not enabled:
            button.set_enabled(False) # pyright: ignore[reportUnknownMemberType]
        # Change style so only the gear icon is visible and there is no button background or border
        button.style.update({"background": "none", "border": "none", "padding": "0px", "margin": "0px", "cursor": "pointer"}) # pyright: ignore[reportUnknownMemberType]
        button.onclick.connect(self.action_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess, reportUnknownMemberType]
        inner_container.append(button, key="btn" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(inner_container, key="inner" + key) # pyright: ignore[reportUnknownMemberType]
        self._actions[key] = button
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def add_progress_bar(self, title: str, key: str, value: int, max_value: int = 100) -> None:
        """Add a caption with a progress bar

        Args:
            title (str): Title of progress bar
            key (str): Key of setting, must be unique in this dialog
            value (int): Value of progress bar (0-{max_value})
            max_value (int): Maximum value of progress bar, defaults to 100
        """
        logger.info(f"Adding progress bar with title {title}, key {key}, value {value}")
        field: gui.Progress = gui.Progress(value=0, max=max_value, width=200, height=20) # pyright: ignore[reportUnknownMemberType]
        field.set_value(value) # pyright: ignore[reportUnknownMemberType]
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def add_table(self, title: str, key: str, headers: list[str], rows: list[list[str]]) -> None:
        """Add a caption with a table

        Args:
            title (str): Title of table
            key (str): Key of setting, must be unique in this dialog
            headers (list[str]): List of headers for the table
            rows (list[list[str]]): List of rows for the table, each row is a list of strings
        """
        logger.info(f"Adding table with title {title}, key {key}, headers {headers}, rows {rows}")
        field: gui.Table = gui.Table.new_from_list(rows, width=200, height=20) # pyright: ignore[reportUnknownMemberType]
        #field.set_headers(headers) # pyright: ignore[reportUnknownMemberType]
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def set_input_enabled(self, key: str, enabled: bool):
        """Enable or disable an input field by its key. Browsers do not grey out a disabled
        progress bar, so it is dimmed as well.

        Args:
            key (str): The key of the input field
            enabled (bool): True to enable, False to disable
        """
        widget = self._inputs.get(key)
        if widget is None:
            logger.error(f"No input found for key {key}")
            return
        widget.set_enabled(enabled) # pyright: ignore[reportUnknownMemberType]
        if isinstance(widget, gui.Progress):
            widget.style["opacity"] = "1" if enabled else "0.5"

    def disable_action(self, key: str):
        """Disable an action button by its key

        Args:
            key (str): The key of the action to disable
        """
        button = self._actions.get(key)
        if button is None:
            logger.error(f"No action found for key {key}")
            return
        button.set_enabled(False) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]

    def enable_action(self, key: str):
        """Enable an action button by its key

        Args:
            key (str): The key of the action to enable
        """
        button = self._actions.get(key)
        if button is None:
            logger.error(f"No action found for key {key}")
            return
        button.set_enabled(True) # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]

    def add_label_setting(self, title: str, key: str, value: str) -> None:
        """Add a caption with a label

        Args:
            title (str): Title of action
            key (str): Key of setting, must be unique in this dialog
            value (str): Value of setting
        """
        logger.info(f"Adding label setting with title {title}, key {key}, value {value}")
        field: Label = Label(value)
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]

        inner_container = HBox()
        inner_container.style["min-width"] = "40%"
        inner_container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        inner_container.append(self._inputs[key], key=key) # pyright: ignore[reportUnknownMemberType]

        container.append(inner_container, key="inner" + key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]


    def add_checkbox_setting(self, title: str, key: str, checked: bool) -> None:
        """Add a caption with a checkbox

        Args:
            title (str): Title of action
            key (str): Key of setting, must be unique in this dialog
            checked (bool): If the checkbox is checked
        """
        logger.info(f"Adding checkbox setting with title {title}, key {key}, checked {checked}")
        field: CheckBox = CheckBox()
        field.set_value(checked) # pyright: ignore[reportUnknownMemberType]
        self.add_input(key, field)
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        #checkbox_label = Label("Yes" if checked else "No")
        #checkbox_label.css_margin = "0px 5px"
        checkbox_container = HBox()
        checkbox_container.append(field, key=key) # pyright: ignore[reportUnknownMemberType]
        #checkbox_container.append(checkbox_label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]

        inner_container = HBox()
        inner_container.style["min-width"] = "40%"
        inner_container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        inner_container.append(checkbox_container, key="checkbox" + key) # pyright: ignore[reportUnknownMemberType]

        container.append(inner_container, key="inner" + key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def add_bottom_left_button(self, title: str, key: str) -> Button:
        """Add an action button to the left edge of the bottom button row.
        Clicking it calls user_action(key) of the parent (or of the dialog if there is no parent).

        Args:
            title (str): Button label
            key (str): Key of action, must be unique in this dialog
        """
        button = Button(title)
        button.set_size(100, 30) # pyright: ignore[reportUnknownMemberType]
        button.css_margin = "3px"
        # The row is a flex box where HBox gives all children order -1, a lower order places the button first
        button.style.update({"flex": "0 0 auto", "order": "-2", "position": "static", "margin-right": "10px"}) # pyright: ignore[reportUnknownMemberType]
        button.onclick.connect(self.action_button_pressed) # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        self._actions[key] = button
        self._bottom_container.append(button, "btn" + key) # pyright: ignore[reportUnknownMemberType]
        return button

    def add_text(self, text: str) -> None:
        """Add a line of plain text to the central container

        Args:
            text (str): The text
        """
        label = Label(text)
        label.style.update({"margin": "10px 5px"}) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(label) # pyright: ignore[reportUnknownMemberType]

    def add_header(self, title: str) -> None:
        """Add a header to the central container

        Args:
            title (str): Title of header
        """
        label = Label(title)
        # Increase size of label and make it bold faced
        label.style.update({"font-size": "14px", "font-weight": "bold", "margin": "10px 0px"}) # pyright: ignore[reportUnknownMemberType]
        label.add_class("DialogSectionHeader") # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(label) # pyright: ignore[reportUnknownMemberType]

    def add_dotted_line(self):
        """Add a dotted line separator to the central container"""
        line = Label()
        line.style.update({"border-bottom": "1px dotted #ccc", "margin": "10px 0px"}) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(line) # pyright: ignore[reportUnknownMemberType]

    def add_spinner(self, caption: str, hidden: bool = True):
        """Add a spinner at the bottom of the dialog

        Args:
            caption (str): Caption visible to the right of the spinner
            hidden (bool, optional): If the spinner should be visible at creation. Defaults to True.
        """
        logger.error("Not implemented yet")

    def start_spinner(self, caption: str):
        """Set spinner caption and start it.

        Args:
            caption (str): Caption visible to the right of the spinner
        """
        self._spinner_label.set_text(caption) # pyright: ignore[reportUnknownMemberType]
        self._spinner.start()

    def stop_spinner(self, message: str | None = None):
        """Stop spinner and clear caption."""
        self._spinner_label.set_text(message if message is not None else "") # pyright: ignore[reportUnknownMemberType]
        self._spinner.stop()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def cancel_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by a click on the cancel button."""
        del emitter
        if self.settings_parent is not None:
            self.settings_parent.settings_closed(self, self._dialog_key, was_cancelled=True) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def close_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by a click on the close button."""
        del emitter
        if self.settings_parent is not None:
            self.settings_parent.settings_closed(self, self._dialog_key, was_cancelled=False) # pyright: ignore[reportUnknownMemberType]
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def ok_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of the OK button."""
        del emitter
        if self.settings_parent is not None:
            if not self.settings_parent.settings_ok(self, self._dialog_key): # pyright: ignore[reportUnknownMemberType]
                return
        self.hide()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def custom_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of the custom button.
        Typically this would be overridden by subclasses to perform the appropriate action for the custom button."""
        logger.info(emitter) # pyright: ignore[reportUnknownParameterType]
        del emitter
        self.start_spinner("Performing custom action...")
        # TODO: Call callback (duh!) and stop spinner when callback is done. For now we just stop it after 2 seconds to demonstrate the functionality.
        import threading, time
        def custom_action_thread():
            time.sleep(2)
            self.stop_spinner()
        t = threading.Thread(target=custom_action_thread)
        t.daemon = True
        t.start()

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def action_button_pressed(self, emitter: remi.gui.Button):
        """Event generated by the click of an action button."""
        found: bool = False
        key: str = ""
        button: remi.gui.Button
        for key, button in self._actions.items(): # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            if button == emitter:
                found = True
                if self.settings_parent is not None:
                    logger.info(f"⚪⚪⚪⚪⚪⚪⚪ Has parent {self.settings_parent}")
                    self.settings_parent.user_action(str(key))
                else:
                    logger.info("⚪⚪⚪⚪⚪⚪⚪ Does not have parent")
                    self.user_action(str(key))
                break
        if not found:
            logger.error(f"No matching action found for emitter {emitter}")

    def show(self, base_app_instance: App):
        self._base_app_instance = base_app_instance
        self._old_root_widget = self._base_app_instance.root # pyright: ignore[reportUnknownMemberType]
        self._base_app_instance.set_root_widget(self) # pyright: ignore[reportUnknownMemberType]

    def hide(self):
        self._base_app_instance.set_root_widget(self._old_root_widget) # pyright: ignore[reportUnknownMemberType, reportOptionalMemberAccess]

    def user_action(self, key: str):
        """Callback for when the user clicks an action button. The key of the action is passed as an argument.
        This is a fallback if the parent is not set or does not implement user_action. Typically this would be overridden by subclasses to perform the appropriate action for each key."""
        logger.warning(f"You should override this method, but your action {key} was pressed.")

    def disable_buttons(self):
        """Disable all buttons in the dialog."""
        if self._left_button is not None:
            self._left_button.set_enabled(False) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]
        if self._right_button is not None:
            self._right_button.set_enabled(False) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]

    def enable_buttons(self):
        """Enable all buttons in the dialog."""
        if self._left_button is not None:
            self._left_button.set_enabled(True) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]
        if self._right_button is not None:
            self._right_button.set_enabled(True) # pyright: ignore[reportOptionalMemberAccess, reportUnknownMemberType]
