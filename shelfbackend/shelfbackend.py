
# -*- coding: utf-8 -*-

"""The filament shelf frontend."""

from enum import Enum
from flask import Flask, request, abort, jsonify
from flask_classful import FlaskView, route
import logging
from remi.gui import *
from remi import start, App, gui
import requests
import socket
import sys
#import multiprocessing
import queue
import threading
import time
import json
from typing import Any
from config import config
import remiwidgets
from filamentchange import FilamentChanger
import datetime

SLOT_COUNT = 4
FILAMENT_BACKEND_PORT = 8001

logger = logging.getLogger(__name__)

def read_filaments() -> dict[str, str]:
    """Read filament list"""
    with open("filaments.json") as f:
        filaments = json.load(f)
    return filaments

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
    _filament_desc: str
    _color_name: str
    _color_code: str
    _type_code: str
    _maker: str
    _owner: str

    def __init__(self, state: TagState = TagState.NOT_PRESENT, data: str|None = None, uuid: str|None = None):
        self._state = state
        self._data = data
        self._uuid = uuid
        self._parse_tag_data()

    def _parse_tag_data(self):
        if self._data is None:
            self._version = "v1"
            self._owner = str(config["owner"])
            self._owner_serial = ""
            self._maker = ""
            self._type_code = "GFL99"
            self._color_name = ""
            self._color_code = ""
            self._print_temp = ""
            self._bed_temp = ""
            self._filament_desc = ""
        else:
            parts = self._data.split("/")
            if len(parts) == 13:
                logger.warning("Skipping header and footer of tag")
                self._data = "/".join(parts[1:-3])

            parts = self._data.split("/")
            self._version = parts[0]  # TODO: Check version
            self._owner = parts[1]
            self._owner_serial = parts[2]
            self._maker = parts[3]
            self._type_code = parts[4]
            self._color_name = parts[5]
            self._color_code = parts[6]
            self._print_temp = parts[7]
            self._bed_temp = parts[8]
            filaments = read_filaments()
            filament = filaments[self._type_code]
            # If the filament is labaled as "Generic Something" but the user has entered the maker
            # of the filament into the tag, display the maker name.
            if "Generic" in filament and len(self._maker) > 0:
                self._filament_desc = f"{self._maker} {filament.replace('Generic ', '')}"
            else:
                self._filament_desc = filament

    def _update(self):
        """Update filament data, See esp32-tags/main/tag.h for a description of the format
        Note that we do not deal with the CRC, that is internal to the tag reader"""
        # v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50
        tag_data: str = f"{self._version}/{self._owner}/{self._owner_serial}/{self._maker}/{self._type_code}/{self._color_name}/{self._color_code}/{self._print_temp}/{self._bed_temp}"
        self._data = tag_data
        self._state = TagState.SYNCING

    @property
    def is_valid(self) -> bool:
        return self._state.value > TagState.INVALID.value

    @property
    def is_present(self) -> bool:
        return self._state != TagState.NOT_PRESENT

    @property
    def is_synced(self) -> bool:
        return self._state == TagState.SYNCED

    @property
    def state(self) -> TagState:
        return self._state

    @state.setter
    def state(self, state: TagState):
        self._state = state
        if self._state in (TagState.NOT_PRESENT, TagState.INVALID):
            # If tag is set tp not present or invalid, make sure we don't leave any data danbling around
            self._data = None
            self._parse_tag_data()

    @property
    def data(self) -> str|None:
        return self._data

    @data.setter
    def data(self, data: str):
        self._data = data
        logger.info(f"Setting tag data {data}")
        self._parse_tag_data()

    @property
    def uuid(self) -> str|None:
        return self._uuid

    @uuid.setter
    def uuid(self, uuid: str|None):
        self._uuid = uuid

    @property
    def descr(self) -> str:
        return self._filament_desc

    @property
    def type_code(self) -> str:
        return self._type_code

    @type_code.setter
    def type_code(self, type_code: str):
        self._type_code = type_code
        self._update()

    @property
    def maker(self) -> str:
        return self._maker

    @maker.setter
    def maker(self, maker: str):
        self._maker = maker
        self._update()

    @property
    def owner(self) -> str:
        return self._owner

    @owner.setter
    def owner(self, owner: str):
        self._owner = owner
        self._update()

    @property
    def owner_serial(self) -> str:
        return self._owner_serial

    @owner_serial.setter
    def owner_serial(self, owner_serial: str):
        self._owner_serial = owner_serial
        self._update()

    @property
    def color_name(self) -> str:
        return self._color_name

    @color_name.setter
    def color_name(self, color_name: str):
        self._color_name = color_name
        self._update()

    @property
    def color_code(self) -> str:
        return self._color_code

    @color_code.setter
    def color_code(self, color_code: str):
        self._color_code = color_code
        self._update()

    def copy(self, tag: Tag):
        self.state = tag.state
        self.data = tag.data
        self.uuid = tag.uuid
        self._parse_tag_data()

    def __repr__(self) -> str:
        #assert False
        return f"state:{self._state} data:{self._data} uuid:{self._uuid}"

