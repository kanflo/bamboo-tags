import multiprocessing
import time
import random
import logging
from multiprocessing import Manager, Lock, Process
import shelfbackend
import bambuprinter
from restapi import RESTServer

from tag import Tag, TagState
import remiapp

logger = logging.getLogger(__name__)

AMS_SLOT_COUNT = 4


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵🔵🔵 Starting Filament Shelf App 🔵🔵🔵")

    with multiprocessing.Manager() as manager:
        backend = manager.Namespace()
        # Create an instance of ShelfBackend
        backend.shelf = shelfbackend.ShelfBackend(AMS_SLOT_COUNT)

        rest_server = RESTServer(backend.shelf)
        rest_server.start()
        remi_p = remiapp.appstart(backend.shelf)

        # Start the printer
        printer = bambuprinter.BambuPrinter(backend.shelf)
        printer.start()

        remi_p.join()
