
# -*- coding: utf-8 -*-

"""The filament shelf frontend."""

from remi.gui import *
from remi import start, App
from typing import Any
import logging
import coloredlogs

logger = logging.getLogger(__name__)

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
            "color": "blue",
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

    def show(self):
        self.visible = True

class Slot():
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

    def set_state(self, state: str):
        match state:
            case "notag":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "hidden"})
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.edit_icon_button.hide()
            case "syncing":
                self.spinner.set_size(32, 32)
                self.spinner.start()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.edit_icon_button.hide()
            case "error":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.set_filament_type("Error syncing")
                self.edit_icon_button.show()
            case "synced":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_name.style.update({"visibility": "visible"})
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.edit_icon_button.show()
            case "newtag":
                self.spinner.set_size(0, 0)
                self.spinner.stop()
                self.slot_color_circle.style.update({"visibility": "visible"})
                self.slot_color_circle.set_color("#eee")
                self.slot_color_name.style.update({"visibility": "hidden"})
                self.set_filament_type("New tag")
                self.slot_maker_label.style.update({"visibility": "visible"})
                self.edit_icon_button.show()

    def enable_edit_button(self, enable: bool):
        if enable:
            self.edit_icon_button.show()
        else:
            self.edit_icon_button.hide()

    def set_color(self, color: str):
        self.slot_color_circle.set_color(color)

    def set_color_name(self, color_name: str):
        self.slot_color_name.text = color_name

    def set_filament_type(self, filament_type: str):
        self.slot_maker_label.text = filament_type

    def get_ui(self) -> Any:
        return self.slot_box

class FilemaneShelf(App):
    def __init__(self, *args, **kwargs):
        if not "editing_mode" in kwargs.keys():
            super(FilemaneShelf, self).__init__(*args, static_file_path={"my_res":"./res/"})

    def idle(self):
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
        return FilemaneShelf.construct_ui(self)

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
        title = Label()
        title.attr_class = "Label"
        title.attr_editor_newclass = False
        title.css_font_size = "24px"
        title.css_height = "30px"
        title.css_order = "-1"
        title.css_position = "static"
        title.css_top = "20px"
        title.css_width = "200px"
        title.text = "Filament Shelf"
        title.variable_name = "title"
        top_label_box.append(title, "title")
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


        slot1 = Slot(1)
        slot2 = Slot(2)
        slot3 = Slot(3)
        slot4 = Slot(4)
        #slot1_box.style.update({"visibility": "hidden"})
        filament_box.append(slot1.get_ui(), "slot1_box")
        filament_box.append(slot2.get_ui(), "slot2_box")
        filament_box.append(slot3.get_ui(), "slot3_box")
        filament_box.append(slot4.get_ui(), "slot4_box")

        slot1.set_color("#0f0")
        slot1.set_color_name("Foo")
        slot1.set_filament_type("Bar")
        slot1.set_state("syncing")
        slot2.enable_edit_button(True)
        slot4.enable_edit_button(True)

        slot1.set_state("newtag")
        slot2.set_state("syncing")
        slot3.set_state("error")
        slot4.set_state("synced")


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
configuration = {"config_project_name": "FilemaneShelf", "config_address": "0.0.0.0", "config_port": 8000, "config_multiple_instance": True, "config_enable_file_cache": True, "config_start_browser": False, "config_resourcepath": "./res/"}

if __name__ == "__main__":
    coloredlogs.install(level='DEBUG', logger=logger, fmt="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s")

    # start(MyApp,address="127.0.0.1", port=8081, multiple_instance=False,enable_file_cache=True, update_interval=0.1, start_browser=True)
    start(FilemaneShelf, address=configuration["config_address"], port=configuration["config_port"],
                        multiple_instance=configuration["config_multiple_instance"], 
                        enable_file_cache=configuration["config_enable_file_cache"],
                        start_browser=configuration["config_start_browser"])