class Slot:
    _slot_number: int
    _tag: Tag
    def __init__(self, slot_number: int):
        self._slot_number = slot_number
        self._tag = Tag()

    def __repr__(self) -> str:
        return f"Slot {self._slot_number}: {self._tag}"

    def update_tag(self, tag: Tag):
        self._tag.copy(tag)
        logger.info(f"Slot {self._slot_number} updated, {tag}")

    def tag_present(self) -> bool:
        return self._tag.is_present

    def tag_valid(self) -> bool:
        return self._tag.is_valid

    def is_synced(self) -> bool:
        return self._tag.is_synced

    def get_color_code(self) -> str:
        return self._tag.color_code

    def get_color_name(self) -> str:
        return self._tag.color_name

    def get_filament_descr(self) -> str:
        return self._tag.descr

    def get_tag_data(self) -> str|None:
        return self._tag.data

    def get_tag(self) -> Tag:
        return self._tag

class FilamentShelf:
    def __init__(self, num_slots: int):
        self._printer_name = "Filament Shelf"
        self._slots: list[Slot] = []
        for i in range(num_slots):
            self._slots.append(Slot(i))
        self._last_update: float = 0

    @property
    def last_update(self) -> float:
        return self._last_update

    @property
    def slot_count(self) -> int:
        return len(self._slots)

    def slot(self, slot_index: int) -> Slot:
        assert slot_index < len(self._slots)
        return self._slots[slot_index]

    def set_updated(self):
        self._last_update = time.time()

    def set_printer_name(self, printer_name: str):
        self._printer_name = printer_name
        self.refresh()

    @property
    def printer_name(self) -> str:
        return self._printer_name

    def refresh(self):
        self._last_update = time.time()

    def __repr__(self) -> str:
        s = f"Last update: {self._last_update}\n"
        for slot in self._slots:
            s += f"{slot}\n"
        return s

class FilamentChangeJob:
    _slot_index: int
    _tag: Tag
    _job_time: float

    def __init__(self, slot_index: int, tag: Tag):
        self._slot_index = slot_index
        self._tag = tag
        self._job_time = datetime.datetime.now(datetime.timezone.utc).timestamp()

    @property
    def slot_index(self) -> int:
        return self._slot_index

    @property
    def tag(self) -> Tag:
        return self._tag

    @property
    def job_time(self) -> float:
        return self._job_time

