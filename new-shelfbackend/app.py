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

def worker(shelf_backend: shelfbackend.ShelfBackend, worker_id: int) -> None:
    """Function to be run by each worker process."""
    for _ in range(5):
        # Simulate some work
        time.sleep(random.uniform(0.5, 1.5))

        # Update shared data
        shelf_backend.update_data(0)
        logger.info(f"Worker {worker_id} updated shared data: {shelf_backend.get_data(0)}")


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵🔵🔵 Starting Filament Shelf App 🔵🔵🔵")

    manager = multiprocessing.Manager()

    # Create an instance of ShelfBackend
    shelf_backend: shelfbackend.ShelfBackend = shelfbackend.ShelfBackend(manager)

    rest_server = RESTServer(shelf_backend)
    rest_server.start()

    # Initialize shared data for each worker
    num_workers: int = 4
    shelf_backend.initialize_data(num_workers)

    # Create and start worker processes
    processes: list[multiprocessing.Process] = []
    for i in range(num_workers):
        p: Process = multiprocessing.Process(target=worker, args=(shelf_backend, i))
        processes.append(p)
        p.start()

    # Start the printer (skipped for now)
    #printer = bambuprinter.BambuPrinter(shelf_backend)
    #printer.start()

    # Wait for all processes to complete
    for p in processes:
        p.join()

    # Print final shared data
    logger.info(f"Final shared data: {dict(shelf_backend.shared_data)}")

    p = remiapp.appstart(shelf_backend)
    p.join()
