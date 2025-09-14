import multiprocessing
import time
import random
import logging
from multiprocessing import Manager, Lock, Process
from flask import Flask, jsonify
import shelfbackend
import bambuprinter
from restapi import restapi

from tag import Tag, TagState

app = Flask(__name__)
app.register_blueprint(restapi)
logger = logging.getLogger(__name__)

def worker(shelf_backend: shelfbackend.ShelfBackend, worker_id: int) -> None:
    """Function to be run by each worker process."""
    for _ in range(5):
        # Simulate some work
        time.sleep(random.uniform(0.1, 0.5))

        # Update shared data
        shelf_backend.update_data(worker_id)
        logger.info(f"Worker {worker_id} updated shared data: {shelf_backend.get_data(worker_id)}")


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(name)s %(filename)s:%(lineno)d %(levelname)s %(message)s", level=logging.DEBUG)
    logging.info("🔵🔵🔵🔵🔵🔵🔵 starting shelf app 🔵🔵🔵🔵🔵🔵🔵")
    manager = multiprocessing.Manager()

    # Create an instance of ShelfBackend
    shelf_backend: shelfbackend.ShelfBackend = shelfbackend.ShelfBackend(manager)

    # Initialize shared data for each worker
    num_workers: int = 4
    shelf_backend.initialize_data(num_workers)

    # Create and start worker processes
    processes: list[multiprocessing.Process] = []
    for i in range(num_workers):
        p: Process = multiprocessing.Process(target=worker, args=(shelf_backend, i))
        processes.append(p)
        p.start()

    # Start the printer
    printer = bambuprinter.BambuPrinter(shelf_backend)
    printer.start()

    # An awkward way of passing the shelf backend object to the Flask app (IMHO)
    app.config["GLOBAL_DATA"] = {
        "shelf_backend": shelf_backend
    }

    # Start the Flask server
    app.run(port=5000)

    # Wait for all processes to complete
    for p in processes:
        p.join()

    # Print final shared data
    logger.info(f"Final shared data: {dict(shelf_backend.shared_data)}")