class TagDialog(GenericDialog):
    """A dialog for editing tags"""

    def __init__(self, slot_index: int, *args, **kwargs):
        """
        Args:
            tag (Tag): The tag to edit.
            kwargs: See Container.__init__()
        """
        self.slot_index = slot_index
        current_tag: Tag = filament_shelf.slot(slot_index).get_tag()
        self.tag: Tag = Tag()
        self.tag.copy(current_tag)
        logger.info(f"Edit {self.tag.is_valid} {'' if self.tag.is_valid else 'new '}tag {self.tag} in slot {slot_index+1}")
        super(GenericDialog, self).__init__(*args, **kwargs)
        self.set_layout_orientation(Container.LAYOUT_VERTICAL)
        self.style.update({"display": "block", "overflow": "auto", "margin": "0px auto"})

        t = Label(f"Edit {'' if self.tag.is_valid else 'new '}tag in slot {slot_index+1}")
        t.add_class("DialogTitle")
        self.append(t, "title")

        self.inputs = {}

        self.container = Container()
        self.container.style.update({"display": "block", "overflow": "auto", "margin": "5px"})
        self.container.set_layout_orientation(Container.LAYOUT_VERTICAL)

        filaments = read_filaments()
        filament_list: list[str] = []
        if self.tag.type_code not in filaments:
            # In case our filament list is out of sync
            filament_list.append(f"Unknown ({self.tag.type_code})")

        for f in filaments:
            filament_list.append(filaments[f])

        self.owner_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.filament_dropdown: DropDown = DropDown.new_from_list(filament_list, width=200, height=20)
        self.maker_field: TextInput = TextInput(single_line=True, width=200, height=20)
        self.color_name_field: TextInput = TextInput(single_line=True, width=200, height=20)

        self.owner_field.set_text(self.tag.owner)
        if self.tag.type_code in filaments:
            self.filament_dropdown.select_by_value(filaments[self.tag.type_code])
        self.maker_field.set_text(self.tag.maker)
        self.color_name_field.set_text(self.tag.color_name)

        # Convert color code into Remi supported color code
        color_code = self.tag.color_code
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
        t = threading.Thread(target=self.tag_writer_thread)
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
        if self.tag.owner_serial == "":
            bumped_serial = True
            self.tag.owner_serial = f"{config['current_serial']:04x}"
        self.tag.color_name = str(self.color_name_field.text)
        self.tag.color_code = color_code
        self.tag.maker = str(self.maker_field.text)
        self.tag.owner = str(self.owner_field.text)
        filament_name: str = self.filament_dropdown.get_value()
        logger.info(f"'{filament_name}'")
        filaments = read_filaments()
        for f in filaments:
            if filament_name == filaments[f]:
                self.tag.type_code = f
                break

        logger.info(f"Writing tag {self.tag} in slot {self.slot_index}")

        success: bool = False
        status_code: int = 0
        for _ in range(4):
            try:
                r = requests.get(f"http://bambootags.local:8000/writetag?slot={self.slot_index+1}&tag={self.tag.data}")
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
            filament_shelf.slot(self.slot_index).update_tag(self.tag)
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


