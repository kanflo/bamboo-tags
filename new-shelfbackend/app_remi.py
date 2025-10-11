# -*- coding: utf-8 -*-

"""The filament shelf frontend webb app."""

import time
import sys
import random
import logging
import remi.gui as gui
from remi import start, App
import logging

from client import ShelfClient
from datatypes.amsslot import AMSSlot
from datatypes.tag import Tag
import messages

logger = logging.getLogger(__name__)

shelf_update_count: int = 0

def spinning_cursor():
    while True:
        for cursor in "⢿⣻⣽⣾⣷⣯⣟⡿":
            yield cursor



"""

    Need a reconnect scheme for the clients !!!!

"""



class MyApp(App):
    def __init__(self, *args):
        super(MyApp, self).__init__(*args) # type: ignore

    def main(self): # type: ignore
        #creating a container VBox type, vertical
        wid = gui.VBox(width=300, height=200)

        #creating a text label, "white-space":"pre" preserves newline
        self.lbl = gui.Label("Hello\n test", width="80%", height="50%", style={"white-space":"pre"})
        #if shelf_backend:
        #    self.update()

        #a button for simple interaction
        bt = gui.Button("Update", width=200, height=30)

        #setting up the listener for the click event
        bt.onclick.do(self.on_button_pressed) # type: ignore

        #adding the widgets to the main container
        wid.append(self.lbl) # type: ignore
        wid.append(bt) # type: ignore

        # returning the root widget
        return wid

    def idle(self):
        global shelf_update_count
        message: messages.Message|None = push_client.recv_message()
        if message:
            logger.info(message)
            shelf_update_count += 1
            self.lbl.text = f"{shelf_update_count} updates"


    def update(self):
        logger.info("Updating REMI display")
        pass
#        if True:
#            self.lbl.set_text(f"Last AMS update:{shelf_backend.get_last_ams_update()}")
#        else:
#            shelf: shelfbackend.FilamentShelf = shelf_backend.get_shelf()
#            logger.info(f" ⚪ REMI ⚪⚪⚪⚪⚪ {shelf._last_update}")
#            self.lbl.set_text(f"Last update:{shelf._last_update}")

    # listener function
    def on_button_pressed(self, emitter):
        del emitter
        self.update()

def main():
    global client
    global push_client
    level = logging.DEBUG if "-v" in sys.argv else logging.INFO
    if "--full-log" in sys.argv:
        # Log with file, line number etc.
        logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=level)
    else:
        logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=level)
    logging.info("🔵 Started REMI App")

    spinner = spinning_cursor()

    client = ShelfClient(client_name="REMI")
    push_client = ShelfClient(client_name="REMI Push")

    clients = [client, push_client]
    for c in clients:
        first_attempt = True
        start_time = time.time()
        while time.time() - start_time < 10 and not c.is_connected():
            if first_attempt:
                logger.info(f"Connecting to server...")
            else:
                sys.stdout.write(next(spinner))
                sys.stdout.write('\b')
                sys.stdout.flush()
                time.sleep(0.1)

            if c.connect(timeout=0.05 if c is push_client else 2, request_push=c is push_client, log_errors=first_attempt):
                break
            time.sleep(0.5)
            first_attempt = False
        if not c.is_connected():
            logger.error("Failed to connect to server")
            sys.exit(1)

    start(MyApp, debug="-v" in sys.argv, address="0.0.0.0", port=8080, start_browser="-b" in sys.argv)

if __name__ == "__main__":
    main()