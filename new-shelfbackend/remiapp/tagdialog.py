"""The dialog for editing tags"""


import logging

from remi.gui import *
from remi import gui

import remiapp.widgets as remiwidgets
from datatypes.tag import Tag as NFCTag  # Remi has a `Tag` class


logger = logging.getLogger(__name__)

class TagDialog(gui.GenericDialog):
    """A dialog for editing tags"""

    def __init__(self, slot_index: int, tag: NFCTag, *args, **kwargs):
        """
        Args:
            tag (Tag): The tag to edit.
            kwargs: See Container.__init__()
        """
        self.slot_index = slot_index
        self._tag: NFCTag = NFCTag("0")
        self._tag.copy(tag)
        logger.info(f"Edit {self._tag.is_valid} {'' if self._tag.is_valid else 'new '}filament {self._tag} in slot {slot_index+1}")
        super(GenericDialog, self).__init__(*args, **kwargs)
        self.set_layout_orientation(Container.LAYOUT_VERTICAL)
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"})

        t = Label(f"Edit {'' if self._tag.is_valid else 'new '}tag in slot {slot_index+1}")
        t.add_class("DialogTitle")
        self.append(t, "title")

        self.inputs = {}

        self.container = Container()
        self.container.style.update({"display": "block", "overflow": "auto", "margin": "5px"})
        self.container.set_layout_orientation(Container.LAYOUT_VERTICAL)

        filaments = NFCTag.read_filaments()
        filament_list: list[str] = []
        if self._tag.type_code not in filaments:
            # In case our filament list is out of sync
            filament_list.append(f"Unknown ({self._tag.type_code})")

        for f in filaments:
            filament_list.append(filaments[f])

        self.owner_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.filament_dropdown: DropDown = DropDown.new_from_list(filament_list, width=200, height=20)
        self.maker_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.color_name_field: TextInput = TextInput(single_line=True, width=200, height=20)

        self.owner_field.set_text(self._tag.owner)
        if self._tag.type_code in filaments:
            self.filament_dropdown.select_by_value(filaments[self._tag.type_code])
        self.maker_field.set_text(self._tag.maker)
        self.color_name_field.set_text(self._tag.color_name)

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
        self.add_field_with_label("maker_field", "Maker (optional)", self.maker_field)
        self.add_field_with_label("color_name_field", "Color", self.color_name_field)
        self.add_field_with_label("color_picker", "", self.color_picker)

        self.status_label = Label("")
        self.status_label.css_margin = "10px"  # Make the label align with the spinner
        self.spinner = remiwidgets.Spinner(size=16)
        self.cancel_button: Button = Button("Cancel")
        self.cancel_button.set_size(100, 30)
        self.cancel_button.css_margin = "3px"
        self.confirm_button: Button = Button("Ok")
        self.confirm_button.set_size(100, 30)
        self.confirm_button.css_margin = "3px"
        hlay = Container(height=35)
        hlay.css_display = "block"
        hlay.style["overflow"] = "visible"
        hlay.set_layout_orientation(Container.LAYOUT_HORIZONTAL)

        hlay.append(self.spinner, "spinner")
        hlay.append(self.status_label, "status_label")
        hlay.append(self.confirm_button, "confirm_button")
        hlay.append(self.cancel_button, "cancel_button")
        self.confirm_button.style["float"] = "right"
        self.cancel_button.style["float"] = "right"

        self.append(self.container, "central_container")
        self.append(hlay, "buttons_container")

        self.confirm_button.onclick.connect(self.confirm_dialog)
        self.cancel_button.onclick.connect(self.cancel_dialog)

        self._base_app_instance = None
        self._old_root_widget = None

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

    def tag_writer_thread(self):
        """A thread that checks the user input from the dialog.
        This could include eg. an asynchronous call but for now we simply sleep
        """
        self.confirm_button.set_enabled(False)

        color_code = str(self.color_picker.get_value()).lower()
        color_code = color_code.replace("#", "")
        color_code += "ff"  # Add transparency, something the color picker currently cannot handle

        self.status_label.set_text("Writing Tag...")
        self.spinner.start()

        bumped_serial: bool = False
        if self._tag.owner_serial == "":
            bumped_serial = True
            self._tag.owner_serial = f"{config['current_serial']:04x}"
        self._tag.color_name = str(self.color_name_field.text)
        self._tag.color_code = color_code
        self._tag.maker = str(self.maker_field.text)
        self._tag.owner = str(self.owner_field.text)
        filament_name: str = self.filament_dropdown.get_value()
        logger.info(f"'{filament_name}'")
        filaments = read_filaments()
        for f in filaments:
            if filament_name == filaments[f]:
                self._tag.type_code = f
                break

        logger.info(f"Writing tag {self._tag} in slot {self.slot_index}")

        success: bool = False
        status_code: int = 0
        for _ in range(4):
            try:
                r = requests.get(f"http://bambootags.local:8000/writetag?slot={self.slot_index+1}&tag={self._tag.data}")
                logger.info(f"Request returned {r.status_code}")
                status_code = r.status_code
                if r.status_code == 200:
                    success = True
                    break
                else:
                    logger.error(f"Error writing tag: {r.status_code}")
                    # TODO: Inform user, update UI
            except requests.exceptions.ConnectionError:
                logger.warning("Failed to write tag")
            time.sleep(5)

        if success:
            if bumped_serial:
                config["current_serial"] = int(config["current_serial"]) + 1
                # TODO: Persist serial config on disc
            filament_shelf.slot(self.slot_index).update_tag(self._tag)
            filament_shelf.refresh()
            self.hide()
        else:
            self.status_label.set_text(f"Failed to write tag {status_code}")

        logger.info("Tag writer thread exit")

    @decorate_set_on_listener("(self,emitter)")
    @decorate_event
    def cancel_dialog(self, emitter):
        """Event generated by the Cancel button click."""
        del emitter
        self.hide()
        return ()

    def show(self, base_app_instance):
        self._base_app_instance = base_app_instance
        self._old_root_widget = self._base_app_instance.root
        self._base_app_instance.set_root_widget(self)

    def hide(self):
        self._base_app_instance.set_root_widget(self._old_root_widget)