class SlotBackendServer(FlaskView):
    """The filament backend is a single instance running all the time.
    This is different to the FilamentShelfApp that only starts running when a web
    client connects. That of course means that the app cannot serve as a mediator
    between the filament shelf and the printer as that would only work if you had
    the app open in a web browser ;)
    """
    def __init__(self, port: int = FILAMENT_BACKEND_PORT):
        self._port = port
        self._app = Flask("SlotBackendServer")
        self.filament_q: queue.Queue[FilamentChangeJob] = queue.Queue()
        #filament_p = multiprocessing.Process(target=self.filament_change_worker)
        #filament_p.daemon = True
        #filament_p.start()


    def get_my_ip(self) -> str:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        my_ip: str = s.getsockname()[0]
        s.close()
        return my_ip

    def read_shelf(self) -> bool:
        """Read current state from shelf. Called when the backend starts up"""
        global filament_shelf

        success: bool = False
        for _ in range(4):
            try:
                r = requests.get(f"http://bambootags.local:8000/init?server={self.get_my_ip()}&port={FILAMENT_BACKEND_PORT}")
                if r.status_code == 200:
                    success = True
                    break
                else:
                    logger.error(f"Error initializing shelf: {r.status_code}")
                    # TODO: Inform user, update UI
            except requests.exceptions.ConnectionError:
                logger.warning("Failed to init shelf")
            time.sleep(5)

        r = requests.get("http://bambootags.local:8000/status")
        logger.info(f"Shelf state: {r.text}")
        if r.status_code != 200:
            # TODO: Inform user, update UI
            logger.error(f"Failed talking to the filament shelf: {r.status_code}")
            return False

        j = r.json()
        if "tags" in j:
            if filament_shelf.slot_count == len(j["tags"]):
                for i in range(len(j["tags"])):
                    s = j["tags"][i]
                    if s["index"] != i:
                        # TODO: Inform user
                        logger.error(f"Slot index mismatch ({s['index']} / {i})")
                    else:
                        state: TagState = TagState.NOT_PRESENT
                        present: bool = s["present"]
                        valid: bool = s["valid"]
                        if present:
                            state = TagState.SYNCING if valid else TagState.INVALID
                        tag = Tag(state, s["data"])
                        filament_shelf.slot(slot_index=i).update_tag(tag)
            else:
                # TODO: Inform user
                logger.error(f"AMS geometry mismatch ({len(j['tags'])} / {len(self.slots)})")
        filament_shelf.set_updated()
        return success

    def flask_thread(self):
        logger.info(f"⚪ Flask app starting, reading shelf")
        if not self.read_shelf():
            logger.error(f"Failed to read shelf")
        self._app.run(host = "0.0.0.0", port = self._port, debug = False)
        logger.error("Flask app exited!")

    def start(self):
        thread = threading.Thread(target=self.flask_thread)
        thread.start()
        #self.filament_q: multiprocessing.Queue = multiprocessing.Queue()  # writer() writes to qq from _this_ process
        self.filament_t = threading.Thread(target=self.filament_change_worker)
        self.filament_t.start()


    @route("/tagfound")
    def rest_tagfound(self):
        try:
            global filament_shelf
            slot_number: int = int(request.args.get("slot"))
            slot_index: int = slot_number - 1
            tag: str = request.args.get("tag")
            uuid: str = request.args.get("uuid")
            logger.info(f"Found tag, slot:{slot_index} tag:{tag} uuid:{uuid}")
            filament_shelf.slot(slot_index).get_tag().state = TagState.SYNCING
            filament_shelf.slot(slot_index).get_tag().data = tag
            filament_shelf.set_updated()
            # TODO: Sync with printer
        except Exception as e:
            logger.error("API error", exc_info=e)
            return "NOK"
        return "OK"

    @route("/tagremoved")
    def rest_tagremoved(self):
        try:
            global filament_shelf
            slot_number: int = int(request.args.get("slot"))
            slot_index: int = slot_number - 1
            logger.info(f"Tag removed, slot:{slot_index}")
            filament_shelf.slot(slot_index).get_tag().state = TagState.NOT_PRESENT
            filament_shelf.set_updated()
        except Exception as e:
            logger.error("API error", exc_info=e)
            return "NOK"
        return "OK"

    @route("/unformattedtagfound")
    def rest_unformattedtagfound(self):
        try:
            global filament_shelf
            slot_number: int = int(request.args.get("slot"))
            slot_index: int = slot_number - 1
            logger.info(f"Unformatted tag, slot:{slot_index}")
            filament_shelf.slot(slot_index).get_tag().state = TagState.INVALID
            filament_shelf.set_updated()
        except Exception as e:
            logger.error("API error", exc_info=e)
            return "NOK"
        return "OK"

    def filament_change_worker(self):
        """Read from the queue; this spawns as a separate Process"""
        logger.info(f"🔵 Filament change worker running")
        changer: FilamentChanger = FilamentChanger(str(config["device_type"]), str(config["serial"]), str(config["host"]), str(config["access_code"]))
        while True:
            try:
                job: FilamentChangeJob = self.filament_q.get(timeout=1)
                slot_index: int = job.slot_index
                tag: Tag = job.tag
                try:
                    bambu_type: str = tag.type_code
                    color: str = tag.color_code.upper()
                    nozzle_temp_low: int = 205  # TODO: int(tag_data[8])
                    nozzle_temp_high: int = 205  # TODO: int(tag_data[9])
                    #bed_temp: int = int(tag_data[10])  # TODO: Currently unsused

                    logger.info(f"🟠 Changing filament in slot {slot_index} to {bambu_type}:{color}")
                    #requests.get(f"http://{client_ip}:8000/ledstate/{ams_index}/amsupdating")
                    success = changer.change_filament(slot_index, bambu_type, "", color, nozzle_temp_low, nozzle_temp_high)
                    if success:
                        logger.info(f"🟢 Filament change in slot {slot_index} success")
                        try:
                            requests.get(f"http://{client_ip}:8000/ledstate/{ams_index}/ok")
                        except (OSError, requests.exceptions.ConnectionError) as e:
                            logger.error(f"Failed setting LED for slot {slot_index}")
                    else:
                        logger.error(f"🔴 Filament change in slot {slot_index} failed")
                        try:
                            requests.get(f"http://{client_ip}:8000/ledstate/{ams_index}/amserror")
                        except (OSError, requests.exceptions.ConnectionError) as e:
                            logger.error(f"Failed setting LED for slot {slot_index}")
                except Exception as e:
                    logger.error(f"🔴🔴🔴 Failed setting slot {slot_index}", exc_info=e)
                    try:
                        requests.get(f"http://{client_ip}:8000/ledstate/{ams_index}/amserror")
                    except (OSError, requests.exceptions.ConnectionError) as e:
                        logger.error(f"Failed setting LED for slot {slot_index}")

            except queue.Empty:
                name: str = changer.get_printer_name()
                filament_shelf.set_printer_name(name)

