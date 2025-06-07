
# -*- coding: utf-8 -*-

"""The filament shelf frontend."""

import coloredlogs
from enum import Enum
from flask import Flask, request, abort, jsonify
from flask_classful import FlaskView, route
import logging
from remi.gui import *
from remi import start, App
import requests
import threading
import time
from typing import Any

import filaments

FILAMENT_BACKEND_PORT = 8001

logger = logging.getLogger(__name__)

class TagState(Enum):
    """Describes the state of a tag. If > 1 the tag is present"""
    NOT_PRESENT = 1
    INVALID = 2
    SYNCING = 3
    SYNCED = 4

class Tag:
    _state: TagState
    _data: str|None
    _uuid: str|None
    _filament_type: str|None
    _color_name: str|None
    _color_code: str|None
    def __init__(self, state: TagState = TagState.NOT_PRESENT, data: str|None = None, uuid: str|None = None):
        self._state = state
        self._data = data
        self._uuid = uuid
        self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None:
            self._filament_type = None
            self._color_name = None
            self._color_code = None
        else:
            parts = self._data.split("/")
            version = parts[1]  # TODO: Check version
            maker = parts[4]
            type = parts[5]
            self._color_name = parts[6]
            self._color_code = parts[7]
            if type in filaments.FILAMENT_NAMES:
                self._filament_type = filaments.FILAMENT_NAMES[type]
            else:
                self._filament_type = f"{maker} {type}"

    @property
    def state(self) -> TagState:
        return self._state

    @state.setter
    def state(self, state: TagState):
        self._state = state

    @property
    def data(self) -> str|None:
        return self._data

    @data.setter
    def data(self, data: str|None):
        self._data = data

    @property
    def uuid(self) -> str|None:
        return self._uuid

    @uuid.setter
    def uuid(self, uuid: str|None):
        self._uuid = uuid

    @property
    def maker(self) -> str|None:
        return self._filament_type

    @property
    def color(self) -> str|None:
        return self._color_name

    @property
    def color_code(self) -> str|None:
        return self._color_code

    def copy(self, tag: Tag):
        self._state = tag._state
        self._data = tag._data
        self._uuid = tag._uuid
        self._parse_tag_data()

    def __repr__(self) -> state:
        return f"state:{self._state} data:{self._data} uuid:{self._uuid}"

class Slot:
    _slot_number: int
    _tag: Tag
    def __init__(self, slot_number: int):
        self._slot_number = slot_number
        self._tag = Tag()

    def __repr__(self) -> str:
        return f"Slot {self._slot_number}: {self._tag}"

    def update(self, tag: Tag):
        self._tag.copy(tag)
        logger.info(f"Slot {self._slot_number} updated, {tag}")

    def tag_present(self) -> bool:
        return self._tag.state != TagState.NOT_PRESENT

    def tag_valid(self) -> bool:
        return self._tag.state.value > TagState.INVALID.value

    def is_synced(self) -> bool:
        return self._tag.state == TagState.SYNCED

    def get_color_code(self) -> str:
        return self._tag.color_code

    def get_color_name(self) -> str:
        return self._tag._color_name

    def get_filament_type(self) -> str:
        return self._tag._filament_type

    def get_tag_data(self) -> str|None:
        return self._tag.data

