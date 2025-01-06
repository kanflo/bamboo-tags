#!/usr/bin/env python

"""Demonstrate usage of the generic dialog, starting a thread when dismissed."""

import logging
import threading
import time

import remi
import remi.gui as gui
from remi import App, tools


logger = logging.getLogger(__name__)

class MyApp(App):
    def __init__(self, *args):
        super(MyApp, self).__init__(*args)
        self.new_filament: str|None = None

    def main(self):
        container = gui.Container(width = 540, margin = "0px auto", style = {"display": "block", "overflow": "hidden"})
        self.label = gui.Label("No filament selected", width=200, height=30, margin="10px")
        self.button = gui.Button("Select Filament", width=150, height=30, margin="10px")
        self.button.onclick.do(self.on_button_pressed)
        self.spinner = gui.Spinner(size = 20, color = "#000")
        container.append([self.label, self.button, self.spinner])
        return container

    def on_button_pressed(self, widget: gui.Widget):
        self.dialog = gui.GenericDialog(title="Dialog Box", message="Please select new filament", width="500px")
        filaments = ["Generic PLA", "Sparke PLA", "Generic PETG", "Wood"]
        self.ddropdown = gui.DropDown.new_from_list(filaments, width=200, height=20)
        self.dialog.add_field_with_label("ddropdown", "Filament type", self.ddropdown)
        self.dialog.confirm_dialog.do(self.dialog_confirm)
        self.dialog.show(self)

    def filament_thread(self):
        """A thread that checks the user input from the dialog.
        This could include eg. an asynchronous call but for now we simply sleep
        """
        logger.info("Filament thread start")
        time.sleep(3)
        self.label.text = self.new_filament
        self.new_filament = None
        self.spinner.stop()
        logger.info("Filament thread exit")

    def dialog_confirm(self, widget: gui.Widget):
        """User pressed ok, start the filament thread and show the spinner

        Args:
            widget (gui.Widget): The confirmed dialogs
        """
        if widget == self.dialog:
            self.label.text = "Checking filament..."
            self.spinner.start()
            result = self.dialog.get_field("ddropdown").get_value()
            if self.new_filament is None:
                t = threading.Thread(target=self.filament_thread)
                t.daemon = True
                t.start()
            logger.info(f"Checking {result}")
            self.new_filament = result

def start():
    remi.start(MyApp,
                title = "Workshop Bambu Mirror",
                debug = False,
                address = "0.0.0.0",
                port = 30000,
                start_browser = False,
                debug = False,
            )
