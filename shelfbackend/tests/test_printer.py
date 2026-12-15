"""What the printer service sends for a tag"""
import unittest

from types import SimpleNamespace

from app_printer import BambuPrinter, k_factor, nozzle_temperatures
from datatypes.tag import Tag


class TestNozzleTemperatures(unittest.TestCase):
    def test_range(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF/nt=190-230")), (190, 230))

    def test_single_value(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF/nt=220")), (220, 220))

    def test_none_on_the_tag(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF")), (0, 0))


class TestKFactor(unittest.TestCase):
    TAG = Tag("04 AA", "v1/t=GFL99/c=00FF00FF/k=0.02,0.032@0.6")

    def test_for_the_nozzle(self):
        self.assertEqual(k_factor(self.TAG, 0.4), 0.02)
        self.assertEqual(k_factor(self.TAG, 0.6), 0.032)

    def test_reported_diameter_not_exact(self):
        self.assertEqual(k_factor(self.TAG, 0.6000000238), 0.032)

    def test_none_for_the_nozzle(self):
        self.assertIsNone(k_factor(self.TAG, 0.2))
        self.assertIsNone(k_factor(self.TAG, None))
        self.assertIsNone(k_factor(Tag("04 AA", "v1/t=GFL99/c=00FF00FF"), 0.4))


class FakeBambuClient:
    """Stands in for pybambu's BambuClient, records what is published"""
    def __init__(self, per_slot_k: bool = True, nozzle: float = 0.4):
        self.connected = True
        self.published: list[dict] = []
        self.device = SimpleNamespace(supports_feature=lambda feature: per_slot_k,
                                      info=SimpleNamespace(active_nozzle_diameter=nozzle, online=True))

    def get_device(self):
        return self.device

    def publish(self, command: dict) -> bool:
        self.published.append(command)
        return True


class TestSetKFactor(unittest.TestCase):
    TAG = Tag("04 AA", "v1/t=GFL99/c=00FF00FF/k=0.02,0.032@0.6")

    def printer(self, **kwargs) -> BambuPrinter:
        printer = BambuPrinter.__new__(BambuPrinter)
        printer.bambu_client = FakeBambuClient(**kwargs)
        return printer

    def test_sent_for_the_nozzle(self):
        printer = self.printer(nozzle=0.6)
        self.assertTrue(printer.set_k_factor(2, self.TAG))
        self.assertEqual(printer.bambu_client.published, [{"print": {
            "sequence_id": "0", "command": "extrusion_cali_set", "tray_id": 2, "k_value": 0.032, "n_coef": 1.4}}])

    def test_not_without_k_for_the_nozzle(self):
        printer = self.printer(nozzle=0.8)
        self.assertFalse(printer.set_k_factor(2, self.TAG))
        self.assertEqual(printer.bambu_client.published, [])

    def test_not_on_printers_with_a_calibration_table(self):
        printer = self.printer(per_slot_k=False)
        self.assertFalse(printer.set_k_factor(2, self.TAG))
        self.assertEqual(printer.bambu_client.published, [])


class FakeBackendClient:
    """Stands in for the printer app's client to the backend, records the messages"""
    def __init__(self):
        self.messages: list = []

    def exchange_message(self, message) -> bool:
        self.messages.append(message)
        return True


class TestEventWhileOffline(unittest.TestCase):
    def test_event_when_set_offline_is_not_sent(self):
        # pybambu sends an event when it sets the printer offline, with the AMS data from before
        printer = BambuPrinter.__new__(BambuPrinter)
        printer.bambu_client = FakeBambuClient()
        printer.bambu_client.device.info.online = False
        printer._client = FakeBackendClient()
        printer._event_handler("event_printer_data_update")
        self.assertEqual(printer._client.messages, [])


if __name__ == "__main__":
    unittest.main()