class SlotUI():
    def __init__(self, slot_index: int):
        self.slot_index = slot_index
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
        self.slot_box.append(self.slot_label, "slot_label")
        self.slot_color_circle = remiwidgets.Circle(color="#f00")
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
        self.slot_color_name.text = "Color Placeholder"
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
        self.slot_maker_label.text = "Filament Placeholder"
        self.slot_maker_label.variable_name = "slot_maker_label"
        self.slot_box.append(self.slot_maker_label,"slot_maker_label")

        self.bottom_box = HBox()
        self.bottom_box.css_height = "20px"
        self.spinner = remiwidgets.Spinner(size=16)
        if "margin" in self.spinner.visible_style:
            del self.spinner.visible_style["margin"]
        self.edit_icon_button = remiwidgets.IconButton(slot_index)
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
        self._slots: list[SlotUI] = []
        self.title: Label|None = None
        if not "editing_mode" in kwargs.keys():
            super(FilamentShelfApp, self).__init__(*args, static_file_path={"my_res":"./res/"})

    def idle(self):
        global backend
        global filament_shelf

        temp = filament_shelf.last_update
        if len(self._slots) > 0 and (self.last_shelf_update < temp):
            logger.info(f"🔴 Refreshing shelf with {len(self._slots)} slots")
            assert self.title
            self.title.set_text(filament_shelf.printer_name)
            logger.info(f"Backend:")
            for l in str(filament_shelf).split("\n"):
                logger.info(f" {l}")
            for i in range(SLOT_COUNT):
                slot: Slot = filament_shelf.slot(i)
                #logger.info(f"[{i}] {slot}")
                ui_slot: SlotUI = self._slots[i]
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

    def on_edit_button_pressed(self, widget: remiwidgets.IconButton):
        logger.info(f"Click on slot index {widget.slot_index+1}")
        ui_slot: SlotUI = SlotUI(widget.slot_index)
        self.dialog = TagDialog(widget.slot_index, width="500px")
        #self.dialog.confirm_dialog.do(self.dialog_confirm)
        self.dialog.show(self)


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

        for i in range(SLOT_COUNT):
            ui_slot: SlotUI = SlotUI(i)
            self._slots.append(ui_slot)
            filament_box.append(ui_slot.get_ui(), f"slot{i}_box")
            ui_slot.edit_icon_button.onclick.do(self.on_edit_button_pressed)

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
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)

    global filament_shelf
    global backend_server
    filament_shelf = FilamentShelf(SLOT_COUNT)
    backend_server = SlotBackendServer()

    if "-b" in sys.argv:
        configuration["config_start_browser"] = True

    SlotBackendServer.register(backend_server._app, route_base = "/")
    backend_server.start()
    logger.info(f"App on http://127.0.0.1:{configuration['config_port']}")
    start(FilamentShelfApp, address=configuration["config_address"], port=configuration["config_port"],
                        multiple_instance=configuration["config_multiple_instance"],
                        enable_file_cache=configuration["config_enable_file_cache"],
                        start_browser=configuration["config_start_browser"])
