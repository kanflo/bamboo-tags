import unittest

from datatypes.filamenttemps import bed_temperatures, material, nozzle_temperatures, temperature_warnings


class TestKnownTemperatures(unittest.TestCase):
    def test_details_are_read(self):
        self.assertEqual(nozzle_temperatures("GFL99"), (190, 240))
        self.assertEqual(material("GFL99"), "PLA")
        self.assertEqual(bed_temperatures("GFG99"), (60, 85))

    def test_material_of_composites(self):
        self.assertEqual(material("GFL50"), "PA")  # PA6-CF
        self.assertEqual(material("GFL52"), "PA")  # PA-CF

    def test_unknown_filament(self):
        self.assertIsNone(nozzle_temperatures("XX123"))
        self.assertIsNone(bed_temperatures("XX123"))
        self.assertEqual(temperature_warnings("XX123", (500, 500), (200, 200), (100, 100)), [])


class TestWarnings(unittest.TestCase):
    def test_sane_pla(self):
        self.assertEqual(temperature_warnings("GFL99", (200, 230), (55, 60), None), [])

    def test_petg_temperatures_for_pla(self):
        warnings = temperature_warnings("GFL99", (240, 260), (80, 80), (45, 45))
        self.assertEqual(len(warnings), 3)
        self.assertIn("nozzle", warnings[0])
        self.assertIn("190–240", warnings[0])
        self.assertIn("bed", warnings[1])
        self.assertIn("chamber", warnings[2])

    def test_pla_temperatures_for_petg(self):
        warnings = temperature_warnings("GFG99", (200, 210), None, None)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Generic PETG", warnings[0])

    def test_warm_chamber_for_abs(self):
        self.assertEqual(temperature_warnings("GFB99", (250, 270), (90, 100), (50, 60)), [])


if __name__ == "__main__":
    unittest.main()
