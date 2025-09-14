"""The REST API used by the tag reader to interact with the application"""

from flask import jsonify, Blueprint, current_app
import shelfbackend


restapi = Blueprint("restapi", __name__)


@restapi.route('/update/<int:worker_id>', methods=['POST'])
def update_shared_data(worker_id: int) -> jsonify:
    """Flask endpoint to update shared data for a specific worker."""
    backend: shelfbackend.ShelfBackend = current_app.config["GLOBAL_DATA"]["shelf_backend"]
    if worker_id not in backend.shared_data:
        return jsonify({"error": "Invalid worker ID"}), 400

    backend.update_data(worker_id)
    return jsonify({"worker_id": worker_id, "new_value": backend.get_data(worker_id)})
