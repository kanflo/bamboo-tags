"""What the printer service sends for a tag"""
import unittest

from app_printer import nozzle_temperatures
from datatypes.tag import Tag


class TestNozzleTemperatures(unittest.TestCase):
    def test_range(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF/nt=190-230")), (190, 230))

    def test_single_value(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF/nt=220")), (220, 220))

    def test_none_on_the_tag(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/t=GFL99/c=00FF00FF")), (0, 0))

    def test_old_format(self):
        self.assertEqual(nozzle_temperatures(Tag("04 AA", "v1/Me/0001/eSun/GFG99/Grey/949494ff/240/70")), (240, 240))


if __name__ == "__main__":
    unittest.main()
