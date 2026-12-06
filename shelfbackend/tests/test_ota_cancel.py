"""Cancelling a shelf upgrade from the web app: the backend answers the shelf's next progress report
with CANCEL, through the REST API"""
import logging
import unittest

import app_rest
import messages
from tests.helpers import make_backend


class TestBackendOTACancel(unittest.TestCase):
    def setUp(self):
        self.backend = make_backend()
        self.backend.ota_in_progress = False
        self.backend.ota_progress = None
        self.backend.ota_last_progress_update = None
        self.backend.ota_success = None
        self.backend.ota_cancelled = False
        logging.disable(logging.WARNING)

    def tearDown(self):
        logging.disable(logging.NOTSET)

    def handle(self, message):
        self.backend.handle_message(None, message, False)
        return self.backend.sent[-1]

    def state(self) -> messages.GetOTAStateResponse:
        return self.handle(messages.GetOTAState())

    def test_cancel_answered_at_next_progress(self):
        self.handle(messages.OTAStart())
        self.assertEqual(self.handle(messages.OTAProgress(10)).status, "OK")
        self.assertEqual(self.handle(messages.OTACancel()).status, "OK")
        self.assertTrue(self.state().cancelled)
        self.assertEqual(self.handle(messages.OTAProgress(20)).status, "CANCEL")
        self.handle(messages.OTAFinish(False))
        state = self.state()
        self.assertFalse(state.in_progress)
        self.assertFalse(state.success)
        self.assertTrue(state.cancelled)

    def test_too_late_at_100(self):
        self.handle(messages.OTAStart())
        self.handle(messages.OTACancel())
        self.assertEqual(self.handle(messages.OTAProgress(100)).status, "OK")
        self.handle(messages.OTAFinish(True))
        state = self.state()
        self.assertTrue(state.success)
        self.assertFalse(state.cancelled)

    def test_cancel_without_upgrade(self):
        self.assertEqual(self.handle(messages.OTACancel()).status, "No upgrade")
        self.assertFalse(self.state().cancelled)

    def test_new_upgrade_not_cancelled(self):
        self.handle(messages.OTAStart())
        self.handle(messages.OTACancel())
        self.handle(messages.OTAFinish(False))
        self.handle(messages.OTAStart())
        self.assertEqual(self.handle(messages.OTAProgress(5)).status, "OK")
        self.assertFalse(self.state().cancelled)

    def test_late_report_does_not_go_back(self):
        self.handle(messages.OTAStart())
        self.handle(messages.OTAProgress(60))
        self.handle(messages.OTAProgress(57))
        self.assertEqual(self.state().progress, 60)

    def test_old_pickled_state(self):
        state = messages.GetOTAStateResponse(True, 10, None)
        del state._cancelled  # As pickled by an older backend
        self.assertFalse(state.cancelled)


class FakeClient:
    def __init__(self, status: str):
        self.status = status
        self.messages: list = []

    def exchange_message(self, message):
        self.messages.append(message)
        if isinstance(message, messages.GetShelfAddress):
            return messages.GetShelfAddressResponse("127.0.0.1:8000", None)
        return messages.BackendResponse(self.status)


class TestRestOTACancel(unittest.TestCase):
    def setUp(self):
        self.saved_client = app_rest.shelf_client
        self.saved_filter = app_rest.shelf_filter
        app_rest.shelf_filter = app_rest.ShelfFilter()
        self.http = app_rest.app.test_client()
        logging.disable(logging.ERROR)

    def tearDown(self):
        app_rest.shelf_client = self.saved_client
        app_rest.shelf_filter = self.saved_filter
        logging.disable(logging.NOTSET)

    def progress(self, status: str) -> str:
        app_rest.shelf_client = FakeClient(status)
        response = self.http.get("/ota/progress?progress=42", environ_base={"REMOTE_ADDR": "127.0.0.1"})
        return response.get_data(as_text=True)

    def test_ok(self):
        self.assertEqual(self.progress("OK"), "OK")

    def test_cancel(self):
        self.assertEqual(self.progress("CANCEL"), "CANCEL")
