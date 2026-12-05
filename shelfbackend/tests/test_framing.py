"""The framing of the messages between the backend and its clients"""
import unittest

import framing
import messages
from datatypes.tag import Tag


class TestFraming(unittest.TestCase):
    def setUp(self):
        tag = Tag("04 AA", "v1/Me/0001/eSun/GFG99/Grey/949494ff/0/0")
        self.data = framing.encode(messages.ShelfUpdated(1.0)) + framing.encode(messages.TagFound(1, tag))

    def test_one_byte_at_a_time(self):
        reader = framing.MessageReader()
        for i in range(len(self.data)):
            reader.feed(self.data[i:i+1])
        got = reader.messages()
        self.assertEqual([type(m).__name__ for m in got], ["ShelfUpdated", "TagFound"])
        self.assertEqual(got[1].tag.type_code, "GFG99")

    def test_two_in_one_read(self):
        reader = framing.MessageReader()
        reader.feed(self.data)
        self.assertEqual(len(reader.messages()), 2)

    def test_unframed_data_is_an_error(self):
        reader = framing.MessageReader()
        reader.feed(b"\x80\x04garbage-unframed-pickle")
        with self.assertRaises(framing.FramingError):
            reader.next_message()


if __name__ == "__main__":
    unittest.main()