class FilamentBackend(FlaskView):
    """The filament backend is a single instance running all the time.
    This is different to the FilamentShelfApp that only starts running when a web
    client connects. That of course means that the app cannot serve as a mediator
    between the filament shelf and the printer as that would only work if you had
    the app open in a web browser ;)
    """
    def __init__(self, port: int = FILAMENT_BACKEND_PORT):
        self._port = port
        self._app = Flask("FilamentBackend")
        self._slots: list[Slot] = [Slot(1), Slot(2), Slot(3), Slot(4)]
        self._shelf_update_time: float = 0
        # TODO: Query shelf for filaments

    def read_shelf(self):
        """Read current state from shelf. Called when the backend starts up"""
        # TODO: Add retries
        r = requests.get("http://bambootags.local:8000/status")
        logger.info(f"Shelf state: {r.text}")
        if r.status_code == 200:
            j = r.json()
            if "tags" in j:
                if len(self._slots) == len(j["tags"]):
                    for i in range(len(self._slots)):
                        s = j["tags"][i]
                        if s["index"] != i:
                            # TODO: Inform user
                            logger.error(f"Slot index mismatch ({s['index']} / {i})")
                        else:
                            state: TagState = TagState.NOT_PRESENT
                            # TODO: Fix the JSON from the shelf
                            present: bool = s["present"] == "true"
                            valid: bool = s["valid"] == "true"
                            if present:
                                state = TagState.SYNCING if valid else TagState.INVALID
                            tag = Tag(state, s["data"])
                            self._slots[i].update(tag)
                else:
                    # TODO: Inform user
                    logger.error(f"AMS geometry mismatch ({len(j['tags'])} / {len(self.slots)})")
        else:
            # TODO: Inform user
            logger.error(f"Failed talking to the filament shelf: {r.status_code}")
        self.shelf_updated()

    def flask_thread(self):
        self.read_shelf()
        self._app.run(debug=False)
        logger.error("Flask app exited!")

    def start(self):
        thread = threading.Thread(target=self.flask_thread)
        thread.start()

    def shelf_updated(self):
        self._shelf_update_time = time.time()

    def get_last_update(self) -> float:
        return self._shelf_update_time

    def get_slot(self, slot_index: int) -> Slot:
        # TODO: Range check
        return self._slots[slot_index]

    @route("/set/<data>")
    def rest_set(self, data: str):
        global rest_data
        rest_data = data
        self.shelf_updated()
        return jsonify({'message': data})

class Circle(Widget):
    """A CSS based filled circle."""

    def __init__(self, radius: int = 15, color: str = "#000", thickness: int = 3, *args, **kwargs):
        """Initialize the spinner

        Args:
            radius (int, optional): Radius of circle. Defaults to 15.
            color (str, optional): Color of circle. Defaults to "#000".
            kwargs: See Widget.__init__()
        """
        self.radius = radius
        self.color = color
        style = {
            #"width": f"{2*size}px",
            #"height": f"{2*size}px",
            # Feeble attempt to center the spinner vertically when it appears next to a button
            #"margin": "10px 10px -5px 10px",
            #"border": f"{thickness}px solid {color}",
            #"border-bottom-color": "transparent",
            #"border-radius": "50%",
            #"display": "inline-block",
            #"box-sizing": "border-box",
            #"animation": "rotation 1s linear infinite",
            #"visibility": "hidden", # Spinner is hidden when created
        }

        super(Circle, self).__init__(style = style, *args, **kwargs)
        self.attributes["class"] = "div"

    def set_color(self, color: str):
        self.color = color
        #self.style["color"] = color

    def innerHTML(self, local_changed_widgets):
        del local_changed_widgets
        return f"<svg height=\"{2*self.radius}\" width=\"{2*self.radius}\" xmlns=\"http://www.w3.org/2000/svg\">\n<circle r=\"{self.radius}\" cx=\"{self.radius}\" cy=\"{self.radius}\" fill=\"{self.color}\"/>\n</svg>"

class IconButton(Widget):
    """A button that consists of a FontAwesome icon, currently hard coded to the pen icon.
    Currently depends on the css in main() below.
    Has to be used in conjunction with its event onclick.
    Use Widget.onclick.connect in order to register the listener.
    """
    def __init__(self, *args, **kwargs):
        """
        Args:
            kwargs: See Widget.__init__()
        """
        style = {**kwargs.pop("style", {}), "box-shadow": "none", "border-style": "none",
            "background-color": "white",
            "color": "black",
            #"width": "16",
            #"height": "16"
        }
        kwargs["style"] = style
        super(IconButton, self).__init__(*args, **kwargs)
        self.type = "button"
        self.visible = True

    def innerHTML(self, local_changed_widgets):
        del local_changed_widgets
        return "<i class=\"fa fa-edit\"></i>" if self.visible else ""

    def hide(self):
        self.visible = False
        # This causes a redraw of the button
        self.style.update({"visibility": "hidden"})

    def show(self):
        self.visible = True
        # This causes a redraw of the button
        self.style.update({"visibility": "visible"})

