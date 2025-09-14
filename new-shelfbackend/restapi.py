"""The REST API used by the tag reader to interact with the application"""

from flask import Flask, jsonify # type: ignore
from flask_classful import FlaskView # type: ignore
import shelfbackend
import logging
import socket
import threading
import multiprocessing
from typing import Dict, Any, Tuple

from flask.wrappers import Response


logger = logging.getLogger(__name__)

FILAMENT_BACKEND_PORT = 8001

RESTResponseType = Tuple[Response, int]


class RESTServer(FlaskView):
    """Implements the REST API the tag reader interacts with"""
    def __init__(self, shelf_backend: shelfbackend.ShelfBackend, port: int = FILAMENT_BACKEND_PORT):
        self._shelf_backend = shelf_backend
        self._port = port

    def start(self):
        self._app = Flask("RESTServer")
        self.setup_routes()

        # This causes a weird exception
        #self._flask_p: multiprocessing.Process = multiprocessing.Process(target=self.flask_proc)
        #self._flask_p.start()

        # TODO: This is not needed or can we use this to skip `setup_routes()`?
        #SlotBackendServer.register(backend_server._app, route_base = "/") # type: ignore

        self._flask_t = threading.Thread(target=self.flask_thread)
        self._flask_t.start()
        logger.info(f"RESTServer started")

    def get_my_ip(self) -> str:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        my_ip: str = s.getsockname()[0]
        s.close()
        return my_ip

    def flask_proc(self):
        logger.info(f"⚪ Flask process app starting")
        self._app.run(host = "0.0.0.0", port = self._port, debug = False)
        logger.error("Flask app exited!")

    def flask_thread(self):
        logger.info(f"⚪ Flask thread app starting")
        self._app.run(host = "0.0.0.0", port = self._port, debug = False)
        logger.error("Flask app exited!")

    def setup_routes(self):
        @self._app.route('/update/<int:worker_id>', methods=['POST'])
        def update_shared_data(worker_id: int) -> RESTResponseType:
            """Flask endpoint to update shared data for a specific worker."""
            backend: shelfbackend.ShelfBackend = self._shelf_backend
            #backend: shelfbackend.ShelfBackend = current_app.config["GLOBAL_DATA"]["shelf_backend"]
            if worker_id not in backend.shared_data:
                return jsonify({"error": "Invalid worker ID"}), 400

            backend.update_data(worker_id)
            return jsonify({"worker_id": worker_id, "new_value": backend.get_data(worker_id)}), 200
