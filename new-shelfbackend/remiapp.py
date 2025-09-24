
# -*- coding: utf-8 -*-

"""The filament shelf frontend webb app."""


import multiprocessing
import remi.gui as gui
from remi import start, App
import logging

import shelfbackend

logger = logging.getLogger(__name__)

shelf_backend: shelfbackend.ShelfBackend|None = None


class MyApp(App):
    def __init__(self, *args):
        super(MyApp, self).__init__(*args)

    def main(self):
        #creating a container VBox type, vertical
        wid = gui.VBox(width=300, height=200)

        #creating a text label, "white-space":"pre" preserves newline
        self.lbl = gui.Label("Hello\n test", width="80%", height="50%", style={"white-space":"pre"})
        if shelf_backend:
            self.update()

        #a button for simple interaction
        bt = gui.Button("Update", width=200, height=30)

        #setting up the listener for the click event
        bt.onclick.do(self.on_button_pressed)

        #adding the widgets to the main container
        wid.append(self.lbl)
        wid.append(bt)

        # returning the root widget
        return wid

    def idle(self):
        if shelf_backend:
             self.update()


    def update(self):
        if True:
            self.lbl.set_text(f"Data:{shelf_backend.get_data()}, Last AMS update:{shelf_backend.get_last_ams_update()}")
        else:
            shelf: shelfbackend.FilamentShelf = shelf_backend.get_shelf()
            logger.info(f" ⚪ REMI ⚪⚪⚪⚪⚪ {shelf._last_update}")
            self.lbl.set_text(f"Last update:{shelf._last_update}")

    # listener function
    def on_button_pressed(self, emitter):
        self.update()

def app_proc():
    start(MyApp, debug=True, address="0.0.0.0", port=8080)

def appstart(backend: shelfbackend.ShelfBackend):
    global shelf_backend
    shelf_backend = backend
    p: multiprocessing.Process = multiprocessing.Process(target=app_proc)
    p.start()
    return p

if __name__ == "__main__":
    p = appstart(None)
    p.join()