class SlotUI():
    def __init__(self, slot_number: int):
        self.slot_number = slot_number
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
        self.slot_label.text = f"Slot {slot_number}"
        self.slot_label.variable_name = "slot_label"
        self.slot_box.append(self.slot_label, "slot_label")
        self.slot_color_circle = Circle(color="#f00")
        self.slot_color_circle.css_top = "20px"

        self.slot_box.append(self.slot_color_circle, "slot_color_circle")

        self.slot_color_name = Label()
        self.slot_color_name.attr_class = "Label"
        self.slot_color_name.attr_editor_newclass = False
        self.slot_color_name.css_height = "30px"
        self.slot_color_name.css_order = "-1"
        self.slot_color_name.css_position = "static"
        self.slot_color_name.css_text_align = "center"
        self.slot_color_name.css_top = "20px"
        self.slot_color_name.css_width = "100px"
        self.slot_color_name.text = "Lusty Red"
        self.slot_color_name.variable_name = "slot_color_name"
        self.slot_box.append(self.slot_color_name, "slot_color_name")
        self.slot_maker_label = Label()
        self.slot_maker_label.attr_class = "Label"
        self.slot_maker_label.attr_editor_newclass = False
        self.slot_maker_label.css_height = "30px"
        self.slot_maker_label.css_order = "-1"
        self.slot_maker_label.css_position = "static"
        self.slot_maker_label.css_text_align = "center"
        self.slot_maker_label.css_top = "20px"
        self.slot_maker_label.css_width = "100px"
        self.slot_maker_label.text = "PolyTerra PLA"
        self.slot_maker_label.variable_name = "slot_maker_label"
        self.slot_box.append(self.slot_maker_label,"slot_maker_label")

        self.bottom_box = HBox()
        self.bottom_box.css_height = "20px"
        self.spinner = Spinner(size=16)
        if "margin" in self.spinner.visible_style:
            del self.spinner.visible_style["margin"]
        self.edit_icon_button = IconButton()
        self.edit_icon_button.hide()
        self.bottom_box.append(self.edit_icon_button, "edit_icon_button")
        self.bottom_box.append(self.spinner, "slot_spinner")
        self.slot_box.append(self.bottom_box, "bottom_box")

        self.set_state("init")

    def set_state(self, state: str):
        match state:
            case "notag":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "hidden"})
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.enable_edit_button(False)
            case "init":
                self.spinner.set_size(32, 32)
                self.spinner.start()
                self.slot_color_circle.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "hidden"})
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.enable_edit_button(False)
            case "syncing":
                self.spinner.set_size(32, 32)
                self.spinner.start()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)
            case "error":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.set_filament_type("Error syncing")
                self.enable_edit_button(True)
            case "synced":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)
            case "newtag":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.set_filament_type("New tag")
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.enable_edit_button(True)

    def enable_edit_button(self, enable: bool):
        if enable:
            self.edit_icon_button.show()
        else:
            self.edit_icon_button.hide()

    def set_color_code(self, color: str):
        logger.info(f"Color code: {color}")
        self.slot_color_circle.set_color(f"#{color}")

    def set_color_name(self, color_name: str):
        self.slot_color_name.text = color_name

    def set_filament_type(self, filament_type: str):
        self.slot_maker_label.text = filament_type

    def get_ui(self) -> Any:
        return self.slot_box

