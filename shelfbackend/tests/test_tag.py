"""The tag format, see esp32-tags/main/tag.h"""
import logging
import pickle
import unittest

from datatypes.tag import Tag, escape, format_k_factors, parse_k_factors, unescape

OLD = "v1/Bart Simpson/0001/Polyterra/GFL99/Forest Green/00ff00ff/220/50"
FULL = "v1/t=GFL99/c=00FF00FF/m=Polyterra/cn=Forest Green/nt=190-230/bt=55/ct=45/k=0.02,0.032@0.6/d=2.85"


class TestOldFormat(unittest.TestCase):
    def test_read(self):
        tag = Tag("04 AA", OLD)
        self.assertTrue(tag.is_old_format)
        self.assertEqual((tag.maker, tag.type_code, tag.color_name, tag.color_code),
                         ("Polyterra", "GFL99", "Forest Green", "00ff00ff"))
        self.assertEqual((tag.nozzle_temp_min, tag.nozzle_temp_max, tag.bed_temp), (220, 220, 50))
        self.assertEqual(tag.data, OLD)

    def test_encoded_without_owner_and_roll_id(self):
        tag = Tag("04 AA", OLD)
        self.assertEqual(tag.encode(), "v1/t=GFL99/c=00ff00ff/m=Polyterra/cn=Forest Green/nt=220/bt=50")

    def test_unknown_temperatures_left_out(self):
        # The web app wrote 0 for the temperatures
        tag = Tag("04 AA", "v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0")
        self.assertIsNone(tag.nozzle_temp_min)
        self.assertIsNone(tag.bed_temp)
        self.assertEqual(tag.encode(), "v1/t=GFG99/c=949494ff/m=eSun/cn=Grey")

    def test_as_reported_by_the_shelf(self):
        tag = Tag("04 AA", f"FLMNT/{OLD}/354a/END/")
        self.assertEqual(tag.data, OLD)
        self.assertTrue(tag.is_old_format)

    def test_edited_tag_is_new_format(self):
        tag = Tag("04 AA", OLD)
        tag.maker = "eSun"
        self.assertFalse(tag.is_old_format)
        self.assertEqual(tag.data, "v1/t=GFL99/c=00ff00ff/m=eSun/cn=Forest Green/nt=220/bt=50")


class TestNamedFields(unittest.TestCase):
    def test_read(self):
        tag = Tag("04 AA", FULL)
        self.assertFalse(tag.is_old_format)
        self.assertEqual((tag.type_code, tag.color_code, tag.maker, tag.color_name),
                         ("GFL99", "00FF00FF", "Polyterra", "Forest Green"))
        self.assertEqual((tag.nozzle_temp_min, tag.nozzle_temp_max, tag.bed_temp, tag.chamber_temp), (190, 230, 55, 45))
        self.assertEqual(tag.k_factors, {0.4: 0.02, 0.6: 0.032})
        self.assertEqual(tag.diameter, 2.85)

    def test_encode_gives_the_same_data(self):
        self.assertEqual(Tag("04 AA", FULL).encode(), FULL)

    def test_as_reported_by_the_shelf(self):
        tag = Tag("04 AA", f"FLMNT/{FULL}/1234")
        self.assertEqual(tag.data, FULL)

    def test_only_required_fields(self):
        tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF")
        self.assertIsNone(tag.nozzle_temp_min)
        self.assertEqual(tag.k_factors, {})
        self.assertEqual(tag.diameter, 1.75)
        self.assertEqual(tag.encode(), "v1/t=GFL99/c=00FF00FF")

    def test_single_nozzle_temperature(self):
        tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF/nt=220")
        self.assertEqual((tag.nozzle_temp_min, tag.nozzle_temp_max), (220, 220))
        self.assertEqual(tag.encode(), "v1/t=GFL99/c=00FF00FF/nt=220")

    def test_unknown_keys_are_kept(self):
        tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF/zz=a%2Fb/yy=")
        tag.maker = "eSun"
        self.assertEqual(tag.data, "v1/t=GFL99/c=00FF00FF/m=eSun/zz=a%2Fb/yy=")

    def test_unreadable_field_is_skipped(self):
        logging.disable(logging.WARNING)
        try:
            tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF/bt=hot/ct=45")
        finally:
            logging.disable(logging.NOTSET)
        self.assertIsNone(tag.bed_temp)
        self.assertEqual(tag.chamber_temp, 45)

    def test_slash_in_a_name(self):
        tag = Tag("04 AA")
        tag.type_code = "GFL99"
        tag.color_code = "ffd700ff"
        tag.color_name = "Gold/Silver 100%"
        self.assertEqual(tag.data, "v1/t=GFL99/c=ffd700ff/cn=Gold%2FSilver 100%25")
        self.assertEqual(Tag("04 AA", tag.data).color_name, "Gold/Silver 100%")

    def test_default_diameter_not_written(self):
        tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF")
        tag.diameter = 1.75
        self.assertEqual(tag.data, "v1/t=GFL99/c=00FF00FF")

    def test_set_values(self):
        tag = Tag("04 AA", "v1/t=GFL99/c=00FF00FF")
        tag.set_nozzle_temp(None, 230)
        tag.bed_temp = 60
        tag.chamber_temp = None
        tag.k_factors = {0.6: 0.03, 0.4: 0.025, 0.2: 0.05}
        self.assertEqual(tag.data, "v1/t=GFL99/c=00FF00FF/nt=230/bt=60/k=0.025,0.05@0.2,0.03@0.6")


class TestValues(unittest.TestCase):
    def test_escape(self):
        for text in ["plain", "a/b", "100%", "%2F", "%25/%", ""]:
            self.assertEqual(unescape(escape(text)), text)
        self.assertNotIn("/", escape("a/b/c"))

    def test_k_factors(self):
        self.assertEqual(parse_k_factors("0.02"), {0.4: 0.02})
        self.assertEqual(parse_k_factors("0.02,0.032@0.6"), {0.4: 0.02, 0.6: 0.032})
        self.assertEqual(format_k_factors({0.8: 0.05, 0.4: 0.02}), "0.02,0.05@0.8")
        with self.assertRaises(ValueError):
            parse_k_factors("fast")


class TestPickle(unittest.TestCase):
    def test_round_trip(self):
        tag = Tag("04 AA", FULL)
        copy = pickle.loads(pickle.dumps(tag))
        self.assertEqual((copy.uid, copy.data, copy.k_factors), (tag.uid, tag.data, tag.k_factors))

    def test_tag_of_the_previous_version(self):
        # Sent by a service that still runs the previous code, it had other attributes
        tag = Tag.__new__(Tag)
        tag.__setstate__({"_uid": "04 AA", "_data": OLD, "_owner": "Bart Simpson", "_print_temperature": "220"})
        self.assertEqual((tag.uid, tag.maker, tag.nozzle_temp_max), ("04 AA", "Polyterra", 220))
        self.assertTrue(tag.is_old_format)

    def test_unformatted_tag(self):
        copy = pickle.loads(pickle.dumps(Tag("04 AA")))
        self.assertFalse(copy.is_valid)


if __name__ == "__main__":
    unittest.main()
