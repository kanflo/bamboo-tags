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

    manager = multiprocessing.Manager()

    # Create an instance of ShelfBackend
    shelf_backend: shelfbackend.ShelfBackend = shelfbackend.ShelfBackend(AMS_SLOT_COUNT, manager)

    rest_server = RESTServer(shelf_backend)
    rest_server.start()
    remi_p = remiapp.appstart(shelf_backend)

    # Start the printer
    printer = bambuprinter.BambuPrinter(shelf_backend)
    printer.start()

    remi_p.join()