class FilamentShelfApp(App):
    def __init__(self, *args, **kwargs):
        self.last_shelf_update: float = 0
        if not "editing_mode" in kwargs.keys():
            super(FilamentShelfApp, self).__init__(*args, static_file_path={"my_res":"./res/"})

    def idle(self):
        global backend
        temp = backend.get_last_update()
        if self.last_shelf_update < temp:
            logger.info("Shelf updated")
            for i in range(4):
                slot: Slot = backend.get_slot(i)
                logger.info(f"{slot}")
                ui_slot: SlotUI = self._slots[i]
                if slot.tag_present():
                    logger.info("Tag present")
                    if not slot.tag_valid():
                        ui_slot.set_state("newtag")
                    else:
                        ui_slot.set_state("syncing")
                        ui_slot.set_color_code(slot.get_color_code())
                        ui_slot.set_color_name(slot.get_color_name())
                        ui_slot.set_filament_type(slot.get_filament_type())
                else:
                    ui_slot.set_state("notag")


            #self.title.text = rest_data
            self.last_shelf_update = temp
        #idle function called every update cycle
        pass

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

    @staticmethod
    def construct_ui(self):
        main_box = Container()
        #main_box.css_align_items = "center"
        main_box.attr_class = "Container"
        main_box.attr_editor_newclass = False
        main_box.css_height = "405.0px"
        main_box.css_left = "45.0px"
        main_box.css_position = "absolute"
        main_box.css_top = "15.0px"
        main_box.css_width = "630.0px"
        main_box.variable_name = "main_box"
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
        self.title = Label()
        self.title.attr_class = "Label"
        self.title.attr_editor_newclass = False
        self.title.css_font_size = "24px"
        self.title.css_height = "30px"
        self.title.css_order = "-1"
        self.title.css_position = "static"
        self.title.css_top = "20px"
        self.title.css_width = "200px"
        self.title.text = "Filament Shelf"
        self.title.variable_name = "title"
        top_label_box.append(self.title, "title")
        top_box.append(top_label_box, "top_label_box")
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
        top_button_box.append(filament_button, "filament_button")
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
        top_button_box.append(settings_button, "settings_button")
        top_box.append(top_button_box, "top_button_box")
        main_box.append(top_box, "top_box")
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

        self._slots: list[SlotUI] = [SlotUI(1), SlotUI(2), SlotUI(3), SlotUI(4)]
        #slot1_box.style.update({"visibility": "hidden"})
        filament_box.append(self._slots[0].get_ui(), "slot1_box")
        filament_box.append(self._slots[1].get_ui(), "slot2_box")
        filament_box.append(self._slots[2].get_ui(), "slot3_box")
        filament_box.append(self._slots[3].get_ui(), "slot4_box")

        #self.slot1.set_color("#0f0")
        #self.slot1.set_color_name("Foo")
        #self.slot1.set_filament_type("Bar")
        #self.slot1.set_state("syncing")
        #self.slot2.enable_edit_button(True)
        #self.slot4.enable_edit_button(True)

        #self.slot1.set_state("newtag")
        #self.slot2.set_state("syncing")
        #self.slot3.set_state("error")
        #self.slot4.set_state("synced")


        main_box.append(filament_box, "filament_box")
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
        main_box.append(bottom_box, "bottom_box")

        self.main_box = main_box
        return self.main_box


#Configuration
configuration = {"config_project_name": "FilamentShelf", "config_address": "0.0.0.0", "config_port": 8000, "config_multiple_instance": False, "config_enable_file_cache": True, "config_start_browser": False, "config_resourcepath": "./res/"}

if __name__ == "__main__":
    coloredlogs.install(level='DEBUG', logger=logger, fmt="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s")
    global backend
    backend = FilamentBackend()
    FilamentBackend.register(backend._app, route_base = "/")
    backend.start()
    # start(MyApp,address="127.0.0.1", port=8081, multiple_instance=False,enable_file_cache=True, update_interval=0.1, start_browser=True)
    start(FilamentShelfApp, address=configuration["config_address"], port=configuration["config_port"],
                        multiple_instance=configuration["config_multiple_instance"],
                        enable_file_cache=configuration["config_enable_file_cache"],
                        start_browser=configuration["config_start_browser"])
